"""Katalog bazy faktów kandydata (`[sciezki] dane`, `baza-nowa/` w środku) i sprawdzenie, że istnieje, zanim ruszy model."""

from __future__ import annotations

from pathlib import Path

from automat.konfiguracja import BladKonfiguracji

PODKATALOGI = ("00-rdzen", "10-umiejetnosci", "20-bank")


def katalog(sciezki: dict, repo) -> Path:
    """Bezwzględny katalog danych: `[sciezki] dane` (względny liczy się od repozytorium), domyślnie `dane/` w repozytorium."""
    return (Path(repo) / Path(sciezki.get("dane") or "dane").expanduser()).resolve()


def sprawdz(sciezki: dict, repo) -> Path:
    """Zwraca katalog danych; brak `<dane>/baza-nowa/` z choćby jednym plikiem .md to BladKonfiguracji z nazwą katalogu."""
    baza = katalog(sciezki, repo) / "baza-nowa"
    if not any(next(baza.glob(f"{p}/*.md"), None) for p in PODKATALOGI):
        raise BladKonfiguracji(
            f"brak bazy faktów kandydata: {baza} (ustaw [sciezki] dane w automat.toml; wzór: dane/przyklad)"
        )
    return baza.parent
