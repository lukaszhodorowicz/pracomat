"""Krok cyklu „ocena”: miejsce po „wymogi”, wywołanie `odsiew.ocena_uruchom`, statusy, etykiety, `--na-sucho` i blokowanie `wybor`."""

import json
import types
from pathlib import Path

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import cykl, cykl_ocena, dziennik_slowa, strona_dziennik_historia


def test_ocena_stoi_po_wymogach_i_przed_wyborem():
    assert cykl.KROKI == (
        "czujka", "odsiew", "pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok", "audyt_formatu", "strona",
    )
    assert cykl.ZALEZNOSCI["ocena"] == "wymogi"
    assert cykl.ZALEZNOSCI["wybor"] == "ocena"


def test_etykiety_kroku_ocena():
    assert dziennik_slowa.KROKI_SZUKANIA["ocena"] == "Liczenie dopasowania ofert"
    assert strona_dziennik_historia.KROKI_KROTKIE["ocena"] == "Dopasowanie"


class Podproces:
    def __init__(self, wynik=None, kod=0):
        self.wynik, self.kod, self.arg = wynik, kod, None

    def __call__(self, arg):
        self.arg = arg
        if self.wynik is not None:
            Path(arg[arg.index("--wynik-json") + 1]).write_text(
                json.dumps(self.wynik, ensure_ascii=False), encoding="utf-8"
            )
        return self.kod


@pytest.fixture
def atrapa_cyklu(tmp_path):
    return types.SimpleNamespace(
        kon=None, tmp=tmp_path, odsiew_toml=tmp_path / "odsiew.toml",
        a=types.SimpleNamespace(config=str(tmp_path / "automat.toml"), na_sucho=False),
    )


def zegar(*chwile):
    return iter(chwile).__next__


def test_krok_ocena_woluje_podproces_bez_tylko_id_i_zapisuje_liczby_w_uwagach(atrapa_cyklu):
    p = Podproces({"status": "ok", "zapisane": 5, "ocenione": 3, "bez_procentu": 2, "bledy_oceny": 0, "duble": 1}, 0)
    status, kod, uwagi = cykl_ocena.krok_cyklu(atrapa_cyklu, p, zegar(10.0, 28.4))
    assert (status, kod) == ("ok", 0)
    assert p.arg[0] == "odsiew.ocena_uruchom"
    assert "--tylko-id" not in p.arg
    assert "--na-sucho" not in p.arg
    assert p.arg[p.arg.index("--config-automatu") + 1] == str(atrapa_cyklu.tmp / "automat.toml")
    assert p.arg[p.arg.index("--config") + 1] == str(atrapa_cyklu.tmp / "odsiew.toml")
    assert "oceniono: 3" in uwagi
    assert "bez procentu: 2" in uwagi
    assert "czas: 18 s" in uwagi


@pytest.mark.parametrize(("wynik", "kod", "status", "fragment"), [
    ({"status": "pominiety", "powod": "czeka: serwer zajęty", "ocenione": 1, "bez_procentu": 0, "pozostalo": 4}, 0, "pominiety", "serwer zajęty"),
    ({"status": "ostrzezenie", "powod": "limit czasu biegu", "ocenione": 2, "bez_procentu": 1, "pozostalo": 3}, 3, "ostrzezenie", "limit czasu biegu"),
    ({"status": "blad", "powod": "agent niedostępny", "ocenione": 0, "bez_procentu": 0, "pozostalo": 2}, 1, "blad", "agent niedostępny"),
])
def test_statusy_kroku_ocena(atrapa_cyklu, wynik, kod, status, fragment):
    p = Podproces(wynik, kod)
    st, k, uwagi = cykl_ocena.krok_cyklu(atrapa_cyklu, p, zegar(0.0, 5.0))
    assert (st, k) == (status, kod)
    assert fragment in uwagi
    assert f"oceniono: {wynik['ocenione']}" in uwagi
    assert f"bez procentu: {wynik['bez_procentu']}" in uwagi


def test_na_sucho_przekazuje_flage_i_zwraca_status_na_sucho(atrapa_cyklu):
    atrapa_cyklu.a.na_sucho = True
    p = Podproces({"status": "na_sucho", "oferty": 4}, 0)
    status, kod, uwagi = cykl_ocena.krok_cyklu(atrapa_cyklu, p, zegar(0.0, 1.0))
    assert (status, kod) == ("na_sucho", 0)
    assert "--na-sucho" in p.arg
    assert "--tylko-id" not in p.arg
    assert "ofert do oceny: 4" in uwagi


def test_podproces_bez_wyniku_to_blad(atrapa_cyklu):
    status, kod, uwagi = cykl_ocena.krok_cyklu(atrapa_cyklu, Podproces(kod=1), zegar(0.0, 2.0))
    assert (status, kod) == ("blad", 1)
    assert "bez wyniku" in uwagi


@pytest.mark.parametrize(("status", "wybor"), [
    ("blad", "zalezny"),
    ("pominiety", "ok"),
    ("ostrzezenie", "ok"),
    ("na_sucho", "ok"),
    ("ok", "ok"),
])
def test_tylko_blad_oceny_blokuje_wybor(status, wybor):
    c = cykl.Cykl.__new__(cykl.Cykl)
    c.statusy, c.a, wiersze = {"wymogi": "ok"}, types.SimpleNamespace(na_sucho=True), []
    c.zapisz = lambda krok, st, *_: wiersze.append((krok, st))
    c.krok("ocena", lambda: (status, "-", ""))
    c.krok("wybor", lambda: ("ok", 0, ""))
    assert wiersze == [("ocena", status), ("wybor", wybor)]


def test_blad_wymogow_blokuje_ocene_i_wybor():
    c = cykl.Cykl.__new__(cykl.Cykl)
    c.statusy, c.a, wiersze = {"pytania_trybu": "ok"}, types.SimpleNamespace(na_sucho=True), []
    c.zapisz = lambda krok, st, *_: wiersze.append((krok, st))
    c.krok("wymogi", lambda: ("blad", 1, "serwer padł"))
    c.krok("ocena", lambda: ("ok", 0, ""))
    c.krok("wybor", lambda: ("ok", 0, ""))
    assert wiersze == [("wymogi", "blad"), ("ocena", "zalezny"), ("wybor", "zalezny")]
