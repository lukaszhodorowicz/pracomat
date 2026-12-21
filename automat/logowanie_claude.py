"""Logowanie do konta Claude z panelu, tak jak do ChatGPT: instalacja programu `claude`, `claude setup-token`, link i kod.

`claude setup-token` wymaga terminala, więc biegnie w pseudoterminalu (biblioteka standardowa, Mac i Linux). Program
wypisuje adres logowania; użytkownik otwiera go, loguje się kontem z abonamentem i wkleja w panelu kod ze strony.
Program wymienia kod na długi token abonamentu, a panel zapisuje go w pliku 0600 (`model_cli.TOKEN_PLIK`), skąd czyta
go brama modelu. Token nie trafia do HTML-a, dziennika ani plików ustawień. Gdy programu nie ma, `zainstaluj`
uruchamia oficjalny instalator (a przy jego porażce `npm`).
"""

from __future__ import annotations

import os
import re
import select
import shutil
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from automat import konfiguracja  # noqa: F401 — dokłada katalog bramy modelu (`vps/`) do ścieżki importu

import model_cli  # noqa: E402
from model_api import BladModelu  # noqa: E402

ADRES_INSTALATORA = "https://claude.ai/install.sh"
PACZKA_NPM = "@anthropic-ai/claude-code"
LIMIT_INSTALACJI_S = 600
LIMIT_LINKU_S = 45
LIMIT_TOKENU_S = 90
_ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-Z\\-_]")
# Wydruk przychodzi w kawałkach: adres i token liczą się dopiero, gdy po nich stoi biały znak (koniec linii).
_LINK = re.compile(r"https://[A-Za-z0-9.-]*(?:claude\.ai|claude\.com|anthropic\.com)/[^\s\x07\x1b\"'<>]+(?=\s)")
_TOKEN = re.compile(r"sk-ant-oat\d\d-[A-Za-z0-9_-]{20,}(?=\s)")
_RX_KOD = re.compile(r"^[\x21-\x7e]{8,400}$")
_ODMOWA = re.compile(r"invalid code|oauth error|failed to|error:|expired|unauthorized", re.IGNORECASE)


class BladLogowania(Exception):
    """Zdanie dla użytkownika, dlaczego logowanie albo instalacja się nie udały."""


def znajdz() -> str:
    """Ścieżka programu `claude` tą samą regułą co brama modelu (także `~/.local/bin` i katalogi npm); pusty napis, gdy brak."""
    try:
        return model_cli._sciezka_cli()
    except BladModelu:
        return ""


def _pobierz(adres: str) -> bytes:
    with urllib.request.urlopen(adres, timeout=60) as odp:  # noqa: S310 — stały adres https
        return odp.read()


def zainstaluj(*, pobierz=_pobierz, uruchom=subprocess.run, znajdz_fn=znajdz, ktory=shutil.which) -> str:
    """Instaluje `claude` oficjalnym instalatorem, a gdy ten zawiedzie, przez npm; zwraca ścieżkę programu."""
    bledy = []
    try:
        skrypt = pobierz(ADRES_INSTALATORA)
        w = uruchom(["bash", "-s"], input=skrypt, capture_output=True, timeout=LIMIT_INSTALACJI_S, check=False)
        if w.returncode != 0:
            bledy.append(f"instalator zakończył się kodem {w.returncode}")
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        bledy.append(f"instalator: {type(e).__name__}")
    if not znajdz_fn() and ktory("npm"):
        try:
            w = uruchom(["npm", "install", "-g", PACZKA_NPM], capture_output=True, timeout=LIMIT_INSTALACJI_S, check=False)
            if w.returncode != 0:
                bledy.append(f"npm zakończył się kodem {w.returncode}")
        except (OSError, subprocess.TimeoutExpired) as e:
            bledy.append(f"npm: {type(e).__name__}")
    program = znajdz_fn()
    if not program:
        raise BladLogowania("Nie udało się zainstalować programu Claude (" + "; ".join(bledy or ["brak programu po instalacji"]) + ").")
    return program


class Terminal:
    """Proces w pseudoterminalu: `czytaj(limit_s)` oddaje nowy tekst ("" = cisza, None = koniec), `pisz` wysyła znaki."""

    def __init__(self, polecenie: list, env: dict | None = None, popen=subprocess.Popen):
        import fcntl  # noqa: PLC0415 — moduły tylko dla Maca i Linuksa; Windows nie może paść na imporcie panelu
        import pty  # noqa: PLC0415
        import termios  # noqa: PLC0415

        self._fd, podrzedny = pty.openpty()
        fcntl.ioctl(podrzedny, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 2000, 0, 0))  # szeroki: adres w jednej linii
        try:
            self._proces = popen(
                polecenie, stdin=podrzedny, stdout=podrzedny, stderr=podrzedny, env=env,
                start_new_session=True, close_fds=True, cwd=tempfile.gettempdir(),
            )
        finally:
            os.close(podrzedny)

    def czytaj(self, limit_s: float) -> str | None:
        gotowe, _, _ = select.select([self._fd], [], [], limit_s)
        if not gotowe:
            return None if self._proces.poll() is not None else ""
        try:
            dane = os.read(self._fd, 65536)
        except OSError:  # Linux zgłasza koniec pseudoterminala błędem EIO
            return None
        return dane.decode("utf-8", errors="replace") if dane else None

    def pisz(self, tekst: str) -> None:
        os.write(self._fd, tekst.encode("utf-8"))

    def zakoncz(self) -> None:
        if self._proces.poll() is None:
            self._proces.kill()
        self._proces.wait()
        try:
            os.close(self._fd)
        except OSError:
            pass


def srodowisko() -> dict:
    """Środowisko `claude setup-token`: bez otwierania przeglądarki na serwerze i bez starego tokenu w zmiennej."""
    env = {k: v for k, v in model_cli._srodowisko_cli().items() if k != "CLAUDE_CODE_OAUTH_TOKEN"}
    env.update(BROWSER="true", TERM="xterm-256color", NO_COLOR="1")
    return env


class Logowanie:
    """Jedno `claude setup-token`: `link()` czeka na adres logowania, `wymien(kod)` oddaje token."""

    def __init__(self, terminal, zegar=time.monotonic):
        self._t, self._zegar, self._tekst = terminal, zegar, ""

    def _czekaj(self, wzorzec: re.Pattern, limit_s: float, od: int = 0) -> re.Match:
        termin = self._zegar() + limit_s
        while True:
            czysty = _ANSI.sub("", self._tekst)
            if m := wzorzec.search(czysty, od):
                return m
            if od and (odmowa := _ODMOWA.search(czysty, od)):
                raise BladLogowania(f"Claude odrzucił kod ({odmowa.group(0).strip().lower()}). Kliknij „Połącz” i wklej nowy kod.")
            if self._zegar() >= termin:
                raise BladLogowania("Program Claude nie odpowiedział w oczekiwanym czasie. Kliknij „Połącz” jeszcze raz.")
            kawalek = self._t.czytaj(0.5)
            if kawalek is None:
                raise BladLogowania("Program Claude zakończył logowanie bez wyniku. Kliknij „Połącz” jeszcze raz.")
            self._tekst += kawalek

    def link(self) -> str:
        return self._czekaj(_LINK, LIMIT_LINKU_S).group(0)

    def wymien(self, kod: str) -> str:
        kod = "".join(kod.split())
        if not _RX_KOD.match(kod):
            raise BladLogowania("To nie wygląda na kod ze strony Claude. Skopiuj go w całości i wklej jeszcze raz.")
        od = len(_ANSI.sub("", self._tekst))
        self._t.pisz(kod + "\r")
        return self._czekaj(_TOKEN, LIMIT_TOKENU_S, od).group(0)

    def zakoncz(self) -> None:
        self._t.zakoncz()


def rozpocznij(program: str | None = None, terminal=Terminal) -> Logowanie:
    """Startuje `claude setup-token`; brak programu albo błąd uruchomienia to `BladLogowania`."""
    program = program or znajdz()
    if not program:
        raise BladLogowania("Nie znalazłem programu Claude na tym komputerze.")
    try:
        return Logowanie(terminal([program, "setup-token"], srodowisko()))
    except OSError as e:
        raise BladLogowania(f"Nie udało się uruchomić programu Claude ({type(e).__name__}).") from e


def plik_tokenu() -> Path:
    return Path(model_cli.TOKEN_PLIK).expanduser()


def zapisz_token(token: str) -> Path:
    """Zapisuje token abonamentu do pliku 0600 w katalogu 0700 (atomowo); brama modelu czyta go przy każdym wywołaniu."""
    cel = plik_tokenu()
    cel.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=cel.parent, prefix=".token-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token.strip() + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, cel)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return cel
