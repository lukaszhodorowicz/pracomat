"""Opis z JSON-LD podaje pracodawcę niezależnie od zapisu `hiringOrganization`."""

import importlib.util

import pytest

import pomoc


def _modul():
    spec = importlib.util.spec_from_file_location("opis_jsonld", pomoc.KORZEN / "bin/opis_jsonld.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.mark.parametrize("zapis", [
    '"Alfa S.A."',
    '{"@type":"Organization","name":"Alfa S.A."}',
    '[{"name":"Alfa S.A."}]',
])
def test_pracodawca_z_kazdego_zapisu(zapis):
    strona = ('<script type="application/ld+json">{"@type":"JobPosting","title":"AI Associate",'
              f'"hiringOrganization":{zapis},"description":"<p>Opis roli</p>"}}</script>')

    assert _modul().ekstr_jsonld(strona) == "AI Associate \nPracodawca: Alfa S.A. \nOpis roli"


def test_bez_pracodawcy_sam_opis():
    strona = '<script type="application/ld+json">{"@type":"JobPosting","title":"AI Associate","description":"Opis"}</script>'

    assert _modul().ekstr_jsonld(strona) == "AI Associate \nOpis"
