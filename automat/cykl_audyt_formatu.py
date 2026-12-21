"""Krok cyklu „audyt_formatu”: kontrola spójności pól ofert w bazie i zapis wyniku w Dzienniku cyklu."""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

from automat import kryteria
from odsiew import audyt_formatu


def _kandydat(cykl) -> dict:
    sc = (cykl.kon.dane.get("sciezki") or {}).get("kandydat") if cykl.kon is not None else None
    sciezka = Path(sc).expanduser() if sc else Path(cykl.a.config).expanduser().parent / "kandydat.toml"
    return kryteria.wczytaj_kandydata(sciezka)


def _okno_od(cykl) -> str:
    try:
        godzin = int(cykl.okno_godzin())
    except (OSError, ValueError, AttributeError):
        godzin = 24
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=godzin)).strftime("%Y-%m-%dT%H:%M:%SZ")


def krok_cyklu(cykl, *, od: str | None = None) -> tuple[str, int, str]:
    """Audytuje świeże oferty w SQLite (tylko odczyt); zgubione pole włączonego kryterium daje `ostrzezenie`."""
    if cykl.kon is None or cykl.kon.dane.get("magazyn") != "sqlite":
        return ("na_sucho" if cykl.a.na_sucho else "ok"), 0, "brak bazy SQLite"
    plik = Path((cykl.kon.dane.get("sqlite") or {}).get("plik") or "").expanduser()
    if not plik.is_file():
        return ("na_sucho" if cykl.a.na_sucho else "ok"), 0, "brak bazy ofert"
    granica = _okno_od(cykl) if od is None else od
    try:
        wynik = audyt_formatu.audytuj_baze(plik, tabele=cykl.kon.tabele, od=granica, kandydat=_kandydat(cykl))
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return ("na_sucho" if cykl.a.na_sucho else "ok"), 0, "brak tabeli ofert"
        raise
    uwagi = audyt_formatu.podsumowanie_linia(wynik)
    if wynik["ostrzezenia"]:
        return "ostrzezenie", audyt_formatu.KOD_OSTRZEZENIA, uwagi
    return ("na_sucho" if cykl.a.na_sucho else "ok"), 0, uwagi
