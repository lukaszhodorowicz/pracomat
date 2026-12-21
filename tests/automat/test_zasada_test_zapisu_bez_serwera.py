"""Zasada z AGENTS.md (Lekcje z odrzuceń, Testy): testy samego zapisu ustawień i renderowania bez serwera HTTP.

Pilnuje jej `tests/straznik_portu.py` podczas zwykłego biegu każdego takiego testu. Tu sprawdzamy, że
strażnik działa w każdej formie testu, że jest włączony, a przypięte testy ustawień istnieją i przechodzą.
"""

from __future__ import annotations

import os
import textwrap
from pathlib import Path
from unittest import mock

import pytest

from straznik_portu import PRZYPIETE, TESTY, ZASTANE_Z_SERWEREM, StraznikPortu, klucz, pary, wykryj

PRZYPADKI = sorted(pary(PRZYPIETE))


class Bieg:
    """Wtyczka pytest: uruchamia w tym procesie tylko wskazane testy i zbiera ich błędy."""

    def __init__(self, katalog: Path, przypadki: set[tuple[str, str]], *wtyczki) -> None:
        self.katalog, self.przypadki = katalog, przypadki
        self.zakonczone: set[tuple[str, str]] = set()
        self.bledy: dict[tuple[str, str], str] = {}
        self.teraz = ("", "")
        pliki = sorted({str(katalog / p) for p, _ in przypadki if (katalog / p).is_file()})
        opcje = ["-q", "-p", "no:cacheprovider", "-p", "no:faulthandler", f"--rootdir={katalog}"]
        with mock.patch.dict(os.environ):  # zagnieżdżony pytest kasuje PYTEST_CURRENT_TEST
            pytest.main([*opcje, *pliki], plugins=[self, *wtyczki])

    def pytest_collection_modifyitems(self, items: list) -> None:
        items[:] = [i for i in items if klucz(i, self.katalog) in self.przypadki]

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.teraz = klucz(item, self.katalog)
        yield
        self.zakonczone.add(self.teraz)

    def pytest_runtest_logreport(self, report) -> None:
        if report.failed:
            self.bledy[self.teraz] = f"{self.bledy.get(self.teraz, '')}{report.longrepr}\n"

    def sprawdz(self, przypadek: tuple[str, str]) -> None:
        assert przypadek in self.zakonczone, f"brak testu {'::'.join(przypadek)}"
        assert przypadek not in self.bledy, self.bledy.get(przypadek)


@pytest.fixture(scope="module")
def bieg() -> Bieg:
    """Jeden bieg wszystkich przypiętych testów; strażnika włącza `tests/conftest.py`, jak w zwykłym biegu."""
    return Bieg(TESTY, set(PRZYPADKI))


@pytest.mark.parametrize("przypadek", PRZYPADKI, ids="::".join)
def test_zapis_i_renderowanie_ustawien_bez_portu(bieg, przypadek):
    bieg.sprawdz(przypadek)


def test_straznik_jest_wlaczony_w_zwyklym_biegu(request):
    assert any(type(w) is StraznikPortu for w in request.config.pluginmanager.get_plugins())


def test_listy_wskazuja_wykrywane_testy():
    assert not pary(PRZYPIETE) & pary(ZASTANE_Z_SERWEREM)
    braki = [(p, n) for p, n in pary(PRZYPIETE) | pary(ZASTANE_Z_SERWEREM) if n not in wykryj(TESTY / p)]
    assert not braki, f"testy zniknęły albo nie wywołują już zapisu ani renderowania w procesie: {sorted(braki)}"


# Kontrola na próbkach: każda forma testu i każde miejsce startu serwera.
WSTEP = """
import http.server, unittest
import pytest
from automat import ustawienia_zapis as uz

def port():
    http.server.HTTPServer(("127.0.0.1", 0), None).server_close()

"""
PROBKI = {
    "funkcja": """
        def test_zapis():
            port()
            uz.zapisz_wiele({}, {})
    """,
    "funkcja_z_parametrem_i_polknietym_wyjatkiem": """
        @pytest.mark.parametrize("n", [1, 2])
        def test_zapis(n):
            try:
                port()
            except AssertionError:
                pass
            uz.zapisz_wiele({}, {})
    """,
    "fixture_modulu": """
        @pytest.fixture(scope="module")
        def serwer():
            port()

        def test_zapis(serwer):
            uz.zapisz_wiele({}, {})
    """,
    "odziedziczony_setUp_w_klasie_o_innej_nazwie": """
        class Baza(unittest.TestCase):
            def setUp(self):
                port()

        class TestZwykly(unittest.TestCase):
            def zapis(self):
                uz.zapisz_wiele({}, {})

            def test_inny(self):
                self.zapis()

        class TestPrzeniesiony(TestZwykly, Baza):
            def test_zapis(self):
                self.zapis()
    """,
    "setUpClass": """
        class TestDowolny(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                port()

            def test_zapis(self):
                uz.zapisz_wiele({}, {})
    """,
    "setUpModule": """
        def setUpModule():
            port()

        class TestDowolny(unittest.TestCase):
            def test_zapis(self):
                uz.zapisz_wiele({}, {})
    """,
    "sprzatanie": """
        class TestDowolny(unittest.TestCase):
            def tearDown(self):
                port()

            def test_zapis(self):
                uz.zapisz_wiele({}, {})
    """,
}


def _probka(katalog: Path, nazwa: str, tresc: str) -> Bieg:
    plik = katalog / f"test_probka_{nazwa}.py"
    plik.write_text(WSTEP + textwrap.dedent(tresc), encoding="utf-8")
    return Bieg(katalog, {(plik.name, "test_zapis")}, StraznikPortu(katalog))


@pytest.mark.parametrize("nazwa", PROBKI)
def test_kontrola_wykrywa_port_w_kazdej_formie_testu(tmp_path, nazwa):
    b = _probka(tmp_path, nazwa, PROBKI[nazwa])
    with pytest.raises(AssertionError, match="otwarty port HTTP"):
        b.sprawdz((f"test_probka_{nazwa}.py", "test_zapis"))


def test_kontrola_przepuszcza_zapis_w_procesie_i_zglasza_brak_testu(tmp_path):
    b = _probka(tmp_path, "poprawna", "def test_zapis():\n    uz.zapisz_wiele({}, {})\n")
    b.sprawdz(("test_probka_poprawna.py", "test_zapis"))
    with pytest.raises(AssertionError, match="brak testu"):
        b.sprawdz(("test_probka_poprawna.py", "test_usuniety"))
