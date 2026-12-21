"""Wymagania z pól portali zapisywane z tego samego pobrania kroku 0 (`odsiew/oferta_wymagania.py`, `oferta_pobranie.wpis`).

Porównanie 100 ofert z prototypem po zapisie i odczycie z magazynu jest w `test_oferta_pobranie.py`. Tu: pola dla
każdego źródła, puste listy z zachowanym źródłem, błędy pola jednej oferty, ślad i znacznik `stary`.
"""

from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

import pomoc
from automat import slad
from automat.magazyn import Magazyn
from odsiew import oferta_pobranie, opisy, opisy_linkedin, wiersze
from odsiew.oferta_rekord import POLE_OFERTA_POLA, ZNACZNIK_STARY, rekord_ujednolicony
from odsiew.oferta_wymagania import BRAK, NIEDOSTEPNE, WEZEL, ZRODLA, ZRODLO_JOBPOSTING, wymagania_oferty

JP = {"@type": "JobPosting", "title": "Analityk", "description": "<p>Opis stanowiska analityka danych.</p>",
      "datePosted": "2026-12-01"}
ADRES = {"pracuj": "https://www.pracuj.pl/praca/analityk,oferta,1", "justjoin": "https://justjoin.it/job-offer/analityk",
         "rocketjobs": "https://rocketjobs.pl/oferta-pracy/analityk", "nofluffjobs": "https://nofluffjobs.com/pl/job/analityk",
         "jobicy": "https://jobicy.com/jobs/1-analityk", "remoteok": "https://remoteok.com/remote-jobs/1",
         "weworkremotely": "https://weworkremotely.com/remote-jobs/analityk",
         "linkedin": "https://www.linkedin.com/jobs/view/1"}


def _wiersz(zrodlo, numer=1, opis="Krótki opis z listy ofert.", **kolumny):
    return {"tab": 625, "id": numer, "zrodlo": f"czujka:{zrodlo}", "url": ADRES[zrodlo], "opis": opis,
            "tytul": "Analityk", "firma": "Firma", "job_id": f"{zrodlo}_analityk", "oferta_pola": "", **kolumny}


def _strona(jp=JP, *, dodatki=""):
    blok = f'<script type="application/ld+json">{json.dumps(jp)}</script>' if jp else ""
    return f"<html>{blok}{dodatki}</html>"


def _next_data(sekcje):
    dane = {"props": {"pageProps": {"dehydratedState": {"queries": [{"state": {"data": {"textSections": sekcje}}}]}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(dane)}</script>'


def _umiejetnosci(wymagane, mile):
    tekst = json.dumps({"requiredSkills": wymagane, "niceToHaveSkills": mile}, separators=(",", ":"))[1:-1].replace('"', '\\"')
    return f"<script>self.__next_f.push([1,\"{tekst}\"])</script>"


def _wpis(monkeypatch, wiersz, strona=None, api=None):
    monkeypatch.setattr(opisy._d, "fetch_json", Mock(return_value=api))
    dociagacz = opisy_linkedin.Dociagacz(http=Mock(), spij=Mock(), limit=0)
    pobrane = oferta_pobranie.pobierz(wiersz, strona=lambda url: strona, dociagacz=dociagacz)
    pola = json.loads(oferta_pobranie.wpis(wiersz, pobrane)[POLE_OFERTA_POLA])
    return tuple(pola[p] for p in ("wymagania_kluczowe", "wymagania_mile", "wymagania_zrodlo", "wymagania_brak"))


SEKCJE = [{"sectionType": "requirements-expected", "textElements": ["Znajomość SQL", "Excel"]},
          {"sectionType": "technologies-optional", "textElements": ["Python"]},
          {"sectionType": "offered", "textElements": ["Karta sportowa"]}]
SKILL = [{"name": "SQL", "level": 4}], [{"name": "Python", "level": 0}]
NOFLUFF = {"title": "Analityk", "requirements": {"musts": [{"value": "SQL"}], "nices": [{"value": "Python"}]}}


@pytest.mark.parametrize(("zrodlo", "strona", "api", "kluczowe", "mile"), [
    ("pracuj", _strona(dodatki=_next_data(SEKCJE)), None, ["Znajomość SQL", "Excel"], ["Python"]),
    ("justjoin", _strona(dodatki=_umiejetnosci(*SKILL)), None, ["SQL (poziom 4)"], ["Python"]),
    ("rocketjobs", _strona(dodatki=_umiejetnosci(*SKILL)), None, ["SQL (poziom 4)"], ["Python"]),
    ("nofluffjobs", _strona(), NOFLUFF, ["SQL"], ["Python"]),
    ("jobicy", _strona({**JP, "skills": ["SQL", "Excel"], "educationRequirements": {"credentialCategory": "dyplom"}}),
     None, ["skills: SQL", "skills: Excel", "educationRequirements: dyplom"], []),
    ("remoteok", _strona({**JP, "qualifications": "Analiza danych"}), None, ["qualifications: Analiza danych"], []),
])
def test_wymagania_z_pol_portalu_tego_samego_pobrania(monkeypatch, zrodlo, strona, api, kluczowe, mile):
    oczekiwane_zrodlo = ZRODLA.get(zrodlo, ("", ZRODLO_JOBPOSTING))[1]
    assert _wpis(monkeypatch, _wiersz(zrodlo), strona, api) == (kluczowe, mile, oczekiwane_zrodlo, "")


@pytest.mark.parametrize(("zrodlo", "strona", "api"), [
    ("pracuj", _strona(dodatki=_next_data([])), None),
    ("pracuj", _strona(dodatki=_next_data([{"sectionType": "requirements-expected", "textElements": []}])), None),
    ("pracuj", _strona(dodatki=_next_data([{"sectionType": "offered", "textElements": ["Karta sportowa"]}])), None),
    ("justjoin", _strona(dodatki=_umiejetnosci([], [])), None),
    ("rocketjobs", _strona(dodatki=_umiejetnosci([], None)), None),
    ("nofluffjobs", _strona(), {"title": "Analityk"}),
    ("nofluffjobs", _strona(), {"requirements": None}),
    ("nofluffjobs", _strona(), {"requirements": {}}),
    ("nofluffjobs", _strona(), {"requirements": []}),
    ("nofluffjobs", _strona(), {"requirements": {"musts": [], "nices": []}}),
])
def test_pole_portalu_bez_pozycji_zachowuje_zrodlo(monkeypatch, zrodlo, strona, api):
    assert _wpis(monkeypatch, _wiersz(zrodlo), strona, api) == ([], [], ZRODLA[zrodlo][1], "")


@pytest.mark.parametrize(("zrodlo", "strona"), [
    ("jobicy", _strona()),
    ("remoteok", _strona()),
    ("weworkremotely", None),
    ("linkedin", None),
])
def test_zrodlo_bez_pol_wymagan_ma_powod_braku(monkeypatch, zrodlo, strona):
    assert _wpis(monkeypatch, _wiersz(zrodlo), strona) == ([], [], "", BRAK)


@pytest.mark.parametrize(("zrodlo", "strona", "api", "powod"), [
    ("pracuj", _strona(), None, "na stronie nie ma danych __NEXT_DATA__"),
    ("pracuj", _strona(dodatki='<script id="__NEXT_DATA__">{}</script>'), None, "textSections"),
    ("pracuj", _strona(dodatki=_next_data(None)), None, "textSections"),
    ("pracuj", _strona(dodatki=_next_data({})), None, "textSections"),
    ("pracuj", _strona(dodatki=_next_data([None])), None, "AttributeError"),
    ("pracuj", _strona(dodatki='<script id="__NEXT_DATA__" type="application/json">{"props": </script>'), None,
     "JSONDecodeError"),
    ("pracuj", None, None, "strona nie pobrana"),
    ("justjoin", _strona(dodatki='<script>self.__next_f.push([1,"\\"requiredSkills\\":[{\\"name]"])</script>'),
     None, "JSONDecodeError"),
    ("rocketjobs", _strona(), None, "na stronie nie ma pól requiredSkills / niceToHaveSkills"),
    ("nofluffjobs", _strona(), None, "API NoFluffJobs nie zwróciło oferty"),
    ("nofluffjobs", _strona(), {"requirements": {"musts": ["SQL"]}}, "AttributeError"),
    *[("nofluffjobs", _strona(), {"requirements": dane}, "requirements")
      for dane in ("SQL", ["SQL"], 1, True)],
    ("jobicy", None, None, "strona nie pobrana"),
    ("remoteok", "<html>bez bloku</html>", None, "na stronie nie ma bloku JobPosting"),
])
def test_blad_pola_portalu_daje_puste_listy_i_powod(monkeypatch, zrodlo, strona, api, powod):
    kluczowe, mile, skad, brak = _wpis(monkeypatch, _wiersz(zrodlo), strona, api)
    assert (kluczowe, mile, skad) == ([], [], "")
    assert brak.startswith(NIEDOSTEPNE) and powod in brak


def test_umiejetnosci_strony_bez_bloku_jobposting_z_tej_samej_strony(monkeypatch):
    zapytania = []

    def strona(url):
        zapytania.append(url)
        return _strona(None, dodatki=_umiejetnosci(*SKILL))

    pobrane = oferta_pobranie.pobierz(_wiersz("justjoin"), strona=strona)
    assert pobrane[3] == "ValueError: na stronie nie ma bloku JobPosting" and zapytania == [ADRES["justjoin"]]
    assert wymagania_oferty({"zrodlo": "justjoin"}, pobrane[2], pobrane[3]) == (
        ["SQL (poziom 4)"], ["Python"], ZRODLA["justjoin"][1], "")


def _magazyn(monkeypatch, oferty):
    mag = Magazyn(pomoc.kon(magazyn="sqlite", sqlite={"plik": ":memory:"}))
    mag.wstaw(625, oferty, zachowaj_id=True)
    for nazwa, wartosc in (("MAG", mag), ("NA_SUCHO", False), ("TYLKO_ID", None), ("SCISLE_ID", False),
                           ("ZAREZERWOWANE_DLA_PYTAN", set())):
        monkeypatch.setattr(wiersze, nazwa, wartosc)
    monkeypatch.setattr(opisy.time, "sleep", Mock())
    monkeypatch.setattr(opisy._d, "fetch_json", Mock(return_value=None))
    return mag


def test_blad_jednej_oferty_nie_przerywa_zapisu_pozostalych_a_slad_ma_wezel(monkeypatch):
    stary = _wiersz("pracuj", 4, opis="krótki")
    oferty = [_wiersz("pracuj", 1), _wiersz("justjoin", 2), _wiersz("linkedin", 3, opis="Pełny opis z LinkedIna."), stary]
    strony = {ADRES["pracuj"]: _strona(dodatki=_next_data([None])), ADRES["justjoin"]: _strona(dodatki=_umiejetnosci(*SKILL))}
    mag = _magazyn(monkeypatch, oferty)
    mag.zapisz_odsiew(625, [{"id": 4, POLE_OFERTA_POLA: ZNACZNIK_STARY}])
    monkeypatch.setattr(opisy, "pobierz_strone", strony.get)
    monkeypatch.setattr(opisy._d, "fetch_txt", strony.get)
    slady = []
    with slad.bieg("odsiew", eksportuj=lambda *args: slady.append(args)):
        wynik = opisy.dociagnij_opisy(tab=625, log=lambda *_: None)
    assert (wynik["ok"], wynik["blad"]) == (2, 2)  # stary pracuj idzie dawną drogą dociągania i też się nie udaje
    po = {w["id"]: w for w in mag.wiersze_odsiewu(625)}
    rekordy = {i: rekord_ujednolicony(po[i]) for i in (1, 2, 3)}
    assert rekordy[1]["wymagania_brak"].startswith(NIEDOSTEPNE + "AttributeError")
    assert rekordy[2]["wymagania_kluczowe"] == ["SQL (poziom 4)"]
    assert (rekordy[3]["wymagania_zrodlo"], rekordy[3]["wymagania_brak"]) == ("", BRAK)
    assert po[4][POLE_OFERTA_POLA] == ZNACZNIK_STARY
    wezly = [w for s in slady for w in s[3]]
    nazwy = set()
    while wezly:
        w = wezly.pop()
        nazwy.add(w.nazwa)
        wezly.extend(w.dzieci)
    assert WEZEL in nazwy
