"""Odczyt plików tematów z numerami linii dla wyszukiwarki faktów."""

import os
import pathlib
import sys

_KORZEN = pathlib.Path(__file__).resolve().parents[3]
if str(_KORZEN) not in sys.path:
    sys.path.insert(0, str(_KORZEN))

from automat import baza_czytaj as bc  # noqa: E402


def czytaj_baze(repo):
    dane = pathlib.Path(os.environ.get("CV_MATCH_DANE") or pathlib.Path(repo) / "dane").expanduser()
    try:
        pliki = bc.pliki_bazy(dane)
    except bc.BladBazy:
        sys.exit(f"BLAD: brak bazy faktów {dane / bc.BAZA}")
    wpisy = [
        (f"{plik.parent.name}/{plik.name}", nr, linia)
        for plik in pliki
        for nr, linia in enumerate(plik.read_text(encoding="utf-8").splitlines(), 1)
    ]
    if not wpisy:
        sys.exit(f"BLAD: pusta baza faktów {dane / bc.BAZA}")
    return wpisy
