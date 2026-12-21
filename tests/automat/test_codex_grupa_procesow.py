"""Regresja: potomny Codex dziedziczy stdout i ignoruje SIGTERM."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from automat import konfiguracja  # noqa: F401 — dodaje vps do ścieżki


@pytest.mark.parametrize("tryb, limit", [("app-server", 15), ("exec", 5)])
def test_limit_czasu_konczy_cala_grupe(tmp_path, tryb, limit):
    vps = Path(__file__).resolve().parents[2] / "vps"
    program = tmp_path / "atrapa-codex"
    pidfile = tmp_path / "pid"
    liderfile = tmp_path / "lider"
    program.write_text(
        f"#!{sys.executable}\n"
        "import os, signal, sys, time\n"
        "if sys.argv[1:3] == ['login', 'status']:\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "pid = os.getpid()\n"
        f"with open({str(liderfile)!r}, 'w') as f:\n"
        "    print(pid, os.getpgrp(), file=f)\n"
        "if os.fork() == 0:\n"
        f"    with open({str(pidfile)!r}, 'w') as f:\n"
        "        print(os.getpid(), os.getpgrp(), file=f)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    program.chmod(0o700)
    wywolanie = "mc.lista_modeli()" if tryb == "app-server" else "mc.uruchom('test', '', '', 1, 'test')"
    kod = (
        "import model_codex as mc\n"
        f"try: {wywolanie}\n"
        "except mc.BladModelu as e: print(e)\n"
        "else: raise AssertionError('Brak BladModelu')\n"
    )
    env = dict(os.environ, PYTHONPATH=str(vps), CODEX_BIN=str(program), CV_MATCH_CODEX_HOME=str(tmp_path))
    start = time.monotonic()
    try:
        wynik = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True,
                               text=True, timeout=limit, check=True)
        assert time.monotonic() - start <= limit
        assert "limit" in wynik.stdout
        lider, grupa = map(int, liderfile.read_text().split())
        pid, grupa_potomka = map(int, pidfile.read_text().split())
        assert grupa == lider == grupa_potomka
        koniec = time.monotonic() + 0.3
        while _zyje(pid) and time.monotonic() < koniec:
            time.sleep(0.01)
        assert not _zyje(lider), "Proces Codexa nadal żyje"
        assert not _zyje(pid), "Potomek Codexa nadal żyje"
    finally:
        for plik in (pidfile, liderfile):
            if plik.exists() and (pola := plik.read_text().split()) and _zyje(pid := int(pola[0])):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def _zyje(pid):
    try:
        # Między open() a read() jądro może zebrać kończący się proces (ENOENT albo ESRCH).
        return Path(f"/proc/{pid}/stat").read_text().split(") ", 1)[1][0] not in ("Z", "X")
    except (FileNotFoundError, ProcessLookupError):
        return False
