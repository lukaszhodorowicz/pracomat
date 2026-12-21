"""Ustawienia konta zmieniają zapytania do źródeł i werdykt filtra."""

import json

import pytest

from atrapy import AtrapaHttp, kontekst
import pomoc_frazy
from czujka import konfiguracja, filtry
from czujka.zrodla import euremotejobs, himalayas, jobicy, nofluffjobs, remoterocketship, weworkremotely, workingnomads


def ustawienia(portal, **pola):
    dane = {"portale": {"linkedin": {"wlaczony": False}, portal: pola}}
    return pomoc_frazy.sprawdz(dane).portale[portal]


@pytest.mark.parametrize(("pole", "wartosc"), [
    ("waga_sygnalu", 0), ("kara_antysygnalu", 3), ("min_punkty_sygnalow", 1),
])
def test_waga_i_prog_sygnalow_per_zrodlo(pole, wartosc):
    wspolne = {"sygnaly": ["automatyzacja", "integracja"], "anty_sygnaly": ["sprzedaż"], "tytul_rdzen": [], "tytul_trener": []}
    normalne = konfiguracja.filtry_portalu("jobicy", wspolne)
    zmienione = konfiguracja.filtry_portalu("jobicy", wspolne, {pole: wartosc})
    opis = {"desc": "Automatyzacja, integracja i sprzedaż"}
    assert filtry.powod_odrzucenia("Specjalista", None, opis, 0, normalne) is None
    assert filtry.powod_odrzucenia("Specjalista", None, opis, 0, zmienione) == "sygnały/anty"


def test_przelicznik_godzin_per_zrodlo():
    stawka = {"salmax": 20, "salperiod": "hour"}
    wspolne = {"min_mies": 3000}
    assert not filtry._za_niska_stawka(stawka, konfiguracja.filtry_portalu("jobicy", wspolne))
    assert filtry._za_niska_stawka(stawka, konfiguracja.filtry_portalu("jobicy", wspolne, {"godziny_miesiaca": 100}))


@pytest.mark.parametrize(("modul", "parametr"), [(himalayas, "limit"), (jobicy, "count")])
def test_liczba_wynikow_portalu(modul, parametr):
    http = AtrapaHttp([(modul.URL, {})])
    portal = modul.__name__.rsplit(".", 1)[-1]
    modul.zbierz(kontekst(ustawienia(portal, frazy=["automation"], wyniki_na_fraze=7), http))
    assert http.zapytania[0][1][parametr] == 7


def test_working_nomads_region_czas_i_limit():
    http = AtrapaHttp([(workingnomads.URL, {})])
    ust = ustawienia("workingnomads", limit=42, okno_h=10, pomijaj_wygasle=False, regiony_pobierania=["EMEA"])
    workingnomads.zbierz(kontekst(ust, http))
    zapytanie = http.zapytania[0][2]
    assert zapytanie["size"] == 42
    assert zapytanie["query"]["bool"]["must"] == [
        {"terms": {"locations": ["EMEA"]}},
        {"range": {"pub_date": {"gte": "now-10h"}}},
    ]


def test_nofluffjobs_region_zapytania():
    http = AtrapaHttp([("https://nofluffjobs.com", {})])
    nofluffjobs.zbierz(kontekst(ustawienia("nofluffjobs", regiony_pobierania=["cz"]), http))
    assert http.zapytania[0][0].endswith("&region=cz")


def test_kanaly_rss():
    adres = "https://weworkremotely.com/inny.rss"
    http = AtrapaHttp([(adres, "")])
    weworkremotely.zbierz(kontekst(ustawienia("weworkremotely", kanaly=[adres]), http))
    assert [url for url, *_ in http.zapytania] == [adres]


def test_region_sitemap():
    adres = remoterocketship.ADRES_MAPY.format("worldwide")
    http = AtrapaHttp([(adres, "")])
    remoterocketship.zbierz(kontekst(ustawienia("remoterocketship", regiony_pobierania=["worldwide"]), http))
    assert [url for url, *_ in http.zapytania] == [adres]


def test_tolerancja_daty_rocketship():
    wpis = {"title": "Oferta", "datePosted": "2026-11-06T00:00:00Z"}
    kand = {"url": "https://example.test/1", "loc_dom": "Worldwide"}
    prog = remoterocketship.do_ms("2026-11-06T12:00:00Z")
    assert remoterocketship.wiersz("1", kand, wpis, prog, 0) is None
    assert remoterocketship.wiersz("1", kand, wpis, prog, 24) is not None


@pytest.mark.parametrize(("zmiany", "liczba"), [
    ({"strony_na_fraze": 1}, 1),
    ({"prog_starych": 1, "pomin_promowane_w_liczniku_starych": False}, 1),
    ({"prog_starych": 1, "pomin_promowane_w_liczniku_starych": True}, 2),
    ({"prog_starych": 2, "pomin_promowane_w_liczniku_starych": False}, 2),
])
def test_stronicowanie_eu_remote_jobs(zmiany, liczba):
    strona = json.dumps({"html": '<li id="job_listing-1" class="job_position_featured">Posted 8 days</li>'})
    http = AtrapaHttp([(euremotejobs.URL, strona)])
    ust = ustawienia("euremotejobs", frazy=["automation"], wyniki_na_strone=8, **zmiany)
    euremotejobs.zbierz(kontekst(ust, http))
    assert len(http.zapytania) == liczba
    assert all("per_page=8" in dane for _, _, dane in http.zapytania)


def test_porownywana_granica_stawki_agregatora():
    meta = {"salmin": 1000, "salmax": 3500, "salperiod": "month"}
    wspolne = {"min_mies": 3000}
    assert not filtry._za_niska_stawka(meta, konfiguracja.filtry_portalu("jobicy", wspolne))
    assert filtry._za_niska_stawka(meta, konfiguracja.filtry_portalu("jobicy", wspolne, {"porownywana_stawka": "dolna"}))


@pytest.mark.parametrize("modul", [himalayas, jobicy, workingnomads])
def test_brak_regionu_z_konta(modul):
    kod = modul.__name__.rsplit(".", 1)[-1]
    filtr = ustawienia(kod, filtry={"brak_regionu": "brak"})["filtry"]
    assert modul.wiersz({})["meta"]["location"] == "Worldwide"
    assert modul.wiersz({}, filtr)["meta"]["location"] == ""


def test_eu_remote_brak_regionu_z_konta():
    blok = (
        '1" data-href="https://example.test/1"><h3 class="job_listing-title">Specjalista</h3>'
        '<div class="job_listing-company"><strong>Firma</strong></div>'
    )
    filtr = ustawienia("euremotejobs", filtry={"brak_regionu": "brak"})["filtry"]
    assert euremotejobs.wiersz(blok, 1, kontekst({}, None).teraz)["meta"]["location"] == "Worldwide"
    assert euremotejobs.wiersz(blok, 1, kontekst({}, None).teraz, filtr)["meta"]["location"] == ""


@pytest.mark.parametrize(("brak_regionu", "powod"), [("Worldwide", "geo"), ("brak", None)])
def test_wwr_brak_regionu_z_konta_zmienia_werdykt(brak_regionu, powod):
    blok = "<guid>https://example.test/1</guid><title>Firma: Specjalista</title>"
    f = ustawienia("weworkremotely", filtry={"brak_regionu": brak_regionu})["filtry"]
    f = {**f, "kraje_ok": ["Poland"], "tytul_rdzen": [], "tytul_trener": []}
    oferta = weworkremotely.wiersz(blok, f)
    assert filtry.powod_odrzucenia(oferta["tytul"], oferta["posted"], oferta["meta"], 0, f) == powod
