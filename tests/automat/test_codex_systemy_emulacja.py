"""Odpowiedzi macOS i ścieżka Windows odtworzone na Linuksie (bez Maca i bez Windowsa).

macOS: po SIGTERM niezebrany lider daje `os.killpg(pgid, 0)` = EPERM; Windows: bez `os.killpg` i `signal.SIGKILL`,
start z `CREATE_NEW_PROCESS_GROUP`, zamykanie przez `taskkill /PID <pid> /T /F`.
"""

import errno
import importlib
import os
import signal
import subprocess
import sys
import time
import types

import pytest

from codex_atrapy import OCZEKIWANE, dobij, falszywy_serwer, kopia_stdout, lider, pidy, rura_zamknieta  # noqa: F401

import model_codex_katalog as katalog
import model_codex_proces as proces_codex

linux = pytest.mark.skipif(sys.platform != "linux", reason="odtworzenie macOS wymaga os.waitid z WNOWAIT")
PRAWDZIWE_KILLPG = os.killpg


def _killpg_jak_macos(pgid, sygnal):
    """EPERM, gdy lider grupy skończył się, a nikt go nie zebrał przez `wait`; inaczej prawdziwe killpg."""
    try:
        zombie = os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:
        zombie = None
    if zombie is not None:
        raise PermissionError(errno.EPERM, "Operation not permitted")
    return PRAWDZIWE_KILLPG(pgid, sygnal)


@linux
def test_odtworzenie_macos_daje_eperm_dla_niezebranego_lidera():
    proces = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    try:
        os.waitid(os.P_PID, proces.pid, os.WEXITED | os.WNOWAIT)  # czeka na koniec bez zbierania lidera
        with pytest.raises(PermissionError):
            _killpg_jak_macos(proces.pid, 0)
    finally:
        proces.wait()
    with pytest.raises(ProcessLookupError):
        _killpg_jak_macos(proces.pid, 0)


@linux
def test_macos_uruchom_konczy_bez_wyjatku(tmp_path, monkeypatch, kopia_stdout):
    monkeypatch.setattr(os, "killpg", _killpg_jak_macos)
    polecenie, plik = lider(tmp_path)
    try:
        with proces_codex.uruchom(polecenie, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as proces:
            assert proces.stdout.readline().strip() == b"gotowy"
        assert proces.returncode is not None and rura_zamknieta(kopia_stdout[0])
    finally:
        dobij(*pidy(plik))


@linux
def test_macos_lista_modeli_zwraca_modele(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "killpg", _killpg_jak_macos)
    program, kat = falszywy_serwer(tmp_path)
    modele = katalog.lista_modeli(program, dict(os.environ), str(kat), time.monotonic() + 30)
    assert tuple(m.id for m in modele) == OCZEKIWANE


@linux
def test_blad_sprzatania_nie_zamienia_listy_na_blad_polaczenia(tmp_path, monkeypatch):
    def killpg_z_bledem(pgid, sygnal):
        raise OSError(errno.EINVAL, "Invalid argument")

    monkeypatch.setattr(os, "killpg", killpg_z_bledem)
    program, kat = falszywy_serwer(tmp_path)
    modele = katalog.lista_modeli(program, dict(os.environ), str(kat), time.monotonic() + 30)
    assert tuple(m.id for m in modele) == OCZEKIWANE


def test_blad_przed_lista_dalej_daje_komunikat_o_odczycie(tmp_path):
    with pytest.raises(katalog.BladModelu, match="Nie udało się odczytać listy modeli"):
        katalog.lista_modeli(str(tmp_path / "brak-codexa"), dict(os.environ), str(tmp_path), time.monotonic() + 30)


class _PopenWindows:
    def __init__(self, polecenie, zyje=True, wynik=(b"", b""), **opcje):
        self.args, self.opcje, self.pid = polecenie, opcje, 4321
        self.returncode = None if zyje else 0
        self.stdin = self.stdout = self.stderr = None
        self._wynik = wynik

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 1 if self.returncode is None else self.returncode
        return self.returncode

    def communicate(self, input=None, timeout=None):
        if self._wynik is None:
            raise subprocess.TimeoutExpired(self.args, timeout)
        self.returncode = 0
        return self._wynik


@pytest.fixture
def windows(monkeypatch):
    """`sys.platform` = win32, podmieniony `subprocess`; `os.killpg` i `signal.SIGKILL` niedostępne jak na Windowsie."""
    stan = types.SimpleNamespace(popen=[], run=[], zyje=True, wynik=(b"ok", b""))

    def popen(polecenie, **opcje):
        stan.popen.append(_PopenWindows(polecenie, zyje=stan.zyje, wynik=stan.wynik, **opcje))
        return stan.popen[-1]

    def run(polecenie, **opcje):
        stan.run.append((polecenie, opcje))
        for p in stan.popen:
            p.returncode = 1
        return subprocess.CompletedProcess(polecenie, 0)

    zastepczy = types.SimpleNamespace(
        Popen=popen, run=run, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
        CREATE_NEW_PROCESS_GROUP=0x200, TimeoutExpired=subprocess.TimeoutExpired,
        CompletedProcess=subprocess.CompletedProcess,
    )
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(proces_codex, "subprocess", zastepczy)
    monkeypatch.delattr(os, "killpg")
    monkeypatch.delattr(signal, "SIGKILL")
    return stan


def _taskkill(stan):
    return [(p, o["timeout"]) for p, o in stan.run]


def test_windows_uruchom_creationflags_i_taskkill(windows):
    with proces_codex.uruchom(["codex", "login", "--device-auth"], stdout=subprocess.PIPE) as proces:
        pass
    assert proces.opcje["creationflags"] & 0x200 and "start_new_session" not in proces.opcje
    assert _taskkill(windows) == [(["taskkill", "/PID", "4321", "/T", "/F"], proces_codex.CZAS_TASKKILL)]
    assert proces.returncode is not None


def test_windows_wykonaj_po_limicie_konczy_drzewo(windows):
    windows.wynik = None
    with pytest.raises(subprocess.TimeoutExpired):
        proces_codex.wykonaj(["codex", "exec", "-"], timeout=1, input="x")
    assert "start_new_session" not in windows.popen[0].opcje
    assert [p for p, _ in _taskkill(windows)] == [["taskkill", "/PID", "4321", "/T", "/F"]]


def test_windows_proces_zakonczony_sam_bez_taskkill(windows):
    wynik = proces_codex.wykonaj(["codex", "login", "status"], timeout=1)
    assert (wynik.returncode, wynik.stdout) == (0, b"ok")
    windows.zyje = False
    with proces_codex.uruchom(["codex", "login", "status"]):
        pass
    assert windows.run == []


def test_regula_windows_wykrywa_powrot_do_killpg(windows, monkeypatch):
    """Kontrprzykład: sprzątanie grupą POSIX na „Windowsie” pada, więc test wyżej wykryłby powrót do killpg."""
    monkeypatch.setattr(proces_codex, "windows", lambda: False)
    with pytest.raises(AttributeError):
        with proces_codex.uruchom(["codex"]):
            pass


@linux
@pytest.mark.parametrize("modul_nazwa, funkcja", [
    ("codex_atrapy", "zyje"),
    ("test_codex_grupa_procesow", "_zyje"),
])
@pytest.mark.parametrize("odczyt, oczekiwane", [
    (ProcessLookupError(errno.ESRCH, "No such process"), False),
    (FileNotFoundError(errno.ENOENT, "No such file or directory"), False),
    ("123456 (python3) Z 1 1 1", False),
    ("123456 (python3) X 1 1 1", False),
    ("123456 (python3) S 1 1 1", True),
])
def test_zyje_obsluguje_wyscig_toctou_i_stany_proc_stat(monkeypatch, modul_nazwa, funkcja, odczyt, oczekiwane):
    """Wyścig TOCTOU na Linuksie: każde sprawdzenie /proc/<pid>/stat znosi ENOENT, ESRCH oraz stany Z i X."""
    modul = importlib.import_module(modul_nazwa)
    monkeypatch.setattr(os, "kill", lambda pid, sygnal: None)

    def czytaj(self, *args, **kwargs):
        if isinstance(odczyt, Exception):
            raise odczyt
        return odczyt

    monkeypatch.setattr(modul.Path, "read_text", czytaj)
    assert getattr(modul, funkcja)(123456) is oczekiwane
