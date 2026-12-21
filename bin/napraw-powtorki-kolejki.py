#!/usr/bin/env python3
"""Przywraca oryginały pominięte przez kolejkę dnia, gdy ich kopie zatrzymał potok.

Domyślnie pokazuje plan w trybie tylko do odczytu. Zapis wymaga --wykonaj --kopia PLIK.
"""

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import stan as st
from automat.migracja_kanalu import numer_zatrzymanej_powtorki
from automat.wybor import DUPLIKAT_KOLEJKI

ZRODLO = "cv-match-140"
POWOD = "Przywrócono oryginał pominięty przez kolejkę dnia."


def do_przywrocenia(db):
    """Zwraca po jednym wpisie na oryginał wraz z numerami zatrzymanych kopii."""
    wynik = {}
    for tab, wiersz, powod in db.execute(
        "SELECT tab, wiersz, powod FROM aplikacje WHERE stan=? ORDER BY tab, wiersz",
        (st.ZATRZYMANA,),
    ):
        ref = numer_zatrzymanej_powtorki(powod)
        if not ref:
            continue
        klucz = tuple(map(int, ref.split("/")))
        if db.execute(
            "SELECT 1 FROM aplikacje WHERE tab=? AND wiersz=? AND stan=? AND powod=?",
            (*klucz, st.POMINIETA, DUPLIKAT_KOLEJKI),
        ).fetchone():
            wynik.setdefault(klucz, []).append(f"{tab}/{wiersz}")
    return wynik


def zapisz(db, baza, kopia, plan):
    # Osobne połączenie czyta zatwierdzony stan sprzed zmian. BEGIN IMMEDIATE
    # w połączeniu zapisującym blokuje innych piszących na czas kopii i naprawy.
    kopia.touch(mode=0o600, exist_ok=False)
    try:
        with closing(sqlite3.connect(f"{baza}?mode=ro", uri=True)) as zrodlo:
            with closing(sqlite3.connect(kopia)) as cel:
                zrodlo.backup(cel)
    except Exception:
        kopia.unlink()
        raise

    czas = st.teraz()
    db.executemany(
        "UPDATE aplikacje SET stan=?, powod=?, zrodlo=?, zmieniono=? WHERE tab=? AND wiersz=?",
        [(st.NOWA, POWOD, ZRODLO, czas, *klucz) for klucz in plan],
    )
    db.executemany(
        "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo) "
        "VALUES (?, ?, ?, 'przejscie', ?, ?, ?, ?)",
        [(czas, *klucz, st.POMINIETA, st.NOWA, POWOD, ZRODLO) for klucz in plan],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baza", type=Path, help="ścieżka do stan.db")
    parser.add_argument("--wykonaj", action="store_true", help="zapisz zmiany")
    parser.add_argument("--kopia", type=Path, help="nowy plik kopii zapasowej przed zapisem")
    args = parser.parse_args()
    if args.wykonaj and args.kopia is None:
        parser.error("--wykonaj wymaga podania --kopia")

    baza = args.baza.resolve().as_uri()
    try:
        with closing(sqlite3.connect(f"{baza}?mode={'rw' if args.wykonaj else 'ro'}", uri=True)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE" if args.wykonaj else "BEGIN")
                plan = do_przywrocenia(db)
                if args.wykonaj and plan:
                    zapisz(db, baza, args.kopia, plan)
    except (OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Błąd naprawy: {exc}\n")

    print(f"Do przywrócenia: {len(plan)}")
    for (tab, wiersz), kopie in sorted(plan.items()):
        print(f"{tab}/{wiersz} → {st.NOWA} (zatrzymane powtórki: {', '.join(kopie)})")
    if not args.wykonaj:
        print("Tryb na sucho. Baza bez zmian.")
    elif plan:
        print(f"Zapisano naprawę. Kopia bazy: {args.kopia}")


if __name__ == "__main__":
    main()
