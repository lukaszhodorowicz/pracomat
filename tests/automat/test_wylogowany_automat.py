import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest import mock

import atrapa_bramy as ab
from automat import cykl, uruchom_potok
from automat import stan as st


def test_potok_bez_logowania_nie_zaczyna_pracy(tmp_path, monkeypatch):
    p, stan, _ = ab.zbuduj(katalog=tmp_path)
    p.kon.dane["modele"]["dostawca"] = "chatgpt"
    monkeypatch.setenv("CV_MATCH_CODEX_HOME", str(tmp_path / "bez-logowania"))
    with mock.patch("automat.brama.Brama") as brama:
        assert uruchom_potok.potok(SimpleNamespace(na_sucho=False, oferta=None), p.kon, p.magazyn, stan) == 0
    brama.assert_not_called()
    assert stan.stan_wiersza(625, 7) == st.WYBRANA
    assert stan.kroki_oferty(625, 7) == []


def test_cykl_bez_logowania_pomija_odsiew_gdy_nie_ma_ucietych_opisow(tmp_path, monkeypatch):
    p, _, _ = ab.zbuduj(katalog=tmp_path)
    p.kon.dane.update(magazyn="sqlite", sqlite={"plik": str(tmp_path / "oferty.db")})
    p.kon.dane["modele"]["dostawca"] = "chatgpt"
    monkeypatch.setenv("CV_MATCH_CODEX_HOME", str(tmp_path / "bez-logowania"))
    a = SimpleNamespace(config=tmp_path / "automat.toml", czujka=None, odsiew=None, na_sucho=False)
    bieg = cykl.Cykl(a, p.kon, tmp_path / "cykl.jsonl")
    bieg.tmp = tmp_path
    with (
        mock.patch.object(bieg, "okno_godzin", return_value=24),
        mock.patch("automat.cykl.pula_do_triazu", return_value={625: {7}}),
        mock.patch("automat.cykl.pula_ponowien", return_value={}),
        mock.patch("automat.cykl.podproces", return_value=0) as proces,
    ):
        assert bieg.odsiew()[0] == "pominiety"
    proces.assert_not_called()


def test_wylogowanie_w_trakcie_oferty_zachowuje_krok_do_wznowienia(tmp_path, monkeypatch):
    from automat import logowanie_chatgpt, potok_wznowienie

    p, stan, _ = ab.zbuduj(katalog=tmp_path)
    p.kon.dane["modele"]["dostawca"] = "chatgpt"
    monkeypatch.setattr(logowanie_chatgpt, "wylogowany", lambda _: False)

    def krok(k, bieg, nazwa, funkcja):
        k.krok = nazwa
        raise logowanie_chatgpt.codex.BrakLogowania("not logged in")

    with mock.patch.object(p, "_krok", side_effect=krok):
        assert p.uruchom() == [(625, 7, "czeka")]
    assert p.sprzatnij() == []
    assert stan.stan_wiersza(625, 7) == st.CV_W_TOKU
    assert potok_wznowienie.punkt_wznowienia(tmp_path, 625, 7)[1]["wstrzymany_krok"] == "wiersz"
    stan.zamknij()


def test_migracja_wznawia_tylko_zatrzymania_po_wylogowaniu(tmp_path):
    plik = tmp_path / "stan.db"
    blad = "krok research: codex: konto ChatGPT nie jest zalogowane (not logged in)"
    with closing(sqlite3.connect(plik)) as db, db:
        db.executescript(st.SCHEMAT)
        db.executemany(
            "INSERT INTO aplikacje (tab, wiersz, stan, zrodlo, powod, utworzono, zmieniono) "
            "VALUES (625, ?, ?, 'wlasciciel', ?, '2026-12-04', '2026-12-04')",
            [(7, st.ZATRZYMANA, blad), (8, st.ZATRZYMANA, "inny błąd"), (9, st.ODRZUCONA, blad)],
        )
    for _ in range(2):
        stan = st.Stan(plik)
        assert stan.stan_wiersza(625, 7) == st.CV_W_TOKU
        assert stan.aplikacja(625, 8)["powod"] == "inny błąd"
        assert stan.stan_wiersza(625, 8) == st.ZATRZYMANA
        assert stan.stan_wiersza(625, 9) == st.ODRZUCONA
        assert len(stan.decyzje_akcji("przejscie")) == 1
        stan.zamknij()
