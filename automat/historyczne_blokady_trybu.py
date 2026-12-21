"""Odczyt historycznych powodów triażu przy zamykaniu pytań o tryb pracy."""

import re

from odsiew import tryb_zapis
from odsiew.wzorce import szukaj


# Samodzielne etykiety już zapisanych blokad w polu „Powód odsiewu”.
_ETYKIETY_TRYBU = {
    'tryb', 'tryb pracy', 'brak potwierdzenia trybu pracy', 'brak informacji o trybie pracy',
    tryb_zapis.POWOD_NIEPOTWIERDZENIA.casefold(),
}

# Składnia pola ZADANIE w historycznych decyzjach triażu. Rozpoznajemy pytanie
# o możliwość wykonywania roli, miejsce lub godziny wykonywania pracy.
_DAWNE_ZADANIE_TRYBU = re.compile(
    r'(?:zapytaj rekrutera|sprawdź (?:na stronie|stronę) kariery)[^,]*, '
    r'(?:czy (?:poza [^,]+ )?(?:'
    r'(?:ta |tę |to )?(?:rola|rolę|stanowisko|zlecenie|elastyczny model|wszystkie obowiązki [^,]+) '
    r'(?:dopuszcza |można (?:wykonywać|realizować) |jest w pełni )'
    r'|na tym stanowisku można pracować )'
    r'|w jakich godzinach czasu polskiego pracownik musi być dostępny)'
)
_DALSZE_ZADANIE = re.compile(r'[.!?;]|\b(?:i|oraz) czy\b')


def _etykieta_trybu(linia):
    naglowek, _, tresc = linia.partition(':')
    etykieta = tresc if naglowek.strip().casefold() == 'blokada' else linia
    return etykieta.strip().rstrip('.').casefold() in _ETYKIETY_TRYBU


def pozostale_blokady(powod, *, worek_trybu):
    """Usuń zapis blokady trybu wraz z jego cytatem i zadaniem."""
    pozostale, blokada_trybu = [], False
    linie = powod.splitlines()
    naglowki = [linia.partition(':')[0].strip().casefold() for linia in linie]
    if worek_trybu and (koniec := _koniec_dawnego_powodu(linie, naglowki)):
        linie, naglowki = linie[koniec:], naglowki[koniec:]
        powod = '\n'.join(linie).strip()
    for linia, naglowek in zip(linie, naglowki):
        if linia.strip() and naglowek not in ('cytat', 'zadanie'):
            blokada_trybu = _etykieta_trybu(linia)
        if not blokada_trybu:
            pozostale.append(linia)
    if len(pozostale) == len(linie):
        return powod
    return '\n'.join(pozostale).strip()


def _koniec_dawnego_powodu(linie, naglowki):
    """Zwróć indeks za historycznym zapisem opis + cytat + zadanie."""
    if naglowki[1:2] != ['cytat'] or naglowki[0] == 'blokada' or 'zadanie' not in naglowki:
        return 0
    koniec = naglowki.index('zadanie')
    if any(n in ('blokada', 'cytat') for n in naglowki[2:koniec]):
        return 0
    zadanie = linie[koniec].partition(':')[2].strip().rstrip('.?').casefold()
    pytanie = _DAWNE_ZADANIE_TRYBU.match(zadanie)
    if pytanie and not _DALSZE_ZADANIE.search(zadanie, pytanie.end()):
        return koniec + 1
    if (
        zadanie == 'sprawdź, czy rolę można wykonywać zdalnie'
        and not szukaj('blokada_3b', linie[0])
    ):
        return koniec + 1
    return 0
