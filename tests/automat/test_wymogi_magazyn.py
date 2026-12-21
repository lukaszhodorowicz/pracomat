"""Zapis wymogów i wybór ofert do ponownego przeliczenia."""

import hashlib
import json
import sqlite3

import pytest

import pomoc
from atrapa_baserow import AtrapaBaserow, wiersz_baserow
from pomoc_odsiew import wiersz
from test_wymogi_wynik import POZOSTALE_15

from automat import oferty_magazyn
from automat.magazyn import Magazyn
from automat.magazyn_wspolne import POLA, POLA_PELNE
from odsiew.model_pol.tekst import tekst_dla_modelu
from odsiew.oferta_rekord import POLE_OFERTA_POLA, rekord_ujednolicony
from odsiew.wymogi_magazyn import do_zrobienia, odczytaj, wpis
from odsiew.wymogi_wynik import WERSJA_ZAPYTANIA, zloz_wynik

OPIS = "Przygotujesz krótkie raporty."
WYNIK = {
    "stan": "ok",
    "wersja_zapytania": WERSJA_ZAPYTANIA,
    "kluczowe": [OPIS],
    "pola": {"required_qualifications": [OPIS]},
}


def hash_opisu(w):
    return hashlib.sha256(tekst_dla_modelu(rekord_ujednolicony(w)).encode()).hexdigest()


def test_sqlite_migracja_odczyt_i_ochrona_statusu(tmp_path):
    plik = tmp_path / "oferty.db"
    kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(plik)})
    mag = Magazyn(kon)
    mag.wstaw(625, [
        wiersz(1, firma="", opis=OPIS),
        wiersz(2, firma="", opis=OPIS, status="WYSŁANE"),
    ], zachowaj_id=True)
    assert mag.zapisz_odsiew(625, [{"id": 1, POLE_OFERTA_POLA: "{}"}]) == 0
    mag.zamknij()
    with sqlite3.connect(plik) as db:
        db.execute("ALTER TABLE oferty DROP COLUMN wymogi")

    ro = Magazyn(kon, tylko_odczyt=True)
    (przed,) = ro.wiersze_odsiewu(625)
    ro.zamknij()
    assert odczytaj(przed) is None
    assert do_zrobienia([przed], WERSJA_ZAPYTANIA, hash_opisu) == [przed]
    assert oferty_magazyn.oferta(kon, 625, 1)["wymogi"] == ""
    with sqlite3.connect(plik) as db:
        assert not db.execute("SELECT 1 FROM pragma_table_info('oferty') WHERE name = 'wymogi'").fetchone()

    dane = {
        **POZOSTALE_15,
        "required_qualifications": [OPIS],
        "nice_to_have_qualifications": [],
    }
    tekst = tekst_dla_modelu(rekord_ujednolicony(przed))
    wynik = zloz_wynik({"content": json.dumps(dane)}, tekst, OPIS, "model-testowy")
    assert wynik["stan"] == "ok"
    assert wynik["kontrola"]["brakujace_pola"] == []
    mag = Magazyn(kon)
    assert mag.zapisz_odsiew(625, [{"id": i, **wpis(wynik)} for i in (1, 2)]) == 1
    mag.zamknij()

    ro = Magazyn(kon, tylko_odczyt=True)
    (po,) = ro.wiersze_odsiewu(625)
    (wyslana,) = ro.wiersze_odsiewu(625, wyslane=True)
    ro.zamknij()
    assert odczytaj(po) == wynik
    assert do_zrobienia([po], WERSJA_ZAPYTANIA, hash_opisu) == []
    assert odczytaj(oferty_magazyn.oferta(kon, 625, 1)) == wynik
    assert odczytaj(wyslana) is None


def test_baserow_pomija_wymogi_i_zapisuje_pozostale_pola(caplog):
    http = AtrapaBaserow({625: [wiersz_baserow(wiersz(i, firma="", opis=OPIS)) for i in (1, 2)]})
    mag = Magazyn(pomoc.kon(), otworz=http)
    mag.zapisz_odsiew(625, [
        {"id": 1, **wpis(WYNIK), "Triaż": "OK"},
        {"id": 2, **wpis(WYNIK)},
    ])
    (patch,) = http.zapisy()
    assert patch[2]["items"] == [{"id": 1, "Triaż": "OK"}]
    assert all(odczytaj(w) is None for w in mag.wiersze_odsiewu(625))
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "Wymogi" in r.message]) == 1


@pytest.mark.parametrize(("zmiany", "oczekiwana"), [
    ({}, False),
    ({"opis": OPIS + " Zaprezentujesz wyniki."}, True),
    ({"wynik": {"stan": "blad_odpowiedzi"}}, True),
    ({"wynik": {"wersja_zapytania": "starsza"}}, True),
    ({"Wymogi": ""}, True),
    ({"Wymogi": "{"}, True),
    ({"Wymogi": "[]"}, True),
    ({"oferta_pola": ""}, False),
    ({"oferta_pola": "stary"}, False),
    ({"oferta_pola": None}, False),
])
def test_wybor_do_przeliczenia(zmiany, oczekiwana):
    w = wiersz(1, firma="", opis=OPIS, oferta_pola="{}")
    wynik = {**WYNIK, "hash_wejscia": hash_opisu(w), **zmiany.get("wynik", {})}
    w.update(wpis(wynik))
    w.update({k: v for k, v in zmiany.items() if k != "wynik"})
    if w["oferta_pola"] is None:
        del w["oferta_pola"]
    assert do_zrobienia([w], WERSJA_ZAPYTANIA, hash_opisu) == ([w] if oczekiwana else [])


def test_kolejka_wyboru_bez_wymogow():
    assert "wymogi" not in POLA
    assert "wymogi" in POLA_PELNE  # jedna oferta w potoku: krok `ocena` podaje z nich powód braku procentu
