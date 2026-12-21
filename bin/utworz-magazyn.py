#!/usr/bin/env python3
"""Zakłada pusty magazyn ofert SQLite (plik z `[sqlite] plik` w automat.toml), żeby pierwszy cykl na świeżej instalacji nie padał na braku pliku."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import konfiguracja  # noqa: E402
from automat.magazyn_sqlite import MagazynSqlite  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="automat.toml (albo zmienna CV_MATCH_CONFIG)")
    a = ap.parse_args(argv)
    try:
        kon = konfiguracja.wczytaj(a.config)
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    if kon.dane["magazyn"] != "sqlite":
        print("magazyn = baserow: nic do założenia", file=sys.stderr)
        return 2
    m = MagazynSqlite(kon)
    istnial = Path(m.plik).expanduser().is_file()
    m._db(utworz=True)
    m.zamknij()
    print(f"magazyn {'już istnieje' if istnial else 'założony'}: {Path(m.plik).expanduser()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
