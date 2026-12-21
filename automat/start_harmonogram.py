"""Pliki harmonogramu do pobrania z kroku 6 kreatora: wzory z `config/przyklad/harmonogram/` z wpisanymi ścieżkami tej instalacji.

Plik powstaje w pamięci przy każdym pobraniu: nic nie trafia na dysk i nic nie jest instalowane w systemie. Nazwy plików
pochodzą z zamkniętej listy (`NAZWY`); każda inna to „nie ma takiego pliku”. Instaluje użytkownik, poleceniem z `polecenia`.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from automat import harmonogram as harm_mod
from automat.konfiguracja import modele_plik  # noqa: F401 — udostępnia bramę modelu

REPO = Path(__file__).resolve().parents[1]
WZORY = REPO / "config" / "przyklad" / "harmonogram"
BUDZENIE_MIN = harm_mod.BUDZENIE_MIN
NAZWY_SYSTEMOW = {
    "mac": ("pl.cv-match.cykl.plist",),
    "linux": ("cv-match-cykl.service", "cv-match-cykl.timer"),
    "windows": ("cv-match-cykl.xml",),
}
NAZWY = tuple(n for lista in NAZWY_SYSTEMOW.values() for n in lista)
NAZWY_UKLADOW = {
    "mac": "launchd (Mac)",
    "linux": "systemd (Linux)",
    "windows": "Harmonogram zadań (Windows)",
}
PATH_MAC = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
PATH_LINUX = "/usr/local/bin:/usr/bin:/bin"


def wykryty_system(platforma: str | None = None) -> str:
    """„mac”, „windows” albo „linux” (domyślnie dla `sys.platform`)."""
    p = platforma if platforma is not None else sys.platform
    return "mac" if p == "darwin" else "windows" if p.startswith("win") else "linux"


def co_minut(kon) -> int:
    """Stały odstęp budzenia w pliku systemu (15 minut); o faktycznym szukaniu decyduje `[harmonogram]` w `automat.toml`."""
    _ = kon
    return BUDZENIE_MIN


def katalog_claude(szukaj=None) -> str:
    """Katalog programu Claude wykrytego przez tę samą funkcję co w bramie modelu."""
    if szukaj is not None:
        sciezka = szukaj("claude")
    else:
        from model_api import BladModelu
        from model_cli import _sciezka_cli

        try:
            sciezka = _sciezka_cli()
        except BladModelu:
            return ""
    return str(Path(sciezka).parent) if sciezka else ""


def _path(domyslny: str, claude: str) -> str:
    return f"{claude}:{domyslny}" if claude else domyslny


def _systemd(wartosc: str) -> str:
    """Wartość do linii `ExecStart` albo `Environment`: `%` podwojony, cudzysłów przy spacji."""
    wartosc = wartosc.replace("%", "%%")
    return f'"{wartosc}"' if re.search(r"\s", wartosc) else wartosc


def _wpisz(tekst: str, zamiany: list) -> str:
    """Stosuje po kolei (wzorzec regex, tekst); wzorzec, który nic nie znalazł, to błąd (wzór zmienił się bez poprawki tutaj)."""
    for wzorzec, nowy in zamiany:
        tekst, ile = re.subn(wzorzec, lambda _m, n=nowy: n, tekst)
        if not ile:
            raise ValueError(f"wzór harmonogramu nie ma miejsca na wpis: {wzorzec}")
    return tekst


def _zamiany(nazwa: str, kon, claude: str) -> list:
    py, repo, plik = sys.executable, str(REPO), os.path.abspath(kon.plik)
    logi = str(Path(kon["sciezki.stan_db"]).expanduser().parent / "cv-cykl.log")
    if nazwa == "pl.cv-match.cykl.plist":
        e = escape
        return [
            (r"<string>/sciezka/do/python3</string>", f"<string>{e(py)}</string>"),
            (
                r"<string>/sciezka/do/cv-match/config/automat\.toml</string>",
                f"<string>{e(plik)}</string>",
            ),
            (
                r"<key>WorkingDirectory</key><string>[^<]*</string>",
                f"<key>WorkingDirectory</key><string>{e(repo)}</string>",
            ),
            (
                r"<string>/sciezka/do/domu/\.local/bin:[^<]*</string>",
                f"<string>{e(_path(PATH_MAC, claude))}</string>",
            ),
            (
                r"<string>/sciezka/do/logi/cv-cykl\.log</string>",
                f"<string>{e(logi)}</string>",
            ),
        ]
    if nazwa == "cv-match-cykl.service":
        return [
            (r"WorkingDirectory=.*", f"WorkingDirectory={repo.replace('%', '%%')}"),
            (
                r"ExecStart=.*",
                f"ExecStart={_systemd(py)} -m automat.cykl --config {_systemd(plik)}",
            ),
            (
                r"Environment=PATH=.*",
                f"Environment={_systemd('PATH=' + _path(PATH_LINUX, claude))}",
            ),
            (
                r"# Environment=CLAUDE_BIN=.*",
                "# Environment=CLAUDE_BIN=/pełna/ścieżka/do/claude   (zamiast PATH)",
            ),
        ]
    if nazwa == "cv-match-cykl.timer":
        return []
    return [
        (r"<Interval>PT15M</Interval>", f"<Interval>PT{BUDZENIE_MIN}M</Interval>"),
        (r"<Command>[^<]*</Command>", f"<Command>{escape(py)}</Command>"),
        (
            r"<Arguments>[^<]*</Arguments>",
            f'<Arguments>-m automat.cykl --config "{escape(plik)}"</Arguments>',
        ),
        (
            r"<WorkingDirectory>[^<]*</WorkingDirectory>",
            f"<WorkingDirectory>{escape(repo)}</WorkingDirectory>",
        ),
    ]


def _komentarze(tresc: str, claude: str) -> str:
    """Komentarze wzoru poprawione na plik z kreatora: bez „nie instaluj”, a gdy znamy katalog `claude`, bez „wpisz katalog”."""
    for stare in (" NIE instalować bez zgody właściciela.", " NIE importować bez zgody właściciela."):
        tresc = tresc.replace(stare.lstrip(), "Plik z kreatora cv-match; do systemu wgrywasz go sam.").replace(stare, " Plik z kreatora cv-match; do systemu wgrywasz go sam.")
    if claude:
        tresc = tresc.replace("więc wpisz katalog, w którym leży", "więc jego katalog jest już wpisany niżej; popraw go, gdy `claude` się przeniesie")
        tresc = tresc.replace("więc dopisz katalog, w którym leży", "więc jego katalog jest już wpisany niżej; popraw go, gdy `claude` się przeniesie")
    return tresc


def plik(kon, nazwa: str, claude: str | None = None) -> str | None:
    """Treść pliku `nazwa` z wpisanymi ścieżkami tej instalacji; None, gdy nazwy nie ma na zamkniętej liście."""
    if nazwa not in NAZWY:
        return None
    wzor = (WZORY / nazwa).read_text(encoding="utf-8")
    katalog = katalog_claude() if claude is None else claude
    return _komentarze(_wpisz(wzor, _zamiany(nazwa, kon, katalog)), katalog)


def polecenia(system: str) -> str:
    """Polecenia instalacji dla systemu, jak w docs/harmonogram.md. Windows: nazwa względna, polecenie działa w cmd i w PowerShellu
    z katalogu, do którego pobrano plik."""
    if system == "mac":
        return (
            "cp ~/Downloads/pl.cv-match.cykl.plist ~/Library/LaunchAgents/\n"
            "launchctl load ~/Library/LaunchAgents/pl.cv-match.cykl.plist\n"
            "launchctl list | grep cv-match"
        )
    if system == "windows":
        return 'schtasks /create /tn "cv-match cykl" /xml cv-match-cykl.xml\nschtasks /query /tn "cv-match cykl"'
    return (
        "mkdir -p ~/.config/systemd/user\n"
        "cp ~/Downloads/cv-match-cykl.service ~/Downloads/cv-match-cykl.timer ~/.config/systemd/user/\n"
        "systemctl --user daemon-reload\n"
        "systemctl --user enable --now cv-match-cykl.timer\n"
        "systemctl --user list-timers cv-match-cykl.timer"
    )


def wylaczenie(system: str) -> str:
    """Polecenie wyłączenia harmonogramu (docs/harmonogram.md)."""
    return {
        "mac": "launchctl unload ~/Library/LaunchAgents/pl.cv-match.cykl.plist",
        "windows": 'schtasks /delete /tn "cv-match cykl" /f',
    }.get(system, "systemctl --user disable --now cv-match-cykl.timer")
