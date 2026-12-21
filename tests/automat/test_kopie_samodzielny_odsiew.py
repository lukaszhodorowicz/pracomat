"""Kolejny samodzielny odsiew, gdy pierwsza kopia ma już procent: adres z ważnego wyniku, procent dopiero w kroku oceny.

Dane zmyślone, atrapy modeli w procesie testu (bez sieci i podprocesów).
"""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest
from test_kopie_ogloszen import (
    OPIS_BAZOWY,
    _atrapy_cyklu,
    _oferta_baza,
    _uruchom_cykl_faza1,
    _ustaw_oferta_pola,
    _wiersze_db,
    _zbuduj_srodowisko,
)

from automat.magazyn_sqlite import MagazynSqlite
from odsiew import kanal_uruchom, koszty, przebieg, raport, uruchom as odsiew_uruchom
from odsiew.model_pol import klient

NIE_ZNALEZIONO = {"zyje": True, "ats": "", "kanal_url": "", "geo": "OK_PL", "dowody": [], "uwagi": ""}
ADRES_1 = "https://boards.greenhouse.io/syn/jobs/1"
ADRES_NOWY = "https://jobs.example.test/nowy"
MODEL = "nuextract-test"


def _zmien(oferty_db, kolumna, wartosc):
    db = sqlite3.connect(str(oferty_db))
    try:
        db.execute(f'UPDATE oferty SET "{kolumna}" = ? WHERE tab = 625 AND id = 1', (wartosc,))
        db.commit()
    finally:
        db.close()


def _dodaj_kopie(s, nr, miasto, opis=OPIS_BAZOWY):
    o = _oferta_baza(nr, lokalizacja=miasto, opis=opis)
    mag = MagazynSqlite(s.kon)
    mag.wstaw(625, [o], zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(s.oferty_db, [o])


def _nowa_wersja_koszykow(s):
    plik = s.kat / "dane" / "koszyki" / "koszyki.json"
    plik.write_text(plik.read_text(encoding="utf-8").replace("v1-kopie", "v2-kopie"), encoding="utf-8")


@pytest.fixture
def srodowisko(tmp_path, monkeypatch):
    """Pierwsza kopia policzona pełnym cyklem i samodzielny odsiew na atrapach liczących wywołania."""
    raporty, wywolania = [], {"model": 0, "kanal": 0}
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    monkeypatch.setattr(raport, "powiadom", lambda *a, **kw: None)
    monkeypatch.setattr(raport, "wyslij_alarm_ai", lambda *a, **kw: None)
    monkeypatch.setattr(raport, "zapisz_raport", raporty.append)
    monkeypatch.setattr("automat.logowanie_chatgpt.wylogowany", lambda _d: False)

    def zapytaj(_prompt, sciezka=None):
        wywolania["model"] += 1
        tresc = json.dumps({
            "work_mode": "zdalna", "work_mode_quote": "Praca w trybie zdalnym", "candidate_allowed_countries": ["PL"],
            "contract_type": ["B2B"], "salary": [], "obszar_roli": "wdrażanie AI i agenci AI",
        }, ensure_ascii=False)
        return {"content": tresc, "completion_probabilities": [], "timings": {}, "model": MODEL}

    def zwiad(o):
        wywolania["kanal"] += 1
        return {"id": o["id"], "zyje": True, "ats": "Ashby", "kanal_url": ADRES_NOWY, "geo": "OK_PL", "dowody": [], "uwagi": ""}

    monkeypatch.setattr(klient, "parametry_serwera", lambda _mp: (MODEL, 16384))
    monkeypatch.setattr(klient, "rozgrzej", lambda p, sciezka=None: {"content": "{", "timings": {}, "model": MODEL})
    monkeypatch.setattr(klient, "zapytaj", zapytaj)
    monkeypatch.setattr(przebieg, "kanal_recon", zwiad)

    def przygotuj(odp_kanal=None, opis=OPIS_BAZOWY):
        o1 = _oferta_baza(1, opis=opis)
        kat, kon, automat_toml, odsiew_toml, oferty_db, stan_db = _zbuduj_srodowisko(tmp_path, [o1])
        _ustaw_oferta_pola(oferty_db, [o1])
        _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik={}, odp_kanal=odp_kanal))
        assert _wiersze_db(oferty_db)[1]["ocena_wstepna"].startswith("100%")
        return SimpleNamespace(
            kat=kat, kon=kon, automat_toml=automat_toml, oferty_db=oferty_db, stan_db=stan_db,
            wywolania=wywolania, raporty=raporty,
            odsiew=lambda *arg: odsiew_uruchom.main(
                ["--config", str(odsiew_toml), "--config-automatu", str(automat_toml), *arg]
            ),
        )

    return przygotuj


@pytest.mark.parametrize(
    ("przypadek", "kanal", "url", "szukania"),
    [
        ("adres", "Greenhouse", ADRES_1, 0),
        ("nie_znaleziono", "nie znaleziono", "", 0),
        ("dozwolony_status", "Greenhouse", ADRES_1, 0),
        ("opis_ze_znacznikami_html", "Greenhouse", ADRES_1, 0),
        ("nieaktualna_sygnatura", "Ashby", ADRES_NOWY, 1),
        ("brak_kanalu", "Ashby", ADRES_NOWY, 1),
        ("awaria_zwiadu", "Ashby", ADRES_NOWY, 1),
        ("dawny_dopisek_dubla", "Ashby", ADRES_NOWY, 1),
    ],
)
def test_kanal_kopii_ocenionego_wzorca_jest_pelny_i_sprawdzony(srodowisko, przypadek, kanal, url, szukania):
    """Ważny wynik szukania przechodzi w całości, inny jest liczony od nowa; procentu odsiew nie przepisuje."""
    opis = f"<p>{OPIS_BAZOWY}</p>" if przypadek == "opis_ze_znacznikami_html" else OPIS_BAZOWY
    s = srodowisko(NIE_ZNALEZIONO if przypadek == "nie_znaleziono" else None, opis)
    if przypadek == "dozwolony_status":
        _zmien(s.oferty_db, "status_aplikacji", "ODRZUCONE 2026-12-16 (decyzja właściciela)")
    elif przypadek == "nieaktualna_sygnatura":
        zapis = json.loads(_wiersze_db(s.oferty_db)[1]["odsiew_skryptem"])
        zapis["kanal"]["sygnatura"] = "inna"
        _zmien(s.oferty_db, "odsiew_skryptem", json.dumps(zapis, ensure_ascii=False))
    elif przypadek in ("brak_kanalu", "awaria_zwiadu", "dawny_dopisek_dubla"):
        _zmien(s.oferty_db, "kanal", {
            "brak_kanalu": "", "awaria_zwiadu": "zwiad padł — sprawdź w sesji",
            "dawny_dopisek_dubla": "dubel wiersza 625/9",
        }[przypadek])
    _dodaj_kopie(s, 2, "Kraków, Polska", opis)

    assert s.odsiew() == 0
    w2 = _wiersze_db(s.oferty_db)[2]
    assert (w2["kanal"], w2["kanal_url"]) == (kanal, url)
    assert s.wywolania == {"model": 0, "kanal": szukania}
    assert w2["triaz"] == "KANDYDAT"
    assert not w2["ocena_wstepna"] and not w2["Dopasowanie wymogów"]
    zapis = json.loads(w2["odsiew_skryptem"])
    assert zapis["model"]["skopiowano_z"] == "625/1"
    assert zapis["kanal"].get("skopiowano_z") == (None if szukania else "625/1")
    assert w2["powod_odsiewu"].count("Wynik wzięty z tego samego ogłoszenia: 625/1") == 1
    db = sqlite3.connect(str(s.stan_db))
    try:
        historia = db.execute("SELECT powod FROM decyzje WHERE tab = 625 AND wiersz = 2 AND akcja = 'wynik-kopii'").fetchall()
    finally:
        db.close()
    assert historia == [("Wynik wzięty z tego samego ogłoszenia: 625/1",)]
    assert "Odczyt pól: wzięło gotowy wynik: 1 (" in s.raporty[-1]
    assert ("Szukanie adresu: wzięło gotowy wynik: 1 (" in s.raporty[-1]) == (not szukania)


@pytest.mark.parametrize(
    ("przypadek", "oceny"),
    [("bez_zmian", 0), ("nowa_wersja_koszykow", 1), ("brak_dopasowania", 1)],
)
def test_procent_kopii_bierze_dopiero_krok_oceny_po_sprawdzeniu_zaleznosci(srodowisko, przypadek, oceny):
    """Po samodzielnym odsiewie procent wchodzi z kopii tylko przy ważnym dopasowaniu, inaczej liczy się od nowa."""
    s = srodowisko()
    if przypadek == "nowa_wersja_koszykow":
        _nowa_wersja_koszykow(s)
    elif przypadek == "brak_dopasowania":
        _zmien(s.oferty_db, "Dopasowanie wymogów", "")
        _zmien(s.oferty_db, "status_aplikacji", "POMINIĘTE 2026-12-16 (ręcznie)")
    _dodaj_kopie(s, 2, "Kraków, Polska")
    assert s.odsiew() == 0
    assert not _wiersze_db(s.oferty_db)[2]["ocena_wstepna"]

    licznik: dict[str, int] = {}
    _uruchom_cykl_faza1(s.automat_toml, _atrapy_cyklu(licznik=licznik))
    assert (licznik.get("model", 0), licznik.get("kanal", 0), licznik.get("wymogi", 0)) == (0, 0, 0)
    assert licznik.get("ocena", 0) == oceny
    dopasowanie = json.loads(_wiersze_db(s.oferty_db)[2]["Dopasowanie wymogów"])
    assert dopasowanie["procent"] == 100
    assert dopasowanie.get("skopiowano_z") == (None if oceny else "625/1")


def test_dawny_dopisek_dubla_w_kanale_nie_blokuje_szukania_adresu():
    """Oferta, której dawny odsiew wpisał „dubel wiersza …” bez adresu, wraca do kroku szukania adresu."""
    w = {"Triaż": "KANDYDAT", "odsiew_skryptem": json.dumps({"status": "w grze"})}
    assert kanal_uruchom.wymaga_kanalu({**w, "Kanał": "dubel wiersza 625/9"})
    assert not kanal_uruchom.wymaga_kanalu({**w, "Kanał": "dubel wiersza 625/9", "Status aplikacji": "WYSŁANE"})
    for wynik in ("Greenhouse", "nie znaleziono", "zwiad padł — sprawdź w sesji"):
        assert not kanal_uruchom.wymaga_kanalu({**w, "Kanał": wynik})
