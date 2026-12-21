"""Porównanie zapisanych wymogów bez uruchamiania modelu."""

import runpy
from pathlib import Path

import pytest

@pytest.fixture(scope="module")
def porownaj():
    skrypt = Path(__file__).resolve().parents[2] / "bin" / "porownaj-wymogi.py"
    return runpy.run_path(str(skrypt))["porownaj_oferte"]


@pytest.mark.parametrize(
    ("produkcja", "mile", "zgodne"),
    [(["ZNAJOMOŚĆ   SQL &amp; Python"], [], 1),
     ([], ["Znajomość SQL & Python"], 0),
     (["Znajomość SQL & Python", "Znajomość SQL & Python"], [], 2)],
)
def test_doslownosc_uwzglednia_rodzaj_i_liczbe_wystapien(produkcja, mile, zgodne, porownaj):
    wzorzec = {"oferta": "1/2", "wartosci": {
        "required_qualifications": ["Znajomość SQL & Python"] * 2,
        "work_mode": "zdalnie",
    }, "pola": [{"pole": "required_qualifications[1]", "min": 0.7, "najslabszy_token": "SQL"}]}
    wynik = {"stan": "ok", "kluczowe": produkcja, "mile_widziane": mile, "pola": {"work_mode": "hybrydowo"},
             "kontrola": {"wymogi_poza_tekstem": []}}
    raport = porownaj(wzorzec, wynik)
    assert raport["zgodne"] == zgodne
    assert raport["wzorzec"] == 2
    assert raport["poza_tekstem"] == []
    roznica_pola = next(r for r in raport["roznice"] if r["pole"] == "work_mode")
    assert roznica_pola["produkcja"] == "hybrydowo"
    if zgodne == 1:
        brak = next(r for r in raport["roznice"] if r["pole"] == "required_qualifications[1]")
        assert brak["wzorzec_min"] == 0.7
        assert brak["produkcja"] is None


def test_brak_wyniku_nie_spelnia_kontroli_tekstu(porownaj):
    raport = porownaj({"oferta": "1/2", "wartosci": {}}, None)
    assert raport["poza_tekstem"] is None
    assert raport["stan"] == "brak"
