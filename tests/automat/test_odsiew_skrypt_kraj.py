"""Krok kraju zamieszkania na krótkich, zmyślonych fragmentach ofert."""

import pytest

from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz
from automat.ustawienia_odsiew_widok import widok_odsiew
from odsiew import skrypt_kraj as sk
from odsiew import skrypt_ustawienia as su
from odsiew import ustawienia as ust


@pytest.fixture(autouse=True)
def profil(monkeypatch):
    monkeypatch.setattr(ust, "KANDYDAT", {"kraj": "Polska"})
    monkeypatch.setattr(ust, "DANE", {})


@pytest.mark.parametrize(("opis", "pole", "lokalizacja", "decyzja"), [
    ("You must be based in the United States.", "", "", "odpada"),
    ("You should be residing in Poland.", "", "", "przechodzi"),
    ("We consider exclusively applicants based in the United States.", "", "", "odpada"),
    ("US only.", "", "", "odpada"),
    ("U.S.-only.", "", "", "odpada"),
    ("EU only.", "", "", "odpada"),
    ("You must be based in the EU.", "", "", "odpada"),
    ("You must be based in Poland.", "Canada", "", "odpada"),
    ("US only.", "Canada, Poland", "", "przechodzi"),
    ("", "", "United States, Canada", "odpada"),
    ("You must be based in Poland.", "", "United States, Canada", "przechodzi"),
    ("", "", "Warsaw", "przechodzi"),
    ("", "", "Europe", "przechodzi"),
    ("", "", "United States, France", "nie wiem"),
    ("US only. You must be based in Poland.", "", "", "odpada"),
    ("", "", "Example, PL", "przechodzi"),
])
def test_decyzja(opis, pole, lokalizacja, decyzja):
    wynik = sk.kraj({"opis": opis, "wymagana_lokalizacja_kandydata": pole, "lokalizacja": lokalizacja})
    assert wynik["decyzja"] == decyzja
    assert (wynik["krok"], wynik["kryterium"]) == (4, "kraj zamieszkania")


def test_kraj_z_profilu(monkeypatch):
    monkeypatch.setattr(ust, "KANDYDAT", {"kraj": "Francja"})
    assert sk.kraj({"lokalizacja": "Francja"})["decyzja"] == "przechodzi"
    monkeypatch.setattr(ust, "KANDYDAT", {})
    wynik = sk.kraj({"opis": "US only."})
    assert wynik["decyzja"] == "przechodzi"
    assert "kryterium wyłączone" in wynik["powod"]


@pytest.mark.parametrize(("pole", "wartosci", "rekord", "przed", "po"), [
    ("regiony_dopuszczone", ["France"], {"lokalizacja": "France"}, "nie wiem", "przechodzi"),
    ("regiony_dopuszczone", ["France"], {"lokalizacja": "Example, pl"}, "przechodzi", "nie wiem"),
    ("regiony_dopuszczone", ["France"], {"wymagana_lokalizacja_kandydata": "Example,PL"}, "przechodzi", "odpada"),
    ("regiony_dopuszczone", ["PL"], {"opis": "You must be based in PL."}, "odpada", "przechodzi"),
    ("regiony_dopuszczone", [", FR"], {"lokalizacja": "Example, FR"}, "nie wiem", "przechodzi"),
    ("kraje_z_jawnym_dopuszczeniem", ["France"], {"lokalizacja": "France"}, "nie wiem", "odpada"),
    ("miejscowosci", ["paris"], {"lokalizacja": "Paris"}, "nie wiem", "przechodzi"),
    ("zwroty_pobytu", ["applicants resid* in"], {"opis": "We consider applicants residing in Canada."}, "nie wiem", "odpada"),
    ("zwroty_pobytu", ["*need to live in"], {"opis": "We need\nto live in Canada."}, "nie wiem", "odpada"),
    ("zwroty_pobytu", ["applicants␠reside in"], {"opis": "We consider applicants reside in Canada."}, "nie wiem", "odpada"),
    ("skroty_tylko", ["CA"], {"opis": "CA-only."}, "nie wiem", "odpada"),
])
@pytest.mark.parametrize("portal", [None, "pracuj"])
def test_zapis_panelu(monkeypatch, tmp_path, pole, wartosci, rekord, przed, po, portal):
    sciezka = ("odsiew_skrypt_portali", portal, "kraj", pole) if portal else ("odsiew_skrypt", "kraj", pole)
    klucz = next(k for k in uk.dla_zakladki("odsiew") if k.sciezka == sciezka)
    assert (klucz.plik, klucz.typ, klucz.sekcja, klucz.zwiniete) == ("O", "lista", "Odsiew skryptem: kraj", True)
    rekord = {**rekord, "zrodlo": "pracuj"}
    assert sk.kraj(rekord)["decyzja"] == przed
    zmiany, bledy = us.zbierz_zmiany([klucz], {klucz.nazwa: wartosci}, {"O": {}})
    assert not bledy
    plik = tmp_path / "odsiew.toml"
    plik.write_text("", encoding="utf-8")
    uz.zapisz(plik, zmiany["O"], litera="O")
    dane, _ = us.wczytaj(plik)
    monkeypatch.setattr(ust, "DANE", dane)
    assert sk.kraj(rekord)["decyzja"] == po
    if portal:
        assert sk.kraj({**rekord, "zrodlo": ""})["decyzja"] == przed


def test_tlumaczenie_ustawien_prototypu():
    proto = {"kraj": {"kraj_zamieszkania": "Francja", "kod_kraju": "FR",
                      "regiony_dopuszczone": [], "kraje_z_jawnym_dopuszczeniem": ["Canada"]}}
    assert su.kandydat_z_prototypu(proto)["kraj"] == "Francja"
    assert su.z_prototypu(proto)["odsiew_skrypt"]["kraj"] == {
        "regiony_dopuszczone": [", PL"], "kraje_z_jawnym_dopuszczeniem": ["Canada"],
    }


def test_widok_zawiera_grupe_kraju():
    html = widok_odsiew(uk.dla_zakladki("odsiew"), {"O": {}}, None, {}, {}, sekcja="odsiew_skrypt")
    assert "Odsiew skryptem: kraj" in html
    for pole in sk.DOMYSLNE:
        assert f'name="odsiew_skrypt.kraj.{pole}"' in html
        assert f'name="odsiew_skrypt_portali.pracuj.kraj.{pole}"' in html


@pytest.mark.parametrize(("zwroty", "skroty", "decyzja"), [
    ([], ["US"], "odpada"),
    (["must be based in"], [], "przechodzi"),
    ([], [], "nie wiem"),
])
def test_niezalezne_listy_wymogow(monkeypatch, zwroty, skroty, decyzja):
    monkeypatch.setattr(ust, "DANE", {"odsiew_skrypt": {"kraj": {
        "zwroty_pobytu": zwroty, "skroty_tylko": skroty,
    }}})
    assert sk.kraj({"opis": "US only. You must be based in Poland."})["decyzja"] == decyzja


@pytest.mark.parametrize(("przed", "po", "kraj", "lokalizacja", "bez_wymogu", "z_wymogiem"), [
    *[
        (poczatek, f"to {be}{czasownik} in", "Canada", lokalizacja, bez_wymogu, "odpada")
        for poczatek, lokalizacja, bez_wymogu in [
            ("need", "", "nie wiem"),
            ("required", "Warsaw", "przechodzi"),
        ]
        for be in ("", "be ")
        for czasownik in ("based", "located", "residing", "living", "live")
    ],
    *[
        (f"{ograniczenie} {grupa} based", "in", "Poland", "Canada", "odpada", "przechodzi")
        for ograniczenie in ("only", "exclusively")
        for grupa in ("candidates", "applicants", "residents")
    ],
])
@pytest.mark.parametrize("odstep", [" ", "  ", "\t", "\n", "\u00a0"])
def test_scisla_spacja_w_domyslnych_zwrotach(przed, po, kraj, lokalizacja, bez_wymogu, z_wymogiem, odstep):
    opis = f"{przed}{odstep}{po} {kraj}."
    wynik = sk.kraj({"opis": opis, "lokalizacja": lokalizacja})
    assert wynik["decyzja"] == (z_wymogiem if odstep == " " else bez_wymogu)


def test_pozostale_odstepy_moga_byc_elastyczne():
    wynik = sk.kraj({"opis": "required to\nbe\tbased  in\nCanada.", "lokalizacja": "Warsaw"})
    assert wynik["decyzja"] == "odpada"
