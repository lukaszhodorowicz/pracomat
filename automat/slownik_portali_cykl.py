"""Słownik portali po biegu czujki: opisy wszystkich portali z `PORTALE`, tytuły i podziały pobranych ofert, a raz
w tygodniu pełne listy podziałów z portali (`slownik_portali_tydzien`).

Woła go krok czujki cyklu (`cykl_etap_czujka`) i samodzielna czujka (`czujka.uruchom`). Błąd słownika (baza, portal)
kończy się ostrzeżeniem w wydruku: bieg czujki i cykl idą dalej.
"""

from __future__ import annotations

import datetime
import sqlite3
import sys
from pathlib import Path

from automat import slownik_portali as sp, slownik_portali_tydzien as spt
from czujka.zrodla import PORTALE


def opisy(portale: dict | None = None, ustawienia: dict | None = None) -> dict:
    """{portal: OPIS} wszystkich modułów źródeł (moduł bez opisu daje pusty wpis, test go wykrywa).

    Portal, którego zawężenie do pracy zdalnej zależy od ustawień (funkcja modułu `zdalna_z_ustawien`, np. tryb listingu
    LinkedIna), dostaje wartość z `ustawienia` ({portal: ustawienia portalu}); bez ustawień tego portalu `zdalna` = None,
    więc zapis zostawia wartość z ostatniego biegu, który je znał (a w pustym słowniku: nie zawęża).
    """
    wynik = {}
    for nazwa, modul in (PORTALE if portale is None else portale).items():
        o = dict(getattr(modul, "OPIS", None) or {})
        if callable(getattr(modul, "zdalna_z_ustawien", None)):
            o["zdalna"] = bool(modul.zdalna_z_ustawien(ustawienia[nazwa])) if nazwa in (ustawienia or {}) else None
        wynik[nazwa] = o
    return wynik


def po_biegu_czujki(plik, wyniki: list, *, http=None, posrednicy: dict | None = None, ustawienia: dict | None = None,
                    teraz: datetime.datetime | None = None, pobierz: dict | None = None, magazyn_sqlite: bool = False) -> str:
    """Zapisuje opisy i próbki ofert z `wyniki`; z `http` także tygodniowe listy. Zwraca jedno zdanie do dziennika.

    Plik bazy powstaje, gdy go jeszcze nie ma (świeża instalacja, bieg bez przyjętych ofert): słownik ma wtedy wszystkie
    portale i próbki pobranych ofert, a tygodniowe listy idą jak zwykle. Gdy to plik magazynu SQLite (`magazyn_sqlite`),
    najpierw powstaje pusty magazyn ofert (jak przy instalacji), żeby kolejne kroki widziały zwykłą bazę bez ofert.
    `ustawienia` to {portal: ustawienia portalu}.
    """
    if not plik:
        return ""
    try:
        if magazyn_sqlite and not Path(plik).expanduser().is_file():
            _zaloz_magazyn(plik)
        db = sp.otworz(plik)
    except (sqlite3.Error, OSError) as e:
        print(f"UWAGA: słownik portali nie zapisany: {e}", file=sys.stderr)
        return ""
    try:
        sp.zapisz_opisy(db, opisy(ustawienia=ustawienia))
        ofert = sp.dopisz_z_ofert(db, {w.portal: list(getattr(w, "probka", None) or []) for w in wyniki}, teraz)
        zdanie = f"słownik portali: {ofert} ofert"
        if http is not None:
            listy = spt.odswiez(db, http, teraz=teraz, posrednicy=posrednicy, pobierz=pobierz)
            if listy:
                zdanie += "; listy podziałów: " + ", ".join(f"{p} {n}" for p, n in listy.items())
        return zdanie
    except (sqlite3.Error, OSError) as e:
        print(f"UWAGA: słownik portali nie zapisany: {e}", file=sys.stderr)
        return ""
    finally:
        db.close()


def _zaloz_magazyn(plik) -> None:
    """Pusty magazyn ofert SQLite w `plik` (to samo co `instaluj.zaloz_magazyn`)."""
    from automat.magazyn_sqlite import MagazynSqlite  # noqa: PLC0415 — tylko na świeżej instalacji

    m = MagazynSqlite(None, plik=str(Path(plik).expanduser()))
    try:
        m._db(utworz=True)
    finally:
        m.zamknij()


POLA_OPISU = ("sposob", "jezyk", "zdalna", "pole_podzialu", "lista_podzialow", "opis")
SPOSOBY = ("stanowisko", "fraza", "podzial", "bez_wyszukiwania")


def braki_opisow(portale: dict | None = None) -> list[str]:
    """Portale bez pełnego `OPIS` (brak modułowego opisu, brak pola, pusty opis albo nieznany sposób szukania)."""
    braki = []
    for nazwa, o in opisy(portale).items():
        if any(p not in o for p in POLA_OPISU) or not str(o.get("opis") or "").strip() or o.get("sposob") not in SPOSOBY:
            braki.append(nazwa)
    return braki
