"""Uruchamianie Codexa w osobnej sesji i sprzątanie także procesów potomnych.

Linux i macOS: grupa procesów (SIGTERM, potem SIGKILL). Windows: nowa grupa konsoli i `taskkill /T /F`.
"""

import json
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

CZAS_SIGTERM = 2
CZAS_TASKKILL = CZAS_SIGTERM


def windows():
    return sys.platform == "win32"


def _sygnal(pgid, sygnal):
    try:
        os.killpg(pgid, sygnal)
    except (ProcessLookupError, PermissionError):
        # macOS: niezebrany lider daje EPERM zamiast ESRCH; w grupie nie ma wtedy żywego procesu do zatrzymania.
        return False
    return True


def _grupa_zyje(proces):
    """Sprawdza grupę po zebraniu lidera (`poll`), bo macOS odpowiada EPERM, dopóki lider czeka na `wait`."""
    for _ in range(2):
        zebrany = proces.poll() is not None
        if _sygnal(proces.pid, 0):
            return True
        if zebrany:
            return False
    return False


def _zamknij_grupe(proces):
    proces.poll()
    if _sygnal(proces.pid, signal.SIGTERM):
        termin = time.monotonic() + CZAS_SIGTERM
        while _grupa_zyje(proces):
            pozostalo = termin - time.monotonic()
            if pozostalo <= 0:
                _sygnal(proces.pid, signal.SIGKILL)
                break
            time.sleep(min(0.02, pozostalo))
    try:
        proces.wait(timeout=0.1)
    except subprocess.TimeoutExpired:
        pass


def _zamknij_drzewo(proces):
    """Windows: bez grup POSIX; `taskkill /T /F` zatrzymuje proces razem z potomkami."""
    if proces.poll() is None:
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proces.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=CZAS_TASKKILL,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        proces.wait(timeout=CZAS_SIGTERM)
    except subprocess.TimeoutExpired:
        pass


@contextmanager
def uruchom(polecenie, **opcje):
    if windows():
        opcje["creationflags"] = opcje.get("creationflags", 0) | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        opcje["start_new_session"] = True
    proces = subprocess.Popen(polecenie, **opcje)
    try:
        yield proces
    finally:
        try:
            (_zamknij_drzewo if windows() else _zamknij_grupe)(proces)
        finally:
            # Bez communicate() po błędzie: EOF może zależeć od odziedziczonego deskryptora.
            for potok in (proces.stdin, proces.stdout, proces.stderr):
                if potok is not None:
                    potok.close()


def wykonaj(polecenie, *, timeout, input=None, **opcje):
    """Odpowiednik run(capture_output=True) ze sprzątaniem grupy na każdej ścieżce."""
    if input is not None:
        opcje["stdin"] = subprocess.PIPE
    with uruchom(polecenie, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opcje) as proces:
        stdout, stderr = proces.communicate(input, timeout=timeout)
        return subprocess.CompletedProcess(polecenie, proces.returncode, stdout, stderr)


_WYLACZONE_NARZEDZIA = (
    "shell_tool", "unified_exec", "view_image", "multi_agent", "multi_agent_v2",
    "apps", "plugins", "hooks", "goals",
)
_SERWER_MCP = Path(__file__).resolve().parent / "codex_narzedzia_mcp.py"


def polecenie(program, model_jawny, wysilek, katalog, plik_wyniku, plik_polityki=None):
    cmd = [
        program, "exec", "--json", "--ephemeral", "--skip-git-repo-check",
        "--ignore-user-config", "--ignore-rules", "--color", "never",
        "-s", "read-only", "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
        "-C", katalog, "-o", plik_wyniku,
    ]
    for f in _WYLACZONE_NARZEDZIA:
        cmd += ["--disable", f]
    if plik_polityki:
        cmd += [
            "-c", f"mcp_servers.cv_match_narzedzia.command={json.dumps(sys.executable)}",
            "-c", f"mcp_servers.cv_match_narzedzia.args={json.dumps([str(_SERWER_MCP), str(plik_polityki)])}",
            "-c", "mcp_servers.cv_match_narzedzia.tool_timeout_sec=180",
            # Serwer udostępnia tylko narzędzia i operacje przyznane w polityce zadania.
            "-c", 'mcp_servers.cv_match_narzedzia.default_tools_approval_mode="approve"',
        ]
    if model_jawny:
        cmd += ["-m", model_jawny]
    if wysilek:
        cmd += ["-c", "model_reasoning_effort=" + json.dumps("xhigh" if wysilek == "max" else wysilek)]
    return cmd + ["-"]
