"""„Włącz szukanie co godzinę” z kroku 6 kreatora: panel sam rejestruje usługę harmonogramu w systemie.

Mac: plik `~/Library/LaunchAgents/pl.cv-match.cykl.plist` i `launchctl bootstrap`. Linux: jednostki
`cv-match-cykl.service` i `.timer` w `~/.config/systemd/user/` oraz `systemctl --user enable --now`. Treść plików składa
`start_harmonogram.plik` ze ścieżkami tej instalacji (te same wzory co dotąd do pobrania). Usługa budzi cykl co
15 minut, a o tym, czy szukać, decyduje `[harmonogram]` w `automat.toml`; przycisk ustawia tam rytm „co godzinę”.
Plik usługi zostaje na dysku tylko po udanej rejestracji, więc jego obecność znaczy „włączone”.
"""

from __future__ import annotations

import getpass
import os
import subprocess
import sys
import time
from pathlib import Path

from automat import start_harmonogram as harm

ETYKIETA = "pl.cv-match.cykl"
TIMER = "cv-match-cykl.timer"
RYTM_CO_GODZINE = {"harmonogram.tryb": ["co"], "harmonogram.co": ["1"], "harmonogram.jednostka": ["godzin"]}
PROBY_LAUNCHD = 5
SYSTEMY = ("mac", "linux")


class BladUslugi(Exception):
    """Zdanie dla użytkownika, dlaczego usługi nie udało się włączyć albo wyłączyć."""


def katalog_uslug(system: str, dom: Path | None = None) -> Path:
    dom = dom or Path.home()
    return dom / "Library" / "LaunchAgents" if system == "mac" else dom / ".config" / "systemd" / "user"


def pliki_uslugi(system: str, dom: Path | None = None) -> list:
    return [katalog_uslug(system, dom) / nazwa for nazwa in harm.NAZWY_SYSTEMOW[system]]


def wlaczona(system: str | None = None, dom: Path | None = None) -> bool:
    """Czy usługa jest zarejestrowana przez panel (pliki usługi leżą w katalogu użytkownika)."""
    system = system or harm.wykryty_system()
    return system in SYSTEMY and all(p.is_file() for p in pliki_uslugi(system, dom))


def _polecenie(argumenty: list, uruchom, wymagane: bool = True) -> None:
    otoczenie = dict(os.environ)
    if argumenty[0] in ("systemctl", "loginctl") and hasattr(os, "getuid"):
        otoczenie.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        wynik = (uruchom or subprocess.run)(argumenty, capture_output=True, text=True, timeout=60, env=otoczenie)
    except (OSError, subprocess.TimeoutExpired) as e:
        if wymagane:
            raise BladUslugi(f"Nie udało się wykonać polecenia {argumenty[0]} ({type(e).__name__}).") from None
        return
    if wymagane and wynik.returncode != 0:
        szczegol = " ".join((wynik.stderr or wynik.stdout or "").split())[:200]
        raise BladUslugi(f"System odmówił włączenia usługi ({argumenty[0]}): {szczegol or wynik.returncode}")


def _cel_launchd() -> str:
    return f"gui/{os.getuid()}"


def _usun(pliki: list) -> None:
    for p in pliki:
        p.unlink(missing_ok=True)


def zarejestruj(kon, *, system: str | None = None, dom: Path | None = None, uruchom=None, spij=time.sleep) -> list:
    """Zapisuje pliki usługi i włącza ją w systemie; zwraca zapisane pliki. Nieudana rejestracja nie zostawia plików."""
    system = system or harm.wykryty_system()
    if system not in SYSTEMY:
        raise BladUslugi("Na tym systemie harmonogram włączasz plikiem do pobrania (niżej).")
    pliki = pliki_uslugi(system, dom)
    try:
        pliki[0].parent.mkdir(parents=True, exist_ok=True)
        for p in pliki:
            p.write_text(harm.plik(kon, p.name), encoding="utf-8")
    except (OSError, ValueError) as e:
        _usun(pliki)
        raise BladUslugi(f"Nie udało się zapisać pliku usługi ({type(e).__name__}).") from None
    try:
        if system == "mac":
            _polecenie(["launchctl", "bootout", f"{_cel_launchd()}/{ETYKIETA}"], uruchom, wymagane=False)
            for proba in range(PROBY_LAUNCHD):  # poprzednia usługa wyładowuje się chwilę
                try:
                    _polecenie(["launchctl", "bootstrap", _cel_launchd(), str(pliki[0])], uruchom)
                    break
                except BladUslugi:
                    if proba == PROBY_LAUNCHD - 1:
                        raise
                    spij(1)
        else:
            _polecenie(["loginctl", "enable-linger", getpass.getuser()], uruchom, wymagane=False)
            _polecenie(["systemctl", "--user", "daemon-reload"], uruchom)
            _polecenie(["systemctl", "--user", "enable", "--now", TIMER], uruchom)
    except BladUslugi:
        _usun(pliki)
        raise
    return pliki


def wylacz(*, system: str | None = None, dom: Path | None = None, uruchom=None) -> None:
    """Wyłącza usługę w systemie i usuwa jej pliki (ustawienia rytmu w panelu zostają)."""
    system = system or harm.wykryty_system()
    if system not in SYSTEMY:
        return
    if system == "mac":
        _polecenie(["launchctl", "bootout", f"{_cel_launchd()}/{ETYKIETA}"], uruchom, wymagane=False)
    else:
        _polecenie(["systemctl", "--user", "disable", "--now", TIMER], uruchom, wymagane=False)
        _polecenie(["systemctl", "--user", "daemon-reload"], uruchom, wymagane=False)
    _usun(pliki_uslugi(system, dom))


def platforma() -> str:
    """Nazwa wykrytego układu harmonogramu do pokazania w panelu."""
    return harm.NAZWY_UKLADOW[harm.wykryty_system(sys.platform)]
