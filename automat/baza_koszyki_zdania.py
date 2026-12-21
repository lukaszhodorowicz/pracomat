"""Wybiera zdania z bazy faktów i nadaje im stałe klucze na potrzeby koszyków kompetencji."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from automat import baza_czytaj


def wybierz(wpisy: Iterable[dict]) -> list[dict]:
    """Zachowuje kolejność faktów z rdzenia i umiejętności, z pominięciem danych kontaktowych."""
    wybrane = []
    for wpis in wpisy:
        plik = PurePosixPath(wpis["plik"])
        if (
            len(plik.parts) == 2
            and plik.parts[0] in ("00-rdzen", "10-umiejetnosci")
            and plik.suffix == ".md"
            and plik.as_posix() != "00-rdzen/dane-kontaktowe.md"
            and wpis["znacznik"] == ""
        ):
            wybrane.append(wpis)
    return wybrane


def klucz(plik: str, tekst: str) -> str:
    """Klucz zdania niezależny od aktualnej numeracji w pliku."""
    return baza_czytaj.skrot_linii(f"{plik}\n{tekst}")


def zdania(dane: str | Path) -> list[dict]:
    """Zwraca zdania ponumerowane od 1, z kluczami zależnymi od pliku i treści."""
    wynik = []
    for nr, wpis in enumerate(wybierz(baza_czytaj.wpisy(dane)), start=1):
        plik, tekst = wpis["plik"], wpis["tresc"]
        wynik.append({
            "nr": nr,
            "id": f"{plik}:{wpis['nr']}",
            "klucz": klucz(plik, tekst),
            "plik": plik,
            "sekcja": wpis["sekcja"],
            "tekst": tekst,
        })
    return wynik


def zapisz_atomowo(cel: Path, tekst: str) -> None:
    """Zapisuje kompletny plik przed podmianą pod ścieżką docelową."""
    cel.parent.mkdir(parents=True, exist_ok=True)
    tymczasowy = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=cel.parent, prefix=f".{cel.name}.", suffix=".tmp", delete=False
    )
    sciezka = Path(tymczasowy.name)
    try:
        with tymczasowy:
            tymczasowy.write(tekst)
        sciezka.replace(cel)
    finally:
        sciezka.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dane", type=Path, help="katalog danych z podkatalogiem baza-nowa/")
    parser.add_argument("--pokaz", action="store_true", help="wypisz JSON na stdout bez zapisywania pliku")
    args = parser.parse_args(argv)
    dane = args.dane.expanduser()
    try:
        tekst = json.dumps(zdania(dane), ensure_ascii=False, indent=2) + "\n"
        if args.pokaz:
            print(tekst, end="")
        else:
            zapisz_atomowo(dane / "koszyki" / "zdania.json", tekst)
    except (baza_czytaj.BladBazy, OSError) as exc:
        print(f"błąd: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
