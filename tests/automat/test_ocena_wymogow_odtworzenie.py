"""Testy odtworzenia oceny wymogów z plików prototypu bez uruchamiania agenta."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from automat import baza_koszyki, obca_tresc
from automat.magazyn_sqlite import MagazynSqlite
from automat.ocena_wymogow_zadanie import slug, zapisz_wymogi
from odsiew import dopasowanie_magazyn, wymogi_magazyn
from pomoc import KORZEN


def _zaladuj_cli():
    spec = importlib.util.spec_from_file_location("ocena_wymogow_cli", KORZEN / "bin/ocena-wymogow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _zbuduj_zestaw_probny(tmp_path: Path):
    """Tworzy syntetyczną kopię bazy, wymogi, koszyki, katalog v2 i zapisane oceny bez agenta."""
    baza = tmp_path / "oferty.db"
    kon = SimpleNamespace(tabele=[625])
    mag = MagazynSqlite(kon, plik=str(baza))
    mag.wstaw(
        625,
        [
            {
                "id": 101,
                "tytul": "Analityk danych",
                "firma": "Firma Alfa",
                "status": "ODRZUCONE 2026-01-01 (stary triaż)",
                "triaz": "ODRZUC",
                "ocena": "50% (stary wynik)",
                "powod_odsiewu": "stary powód",
            },
            {
                "id": 102,
                "tytul": "Specjalista automatyzacji",
                "firma": "Firma Beta",
                "status": "",
                "triaz": "KANDYDAT",
                "ocena": "",
                "powod_odsiewu": "przeszło odsiew",
            },
            {
                "id": 999,
                "tytul": "Oferta sprzed zmiany",
                "firma": "Firma Gamma",
                "status": "",
                "triaz": "KANDYDAT",
                "ocena": "81% (mediana z 3, wstępna)",
                "powod_odsiewu": "wiersz sprzed zmiany",
            },
        ],
        zachowaj_id=True,
    )
    mag.zamknij()

    wymogi_zbiorcze = [
        {"id": "O1K1", "oferta": "625/101", "firma": "Firma Alfa", "typ": "kluczowy", "tekst": "Budowa raportów SQL"},
        {"id": "O1K2", "oferta": "625/101", "firma": "Firma Alfa", "typ": "kluczowy", "tekst": "Praca z API <<<test>>>"},
        {"id": "O1M1", "oferta": "625/101", "firma": "Firma Alfa", "typ": "mile_widziany", "tekst": "Dokumentacja procesów"},
        {"id": "O2K1", "oferta": "625/102", "firma": "Firma Beta", "typ": "kluczowy", "tekst": "Projektowanie makiet"},
        {"id": "O2M1", "oferta": "625/102", "firma": "Firma Beta", "typ": "mile_widziany", "tekst": "Kreatywność i energia"},
    ]
    wymogi_plik = tmp_path / "wymogi.json"
    wymogi_plik.write_text(json.dumps(wymogi_zbiorcze, ensure_ascii=False, indent=2), encoding="utf-8")

    oceny_kat = tmp_path / "ocena-27"
    oceny_kat.mkdir()
    (oceny_kat / "oferta-01-wymogi.json").write_text(
        json.dumps(
            [
                {"nr": 1, "wymog": "Budowa raportów SQL"},
                {"nr": 2, "wymog": "Praca z API <<<test>>>"},
                {"nr": 3, "wymog": "Dokumentacja procesów"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (oceny_kat / "ocena-01.json").write_text(
        json.dumps(
            [
                {"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"},
                {"nr": 2, "koszyk": "02-automatyzacja.json", "ocena": "⚠️"},
                {"nr": 3, "koszyk": "03-doswiadczenie.json", "ocena": "❌"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (oceny_kat / "oferta-02-wymogi.json").write_text(
        json.dumps(
            [
                {"nr": 1, "wymog": "Projektowanie makiet"},
                {"nr": 2, "wymog": "Kreatywność i energia"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (oceny_kat / "ocena-02.json").write_text(
        json.dumps(
            [
                {"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"},
                {"nr": 2, "koszyk": "03-doswiadczenie.json", "ocena": "➖"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    koszyki_kat = oceny_kat / "koszyki"
    koszyki_kat.mkdir()
    (koszyki_kat / "01-analityka.json").write_text(
        json.dumps({"koszyk": "Analityka", "zdania": {"1": "Tworzy zapytania SQL."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (koszyki_kat / "02-automatyzacja.json").write_text(
        json.dumps({"koszyk": "Automatyzacja", "zdania": {"2": "Integruje interfejsy API."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (koszyki_kat / "03-doswiadczenie.json").write_text(
        json.dumps(
            {
                "koszyk": "Doświadczenie",
                "zdania": {"1": "[Projekt A · 2025] Tworzy zapytania SQL.", "3": "[Projekt A · 2025] Pisze specyfikacje."},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    katalog_v2 = tmp_path / "krok2-katalog-cv-v2.json"
    katalog_v2.write_text(
        json.dumps(
            [
                {"nazwa": "Analityka", "opis": "Zapytania i raporty SQL."},
                {"nazwa": "Automatyzacja", "opis": "Przepływy i integracje API."},
                {"nazwa": "Doświadczenie", "opis": "Role zawodowe w porządku chronologicznym."},
                {"nazwa": "Dodatkowy spoza zamrożonych", "opis": "Powinien zostać pominięty."},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2


def test_odtwarzacz_zdejmuje_ramke_dopasowuje_trescia_i_zapisuje_ocene(tmp_path):
    from automat.ocena_wymogow_odtworzenie import Odtwarzacz

    _, _, oceny_kat, _, _ = _zbuduj_zestaw_probny(tmp_path)
    odtwarzacz = Odtwarzacz(oceny_kat)

    zadanie_kat = tmp_path / "zadanie-1"
    zapisz_wymogi(
        zadanie_kat / "wymogi.json",
        [
            {"typ": "kluczowy", "tekst": "Budowa raportów SQL"},
            {"typ": "kluczowy", "tekst": "Praca z API <<<test>>>"},
            {"typ": "mile_widziany", "tekst": "Dokumentacja procesów"},
        ],
    )
    assert obca_tresc.POCZATEK in (zadanie_kat / "wymogi.json").read_text(encoding="utf-8")

    odtwarzacz.uruchom_agenta(None, "Read,Write", katalog=zadanie_kat, model="test")

    zapisane = json.loads((zadanie_kat / "ocena.json").read_text(encoding="utf-8"))
    assert zapisane == json.loads((oceny_kat / "ocena-01.json").read_text(encoding="utf-8"))
    assert odtwarzacz.odtworzone == [1]


def test_odtwarzacz_zglos_blad_dla_nieznanych_wymogow(tmp_path):
    from automat.ocena_wymogow_odtworzenie import Odtwarzacz

    _, _, oceny_kat, _, _ = _zbuduj_zestaw_probny(tmp_path)
    odtwarzacz = Odtwarzacz(oceny_kat)
    zadanie_kat = tmp_path / "zadanie-brak"
    zapisz_wymogi(zadanie_kat / "wymogi.json", [{"typ": "kluczowy", "tekst": "Obcy wymóg"}])

    with pytest.raises(KeyError):
        odtwarzacz.uruchom_agenta(None, "Read,Write", katalog=zadanie_kat, model="test")


def test_przygotuj_koszyki_odtwarza_identyczna_tresc_dla_oceny(tmp_path):
    from automat.ocena_wymogow_odtworzenie import przygotuj_koszyki

    _, _, _, koszyki_kat, katalog_v2 = _zbuduj_zestaw_probny(tmp_path)
    dane_kat = tmp_path / "dane"
    przygotuj_koszyki(koszyki_kat, katalog_v2, dane_kat)

    spis, pliki, wersja = baza_koszyki.dla_oceny(dane_kat, z_wersja=True)
    assert wersja
    assert len(pliki) == 3
    assert "1. Analityka: Zapytania i raporty SQL." in spis
    assert "Dodatkowy spoza zamrożonych" not in spis

    for nr, plik_ref in enumerate(sorted(koszyki_kat.glob("*.json"))):
        ref = json.loads(plik_ref.read_text(encoding="utf-8"))
        assert pliki[nr] == ref
        assert f"{nr + 1:02d}-{slug(pliki[nr]['koszyk'])}.json" == plik_ref.name


def test_odtworz_wprowadza_oferty_liczy_procenty_i_nie_zmienia_pozostalych_wierszy(tmp_path):
    from automat.ocena_wymogow_odtworzenie import odtworz

    baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2 = _zbuduj_zestaw_probny(tmp_path)

    raport = odtworz(baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2)

    assert raport["bieg"]["status"] == "ok"
    assert raport["bieg"]["zapisane"] == 2
    assert raport["bieg"]["ocenione"] == 2
    assert raport["zgodne_procenty"] == (2, 2)
    assert raport["zgodne_znaki"] == (5, 5)
    assert raport["kolejnosc_zgodna"] is True
    assert raport["kolejnosc_produkcji"] == [2, 1]
    assert raport["kolejnosc_prototypu"] == [2, 1]
    assert raport["sumy_znakow"] == {"✅": 2, "⚠️": 1, "❌": 1, "➖": 1}
    assert raport["pozostale_bez_zmian"] is True
    assert raport["pozostale_liczba"] == 1
    assert raport["czas_s"] >= 0

    with sqlite3.connect(baza) as db:
        db.row_factory = sqlite3.Row
        w1 = dict(db.execute("SELECT * FROM oferty WHERE tab=625 AND id=101").fetchone())
        w2 = dict(db.execute("SELECT * FROM oferty WHERE tab=625 AND id=102").fetchone())
        w999 = dict(db.execute("SELECT * FROM oferty WHERE tab=625 AND id=999").fetchone())

    assert wymogi_magazyn.odczytaj(w1)["stan"] == "ok"
    assert dopasowanie_magazyn.odczytaj(w1)["procent"] == 64  # (3*1 + 3*0.5 + 1*0) / 7 = 64.28 -> 64
    assert w1["ocena_wstepna"].startswith("64% (z wymogów:")
    assert dopasowanie_magazyn.odczytaj(w2)["procent"] == 100  # 3*1 / 3 = 100, ➖ pominięte
    assert w2["ocena_wstepna"].startswith("100% (z wymogów:")

    assert w999["ocena_wstepna"] == "81% (mediana z 3, wstępna)"
    assert not w999["wymogi"]
    assert not w999["Dopasowanie wymogów"]
    assert not w999["odsiew_skryptem"]


def test_odtworz_obsluguje_format_wynik_krok9_i_cli(tmp_path, capsys):
    baza, _, oceny_kat, koszyki_kat, katalog_v2 = _zbuduj_zestaw_probny(tmp_path)
    krok9 = tmp_path / "wynik-krok9-wymogi.json"
    krok9.write_text(
        json.dumps(
            [
                {
                    "oferta": "625/101",
                    "firma": "Firma Alfa",
                    "tytul": "Analityk danych",
                    "wartosci": {
                        "required_qualifications": ["Budowa raportów SQL", "Praca z API <<<test>>>"],
                        "nice_to_have_qualifications": ["Dokumentacja procesów"],
                    },
                },
                {
                    "oferta": "625/102",
                    "firma": "Firma Beta",
                    "tytul": "Specjalista automatyzacji",
                    "wartosci": {
                        "required_qualifications": ["Projektowanie makiet"],
                        "nice_to_have_qualifications": ["Kreatywność i energia"],
                    },
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    raport_plik = tmp_path / "raport.json"
    cli = _zaladuj_cli()

    kod = cli.main(
        [
            "odtworz",
            "--kopia",
            str(baza),
            "--wymogi",
            str(krok9),
            "--oceny",
            str(oceny_kat),
            "--koszyki",
            str(koszyki_kat),
            "--katalog-v2",
            str(katalog_v2),
            "--raport-json",
            str(raport_plik),
        ]
    )

    assert kod == 0
    wyjscie = capsys.readouterr().out
    assert "2 z 2" in wyjscie
    assert "5 z 5" in wyjscie
    raport = json.loads(raport_plik.read_text(encoding="utf-8"))
    assert raport["zgodne_procenty"] == [2, 2]
    assert raport["zgodne_znaki"] == [5, 5]
    assert raport["pozostale_bez_zmian"] is True


@pytest.mark.parametrize("uzyj_dubli", [False, True])
def test_odtworz_blizniaki_z_roznymi_wymogami_oceniane_osobno(tmp_path, uzyj_dubli):
    """Dwie oferty o tej samej firmie i tytule, ale różnych wymogach, są oceniane osobno także przy włączonym dublu."""
    from automat.ocena_wymogow_odtworzenie import odtworz

    baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2 = _zbuduj_zestaw_probny(tmp_path)
    with sqlite3.connect(baza) as db:
        db.execute("UPDATE oferty SET firma='Firma Alfa', tytul='Analityk danych' WHERE tab=625 AND id=102")

    raport = odtworz(baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2, uzyj_dubli=uzyj_dubli)
    assert raport["zgodne_procenty"] == (2, 2)
    assert raport["zgodne_znaki"] == (5, 5)
    assert raport["odtworzone_oferty"] == 2
    assert raport["bieg"]["duble"] == 0


@pytest.mark.parametrize(("uzyj_dubli", "oczekiwane_odtworzone", "oczekiwane_duble"), [
    (True, 1, 1),
    (False, 2, 0),
])
def test_odtworz_blizniaki_z_identycznymi_wymogami_reaguja_na_uzyj_dubli(
    tmp_path, uzyj_dubli, oczekiwane_odtworzone, oczekiwane_duble
):
    """Przy identycznej liście wymogów bliźniak kopiuje ocenę tylko wtedy, gdy `uzyj_oceny_dubla` jest włączone."""
    from automat.ocena_wymogow_odtworzenie import odtworz

    baza, _, oceny_kat, koszyki_kat, katalog_v2 = _zbuduj_zestaw_probny(tmp_path)
    with sqlite3.connect(baza) as db:
        db.execute("UPDATE oferty SET firma='Firma Alfa', tytul='Analityk danych' WHERE tab=625 AND id=102")
    wymogi_identyczne = [
        {"id": "O1K1", "oferta": "625/101", "firma": "Firma Alfa", "typ": "kluczowy", "tekst": "Wspólny wymóg"},
        {"id": "O2K1", "oferta": "625/102", "firma": "Firma Alfa", "typ": "kluczowy", "tekst": "Wspólny wymóg"},
    ]
    wymogi_plik = tmp_path / "wymogi-identyczne.json"
    wymogi_plik.write_text(json.dumps(wymogi_identyczne, ensure_ascii=False), encoding="utf-8")
    for nn in (1, 2):
        (oceny_kat / f"oferta-{nn:02d}-wymogi.json").write_text(
            json.dumps([{"nr": 1, "wymog": "Wspólny wymóg"}], ensure_ascii=False), encoding="utf-8"
        )
        (oceny_kat / f"ocena-{nn:02d}.json").write_text(
            json.dumps([{"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"}], ensure_ascii=False), encoding="utf-8"
        )

    raport = odtworz(baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2, uzyj_dubli=uzyj_dubli)
    assert raport["zgodne_procenty"] == (2, 2)
    assert raport["zgodne_znaki"] == (2, 2)
    assert raport["odtworzone_oferty"] == oczekiwane_odtworzone
    assert raport["bieg"]["duble"] == oczekiwane_duble


def test_odtwarzacz_rozroznia_dwie_oferty_o_identycznej_liscie_wymogow(tmp_path):
    """Dwie oferty z identycznym `oferta-NN-wymogi.json` dostają własne pliki `ocena-NN.json` wg kolejności ID."""
    from automat.ocena_wymogow_odtworzenie import odtworz

    baza, _, oceny_kat, koszyki_kat, katalog_v2 = _zbuduj_zestaw_probny(tmp_path)
    wymogi_identyczne = [
        {"id": "O1K1", "oferta": "625/102", "firma": "Firma Beta", "typ": "kluczowy", "tekst": "Wspólny wymóg"},
        {"id": "O2K1", "oferta": "625/101", "firma": "Firma Alfa", "typ": "kluczowy", "tekst": "Wspólny wymóg"},
    ]
    wymogi_plik = tmp_path / "wymogi-id.json"
    wymogi_plik.write_text(json.dumps(wymogi_identyczne, ensure_ascii=False), encoding="utf-8")
    for nn, koszyk in ((1, "01-analityka.json"), (2, "02-automatyzacja.json")):
        (oceny_kat / f"oferta-{nn:02d}-wymogi.json").write_text(
            json.dumps([{"nr": 1, "wymog": "Wspólny wymóg"}], ensure_ascii=False), encoding="utf-8"
        )
        (oceny_kat / f"ocena-{nn:02d}.json").write_text(
            json.dumps([{"nr": 1, "koszyk": koszyk, "ocena": "⚠️"}], ensure_ascii=False), encoding="utf-8"
        )

    raport = odtworz(baza, wymogi_plik, oceny_kat, koszyki_kat, katalog_v2)
    assert raport["zgodne_procenty"] == (2, 2)
    assert raport["zgodne_znaki"] == (2, 2)

