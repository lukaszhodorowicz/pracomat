"""Odczyt dowodów trybu i miejsca pracy z pojedynczych zdań ogłoszenia."""

import re

from automat.preferencje_trybu import TRYBY
from odsiew import slad_zdan, ustawienia as ust
from odsiew.tryb_tresc import wartosci_trybu
from odsiew.wzorce import czysc, frazy, szukaj, szukaj_zdalna_gdziekolwiek, wzorzec, wzorzec_slow
from automat import slad


def dowody_zdania(tekst, nadpisane):
    pelne_zdanie = tekst
    techniczne = wzorzec('kontekst_techniczny_trybu', nadpisane.get('kontekst_techniczny_trybu'))
    if techniczne:
        def maskuj(m):
            slad_zdan.trafienie('kontekst_techniczny_trybu', nadpisane.get('kontekst_techniczny_trybu'), m)
            return ' ' * len(m.group())
        tekst = techniczne.sub(maskuj, tekst)
    calosc = tekst

    def znajdz(klucz, tresc=None):
        # Słowa z kontekstu technicznego i benefitów są zamaskowane we wszystkich wyszukiwaniach.
        slowa = nadpisane.get(klucz)
        return slad_zdan.trafienie(klucz, slowa, szukaj(klucz, calosc if tresc is None else tresc, slowa))

    sygnaly = wzorzec('sygnaly_biurowe', nadpisane.get('sygnaly_biurowe'))
    biurowe = list(sygnaly.finditer(tekst)) if sygnaly else []
    hybryda = znajdz('sygnaly_hybrydy')
    stacjonarna = znajdz('tryb_stacjonarny')
    wz_przeczenia = wzorzec('zaprzeczenie_trybu', nadpisane.get('zaprzeczenie_trybu'))
    przeczenia = list(wz_przeczenia.finditer(tekst)) if wz_przeczenia else []

    def zaprzeczone(m, tresc=tekst):
        return m and any(
            not re.search(r'[,;:.!?\d]', tresc[p.end():m.start()] if p.end() <= m.start()
                          else tresc[m.end():p.start()])
            and slad_zdan.trafienie("zaprzeczenie_trybu", nadpisane.get("zaprzeczenie_trybu"), p)
            for p in przeczenia
        )
    # Kontekst rekrutacji ogranicza dowód ZA. Sygnały PRZECIW sprawdzamy w całym zdaniu.
    if inny_kontekst := znajdz('kontekst_poza_rola'):
        tekst = tekst[:inny_kontekst.start()]
    if wz := wzorzec('alternatywa_trybu', nadpisane.get('alternatywa_trybu')):
        alternatywy = {m.lastgroup: m for m in wz.finditer(tekst) if m.lastgroup in TRYBY}
    else:
        alternatywy = {}
    nie = znajdz('formula_pracuj_nie', tekst) or znajdz('zdalna_nie', tekst)
    pelna = szukaj_zdalna_gdziekolwiek(tekst, nadpisane.get('zdalna_gdziekolwiek'),
                                      nadpisane.get('zdalna_gdziekolwiek_wyjatki'))
    slad_zdan.trafienie("zdalna_gdziekolwiek", nadpisane.get("zdalna_gdziekolwiek"), pelna)
    # Cytatem jest najwcześniejsza i najpełniejsza deklaracja zdalności w zdaniu.
    tak = min(filter(None, (pelna, znajdz('zdalna_tak', tekst))), key=lambda m: (m.start(), -m.end()), default=None)
    if nie and tak and nie.start() <= tak.start() < nie.end():
        tak = pelna = None

    def okno(m):
        return tekst[max(0, m.start() - ust.OKNO_ALTERNATYWY):m.end() + ust.OKNO_ALTERNATYWY]

    hyb = znajdz('tryb_hybrydowy', tekst)
    if not hyb and nie and znajdz('obecnosc_symboliczna', okno(nie)):
        hyb = nie
    biuro = znajdz('tryb_stacjonarny', tekst)
    mozliwe = {t: m for t, m in zip(TRYBY, (tak, hyb, biuro)) if m}
    if not inny_kontekst and wz and wz.search(tekst):
        opcje = {**alternatywy, **mozliwe}
        wyliczone = _wyliczenie(tekst, nadpisane)
        pierwszy_tryb = next(iter(wyliczone), None)
        if (tak and 'zdalna' in wyliczone) or ('zdalna' not in wyliczone and pierwszy_tryb in mozliwe):
            opcje = {**wyliczone, **opcje}
        # Przeczenie znosi wybór tylko wtedy, gdy dotyczy jednego z wymienionych trybów.
        if len(opcje) > 1 and not any(zaprzeczone(m) for m in opcje.values()):
            # Jawny wybór obejmuje każdy tryb wymieniony na tej samej liście.
            opcje = {**wyliczone, **opcje}
            for m in alternatywy.values():
                slad_zdan.trafienie("alternatywa_trybu", nadpisane.get("alternatywa_trybu"), m)
            return opcje, {}, False, set(), set(), False
    niezalezne = hyb and biuro and re.search(
        r'[,;:!?]', tekst[min(hyb.end(), biuro.end()):max(hyb.start(), biuro.start())],
    )
    if hyb and biuro and not niezalezne:
        # Dni w biurze są częścią hybrydy opisanej w tym samym zdaniu.
        del mozliwe['stacjonarna']
        biuro = stacjonarna = None
    wymienione = {t: m for t, m in zip(TRYBY[1:], (hybryda, stacjonarna)) if m}
    zanegowane = {t for t, m in {**mozliwe, **wymienione}.items() if zaprzeczone(m)}
    if przeczenia:
        wzmianki = wzorzec('wzmianka_zdalnosci', nadpisane.get('wzmianka_zdalnosci'))
        for m in wzmianki.finditer(tekst) if wzmianki else ():
            if not zaprzeczone(m):
                continue
            slad_zdan.trafienie('wzmianka_zdalnosci', nadpisane.get('wzmianka_zdalnosci'), m)
            if znajdz('sygnaly_hybrydy', m.group()):
                zanegowane.add('hybrydowa')
            elif znajdz('tryb_stacjonarny', m.group()):
                zanegowane.add('stacjonarna')
            else:
                zanegowane.add('zdalna')
    for tryb in zanegowane:
        mozliwe.pop(tryb, None)

    # Zdalne dni mogą być częścią hybrydy. Przy deklaracji pracy stacjonarnej
    # wzmianka o zdalności w tym samym zdaniu pozostawia konflikt.
    if not zanegowane and biuro:
        wzmianki = wzorzec('wzmianka_zdalnosci', nadpisane.get('wzmianka_zdalnosci'))
        if wzmianki and any(
            not (znajdz('sygnaly_hybrydy', m.group()) or znajdz('tryb_stacjonarny', m.group()))
            for m in wzmianki.finditer(tekst)
        ):
            return {}, {'zdalna': pelne_zdanie.strip()}, True, zanegowane, set(), False

    adres = znajdz('adres_biura')
    for m in biurowe:
        slad_zdan.trafienie('sygnaly_biurowe', nadpisane.get('sygnaly_biurowe'), m)
    przeciw = set(zanegowane)
    # Zaprzeczony tryb nie świadczy przeciw pozostałym.
    hybryda_jest = (hyb or hybryda) and 'hybrydowa' not in zanegowane
    stacjonarna_jest = stacjonarna and 'stacjonarna' not in zanegowane
    if nie or adres or biurowe or hybryda_jest or stacjonarna_jest:
        przeciw.add('zdalna')
    if hybryda_jest and not stacjonarna:
        przeciw.add('stacjonarna')
    if stacjonarna_jest and not hybryda:
        przeciw.add('hybrydowa')
    sprzecznosc = len(mozliwe.keys() | (wymienione.keys() - zanegowane)) > 1
    jednoznaczne = zanegowane & {t for t, m in zip(TRYBY[1:], (hyb, biuro)) if m}
    zaprzeczona_zdalna = tak and any(
        p.end() <= tak.start() and not tekst[p.end():tak.start()].strip() for p in przeczenia
    )
    wyliczone = {} if zanegowane else _wyliczenie(calosc, nadpisane)
    if len(wyliczone) > 1:
        # Lista trybów bez jasnego wyboru kandydata niczego nie przesądza: ani za, ani przeciw wymienionym.
        mozliwe = {t: m for t, m in mozliwe.items() if t not in wyliczone}
        return mozliwe, dict.fromkeys(wyliczone, pelne_zdanie.strip()), False, zanegowane, set(), False
    # Dwie deklaracje trybu wymagają rozstrzygnięcia. Same dni w biurze mogą doprecyzować słabszą wzmiankę.
    rownorzedne = len(mozliwe) > 1 and bool(
        niezalezne or (tak and not nie and 'zdalna' in mozliwe and (pelna or hybryda or stacjonarna))
    )
    if not rownorzedne and (nie or (hyb and 'hybrydowa' not in zanegowane) or stacjonarna_jest or zaprzeczona_zdalna):
        jednoznaczne.add('zdalna')
    return mozliwe, dict.fromkeys(przeciw, pelne_zdanie.strip()), sprzecznosc, zanegowane, jednoznaczne, rownorzedne


def _wyliczenie(tekst, nadpisane):
    """Nazwy trybów wymienione jedna po drugiej z łącznikiem wyboru, np. „Onsite, remote, or hybrid”."""
    nazwy = wzorzec_slow([fraza for klucz in ('metadane_zdalne', 'metadane_hybrydowe', 'metadane_stacjonarne')
                          for fraza in frazy(klucz, nadpisane.get(klucz))])
    lacznik = wzorzec_slow(frazy('alternatywa_trybu', nadpisane.get('alternatywa_trybu')))
    if not nazwy or not lacznik:
        return {}
    wybor = rf'\s*(?:/|,?\s*(?:{lacznik.pattern})\s)\s*'
    lista = re.search(rf'(?:(?:{nazwy.pattern})\s*,\s*)*(?:{nazwy.pattern}){wybor}(?:{nazwy.pattern})', tekst, re.I)
    if not lista:
        return {}
    pozycje = nazwy.finditer(tekst, lista.start(), lista.end())
    return {tryb: m for m in pozycje for tryb in wartosci_trybu(m.group(), nadpisane)}


def miejsca_pracy(zdania, nadpisane, *, tylko_adresy=False):
    znalezione = {}
    etykiety = wzorzec('etykieta_miejsca_pracy', nadpisane.get('etykieta_miejsca_pracy'))
    adresy = wzorzec('adres_biura', nadpisane.get('adres_biura'))
    kontekst = wzorzec('kontekst_poza_rola', nadpisane.get('kontekst_poza_rola'))
    for zdanie in zdania:
        trafienia = list(adresy.finditer(zdanie)) if adresy else []
        if kontekst:
            trafienia = [m for m in trafienia if not kontekst.search(zdanie[:m.start()])]
        etykieta = etykiety.match(zdanie) if etykiety else None
        if etykieta and not tylko_adresy:
            trafienia = [etykieta, *(m for m in trafienia if m.start() >= etykieta.end())]
        elif trafienia and trafienia[0].start() and trafienia[0].group().rstrip().endswith(':'):
            # Sama etykieta w cudzym cytacie (np. u klienta) nie oznacza miejsca pracy.
            continue
        if len(trafienia) > 1:
            trafienia = [trafienia[0], *(m for m in trafienia[1:] if not m.groupdict().get('ulica'))]
        for i, m in enumerate(trafienia):
            koniec = trafienia[i + 1].start() if i + 1 < len(trafienia) else len(zdanie)
            miejsce = m.groupdict().get('miasto') or zdanie[m.end():koniec].strip(' .,:;—')
            if miejsce:
                znalezione[miejsce.casefold()] = zdanie
    return znalezione


def _naglowki(wiersze, tytul, inne_tytuly):
    """Wyznacza granice sekcji także po etykietach i tytułach z listy ofert."""
    dlugosci_tytulow = {len(nazwa) for nazwa in inne_tytuly}
    for i, wiersz in enumerate(wiersze):
        if m := re.match(r'^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*$', wiersz):
            yield i, i + 1, len(m[1]), czysc(m[2]).casefold()
            continue
        nastepny = wiersze[i + 1] if i + 1 < len(wiersze) else ''
        setext = re.fullmatch(r' {0,3}(=+|-+)[ \t]*', nastepny)
        pogrubiony = re.fullmatch(r' {0,3}(\*\*|__)(\S(?:.*?\S)?)\1[ \t]*', wiersz)
        tekst = czysc(pogrubiony[2] if pogrubiony else wiersz).casefold()
        if setext and re.match(r'^ {0,3}[^\s#=>-]', wiersz):
            yield i, i + 2, 1 if setext[1][0] == '=' else 2, tekst
        elif pogrubiony:
            yield i, i + 1, 6, tekst
        elif tekst:
            odsyłacze = re.findall(r'\[([^\]]+)\]\([^)]*\)', tekst)
            widoczny = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', tekst)
            widoczny = re.sub(r'^(?:[-*+]|\d+[.)])\s+', '', widoczny)
            if widoczny == tytul:
                yield i, i + 1, 6, tytul
            elif (re.match(r'^(\*\*|__)(.+?)\1', widoczny)
                  or _zawiera_tytul(widoczny, inne_tytuly, dlugosci_tytulow)
                  or any(nazwa in inne_tytuly for nazwa in odsyłacze)):
                # Wiersz mieszany wyznacza granicę bez przypisywania go ocenianej roli.
                yield i, i + 1, 6, ''


def _zawiera_tytul(wiersz, tytuly, dlugosci):
    """Rozpoznaje cały tytuł również po etykiecie w zwykłym wierszu."""
    if not tytuly:
        return False
    konce = {m.start() for m in re.finditer(r'(?=\W|$)', wiersz)}
    for granica in re.finditer(r'(?<!\w)(?=\S)', wiersz):
        poczatek = granica.start()
        if any(wiersz[poczatek:poczatek + dlugosc] in tytuly
               for dlugosc in dlugosci if poczatek + dlugosc in konce):
            return True
    return False


@slad.wezel('Część strony dla tej roli')
def sekcja_roli(strona, tytul, firma, *, strona_oferty=False, inne_tytuly=()):
    """Wyznacza fragment pod nagłówkiem roli w tekście zwróconym przez czytnik strony."""
    tytul = czysc(tytul).casefold()
    firma = czysc(firma).casefold()
    inne_tytuly = frozenset(inne_tytuly) - {tytul}
    wiersze = strona.splitlines()
    naglowki = list(_naglowki(wiersze, tytul, inne_tytuly))
    if strona_oferty and not naglowki:
        return strona
    if not tytul or not (firma or strona_oferty):
        return ''
    sekcje = []
    nadrzedne = {}
    for pozycja, (_, poczatek, poziom, naglowek) in enumerate(naglowki):
        nadrzedne = {p: n for p, n in nadrzedne.items() if p < poziom}
        if (naglowek in (f'{firma} — {tytul}', f'{tytul} — {firma}')
                or naglowek == tytul and (strona_oferty or firma in nadrzedne.values())):
            koniec = naglowki[pozycja + 1][0] if pozycja + 1 < len(naglowki) else len(wiersze)
            sekcje.append('\n'.join(wiersze[poczatek:koniec]))
        nadrzedne[poziom] = naglowek
    return sekcje[0] if len(sekcje) == 1 else ''
