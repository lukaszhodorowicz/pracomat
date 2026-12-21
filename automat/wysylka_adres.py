"""Prawdziwy adres formularza oferty: kanał z teczki albo formularz pracodawcy z dowodów wysyłki na Pracuj.pl.

Gdy kanałem jest Pracuj.pl, o formularzu pracodawcy mówią dowody poprzednich biegów, od najnowszego:
`_wysylka/<data>-<tryb>/wynik.json` (pole `pracuj_formularz_pracodawcy`), a w dowodach sprzed tego pola zapisana
strona `strona.html` (ekran pośredni albo ogłoszenie), na końcu dowody zadań w stan.db. Liczą się wszystkie
zadania oferty, także gdy ostatnie zamknięto bez przyjęcia i bez dowodu. Kanał spoza Pracuj.pl zostaje bez zmian.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from automat import pracuj_aplikacja as pa
from automat.stan_wysylki import Wysylki

KATALOG_DOWODOW = "_wysylka"
POLE = "pracuj_formularz_pracodawcy"


def do_wysylki(kat: Path | None) -> dict:
    """`do-wysylki.json` teczki; pusty słownik, gdy go nie ma albo jest nieczytelny."""
    try:
        d = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8")) if kat else {}
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _z_dowodu(dowod) -> str:
    zew = dowod.get(POLE) if isinstance(dowod, dict) else None
    return str(zew.get("adres") or "").strip() if isinstance(zew, dict) else ""


@lru_cache(maxsize=256)
def _z_pliku(plik: str, zmieniono: int, rozmiar: int) -> str | None:
    """Adres z jednego pliku dowodu; "" = formularz Pracuj.pl, None = plik o tym nie mówi. Klucz pamięci: plik i jego zmiana."""
    try:
        tekst = Path(plik).read_text(encoding="utf-8", errors="replace")
        if plik.endswith(".json"):
            return _z_dowodu(json.loads(tekst)) or None
    except (OSError, ValueError):
        return None
    sposob = pa.sposob(tekst)
    return None if sposob is None else sposob["adres"]


def _z_teczki(kat: Path | None) -> str | None:
    """Odpowiedź najnowszego dowodu w teczce, który mówi o sposobie aplikowania."""
    try:
        biegi = sorted((kat / KATALOG_DOWODOW).iterdir(), key=lambda p: p.name, reverse=True) if kat else []
    except OSError:
        return None
    for bieg in biegi:
        for nazwa in ("wynik.json", "strona.html"):
            try:
                info = (bieg / nazwa).stat()
            except OSError:
                continue
            adres = _z_pliku(str(bieg / nazwa), info.st_mtime_ns, info.st_size)
            if adres is not None:
                return adres
    return None


def adres_formularza(s, tab: int, wiersz: int, kat: Path | None) -> str:
    """Adres, pod którym naprawdę składa się zgłoszenie tej oferty (kanał albo formularz pracodawcy z dowodów)."""
    kanal = str(do_wysylki(kat).get("kanal_url") or "").strip()
    if kanal and not pa.czy_pracuj(kanal):
        return kanal
    adres = _z_teczki(kat)
    if adres is None:
        adres = next((x for d in Wysylki(s).dowody(tab, wiersz) if (x := _z_dowodu(d))), "")
    return adres or kanal
