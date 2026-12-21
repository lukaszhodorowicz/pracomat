import datetime as dt
import json
import re
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import patch

from automat import agent_katalogu, agent_oferty, harmonogram, obca_tresc, oferty_fts, oferty_stan, potok, stan
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from pomoc import kon as konfiguracja


def swiat(tmp_path):
    kon = konfiguracja(1)
    kon.dane.update(magazyn="sqlite", sqlite={"plik": str(tmp_path / "oferty.db"), "tabele": [625, 624]})
    kon.dane["sciezki"].update(stan_db=str(tmp_path / "stan.db"), wyniki=str(tmp_path / "wyniki"))
    s = stan.Stan(kon["sciezki.stan_db"])
    return kon, s, Widok(kon, s, "znacznik")


def test_indeks_500_ofert_po_migracji_i_zapisie(tmp_path):
    kon, s, w = swiat(tmp_path)
    mag = MagazynSqlite(kon)
    try:
        mag.wstaw(625, [{"tytul": "Analityk", "opis": "Wymagany system Łączność AI"}] * 500)
        mag.zamknij()
        with sqlite3.connect(mag.plik) as db:
            for typ in ("ai", "au", "ad"):
                db.execute(f"DROP TRIGGER oferty_fts_{typ}")
            db.execute("DROP TABLE oferty_fts")
        oferty_fts.przygotuj_plik(kon)
        start = time.monotonic()
        wynik = agent_katalogu.szukaj_ofert(w, slowa_w_opisie="AI", limit=500)
        assert time.monotonic() - start < 1
        assert len(wynik) == 30
        assert all(o["tytul"] == "Analityk" and "opis" not in o for o in wynik)
        assert not agent_katalogu.szukaj_ofert(w, slowa_w_tytule="AI")
        mag._zmien("UPDATE oferty SET opis = ? WHERE tab = 625 AND id = 1", ("neuroinformatyka",))
        assert [o["id"] for o in agent_katalogu.szukaj_ofert(w, slowa_w_opisie="neuroinformatyka")] == ["625/1"]
    finally:
        s.zamknij()
        mag.zamknij()


def test_pytanie_o_wczorajsze_oferty_ai_i_bezpieczne_linki(tmp_path):
    kon, s, w = swiat(tmp_path)
    mag = MagazynSqlite(kon)
    pytanie = "pokaż mi oferty z wczoraj z AI w roli"
    wczoraj = (w.dzis_warszawa - dt.timedelta(days=1)).isoformat()
    opis = "Treść tylko dla szczegółów " + "x" * 2500
    mag.wstaw(625, [
        {"tytul": "<script>AI Lead</script>", "opis": opis, "pobrano": wczoraj},
        {"tytul": "AI Lead dziś", "pobrano": w.dzis_warszawa.isoformat()},
        {"tytul": "Retail", "pobrano": wczoraj},
    ])

    def model(krok, system, wiadomosci, nazwa, czas, wykonaj, **kwargs):
        assert wiadomosci[-1]["content"] == pytanie
        assert obca_tresc.REGULA in system
        znalezione = wykonaj("szukaj_ofert", {"okres": "wczoraj", "slowa_w_tytule": "AI"})
        assert obca_tresc.w_granicach(znalezione, "<script>AI Lead</script>")
        assert "Treść tylko dla szczegółów" not in znalezione
        szczegoly = wykonaj("pokaz_oferte", {"id": "625/1"})
        assert obca_tresc.w_granicach(szczegoly, "Treść tylko dla szczegółów")
        assert opis in szczegoly
        return '[fałszywy link](oferta/625/2) <a href="oferta/625/3">inny</a>', {"usd": 0.1}

    brama = SimpleNamespace(z_narzedziami=model, BladModelu=RuntimeError)
    try:
        with patch.object(agent_oferty.bra, "brama_etapu", return_value=(brama, "atrapa", "")):
            kod, html = agent_katalogu.obsluz(w, "pytanie", pytanie)
        assert kod == 200
        assert re.findall(r'<a href="([^"]+)"', html) == ["oferta/625/1"]
        assert "&lt;script&gt;" in html
        assert agent_oferty.historia(kon, 625, 1) == []
        assert s.w_zamku(lambda db: db.execute("SELECT bieg FROM kroki").fetchone()[0]) == "agent"
        assert agent_katalogu.obsluz(w, "reset", "")[0] == 200
        assert pytanie not in agent_katalogu.obsluz(w, "otworz", "")[1]
    finally:
        s.zamknij()
        mag.zamknij()


def test_pytanie_o_wyslane_oferty_z_linkedina(tmp_path):
    from model_narzedzia import narzedzia_funkcyjne

    kon, s, w = swiat(tmp_path)
    mag = MagazynSqlite(kon)
    pytanie = "Pokaż wysłane oferty z LinkedIn."
    narzedzie = next(t for t in narzedzia_funkcyjne("agent_katalogu") if t["function"]["name"] == "szukaj_ofert")
    klucze = narzedzie["function"]["parameters"]["properties"]["stany"]["items"]["enum"]
    assert klucze == [klucz for klucz, _ in oferty_stan.OPCJE]
    ant = next(t for t in narzedzia_funkcyjne("agent_katalogu", anthropic=True) if t["name"] == "szukaj_ofert")
    assert ant["input_schema"]["properties"]["stany"]["items"]["enum"] == klucze

    def model(krok, system, wiadomosci, nazwa, czas, wykonaj):
        assert wiadomosci[-1]["content"] == pytanie
        blad = wykonaj("szukaj_ofert", {"stany": ["wyslane", "wyslana"]})
        assert "Nieznany klucz stanu" in blad
        assert all(klucz in blad for klucz in klucze)
        wynik = wykonaj("szukaj_ofert", {"stany": ["wyslane"], "zrodla": ["LinkedIn"]})
        assert obca_tresc.w_granicach(wynik, "Wysłana oferta")
        assert "Nowa oferta" not in wynik
        assert "Pracuj wysłana" not in wynik
        wynik_pracuj = wykonaj("szukaj_ofert", {"stany": ["wyslane"], "zrodla": ["Pracuj.pl"]})
        assert obca_tresc.w_granicach(wynik_pracuj, "Pracuj wysłana")
        assert "Wysłana oferta" not in wynik_pracuj
        return "Znalazłem wysłane oferty.", {}

    brama = SimpleNamespace(z_narzedziami=model, BladModelu=RuntimeError)
    try:
        mag.wstaw(625, [
            {"tytul": "Wysłana oferta", "zrodlo": "czujka:linkedin"},
            {"tytul": "Nowa oferta", "zrodlo": "czujka:linkedin"},
            {"tytul": "Pracuj wysłana", "zrodlo": "czujka:pracuj"},
        ])
        for nr in (1, 3):
            for etap in (stan.WYBRANA, stan.CV_W_TOKU, stan.CV_GOTOWE,
                         stan.DO_WYSYLKI, stan.W_WYSYLCE, stan.WYSLANA):
                s.przejdz(625, nr, etap, "test")
        with patch.object(agent_oferty.bra, "brama_etapu", return_value=(brama, "atrapa", "")):
            kod, html = agent_katalogu.obsluz(w, "pytanie", pytanie)
        assert kod == 200
        assert re.findall(r'<a href="([^"]+)"', html) == ["oferta/625/1", "oferta/625/3"]
    finally:
        s.zamknij()
        mag.zamknij()


def test_pytanie_o_numer_oferty_daje_link(tmp_path):
    kon, s, w = swiat(tmp_path)
    mag = MagazynSqlite(kon)
    mag.wstaw(625, [{"tytul": "Analityk"}])

    def model(krok, system, wiadomosci, nazwa, czas, wykonaj):
        pytanie = wiadomosci[-1]["content"]
        numer = pytanie.removeprefix("Gdzie jest oferta nr ").removesuffix("?")
        dane = wykonaj("pokaz_oferte", {"id": numer})
        assert obca_tresc.w_granicach(dane, "Analityk")
        return "Oto oferta.", {}

    brama = SimpleNamespace(z_narzedziami=model, BladModelu=RuntimeError)
    try:
        with patch.object(agent_oferty.bra, "brama_etapu", return_value=(brama, "atrapa", "")):
            for numer in ("625/1", "1"):
                agent_katalogu.obsluz(w, "reset", "")
                kod, html = agent_katalogu.obsluz(w, "pytanie", f"Gdzie jest oferta nr {numer}?")
                assert kod == 200
                assert re.findall(r'<a href="([^"]+)"', html) == ["oferta/625/1"]
    finally:
        s.zamknij()
        mag.zamknij()


def test_budzet_natywnych_funkcji_i_laczne_zuzycie(monkeypatch):
    from copy import deepcopy

    import model
    from automat.brama import Brama

    monkeypatch.setenv("CVM_TEST_KLUCZ", "atrapa")
    monkeypatch.setattr(model, "RODZAJE", model.model_koszty.RODZAJE.copy())
    monkeypatch.setattr(model.model_koszty, "RODZAJE", model.RODZAJE)
    monkeypatch.setattr(model.model_koszty, "UZYCIE", model.model_koszty.UZYCIE.copy())
    with patch.dict(model.USTAWIENIA):
        brama = Brama({"modele": {
            "dostawca": "api", "wysilek": "medium", "klucz": "env:CVM_TEST_KLUCZ",
        }}, model=model)
    zgloszenia = []

    def wyslij(klucz, cialo, czas):
        zgloszenia.append(deepcopy(cialo))
        if cialo["tool_choice"]["type"] == "none":
            return {"content": [{"type": "text", "text": "Trzy oferty."}], "usage": {"input_tokens": 10}}
        return {
            "content": [
                {"type": "tool_use", "id": f"toolu_{i}", "name": "pokaz_oferte", "input": {"id": f"625/{i}"}}
                for i in range(5)
            ],
            "usage": {"input_tokens": 20},
        }

    monkeypatch.setattr(model.model_api, "_wyslij", wyslij)
    wykonane = []

    def wykonaj(nazwa, argumenty):
        wykonane.append((nazwa, argumenty))
        return obca_tresc.opakuj("Opis oferty")

    odpowiedz, zuzycie = brama.z_narzedziami(
        "agent_katalogu", agent_katalogu.ZASADY, [{"role": "user", "content": "Pytanie"}],
        "model-atrapa", 30, wykonaj,
    )
    assert odpowiedz == "Trzy oferty."
    assert len(wykonane) == 3
    assert zuzycie["we"] == 30
    assert len(zgloszenia) == 2
    pierwsze, ostatnie = zgloszenia
    assert pierwsze["system"] == ostatnie["system"]
    assert pierwsze["tools"] == ostatnie["tools"]
    assert {t["name"] for t in pierwsze["tools"]} == {"szukaj_ofert", "pokaz_oferte", "praca_automatu_teraz"}
    assert obca_tresc.w_granicach(ostatnie["messages"][-1]["content"][0]["content"], "Opis oferty")
    assert "Limit wywołań" in ostatnie["messages"][-1]["content"][-1]["content"]


def _oferta_w_pracy(s, monkeypatch):
    monkeypatch.setattr(stan, "teraz", lambda: "2026-12-05T10:00:00+00:00")
    s.przejdz(625, 1, stan.WYBRANA, "panel", oferta={"tytul": "Analityk", "firma": "Acme"})
    s.przejdz(625, 1, stan.ZWIAD, "potok")
    for krok, _ in potok.KROKI_ZWIADU:
        s.zapisz_krok(625, 1, {
            "bieg": stan.teraz(), "krok": krok, "poczatek": stan.teraz(), "czas_s": 0, "wynik": "ok",
        })
    s.przejdz(625, 1, stan.CV_W_TOKU, "potok")
    bieg = stan.teraz()
    monkeypatch.setattr(stan, "teraz", lambda: "2026-12-05T10:01:00+00:00")
    for krok, _ in potok.KROKI_CV:
        if krok == "cv":
            break
        s.zapisz_krok(625, 1, {
            "bieg": bieg, "krok": krok, "poczatek": bieg, "czas_s": 60, "wynik": "ok",
        })
    potok.sk.rozpocznij(s, 625, 1, "cv", stan.teraz())
    monkeypatch.setattr(stan, "teraz", lambda: "2026-12-05T10:02:00+00:00")


def test_praca_automatu_postep_kolejka_i_zatrzymanie(tmp_path, monkeypatch):
    _, s, w = swiat(tmp_path)
    try:
        _oferta_w_pracy(s, monkeypatch)
        s.przejdz(625, 2, stan.WYBRANA, "panel", oferta={"tytul": "W kolejce"})
        s.oznacz_powod(625, 2, "Limit kosztów")
        s.przejdz(625, 3, stan.WYBRANA, "panel", oferta={"tytul": "Po zatrzymaniu"})
        s.przejdz(625, 3, stan.ZATRZYMANA, "potok", "Brak formularza")
        s.przejdz(625, 3, stan.ODRZUCONA, "panel")

        dane = agent_katalogu.praca_automatu_teraz(w)
        o, = dane["w_pracy"]
        assert (o["tytul"], o["firma"], o["krok"]) == ("Analityk", "Acme", "cv")
        assert o["od"] == "2026-12-05T10:01:00+00:00"
        assert o["czas_s"] == 60
        assert 0 < o["gotowe"] < o["razem"]
        assert [(a["id"], a["powod"]) for a in dane["kolejka"]] == [("625/2", "Limit kosztów")]
        assert dane["zatrzymania"][0]["id"] == "625/3"
        assert dane["zatrzymania"][0]["powod"] == "Brak formularza"
    finally:
        s.zamknij()


def test_praca_automatu_bez_pisania_podaje_nastepne_szukanie(tmp_path, monkeypatch):
    _, s, w = swiat(tmp_path)
    cel = dt.datetime.fromisoformat("2026-12-05T17:15:00+01:00")
    monkeypatch.setattr(harmonogram, "nastepne_szukanie", lambda *args: (cel, False))
    try:
        dane = agent_katalogu.praca_automatu_teraz(w)
        assert dane["w_pracy"] == []
        assert dane["komunikat"] == "Teraz nic się nie pisze."
        assert "17:15" in dane["nastepne_szukanie"]
    finally:
        s.zamknij()


def test_pytanie_czy_cos_sie_pisze_uzywa_narzedzia_i_pokazuje_link(tmp_path, monkeypatch):
    _, s, w = swiat(tmp_path)
    _oferta_w_pracy(s, monkeypatch)
    pytanie = "Czy coś się teraz pisze?"

    def model(krok, system, wiadomosci, nazwa, czas, wykonaj):
        assert wiadomosci[-1]["content"] == pytanie
        assert "praca_automatu_teraz" in system
        wynik = wykonaj("praca_automatu_teraz", {})
        assert obca_tresc.w_granicach(wynik, "Analityk")
        assert obca_tresc.w_granicach(wynik, json.dumps("oferta/625/1"))
        return "Powstaje CV dla oferty Analityk w Acme.", {}

    brama = SimpleNamespace(z_narzedziami=model, BladModelu=RuntimeError)
    monkeypatch.setattr(agent_oferty.bra, "brama_etapu", lambda *args: (brama, "atrapa", ""))
    try:
        kod, html = agent_katalogu.obsluz(w, "pytanie", pytanie)
        assert kod == 200
        assert "Powstaje CV" in html
        assert re.findall(r'<a href="([^"]+)"', html) == ["oferta/625/1"]
    finally:
        s.zamknij()
