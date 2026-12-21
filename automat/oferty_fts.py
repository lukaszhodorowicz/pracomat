"""Lokalny indeks opisów, aktualizowany w tej samej transakcji co magazyn."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from automat import oferty_magazyn

SCHEMAT = (
    "CREATE VIRTUAL TABLE oferty_fts USING fts5(opis, content='oferty', content_rowid='rowid')",
    """CREATE TRIGGER oferty_fts_ai AFTER INSERT ON oferty BEGIN
       INSERT INTO oferty_fts(rowid, opis) VALUES (new.rowid, new.opis);
       END""",
    """CREATE TRIGGER oferty_fts_ad AFTER DELETE ON oferty BEGIN
       INSERT INTO oferty_fts(oferty_fts, rowid, opis) VALUES ('delete', old.rowid, old.opis);
       END""",
    """CREATE TRIGGER oferty_fts_au AFTER UPDATE OF opis ON oferty
       WHEN old.opis IS NOT new.opis BEGIN
       INSERT INTO oferty_fts(oferty_fts, rowid, opis) VALUES ('delete', old.rowid, old.opis);
       INSERT INTO oferty_fts(rowid, opis) VALUES (new.rowid, new.opis);
       END""",
    "INSERT INTO oferty_fts(oferty_fts) VALUES ('rebuild')",
)


def _jest(db) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE name = 'oferty_fts'").fetchone() is not None


def przygotuj(db) -> None:
    if _jest(db):
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not _jest(db):
            for sql in SCHEMAT:
                db.execute(sql)


def przygotuj_plik(kon) -> None:
    """Uzupełnia indeks istniejącego magazynu przy starcie panelu."""
    if kon.dane.get("magazyn") != "sqlite":
        return
    plik = str((kon.dane.get("sqlite") or {}).get("plik") or "")
    sciezka = Path(plik).expanduser()
    if plik in ("", ":memory:") or not sciezka.is_file():
        return
    with closing(sqlite3.connect(f"{sciezka.resolve().as_uri()}?mode=rw", uri=True, timeout=30)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'oferty'").fetchone():
            przygotuj(db)


def klucze(kon, zapytanie: str) -> set[tuple[int, int]]:
    slowa = re.findall(r"[^\W_]+", zapytanie)
    db = oferty_magazyn._polacz(kon)
    if db is None:
        return set()
    with closing(db):
        fraza = " AND ".join(f'"{slowo}"' for slowo in slowa)
        if not fraza:
            return set()
        return {(r["tab"], r["id"]) for r in db.execute(
            "SELECT tab, id FROM oferty JOIN oferty_fts ON oferty.rowid = oferty_fts.rowid "
            "WHERE oferty_fts MATCH ?", (fraza,)
        )}
