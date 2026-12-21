"""Testy audytu wspólnego formatu oferty (`odsiew/audyt_formatu.py`), polecenia w `bin/` i kroku cyklu w Dzienniku."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import types
from pathlib import Path

import pytest

import pomoc  # noqa: F401
from automat import cykl, cykl_audyt_formatu, dziennik, dziennik_slowa, strona_dziennik, strona_dziennik_historia
from automat import stan as st
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew import audyt_formatu

KORZEN = Path(__file__).resolve().parents[2]


def _baza(tmp_path: Path, wiersze: list[dict]) -> Path:
    plik = tmp_path / "oferty.db"
    kon = types.SimpleNamespace(
        tabele=[625, 624],
        dane={"magazyn": "sqlite", "auto_odrzut_powody": [], "sqlite": {"plik": str(plik), "tabele": [625, 624]}},
    )
    mag = MagazynSqlite(kon)
    with mag._db(utworz=True) as db:
        for w in wiersze:
            db.execute(
                f"INSERT INTO oferty ({', '.join(w)}) VALUES ({', '.join('?' * len(w))})",
                tuple(w.values()),
            )
    mag.zamknij()
    return plik


def _skrypt_cli():
    spec = importlib.util.spec_from_file_location("audyt_formatu_ofert", KORZEN / "bin" / "audyt-formatu-ofert.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_audyt_liczy_podane_i_zgubione_oraz_ostrzezenia_dla_wlaczonych_kryteriow(tmp_path, monkeypatch):
    plik = _baza(tmp_path, [
        {
            "tab": 625, "id": 1, "zrodlo": "czujka:justjoin", "tytul": "Specjalista", "firma": "Tajna Firma Sp. z o.o.",
            "lokalizacja": "Warszawa", "work_mode": "hybrid", "employment_type": "b2b / full_time",
            "salary": "100-120 PLN/hour", "seniority": "senior", "industry": "IT",
            "pobrano": "2026-12-16T10:00:00Z",
            "oferta_pola": json.dumps({"metoda_pobrania": "Strona"}),
        },
        {
            "tab": 625, "id": 2, "zrodlo": "czujka:linkedin", "tytul": "Analityk", "firma": "Inna Firma",
            "lokalizacja": "Kraków", "work_mode": "Remote", "employment_type": "Contract",
            "salary": "25 000 PLN/mies.", "stawka_od": "25000", "stawka_do": "25000", "seniority": "Senior",
            "pobrano": "2026-12-16T11:00:00Z",
            "oferta_pola": json.dumps({"metoda_pobrania": "LinkedIn"}),
        },
    ])

    # Na aktualnym kodzie `rekord_ujednolicony` nic nie gubi.
    czysty = audyt_formatu.audytuj_baze(plik, kandydat={"kraj": "Polska", "preferencje": {"tryb_pracy": ["zdalna"], "forma_umowy": ["B2B"], "prog_stawki": 20000}})
    assert czysty["ofert"] == 2
    assert czysty["zgubione_razem"] == 0
    assert czysty["ostrzezenia"] == []
    assert czysty["po_zrodle_i_polu"]["justjoin"]["work_mode"] == {"podane": 1, "zgubione": 0, "przyklady": []}
    assert czysty["po_zrodle_i_polu"]["linkedin"]["stawka_od"] == {"podane": 1, "zgubione": 0, "przyklady": []}

    # Symulacja regresji: rekord gubi `tryb_z_portalu`, `rodzaj_umowy`, `widelki_od` i `poziom`.
    monkeypatch.setattr(audyt_formatu, "rekord_ujednolicony", lambda r, tab=None: {
        "lokalizacja": r["lokalizacja"], "tryb_z_portalu": "", "rodzaj_umowy": "",
        "widelki_od": "", "widelki_do": "", "poziom": "", "branza": r["industry"],
    })
    bez_progu = audyt_formatu.audytuj_baze(plik, kandydat={"kraj": "Polska", "preferencje": {"tryb_pracy": ["zdalna"], "forma_umowy": [], "prog_stawki": 0}})
    # Przy wyłączonej umowie i progu 0 ostrzeżenie daje tylko `work_mode` (włączony tryb pracy).
    assert {(o["zrodlo"], o["pole"]) for o in bez_progu["ostrzezenia"]} == {("justjoin", "work_mode"), ("linkedin", "work_mode")}
    assert bez_progu["po_zrodle_i_polu"]["justjoin"]["seniority"]["zgubione"] == 1

    z_kryteriami = audyt_formatu.audytuj_baze(
        plik,
        kandydat={"kraj": "Polska", "preferencje": {"tryb_pracy": ["zdalna"], "forma_umowy": ["B2B"], "prog_stawki": 20000}},
    )
    ost_pary = {(o["zrodlo"], o["pole"]) for o in z_kryteriami["ostrzezenia"]}
    assert ("justjoin", "work_mode") in ost_pary
    assert ("justjoin", "employment_type") in ost_pary
    assert ("justjoin", "salary") in ost_pary
    assert ("linkedin", "stawka_od") in ost_pary
    assert ("justjoin", "seniority") not in ost_pary

    raport = audyt_formatu.formatuj_raport(z_kryteriami)
    assert "Tajna Firma" not in raport
    assert "OSTRZEŻENIE" in raport
    assert "justjoin" in raport and "work_mode" in raport


def test_cli_audyt_formatu_dziala_na_bazie_i_wypisuje_json(tmp_path, capsys):
    plik = _baza(tmp_path, [
        {
            "tab": 625, "id": 10, "zrodlo": "czujka:pracuj", "tytul": "Specjalista", "firma": "Ukryta Firma",
            "lokalizacja": "Warszawa", "work_mode": "Praca zdalna", "employment_type": "Umowa o pracę",
            "salary": "15 000–20 000 zł brutto / mies.", "seniority": "Senior",
            "pobrano": "2026-12-16T10:00:00Z",
            "oferta_pola": json.dumps({"metoda_pobrania": "Strona"}),
        },
    ])
    kand = tmp_path / "kandydat.toml"
    kand.write_text('kraj = "Polska"\n[preferencje]\ntryb_pracy = ["zdalna"]\nprog_stawki = 10000\n', encoding="utf-8")

    cli = _skrypt_cli()
    assert cli.main(["--baza", str(plik), "--kandydat", str(kand)]) == 0
    out = capsys.readouterr().out
    assert "ofert: 1" in out and "zgubionych pól: 0" in out
    assert "Ukryta Firma" not in out

    assert cli.main(["--baza", str(plik), "--kandydat", str(kand), "--json"]) == 0
    dane = json.loads(capsys.readouterr().out)
    assert dane["ofert"] == 1 and dane["zgubione_razem"] == 0 and dane["ostrzezenia"] == []


def test_krok_cyklu_audyt_formatu_zapisuje_ok_i_ostrzezenie_w_dzienniku(tmp_path, monkeypatch):
    assert "audyt_formatu" in cykl.KROKI
    assert dziennik_slowa.KROKI_SZUKANIA["audyt_formatu"]
    assert strona_dziennik_historia.KROKI_KROTKIE["audyt_formatu"]

    plik = _baza(tmp_path, [
        {
            "tab": 625, "id": 1, "zrodlo": "czujka:justjoin", "tytul": "Rola", "firma": "Studio Alfa",
            "lokalizacja": "Warszawa", "work_mode": "hybrid", "pobrano": "2026-12-16T10:00:00Z",
            "oferta_pola": json.dumps({"metoda_pobrania": "Strona"}),
        },
    ])
    (tmp_path / "kandydat.toml").write_text('kraj = "Polska"\n[preferencje]\ntryb_pracy = ["zdalna"]\n', encoding="utf-8")
    kon = types.SimpleNamespace(
        dane={"magazyn": "sqlite", "sqlite": {"plik": str(plik), "tabele": [625, 624]}, "sciezki": {}},
        tabele=[625, 624],
    )
    atrapa_cyklu = types.SimpleNamespace(
        kon=kon,
        a=types.SimpleNamespace(config=str(tmp_path / "automat.toml"), na_sucho=False),
        odsiew_toml=tmp_path / "odsiew.toml",
        okno_godzin=lambda: 48,
    )
    # Bez zgubionych pól: status ok
    st_ok, kod_ok, uwagi_ok = cykl_audyt_formatu.krok_cyklu(atrapa_cyklu, od="2026-12-15")
    assert (st_ok, kod_ok) == ("ok", 0)
    assert "zgubionych pól: 0" in uwagi_ok

    # Ze zgubionym polem używanym przez włączone kryterium: status ostrzezenie
    monkeypatch.setattr(audyt_formatu, "rekord_ujednolicony", lambda r, tab=None: {"tryb_z_portalu": "", "lokalizacja": "Warszawa"})
    st_ost, kod_ost, uwagi_ost = cykl_audyt_formatu.krok_cyklu(atrapa_cyklu, od="2026-12-15")
    assert (st_ost, kod_ost) == ("ostrzezenie", 3)
    assert "justjoin" in uwagi_ost and "work_mode" in uwagi_ost

    # Wpis w Dzienniku (`cykle`) pojawia się jako żółty kafelek kroku na ekranie `/dziennik`.
    stan_db = tmp_path / "stan.db"
    db = dziennik.otworz(stan_db)
    czas = "2026-12-16T12:00:00+01:00"
    dziennik.zapisz_krok(db, {"cykl": czas, "czas": czas, "krok": "audyt_formatu", "status": st_ost, "kod": kod_ost, "uwagi": uwagi_ost})
    db.close()

    kon_panel = pomoc.kon(2)
    kon_panel.dane["sciezki"]["stan_db"] = str(stan_db)
    kon_panel.dane["sciezki"]["wyniki"] = str(tmp_path / "wyniki")
    s = st.Stan(stan_db, 2)
    try:
        html = strona_dziennik.strona_dziennik(Widok(kon_panel, s, "zn", dzis=__import__("datetime").date(2026, 12, 16)))
    finally:
        s.zamknij()
    assert 'class="step-chip warn"' in html
    assert strona_dziennik_historia.KROKI_KROTKIE["audyt_formatu"] in html
    assert "work_mode" in html
