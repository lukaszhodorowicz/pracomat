"""Adres i decyzje z automatycznego zwiadu kanału."""

from unittest.mock import Mock

import pytest

import pomoc  # noqa: F401
from automat import kroki_kanal as kanal, rozstrzygniecia as roz
from automat.oferta_rozstrzygniecia import _pozycja_html

URL = "https://firma.pl/kariera/x"
JOB = "https://portal.example/oferta/7"


@pytest.fixture
def kontekst(tmp_path):
    narzedzia = Mock()
    narzedzia.zwiad_api.return_value = None
    narzedzia.zwiad_kanalu.return_value = {
        "kanal_url": URL, "zyje": True, "pewnosc_dopasowania": 1.0,
    }
    return kanal.Kontekst(None, None, narzedzia, tmp_path, Mock(), {"url": JOB})


@pytest.mark.parametrize("klucz", ["kanal_url", "url"])
def test_adres_zwiadu(kontekst, klucz):
    wynik = kontekst.narzedzia.zwiad_kanalu.return_value
    wynik[klucz] = wynik.pop("kanal_url")
    if klucz == "url":
        kontekst.narzedzia.sprawdz_link_kanalu.return_value = {"kanal_url": URL}
    assert kanal._adres(kontekst) == URL


def test_brak_adresu(kontekst):
    kontekst.narzedzia.zwiad_kanalu.return_value["kanal_url"] = None
    with pytest.raises(kanal.Zatrzymanie, match="brak darmowej ścieżki"):
        kanal._adres(kontekst)


@pytest.mark.parametrize("zmiana", [{"zyje": "NIEPEWNE"}, {"pewnosc_dopasowania": 0.3}])
def test_niepewny_adres_nie_wstrzymuje_pisania_i_zapisuje_brak_linku(kontekst, zmiana):
    kontekst.narzedzia.zwiad_kanalu.return_value.update(zmiana)
    kanal.krok_kanal(kontekst)
    assert kontekst.dane["kanal_url"] == JOB
    assert kontekst.dane["brak_linku_wysylki"]["url"] == URL
    assert "niepewny adres" in kontekst.dane["brak_linku_wysylki"]["powod"]
    assert roz.wczytaj(kontekst.kat) == []


def test_krok_zachowuje_adres_i_dane_api(kontekst):
    kontekst.oferta.update(firma="Firma", tytul="Specjalista")
    api = {
        "system": "lever", "tytul": "Specjalista", "firma": "Firma",
        "na_liscie": True, "lokalizacje": ["Polska"],
    }
    kontekst.narzedzia.zwiad_api.return_value = api
    kanal.krok_kanal(kontekst)
    kontekst.narzedzia.zwiad_api.assert_called_once_with(URL)
    assert kontekst.dane["kanal_url"] == URL
    assert kontekst.dane["zwiad"] == api
    assert kontekst.dane["system_kanalu"] == "lever"
    assert kontekst.dane["lokalizacje_strony"] == ["Polska"]


def test_krok_bez_api_zachowuje_system_i_lokalizacje_zwiadu(kontekst):
    kontekst.oferta.update(firma="Firma", tytul="Specjalista")
    kontekst.narzedzia.zwiad_kanalu.return_value.update(ats="Teamtailor", lokalizacje=["Polska"])
    kanal.krok_kanal(kontekst)
    assert kontekst.dane["kanal_url"] == URL
    assert kontekst.dane["zwiad"] is None
    assert kontekst.dane["system_kanalu"] == "Teamtailor"
    assert kontekst.dane["lokalizacje_strony"] == ["Polska"]
