"""Wspólne atrapy testów Codexa: lider z potomkiem, fałszywy Codex App Server i sprawdzanie, czy proces żyje.

Działa na Linuksie, macOS i Windows (proces `systemy` na GitHubie). Bez sieci, bez Codexa i bez modelu.
"""

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from automat import konfiguracja  # noqa: F401 — dodaje vps do ścieżki

LIDER = """\
import subprocess, sys, time
plik, tryb = sys.argv[1], sys.argv[2]
kod = (
    "import os, signal, sys, time\\n"
    + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n" if tryb == "ignoruj" else "")
    + "open(sys.argv[1], 'w').write(f'{os.getppid()} {os.getpid()}')\\n"
    + "print('gotowy', flush=True)\\n"
    + "time.sleep(60)\\n"
)
# Potomek dziedziczy stdout lidera: koniec rury (EOF) znaczy, że oba procesy się skończyły.
subprocess.Popen([sys.executable, "-c", kod, plik], stderr=subprocess.DEVNULL)
time.sleep(60)
"""

SERWER = """\
import json, os, sys, time
tryb = os.environ.get("ATRAPA_TRYB", "odpowiada")
if tryb == "milczy":
    time.sleep(60)
    sys.exit(0)

def pisz(**z):
    sys.stdout.write(json.dumps(z) + "\\n")
    sys.stdout.flush()

STRONY = {
    None: ([{"model": "model-a", "displayName": "Model A", "isDefault": True,
             "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "high"}],
             "defaultReasoningEffort": "low"},
            {"model": "model-ukryty", "hidden": True}], "strona-2"),
    "strona-2": ([{"model": "model-b", "displayName": "Model B", "inputModalities": ["text", "image"]}], None),
}
for linia in sys.stdin:
    z = json.loads(linia)
    if z.get("method") == "initialize":
        pisz(id=z["id"], result={"userAgent": "atrapa"})
    elif z.get("method") == "model/list":
        # Jak Codex 0.179.0: powiadomienie bez id przed odpowiedzią.
        pisz(method="remoteControl/status/changed", params={"status": "disabled"})
        dane, dalej = STRONY[z["params"].get("cursor")]
        pisz(id=z["id"], result={"data": dane, "nextCursor": dalej})
"""

OCZEKIWANE = ("model-a", "model-b")


def falszywy_serwer(katalog: Path) -> tuple[str, Path]:
    """Program i katalog dla `lista_modeli`: `python app-server …` uruchamia skrypt `app-server` z katalogu."""
    (katalog / "app-server").write_text(SERWER, encoding="utf-8")
    return sys.executable, katalog


def lider(katalog: Path, tryb: str = "czeka") -> tuple[list[str], Path]:
    skrypt = katalog / "lider.py"
    skrypt.write_text(LIDER, encoding="utf-8")
    plik = katalog / "pidy"
    return [sys.executable, str(skrypt), str(plik), tryb], plik


def pidy(plik: Path) -> tuple[int, int]:
    """Pidy lidera i potomka do sprzątania po nieudanym teście (0, 0, gdy potomek nie wystartował)."""
    pola = plik.read_text().split() if plik.exists() else []
    return (int(pola[0]), int(pola[1])) if len(pola) == 2 else (0, 0)


@pytest.fixture
def kopia_stdout(monkeypatch):
    """Kopia stdout pierwszego procesu z `subprocess.Popen`, czytana po sprzątaniu aż do EOF."""
    kopie = []
    prawdziwy = subprocess.Popen

    class Popen(prawdziwy):
        def __init__(self, *args, **opcje):
            super().__init__(*args, **opcje)
            if self.stdout is not None and not kopie:
                kopie.append(os.dup(self.stdout.fileno()))

    monkeypatch.setattr(subprocess, "Popen", Popen)
    yield kopie
    for fd in kopie:
        os.close(fd)


def rura_zamknieta(fd: int, limit: float = 20) -> bool:
    """EOF przychodzi, gdy lider i potomek się skończyły; limit służy tylko do wykrycia zawieszenia."""
    def czytaj():
        while os.read(fd, 65536):
            pass

    watek = threading.Thread(target=czytaj, daemon=True)
    watek.start()
    watek.join(limit)
    return not watek.is_alive()


def zyje(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        jadro = ctypes.windll.kernel32
        uchwyt = jadro.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not uchwyt:
            return False
        kod = ctypes.c_ulong()
        try:
            jadro.GetExitCodeProcess(uchwyt, ctypes.byref(kod))
        finally:
            jadro.CloseHandle(uchwyt)
        return kod.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    if sys.platform != "linux":
        return True
    try:
        # Między os.kill(pid, 0), open() a read() jądro może zebrać kończący się proces (ENOENT albo ESRCH).
        return Path(f"/proc/{pid}/stat").read_text().split(") ", 1)[1][0] not in ("Z", "X")
    except (FileNotFoundError, ProcessLookupError):
        return False


def dobij(*pidy_procesow: int) -> None:
    for pid in pidy_procesow:
        if pid and zyje(pid):
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            else:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
