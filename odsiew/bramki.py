"""Bramki mechaniczne odsiewu: narzędzia bez odrzutu, duble wysłanych, czarna lista firm.

Fakt twardy rozstrzyga kod, model zostaje do rzeczy niejednoznacznych (D-2026-08-04-04). Funkcje
przeniesione dosłownie ze starego vps/odsiew-nocny.py; zmienia się tylko źródło listy narzędzi
(odsiew.toml przez odsiew/ustawienia.py) i listy firm z ustawień konta.
"""

import re
import unicodedata

from automat import polityka_duplikatow as dedup
from automat.dedup import klucze_wiersza
from automat.firmy_konta import PREFIKS, kompiluj
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.wzorce import wzorce_osobno
from automat import slad


@slad.wezel("Triaż: narzędzie bez odrzutu")
def narzedzie_bez_odrzutu(w):
    """Nazwa narzędzia z listy „to nie jest powód odrzutu" w CYTACIE werdyktu ODRZUC.

    Sprawdzamy tylko `cytat` (nie `reason`): cytat to fragment, na którym model oparł odrzut,
    więc trafienie w listę znaczy, że odrzucił za narzędzie wbrew polityce z odsiew.toml.
    `reason` bywa szerszy i wzmianka w nim nie dowodzi, że narzędzie było powodem.
    """
    m = ust.RX_NARZEDZIA.search(str(w.get('cytat') or ''))
    trafienie = m.group(0) if m else ''
    slad.dane({'lista': 'narzedzia_bez_odrzutu', 'trafienie': trafienie})
    return trafienie

def cytat_z_powodu(powod):
    """Wyciąga zapisany cytat z pola `Powód odsiewu` na potrzeby bramki narzędzi."""
    m = re.search(r'(?:^|\n)CYTAT:\s*(.+)', str(powod or ''), re.I)
    return m.group(1).strip() if m else ''

def _slowa_normalizacji(wartosc):
    """Zwraca małe słowa bez znaków przestankowych (D-2026-08-07-13)."""
    tekst = unicodedata.normalize('NFKD', str(wartosc or '')).lower()
    tekst = ''.join(c for c in tekst if not unicodedata.combining(c))
    return re.findall(r'[a-z0-9]+', tekst)


def _normalizuj_tytul(tytul):
    """Usuwa interpunkcję i zbija spacje, ale nie skleja różnych słów tytułu."""
    return ' '.join(_slowa_normalizacji(tytul))


def _normalizuj_firme(firma, koncowki_firm=None):
    """Usuwa końcowe formy prawne i krajowe z nazwy firmy z ustawień `wzorce.koncowki_firm` (D-2026-08-07-13)."""
    slowa = _slowa_normalizacji(firma)
    koncowki_firm = ust.KONCOWKI_FIRM if koncowki_firm is None else koncowki_firm
    koncowki = {
        tuple(s)
        for wpis in koncowki_firm
        if (s := _slowa_normalizacji(wpis))
    }
    zmiana = True
    while slowa and zmiana:
        zmiana = False
        for koncowka in sorted(koncowki, key=len, reverse=True):
            if len(slowa) >= len(koncowka) and tuple(slowa[-len(koncowka):]) == koncowka:
                del slowa[-len(koncowka):]
                zmiana = True
                break
    return ' '.join(slowa)


@slad.wezel('Odsiew: czy to duplikat wysłanego')
def duplikat_wyslanego(r, wyslane):
    """Zwraca ID wysłanej oferty o tym samym tytule i pracodawcy albo None.

    D-2026-08-07-13: porównanie jest celowo ścisłe po normalizacji. Interpunkcja, spacje
    i przyrostki „Poland”/formy prawnej znikają, ale podobny tytuł nadal nie wystarcza.
    To ogranicza ryzyko skasowania dobrej, innej roli u tego samego pośrednika.
    """
    aktywne = dedup.klucze(ust.DANE, "odsiew_wyslane")
    koncowki = filtry_zrodla.wzorce(r).get('koncowki_firm')

    def klucze(w):
        adres = klucze_wiersza(w.get("Job ID"), w.get("Job URL"), None, None)
        tytul = _normalizuj_tytul(w.get("Job Title"))
        firma = _normalizuj_firme(w.get("Company"), koncowki)
        if tytul and firma:
            adres.add(f"ft:{firma}|{tytul}")
        return dedup.pasujace(adres, aktywne)

    szukane = klucze(r)
    if not szukane:
        slad.dane({"wynik": None, "powód": "brak aktywnych kluczy porównania", "reguła": "odsiew_wyslane"})
        return None
    for wyslana in wyslane:
        if str(wyslana.get('Status aplikacji') or '').strip().upper().startswith('WYSŁANE'):
            wspolne = szukane & klucze(wyslana)
            if wspolne:
                ident = wyslana.get('id')
                slad.dane({'reguła': 'odsiew_wyslane', 'klucze': wspolne, 'wynik': ident,
                           'powód': 'wspólny klucz z wysłaną ofertą'})
                return ident
    slad.dane({'reguła': 'odsiew_wyslane', 'klucze': szukane, 'wynik': None,
               'powód': 'brak wspólnych kluczy z wysłanymi ofertami'})
    return None


def firmy_z_listy(wpisy):
    wynik = []
    for wpis in wpisy:
        if wpis.startswith(PREFIKS):
            wynik.append(kompiluj(wpis))
        else:
            wynik.extend((rx, nazwa, '') for rx, nazwa in wzorce_osobno([wpis]))
    return wynik


def firmy_blokowane():
    """Kompiluje wspólną listę pracodawców z ustawień konta."""
    return firmy_z_listy(ust.FIRMY_BLOKOWANE)
