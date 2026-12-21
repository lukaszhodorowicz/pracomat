#!/usr/bin/env python3
"""Wyczyść błędne kanały eRecruitera, aby kolejny zwiad ustalił kanał od nowa."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


_WARUNEK = "lower(kanal_url) LIKE '%erecruiter.pl/blog%'"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baza", type=Path, help="ścieżka do istniejącego pliku oferty.db")
    parser.add_argument("--zapisz", action="store_true", help="wyczyść kanal i kanal_url w znalezionych wierszach")
    args = parser.parse_args()
    try:
        tryb = "rw" if args.zapisz else "ro"
        uri = f"{args.baza.resolve().as_uri()}?mode={tryb}"
        with closing(sqlite3.connect(uri, uri=True)) as baza, baza:
            if args.zapisz:
                baza.execute("BEGIN IMMEDIATE")
            wiersze = baza.execute(
                f"SELECT tab, id, kanal, kanal_url FROM oferty WHERE {_WARUNEK} ORDER BY tab, id"
            ).fetchall()
            if args.zapisz:
                baza.execute(f"UPDATE oferty SET kanal = '', kanal_url = '' WHERE {_WARUNEK}")
    except sqlite3.Error as blad:
        parser.exit(1, f"Błąd bazy: {blad}\n")
    for tab, id_oferty, kanal, url in wiersze:
        print(f"{tab}/{id_oferty}: {kanal} ({url})")
    opis = "Wyczyszczone kanały" if args.zapisz else "Kanały do wyczyszczenia (próba na sucho)"
    print(f"{opis}: {len(wiersze)}")


if __name__ == "__main__":
    main()
