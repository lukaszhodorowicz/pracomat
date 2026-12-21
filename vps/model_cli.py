"""Pomocnicze dostawcy `claude-cli` bramy modelu: ścieżka programu `claude`, środowisko, wzorzec błędu.

Wydzielone z `vps/model.py` (limit 300 linii na plik); brama importuje stąd nazwy i dalej sama
uruchamia `claude -p` (`_cli_uruchom`).
"""

import os
import re
import shutil
from pathlib import Path

from model_api import BladModelu

# P-5028: nazwy hooków łapiemy tylko na początku wyniku, bo w środku mogą być treścią oferty.
_RX_BLAD = re.compile(
    r"operation blocked by hook|\A\s*(?:UserPromptSubmit|\[?python3 \S*skill-router)|"
    r"Traceback \(most recent|disabled Claude subscription access",
    re.IGNORECASE,
)


TOKEN_PLIK = "~/.config/cv-match/claude-token"  # token z `claude setup-token`, zapisany przez kreator (plik 0600)
_KATALOGI_DOMOWE = (".local/bin", ".claude/local", ".npm-global/bin", ".npm/bin", ".volta/bin", ".bun/bin", "node_modules/.bin")
_KATALOGI_STALE = ("/opt/homebrew/bin", "/usr/local/bin")


def katalogi_programow(dom=None):
    """Katalogi, w których instalatory zostawiają `claude` i `codex`, a których usługa albo panel nie mają w PATH."""
    dom = Path(dom) if dom else Path.home()
    wynik = [str(dom / k) for k in _KATALOGI_DOMOWE]
    wynik += sorted((str(p) for p in dom.glob(".nvm/versions/node/*/bin")), reverse=True)
    return wynik + list(_KATALOGI_STALE)


def znajdz_program(nazwa, dom=None):
    """Ścieżka programu z PATH albo z katalogów instalatorów (`~/.local/bin`, katalogi npm, Homebrew); pusty napis, gdy brak."""
    znaleziony = shutil.which(nazwa)
    if znaleziony:
        return znaleziony
    for katalog in katalogi_programow(dom):
        kandydat = os.path.join(katalog, nazwa)
        if os.path.isfile(kandydat) and os.access(kandydat, os.X_OK):
            return kandydat
    return ""


def _sciezka_cli():
    """CLAUDE_BIN wygrywa; potem `~/.local/bin/claude` użytkownika procesu, na końcu `claude` z PATH albo z katalogów instalatorów."""
    for kandydat in (os.environ.get("CLAUDE_BIN", ""), os.path.expanduser("~/.local/bin/claude")):
        if kandydat and os.path.exists(kandydat):
            return kandydat
    znaleziony = znajdz_program("claude")
    if znaleziony:
        return znaleziony
    raise BladModelu(
        "nie znaleziono polecenia `claude` (ani ~/.local/bin/claude, ani w PATH)"
    )


def _srodowisko_cli():
    """Środowisko jak w sesjach serwera: IS_SANDBOX=1, HOME gdy brak (usługa systemd).

    Domyślnie `claude -p` korzysta z loginu zapisanego przez program `claude` w katalogu domowym (jak sesje
    interaktywne). Token z pliku: zmienna ODSIEW_CLAUDE_TOKEN_PLIK albo plik kreatora `TOKEN_PLIK`
    (logowanie „Połącz” w panelu). Starego pliku z tokenem z 19.07.2026 nie czytam sam: 04.11 zwracał
    „OAuth token revoked”.
    """
    env = {**os.environ, "IS_SANDBOX": "1"}
    if not env.get("HOME") and os.path.isdir(os.path.expanduser("~")):
        env["HOME"] = os.path.expanduser("~")  # bez HOME: katalog domowy użytkownika procesu z bazy kont
    plik = os.environ.get("ODSIEW_CLAUDE_TOKEN_PLIK", "").strip() or os.path.expanduser(TOKEN_PLIK)
    if plik and os.path.exists(plik) and not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        env["CLAUDE_CODE_OAUTH_TOKEN"] = re.sub(
            r"^[A-Z_]+=", "", open(plik, encoding="utf-8").read().strip()
        )
    return env


def _katalog_cli(env):
    """Claude Code umieszcza cwd w kontekście. Polityka MCP nadal jest osobna dla sesji."""
    dom = Path(env["HOME"]) if env.get("HOME") else Path.home()
    katalog = dom / ".cache" / "cv-match" / "claude-kontekst"
    katalog.mkdir(mode=0o700, parents=True, exist_ok=True)
    return katalog
