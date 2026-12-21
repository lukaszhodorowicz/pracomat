"""Tekst dla modelu pól: pola portalu jako nagłówek i cały opis, jak w prototypie etap6_nuextract (rekordy zmyślone)."""

import pytest

from odsiew.model_pol.tekst import tekst_dla_modelu, widelki_portalu


def test_kolejnosc_pol_i_wynagrodzenie_po_rodzaju_umowy():
    r = {"wazne_do": "2026-12-31", "data_publikacji": "2026-12-01", "branza": "IT", "poziom": "Mid", "rodzaj_umowy": "B2B",
         "wymagana_lokalizacja_kandydata": "Polska", "lokalizacja": "Gdańsk", "tryb_z_portalu": "zdalna", "firma": "Przykład sp. z o.o.",
         "tytul": "Analityk", "widelki_od": "6000", "widelki_do": "10000", "waluta": "PLN", "okres_stawki": "MONTH", "opis": "Opis."}
    assert tekst_dla_modelu(r) == (
        "Stanowisko (portal): Analityk\nFirma (portal): Przykład sp. z o.o.\nTryb pracy (portal): zdalna\nLokalizacja (portal): Gdańsk\n"
        "Wymagana lokalizacja kandydata (portal): Polska\nRodzaj umowy (portal): B2B\nWynagrodzenie (portal): 6000–10000 PLN MONTH\n"
        "Poziom (portal): Mid\nBranża lub kategoria (portal): IT\nData publikacji (portal): 2026-12-01\nWażne do (portal): 2026-12-31\n\nOpis.")


def test_wynagrodzenie_takze_bez_rodzaju_umowy():
    assert tekst_dla_modelu({"tytul": "A", "poziom": "Senior", "widelki_od": "5000", "opis": "x"}) == (
        "Stanowisko (portal): A\nWynagrodzenie (portal): od 5000\nPoziom (portal): Senior\n\nx")


@pytest.mark.parametrize("rekord,oczekiwane", [
    ({}, ""),
    ({"widelki_od": "", "widelki_do": "  "}, ""),
    ({"widelki_od": "15 000"}, "od 15 000"),
    ({"widelki_do": "9.000,50"}, "do 9.000,50"),
    ({"widelki_od": "15k+"}, "15k+"),
    ({"widelki_do": "do uzgodnienia"}, "do uzgodnienia"),
    ({"widelki_od": "6000", "widelki_do": "10000", "waluta": "PLN", "okres_stawki": "MONTH"}, "6000–10000 PLN MONTH"),
    ({"widelki_od": "17,621", "waluta": "PLN", "okres_stawki": "gross monthly"}, "od 17,621 PLN gross monthly"),
    ({"widelki_od": "100", "okres_stawki": "godzina"}, "od 100 godzina"),
])
def test_widelki(rekord, oczekiwane):
    assert widelki_portalu(rekord) == oczekiwane


def test_brak_widelek_bez_wiersza_wynagrodzenia():
    t = tekst_dla_modelu({"rodzaj_umowy": "UoP", "waluta": "PLN", "okres_stawki": "MONTH", "opis": "x"})
    assert t == "Rodzaj umowy (portal): UoP\n\nx"


def test_podwojna_encja_w_tytule_i_zwiniecie_bialych_znakow():
    t = tekst_dla_modelu({"tytul": "Specjalista &amp;#8211;  sprzedaż\n zdalnie", "opis": "x"})
    assert t == "Stanowisko (portal): Specjalista – sprzedaż zdalnie\n\nx"


def test_lokalizacja_kandydata_z_lista_wyboru_pomijana():
    t = tekst_dla_modelu({"lokalizacja": "Kraków", "wymagana_lokalizacja_kandydata": "Polska --- Niemcy --- Czechy", "opis": "x"})
    assert t == "Lokalizacja (portal): Kraków\n\nx"


@pytest.mark.parametrize("zrodlo,wchodzi", [
    ("API portalu (applyUrl)", True),
    ("link w opisie: „aplikuj”", False),
    ("", False),
])
def test_adres_aplikowania_tylko_ze_zrodla_api(zrodlo, wchodzi):
    t = tekst_dla_modelu({"tytul": "A", "adres_aplikowania": "https://example.com/aplikuj", "adres_aplikowania_zrodlo": zrodlo, "opis": "x"})
    assert ("Adres aplikowania (portal): https://example.com/aplikuj" in t) is wchodzi


@pytest.mark.parametrize("zrodlo,wchodzi", [
    ("blok danych ogłoszenia: hiringOrganization.sameAs", True),
    ("domena linku w opisie (example.com)", False),
])
def test_strona_firmy_tylko_z_bloku_danych(zrodlo, wchodzi):
    t = tekst_dla_modelu({"strona_firmy": "https://example.com", "strona_firmy_zrodlo": zrodlo, "opis": "x"})
    assert t == ("Strona firmy (portal): https://example.com\n\nx" if wchodzi else "x")


def test_adresy_po_polach_portalu_w_kolejnosci():
    t = tekst_dla_modelu({"wazne_do": "2026-12-31", "strona_firmy": "https://a.example", "strona_firmy_zrodlo": "blok danych ogłoszenia: x",
                          "adres_aplikowania": "https://b.example", "adres_aplikowania_zrodlo": "API", "opis": "x"})
    assert t == ("Ważne do (portal): 2026-12-31\nStrona firmy (portal): https://a.example\n"
                 "Adres aplikowania (portal): https://b.example\n\nx")


def test_bez_pol_portalu_sam_opis():
    assert tekst_dla_modelu({"tytul": "", "firma": None, "opis": "Sam opis\n\nz akapitami."}) == "Sam opis\n\nz akapitami."
    assert tekst_dla_modelu({}) == ""


def test_dlugi_opis_nie_jest_ucinany():
    opis = "Zdanie opisu oferty. " * 600
    assert len(opis) > 8000
    t = tekst_dla_modelu({"tytul": "A", "opis": opis})
    assert t == "Stanowisko (portal): A\n\n" + opis
