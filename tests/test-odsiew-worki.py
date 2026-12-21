#!/usr/bin/env python3
"""Kontrola przejściowa po usunięciu starego nocnego odsiewu (`odsiew-nocny.py`).

Wersja `.github/testy.sh` z tej zmiany nie wywołuje już tego pliku, ale kolejka scaleń
uruchamia `.github/testy.sh` z gałęzi `main` do czasu scalenia tej zmiany. Plik pilnuje,
że stare skrypty zostały usunięte, a ich rolę pełni pakiet `odsiew/`. Po scaleniu
`.github/testy.sh` do `main` ten plik można usunąć.
"""

from pathlib import Path
import sys

KORZEN = Path(__file__).resolve().parent.parent

USUNIETE = (
    "bin/odsiew-nocny.py",
    "vps/odsiew-nocny.py",
    "vps/cv-odsiew.service",
    "vps/cv-odsiew.timer",
    "bin/ocen-oferte.py",
    "bin/ocena-run.py",
    "bin/bench-odsiew.py",
    "bin/ponow-triaz.py",
)

ZASTEPCZE = (
    "odsiew/bramki.py",
    "odsiew/worek.py",
    "odsiew/przebieg.py",
    "odsiew/uruchom.py",
)


def main() -> int:
    bledy = []
    for rel in USUNIETE:
        if (KORZEN / rel).exists():
            bledy.append(f"stary plik nadal istnieje: {rel}")
    for rel in ZASTEPCZE:
        if not (KORZEN / rel).is_file():
            bledy.append(f"brak modułu zastępczego: {rel}")
    if bledy:
        print("BŁĘDY:")
        for b in bledy:
            print(" ", b)
        return 1
    print("OK  stare skrypty odsiewu usunięte, pakiet odsiew/ kompletny")
    print("\nWSZYSTKO PRZESZŁO")
    return 0


if __name__ == "__main__":
    sys.exit(main())
