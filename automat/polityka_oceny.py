"""Kryteria punktacji dopasowania z koszyków i ustawienia oceny konta."""

import os
import tomllib
from pathlib import Path

NAZWY_KRYTERIOW = {
    "Stanowisko": "stanowisko",
    "Tryb pracy": "tryb_pracy",
    "Forma umowy": "forma_umowy",
    "Stawka": "stawka",
}


DOMYSLNE = {
    "uzyj_oceny_dubla": True,
    "kryteria_mapy": list(NAZWY_KRYTERIOW),
    "waga_kluczowy": 3,
    "waga_mile_widziany": 1,
    "wartosc_czesciowo": 0.5,
}

WAGI_WYMOGOW = {"kluczowy": DOMYSLNE["waga_kluczowy"], "mile_widziany": DOMYSLNE["waga_mile_widziany"]}
WARTOSC_CZESCIOWO = DOMYSLNE["wartosc_czesciowo"]


def wczytaj_dane_konta(kon=None, obok_czujki=None):
    """Czyta odsiew.toml wskazany przez konto."""
    plik = os.environ.get("CV_MATCH_ODSIEW")
    if hasattr(kon, "katalog") or os.environ.get("CV_MATCH_CONFIG"):
        from automat import konfiguracja, ustawienia_schemat

        konto = kon if hasattr(kon, "katalog") else konfiguracja.wczytaj()
        plik = ustawienia_schemat.sciezki_plikow(konto)["O"]
    if not plik and obok_czujki is not None:
        plik = Path(obok_czujki).with_name("odsiew.toml")
    if not plik or not Path(plik).expanduser().exists():
        return {}
    with Path(plik).expanduser().open("rb") as f:
        return tomllib.load(f)


def wczytaj_konto(kon=None):
    """Ustawienia punktacji dopasowania z konta."""
    return ustawienia(wczytaj_dane_konta(kon))


def ustawienia(dane):
    """Łączy zapisane wartości z domyślnymi; nieznane klucze ze starych plików konta są pomijane."""
    ocena = dane.get("ocena", {})
    return {
        "uzyj_oceny_dubla": ocena.get("uzyj_oceny_dubla", DOMYSLNE["uzyj_oceny_dubla"]),
        "kryteria_mapy": ocena.get("kryteria_mapy", DOMYSLNE["kryteria_mapy"]),
        **{k: ocena.get(k, DOMYSLNE[k]) for k in ("waga_kluczowy", "waga_mile_widziany", "wartosc_czesciowo")},
    }


def punktacja_wymogow(dane):
    """Wagi wymogów i wartość oceny ⚠️ z konta jako argumenty `ocena_wymogow.ocen`."""
    ocena = ustawienia(dane)
    return {
        "wagi": {"kluczowy": ocena["waga_kluczowy"], "mile_widziany": ocena["waga_mile_widziany"]},
        "wartosc_czesciowo": ocena["wartosc_czesciowo"],
    }
