"""Testy kolumny `oferta_pola` w magazynie SQLite, migracji znacznika `stary` i składania `rekord_ujednolicony`."""

from __future__ import annotations

import json
import sqlite3
from functools import cache
from pathlib import Path

import pytest

import pomoc
from automat import oferty_fts
from automat.magazyn import Magazyn, OdmowaZapisu
from automat.magazyn_wspolne import (
    KOLUMNY_ODSIEWU,
    POLA_CZUJKI,
    POLA_INNE,
    POLA_ODSIEWU,
    POLA_WSZYSTKIE,
)
from odsiew.oferta_rekord import (
    METODA_STARY,
    POLA_OFERTA_JSON,
    POLA_REKORDU,
    POLE_OFERTA_POLA,
    ZNACZNIK_STARY,
    rekord_ujednolicony,
    spakuj_pola,
    surowe_z_kolumn,
)

DANE = Path(__file__).parent / "fixtures" / "etap1"

# Dokładny schemat produkcyjnej tabeli `oferty` sprzed dodania kolumny `oferta_pola` (odczytany z `.schema oferty`).
SCHEMAT_PRODUKCJI_STARY = (
    "CREATE TABLE oferty ("
    "tab INTEGER NOT NULL, id INTEGER NOT NULL, "
    "tytul TEXT NOT NULL DEFAULT '', firma TEXT NOT NULL DEFAULT '', lokalizacja TEXT NOT NULL DEFAULT '', "
    "salary TEXT NOT NULL DEFAULT '', seniority TEXT NOT NULL DEFAULT '', employment_type TEXT NOT NULL DEFAULT '', "
    "posted TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', job_id TEXT NOT NULL DEFAULT '', "
    "opis TEXT NOT NULL DEFAULT '', applicants TEXT NOT NULL DEFAULT '', job_function TEXT NOT NULL DEFAULT '', "
    "industry TEXT NOT NULL DEFAULT '', triaz TEXT NOT NULL DEFAULT '', ocena_wstepna TEXT NOT NULL DEFAULT '', "
    "powod_odsiewu TEXT NOT NULL DEFAULT '', kanal TEXT NOT NULL DEFAULT '', kanal_url TEXT NOT NULL DEFAULT '', "
    "research_szkic TEXT NOT NULL DEFAULT '', work_mode TEXT NOT NULL DEFAULT '', pobrano TEXT NOT NULL DEFAULT '', "
    "stawka_od TEXT NOT NULL DEFAULT '', stawka_do TEXT NOT NULL DEFAULT '', status_aplikacji TEXT NOT NULL DEFAULT '', "
    "zrodlo TEXT NOT NULL DEFAULT '', status_zrodlo TEXT NOT NULL DEFAULT '', kryteria TEXT NOT NULL DEFAULT '', "
    "ocena_trybu TEXT NOT NULL DEFAULT '', PRIMARY KEY (tab, id))"
)


@cache
def _plik(nazwa: str):
    return json.loads((DANE / nazwa).read_text(encoding="utf-8"))


def _magazyn_pamiec():
    return Magazyn(pomoc.kon(magazyn="sqlite", sqlite={"plik": ":memory:"}))


@pytest.mark.skip(reason="wersja publiczna: brak 100 ofert z magazynu autora")
def test_100_ofert_zapis_i_odczyt_przez_rekord_ujednolicony_bez_roznic():
    wiersze = _plik("wiersze-100.json")
    oczekiwane = {o["oferta"]: o for o in _plik("oczekiwane-100.json")}
    mag = _magazyn_pamiec()

    for tab in (625, 624):
        mag.wstaw(tab, [w for w in wiersze if w["tab"] == tab], zachowaj_id=True)
        wpisy = []
        for w in wiersze:
            if w["tab"] != tab:
                continue
            o = oczekiwane[f"{tab}/{w['id']}"]
            wpisy.append({"id": w["id"], "Job Description": o["opis"], POLE_OFERTA_POLA: spakuj_pola(o)})
        assert mag.zapisz_odsiew(tab, wpisy) == 0

    odczytane = {}
    for tab in (625, 624):
        for w in mag.wiersze_odsiewu(tab):
            rek = rekord_ujednolicony(w)
            odczytane[rek["oferta"]] = rek

    wiersze_po_kluczu = {f"{w['tab']}/{w['id']}": w for w in wiersze}
    # Pola dopełnione danymi z listy ofert: jawne wartości wzorca, ustalone niezależnie od kodu (D-2026-12-16-09).
    z_listy = {(d["oferta"], d["pole"]): d["wartosc_produkcji"] for d in _plik("dopelnione-z-listy.json")["dopelnione"]}
    z_listy.update({(r["oferta"], r["pole"]): r["wartosc_produkcji"] for r in _plik("roznice-dozwolone.json")["roznice"]
                    if r["poziom_testu"] == "potok" and r["pole"] in ("rodzaj_umowy", "poziom", "branza")})
    # Zapisany rekord prototypu ma napis widełek bez okresu: zostaje jako kwoty z walutą (bez okresu i bez wymyślonego
    # górnego końca), a stawka miesięczna czujki stoi obok w `pensja_z_listy`.
    z_listy.update({("625/13352", "widelki_do"): "", ("625/13352", "okres_stawki"): "",
                    ("625/13356", "widelki_od"): 7959.76, ("625/13356", "widelki_do"): 8528.31,
                    ("625/13356", "okres_stawki"): "", ("625/13364", "widelki_od"): 100000,
                    ("625/13364", "widelki_do"): 130000, ("625/13364", "okres_stawki"): "",
                    ("625/13365", "okres_stawki"): ""})
    assert len(odczytane) == len(oczekiwane) == 100
    for klucz, o in oczekiwane.items():
        rek = odczytane[klucz]
        spodziewany = {**o, "pensja_z_listy": []}
        spodziewany.update({p: v for (k, p), v in z_listy.items() if k == klucz})
        assert tuple(rek) == POLA_REKORDU == (*o, "pensja_z_listy")
        assert rek == spodziewany, f"Różnica dla {klucz}"

    # Kolumny produkcyjne (tytul, firma, lokalizacja, posted) pozostały bez nadpisania przez ofertę etapu 1.
    for tab in (625, 624):
        for w in mag.wiersze_odsiewu(tab):
            orig = wiersze_po_kluczu[f"{tab}/{w['id']}"]
            assert w["Company"] == orig["firma"]
            assert w["Job Title"] == orig["tytul"]
            assert w["Location"] == orig["lokalizacja"]
            assert w["Posted"] == orig["posted"]


def test_zapis_i_odczyt_oferta_pola_w_pamieci_oraz_odmowa_dla_niepustego_statusu():
    mag = _magazyn_pamiec()
    mag.wstaw(
        625,
        [
            pomoc.oferta(tab=625, id=1, job_id="j1", url="https://x.test/1", zrodlo="czujka:pracuj", status=""),
            pomoc.oferta(
                tab=625,
                id=2,
                job_id="j2",
                url="https://x.test/2",
                zrodlo="czujka:pracuj",
                status="WYSŁANE 2026-12-01 (Acme)",
            ),
        ],
        zachowaj_id=True,
    )
    pola_json = json.dumps(
        {"tytul": "Lead PM", "firma": "Acme", "widelki_od": 20000, "wymagania_kluczowe": ["SQL"]},
        ensure_ascii=False,
    )
    assert mag.zapisz_odsiew(625, [{"id": 1, "Job Description": "Czysty opis", POLE_OFERTA_POLA: pola_json}]) == 0
    # Wiersz z niepustym statusem zostaje pominięty w całości.
    assert mag.zapisz_odsiew(625, [{"id": 2, POLE_OFERTA_POLA: pola_json}]) == 1

    (w1,) = mag.wiersze_odsiewu(625)
    assert isinstance(w1[POLE_OFERTA_POLA], str)
    assert w1[POLE_OFERTA_POLA] == pola_json
    rek = rekord_ujednolicony(w1)
    assert rek["oferta"] == "625/1"
    assert rek["zrodlo"] == "pracuj"
    assert rek["tytul"] == "Lead PM"
    assert rek["widelki_od"] == 20000
    assert rek["opis"] == "Czysty opis"
    assert rek["opis_znakow"] == len("Czysty opis")
    assert rek["wymagania_kluczowe"] == ["SQL"]
    assert rek["wymagania_mile"] == []
    assert rek["strona_firmy"] == ""

    # Kolejny zapis (np. dopisanie adresów / wymagań w kolejnej karcie) aktualizuje `oferta_pola` w nowym wierszu.
    assert mag.zapisz_odsiew(625, [{"id": 1, POLE_OFERTA_POLA: {"tytul": "Lead PM", "strona_firmy": "https://acme.test"}}]) == 0
    (w1_po,) = mag.wiersze_odsiewu(625)
    assert rekord_ujednolicony(w1_po)["strona_firmy"] == "https://acme.test"

    (w2,) = mag.wiersze_odsiewu(625, wyslane=True)
    assert w2[POLE_OFERTA_POLA] == ""


def test_odczyt_bazy_bez_kolumny_w_trybie_tylko_odczyt_nie_doklada_kolumny(tmp_path):
    plik = tmp_path / "stary.db"
    with sqlite3.connect(plik) as db:
        db.execute(SCHEMAT_PRODUKCJI_STARY)
        db.execute(
            "INSERT INTO oferty (tab, id, tytul, firma, lokalizacja, url, job_id, opis, zrodlo, "
            "work_mode, employment_type, seniority, industry, posted) "
            "VALUES (625, 10, 'PM', 'Firma', 'Warszawa', 'https://li.test/10', 'li10', "
            "'  <p>Opis &amp; oferta</p>  ', 'czujka:linkedin', 'Remote', 'Full-time', 'Senior', 'SaaS', '2026-12-10')"
        )
    mag_ro = Magazyn(pomoc.kon(magazyn="sqlite", sqlite={"plik": str(plik)}), tylko_odczyt=True)
    (w,) = mag_ro.wiersze_odsiewu(625)
    mag_ro.zamknij()

    kolumny = {r[1] for r in sqlite3.connect(plik).execute("PRAGMA table_info(oferty)")}
    assert "oferta_pola" not in kolumny
    assert POLE_OFERTA_POLA not in w

    rek = rekord_ujednolicony(w)
    assert tuple(rek) == POLA_REKORDU
    assert rek["oferta"] == "625/10"
    assert rek["zrodlo"] == "linkedin"
    assert rek["metoda_pobrania"] == METODA_STARY
    assert rek["rodzaj_umowy"] == "Full-time"
    assert rek["poziom"] == "Senior"
    assert rek["branza"] == "SaaS"
    assert rek["tryb_z_portalu"] == "Remote"
    assert rek["opis"] == "  <p>Opis &amp; oferta</p>  "
    assert rek["opis_znakow"] == len(rek["opis"])
    assert rek["wymagania_kluczowe"] == []
    assert rek["wymagania_mile"] == []


def test_migracja_schematu_produkcji_oznacza_istniejace_stary_a_nowe_puste_i_zapis_odsiewu_nie_zmienia_znacznika(
    tmp_path,
):
    plik = tmp_path / "prod-kopia.db"
    with sqlite3.connect(plik) as db:
        db.execute(SCHEMAT_PRODUKCJI_STARY)
        oferty_fts.przygotuj(db)
        db.execute(
            "INSERT INTO oferty (tab, id, tytul, firma, lokalizacja, salary, seniority, employment_type, "
            "posted, url, job_id, opis, industry, work_mode, zrodlo, status_aplikacji) VALUES "
            "(625, 1, 'Growth Lead', 'Beta', 'Polska', '', 'Mid-Senior', 'Full-time', '2026-12-09', "
            "'https://li.test/1', 'li1', 'Opis LI', 'Software', 'Remote', 'czujka:linkedin', ''),"
            "(625, 2, 'PM', 'Gamma', 'Kraków', '15000 PLN', '', '', '2026-12-08', "
            "'https://pracuj.test/2', 'p2', 'Opis Pracuj', '', 'Zdalna', 'czujka:pracuj', '')"
        )

    kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(plik)})
    mag = Magazyn(kon)
    # Pierwsze otwarcie do zapisu dokłada kolumnę i ustawia `stary` istniejącym; nowa oferta dostaje pustą kolumnę.
    assert mag.dodaj_oferty([pomoc.oferta(job_id="nowa-3", url="https://x.test/3", firma="Nowa")]) == 1

    surowe = {
        r[0]: (r[1], r[2], r[3])
        for r in sqlite3.connect(plik).execute(
            "SELECT id, oferta_pola, opis, status_aplikacji FROM oferty ORDER BY id"
        )
    }
    assert surowe[1] == (ZNACZNIK_STARY, "Opis LI", "")
    assert surowe[2] == (ZNACZNIK_STARY, "Opis Pracuj", "")
    assert surowe[3][0] == ""

    wiersze = {w["id"]: w for w in mag.wiersze_odsiewu(625)}
    rek_li = rekord_ujednolicony(wiersze[1])
    assert rek_li["metoda_pobrania"] == METODA_STARY
    assert (rek_li["rodzaj_umowy"], rek_li["poziom"], rek_li["branza"], rek_li["tryb_z_portalu"]) == (
        "Full-time",
        "Mid-Senior",
        "Software",
        "Remote",
    )
    assert rek_li["opis"] == "Opis LI"
    assert rek_li["data_publikacji"] == "2026-12-09"

    rek_pr = rekord_ujednolicony(wiersze[2])
    assert rek_pr["metoda_pobrania"] == METODA_STARY
    assert (rek_pr["widelki_od"], rek_pr["waluta"], rek_pr["tryb_z_portalu"], rek_pr["data_publikacji"]) == (
        15000,
        "PLN",
        "Zdalna",
        "2026-12-08",
    )
    assert rek_pr["opis"] == "Opis Pracuj"

    # Zapis odsiewu (zarówno samego triażu, jak i próba wpisania `Oferta pola`) nie zmienia znacznika `stary`.
    assert mag.zapisz_odsiew(625, [{"id": 1, "Triaż": "KANDYDAT"}]) == 0
    assert mag.zapisz_odsiew(625, [{"id": 2, "Triaż": "ODRZUC", POLE_OFERTA_POLA: '{"tytul": "Nadpis"}'}]) == 0
    mag.zamknij()

    po = {
        r[0]: (r[1], r[2])
        for r in sqlite3.connect(plik).execute("SELECT id, oferta_pola, triaz FROM oferty ORDER BY id")
    }
    assert po[1] == (ZNACZNIK_STARY, "KANDYDAT")
    assert po[2] == (ZNACZNIK_STARY, "ODRZUC")


def test_nowa_baza_od_zera_nie_ustawia_znacznika_stary(tmp_path):
    plik = tmp_path / "nowa.db"
    mag = Magazyn(pomoc.kon(magazyn="sqlite", sqlite={"plik": str(plik)}))
    mag.dodaj_oferty([pomoc.oferta(job_id="a1", url="https://x.test/a1")])
    mag.zamknij()

    (val,) = sqlite3.connect(plik).execute("SELECT oferta_pola FROM oferty").fetchone()
    assert val == ""


def test_surowe_z_kolumn_dla_linkedin_i_pozostalych():
    li = {
        "zrodlo": "czujka:linkedin",
        "Job Description": "Opis LI",
        "Work Mode": "Remote",
        "Employment Type": "Contract",
        "Seniority Level": "Director",
        "Industry type": "IT",
    }
    assert surowe_z_kolumn(li) == {
        "linkedin": {
            "opis": "Opis LI",
            "work_mode": "Remote",
            "typ_zatrudnienia": "Contract",
            "seniority": "Director",
            "branza": "IT",
        }
    }
    li_bez_zrodla = {k: v for k, v in li.items() if k != "zrodlo"} | {
        "Job URL": "https://www.linkedin.com/jobs/view/123456"
    }
    assert surowe_z_kolumn(li_bez_zrodla) == surowe_z_kolumn(li)
    inny = {
        "zrodlo": "czujka:justjoin",
        "tytul": "Dev",
        "firma": "Co",
        "lokalizacja": "PL",
        "opis": "Opis JJ",
        "work_mode": "Zdalna",
        "salary": "20k",
        "posted": "2026-12-11",
    }
    assert surowe_z_kolumn(inny) == {
        "baza": {
            "opis": "Opis JJ",
            "tytul": "Dev",
            "firma": "Co",
            "lokalizacja": "PL",
            "work_mode": "Zdalna",
            "salary": "20k",
            "posted": "2026-12-11",
        }
    }


def test_baserow_i_pola_wszystkie_bez_oferta_pola_a_kolumny_odsiewu_z_nowym_polem():
    baserow_tekst = (pomoc.KORZEN / "automat" / "magazyn_baserow.py").read_text(encoding="utf-8")
    assert "oferta_pola" not in baserow_tekst
    for slownik in (POLA_WSZYSTKIE, POLA_CZUJKI, POLA_INNE, POLA_ODSIEWU):
        assert "oferta_pola" not in slownik
        assert POLE_OFERTA_POLA not in slownik.values()
    assert POLE_OFERTA_POLA in KOLUMNY_ODSIEWU
    assert len(POLA_OFERTA_JSON) == 24
    assert len(POLA_REKORDU) == 30

    baserow = Magazyn(pomoc.kon(magazyn="baserow"))
    with pytest.raises(OdmowaZapisu, match=POLE_OFERTA_POLA):
        baserow.zapisz_odsiew(625, [{"id": 1, POLE_OFERTA_POLA: "{}"}])

    mag = _magazyn_pamiec()
    mag.tylko_odczyt = True
    with pytest.raises(OdmowaZapisu):
        mag.zapisz_odsiew(625, [{"id": 1, POLE_OFERTA_POLA: "{}"}])


def test_baserow_pomija_kolumne_odsiewu_skryptem_a_zapisuje_reszte_wpisu(monkeypatch):
    """Rodzaj magazynu rozstrzyga sam magazyn, nie globalna konfiguracja odsiewu (bieg bez `magazyn` w KON)."""
    baserow = Magazyn(pomoc.kon(magazyn="baserow"))
    przekazane = []
    monkeypatch.setattr(type(baserow), "_zapisz_odsiew", lambda self, tab, wpisy: przekazane.extend(wpisy) or 0)
    wpis = {"id": 1, "Triaż": "KANDYDAT", "odsiew_skryptem": '{"status": "w grze"}'}
    assert baserow.zapisz_odsiew(625, [wpis]) == 0
    assert przekazane == [{"id": 1, "Triaż": "KANDYDAT"}]

    mag = _magazyn_pamiec()
    mag.wstaw(625, [{"id": 1, "url": "https://example.org/1", "job_id": "t1"}], zachowaj_id=True)
    mag.zapisz_odsiew(625, [dict(wpis)])
    assert mag.wiersz(625, 1)["odsiew_skryptem"] == '{"status": "w grze"}'
