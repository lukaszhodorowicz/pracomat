"""Zamykanie Codexa na prawdziwych procesach i lista modeli z fałszywego Codex App Server.

Ten plik biegnie też w procesie `systemy` na macOS i Windows (.github/workflows/systemy.yml).
"""

import functools
import os
import subprocess
import sys
import time

import pytest

from codex_atrapy import OCZEKIWANE, dobij, falszywy_serwer, kopia_stdout, lider, pidy, rura_zamknieta  # noqa: F401

import model_codex_katalog as katalog
import model_codex_proces as proces_codex
from model_api import BladModelu

# Start dwóch interpreterów na runnerach macOS i Windows trwa dłużej niż na serwerze.
CZAS_STARTU = 1.0 if sys.platform == "linux" else 6.0
LIMIT_TESTU = 0.3 if sys.platform == "linux" else 2.0


def test_uruchom_zatrzymuje_lidera_i_potomka(tmp_path, kopia_stdout):
    polecenie, plik = lider(tmp_path)
    try:
        with proces_codex.uruchom(polecenie, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as proces:
            assert proces.stdout.readline().strip() == b"gotowy"
        assert proces.returncode is not None, "Proces Codexa nadal żyje"
        assert rura_zamknieta(kopia_stdout[0]), "Potomek Codexa nadal żyje"
        assert pidy(plik)[0] == proces.pid
    finally:
        dobij(*pidy(plik))


def test_wykonaj_po_limicie_zatrzymuje_lidera_i_potomka(tmp_path, kopia_stdout):
    polecenie, plik = lider(tmp_path)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            proces_codex.wykonaj(polecenie, timeout=CZAS_STARTU, stdin=subprocess.DEVNULL)
        assert pidy(plik) != (0, 0), "Potomek nie wystartował przed limitem"
        assert rura_zamknieta(kopia_stdout[0]), "Lider albo potomek Codexa nadal żyje"
    finally:
        dobij(*pidy(plik))


def test_proces_zakonczony_sam_przed_sprzataniem():
    with proces_codex.uruchom([sys.executable, "-c", "print('koniec')"], stdout=subprocess.PIPE) as proces:
        assert proces.stdout.read().strip() == b"koniec"
        proces.wait(timeout=20)
    assert proces.returncode == 0
    wynik = proces_codex.wykonaj([sys.executable, "-c", "print('wynik')"], timeout=20, text=True)
    assert (wynik.returncode, wynik.stdout.strip()) == (0, "wynik")


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM i SIGKILL są tylko na Uniksie")
def test_potomek_ignorujacy_sigterm_konczy_sigkill(tmp_path, monkeypatch, kopia_stdout):
    monkeypatch.setattr(proces_codex, "CZAS_SIGTERM", 0.3)
    polecenie, plik = lider(tmp_path, "ignoruj")
    try:
        with proces_codex.uruchom(polecenie, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as proces:
            assert proces.stdout.readline().strip() == b"gotowy"
            start = time.monotonic()
        assert time.monotonic() - start >= 0.3
        assert rura_zamknieta(kopia_stdout[0]), "SIGKILL nie zatrzymał grupy"
    finally:
        dobij(*pidy(plik))


@pytest.fixture(params=["system", "watki"])
def lista(request, monkeypatch):
    """`system` = rury jak na danym systemie; `watki` = czytanie wątkiem jak na Windowsie, na każdym systemie."""
    if request.param == "watki":
        monkeypatch.setattr(katalog, "_protokol", functools.partial(katalog._protokol, watki=True))
    return katalog.lista_modeli


def test_lista_modeli_z_falszywego_serwera(tmp_path, lista):
    program, kat = falszywy_serwer(tmp_path)
    modele = lista(program, dict(_srodowisko()), str(kat), time.monotonic() + 30)
    assert tuple(m.id for m in modele) == OCZEKIWANE
    assert modele[0].poziomy == ("low", "high") and modele[0].polecany is True


def test_serwer_bez_odpowiedzi_to_blad_limitu(tmp_path, lista):
    program, kat = falszywy_serwer(tmp_path)
    start = time.monotonic()
    with pytest.raises(BladModelu) as blad:
        lista(program, dict(_srodowisko(), ATRAPA_TRYB="milczy"), str(kat), start + LIMIT_TESTU)
    assert str(blad.value) == katalog.BLAD_LIMITU
    assert time.monotonic() - start < LIMIT_TESTU + proces_codex.CZAS_SIGTERM + 3


def _srodowisko():
    return {k: v for k, v in os.environ.items() if k != "ATRAPA_TRYB"}
