"""Odczyt odpowiedzi modelu pól: JSON albo jawny znacznik błędu oraz pewność pól odtworzona z zapisanych tokenów prototypu."""

import json
import math
from pathlib import Path

import pytest

from odsiew.model_pol import odczyt

# Zapis prototypu ma p zaokrąglone do 4 miejsc, a min i średnią do 3: różnica o jedną tysięczną jest w normie.
DOKLADNOSC = 0.001 + 1e-9
PROBKA = json.loads((Path(__file__).parent / "fixtures" / "model_pol_pewnosc.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("tekst", [
    '{"work_mode": "zdalna"}',
    '```json\n{"work_mode": "zdalna"}\n```',
    '```\n{"work_mode": "zdalna"}```',
    '<think>\nnamysł\n</think>\n\n{"work_mode": "zdalna"}',
])
def test_json_z_odpowiedzi(tekst):
    assert odczyt.json_z(tekst) == {"work_mode": "zdalna"}


@pytest.mark.parametrize("tekst", ["", "Nie znalazłem pól.", '{"work_mode": "zdalna"', '["zdalna"]', "```json\n```"])
def test_niepoprawny_json_to_jawny_znacznik_bledu(tekst):
    wynik = odczyt.json_z(tekst)
    assert isinstance(wynik, odczyt.NieczytelnyJSON)
    assert wynik != {} and not wynik
    assert wynik.tekst == tekst and wynik.powod


def _odpowiedz_serwera(probka):
    """Odpowiedź w kształcie llama.cpp (`completion_probabilities` z logprob) z zapisanych tokenów i prawdopodobieństw."""
    def lp(p):
        return math.log(p) if p > 0 else -1e9

    return {
        "content": "".join(t["token"] for t in probka["tokeny"]),
        "completion_probabilities": [
            {"token": t["token"], "logprob": lp(t["p"]),
             "top_logprobs": [{"token": a, "logprob": lp(p)} for a, p in t["alternatywy"]]}
            for t in probka["tokeny"]
        ],
    }


def test_pewnosc_pol_odtworzona_z_zapisanych_tokenow():
    pola = {q["pole"]: q for q in odczyt.pola(_odpowiedz_serwera(PROBKA))}
    assert set(PROBKA["oczekiwane"]) <= set(pola)
    for pole, oczekiwane in PROBKA["oczekiwane"].items():
        for miara in ("min", "srednia"):
            assert pola[pole][miara] == pytest.approx(oczekiwane[miara], abs=DOKLADNOSC), (pole, miara)
        assert pola[pole]["tokenow"] == oczekiwane["tokenow"], pole
        assert pola[pole]["najslabszy_token"] == oczekiwane["najslabszy_token"], pole
    assert pola["work_mode"]["wartosc"] == "zdalna" and pola["office_cities[0]"]["wartosc"] == "Warszawa"


def test_zakresy_wskazuja_wartosci_pol_i_elementy_list():
    tekst = '{"work_mode": "zdalna", "office_cities": ["Kraków", "Gdańsk"], "min_years_experience": null}'
    zakresy = {pole: tekst[od:do] for pole, od, do, _ in odczyt.zakresy(tekst)}
    assert zakresy == {"work_mode": '"zdalna"', "office_cities": '["Kraków", "Gdańsk"]', "office_cities[0]": "Kraków",
                       "office_cities[1]": "Gdańsk", "min_years_experience": "null"}


def test_pole_bez_tokenow_wartosci_nie_ma_pewnosci():
    tok = [(0, 1, "{", 0.5, []), (1, 2, "}", 0.5, [])]
    assert odczyt.pewnosc(tok, 0, 2) is None
