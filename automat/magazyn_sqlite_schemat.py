"""Schemat tabeli `oferty` magazynu SQLite oraz dokładanie brakujących kolumn w istniejących plikach bazy.

Wydzielone z `automat/magazyn_sqlite.py`. Kolumna `oferta_pola` (JSON z polami etapu 1) jest tylko w SQLite;
przy pierwszym otwarciu istniejącej bazy do zapisu `_uzupelnij_kolumny` dokłada ją i w tej samej transakcji
oznacza wszystkie obecne wiersze znacznikiem `stary`, natomiast nowa baza i późniejsze oferty mają ją pustą.
"""

from __future__ import annotations

import sqlite3

from automat.magazyn_wspolne import KOLUMNY_ODSIEWU_SKRYPT, POLA_CZUJKI, POLA_ODSIEWU
from odsiew.oferta_rekord import ZNACZNIK_STARY

KLUCZ_OFERTA_POLA = "oferta_pola"
# Klucz w kodzie automatu -> kolumna SQLite (reszta kluczy ma kolumnę o tej samej nazwie).
KOLUMNA = {
    "ocena": "ocena_wstepna", "status": "status_aplikacji",
    "dopasowanie": POLA_ODSIEWU["dopasowanie"],
}


def identyfikator(nazwa: str) -> str:
    """Cytuje nazwę kolumny w SQL, także gdy zawiera spacje."""
    return '"' + nazwa.replace('"', '""') + '"'


KOLUMNY_TEKSTOWE = (
    *POLA_CZUJKI,
    *POLA_ODSIEWU,
    "work_mode",
    "pobrano",
    "stawka_od",
    "stawka_do",
    "status",
    "zrodlo",
    "status_zrodlo",
    KLUCZ_OFERTA_POLA,
    *KOLUMNY_ODSIEWU_SKRYPT,
)
SCHEMAT = (
    "CREATE TABLE IF NOT EXISTS oferty (tab INTEGER NOT NULL, id INTEGER NOT NULL, "
    + ", ".join(
        f"{identyfikator(KOLUMNA.get(k, k))} TEXT NOT NULL DEFAULT ''" for k in KOLUMNY_TEKSTOWE
    )
    + ", PRIMARY KEY (tab, id))",
    "CREATE INDEX IF NOT EXISTS oferty_status ON oferty (status_aplikacji)",
    "CREATE INDEX IF NOT EXISTS oferty_job_id ON oferty (job_id)",
    "CREATE INDEX IF NOT EXISTS oferty_url ON oferty (url)",
)
WSTAW = "INSERT {tryb} INTO oferty (tab, id, {kol}) VALUES (?, ?, {znaki})"


def _kol(klucz: str) -> str:
    return KOLUMNA.get(klucz, klucz)


def _uzupelnij_kolumny(db: sqlite3.Connection) -> None:
    """Dokłada kolumny, których brak w pliku założonym starszym schematem (np. stawka_od, oferta_pola).

    Gdy dokłada `oferta_pola` do istniejącej tabeli, w tej samej transakcji oznacza wszystkie istniejące
    wiersze znacznikiem `stary`, żeby późniejsze oferty (z pustą kolumną) były odróżnialne od archiwalnych.
    """
    jest = {r[1] for r in db.execute("PRAGMA table_info(oferty)")}
    kolumny = tuple(map(_kol, KOLUMNY_TEKSTOWE))
    if jest.issuperset(kolumny):
        return
    wlasna = not db.in_transaction
    if wlasna:
        db.execute("BEGIN IMMEDIATE")
    try:
        # Inny proces mógł wykonać migrację, gdy czekaliśmy na blokadę zapisu.
        jest = {r[1] for r in db.execute("PRAGMA table_info(oferty)")}
        for kol in kolumny:
            if kol in jest:
                continue
            db.execute(f"ALTER TABLE oferty ADD COLUMN {identyfikator(kol)} TEXT NOT NULL DEFAULT ''")
            if kol == KLUCZ_OFERTA_POLA:
                db.execute("UPDATE oferty SET oferta_pola = ?", (ZNACZNIK_STARY,))
    except BaseException:
        if wlasna:
            db.rollback()
        raise
    if wlasna:
        db.commit()
