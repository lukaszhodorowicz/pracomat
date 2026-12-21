"""Odczyt i zapis JSON wymogów oraz wybór ofert z nieaktualnym wynikiem."""

import json
from collections.abc import Callable, Iterable, Mapping

from automat.magazyn_wspolne import POLA_ODSIEWU
from odsiew.oferta_rekord import zapisano_pola
from odsiew.wymogi_wynik import STAN_OK

_KOLUMNA = POLA_ODSIEWU["wymogi"]


def odczytaj(wiersz) -> dict | None:
    """Czyta wynik z wiersza odsiewu lub panelu, także sprzed migracji."""
    klucze = wiersz.keys()
    klucz = _KOLUMNA if _KOLUMNA in klucze else "wymogi"
    if klucz not in klucze or not wiersz[klucz]:
        return None
    try:
        wynik = json.loads(wiersz[klucz])
    except (TypeError, ValueError):
        return None
    return wynik if isinstance(wynik, dict) else None


def wpis(wynik: dict) -> dict:
    """Pola do dołączenia do wpisu z identyfikatorem dla `zapisz_odsiew`."""
    return {_KOLUMNA: json.dumps(wynik, ensure_ascii=False)}


def do_zrobienia(
    wiersze: Iterable[Mapping], wersja_zapytania: str, hash_wejscia: Callable[[Mapping], str],
    *, bez_kopii: bool = False,
) -> list:
    """Z ofert po odsiewie wybiera ujednolicone wiersze wymagające przeliczenia.

    `hash_wejscia(wiersz)` oblicza hash bieżącego tekstu dla modelu. Z `bez_kopii=True` wybiera także
    oferty, których wynik wymogów pochodzi z kopii (`skopiowano_z`).
    """
    wybrane = []
    for wiersz in wiersze:
        if not zapisano_pola(wiersz):
            continue
        wynik = odczytaj(wiersz) or {}
        if (
            wynik.get("stan") != STAN_OK
            or wynik.get("wersja_zapytania") != wersja_zapytania
            or wynik.get("hash_wejscia") != hash_wejscia(wiersz)
            or (bez_kopii and bool(wynik.get("skopiowano_z")))
        ):
            wybrane.append(wiersz)
    return wybrane
