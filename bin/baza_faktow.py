"""Odczyt bazy faktów dla skryptów oceny CV."""

import os
import sys
from pathlib import Path

KORZEN = Path(__file__).resolve().parent.parent
if str(KORZEN) not in sys.path:
    sys.path.insert(0, str(KORZEN))


from automat import baza_czytaj, baza_tekst  # noqa: E402

DANE = Path(os.environ.get("CV_MATCH_DANE") or KORZEN / "dane").expanduser()  # katalog z bazą faktów (konfiguracja: [sciezki] dane)
NOWA = DANE / "baza-nowa"

_KATALOGI = ("00-rdzen", "10-umiejetnosci", "20-bank")


class BrakBazy(FileNotFoundError):
    """Brak katalogu bazy faktów albo plików w nim: zamiast pustego tekstu, na którym model oceniałby z niczego."""


def wczytaj_nowa() -> str:
    try:
        return baza_tekst.wczytaj(NOWA.parent)
    except baza_czytaj.BladBazy as e:
        raise BrakBazy(f"brak bazy faktów kandydata: {NOWA}") from e


def wczytaj(tryb: str | None = None) -> str:
    if tryb not in (None, "nowa"):
        raise ValueError(f"baza_faktow: nieznany tryb {tryb!r}")
    return wczytaj_nowa()


def dodaj_argument(parser):
    parser.add_argument("--baza", choices=["nowa"], help="baza faktów kandydata")


def opis(tryb=None) -> str:
    tekst = wczytaj(tryb)
    kb = len(tekst.encode("utf-8")) // 1000
    liczba = sum(1 for k in _KATALOGI for p in (NOWA / k).glob("*.md") if p.name != "README.md")
    return f"baza faktów: {liczba} plików, {kb} kB"
