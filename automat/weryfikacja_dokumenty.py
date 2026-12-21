"""Kolejność przeszukiwania dokumentów teczki przy stosowaniu rozstrzygnięć."""

from pathlib import Path
from typing import Iterator

from automat.kroki_pisanie import plik_odpowiedzi


def sciezka_dokumentu(k, decyzja: dict) -> Path | None:
    """Zwraca ścieżkę dokumentu wskazanego przez decyzję."""
    cv = "cv-dopasowane.html" if (k.kat / "cv-dopasowane.html").is_file() else "cv-dopasowane.md"
    nazwa = {"CV": cv, "list": "list-motywacyjny.md", "odpowiedzi": decyzja.get("plik") or plik_odpowiedzi(k)}
    return k.kat / plik if (plik := nazwa.get(decyzja.get("dokument"))) else None


def dokumenty_do_sprawdzenia(k, decyzja: dict) -> Iterator[Path]:
    """Dla bieżącej decyzji sprawdza wskazany dokument, a następnie pozostałe."""
    przypisany = sciezka_dokumentu(k, decyzja)
    pozostale = () if decyzja.get("przeniesione") else (
        sciezka_dokumentu(k, {"dokument": "CV"}), k.kat / "list-motywacyjny.md",
        k.kat / "jak-aplikowac.md", k.kat / plik_odpowiedzi(k),
    )
    for sciezka in dict.fromkeys((przypisany, *pozostale)):
        if sciezka and sciezka.is_file():
            yield sciezka
