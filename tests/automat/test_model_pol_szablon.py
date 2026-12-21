"""Ustawienia konta zmieniają szablon i przykłady w zapytaniu modelu."""

from unittest.mock import patch

import pomoc_odsiew as po
import pomoc_ustawienia as pu
import pytest

from automat import ustawienia_klucze, ustawienia_odsiew_widok, ustawienia_schemat, ustawienia_zapis
from odsiew import ustawienia as ust
from odsiew.model_pol.szablon import szablon_i_przyklady
from odsiew.model_pol.zapytanie import zapytanie


@pytest.fixture
def plik_odsiewu(tmp_path, monkeypatch):
    monkeypatch.setattr(ust, "DANE", {})
    return po.konfiguracja(katalog=tmp_path) / "odsiew.toml"


def _ustaw_obszary(plik, pasuja, odpadaja):
    nowe = {
        "odsiew.obszary_pasuja": ["\n".join(pasuja)],
        "odsiew.obszary_odpadaja": ["\n".join(odpadaja)],
    }
    klucze = tuple(k for k in ustawienia_klucze.dla_zakladki("odsiew") if k.nazwa in nowe)
    dane = {"O": ust.DANE}
    html = ustawienia_odsiew_widok.widok_odsiew(klucze, dane, None, {}, {}, sekcja="odsiew")
    pola = pu.pola_formularza(html)
    assert nowe.keys() <= pola.keys()
    pola.update(nowe)
    zmiany, bledy = ustawienia_schemat.zbierz_zmiany(klucze, pola, dane)
    assert not bledy
    ustawienia_zapis.zapisz_wiele({"O": plik}, zmiany)
    ust.wczytaj(str(plik))


def test_domyslne_obszary_i_usuniecie_przykladu(plik_odsiewu):
    szablon, przyklady = szablon_i_przyklady()
    assert len(szablon["obszar_roli"]) == 18
    assert len(przyklady) == 7
    usuwany = przyklady[1][1]["obszar_roli"]
    pozostale = [p for p in przyklady if p[1]["obszar_roli"] != usuwany]
    assert len(pozostale) == 6

    pasuja = szablon["obszar_roli"][:6] + ["Nowy obszar pasujący"]
    odpadaja = [ob for ob in szablon["obszar_roli"][6:] if ob != usuwany] + ["Nowy obszar odpadający"]
    _ustaw_obszary(plik_odsiewu, pasuja, odpadaja)
    with patch("automat.slad.dane") as slad:
        zmieniony, przyklady_po = szablon_i_przyklady()
    assert zmieniony["obszar_roli"] == pasuja + odpadaja
    assert przyklady_po == pozostale
    assert slad.call_args.args[0]["pominiete_przyklady_spoza_list"] == {"625/13344": usuwany}
    tekst = zapytanie(zmieniony, przyklady_po, "Oferta")
    assert '"Nowy obszar pasujący"' in tekst
    assert '"Nowy obszar odpadający"' in tekst


def test_puste_listy_pomijaja_pole_i_przyklady(plik_odsiewu):
    _ustaw_obszary(plik_odsiewu, [], [])
    szablon, przyklady = szablon_i_przyklady()
    assert list(szablon) == [
        "work_mode", "work_mode_quote", "candidate_allowed_countries", "contract_type", "salary",
    ]
    assert przyklady == []
    assert "obszar_roli" not in zapytanie(szablon, przyklady, "Oferta")
