"""Adresy w danych oferty (`strona_firmy`, `adres_aplikowania`) i listy słów z panelu (grupa „Adresy w ofercie”).

Wynik na 100 ofertach porównany z prototypem etapu 1 (`fixtures/etap1/oczekiwane-100.json`), kontekst adresu,
zmiana zachowania po zmianie każdej listy w panelu (wspólnej i dla źródła) oraz węzły śladu.
"""

from __future__ import annotations

import json
import tomllib
from functools import cache
from pathlib import Path

import pytest

import pomoc_odsiew as po
from automat import slad, ustawienia_filtry_akcje as ufa, ustawienia_klucze as uk, ustawienia_odsiew_widok as uow
from automat.ustawienia_schemat import zbierz_zmiany
from automat.ustawienia_zapis import zapisz
from odsiew import ustawienia as ust
from odsiew.filtry_zrodla import KLUCZE_WZORCOW
from odsiew.oferta_adresy import SKAD_MAIL, UWAGA_BEZ_SUROWYCH, adresy_w_danych, kontekst
from odsiew.oferta_adresy_pola import PUSTE_POLA, pola_adresow, ustal
from odsiew.oferta_adresy_ustawienia import domena_firmy, listy
from odsiew.wzorce import DOMYSLNE_WZORCE

DANE = Path(__file__).parent / "fixtures" / "etap1"
KLUCZE_ADRESOW = ("adresy_portale", "adresy_poczta", "adresy_ats", "adresy_link_aplikowania", "adresy_aplikuj",
                  "adresy_mail_rekrutacja", "adresy_szum_firmy")


@cache
def _plik(nazwa):
    return json.loads((DANE / nazwa).read_text(encoding="utf-8"))


@pytest.fixture
def domyslne(monkeypatch):
    """Wspólne listy z wartości domyślnych i brak nadpisań źródeł (niezależnie od innych testów)."""
    monkeypatch.setattr(ust, "WZORCE", {k: list(v) for k, v in DOMYSLNE_WZORCE.items()})
    monkeypatch.setattr(ust, "WZORCE_PORTALI", {})


@pytest.fixture
def przywroc_ustawienia(monkeypatch):
    """`ust.wczytaj` zmienia stan modułu; po teście wraca stan sprzed testu."""
    for nazwa, wartosc in list(vars(ust).items()):
        if nazwa.isupper() and not callable(wartosc):
            monkeypatch.setattr(ust, nazwa, wartosc)


@pytest.mark.skip(reason="wersja publiczna: brak 100 ofert z magazynu autora")
def test_100_ofert_pola_adresow_rowne_prototypowi(domyslne):
    surowe = {s["oferta"]: s["wyjscie"]["surowe dane"] for s in _plik("surowe-100.json")}
    oczekiwane = _plik("oczekiwane-100.json")
    assert len(oczekiwane) == 100
    roznice, pominiete, adresow, ofert_z_adresem = [], [], 0, 0
    for o in oczekiwane:
        adresy, uwaga = adresy_w_danych(o, surowe[o["oferta"]])
        assert uwaga == ""
        adresow += len(adresy)
        ofert_z_adresem += bool(adresy)
        pola, pom = pola_adresow(o, surowe[o["oferta"]])
        pominiete += pom
        roznice += [(o["oferta"], p, pola[p], o[p]) for p in PUSTE_POLA if pola[p] != o[p]]
    assert roznice == []
    assert (adresow, ofert_z_adresem) == (20, 17)
    assert sum(bool(o["strona_firmy"]) for o in oczekiwane) == 13
    assert sum(bool(o["adres_aplikowania"]) for o in oczekiwane) == 8
    assert sum(bool(o["strona_firmy"] or o["adres_aplikowania"]) for o in oczekiwane) == 16
    assert len(pominiete) == 2 and all(p.endswith(": adres nierekrutacyjny") for p in pominiete)


def test_kontekst_do_osmiu_wyrazow_przed_i_po_adresie():
    przed = " ".join(f"p{i}" for i in range(1, 11))
    po_ = " ".join(f"n{i}" for i in range(1, 11))
    tekst = f"{przed}  https://firma.test/x \n{po_}"
    start = tekst.index("https")
    koniec = start + len("https://firma.test/x")
    assert kontekst(tekst, start, koniec) == " ".join(
        [f"p{i}" for i in range(3, 11)] + ["https://firma.test/x"] + [f"n{i}" for i in range(1, 9)])
    assert kontekst("Pisz na https://a.test", 8, 23) == "Pisz na https://a.test"


def test_kontekst_trafia_do_zrodla_pola(domyslne):
    opis = "Zespół jedno dwa trzy cztery pięć sześć siedem osiem. Prześlij CV na jobs@acme.com dziś, a odpowiemy szybko w tydzień."
    pola, _ = pola_adresow({"opis": opis, "firma": "Acme Sp. z o.o.", "zrodlo": "justjoin"}, {})
    assert pola["adres_aplikowania"] == "mailto:jobs@acme.com"
    assert pola["adres_aplikowania_zrodlo"] == (
        "e-mail w opisie: …cztery pięć sześć siedem osiem. Prześlij CV na jobs@acme.com "
        "dziś, a odpowiemy szybko w tydzień.…")
    assert pola["strona_firmy"] == "https://acme.com"
    assert pola["strona_firmy_zrodlo"] == "domena e-maila rekrutacyjnego (jobs@acme.com)"


def test_bez_surowych_danych_przeszukany_tylko_opis(domyslne):
    adresy, uwaga = adresy_w_danych({"opis": "Strona https://firma-polska.pl/o-nas"}, None)
    assert uwaga == UWAGA_BEZ_SUROWYCH
    assert [a["adres"] for a in adresy] == ["https://firma-polska.pl/o-nas"]


def test_wadliwy_link_w_opisie_nie_blokuje_pozostalych_adresow(domyslne):
    rekord = {"opis": "https://[wadliwy/ Aplikuj przez https://jobs.lever.co/acme/1", "firma": "Acme"}
    pola, pominiete = pola_adresow(rekord, {})
    assert pola["adres_aplikowania"] == "https://jobs.lever.co/acme/1"
    assert pominiete == ["https://[wadliwy/: nieprawidłowy adres URL"]


def test_szum_firmy_z_ustawien_zmienia_dopasowanie_domeny(domyslne, monkeypatch):
    firma = "Firma Polska Sp. z o.o."
    assert domena_firmy("firma-polska.pl", firma, listy({}))
    rekord = {"opis": "Więcej na https://polska-firma.test/kariera", "firma": "Polska Sp. z o.o."}
    assert pola_adresow(rekord, {})[0]["strona_firmy"] == ""
    monkeypatch.setitem(ust.WZORCE, "adresy_szum_firmy", ["sp", "z", "o"])
    assert pola_adresow(rekord, {})[0]["strona_firmy"] == "https://polska-firma.test"
    monkeypatch.setitem(ust.WZORCE, "adresy_szum_firmy", ["sp", "z", "o", "firma"])
    assert not domena_firmy("firma.pl", "Firma Sp. z o.o.", listy({}))


# Każda z siedmiu list: (klucz, nowa lista, rekord, surowe, pole wyniku, wartość domyślna, wartość po zmianie)
PRZYPADKI = (
    ("adresy_portale", ["acme."], {"opis": "", "firma": "Acme"},
     {"jobposting": {"hiringOrganization": {"sameAs": "https://acme.test"}}}, "strona_firmy", "https://acme.test", ""),
    ("adresy_poczta", ["acme"], {"opis": "Wyślij CV: jobs@acme.test", "firma": "Acme"}, {}, "strona_firmy",
     "https://acme.test", ""),
    ("adresy_ats", ["*kandydaci.acme.test*"], {"opis": "Formularz: https://kandydaci.acme.test/123", "firma": "Beta"}, {},
     "adres_aplikowania", "", "https://kandydaci.acme.test/123"),
    ("adresy_link_aplikowania", ["formularz"], {"opis": "Formularz: https://kandydaci.acme.test/123", "firma": "Beta"}, {},
     "adres_aplikowania", "", "https://kandydaci.acme.test/123"),
    ("adresy_aplikuj", ["napisz"], {"opis": "Napisz na jobs@acme.test", "firma": "Beta"}, {}, "adres_aplikowania", "",
     "mailto:jobs@acme.test"),
    ("adresy_mail_rekrutacja", ["*kontakt*"], {"opis": "Prześlij CV: kontakt@acme.test", "firma": "Acme"}, {},
     "strona_firmy", "", "https://acme.test"),
    ("adresy_szum_firmy", ["sp", "z", "o"], {"opis": "Więcej: https://polska-firma.test/a", "firma": "Polska Sp. z o.o."},
     {}, "strona_firmy", "", "https://polska-firma.test"),
)


@pytest.mark.parametrize(("klucz", "lista", "rekord", "surowe", "pole", "przed", "po_zmianie"), PRZYPADKI,
                         ids=[p[0] for p in PRZYPADKI])
def test_kazda_lista_wspolna_i_zrodla_zmienia_wynik(domyslne, monkeypatch, klucz, lista, rekord, surowe, pole, przed,
                                                    po_zmianie):
    wspolne = dict(rekord, zrodlo="czujka:justjoin")
    assert pola_adresow(wspolne, surowe)[0][pole] == przed
    monkeypatch.setitem(ust.WZORCE_PORTALI, "pracuj", {klucz: lista})
    assert pola_adresow(dict(rekord, zrodlo="czujka:pracuj"), surowe)[0][pole] == po_zmianie
    assert pola_adresow(wspolne, surowe)[0][pole] == przed
    monkeypatch.setitem(ust.WZORCE, klucz, lista)
    assert pola_adresow(wspolne, surowe)[0][pole] == po_zmianie


def test_zmiana_w_panelu_zapisuje_odsiew_toml_i_dziala_od_nastepnego_biegu(tmp_path, przywroc_ustawienia):
    plik = po.konfiguracja(katalog=tmp_path) / "odsiew.toml"
    klucze = tuple(k for k in uk.KLUCZE if k.sekcja == "Adresy w ofercie" and k.sciezka[0] == "wzorce")
    assert sorted(k.sciezka[1] for k in klucze) == sorted(KLUCZE_ADRESOW)
    rekord = {"opis": "Więcej: https://polska-firma.test/a", "firma": "Polska Sp. z o.o.", "zrodlo": "czujka:pracuj"}
    assert pola_adresow(rekord, {})[0]["strona_firmy"] == ""

    pola = {k.nazwa: ["\n".join(DOMYSLNE_WZORCE[k.sciezka[1]])] for k in klucze}
    pola["wzorce.adresy_szum_firmy"] = ["sp\nz\no"]
    zmiany, bledy = zbierz_zmiany(klucze, pola, {"O": tomllib.loads(plik.read_text(encoding="utf-8"))})
    assert bledy == {}
    assert zmiany == {"O": {("wzorce", "adresy_szum_firmy"): ["sp", "z", "o"]}}
    zapisz(plik, zmiany["O"], litera="O")
    ust.wczytaj(str(plik))
    assert pola_adresow(rekord, {})[0]["strona_firmy"] == "https://polska-firma.test"

    portal = uk.po_nazwie()["wzorce_portali.pracuj.adresy_szum_firmy"]
    assert portal.sekcja == "Adresy w ofercie"
    zmiany, bledy = zbierz_zmiany((portal,), {portal.nazwa: ["sp\nz\no\npolska"]},
                                  {"O": tomllib.loads(plik.read_text(encoding="utf-8"))})
    assert bledy == {}
    zapisz(plik, zmiany["O"], litera="O")
    ust.wczytaj(str(plik))
    assert pola_adresow(rekord, {})[0]["strona_firmy"] == ""
    assert pola_adresow(dict(rekord, zrodlo="czujka:justjoin"), {})[0]["strona_firmy"] == "https://polska-firma.test"


def test_klucze_adresow_sa_kluczami_wzorcow_zrodla():
    assert set(KLUCZE_ADRESOW) <= set(KLUCZE_WZORCOW)
    assert set(KLUCZE_ADRESOW) <= set(DOMYSLNE_WZORCE)


def test_widok_wzorcow_odsiewu_pokazuje_grupe_adresow():
    klucze = [k for k in uk.KLUCZE if k.zakladka == "odsiew"]
    html = uow.widok_odsiew(klucze, {"O": {}}, None, {}, {})
    assert 'data-ust-odsiew-sekcja="adresy"' in html and "Adresy w ofercie" in html
    grupa = html.split('data-ust-odsiew-grupa="adresy">', 1)[1].split('data-ust-odsiew-grupa="alarm_ai"', 1)[0]
    for klucz in KLUCZE_ADRESOW:
        assert f'name="wzorce.{klucz}"' in grupa, klucz
        assert f'name="wzorce_portali.pracuj.{klucz}"' in grupa, klucz
    wzorce = html.split('data-ust-odsiew-grupa="wzorce">', 1)[1].split('data-ust-odsiew-grupa="adresy"', 1)[0]
    assert "adresy_" not in wzorce

    blad = uow.widok_odsiew(klucze, {"O": {}}, None, {"wzorce.adresy_ats": "zła lista"}, {})
    assert 'data-ust-odsiew-grupa="adresy">' in blad and 'data-ust-odsiew-grupa="wzorce" hidden>' in blad
    assert ufa.parametr_zrodla("odsiew", "adresy") == "sekcja=adresy&"


def test_slad_wezly_adresow(domyslne):
    rekord = {"opis": "Pisz: ALTEN_RODO@alten.test. Aplikuj: https://jobs.lever.co/acme/1", "firma": "Acme"}
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(7, 1, "Acme"):
        pola, pominiete = pola_adresow(rekord, {"jobposting": {"hiringOrganization": {"url": "https://acme.test"}}})
    [(_, _, _, wezly)] = zachowane
    adresy_w, pola_w = wezly
    assert adresy_w.nazwa == "Oferta: adresy www w danych"
    assert adresy_w.wejscie == {"źródła": "hiringOrganization sameAs/url, apply_url z API, linki w opisie, domeny e-maili w opisie"}
    assert set(adresy_w.wyjscie) == {"adresy", "uwaga"} and len(adresy_w.wyjscie["adresy"]) == 3
    assert pola_w.nazwa == "Oferta: pola adresów"
    assert pola_w.wejscie == {"adresy z danych": adresy_w.wyjscie["adresy"]}
    assert pola_w.wyjscie == {**pola, "pominięte": pominiete}
    assert pominiete == ["ALTEN_RODO@alten.test: adres nierekrutacyjny"]
    assert pola["adres_aplikowania"] == "https://jobs.lever.co/acme/1" and pola["strona_firmy"] == "https://acme.test"


def test_ustal_bez_adresow_daje_cztery_puste_pola(domyslne):
    assert ustal({"firma": "Acme"}, []) == (PUSTE_POLA, [])
    assert SKAD_MAIL == "domena e-maila w opisie"
