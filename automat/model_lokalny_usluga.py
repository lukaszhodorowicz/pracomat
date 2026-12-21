"""Usługa użytkownika z modelem lokalnym: launchd na Macu, systemd użytkownika na Linuksie; sama wstaje po zalogowaniu i po awarii.

Usługa uruchamia kopię `vps/model-pol-start.sh` z katalogu modelu (nasłuch tylko na 127.0.0.1, port z `[model_pol]`
w modele.toml, wątki z liczby rdzeni, na Macu warstwy modelu na karcie przez Metal z archiwum). Polecenia
`launchctl` i `systemctl` idą przez podmienialne `uruchom`, żeby testy nie dotykały systemu.
"""

from __future__ import annotations

import getpass
import os
import plistlib
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from automat.model_lokalny_pobranie import BladInstalacji

REPO = Path(__file__).resolve().parents[1]
SKRYPT = "model-pol-start.sh"
ETYKIETA = "pl.cv-match.model"
JEDNOSTKA = "cv-match-model.service"
LOG = "model.log"
PROBY_LAUNCHD = 5
WARSTWY_METAL = 99  # więcej niż warstw modelu: cały model liczy karta


def watki(rdzenie: int | None = None) -> int:
    """Liczba wątków modelu z liczby rdzeni: nieco ponad połowa, żeby reszta komputera pracowała dalej."""
    rdzenie = rdzenie or os.cpu_count() or 1
    return max(1, min(rdzenie, rdzenie // 2 + 1))


def port(adres: str) -> int:
    """Port z adresu `[model_pol]` (np. http://127.0.0.1:8904)."""
    try:
        numer = urlsplit(adres).port
    except ValueError:
        numer = None
    if not numer:
        raise BladInstalacji(f"Adres modelu lokalnego w ustawieniach nie ma portu: {adres}")
    return numer


def srodowisko(program: Path, model: Path, numer_portu: int, rdzenie: int | None = None) -> dict:
    """Zmienne dla `model-pol-start.sh`; Metal włącza się, gdy archiwum ma jego bibliotekę obok programu."""
    zmienne = {
        "MODEL_POL_PROGRAM": str(program),
        "MODEL_POL_PLIK": str(model),
        "MODEL_POL_PORT": str(numer_portu),
        "MODEL_POL_WATKI": str(watki(rdzenie)),
        "MODEL_POL_NICE": "0",
    }
    if any(program.parent.glob("libggml-metal*")):
        zmienne["MODEL_POL_GPU_WARSTWY"] = str(WARSTWY_METAL)
    return zmienne


def plik_uslugi(system: str, dom: Path | None = None) -> Path:
    dom = dom or Path.home()
    if system == "Darwin":
        return dom / "Library" / "LaunchAgents" / f"{ETYKIETA}.plist"
    baza = os.environ.get("XDG_CONFIG_HOME") or ""
    return (Path(baza) if baza else dom / ".config") / "systemd" / "user" / JEDNOSTKA


def plist(skrypt: Path, zmienne: dict, log: Path) -> bytes:
    """Plik launchd: start po zalogowaniu (`RunAtLoad`) i ponowny start po zakończeniu (`KeepAlive`)."""
    return plistlib.dumps(
        {
            "Label": ETYKIETA,
            "ProgramArguments": ["/bin/bash", str(skrypt)],
            "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", **zmienne},
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 10,
            "ProcessType": "Background",
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )


def _cytuj(tekst: str) -> str:
    return '"' + tekst.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def jednostka(skrypt: Path, zmienne: dict) -> str:
    """Jednostka systemd użytkownika: gotowość po odpowiedzi /health (`Type=notify`), ponowny start po awarii."""
    otoczenie = "".join(f"Environment={_cytuj(f'{k}={v}')}\n" for k, v in zmienne.items())
    return (
        "[Unit]\nDescription=cv-match: model lokalny odczytu pól ofert\n\n"
        f"[Service]\nType=notify\nNotifyAccess=all\n{otoczenie}"
        f"ExecStart=/bin/bash {_cytuj(str(skrypt))}\n"
        "TimeoutStartSec=310\nTimeoutStopSec=15\nRestart=on-failure\nRestartSec=5\n\n"
        "[Install]\nWantedBy=default.target\n"
    )


def _polecenie(argumenty: list, uruchom, wymagane: bool = True) -> None:
    otoczenie = dict(os.environ)
    if argumenty[0] in ("systemctl", "loginctl") and hasattr(os, "getuid"):
        otoczenie.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        wynik = (uruchom or subprocess.run)(argumenty, capture_output=True, text=True, timeout=60, env=otoczenie)
    except (OSError, subprocess.TimeoutExpired) as e:
        if wymagane:
            raise BladInstalacji(f"Nie udało się wykonać polecenia {argumenty[0]}: {e}") from None
        return
    if wymagane and wynik.returncode != 0:
        szczegol = " ".join((wynik.stderr or wynik.stdout or "").split())[:300]
        raise BladInstalacji(f"Polecenie {' '.join(argumenty[:3])} zakończyło się błędem: {szczegol or wynik.returncode}")


def _cel_launchd() -> str:
    return f"gui/{os.getuid()}"


def uruchom_ponownie(system: str, uruchom=None, dom: Path | None = None) -> None:
    """Ponowny start działającej albo zatrzymanej usługi; bez pliku usługi mówi, że trzeba zainstalować."""
    if not plik_uslugi(system, dom).is_file():
        raise BladInstalacji("Model lokalny nie jest zainstalowany jako usługa cv-match. Użyj „Zainstaluj”.")
    if system == "Darwin":
        _polecenie(["launchctl", "kickstart", "-k", f"{_cel_launchd()}/{ETYKIETA}"], uruchom)
    else:
        _polecenie(["systemctl", "--user", "restart", "--no-block", JEDNOSTKA], uruchom)


def _wczytaj_launchd(cel: Path, uruchom, spij) -> None:
    """Wymienia usługę w launchd; poprzednia wyładowuje się chwilę, więc wczytanie ponawia do skutku."""
    _polecenie(["launchctl", "bootout", f"{_cel_launchd()}/{ETYKIETA}"], uruchom, wymagane=False)
    for proba in range(PROBY_LAUNCHD):
        try:
            return _polecenie(["launchctl", "bootstrap", _cel_launchd(), str(cel)], uruchom)
        except BladInstalacji:
            if proba == PROBY_LAUNCHD - 1:
                raise
            spij(1)


def zainstaluj(system: str, kat: Path, zmienne: dict, uruchom=None, dom: Path | None = None, spij=time.sleep) -> Path:
    """Zapisuje skrypt startu i plik usługi, włącza usługę i uruchamia ją; zwraca ścieżkę pliku usługi."""
    if system not in ("Darwin", "Linux"):
        raise BladInstalacji(f"Usługa modelu lokalnego działa na Macu i Linuksie; ten system to {system}.")
    skrypt, cel = kat / SKRYPT, plik_uslugi(system, dom)
    try:
        shutil.copyfile(REPO / "vps" / SKRYPT, skrypt)
        skrypt.chmod(0o755)
        cel.parent.mkdir(parents=True, exist_ok=True)
        if system == "Darwin":
            cel.write_bytes(plist(skrypt, zmienne, kat / LOG))
        else:
            cel.write_text(jednostka(skrypt, zmienne), encoding="utf-8")
    except OSError as e:
        raise BladInstalacji(f"Nie udało się zapisać pliku usługi modelu: {e}") from None
    if system == "Darwin":
        _wczytaj_launchd(cel, uruchom, spij)
    else:
        _polecenie(["loginctl", "enable-linger", getpass.getuser()], uruchom, wymagane=False)
        _polecenie(["systemctl", "--user", "daemon-reload"], uruchom)
        _polecenie(["systemctl", "--user", "enable", JEDNOSTKA], uruchom)
        _polecenie(["systemctl", "--user", "restart", "--no-block", JEDNOSTKA], uruchom)
    return cel
