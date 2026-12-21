"""Katalog koszyków z ponumerowanych, fikcyjnych faktów oraz kontrola odpowiedzi modelu."""

import json
import tomllib
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import pomoc_ustawienia as pu

from automat import baza_koszyki_katalog as katalog
from automat import baza_koszyki_zdania, baza_model, konfiguracja, obca_tresc, strona_ustawienia
from automat.brama import BladOdpowiedzi


ZDANIA = [
    {"nr": 1, "tekst": "**Wdrożenie** rejestru usterek.", "sekcja": "Firma A"},
    {"nr": 2, "tekst": "Analiza czasu napraw.", "sekcja": "Firma B"},
]
POZYCJA = {"nazwa": "Utrzymanie", "opis": "Monitorowanie usterek i ich napraw."}


class Atrapa:
    class BladModelu(Exception):
        pass

    def __init__(self, *odpowiedzi):
        self.odpowiedzi = iter(odpowiedzi)
        self.wywolania = []

    def zapytaj(self, etap, system, tresc, model, limit_s, **opcje):
        self.wywolania.append((etap, system, tresc, model))
        odpowiedz = next(self.odpowiedzi)
        return (odpowiedz if isinstance(odpowiedz, str) else json.dumps(odpowiedz)), {"usd": 0.01}


POPRAWNY_JSON = json.dumps({"katalog": [POZYCJA]})


@pytest.mark.parametrize(("surowa", "powod"), [
    pytest.param(f"[{POPRAWNY_JSON}]", "obiektem JSON", id="tablica"),
    pytest.param(f"[null,{POPRAWNY_JSON}]", "obiektem JSON", id="tablica-z-przedrostkiem"),
    pytest.param(f"[{POPRAWNY_JSON},1]", "obiektem JSON", id="tablica-z-przyrostkiem"),
    pytest.param(f"[{POPRAWNY_JSON}", "JSON", id="niedomknieta-tablica"),
    pytest.param(f"null {POPRAWNY_JSON}", "JSON", id="dodatkowa-wartosc-przed"),
    pytest.param(f"{POPRAWNY_JSON} 1", "JSON", id="dodatkowa-wartosc-po"),
    pytest.param(f"```json\n{POPRAWNY_JSON}\n```", "JSON", id="markdown"),
    pytest.param('{"katalog":[],' + POPRAWNY_JSON[1:], "powtórzony klucz", id="klucz-katalog"),
    pytest.param(POPRAWNY_JSON.replace('"nazwa":', '"nazwa":"","nazwa":'), "powtórzony klucz", id="klucz-nazwa"),
    pytest.param(POPRAWNY_JSON.replace('"opis":', '"opis":"","opis":'), "powtórzony klucz", id="klucz-opis"),
    pytest.param(POPRAWNY_JSON[:-1] + ',"inne":NaN}', "JSON", id="stala-spoza-json"),
    pytest.param(r'{"katalog":[{"nazwa":"\ud800","opis":"Opis"}]}', "nazwa.*UTF-8", id="surogat-nazwa"),
    pytest.param(r'{"katalog":[{"nazwa":"Obszar","opis":"\udc00"}]}', "opis.*UTF-8", id="surogat-opis"),
])
@pytest.mark.parametrize("poprawna_druga", [False, True])
def test_surowa_odpowiedz_przed_zapisem(tmp_path, surowa, powod, poprawna_druga):
    plik = tmp_path / "koszyki" / "katalog.json"
    plik.parent.mkdir()
    poprzedni = b'{"zatwierdzony": true, "pozycje": []}\n'
    plik.write_bytes(poprzedni)
    brama = Atrapa(surowa, POPRAWNY_JSON if poprawna_druga else surowa)
    stan = Mock()

    def zbuduj():
        return katalog.zbuduj(None, ZDANIA, dane=tmp_path, brama=brama, stan=stan)

    if poprawna_druga:
        wynik = zbuduj()
        assert wynik["zatwierdzony"] is None
        assert json.loads(plik.read_bytes()) == wynik
        assert json.loads(plik.read_bytes())["pozycje"] == [{"nr": 1, **POZYCJA, "rodzaj": "tematyczny"}]
    else:
        with pytest.raises(BladOdpowiedzi, match=powod) as blad:
            zbuduj()
        assert stan.zapisz_krok.call_args.args[2]["powod"] == str(blad.value)
        assert plik.read_bytes() == poprzedni

    assert len(brama.wywolania) == 2
    wpisy = [wywolanie.args[2] for wywolanie in stan.zapisz_krok.call_args_list]
    assert [wpis["wynik"] for wpis in wpisy] == ["blad", "ok" if poprawna_druga else "blad"]
    assert wpisy[0]["powod"]


@pytest.mark.parametrize("odpowiedz", [
    {"katalog": [{"nazwa": f"Obszar {nr}", "opis": "Opis"} for nr in range(21)]},
    {"katalog": [{**POZYCJA, "opis": " "}]},
    {"katalog": [POZYCJA, {**POZYCJA, "nazwa": "UTRZYMANIE"}]},
    {"katalog": []},
    {"katalog": [None]},
    [],
    pytest.param({"katalog": [POZYCJA], "uwagi": "x"}, id="nadmiarowe-pole-obiektu"),
    pytest.param({"katalog": [{**POZYCJA, "nr": 1}]}, id="nadmiarowe-pole-pozycji"),
    pytest.param({"katalog": [{**POZYCJA, "nazwa": "Utrzy\nmanie"}]}, id="nowa-linia-w-nazwie"),
    pytest.param({"katalog": [{**POZYCJA, "opis": "Opis\r\ndalej"}]}, id="nowa-linia-w-opisie"),
])
def test_bledna_odpowiedz_daje_jedno_ponowienie_i_powod(tmp_path, odpowiedz):
    brama = Atrapa(odpowiedz, odpowiedz)
    stan = Mock()
    with pytest.raises(BladOdpowiedzi, match="JSON|katalog") as blad:
        katalog.zbuduj(None, ZDANIA, dane=tmp_path, brama=brama, model="test", stan=stan)
    assert len(brama.wywolania) == 2
    wpisy = [wywolanie.args[2] for wywolanie in stan.zapisz_krok.call_args_list]
    assert [wpis["wynik"] for wpis in wpisy] == ["blad", "blad"]
    assert wpisy[-1]["powod"] == str(blad.value)
    assert wpisy[-1]["uzycie"] == {"usd": 0.01}
    assert not (tmp_path / "koszyki" / "katalog.json").exists()


def test_katalog_zapisuje_poprawna_odpowiedz_po_ponowieniu(tmp_path):
    brama = Atrapa({}, {"katalog": [POZYCJA]})
    wynik = katalog.zbuduj(None, ZDANIA, dane=tmp_path, brama=brama, model="test")
    etap, system, tresc, model = brama.wywolania[0]
    assert (etap, model) == ("baza_koszyki", "test")
    assert "Koszyków ma być najwyżej 20." in system
    assert "Nie twórz koszyków od nazw firm" in system
    assert tresc.split("\n---\n", 1)[1].rsplit(f"\n{obca_tresc.KONIEC}", 1)[0] == (
        "1. **Wdrożenie** rejestru usterek.\n2. Analiza czasu napraw.\n"
    )
    assert wynik == {"zatwierdzony": None, "pozycje": [
        {"nr": 1, **POZYCJA, "rodzaj": "tematyczny"},
    ]}
    assert json.loads((tmp_path / "koszyki" / "katalog.json").read_text()) == wynik
    assert [(p["nr"], p["rodzaj"], p["nazwa"]) for p in katalog.dopisz_stale(wynik["pozycje"])[1:]] == [
        (2, "doswiadczenie", "Doświadczenie zawodowe"),
        (3, "osiagniecia", "Osiągnięcia"),
        (4, "wyksztalcenie", "Wykształcenie"),
    ]


def test_podglad_ma_ten_sam_system_i_tresc_co_brama(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(baza_koszyki_zdania, "zdania", lambda dane: ZDANIA)
    assert katalog.main([str(tmp_path), "--na-sucho"]) == 0
    assert not (tmp_path / "koszyki").exists()
    brama = Atrapa({"katalog": [POZYCJA]})
    katalog.zbuduj(None, ZDANIA, dane=tmp_path, brama=brama, model="test")
    _, system, tresc, _ = brama.wywolania[0]
    assert capsys.readouterr().out == f"{system}\n{tresc}\n"


def test_zapis_modelu_z_formularza_dziala_od_nastepnego_wywolania(tmp_path, monkeypatch):
    monkeypatch.delenv("CV_MATCH_MODELE", raising=False)
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    widok = SimpleNamespace(kon=kon, zn="test", token=pu.TOKEN, poziom=kon.poziom, aktywna=True)
    brama = Atrapa(*([{"katalog": [POZYCJA]}] * 2))
    monkeypatch.setattr(baza_model, "Brama", lambda _: brama)
    katalog.zbuduj(kon, ZDANIA, dane=tmp_path)
    plik = tmp_path / "modele.toml"
    przed = tomllib.loads(plik.read_text())
    html = strona_ustawienia._sekcja_zakladki(widok, "modele")
    assert "Koszyki umiejętności" in html
    pola = pu.pola_formularza(html, "ustawienia/modele")
    assert "_grupuj_modele" in pola
    pola["nadpisania.baza_koszyki"] = ["claude-haiku-5-5"]
    odpowiedz = strona_ustawienia.obsluz_post(widok, ["modele"], pola)
    assert odpowiedz.kod == 303, odpowiedz.tresc
    po = tomllib.loads(plik.read_text())
    assert po["nadpisania"] == {**przed["nadpisania"], "baza_koszyki": "claude-haiku-5-5"}
    katalog.zbuduj(kon, ZDANIA, dane=tmp_path)
    assert [w[3] for w in brama.wywolania] == [przed["model"]["model"], "claude-haiku-5-5"]
