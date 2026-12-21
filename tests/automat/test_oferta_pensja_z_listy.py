"""Pensja i forma umowy z listy ofert w rekordzie wspólnego formatu (D-2026-12-16-09), dane zmyślone.

1. Pensja strony zostaje w widełkach, a pensja listy (napis portalu i stawka miesięczna czujki) stoi obok w polu
   `pensja_z_listy`: oba końce zakresu, waluta i okres, także przy różnych okresach i danych częściowych.
   Kryterium pensji widzi obie wersje, więc górny koniec listy nie ginie za pojedynczą kwotą strony.
2. Forma umowy: pełny wpis z panelu (mapowanie albo wyłączenie całej wartości z ukośnikiem) ma pierwszeństwo przed
   rozcięciem pola, w regułach wspólnych i źródłowych.
3. Audyt uznaje pensję za zgubioną, gdy kryterium nie widzi zakresu listy z oboma końcami, i ostrzega przy włączonym progu.
Oczekiwane wartości są wpisane jawnie, nie liczone testowaną funkcją.
"""

from __future__ import annotations

import json

import pytest

import pomoc  # noqa: F401
from odsiew import audyt_formatu, oferta_pensja, skrypt_pensja, skrypt_umowa
from odsiew import oferta_rekord as orek
from odsiew import skrypt_ocena as so
from odsiew.oferta_format import ujednolic
from odsiew.skrypt_widelki import widelki
from test_oferta_format_zrodla import (  # noqa: F401  konto: fixture ustawień konta
    OPIS_NEUTRALNY,
    _justjoin_oferta,
    _n8n_zlecenia_oferta,
    _pracuj_oferta,
    _wiersz_magazynu,
    konto,
)


def _wiersz(zrodlo="pracuj", salary="", stawka_od="", stawka_do="", **inne):
    return {"tab": 624, "id": 500, "zrodlo": f"czujka:{zrodlo}", "tytul": "Specjalista ds. automatyzacji",
            "firma": "Firma Testowa", "lokalizacja": "Warszawa", "url": "https://portal.example/oferta/500",
            "salary": salary, "stawka_od": stawka_od, "stawka_do": stawka_do, "opis": OPIS_NEUTRALNY,
            "posted": "2026-12-15", **inne}


def _ze_strony(wiersz, base_salary):
    """Rekord z magazynu po pobraniu strony z blokiem JobPosting (zapis `oferta_pola` jak w potoku)."""
    jp = {"@type": "JobPosting", "description": OPIS_NEUTRALNY, "baseSalary": base_salary}
    _, rekord = ujednolic(wiersz, "Strona", {"jobposting": jp})
    zapis = {**wiersz, "oferta_pola": orek.spakuj_pola(rekord)}
    return orek.rekord_ujednolicony(zapis, wiersz["tab"])


@pytest.mark.parametrize(("salary", "stawka_od", "stawka_do", "oczekiwane"), [
    ("35 000–45 000 zł brutto / mies.", "", "", [
        {"od": 35000, "do": 45000, "waluta": "PLN", "okres": "MONTH", "tekst": "35 000–45 000 zł brutto / mies."}]),
    ("90–115 PLN", "19320", "19320", [
        {"od": 90, "do": 115, "waluta": "PLN", "okres": "", "tekst": "90–115 PLN"},
        {"od": 19320, "do": 19320, "waluta": "PLN", "okres": "MONTH", "tekst": "stawka z listy: 19320–19320 PLN/MONTH"}]),
    ("od 15 000 PLN", "", "", [{"od": 15000, "do": "", "waluta": "PLN", "okres": "", "tekst": "od 15 000 PLN"}]),
    ("", "12000", "", [
        {"od": 12000, "do": "", "waluta": "PLN", "okres": "MONTH", "tekst": "stawka z listy: 12000 PLN/MONTH"}]),
    ("", "", "16000", [
        {"od": "", "do": 16000, "waluta": "PLN", "okres": "MONTH", "tekst": "stawka z listy: 16000 PLN/MONTH"}]),
    ("konkurencyjne wynagrodzenie", "", "", [
        {"od": "", "do": "", "waluta": "", "okres": "", "tekst": "konkurencyjne wynagrodzenie"}]),
    ("", "", "", []),
], ids=["zakres-miesieczny", "rozne-okresy", "tylko-dolny", "tylko-stawka-od", "tylko-stawka-do", "tekst", "brak"])
def test_pensja_z_listy_ma_oba_konce_walute_i_okres(salary, stawka_od, stawka_do, oczekiwane):
    assert oferta_pensja.grupy_z_listy(_wiersz(salary=salary, stawka_od=stawka_od, stawka_do=stawka_do)) == oczekiwane


def test_jedna_kwota_strony_nie_zastepuje_zakresu_listy(konto):
    """Strona podaje 35000, lista 35000–45000: rekord ma obie wersje, a próg 40000 przechodzi dzięki górnemu końcowi listy."""
    wiersz = _wiersz(salary="35 000–45 000 zł brutto / mies.")
    rekord = _ze_strony(wiersz, {"currency": "PLN", "value": {"value": 35000, "unitText": "MONTH"}})
    assert (rekord["widelki_od"], rekord["widelki_do"], rekord["waluta"], rekord["okres_stawki"]) == (35000, "", "PLN", "MONTH")
    assert rekord["pensja_z_listy"] == [
        {"od": 35000, "do": 45000, "waluta": "PLN", "okres": "MONTH", "tekst": "35 000–45 000 zł brutto / mies."}]
    grupy, skad = widelki(rekord, [])
    assert [(g["od"], g["do"], g["waluta"], g["okres"]) for g in grupy] == [
        (35000.0, 35000.0, "PLN", "MONTH"), (35000.0, 45000.0, "PLN", "MONTH")]
    assert skad == "pola portalu i lista ofert"

    konto(prog_stawki=40000)
    assert skrypt_pensja.pensja(rekord)["decyzja"] == so.PRZECHODZI
    konto(prog_stawki=46000)
    assert skrypt_pensja.pensja(rekord)["decyzja"] == so.ODPADA


def test_rozne_okresy_strony_i_listy_zostaja_obie(konto):
    """Strona: 100–120 EUR za godzinę; lista: zakres miesięczny w PLN i stawka czujki. Żadna wersja nie ginie."""
    wiersz = _wiersz(salary="14 000–15 000 zł / mies.", stawka_od="14000", stawka_do="15000")
    rekord = _ze_strony(wiersz, {"currency": "EUR", "value": {"minValue": 100, "maxValue": 120, "unitText": "HOUR"}})
    assert (rekord["widelki_od"], rekord["widelki_do"], rekord["waluta"], rekord["okres_stawki"]) == (100, 120, "EUR", "HOUR")
    grupy, _ = widelki(rekord, [])
    assert [(g["od"], g["do"], g["waluta"], g["okres"]) for g in grupy] == [
        (100.0, 120.0, "EUR", "HOUR"), (14000.0, 15000.0, "PLN", "MONTH")]


def test_pusta_strona_bierze_pensje_z_listy_a_tekst_nie_odrzuca(konto):
    rekord = _ze_strony(_wiersz(salary="od 15 000 PLN / mies."), None)
    assert (rekord["widelki_od"], rekord["widelki_do"], rekord["waluta"], rekord["okres_stawki"]) == (15000, "", "PLN", "MONTH")
    konto(prog_stawki=14000)
    assert skrypt_pensja.pensja(rekord)["decyzja"] == so.PRZECHODZI

    tekst = _ze_strony(_wiersz(salary="do uzgodnienia"), None)
    assert tekst["widelki_od"] == "do uzgodnienia"
    assert skrypt_pensja.pensja(tekst)["decyzja"] != so.ODPADA


# --- Forma umowy: pełny wpis z panelu przed rozcięciem pola ---

ZRODLA_Z_UKOSNIKIEM = {
    "justjoin": lambda: _justjoin_oferta("justjoin", typ="any"),
    "rocketjobs": lambda: _justjoin_oferta("rocketjobs", typ="any"),
    "pracuj": lambda: _pracuj_oferta(typ="any / full_time"),
    "n8n_zlecenia": _n8n_zlecenia_oferta,
}


def _rekord_umowy(zrodlo, pole):
    wiersz = _wiersz_magazynu(zrodlo, ZRODLA_Z_UKOSNIKIEM[zrodlo]())
    wiersz["employment_type"] = pole
    wiersz["opis"] = OPIS_NEUTRALNY
    _, rekord = ujednolic(wiersz, "Baza", {"baza": {"opis": OPIS_NEUTRALNY}})
    return rekord


@pytest.mark.parametrize("zrodlo", sorted(ZRODLA_Z_UKOSNIKIEM))
@pytest.mark.parametrize("regula", ["wspolna", "zrodla"])
@pytest.mark.parametrize(("wpisy", "pole", "oczekiwane"), [
    (["any / full_time=UoP"], "any / full_time", {"UoP"}),
    (["any/full_time=UoP"], "any /  full_time", {"UoP"}),
    (["b2b / full_time="], "b2b / full_time", set()),
    (["b2b / full_time=UZ"], "b2b / full_time", {"UZ"}),
    (["permanent=UoP"], "b2b / full_time", {"B2B"}),
    (["b2b / full_time="], "b2b / full_time, permanent", {"UoP"}),
], ids=["mapowanie-calej", "odstepy", "wylaczenie-calej", "calosc-przed-czescia", "czesci-bez-wpisu", "druga-wartosc"])
def test_pelny_wpis_panelu_przed_rozcieciem_pola(konto, zrodlo, regula, wpisy, pole, oczekiwane):
    umowa = {"umowa": {"wartosci_pola": wpisy}}
    konto({"odsiew_skrypt": umowa} if regula == "wspolna" else {"odsiew_skrypt_portali": {zrodlo: umowa}},
          forma_umowy=["UoP"])
    rekord = _rekord_umowy(zrodlo, pole)
    assert rekord["rodzaj_umowy"] == pole
    znalezione, _ = skrypt_umowa.formy(rekord)
    assert znalezione == oczekiwane


# --- Audyt: utrata zakresu pensji ---

def test_audyt_wykrywa_utrate_konca_zakresu_i_ostrzega_przy_progu(monkeypatch):
    wiersz = _wiersz(salary="35 000–45 000 zł brutto / mies.", stawka_od="35000", stawka_do="45000",
                     oferta_pola=json.dumps({"metoda_pobrania": "Strona", "widelki_od": 35000, "waluta": "PLN",
                                             "okres_stawki": "MONTH"}))
    kand = {"kraj": "Polska", "preferencje": {"tryb_pracy": ["zdalna", "hybrydowa", "stacjonarna"], "prog_stawki": 40000}}
    czysty = audyt_formatu.audytuj_wiersze([wiersz], kandydat=kand)
    assert czysty["po_zrodle_i_polu"]["pracuj"]["salary"] == {"podane": 1, "zgubione": 0, "przyklady": []}
    assert czysty["ostrzezenia"] == []

    # Regresja: rekord zachowuje tylko kwotę strony (35000), bez górnego końca listy.
    monkeypatch.setattr(orek, "grupy_z_listy", lambda w: [])
    zgubiony = audyt_formatu.audytuj_wiersze([wiersz], kandydat=kand)
    assert zgubiony["po_zrodle_i_polu"]["pracuj"]["salary"] == {"podane": 1, "zgubione": 1, "przyklady": ["624/500"]}
    assert zgubiony["po_zrodle_i_polu"]["pracuj"]["stawka_od"]["zgubione"] == 1
    assert {(o["pole"], o["kryterium"]) for o in zgubiony["ostrzezenia"]} == {
        ("salary", "stawka"), ("stawka_od", "stawka"), ("stawka_do", "stawka")}


@pytest.mark.parametrize(("pensja", "zgubione"), [
    ([{"od": 35000, "do": 45000, "waluta": "PLN", "okres": "MONTH", "tekst": "x"}], 0),
    ([{"od": 35000, "do": 40000, "waluta": "PLN", "okres": "MONTH", "tekst": "x"}], 1),
    ([{"od": 30000, "do": 45000, "waluta": "PLN", "okres": "MONTH", "tekst": "x"}], 1),
    ([{"od": 35000, "do": 45000, "waluta": "EUR", "okres": "MONTH", "tekst": "x"}], 1),
    ([{"od": 35000, "do": 45000, "waluta": "PLN", "okres": "YEAR", "tekst": "x"}], 1),
    ([], 1),
], ids=["zachowany", "inny-gorny", "inny-dolny", "inna-waluta", "inny-okres", "brak"])
def test_pensja_zachowana_sprawdza_oba_konce_walute_i_okres(pensja, zgubione):
    wiersz = _wiersz(salary="35 000–45 000 zł brutto / mies.")
    rekord = {"widelki_od": "", "widelki_do": "", "waluta": "", "okres_stawki": "", "opis": "", "pensja_z_listy": pensja}
    assert audyt_formatu.pensja_zachowana("salary", wiersz, rekord) is (zgubione == 0)
