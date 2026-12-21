"""Przebieg wymogów z atrapami transportu llama.cpp i magazynu."""

import io
import json
from urllib.error import URLError

import pytest

from automat import slad
from odsiew import wymogi_uruchom as krok
from odsiew.model_pol import klient
from odsiew.oferta_rekord import POLE_OFERTA_POLA
from odsiew.skrypt_przebieg import W_GRZE
from odsiew.wymogi_magazyn import odczytaj
from test_wymogi_wynik import POZOSTALE_15


def oferta(id_, opis="Przygotujesz krótkie raporty.", **zmiany):
    return {
        "id": id_,
        "Job Description": opis,
        "odsiew_skryptem": json.dumps({"status": W_GRZE, "do_potwierdzenia": ["tryb"]}),
        POLE_OFERTA_POLA: "{}",
        **zmiany,
    }


class Magazyn:
    def __init__(self):
        self.pula = {7: [oferta(1), oferta(2)], 8: [oferta(3)]}
        self.zapisy = []

    def wiersze_odsiewu(self, tab):
        return self.pula[tab]

    def zapisz_odsiew(self, tab, wpisy):
        [wpis] = wpisy
        w = next(w for w in self.pula[tab] if w["id"] == wpis["id"])
        if w.get("Status aplikacji"):
            return 1
        self.zapisy.append((tab, wpis["id"]))
        w.update(wpis)
        return 0


class Odpowiedz(io.BytesIO):
    status = 200

    def __init__(self, dane):
        super().__init__(json.dumps(dane).encode())


class Llama:
    def __init__(self):
        self.wywolania = []
        self.odpowiedzi = []
        self.awaria = None
        self.czas = 0

    def open(self, zadanie, timeout):
        endpoint = zadanie.selector
        dane = json.loads(zadanie.data) if zadanie.data else None
        self.wywolania.append((endpoint, dane))
        if self.awaria == len(self.wywolania):
            raise URLError("próba połączenia")
        if endpoint == "/props":
            return Odpowiedz({"default_generation_settings": {"n_ctx": 32768}, "model_alias": "test"})
        if endpoint == "/tokenize":
            assert dane["add_special"] and dane["parse_special"]
            return Odpowiedz({"tokens": [1] * (len(dane["content"]) // 4)})
        assert endpoint == "/completion"
        if dane["n_predict"] == 1:
            return Odpowiedz({"model": "test", "content": ""})
        self.czas += 6
        content = self.odpowiedzi.pop(0) if self.odpowiedzi else json.dumps(
            {**POZOSTALE_15, "required_qualifications": [], "nice_to_have_qualifications": []}
        )
        return Odpowiedz({"model": "test", "content": content})


@pytest.fixture
def srodowisko(monkeypatch, tmp_path):
    mag, llama = Magazyn(), Llama()
    monkeypatch.setattr(klient, "build_opener", lambda _: llama)
    monkeypatch.setattr(krok.bezpiecznik, "sprawdz", lambda _: "")
    plik = tmp_path / "modele.toml"
    plik.write_text('[model]\nmodel = "test"\n[model_pol]\nlimit_czasu_s = 30\n', encoding="utf-8")

    def uruchom(zegar=None, **opcje):
        return krok.bieg(mag, [7, 8], potok={}, plik_modeli=plik, zegar=zegar or (lambda: llama.czas), **opcje)

    return mag, llama, uruchom


def test_wybor_jeden_prefiks_i_wznowienie(srodowisko):
    mag, llama, uruchom = srodowisko
    mag.pula[7].extend([
        oferta(4, **{"Status aplikacji": "WYSŁANE"}),
        oferta(5, odsiew_skryptem='{"status":"odpada"}'),
        oferta(6, **{POLE_OFERTA_POLA: ""}),
        oferta(7, **{"Triaż": "NIEOCENIONA"}),
    ])
    assert uruchom(tylko_id={7: {1, 4, 5, 6, 7}, 8: {3}})[0] == "ok"
    assert mag.zapisy == [(7, 1), (8, 3)]
    assert odczytaj(mag.pula[7][0])["kontrola"]["brakujace_pola"] == []
    proby = [d for e, d in llama.wywolania if e == "/completion"]
    assert [d["n_predict"] for d in proby] == [1, 4096, 4096]
    assert all(d["prompt"].startswith(proby[0]["prompt"]) for d in proby[1:])
    llama.wywolania.clear()
    assert uruchom(tylko_id={7: {1}, 8: {3}})[0] == "pominiety"
    assert llama.wywolania == []
    assert uruchom()[0] == "ok"
    assert mag.zapisy[-1] == (7, 2)


@pytest.mark.parametrize("odpowiedzi, stan", [(["", "{}"], "blad_odpowiedzi"), (["{"], "ok")])
def test_ponowienie_w_jednym_wezle(srodowisko, odpowiedzi, stan):
    mag, llama, uruchom = srodowisko
    llama.odpowiedzi = list(odpowiedzi)
    eksport = []
    with slad.bieg("wymogi", eksportuj=lambda *args: eksport.append(args)):
        uruchom(limit=1)
    assert odczytaj(mag.pula[7][0])["stan"] == stan
    [(_, _, etap, [wezel])] = eksport
    assert etap == "wymogi"
    assert wezel.typ == "generation"
    assert wezel.nazwa == "Wymogi i pola (NuExtract3 test)"
    proby = [d["prompt"] for e, d in llama.wywolania if e == "/completion"][1:]
    assert proby == [wezel.wejscie, wezel.wejscie]
    assert wezel.wyjscie["pewnosc"] == odczytaj(mag.pula[7][0])["pewnosc"]


def test_dlugie_ogloszenie_jest_tokenizowane_w_calosci(srodowisko):
    mag, llama, uruchom = srodowisko
    opis = "a" * 200_000
    mag.pula[7][0] = oferta(1, opis)
    uruchom(limit=1)
    assert odczytaj(mag.pula[7][0])["stan"] == "za_dlugie"
    [tokenizacja] = [d for e, d in llama.wywolania if e == "/tokenize"]
    assert opis in tokenizacja["content"]
    assert [d["n_predict"] for e, d in llama.wywolania if e == "/completion"] == [1]


def test_przerabia_cala_pule_niezaleznie_od_czasu(srodowisko, tmp_path):
    mag, llama, uruchom = srodowisko
    stary_plik = tmp_path / "stare-modele.toml"
    stary_plik.write_text('[model]\nmodel = "test"\n[model_pol]\nlimit_biegu_s = 10\n', encoding="utf-8")
    czas = [0.0]

    def zegar():
        czas[0] += 86_400.0
        return czas[0]

    status, kod, _ = krok.bieg(mag, [7, 8], potok={}, plik_modeli=stary_plik, zegar=zegar)
    assert (status, kod) == ("ok", 0)
    assert mag.zapisy == [(7, 1), (7, 2), (8, 3)]


@pytest.mark.parametrize("awaria", [1, 4, 6])
def test_awaria_modelu_nie_zapisuje_pustego_wyniku(srodowisko, awaria):
    mag, llama, uruchom = srodowisko
    llama.awaria = awaria
    status, _, powod = uruchom()
    assert status == "blad" and "brak połączenia" in powod
    assert mag.zapisy == ([(7, 1)] if awaria == 6 else [])


def test_bezpiecznik_i_proba_bez_modelu(srodowisko, monkeypatch, tmp_path):
    mag, llama, uruchom = srodowisko
    powod = "czeka: serwer zajęty (obciążenie)"
    monkeypatch.setattr(krok.bezpiecznik, "sprawdz", lambda _: powod)
    assert uruchom() == ("pominiety", 0, powod)
    assert uruchom(katalog_planu=tmp_path)[0] == "na_sucho"
    [plik] = (tmp_path / "na-sucho").glob("wymogi-*.jsonl")
    assert [json.loads(l)["wpis"]["id"] for l in plik.read_text().splitlines()] == [1, 2, 3]
    assert llama.wywolania == mag.zapisy == []


def test_zapis_pomija_status_nadany_w_trakcie(srodowisko, monkeypatch):
    mag, llama, uruchom = srodowisko
    otworz = llama.open

    def open_(zadanie, timeout):
        odp = otworz(zadanie, timeout)
        mag.pula[7][0]["Status aplikacji"] = "WYSŁANE"
        return odp

    monkeypatch.setattr(llama, "open", open_)
    uruchom(limit=1)
    assert mag.zapisy == []
    assert odczytaj(mag.pula[7][0]) is None
