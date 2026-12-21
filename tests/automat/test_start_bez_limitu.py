"""Cykl i próba uruchomione z panelu działają do końca: bez limitu czasu, a „trwa” wynika z żywego procesu, nie z wieku wpisu."""

import datetime
import os
import re
import threading
from pathlib import Path
from unittest import mock

import pytest
from atrapa_procesu import proces

from automat import start_cykl, start_proba

MODULY = pytest.mark.parametrize("modul", [start_cykl, start_proba], ids=["cykl", "proba"])


class Kon(dict):
    plik = Path("automat.toml")


@pytest.fixture
def kon(tmp_path):
    with mock.patch.object(start_cykl.agent_zdarzenia, "emituj_cykl_koniec"):
        yield Kon({"sciezki.stan_db": str(tmp_path / "stan.db")})


def sprzed(modul, **ile) -> str:
    """Czas startu sprzed `ile`, w tym samym zapisie co `modul._teraz()` (cykl ze strefą, próba bez)."""
    teraz = datetime.datetime.fromisoformat(modul._teraz())
    return (teraz - datetime.timedelta(**ile)).isoformat(timespec="seconds")


@MODULY
@pytest.mark.parametrize("ile", [{"minutes": 32}, {"hours": 7}, {"days": 3}], ids=str)
def test_dlugi_bieg_z_zywym_procesem_trwa_i_odrzuca_drugi_start(modul, ile, kon):
    start = sprzed(modul, **ile)
    with proces(modul, kon) as atrapa:
        with mock.patch.object(modul, "_teraz", return_value=start):
            assert modul.uruchom(kon)
        assert modul.trwa(kon)
        assert not modul.uruchom(kon)
        assert modul.stan(kon)["start"] == start  # odrzucony start nie nadpisał wpisu
        atrapa.zakoncz(modul, kon)
        assert len(atrapa.wywolania) == 1
    assert not modul.trwa(kon)
    assert modul.stan(kon)["kod"] == 0


@MODULY
@pytest.mark.parametrize("obcy_pid", [0, 100000], ids=["ta_sama_strona", "po_restarcie_strony"])
def test_swiezy_wpis_bez_procesu_nie_blokuje_startu(modul, obcy_pid, kon):
    modul._zapisz(kon, {"start": modul._teraz(), "koniec": "", "kod": None, "pid": os.getpid() + obcy_pid})
    assert not modul.trwa(kon)
    with proces(modul, kon):
        assert modul.uruchom(kon)
        assert modul.trwa(kon)


@MODULY
def test_proces_ktory_zniknal_bez_zapisu_wyniku_nie_blokuje_startu(modul, kon, monkeypatch):
    monkeypatch.setattr(threading, "excepthook", lambda _: None)  # wątek celowo pada
    with proces(modul, kon, blad=RuntimeError("wątek padł")):
        assert modul.uruchom(kon)
    assert modul.stan(kon)["koniec"] == ""
    assert not modul.trwa(kon)
    with proces(modul, kon):
        assert modul.uruchom(kon)


@MODULY
def test_proces_nie_dostaje_limitu_czasu(modul, kon):
    with proces(modul, kon) as atrapa:
        assert modul.uruchom(kon)
    assert len(atrapa.wywolania) == 1
    assert "timeout" not in atrapa.wywolania[0]


@MODULY
def test_nieudane_uruchomienie_daje_kod_minus_1(modul, kon):
    with proces(modul, kon, blad=FileNotFoundError("python3")):
        assert modul.uruchom(kon)
    assert modul.stan(kon)["kod"] == -1
    assert not modul.trwa(kon)


def test_opis_kodu_minus_1_mowi_tylko_o_uruchomieniu():
    assert start_cykl.opis_kodu(-1) == "Nie udało się uruchomić cyklu."


@MODULY
def test_w_pliku_nie_ma_stalej_z_limitem(modul):
    zrodlo = Path(modul.__file__).read_text(encoding="utf-8")
    assert not re.search(r"LIMIT|STARA|TimeoutExpired", zrodlo)
    limity = [w for w in zrodlo.splitlines() if "timeout=" in w]
    assert all("sqlite3.connect" in w for w in limity)  # zostaje tylko oczekiwanie na bazę
