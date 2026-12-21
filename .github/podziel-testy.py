"""Rozdziela pliki pytest według szacowanego czasu wykonania."""

import os
import sys
from pathlib import Path
from statistics import median


def podziel_testy(repo: Path) -> list[list[str]]:
    czasy = {
        plik: float(sekundy)
        for plik, sekundy in (
            wiersz.split("\t")
            for wiersz in (repo / ".github/czasy-testow.tsv").read_text(encoding="utf-8").splitlines()
            if wiersz.strip()
        )
    }
    domyslny_czas = median(czasy.values()) if czasy else 1.0
    pliki = {
        plik.relative_to(repo).as_posix(): czasy.get(plik.relative_to(repo).as_posix(), domyslny_czas)
        for plik in (repo / "tests").rglob("test_*.py")
        if plik.is_file()
    }

    czesci: list[list[str]] = [[] for _ in range(6)]
    obciazenia = [0.0] * len(czesci)
    # Najdłuższe pliki przydzielamy najpierw. Remisy rozstrzygają ścieżka i numer części.
    for plik in sorted(pliki, key=lambda nazwa: (-pliki[nazwa], nazwa)):
        indeks = min(range(len(czesci)), key=obciazenia.__getitem__)
        czesci[indeks].append(plik)
        obciazenia[indeks] += pliki[plik]
    return [sorted(czesc) for czesc in czesci]


if __name__ == "__main__":
    pliki_czesci = podziel_testy(Path.cwd())[int(sys.argv[1]) - 1]
    if pliki_czesci:
        os.execv(sys.executable, [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *pliki_czesci])
