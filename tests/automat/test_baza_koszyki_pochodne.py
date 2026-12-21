"""Koszyki stałe z fikcyjnej bazy i odpowiedzi atrapy bramy."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from automat import baza_koszyki_pochodne as pochodne
from automat import baza_koszyki_zdania
from automat.brama import BladOdpowiedzi
from test_baza_koszyki_katalog import Atrapa
from test_baza_koszyki_przypisanie import tekst


DANE = Path(__file__).resolve().parents[2] / "dane" / "przyklad"


def zdania_pliku(zdania, nazwa):
    return [z for z in zdania if z["plik"] == f"00-rdzen/{nazwa}.md"]


def test_doswiadczenie_zachowuje_zdania_i_sekcje():
    zdania = baza_koszyki_zdania.zdania(DANE)
    praca = zdania_pliku(zdania, "doswiadczenie")
    wynik = pochodne.doswiadczenie(zdania)
    naglowki = list(dict.fromkeys(z["sekcja"] for z in praca))
    assert len(naglowki) > 1
    assert wynik["zdania"] == [z["nr"] for z in praca]
    assert wynik["sekcje"] == [
        {"naglowek": naglowek, "zdania": [z["nr"] for z in praca if z["sekcja"] == naglowek]}
        for naglowek in naglowki
    ]


def test_wyksztalcenie_pomija_przypisane():
    zdania = baza_koszyki_zdania.zdania(DANE)
    edukacja = [z["nr"] for z in zdania_pliku(zdania, "edukacja-certyfikaty")]
    assert len(edukacja) > 1
    assert pochodne.wyksztalcenie(zdania, {1: edukacja[:1]})["zdania"] == edukacja[1:]


def test_pusty_plik_edukacji(tmp_path):
    plik = tmp_path / "baza-nowa/00-rdzen/edukacja-certyfikaty.md"
    plik.parent.mkdir(parents=True)
    plik.touch()
    zdania = baza_koszyki_zdania.zdania(tmp_path)
    assert pochodne.wyksztalcenie(zdania, {})["zdania"] == []


def test_stale_po_tematycznych_i_osiagniecia_kopiuja_zdania(tmp_path):
    zdania = baza_koszyki_zdania.zdania(DANE)
    praca = zdania_pliku(zdania, "doswiadczenie")
    pierwszy, drugi = [z["nr"] for z in praca[:2]]
    katalog = {"pozycje": [
        {"nr": 1, "nazwa": "Projekty", "rodzaj": "tematyczny"},
        {"nr": 2, "nazwa": "Narzędzia", "rodzaj": "tematyczny"},
    ]}
    tematyczne = {1: [drugi, pierwszy], 2: []}
    odpowiedzi = [
        {"koszyk": "Projekty", "zdania": [drugi, pierwszy]},
        {"koszyk": "Narzędzia", "zdania": []},
        {"koszyk": "Doświadczenie zawodowe", "zdania": [pierwszy]},
    ]
    brama = Atrapa(*odpowiedzi)
    wynik = pochodne.zbuduj(None, zdania, katalog, tematyczne, dane=tmp_path, brama=brama)
    assert [k["nr"] for k in wynik] == [3, 4, 5]
    assert wynik[1]["zdania"] == [pierwszy, drugi]
    assert wynik[1]["z_koszykow"] == {str(pierwszy): [1, 3], str(drugi): [1]}
    assert tematyczne == {1: [drugi, pierwszy], 2: []}
    assert [tekst(w) for w in brama.wywolania] == [
        "".join(f"{z['nr']}. {z['tekst']}\n" for z in praca[:2]),
        "",
        "".join(f"{z['nr']}. {z['tekst']}\n" for z in praca),
    ]
    assert [json.loads((tmp_path / f"koszyki/wyniki/k7-{nr:02}.json").read_text())
            for nr in range(1, 4)] == odpowiedzi


@pytest.mark.parametrize("druga_poprawna", [False, True])
def test_osiagniecia_odrzucaja_numery_spoza_wejscia(druga_poprawna):
    bledna = {"koszyk": "Projekty", "zdania": [1]}
    poprawna = {"koszyk": "Projekty", "zdania": [41]}
    brama = Atrapa(bledna, poprawna if druga_poprawna else bledna)
    stan = Mock()

    def wywolaj():
        return pochodne.osiagniecia_koszyka(
            None, "Projekty", [{"nr": 41, "tekst": "**Ukończono** cztery projekty."}],
            brama=brama, stan=stan,
        )

    if druga_poprawna:
        assert wywolaj() == poprawna
        assert stan.zapisz_krok.call_args.args[2]["wynik"] == "ok"
    else:
        with pytest.raises(BladOdpowiedzi, match=r"K7.*zdanie 1.*spoza wejścia") as blad:
            wywolaj()
        assert stan.zapisz_krok.call_args.args[2]["powod"] == str(blad.value)
    assert len(brama.wywolania) == 2
    assert all(tekst(w) == "41. **Ukończono** cztery projekty.\n" for w in brama.wywolania)
