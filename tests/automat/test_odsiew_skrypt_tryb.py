"""Odsiew skryptem, kroki 2 i 3: tryb pracy sitem słów z panelu i miasto z Profilu (D-2026-12-13-08).

Kroki liczą kod produkcji na ustawieniach konta w pamięci (`odsiew/skrypt_ustawienia.py`), bez plików konta,
bazy ani modelu. Dane to krótkie, zmyślone fragmenty ogłoszeń.
"""

import json
import tempfile
from pathlib import Path

import pomoc  # noqa: F401 — dokłada korzeń repozytorium do sys.path
import pomoc_ustawienia as pu
import pytest

from automat import slad
from automat import ustawienia_klucze as uk
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_schemat as us
from automat.ustawienia_odsiew_widok import widok_odsiew
from odsiew import skrypt_ocena as so
from odsiew import skrypt_porownanie as sp
from odsiew import skrypt_tryb as st
from odsiew import skrypt_tryb_slowa as sl
from odsiew import skrypt_ustawienia as su
from odsiew import ustawienia as ust

ZDALNA = "This is a fully remote position, you work from home."
HYBRYDA = "We work hybrid, 2 days in the office every week."
OBA = "Remote first team, but the first month is on-site."
BEZ_SLOW = "You will build automations for the marketing team."


@pytest.fixture
def konto(monkeypatch):
    """Ustawia konto i Profil w pamięci; przywraca stan modułu ustawień po teście."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))

    def ustaw(tryby=("zdalna",), miasto="", dojazd=0, dane=None):
        su.zastosuj(dane or {}, {"preferencje": {"tryb_pracy": list(tryby), "miasto_pracy": miasto,
                                                 "maks_dojazd_km": dojazd}})

    ustaw()
    return ustaw


def rekord(opis=BEZ_SLOW, pole="", lokalizacja="", zrodlo="linkedin", oferta="625/1"):
    return {"oferta": oferta, "zrodlo": zrodlo, "tytul": "Specjalista ds. automatyzacji", "firma": "Studio Gamma",
            "opis": opis, "tryb_z_portalu": pole, "lokalizacja": lokalizacja}


def tryb(r):
    o, t = st.tryb_pracy(r)
    assert (o["kryterium"], o["krok"]) == ("tryb pracy", 2)
    return o["decyzja"], t


def tryb_pola(pole, wartosci):
    return {"odsiew_skrypt": {"tryb": {pole: wartosci}}}


# --- krok „tryb pracy” ---

@pytest.mark.parametrize(("tryby", "opis", "pole", "oczekiwane"), [
    (["zdalna"], ZDALNA, "", (so.PRZECHODZI, "zdalna")),
    (["zdalna"], HYBRYDA, "", (so.ODPADA, "hybrydowa")),
    (["zdalna", "hybrydowa"], HYBRYDA, "", (so.PRZECHODZI, "hybrydowa")),
    (["zdalna"], OBA, "", (so.NIE_WIEM, None)),
    (["zdalna"], BEZ_SLOW, "praca zdalna", (so.PRZECHODZI, "zdalna")),
    (["zdalna"], BEZ_SLOW, "Praca hybrydowa", (so.ODPADA, "hybrydowa")),
    (["zdalna"], BEZ_SLOW, "", (so.NIE_WIEM, None)),
    (["zdalna"], BEZ_SLOW, "praca zdalna, praca hybrydowa", (so.NIE_WIEM, None)),
    (["zdalna"], BEZ_SLOW, "full-time", (so.NIE_WIEM, None)),
    (["zdalna"], ZDALNA, "praca hybrydowa", (so.NIE_WIEM, None)),
    (["zdalna"], ZDALNA, "praca zdalna, praca hybrydowa", (so.PRZECHODZI, "zdalna")),
    (["zdalna"], "Praca ZDALNA z dowolnego miejsca.", "", (so.PRZECHODZI, "zdalna")),
    (["stacjonarna"], "Praca stacjonarna w biurze.", "", (so.PRZECHODZI, "stacjonarna")),
    (["zdalna"], "Onsite role near the river.", "", (so.ODPADA, "stacjonarna")),
    (["zdalna"], "Work on site three days.", "", (so.ODPADA, "stacjonarna")),
    (["zdalna"], "Our controllers keep it tidy.", "", (so.NIE_WIEM, None)),
])
def test_tryb_pracy_reguly_prototypu(konto, tryby, opis, pole, oczekiwane):
    konto(tryby)
    assert tryb(rekord(opis, pole)) == oczekiwane


def test_tryb_pracy_powody_i_cytat_dziesiec_wyrazow(konto):
    przed = " ".join(f"p{i}" for i in range(12))
    po = " ".join(f"k{i}" for i in range(12))
    o, _ = st.tryb_pracy(rekord(f"{przed} fully Remote-first role {po}"))
    assert o["cytat"] == "[zdalna] …p3 p4 p5 p6 p7 p8 p9 p10 p11 fully Remote-first role k0 k1 k2 k3 k4 k5 k6 k7 k8…"
    o, _ = st.tryb_pracy(rekord(OBA))
    assert "kilku trybów" in o["powod"] and "[zdalna]" in o["cytat"] and "[stacjonarna]" in o["cytat"]
    o, _ = st.tryb_pracy(rekord(ZDALNA, "praca hybrydowa"))
    assert "praca hybrydowa" in o["powod"]
    o, _ = st.tryb_pracy(rekord(BEZ_SLOW, "praca zdalna"))
    assert "pole trybu portalu" in o["powod"] and o["cytat"] == "praca zdalna"
    o, _ = st.tryb_pracy(rekord(HYBRYDA))
    assert "w Profilu: zdalna" in o["powod"]


@pytest.mark.parametrize(("dane", "opis", "pole", "przed", "po"), [
    (tryb_pola("slowa_zdalna", ["telepraca*"]), ZDALNA, "", so.PRZECHODZI, so.NIE_WIEM),
    (tryb_pola("slowa_zdalna", ["remote*", "telepraca*"]), "Telepraca, pełny etat.", "", so.NIE_WIEM, so.PRZECHODZI),
    (tryb_pola("slowa_hybrydowa", []), HYBRYDA, "", so.ODPADA, so.NIE_WIEM),
    (tryb_pola("slowa_hybrydowa", ["hybrid*", "dni w biurze"]), "Dwa dni w biurze.", "", so.NIE_WIEM, so.ODPADA),
    (tryb_pola("slowa_stacjonarna", ["stacjonarn*"]), OBA, "", so.NIE_WIEM, so.PRZECHODZI),
    (tryb_pola("wartosci_pola_portalu", ["praca zdalna=hybrydowa"]), BEZ_SLOW, "praca zdalna", so.PRZECHODZI, so.ODPADA),
    (tryb_pola("wartosci_pola_portalu", ["home office=zdalna"]), BEZ_SLOW, "Home Office", so.NIE_WIEM, so.PRZECHODZI),
])
def test_kazde_pole_panelu_zmienia_wynik(konto, dane, opis, pole, przed, po):
    assert tryb(rekord(opis, pole))[0] == przed
    konto(dane=dane)
    assert tryb(rekord(opis, pole))[0] == po


def test_nadpisanie_dla_zrodla_i_pusta_lista_zrodla(konto):
    konto(dane={"odsiew_skrypt_portali": {"pracuj": {"tryb": {"slowa_zdalna": ["telepraca*"]}},
                                          "justjoin": {"tryb": {"slowa_zdalna": []}}}})
    assert tryb(rekord(ZDALNA, zrodlo="pracuj"))[0] == so.NIE_WIEM
    assert tryb(rekord("Telepraca.", zrodlo="pracuj"))[0] == so.PRZECHODZI
    assert tryb(rekord(ZDALNA, zrodlo="czujka:linkedin"))[0] == so.PRZECHODZI
    assert tryb(rekord(ZDALNA, zrodlo="justjoin"))[0] == so.PRZECHODZI
    wartosci, reguly = sl.ustawienia(rekord(zrodlo="pracuj"))
    assert reguly["slowa_zdalna"] == "odsiew_skrypt_portali.pracuj.tryb.slowa_zdalna"
    assert reguly["slowa_hybrydowa"] == "odsiew_skrypt.tryb.slowa_hybrydowa"


def test_mapa_pola_pomija_zle_wpisy():
    assert sl.mapa_pola(["Praca Zdalna = zdalna", "bez znaku", "x=biuro", "=zdalna", "a=b=hybrydowa"]) == {
        "praca zdalna": "zdalna", "a=b": "hybrydowa"}


def test_wartosci_poczatkowe_panelu_to_slowa_prototypu():
    klucze = uk.po_nazwie()
    assert klucze["odsiew_skrypt.tryb.slowa_zdalna"].domyslna == ["remote*", "zdaln*"]
    assert klucze["odsiew_skrypt.tryb.slowa_hybrydowa"].domyslna == ["hybrid*", "hybryd*"]
    assert klucze["odsiew_skrypt.tryb.slowa_stacjonarna"].domyslna == ["stacjonarn*", "on-site*", "on site*", "onsite*"]
    assert klucze["odsiew_skrypt.tryb.wartosci_pola_portalu"].domyslna == [
        "zdalna (telecommute)=zdalna", "praca zdalna=zdalna", "praca hybrydowa*=hybrydowa",
        "praca stacjonarna=stacjonarna", "praca mobilna=stacjonarna", "remote=zdalna", "hybrid=hybrydowa",
        "office=stacjonarna", "mobile=stacjonarna", "on-site=stacjonarna", "zdalna=zdalna", "hybrydowa=hybrydowa",
        "stacjonarna=stacjonarna", "telecommute=zdalna", "fully remote=zdalna", "full remote=zdalna",
        "partially remote=hybrydowa", "onsite=stacjonarna", "on_site=stacjonarna", "on site=stacjonarna",
        "in-office=stacjonarna", "in office=stacjonarna", "office-based=stacjonarna"]
    for k in uk.KLUCZE:
        if k.sciezka[0] in ("odsiew_skrypt", "odsiew_skrypt_portali") and k.sciezka[-2] == "tryb":
            assert (k.zakladka, k.sekcja, k.typ, k.plik, k.zwiniete) == (
                "odsiew", "Odsiew skryptem: tryb pracy", "lista", "O", True), k.nazwa


def test_zapis_z_panelu_zmienia_nastepny_bieg(konto):
    """Pole zapisane formularzem zakładki trafia do odsiew.toml pod ścieżkę czytaną przez krok trybu."""
    with tempfile.TemporaryDirectory() as d:
        pu.kopia_wzorow(Path(d))
        dane = {l: us.wczytaj(Path(d) / uk.PLIKI_NAZWY[l])[0] for l in "ACKMOW"}
    klucze = uk.dla_zakladki("odsiew")
    pola = {k.nazwa: ctl.teksty(k, us.obecna(k, dane[k.plik]), None) for k in klucze if k.typ != "grupy"}
    pola["odsiew_skrypt.tryb.slowa_zdalna"] = ["telepraca*"]
    zmiany, bledy = us.zbierz_zmiany(klucze, pola, dane)
    assert bledy == {}
    assert zmiany == {"O": {("odsiew_skrypt", "tryb", "slowa_zdalna"): ["telepraca*"]}}
    konto(dane={"odsiew_skrypt": {"tryb": {"slowa_zdalna": ["telepraca*"]}}})
    assert tryb(rekord("Telepraca."))[0] == so.PRZECHODZI


def test_widok_zakladki_pokazuje_grupe_i_pola_zrodel():
    klucze = uk.dla_zakladki("odsiew")
    html = widok_odsiew(klucze, {"O": {}}, None, {}, {})
    assert 'data-ust-odsiew-grupa="odsiew_skrypt"' in html and "Odsiew skryptem: tryb pracy" in html
    for pole in sl.pola():
        assert f'name="odsiew_skrypt.tryb.{pole}"' in html
        assert f'name="odsiew_skrypt_portali.pracuj.tryb.{pole}"' in html
    ukryty = widok_odsiew(klucze, {"O": {}}, None, {}, {}, sekcja="progi")
    assert 'data-ust-odsiew-grupa="odsiew_skrypt" hidden>' in ukryty


def test_wezel_sladu_trybu(konto):
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(625, 1, "Studio Gamma"):
        st.tryb_pracy(rekord(HYBRYDA))
    [(_, _, _, [wezel])] = zachowane
    assert wezel.nazwa == "Odsiew skryptem: tryb pracy"
    dane = wezel.wyjscie
    assert dane["decyzja"] == so.ODPADA and dane["tryb_oferty"] == "hybrydowa"
    assert "odsiew_skrypt.tryb.slowa_hybrydowa" in dane["reguła"] and "preferencje.tryb_pracy" in dane["reguła"]


# --- krok „miasto” ---

@pytest.mark.parametrize(("profil", "lokalizacja", "tryb_oferty", "decyzja", "powod"), [
    ((["hybrydowa"], "Kraków", 0), "Kraków, małopolskie", "hybrydowa", so.PRZECHODZI, "w mieście Kraków"),
    ((["hybrydowa"], "Kraków", 0), "Gdańsk", "hybrydowa", so.ODPADA, "tylko Kraków"),
    ((["hybrydowa"], "Kraków", 50), "Gdańsk", "hybrydowa", so.NIE_WIEM, "nie zna odległości"),
    ((["hybrydowa"], "kraków", 0), "KRAKÓW", "stacjonarna", so.PRZECHODZI, "w mieście"),
    ((["hybrydowa"], "Kraków", 0), "Gdańsk", None, so.NIE_WIEM, "tryb oferty nieustalony"),
    ((["hybrydowa"], "Kraków", 0), "Gdańsk", "zdalna", so.PRZECHODZI, "oferta zdalna"),
    ((["stacjonarna"], "", 0), "Gdańsk", "stacjonarna", so.PRZECHODZI, "nie ustawione"),
    ((["zdalna"], "Kraków", 0), "Gdańsk", "stacjonarna", so.PRZECHODZI, "kryterium wyłączone"),
])
def test_miasto(konto, profil, lokalizacja, tryb_oferty, decyzja, powod):
    tryby, miasto, dojazd = profil
    konto(tryby, miasto, dojazd)
    o = st.miasto(rekord(lokalizacja=lokalizacja), tryb_oferty)
    assert (o["kryterium"], o["krok"], o["decyzja"]) == ("miasto", 3, decyzja)
    assert powod in o["powod"]


# --- ustawienia prototypu i porównywarka ---

def test_tlumaczenie_sekcji_tryb_prototypu(konto):
    proto = {"tryb": {"tryby": ["hybrydowa"], "miasto_pracy": "Kraków", "maks_dojazd_km": 0, "slowa_zdalnosci": ["x"]}}
    kandydat = su.kandydat_z_prototypu(proto)
    assert kandydat == {"preferencje": {"tryb_pracy": ["hybrydowa"], "miasto_pracy": "Kraków", "maks_dojazd_km": 0}}
    su.zastosuj({}, kandydat)
    assert st.miasto(rekord(lokalizacja="Gdańsk"), "hybrydowa")["decyzja"] == so.ODPADA
    assert su.kandydat_z_prototypu({}) == {"preferencje": {}}


def test_porownywarka_liczy_krok_tylko_dla_ofert_ktore_do_niego_doszly(konto, tmp_path, capsys):
    oferty = [{"rekord": rekord(ZDALNA * 20, oferta="625/1")},
              {"rekord": rekord(HYBRYDA * 20, oferta="625/2")},
              {"rekord": rekord(ZDALNA, oferta="625/3")},
              {"rekord": rekord(BEZ_SLOW * 20, oferta="625/4", lokalizacja="Gdańsk")}]
    wzorzec = [{"oferta": "625/1", "krok": 2, "kryterium": "tryb pracy", "decyzja": so.PRZECHODZI},
               {"oferta": "625/2", "krok": 2, "kryterium": "tryb pracy", "decyzja": so.ODPADA},
               {"oferta": "625/4", "krok": 2, "kryterium": "tryb pracy", "decyzja": so.NIE_WIEM},
               {"oferta": "625/1", "krok": 3, "kryterium": "miasto", "decyzja": so.PRZECHODZI},
               {"oferta": "625/4", "krok": 3, "kryterium": "miasto", "decyzja": so.NIE_WIEM}]
    (tmp_path / "oferty.json").write_text(json.dumps(oferty), encoding="utf-8")
    (tmp_path / "wzorzec.json").write_text(json.dumps(wzorzec), encoding="utf-8")
    (tmp_path / "proto.toml").write_text('[tryb]\ntryby = ["zdalna", "stacjonarna"]\nmiasto_pracy = "Kraków"\n'
                                         "maks_dojazd_km = 30\n", encoding="utf-8")
    argv = ["--oferty", str(tmp_path / "oferty.json"), "--wzorzec", str(tmp_path / "wzorzec.json"),
            "--ustawienia-prototypu", str(tmp_path / "proto.toml"), "--kryterium", "tryb pracy", "--kryterium", "miasto"]
    assert sp.main(argv) == 0
    wydruk = capsys.readouterr().out
    assert "krok 2 · tryb pracy: odpada: 1, nie wiem: 1, przechodzi: 1" in wydruk
    assert "krok 3 · miasto: nie wiem: 1, przechodzi: 1" in wydruk
    assert "krok 1" not in wydruk
    wzorzec[-1]["decyzja"] = so.ODPADA
    (tmp_path / "wzorzec.json").write_text(json.dumps(wzorzec), encoding="utf-8")
    assert sp.main(argv) == 1
    assert "różnica 625/4: skrypt nie wiem, wzorzec odpada" in capsys.readouterr().out
