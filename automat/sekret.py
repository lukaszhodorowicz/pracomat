"""Odczyt sekretu ze wskazania `keychain:<nazwa>`, `plik:<ścieżka>` albo `env:<ZMIENNA>`; wskazanie bez przedrostka jest odrzucane."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

RODZAJE = ("keychain", "plik", "env")
RX_ZMIENNA = re.compile(r"^[A-Z][A-Z0-9_]*=([^=].*)$")  # linia ZMIENNA=wartość; sama wartość z „=” (np. base64) zostaje w całości


class BladSekretu(Exception):
    """Sekretu nie da się odczytać; komunikat nie zawiera wartości sekretu ani wskazania bez przedrostka."""


def ma_przedrostek(wskazanie: str) -> bool:
    """Czy tekst zaczyna się od `keychain:`, `plik:` albo `env:` (wtedy to wskazanie, nie surowa wartość)."""
    return str(wskazanie or "").strip().partition(":")[0] in RODZAJE


def rozbij(wskazanie: str) -> tuple:
    """(rodzaj, cel) wskazania z przedrostkiem; bez przedrostka to BladSekretu (bez cytowania tekstu)."""
    s = str(wskazanie or "").strip()
    rodzaj, _, cel = s.partition(":")
    if rodzaj not in RODZAJE:
        raise BladSekretu("wskazanie sekretu musi zaczynać się od keychain:, plik: albo env:")
    return rodzaj, cel.strip()


def _z_pliku(cel: str) -> str:
    """Pierwsza linia z treścią: `ZMIENNA=wartość` daje wartość, inna linia (także z „=”) wraca w całości."""
    for linia in Path(cel).expanduser().read_text(encoding="utf-8").splitlines():
        linia = linia.strip().removeprefix("export ").strip()
        if linia and not linia.startswith("#"):
            m = RX_ZMIENNA.match(linia)
            return (m.group(1) if m else linia).strip().strip("\"'")
    return ""


def odczytaj(wskazanie: str) -> str:
    """Wartość sekretu; brak przedrostka, pliku, zmiennej albo wpisu to BladSekretu."""
    rodzaj, cel = rozbij(wskazanie)
    if not cel:
        raise BladSekretu(f"puste wskazanie sekretu po {rodzaj}:")
    try:
        if rodzaj == "env":
            wartosc = os.environ.get(cel, "").strip()
        elif rodzaj == "keychain":
            w = subprocess.run(
                ["security", "find-generic-password", "-s", cel, "-w"],
                capture_output=True, text=True, timeout=30, check=False,
            )
            wartosc = (w.stdout or "").strip() if w.returncode == 0 else ""
        else:
            wartosc = _z_pliku(cel)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BladSekretu(f"sekret {rodzaj}:{cel}: błąd odczytu ({type(e).__name__})") from None
    if not wartosc:
        raise BladSekretu(f"sekret {rodzaj}:{cel}: pusty albo nie znaleziono")
    return wartosc


def rozwin(wartosc: str) -> str:
    """Wskazanie z przedrostkiem zamienia na sekret; surowa wartość (bez przedrostka) wraca bez zmian."""
    return odczytaj(wartosc) if ma_przedrostek(wartosc) else wartosc
