"""Składanie pełnego 30-polowego rekordu oferty etapu 1 z wiersza magazynu i kolumny `oferta_pola`.

Funkcje czyste, bez sieci i bez zapisu do magazynu. Dla wierszy z zapisanym JSON-em w `oferta_pola`
składają rekord z kolumn (`tab`/`id`, `zrodlo`, `url`, `opis`, `opis_znakow`) i pól JSON; dla wierszy
sprzed migracji (`stary`), pustych albo z bazy bez kolumny budują rekord z samych kolumn przez `ujednolic`.
"""

from __future__ import annotations

import json

from czujka.posrednik import portal_dla_adresu
from odsiew.oferta_format import POLA, dopelnij_z_wiersza, ujednolic
from odsiew.oferta_pensja import POLE as POLE_PENSJI_Z_LISTY, grupy_z_listy

POLE_OFERTA_POLA = "Oferta pola"
ZNACZNIK_STARY = "stary"
METODA_NIEUDANE = "Baza cv-match (pobranie nieudane:"
METODA_STARY = "Baza cv-match: oferta zebrana przed jednym formatem pól"

# 8 pól etapu 1 spoza 21 pól `oferta_format.POLA` -> wartość domyślna (str albo list).
_DODATKOWE = {
    "strona_firmy": "",
    "strona_firmy_zrodlo": "",
    "adres_aplikowania": "",
    "adres_aplikowania_zrodlo": "",
    "wymagania_kluczowe": list,
    "wymagania_mile": list,
    "wymagania_zrodlo": "",
    "wymagania_brak": "",
}
# 6 pól wynikających wprost z kolumn (nie trafiają do JSON `oferta_pola`); pensja z listy ofert (kolumny `salary`,
# `stawka_od`, `stawka_do`) stoi obok widełek strony, żeby oba źródła zostały (D-2026-12-16-09).
_Z_KOLUMN = {"oferta": 1, "zrodlo": 1, "url": 1, "opis": 1, "opis_znakow": 1, POLE_PENSJI_Z_LISTY: 1}

POLA_REKORDU = (*POLA, *_DODATKOWE, POLE_PENSJI_Z_LISTY)
POLA_OFERTA_JSON = tuple(p for p in POLA_REKORDU if p not in _Z_KOLUMN)

# Nazwa kolumny SQLite -> nazwa kolumny w wierszu odsiewu (Baserow).
_ALIASY = {
    "tytul": "Job Title",
    "firma": "Company",
    "lokalizacja": "Location",
    "salary": "Salary",
    "seniority": "Seniority Level",
    "employment_type": "Employment Type",
    "posted": "Posted",
    "url": "Job URL",
    "opis": "Job Description",
    "industry": "Industry type",
    "work_mode": "Work Mode",
    "stawka_od": "Stawka od",
    "stawka_do": "Stawka do",
    "oferta_pola": POLE_OFERTA_POLA,
    "job_id": "Job ID",
}


def _domyslna(pole: str):
    return [] if _DODATKOWE.get(pole) is list else ""


def _wartosc_pola(pole: str, wartosc):
    if _DODATKOWE.get(pole) is list:
        return list(wartosc) if isinstance(wartosc, (list, tuple)) else []
    return "" if wartosc is None else wartosc


def _surowa_wartosc(wiersz, klucze: set, klucz: str):
    if klucz in klucze:
        return wiersz[klucz]
    alias = _ALIASY.get(klucz)
    if alias and alias in klucze:
        return wiersz[alias]
    return None


def _normalizuj_wiersz(wiersz, tab=None) -> dict:
    klucze = set(wiersz.keys())
    tab_val = wiersz["tab"] if tab is None and "tab" in klucze else tab
    id_val = wiersz["id"] if "id" in klucze else ""
    wynik = {
        "tab": "" if tab_val is None else tab_val,
        "id": "" if id_val is None else id_val,
        "zrodlo": str(_surowa_wartosc(wiersz, klucze, "zrodlo") or ""),
    }
    for k in _ALIASY:
        v = _surowa_wartosc(wiersz, klucze, k)
        wynik[k] = v if k == "oferta_pola" else ("" if v is None else str(v))
    return wynik


def kolumny_wiersza(wiersz, tab=None) -> dict:
    """Wiersz magazynu albo odsiewu (klucze SQLite lub Baserow) jako słownik kolumn SQLite (`tab`, `id`, `zrodlo`, `url`…)."""
    return _normalizuj_wiersz(wiersz, tab=tab)


def zapis_z_bazy(wiersz) -> dict:
    """Surowe dane gałęzi „zapis z bazy” (`unifikacja.py:94-98`): tylko kolumny, bez `rodzaj_umowy`, `poziom`, `branza`."""
    kol = _normalizuj_wiersz(wiersz)
    return {"baza": {k: kol[k] for k in ("opis", "tytul", "firma", "lokalizacja", "work_mode", "salary", "posted")}}


def zrodlo_wiersza(wiersz) -> str:
    """Nazwa źródła bez przedrostka `czujka:`; bez kolumny `zrodlo` nazwa portalu z domeny adresu."""
    kol = _normalizuj_wiersz(wiersz)
    zrodlo = kol["zrodlo"].strip().casefold().removeprefix("czujka:").strip()
    if zrodlo:
        return zrodlo
    try:
        return portal_dla_adresu(kol["url"])
    except ValueError:
        return ""


def surowe_z_kolumn(wiersz) -> dict:
    """Surowe dane dla `ujednolic` zbudowane wyłącznie z kolumn wiersza (bez sieci).

    Dla LinkedIn (po kolumnie `zrodlo` albo domenie adresu URL) zwraca gałąź `linkedin`
    (`opis`, `work_mode`, `typ_zatrudnienia`, `seniority`, `branza`), dla pozostałych źródeł
    gałąź `baza` (jak w prototypie `unifikacja.py:94-98`).
    """
    kol = _normalizuj_wiersz(wiersz)
    if zrodlo_wiersza(kol) == "linkedin":
        return {
            "linkedin": {
                "opis": kol["opis"],
                "work_mode": kol["work_mode"],
                "typ_zatrudnienia": kol["employment_type"],
                "seniority": kol["seniority"],
                "branza": kol["industry"],
            }
        }
    return zapis_z_bazy(kol)


def spakuj_pola(rekord: dict) -> str:
    """Serializuje do JSON 24 pola etapu 1 przechowywane w kolumnie `oferta_pola` (bez kolumn głównych)."""
    dane = {p: _wartosc_pola(p, rekord.get(p)) for p in POLA_OFERTA_JSON}
    return json.dumps(dane, ensure_ascii=False)


def _rozpakuj_json(wartosc) -> dict | None:
    if isinstance(wartosc, dict):
        return wartosc
    tekst = str(wartosc or "").strip()
    if not tekst or tekst == ZNACZNIK_STARY:
        return None
    try:
        dane = json.loads(tekst)
    except ValueError:
        return None
    return dane if isinstance(dane, dict) else None


def zapisane_pola(wiersz) -> dict | None:
    """Pola rekordu z magazynu, wraz z kluczami spoza aktualnego schematu."""
    return _rozpakuj_json(_surowa_wartosc(wiersz, wiersz.keys(), "oferta_pola"))


def zapisano_pola(wiersz) -> bool:
    """Czy wiersz ma już rekord w jednym formacie pól."""
    return zapisane_pola(wiersz) is not None


def po_nieudanym_pobraniu(wiersz) -> bool:
    """Czy zapisany rekord jest zapisem zastępczym po nieudanym pobraniu (ponawianym, póki opis jest krótki)."""
    dane = zapisane_pola(wiersz) or {}
    return str(dane.get("metoda_pobrania") or "").startswith(METODA_NIEUDANE)


def rekord_ujednolicony(wiersz, tab=None) -> dict:
    """Składa pełny 30-polowy rekord etapu 1 z wiersza magazynu i `oferta_pola` (bez sieci i bez zapisu).

    Dla wiersza z `oferta_pola` równym `stary`, pustym albo z bazy bez tej kolumny buduje rekord z samych
    kolumn przez `ujednolic` na `surowe_z_kolumn(wiersz)` z metodą `METODA_STARY` i pustymi polami adresów
    oraz wymagań. Tryb pracy uzupełnia kolumna `work_mode`, także w rekordach zapisanych bez niej.
    """
    kol = _normalizuj_wiersz(wiersz, tab=tab)
    dane = _rozpakuj_json(kol["oferta_pola"])
    if dane is None:
        opis, rekord = ujednolic(kol, METODA_STARY, surowe_z_kolumn(kol))
        rekord.update(opis=opis, opis_znakow=len(opis))
        for p in _DODATKOWE:
            rekord[p] = _domyslna(p)
        rekord[POLE_PENSJI_Z_LISTY] = grupy_z_listy(kol)
        return rekord
    opis = kol["opis"]
    bazowe = {
        "oferta": f"{kol['tab']}/{kol['id']}" if kol["tab"] != "" else str(kol["id"]),
        "zrodlo": kol["zrodlo"].replace("czujka:", ""),
        "url": kol["url"],
        "opis": opis,
        "opis_znakow": len(opis),
        POLE_PENSJI_Z_LISTY: grupy_z_listy(kol),
    }
    rekord = {
        p: bazowe[p] if p in bazowe else _wartosc_pola(p, dane.get(p))
        for p in POLA_REKORDU
    }
    dopelnij_z_wiersza(rekord, kol)
    return rekord
