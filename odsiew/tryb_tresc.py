"""Treść ogłoszenia bez otoczki strony oraz pola trybu pracy ze źródła i z etykiet portalu."""

import re

from odsiew import slad_zdan
from odsiew.wzorce import czysc, wzorzec
from automat import slad


POLA = (
    r'(?:tryb pracy|model pracy|forma pracy|work mode|(?<!hybrid )work model|workplace type|work type|'
    r'work arrangement|location|start(?: date)?|employment type|praca w pełni zdalna|'
    r'poziom stanowiska|rodzaj umowy)\s*:'
)


# Koniec zdania w tekście bez podziału na wiersze; skróty adresowe nie kończą zdania.
_KONIEC_ZDANIA = r'(?<!\bul\.)(?<!\bal\.)(?<!\bSt\.)(?<!\bmin\.)(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])'


def _znaczniki(wz, tekst, *, po_polu_naglowka=None):
    """Rozpoznaje znaczniki szablonu, również bez separatora po polu nagłówka."""
    if not wz:
        return []
    wynik = []
    for m in wz.finditer(tekst):
        if m.group().lstrip()[:1].islower():
            continue
        if m.groupdict().get('polecane_inline') and not (
            po_polu_naglowka and po_polu_naglowka(tekst[:m.start()])
        ):
            continue
        wynik.append(m)
    return wynik


@slad.wezel('Tryb pracy: opis podzielony na zdania')
def podziel(tekst, nadpisane=None):
    """Zwraca cytaty pól z nagłówka i zdania właściwego opisu."""
    nadpisane = nadpisane or {}
    bez_nawigacji = re.sub(r'<(nav|footer)\b[^>]*>.*?</\1\s*>', ' ', tekst, flags=re.I | re.S)
    bloki = re.sub(r'</?(?:br|p|div|li|h[1-6])\b[^>]*>', '\n', bez_nawigacji, flags=re.I)
    pola_naglowka, opis = _tresc_ogloszenia(re.sub(r'<[^>]+>', ' ', bloki), nadpisane)
    czesci = re.split(
        rf'(?<!\bul\.)(?<!\bmin\.)(?<=[.!?•·])\s+|[\r\n]+|(?=\b{POLA})',
        opis, flags=re.I,
    )
    return [pole for pole in pola_naglowka if pole], [czysc(czesc) for czesc in czesci if czesc.strip()]


def zdania(tekst, nadpisane=None):
    return podziel(tekst, nadpisane)[1]


def _tresc_ogloszenia(tekst, nadpisane):
    """Oddziela pola trybu z nagłówka strony i opis roli od reklam, poleceń i sekcji szablonu portalu."""
    if nfj := re.search(
        r'(?:^|\[DOCIĄGNIĘTE[^\]]*\]:)[^|\r\n]+\|[^|\r\n]+\|[^|\r\n]+'
        r'\|([^|\r\n]+)\|\s*No Fluff Jobs\b\.?', tekst, flags=re.I | re.M,
    ):
        return [tryby_pola(czysc(nfj[1]), nadpisane)], _bez_otoczki(f'{tekst[:nfj.start()]}\n{tekst[nfj.end():]}', nadpisane, False)
    szablon = re.search(r'Show menu\s+Hide menu|Oferty pracy\s+Kalkulator wynagrodzeń', tekst, re.I)
    poczatek = szablon.end() if szablon else 0
    naglowki = _znaczniki(wzorzec('naglowki_opisu_trybu', nadpisane.get('naglowki_opisu_trybu')), tekst)
    if not naglowki:
        return [], _bez_otoczki(tekst[poczatek:], nadpisane, False)
    wz_reklamy = wzorzec('otoczka_trybu', nadpisane.get('otoczka_trybu'))
    pierwszy = naglowki[0]
    przed_opisem = _znaczniki(
        wz_reklamy, tekst[:pierwszy.start()],
        po_polu_naglowka=lambda prefiks: _pola_naglowka(prefiks[poczatek:], nadpisane),
    )
    wybrany = pierwszy
    koniec_naglowka = przed_opisem[0].start() if przed_opisem else pierwszy.start()
    pola = _pola_naglowka(
        _bez_otoczki(tekst[poczatek:koniec_naglowka], nadpisane, False), nadpisane,
    )
    if przed_opisem:
        for poprzedni, kolejny in zip(naglowki, naglowki[1:]):
            # Karta polecana może mieć własny opis. Właściwy nagłówek poznajemy
            # po osobnym polu bezpośrednio przed następnym nagłówkiem opisu.
            fragment = tekst[poprzedni.end():kolejny.start()]
            ostatni_wiersz = next((w for w in reversed(fragment.splitlines()) if w.strip()), '')
            ogon = re.split(_KONIEC_ZDANIA, ostatni_wiersz)[-1]
            nowe = _pola_naglowka(ogon, nadpisane, tylko_pola=ogon == fragment)
            if nowe or (pola and not _znaczniki(wz_reklamy, fragment)):
                pola = pola or nowe
                wybrany = kolejny
                break
    return pola, _bez_otoczki(tekst[wybrany.end():], nadpisane, bool(szablon or any(pola)))


def _pola_naglowka(naglowek, nadpisane, *, tylko_pola=False):
    """Pola trybu sprzed opisu: wiersz z etykietą albo chip szablonu przed kwotą lub końcem."""
    wynik = []
    techniczne = wzorzec('kontekst_techniczny_trybu', nadpisane.get('kontekst_techniczny_trybu'))
    for czesc in re.split(rf'[\r\n]+|(?=\b{POLA})', naglowek, flags=re.I):
        czesc = czysc(czesc)
        if tryby := etykiety(czesc, nadpisane) or tryby_pola(czesc, nadpisane):
            wynik.append(tryby)
            continue
        if tylko_pola:
            continue
        znaczniki_slow = list(re.finditer(r'\S+', czesc))
        slowa = [m.group() for m in znaczniki_slow]
        maskowane = list(techniczne.finditer(czesc)) if techniczne else []
        chipy = [
            slowo for i, slowo in enumerate(slowa)
            if slowo[:1].isupper() and wartosci_trybu(slowo, nadpisane)
            and not any(m.start() <= znaczniki_slow[i].start() < m.end() for m in maskowane)
            and not (i and (slowa[i - 1][:1].isdigit() or slowa[i - 1] == '/'))
            and (i + 1 == len(slowa) or not slowa[i + 1][:1].isalpha())
        ]
        wynik.extend(wartosci_trybu(chip, nadpisane) for chip in chipy[-1:])
    return wynik


_WZNOWIENIE = r'\b(?:Responsibilities|Your responsibilities|Zakres obowiązków|Twój zakres obowiązków)\b'
_NASTEPNY_PARAMETR = r'\b(?:start(?: date)?|employment type|poziom stanowiska|rodzaj umowy)\s*:'


def _bez_otoczki(opis, nadpisane, portalowy):
    reklamy = wzorzec('otoczka_trybu', nadpisane.get('otoczka_trybu'))
    sekcje = wzorzec('sekcje_otoczki_trybu', nadpisane.get('sekcje_otoczki_trybu'))
    klauzule = wzorzec('zdania_otoczki_trybu', nadpisane.get('zdania_otoczki_trybu'))
    naglowki = wzorzec('naglowki_opisu_trybu', nadpisane.get('naglowki_opisu_trybu'))
    bloki = [
        (m, rodzaj) for rodzaj, wz in (('reklama', reklamy), ('sekcja', sekcje), ('klauzula', klauzule))
        for m in _znaczniki(wz, opis)
    ]
    wynik, pozycja = [], 0
    reklamy_w_tekscie = [m.start() for m, rodzaj in bloki if rodzaj == 'reklama']
    for znacznik, rodzaj in sorted(bloki, key=lambda blok: blok[0].start()):
        if znacznik.start() < pozycja:
            continue
        wynik.append(opis[pozycja:znacznik.start()])
        reszta = opis[znacznik.end():]
        if rodzaj == 'klauzula':
            # Cała stopka po samodzielnym nagłówku, pojedyncza klauzula po wpisie w zdaniu.
            osobny = not opis[opis.rfind('\n', 0, znacznik.start()) + 1:znacznik.start()].strip()
            stopka = znacznik.groupdict().get('stopka') or (
                osobny and not reszta.partition('\n')[0].strip(' :\t')
            )
            koniec = None if stopka else re.search(_KONIEC_ZDANIA, reszta)
            dlugosc = koniec.end() if koniec else len(reszta)
        elif rodzaj == 'reklama':
            # Kolejne karty potrafią mieć własne Responsibilities. Pola przed
            # wznowieniem należą do kart, a granica następnej reklamy zamyka wstawkę.
            koniec_reklamy = next((p for p in reklamy_w_tekscie if p > znacznik.start()), len(opis))
            do_granicy = opis[znacznik.end():koniec_reklamy]
            wznowienia = (
                m.start() for m in re.finditer(_WZNOWIENIE, do_granicy, re.I)
                if not re.match(POLA, do_granicy[m.end():].lstrip(' :\t\r\n'), re.I)
            )
            dlugosc = max(wznowienia, default=len(do_granicy))
        else:
            dlugosc = _dlugosc_sekcji(reszta, portalowy, znacznik.group(), (naglowki, sekcje))
        pozycja = znacznik.end() + dlugosc
    return '\n'.join([*wynik, opis[pozycja:]])


def _dlugosc_sekcji(reszta, portalowy, etykieta, granice):
    """Wznawia treść po rozpoznanym nagłówku opisu, bez interpretowania pól z wnętrza wstawki."""
    konce = [len(reszta)]
    if m := re.search(_WZNOWIENIE, reszta, re.I):
        konce.append(m.start())
    if m := re.search(rf'\n[ \t]*\n|{_NASTEPNY_PARAMETR}', reszta, re.I):
        konce.append(m.start())
    for wz in granice:
        konce.extend(m.start() for m in _znaczniki(wz, reszta)[:1])
    wiersz, _, dalsze = reszta.partition('\n')
    adres = re.match(r'(?:Office location|Lokalizacja biura)\b', etykieta, re.I)
    if wiersz.strip(' \t:'):
        if adres and dalsze and not re.match(r'location\s*:', dalsze.lstrip(), re.I):
            konce.append(len(wiersz))
        if (adres or not portalowy) and (m := re.search(_KONIEC_ZDANIA, wiersz)):
            if not re.match(POLA, wiersz[m.end():], re.I):
                konce.append(m.end())
    else:
        pozycja = len(wiersz) + 1
        for i, kolejny in enumerate(dalsze.split('\n')):
            slowa = kolejny.split()
            if i and not re.match(POLA, kolejny.strip(), re.I) and (
                len(slowa) >= 8 or len(slowa) >= 4 and kolejny.rstrip()[-1:] in '.!?'
            ):
                konce.append(pozycja)
                break
            pozycja += len(kolejny) + 1
    return min(konce)


def pole_oferty(o, *klucze):
    return next((str(o[k]).strip() for k in klucze if o.get(k)), '')


def tryby_metadanych(oferta, nadpisane, zrodlo):
    """Tryby z pól zapisanych przez źródło: pole trybu portalu oraz lokalizacja z dopiskiem trybu."""
    pole = pole_oferty(oferta, 'Work Mode', 'work_mode')
    pola = [re.split(r',\s*(?![^()]*\))', wiersz) for wiersz in pole.splitlines()]
    if zrodlo and zrodlo not in ('n8n', 'n8n_zlecenia'):
        pola.append([pole_oferty(oferta, 'Location', 'location', 'lokalizacja')])
    grupy = []
    for wartosci in pola:
        dowody = [tryby_pola(wartosc.strip(), nadpisane) for wartosc in wartosci]
        # Przecinek rozdziela opcje w polu strukturalnym tylko wtedy, gdy każda z nich jest nazwą trybu.
        if all(dowody):
            grupy.append({tryb: cytat for wartosc in dowody for tryb, cytat in wartosc.items()})
    return grupy


def etykiety(tekst, nadpisane):
    wzorce = {
        'zdalna': wzorzec('etykieta_zdalna', nadpisane.get('etykieta_zdalna')),
        'hybrydowa': wzorzec('etykieta_hybrydowa', nadpisane.get('etykieta_hybrydowa')),
        'stacjonarna': wzorzec('etykieta_stacjonarna', nadpisane.get('etykieta_stacjonarna')),
    }
    wynik = {}
    koniec = 0
    for tryb, wz in wzorce.items():
        if wz and (m := wz.match(tekst)):
            klucz = f'etykieta_{tryb}'
            slad_zdan.trafienie(klucz, nadpisane.get(klucz), m)
            wynik[tryb] = m.group()
            koniec = max(koniec, m.end())
    if wynik:
        pole = _bez_kwoty(tekst)
        opcje = _opcje_pola(pole[koniec:], nadpisane)
        if opcje:
            return dict.fromkeys((*wynik, *opcje), pole.strip())
        return wynik
    return {}


def _bez_kwoty(tekst):
    return re.split(r'\s+(?=\d[\d ,.–-]*\s+(?:[A-Z]{3}\b|[$€£]))', tekst, maxsplit=1)[0]


def _lacznik(nadpisane):
    return wzorzec('lacznik_etykiety_trybu', nadpisane.get('lacznik_etykiety_trybu'))


def _opcje_pola(tekst, nadpisane):
    lacznik = _lacznik(nadpisane)
    if not lacznik or not (m := lacznik.match(tekst)):
        return {}
    slad_zdan.trafienie("lacznik_etykiety_trybu", nadpisane.get("lacznik_etykiety_trybu"), m)
    reszta = re.sub(r'\s+\([^()]*\)\s*$', '', tekst[m.end():]).strip(' .!')
    opcje = {}
    for wartosc in lacznik.split(reszta):
        if not (tryb := wartosci_trybu(wartosc.strip(), nadpisane)):
            break
        opcje.update(tryb)
    return opcje


def tryby_pola(wartosc, nadpisane):
    wartosc = _bez_kwoty(wartosc).rstrip(' .!')
    if tryby := wartosci_trybu(wartosc, nadpisane):
        return tryby
    if (lacznik := _lacznik(nadpisane)) and (m := lacznik.search(wartosc)):
        tryb = wartosci_trybu(wartosc[:m.start()].strip(), nadpisane)
        opcje = _opcje_pola(wartosc[m.start():], nadpisane)
        if tryb and opcje:
            return dict.fromkeys((*tryb, *opcje), wartosc)
    return {}


def wartosci_trybu(wartosc, nadpisane):
    """Tryby nazwane całą wartością pola strukturalnego."""
    wzorce = {
        'zdalna': ('metadane_zdalne', wzorzec('metadane_zdalne', nadpisane.get('metadane_zdalne'))),
        'hybrydowa': ('metadane_hybrydowe', wzorzec('metadane_hybrydowe', nadpisane.get('metadane_hybrydowe'))),
        'stacjonarna': ('metadane_stacjonarne', wzorzec('metadane_stacjonarne', nadpisane.get('metadane_stacjonarne'))),
    }
    wynik = {}
    for tryb, (klucz, wz) in wzorce.items():
        if wz and (m := wz.fullmatch(wartosc)):
            slad_zdan.trafienie(klucz, nadpisane.get(klucz), m)
            wynik[tryb] = wartosc
    return wynik
