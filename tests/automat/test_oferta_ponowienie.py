"""Ponowienie pobrania danych ogłoszenia po zapisie zastępczym (krok 0 odsiewu), dwa biegi na przypadek.

Bieg 1 kończy się zapisem zastępczym „Baza cv-match (pobranie nieudane: …)”. Dopóki opis jest pusty albo krótki,
oferta bez statusu aplikacji wraca w następnym biegu na drogę swojego źródła i dostaje opis razem z polami.
LinkedIn mieści ponowienia w limicie na bieg z rotacją; oferta spoza wyboru nie jest odpytywana.
"""

from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

import pomoc
from automat.magazyn import Magazyn
from czujka import posrednik
from czujka.http import Blokada
from odsiew import oferta_pobranie, opisy, opisy_linkedin, wiersze
from odsiew.oferta_rekord import METODA_NIEUDANE, POLE_OFERTA_POLA, rekord_ujednolicony

PELNY = "Pełny opis ogłoszenia z obowiązkami i wymaganiami. " * 12
KONTENER = f'<div class="show-more-less-html__markup"><p>{PELNY}</p></div>'
BLOK = '<script type="application/ld+json">' + json.dumps(
    {"@type": "JobPosting", "title": "Specjalista", "skills": "SQL", "description": f"<p>{PELNY}</p>"}) + "</script>"


def _magazyn(monkeypatch, oferty):
    mag = Magazyn(pomoc.kon(magazyn="sqlite", sqlite={"plik": ":memory:"}))
    mag.wstaw(625, oferty, zachowaj_id=True)
    for nazwa, wartosc in (("MAG", mag), ("NA_SUCHO", False), ("TYLKO_ID", None), ("SCISLE_ID", False),
                           ("ZAREZERWOWANE_DLA_PYTAN", set())):
        monkeypatch.setattr(wiersze, nazwa, wartosc)
    monkeypatch.setattr(opisy.time, "sleep", Mock())
    return mag


def _oferta(i, zrodlo, opis=""):
    domena = next(d for d, z in posrednik.DOMENY.items() if z == zrodlo)
    return {"id": i, "url": f"https://{domena}/jobs/view/{i}", "job_id": f"test_{i}", "opis": opis,
            "zrodlo": f"czujka:{zrodlo}", "triaz": "DO_POTWIERDZENIA", "powod_odsiewu": "brak opisu w ogłoszeniu"}


def _linkedin(monkeypatch, odpowiedzi, limit, n=3):
    """Magazyn z `n` ofertami LinkedIna bez opisu; `odpowiedzi(numer biegu, adres)` daje treść albo rzuca wyjątek."""
    mag = _magazyn(monkeypatch, [_oferta(i, "linkedin") for i in range(1, n + 1)])
    stan = {"bieg": 0, "zapytania": []}

    def tekst(self, url, **_):
        stan["zapytania"].append(url.rsplit("/", 1)[-1])
        return odpowiedzi(stan["bieg"], url)

    monkeypatch.setattr(opisy_linkedin.Http, "tekst", tekst)
    monkeypatch.setitem(opisy.ust.PROGI, "limit_opisow_linkedin", limit)
    rotacja = opisy_linkedin.wybierz_na_bieg
    monkeypatch.setattr(opisy_linkedin, "wybierz_na_bieg", lambda w, lim: rotacja(w, lim, nr_biegu=stan["bieg"]))

    def bieg():
        stan["zapytania"].clear()
        wynik = opisy.dociagnij_opisy(log=Mock())
        stan["bieg"] += 1
        return wynik, sorted(stan["zapytania"]), {r["id"]: r for r in mag.wiersze_odsiewu(625)}

    return bieg


def _zastepczy(row, fragment=""):
    metoda = rekord_ujednolicony(row)["metoda_pobrania"]
    return metoda.startswith(METODA_NIEUDANE) and fragment in metoda and row["Job Description"] == ""


def _pelny(row, metoda):
    r = rekord_ujednolicony(row)
    return (r["metoda_pobrania"] == metoda and row["Job Description"] == r["opis"] and len(r["opis"]) > 500
            and (row["Triaż"], row["Powód odsiewu"], row["Status aplikacji"]) == ("", "", ""))


def test_a_linkedin_ponad_limit_nie_traci_proby_i_dostaje_opis_w_kolejnych_biegach(monkeypatch):
    bieg = _linkedin(monkeypatch, lambda *_: KONTENER, limit=1)
    wynik, zapytania, po = bieg()
    assert (wynik["cele"], wynik["ok"], wynik["blad"], len(zapytania)) == (3, 1, 2, 1)
    assert sum(_zastepczy(r, "limit zapytań LinkedIna na bieg") for r in po.values()) == 2
    assert all(r["Triaż"] == "DO_POTWIERDZENIA" for r in po.values() if _zastepczy(r))
    odpytane = set(zapytania)
    for zostalo in (1, 0):
        wynik, zapytania, po = bieg()
        assert (wynik["cele"], wynik["ok"], wynik["blad"], len(zapytania)) == (1, 1, 0, 1)
        assert not odpytane & set(zapytania)
        odpytane |= set(zapytania)
        assert sum(_zastepczy(r) for r in po.values()) == zostalo
    assert all(_pelny(r, oferta_pobranie.METODA_LINKEDIN) for r in po.values())
    wynik, zapytania, _ = bieg()
    assert (wynik["cele"], zapytania) == (0, [])


def test_b_linkedin_po_blokadzie_ponawia_wszystkie_oferty_w_nastepnym_biegu(monkeypatch):
    def odpowiedzi(nr, url):
        if nr == 0:
            raise Blokada("429")
        return KONTENER

    bieg = _linkedin(monkeypatch, odpowiedzi, limit=5)
    wynik, zapytania, po = bieg()
    # 20 odmów pod rząd pierwszej oferty (pula LinkedIna, D-2026-12-17-02) kończy LinkedIna w biegu; reszta bez zapytań
    assert (wynik["cele"], wynik["blad"], len(zapytania), set(zapytania)) == (3, 3, 20, {"1"})
    assert sorted(_zastepczy(r, "wstrzymany") for r in po.values()) == [False, True, True]
    assert all(_zastepczy(r) and r["Triaż"] == "DO_POTWIERDZENIA" for r in po.values())
    wynik, zapytania, po = bieg()
    assert (wynik["cele"], wynik["ok"], sorted(zapytania)) == (3, 3, ["1", "2", "3"])
    assert all(_pelny(r, oferta_pobranie.METODA_LINKEDIN) for r in po.values())
    assert bieg()[0]["cele"] == 0


def test_c_linkedin_bez_kontenera_opisu_jest_ponawiany_w_limicie_z_rotacja(monkeypatch):
    bieg = _linkedin(monkeypatch, lambda nr, url: "<html>ogłoszenie zdjęte</html>" if nr < 2 or url.endswith("/1")
                     else KONTENER, limit=2)
    wynik, zapytania, po = bieg()
    assert (wynik["cele"], wynik["blad"], zapytania) == (3, 3, ["1", "2"])
    assert _zastepczy(po[1], "nie ma kontenera opisu") and _zastepczy(po[3], "limit")
    wynik, zapytania, po = bieg()  # rotacja: oferta 3 dostaje próbę, niewybrana 2 nie jest odpytywana ani zapisywana
    assert (wynik["cele"], wynik["blad"], zapytania) == (2, 2, ["1", "3"])
    assert _zastepczy(po[3], "nie ma kontenera opisu") and _zastepczy(po[2], "nie ma kontenera opisu")
    wynik, zapytania, po = bieg()  # zdjęta oferta 1 nie blokuje pozostałych
    assert (wynik["cele"], wynik["ok"], zapytania) == (2, 2, ["2", "3"])
    assert _pelny(po[2], oferta_pobranie.METODA_LINKEDIN) and _pelny(po[3], oferta_pobranie.METODA_LINKEDIN)
    assert _zastepczy(po[1])


def test_linkedin_sprzed_migracji_i_nowe_dziela_jeden_limit_na_bieg(monkeypatch):
    bieg = _linkedin(monkeypatch, lambda *_: KONTENER, limit=2, n=4)
    wiersze.MAG.zapisz_odsiew(625, [{"id": i, POLE_OFERTA_POLA: "stary"} for i in (1, 2)])
    wynik, zapytania, po = bieg()
    assert (wynik["cele"], wynik["ok"], wynik["blad"], sorted(zapytania)) == (4, 2, 2, ["1", "2"])
    assert po[1][POLE_OFERTA_POLA] == "stary" and len(po[1]["Job Description"]) > 500
    assert _zastepczy(po[3], "limit") and _zastepczy(po[4], "limit")
    wynik, zapytania, po = bieg()
    assert (wynik["cele"], wynik["ok"], sorted(zapytania)) == (2, 2, ["3", "4"])


_STRONY = ["pracuj", "justjoin", "rocketjobs", "jobicy", "remoteok", "nofluffjobs", "remoterocketship"]
_AWARIE = {
    "strona nie pobrana": lambda: None,
    "limit czasu": TimeoutError("FlareSolverr nie odpowiedział"),
    "bez bloku JobPosting": lambda: "<html><p>Treść bez bloku danych</p></html>",
    "wadliwy blok": lambda: BLOK.replace('"title"', '"jobLocation": {"address": null}, "title"'),
}


def _zrodlo_stron(monkeypatch, awaria, zepsute):
    """Atrapy strony i API; `zepsute["tak"]` włącza awarię oferty 1 (oferta 2 zawsze dostaje poprawną odpowiedź)."""
    zapytania = []

    def zla(url):
        return zepsute["tak"] and url.rstrip("/").endswith("1")

    def strona(url):
        zapytania.append(url)
        if zla(url) and awaria in _AWARIE:
            a = _AWARIE[awaria]
            if isinstance(a, Exception):
                raise a
            return a()
        return BLOK

    def fetch_json(url):
        zapytania.append(url)
        return {"error": "Forbidden"} if zla(url) and awaria == "odmowa API" else {"title": PELNY}

    def api_wn(ladunek):
        numer = ladunek["query"]["ids"]["values"][0]
        zapytania.append(numer)
        if zla(numer) and awaria == "błąd sieci API":
            raise OSError("połączenie zerwane")
        return {"hits": {"hits": [{"_source": None if zla(numer) else {"description": f"<p>{PELNY}</p>"}}]}}

    monkeypatch.setattr(opisy, "pobierz_strone", strona)
    monkeypatch.setattr(opisy._d, "fetch_txt", strona)
    monkeypatch.setattr(opisy._d, "fetch_json", fetch_json)
    monkeypatch.setattr(oferta_pobranie, "_api_wn", api_wn)
    return zapytania


@pytest.mark.parametrize(
    "zrodlo,awaria",
    [(z, a) for z in _STRONY for a in _AWARIE]
    + [("nofluffjobs", "odmowa API"), ("workingnomads", "błąd sieci API"), ("workingnomads", "wadliwa odpowiedź API")],
)
@pytest.mark.parametrize("opis", ["", "krótko"])
def test_d_e_zrodla_stron_i_api_po_nieudanym_pobraniu_wracaja_na_droge_zrodla(zrodlo, awaria, opis, monkeypatch):
    if opis and zrodlo == "remoterocketship":
        pytest.skip("RemoteRocketship z opisem w kolumnie nie jest pobierany ponownie")
    mag = _magazyn(monkeypatch, [_oferta(1, zrodlo, opis), _oferta(2, zrodlo, opis)])
    zepsute = {"tak": True}
    zapytania = _zrodlo_stron(monkeypatch, awaria, zepsute)
    stara_droga = Mock(side_effect=AssertionError("stara ścieżka podmienia sam opis"))
    monkeypatch.setattr(opisy, "opis_dla", stara_droga)

    wynik = opisy.dociagnij_opisy(log=Mock())
    assert (wynik["cele"], wynik["ok"], wynik["blad"]) == (2, 1, 1)
    nieudana, udana = mag.wiersze_odsiewu(625)
    assert rekord_ujednolicony(nieudana)["metoda_pobrania"].startswith(METODA_NIEUDANE)
    assert (nieudana["Job Description"], nieudana["Triaż"], nieudana["Status aplikacji"]) == (
        opis, "DO_POTWIERDZENIA", "")
    metoda = rekord_ujednolicony(udana)["metoda_pobrania"]
    assert not metoda.startswith(METODA_NIEUDANE)

    zapytania.clear()  # przyczyna trwa: ponawiana jest tylko oferta z zapisem zastępczym
    wynik = opisy.dociagnij_opisy(log=Mock())
    assert (wynik["cele"], wynik["ok"], wynik["blad"]) == (1, 0, 1)
    assert zapytania and all(str(z).rstrip("/").endswith("1") for z in zapytania)
    assert mag.wiersze_odsiewu(625)[1] == udana

    zepsute["tak"] = False  # przyczyna ustąpiła: opis i pola z drogi źródła w jednym zapisie
    zapisy = []
    prawdziwy = opisy.zapisz
    monkeypatch.setattr(opisy, "zapisz", lambda tab, patches, **kw: (zapisy.append(patches), prawdziwy(tab, patches, **kw))[1])
    wynik = opisy.dociagnij_opisy(log=Mock())
    assert (wynik["cele"], wynik["ok"], wynik["blad"]) == (1, 1, 0)
    [[patch]] = zapisy
    assert patch["id"] == 1 and "Job Description" in patch and json.loads(patch[POLE_OFERTA_POLA])
    naprawiona = mag.wiersze_odsiewu(625)[0]
    r = rekord_ujednolicony(naprawiona)
    assert r["metoda_pobrania"] == metoda and naprawiona["Job Description"] == r["opis"]
    if zrodlo in ("jobicy", "remoteok", "remoterocketship"):
        assert r["wymagania_kluczowe"] == ["skills: SQL"] and not r["wymagania_brak"]
    if zrodlo != "remoteok":  # RemoteOK zachowuje opis z listy czujki (różnica dozwolona nr 1), pola z bloku strony
        assert len(r["opis"]) > 500
        assert (naprawiona["Triaż"], naprawiona["Powód odsiewu"], naprawiona["Status aplikacji"]) == ("", "", "")
        assert wynik["wyczyszczono_triaz"] == 1
    else:
        assert r["opis"] == opis and r["tytul"] == "Specjalista"

    zapytania.clear()
    assert opisy.dociagnij_opisy(log=Mock())["cele"] == 0
    assert zapytania == []
    stara_droga.assert_not_called()


def test_zapis_zastepczy_z_pelnym_opisem_i_oferta_ze_statusem_nie_sa_ponawiane(monkeypatch):
    mag = _magazyn(monkeypatch, [_oferta(1, "jobicy", PELNY), _oferta(2, "jobicy")])
    strona = Mock(return_value=None)
    monkeypatch.setattr(opisy._d, "fetch_txt", strona)
    wynik = opisy.dociagnij_opisy(log=Mock())
    assert (wynik["cele"], wynik["blad"]) == (2, 2)
    mag.zapisz_odsiew(625, [{"id": 2, "Status aplikacji": "Odrzucona"}])
    strona.reset_mock()
    assert opisy.dociagnij_opisy(log=Mock())["cele"] == 0
    strona.assert_not_called()
