"""Izolacja globalnego stanu odsiewu między biegami i między testami w jednym procesie."""

from __future__ import annotations

import copy
import json
import sys
from unittest.mock import Mock

import pytest

import pomoc_odsiew as po
from odsiew import koszty, opisy, raport, uruchom, wiersze, zwiad
from odsiew import ustawienia as ust


def _stan_wierszy() -> dict:
    return {
        "MAG": wiersze.MAG,
        "NA_SUCHO": wiersze.NA_SUCHO,
        "TYLKO_ID": wiersze.TYLKO_ID,
        "SCISLE_ID": wiersze.SCISLE_ID,
        "ZAREZERWOWANE_DLA_PYTAN": set(wiersze.ZAREZERWOWANE_DLA_PYTAN),
        "PLANOWANE": list(wiersze.PLANOWANE),
        "WYCZYSZCZONE": dict(wiersze.WYCZYSZCZONE),
    }


CZYSTE_WIERSZE = {
    "MAG": None,
    "NA_SUCHO": False,
    "TYLKO_ID": None,
    "SCISLE_ID": False,
    "ZAREZERWOWANE_DLA_PYTAN": set(),
    "PLANOWANE": [],
    "WYCZYSZCZONE": {},
}


@pytest.mark.parametrize(
    ("tryb", "flagi", "oczekiwany_kod"),
    [
        ("tylko_id_puste", ["--tylko-id", "{cele_puste}"], 0),
        ("tylko_id_niepuste", ["--tylko-id", "{cele_id}"], 0),
        ("scisle_id", ["--tylko-id", "{cele_id}", "--scisle-id"], 0),
        ("na_sucho", ["--na-sucho", "--tylko-id", "{cele_id}"], 0),
        ("tylko_opisy", ["--tylko-opisy", "--tylko-id", "{cele_puste}"], 0),
        ("przelicz_tryb", ["--przelicz-tryb", "--tylko-id", "{cele_id}"], 0),
        ("blad_konfiguracji", ["--tylko-id", "{cele_id}", "--scisle-id"], None),
    ],
)
def test_uruchom_main_zeruje_stan_wierszy_po_biegu(tmp_path, monkeypatch, tryb, flagi, oczekiwany_kod):
    kat = po.konfiguracja([po.wiersz(1)], katalog=tmp_path)
    cele_puste = kat / "puste.json"
    cele_puste.write_text("{}", encoding="utf-8")
    cele_id = kat / "id.json"
    cele_id.write_text('{"625": [1]}', encoding="utf-8")
    konfig = kat / ("brak.toml" if tryb == "blad_konfiguracji" else "odsiew.toml")

    atrapa = po.AtrapaModelu({})
    monkeypatch.setattr(ust.brama_modelu, "zapytaj_model", atrapa.zapytaj)
    monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", atrapa.agent)
    po.atrapa_modelu_pol(monkeypatch)
    monkeypatch.setattr(zwiad, "warstwy", None)
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    monkeypatch.setattr(opisy, "dociagnij_opisy", Mock(return_value={"ok": 0, "cele": 0, "blad": 0, "krotkie": 0}))

    podstawienia = {"cele_puste": str(cele_puste), "cele_id": str(cele_id)}
    argv = ["--config", str(konfig), *[a.format(**podstawienia) for a in flagi]]
    if oczekiwany_kod is None:
        with pytest.raises(SystemExit):
            uruchom.main(argv)
    else:
        assert uruchom.main(argv) == oczekiwany_kod

    assert _stan_wierszy() == CZYSTE_WIERSZE
    assert raport.ALARM_AI == []


@pytest.mark.parametrize(
    ("pole", "brudna_wartosc", "zmiana_w_srodku"),
    [
        ("TYLKO_ID", {625: {99}}, {625: {1}}),
        ("SCISLE_ID", True, True),
        ("NA_SUCHO", True, True),
        ("ZAREZERWOWANE_DLA_PYTAN", {(625, 99)}, {(625, 1)}),
        ("PLANOWANE", [("pula", 625, {"id": 99})], [("pula", 625, {"id": 1})]),
        ("WYCZYSZCZONE", {625: {99}}, {625: {1}}),
    ],
)
def test_osobna_pula_zeruje_na_wejsciu_i_przywraca_na_wyjsciu(monkeypatch, pole, brudna_wartosc, zmiana_w_srodku):
    monkeypatch.setattr(wiersze, pole, copy.deepcopy(brudna_wartosc))
    with po.osobna_pula():
        assert getattr(wiersze, pole) == CZYSTE_WIERSZE[pole]
        setattr(wiersze, pole, copy.deepcopy(zmiana_w_srodku))
    assert getattr(wiersze, pole) == brudna_wartosc


def test_osobna_pula_zamyka_magazyn_otwarty_w_srodku(tmp_path):
    po.konfiguracja([po.wiersz(1)], katalog=tmp_path)
    with po.osobna_pula():
        wiersze.otworz(False)
        mag = wiersze.MAG
        assert mag is not None
        assert mag._db() is not None
    assert wiersze.MAG is None
    assert mag._polaczenie is None


@pytest.mark.parametrize(
    ("modul_nazwa", "atrybut", "mutacja"),
    [
        ("odsiew.wiersze", "TYLKO_ID", lambda m: setattr(m, "TYLKO_ID", {625: set()})),
        ("odsiew.wiersze", "SCISLE_ID", lambda m: setattr(m, "SCISLE_ID", True)),
        ("odsiew.wiersze", "NA_SUCHO", lambda m: setattr(m, "NA_SUCHO", True)),
        ("odsiew.wiersze", "ZAREZERWOWANE_DLA_PYTAN", lambda m: m.ZAREZERWOWANE_DLA_PYTAN.add((625, 7))),
        ("odsiew.wiersze", "PLANOWANE", lambda m: m.PLANOWANE.append(("pula", 625, {"id": 7}))),
        ("odsiew.wiersze", "WYCZYSZCZONE", lambda m: m.WYCZYSZCZONE.setdefault(625, set()).add(7)),
        ("odsiew.ustawienia", "KANDYDAT", lambda m: setattr(m, "KANDYDAT", {"preferencje": {"forma_umowy": ["UoP"]}})),
        ("odsiew.ustawienia", "DANE", lambda m: m.DANE.__setitem__("znacznik_testowy", 1)),
        ("odsiew.ustawienia", "WZORCE", lambda m: m.WZORCE["firmy_blokowane"].append("TestFirma")),
        ("odsiew.ustawienia", "PROGI", lambda m: m.PROGI.__setitem__("prog_opisu_znakow", 9999)),
        ("odsiew.raport", "ALARM_AI", lambda m: m.ALARM_AI.append(("Tytuł", "Firma"))),
        ("model_ustawienia", "PLIK_MODELI", lambda m: setattr(m, "PLIK_MODELI", "/tmp/test-modele.toml")),
        ("model_ustawienia", "USTAWIENIA", lambda m: m.USTAWIENIA.__setitem__("wysilek", "high")),
    ],
)
def test_straznik_stanu_odsiewu_przywraca_kazdy_global(modul_nazwa, atrybut, mutacja):
    import conftest

    modul = sys.modules[modul_nazwa]
    przed = copy.deepcopy(getattr(modul, atrybut))
    migawka = conftest._zapisz_stan_odsiewu()
    try:
        mutacja(modul)
    finally:
        conftest._przywroc_stan_odsiewu(migawka)
    assert getattr(modul, atrybut) == przed
