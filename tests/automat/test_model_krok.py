"""Testy kroku lokalnego modelu w odsiewie (odsiew/model_krok.py), bezpieczników awarii i stanu na żywo w panelu.

Udawany serwer HTTP startuje raz na moduł (fixture `serwer`), a limit czasu biegu sprawdza przesunięty zegar.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import pomoc_odsiew as po
from automat import cykl, dziennik, pula_cyklu, strona_cykl, strona_dziennik, ustawienia_klucze as uk
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew import model_krok, nieocenione, przebieg, skrypt_zapis, uruchom, wiersze
from odsiew import ustawienia as ust
from odsiew.model_pol import klient
from odsiew.skrypt_ocena import DO_WERYFIKACJI, NIE_WIEM, ODPADA, PRZECHODZI, ocena

import modele_plik


@pytest.fixture(autouse=True)
def przywroc_pule():
    with po.osobna_pula():
        yield


def _odp_json(pola, *, p=0.92):
    """Odpowiedź llama.cpp /completion z prawdopodobieństwami tokenów dla pewności pól."""
    tekst = json.dumps(pola, ensure_ascii=False)
    lp = math.log(p)
    # Jeden token na znak poza składnią daje pewny, deterministyczny odczyt pewności każdego pola.
    probs = [{"token": ch, "logprob": lp, "top_logprobs": [{"token": ch, "logprob": lp}]} for ch in tekst]
    return {"content": tekst, "completion_probabilities": probs, "timings": {"prompt_n": 10, "cache_n": 50}}


class _SerwerModelu(BaseHTTPRequestHandler):
    zapytania: list = []
    tryb_kolejka: list = []
    domyslna_odpowiedz: tuple[int, bytes] = (200, json.dumps(_odp_json({})).encode())

    def do_POST(self):
        cialo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cls = type(self)
        cls.zapytania.append(cialo)
        if cialo.get("n_predict") == 1:
            if cls.tryb_kolejka and cls.tryb_kolejka[0] == "blad_rozgrzewki":
                cls.tryb_kolejka.pop(0)
                kod, tresc = 500, b"{}"
            else:
                kod, tresc = 200, json.dumps({"content": "{", "timings": {"prompt_n": 100}}).encode()
        elif cls.tryb_kolejka:
            kod, tresc = cls.tryb_kolejka.pop(0)
        else:
            kod, tresc = cls.domyslna_odpowiedz
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(tresc)))
        self.end_headers()
        self.wfile.write(tresc)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def serwer():
    s = ThreadingHTTPServer(("127.0.0.1", 0), _SerwerModelu)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


@pytest.fixture
def plik_modeli(tmp_path, serwer):
    _SerwerModelu.zapytania = []
    _SerwerModelu.tryb_kolejka = []
    _SerwerModelu.domyslna_odpowiedz = (200, json.dumps(_odp_json({})).encode())
    sciezka = tmp_path / "modele.toml"

    def zapisz(port=serwer, limit_czasu=30, dodatek=""):
        sciezka.write_text(
            f'[model]\nmodel = "default"\n\n[model_pol]\n'
            f'adres = "http://127.0.0.1:{port}"\n'
            f'limit_czasu_s = {limit_czasu}\n'
            f'{dodatek}',
            encoding="utf-8",
        )
        return sciezka

    zapisz()
    return zapisz


def _wiersz_z_ocenami(id_, opis, oceny, *, status="w grze", tytul="Specjalista ds. produktu", firma="Studio"):
    zapis = {"status": status, "odsiew": oceny, "profil": {"tryby": ["zdalna"]}}
    return {
        "id": id_,
        "Job Title": tytul,
        "Company": firma,
        "Job Description": opis,
        "Job URL": f"https://oferty.example.test/{id_}",
        "Job ID": f"j{id_}",
        "Pobrano": "2026-12-14T10:00:00Z",
        skrypt_zapis.POLE: json.dumps(zapis, ensure_ascii=False),
    }


def _przygotuj_ustawienia(monkeypatch):
    monkeypatch.setattr(ust, "KANDYDAT", {
        "kraj": "Polska",
        "kraj_kod": "PL",
        "preferencje": {
            "tryb_pracy": ["zdalna"],
            "forma_umowy": ["B2B"],
            "prog_stawki": 15000,
            "waluta_stawki": "PLN",
            "rozliczenie_stawki": "netto",
        },
    })
    monkeypatch.setattr(ust, "DANE", {})
    monkeypatch.setattr(ust, "DANE_CZUJKI", {})
    monkeypatch.setattr(ust, "DZIS", "2026-12-14")
    monkeypatch.setattr(ust, "KON_AUTOMATU", None)


def test_rozstrzygniete_skryptem_nie_generuja_zapytan(monkeypatch, plik_modeli):
    _przygotuj_ustawienia(monkeypatch)
    w1 = _wiersz_z_ocenami(1, "Praca w pełni zdalna, B2B 20000 PLN.", [
        ocena("tryb pracy", PRZECHODZI, "zdalna", krok=2),
        ocena("forma umowy", PRZECHODZI, "B2B", krok=6),
        ocena("stanowisko", PRZECHODZI, "tytuł pasuje", krok=7),
    ])
    w2 = _wiersz_z_ocenami(2, "Wymagany niemiecki C1.", [
        ocena("język", ODPADA, "niemiecki", krok=5),
    ], status="odpadła w kroku 5")

    wynik = model_krok.krok_modelu([w1, w2], ust, sciezka_modeli=plik_modeli())
    assert _SerwerModelu.zapytania == []
    assert [w["id"] for w in wynik.w_grze] == [1]
    assert wynik.odrzucone == []
    assert wynik.nieocenione == []
    assert wynik.blad == ""


def test_rozgrzewka_plus_N_zapytan_stala_kolejnosc_i_zapis_wartosci(monkeypatch, plik_modeli):
    _przygotuj_ustawienia(monkeypatch)
    znacznik_konca = "UNIKALNY_KONIEC_OGLOSZENIA_BEZ_UCINANIA_98765"
    dlugi_opis = ("Opis zadań zespołu produktowego. " * 120) + f" Praca stacjonarna w biurze. {znacznik_konca}"
    w1 = _wiersz_z_ocenami(1, dlugi_opis, [
        ocena("tryb pracy", NIE_WIEM, "brak jednoznacznego trybu", krok=2),
        ocena("język", PRZECHODZI, "polski", krok=5),
        ocena("forma umowy", DO_WERYFIKACJI, "skrypt odrzuca: UoP", krok=6),
    ])
    w2 = _wiersz_z_ocenami(2, "Wynagrodzenie 20000 PLN miesięcznie netto. Rola marketing automation.", [
        ocena("tryb pracy", PRZECHODZI, "zdalna", krok=2),
        ocena("pensja", NIE_WIEM, "brak widełek w skrypcie", krok=6),
        ocena("stanowisko", NIE_WIEM, "tytuł niejednoznaczny", krok=7),
    ])
    w3 = _wiersz_z_ocenami(3, "Wszystko rozstrzygnięte.", [
        ocena("tryb pracy", PRZECHODZI, "zdalna", krok=2),
    ])

    odp1 = {
        "work_mode": "lokalna",
        "work_mode_quote": "Praca stacjonarna w biurze.",
        "candidate_allowed_countries": ["PL"],
        "contract_type": ["umowa o pracę"],
        "salary": [],
        "obszar_roli": "marketing automation, CRM, martech",
    }
    odp2 = {
        "work_mode": "lokalna",  # rozstrzygnięte skryptem -> nie może nadpisać oceny skryptu
        "work_mode_quote": "",
        "candidate_allowed_countries": ["PL"],
        "contract_type": ["B2B"],
        "salary": [{"min": 18000, "max": 20000, "currency": "PLN", "period": "miesiąc", "gross_net": "netto", "contract_type": "B2B"}],
        "obszar_roli": "marketing automation, CRM, martech",
    }
    _SerwerModelu.tryb_kolejka = [
        (200, json.dumps(_odp_json(odp1, p=0.91)).encode()),
        (200, json.dumps(_odp_json(odp2, p=0.88)).encode()),
    ]

    wynik = model_krok.krok_modelu([w1, w2, w3], ust, sciezka_modeli=plik_modeli())

    # 1 rozgrzewka + 2 zapytania (w3 rozstrzygnięte skryptem -> 0 zapytań)
    assert len(_SerwerModelu.zapytania) == 3
    assert _SerwerModelu.zapytania[0]["n_predict"] == 1
    assert _SerwerModelu.zapytania[1]["n_predict"] == klient.N_PREDICT
    assert _SerwerModelu.zapytania[2]["n_predict"] == klient.N_PREDICT

    # Stały przedrostek (kolejność przykładów identyczna) i zero ucinania długiego opisu
    p_rozgrz = _SerwerModelu.zapytania[0]["prompt"]
    assert _SerwerModelu.zapytania[1]["prompt"].startswith(p_rozgrz)
    assert _SerwerModelu.zapytania[2]["prompt"].startswith(p_rozgrz)
    assert znacznik_konca in _SerwerModelu.zapytania[1]["prompt"]

    # w1 odrzucona w kroku 8 (tryb pracy: stacjonarna z cytatem)
    assert len(wynik.odrzucone) == 1
    odrz = wynik.odrzucone[0]
    assert odrz["id"] == 1
    assert odrz["Triaż"] == "ODRZUC"
    assert odrz["Status aplikacji"].startswith("ODRZUCONE 2026-12-14 (odsiew modelem: tryb pracy:")
    assert odrz["Powód odsiewu"].startswith("odsiew modelem: tryb pracy:")
    assert "\nCYTAT: " in odrz["Powód odsiewu"]
    zapis1 = json.loads(odrz[skrypt_zapis.POLE])
    assert zapis1["status"] == "odpadła w kroku 8"
    assert skrypt_zapis.w_grze(odrz) is False
    assert zapis1["model"]["wartosci"] == odp1
    assert "work_mode" in zapis1["model"]["pewnosc"]
    assert "krok8_porownanie" not in zapis1
    # Kryterium rozstrzygnięte skryptem („język”) nie zostało ocenione drugi raz przez model
    assert [o["kryterium"] for o in zapis1["odsiew"] if o["krok"] == "model"] == ["tryb pracy", "forma umowy"]

    # w2 i w3 zostają w grze; w2 ma zapisane wartości modelu i pewność, a tryb pracy ze skryptu nie zmienił się
    assert [w["id"] for w in wynik.w_grze] == [2, 3]
    zapis2 = json.loads(wynik.wpisy[2][skrypt_zapis.POLE])
    assert zapis2["status"] == "w grze"
    assert skrypt_zapis.w_grze(wynik.wpisy[2]) is True
    assert zapis2["model"]["wartosci"] == odp2
    assert "obszar_roli" in zapis2["model"]["pewnosc"]
    assert [o["kryterium"] for o in zapis2["odsiew"] if o["krok"] == "model"] == ["pensja", "stanowisko"]
    assert skrypt_zapis.ocena_trybu(wynik.wpisy[2])["decyzja"] == PRZECHODZI


def test_nie_wiem_po_modelu_zostaje_w_grze_bez_agenta_trybu(monkeypatch, tmp_path):
    kat = po.konfiguracja([
        po.wiersz(1, opis="Analiza procesów i automatyzacja raportów w zespole produktu. " * 5),
    ], katalog=tmp_path, prog_opisu_znakow=30)
    monkeypatch.setattr(ust, "KANDYDAT", {"preferencje": {"tryb_pracy": ["zdalna"]}})
    po.atrapa_modelu_pol(monkeypatch)
    brama = po.AtrapaModelu({})
    monkeypatch.setattr(ust.brama_modelu, "zapytaj_model", brama.zapytaj)
    monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", brama.agent)
    monkeypatch.setattr("odsiew.zwiad.warstwy", po.ATRAPA_WARSTW)

    licznik_agenta = MagicMock()
    with patch("odsiew.tryb_agent.AgentTrybu", licznik_agenta):
        wiersze.otworz(False)
        try:
            bieg = przebieg.Bieg()
            przebieg.tabela(625, bieg)
            przebieg.zapisz_reszte(bieg)
            oferta = wiersze.MAG.wiersz(625, 1)
        finally:
            wiersze.MAG.zamknij()

    assert licznik_agenta.call_count == 0
    assert bieg.odrzuty == 0
    assert bieg.blad_modelu == ""
    assert oferta["triaz"] == "DO_POTWIERDZENIA_KRYTERIUM"
    assert oferta["ocena"] == ""
    assert oferta["kanal"] == "Ashby"
    assert brama.wywolania == ["zwiad"]
    zapis = json.loads(oferta[skrypt_zapis.POLE])
    assert zapis["status"] == "w grze"
    assert any(o["krok"] == "model" and o["decyzja"] == NIE_WIEM for o in zapis["odsiew"])


def test_blad_serwera_w_srodku_nie_odrzuca_nie_ponawia_i_zglasza_blad(monkeypatch, plik_modeli):
    _przygotuj_ustawienia(monkeypatch)
    w1 = _wiersz_z_ocenami(1, "Rola marketing automation.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    w2 = _wiersz_z_ocenami(2, "Druga oferta do modelu.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    w3 = _wiersz_z_ocenami(3, "Trzecia oferta do modelu.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    _SerwerModelu.tryb_kolejka = [
        (200, json.dumps(_odp_json({"obszar_roli": "marketing automation, CRM, martech"})).encode()),
        (500, b"{}"),
        (200, json.dumps(_odp_json({"obszar_roli": "HR / Rekrutacja"})).encode()),
    ]

    wynik = model_krok.krok_modelu([w1, w2, w3], ust, sciezka_modeli=plik_modeli())

    # Rozgrzewka + w1 + w2 (HTTP 500) -> stop, w3 nie wysłane!
    assert len(_SerwerModelu.zapytania) == 3
    assert wynik.blad
    assert wynik.odrzucone == []
    assert [w["id"] for w in wynik.w_grze] == [1]
    assert [w["id"] for w in wynik.nieocenione] == [2, 3]
    for wpis in wynik.nieocenione:
        assert wpis["Triaż"] == nieocenione.NIEOCENIONA
        assert wpis["Powód odsiewu"] == nieocenione.POWOD_MODEL_NIEDOSTEPNY
        assert "Status aplikacji" not in wpis


def test_serwer_nieosiagalny_nie_odrzuca_i_zwraca_kod_bledu_w_biegu(monkeypatch, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        wolny_port = s.getsockname()[1]

    kat = po.konfiguracja([
        po.wiersz(1, opis="Analiza procesów i automatyzacja raportów w zespole produktu. " * 5),
        po.wiersz(2, opis="Budowanie strategii produktu i analiza wyników. " * 5),
    ], katalog=tmp_path, prog_opisu_znakow=30)
    (kat / "modele.toml").write_text(
        f'[model]\nmodel = "default"\n\n[model_pol]\nadres = "http://127.0.0.1:{wolny_port}"\nlimit_czasu_s = 5\n',
        encoding="utf-8",
    )
    monkeypatch.setenv(modele_plik.ZMIENNA, str(kat / "modele.toml"))
    monkeypatch.setattr("odsiew.koszty.kurs_nbp", lambda: (4.0, "test"))

    kod = uruchom.main(["--config", str(kat / "odsiew.toml")])
    assert kod == 1

    mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
    try:
        for id_ in (1, 2):
            o = mag.wiersz(625, id_)
            assert o["status"] == ""
            assert o["triaz"] == nieocenione.NIEOCENIONA
            assert o["powod_odsiewu"] == nieocenione.POWOD_MODEL_NIEDOSTEPNY
    finally:
        mag.zamknij()


def test_krok_modelu_przerabia_cala_pule_niezaleznie_od_czasu_i_ignoruje_stary_klucz(monkeypatch, plik_modeli):
    _przygotuj_ustawienia(monkeypatch)
    assert "limit_biegu_s" not in modele_plik.model_pol(None)
    assert not any(p == "M" and sc == ("model_pol", "limit_biegu_s") for p, sc, _ in uk.POZA)
    assert "model_pol.limit_biegu_s" not in uk.po_nazwie()

    w1 = _wiersz_z_ocenami(1, "Pierwsza oferta.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    w2 = _wiersz_z_ocenami(2, "Druga oferta.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    w3 = _wiersz_z_ocenami(3, "Trzecia oferta.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    _SerwerModelu.domyslna_odpowiedz = (200, json.dumps(_odp_json({"obszar_roli": "marketing automation, CRM, martech"})).encode())

    # Zegar atrapa przesuwany o całą dobę przy każdym odczycie oraz stary plik ze starym kluczem limit_biegu_s
    czasy = iter([0.0, 86_400.0, 172_800.0, 259_200.0, 345_600.0])
    wynik = model_krok.krok_modelu(
        [w1, w2, w3],
        ust,
        sciezka_modeli=plik_modeli(dodatek="limit_biegu_s = 10\n"),
        zegar=lambda: next(czasy),
    )

    assert len(_SerwerModelu.zapytania) == 4  # rozgrzewka + wszystkie 3 oferty
    assert wynik.blad == ""
    assert wynik.nieocenione == []
    assert [w["id"] for w in wynik.w_grze] == [1, 2, 3]


def test_odpowiedz_bez_json_daje_nie_wiem_i_zostaje_w_grze(monkeypatch, plik_modeli):
    _przygotuj_ustawienia(monkeypatch)
    w1 = _wiersz_z_ocenami(1, "Oferta z nieczytelnym JSON.", [
        ocena("tryb pracy", NIE_WIEM, "brak", krok=2),
        ocena("stanowisko", NIE_WIEM, "brak", krok=7),
    ])
    w2 = _wiersz_z_ocenami(2, "Druga oferta poprawna.", [ocena("stanowisko", NIE_WIEM, "brak", krok=7)])
    _SerwerModelu.tryb_kolejka = [
        (200, json.dumps({"content": "To nie jest poprawny JSON {brak", "completion_probabilities": []}).encode()),
        (200, json.dumps(_odp_json({"obszar_roli": "marketing automation, CRM, martech"})).encode()),
    ]

    wynik = model_krok.krok_modelu([w1, w2], ust, sciezka_modeli=plik_modeli())

    assert wynik.blad == ""
    assert wynik.odrzucone == []
    assert wynik.nieocenione == []
    assert [w["id"] for w in wynik.w_grze] == [1, 2]
    zapis1 = json.loads(wynik.wpisy[1][skrypt_zapis.POLE])
    assert zapis1["status"] == "w grze"
    oceny_m = [o for o in zapis1["odsiew"] if o["krok"] == "model"]
    assert [(o["kryterium"], o["decyzja"], o["powod"]) for o in oceny_m] == [
        ("tryb pracy", NIE_WIEM, "odpowiedź modelu nieczytelna"),
        ("stanowisko", NIE_WIEM, "odpowiedź modelu nieczytelna"),
    ]
    assert zapis1["model"]["wartosci"] == {}
    assert zapis1["model"].get("blad")


def test_nieoceniona_wraca_w_nastepnym_biegu_i_puli_ponowien(monkeypatch, tmp_path, plik_modeli):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        zamkniety_port = s.getsockname()[1]

    kat = po.konfiguracja([
        po.wiersz(1, opis="Analiza procesów i automatyzacja raportów w zespole produktu. " * 5,
                  pobrano="2026-12-13T10:00:00Z"),
    ], katalog=tmp_path, prog_opisu_znakow=30)
    def ocena(o, kandydat, werdykt, powod):
        return {"id": o["id"], "Triaż": werdykt,
                "Powód odsiewu": powod, "Kanał": "Ashby"}, "Ashby"

    monkeypatch.setattr(przebieg, "ocen_kandydata", ocena)
    monkeypatch.setattr("odsiew.koszty.kurs_nbp", lambda: (4.0, "test"))

    # Bieg 1: serwer wyłączony -> oferta dostaje NIEOCENIONA
    monkeypatch.setenv(modele_plik.ZMIENNA, str(plik_modeli(port=zamkniety_port)))
    assert uruchom.main(["--config", str(kat / "odsiew.toml")]) == 1

    # Cykl wybiera ją w puli ponowień
    ponow = pula_cyklu.pula_ponowien(ust.KON, 7, 10, datetime.date(2026, 12, 14))
    assert ponow[625] == {1}

    # Bieg 2: serwer działa -> oferta zostaje oceniona przez model i przechodzi dalej
    _SerwerModelu.zapytania = []
    _SerwerModelu.domyslna_odpowiedz = (200, json.dumps(_odp_json({"obszar_roli": "marketing automation, CRM, martech"})).encode())
    monkeypatch.setenv(modele_plik.ZMIENNA, str(plik_modeli()))
    cele = kat / "ponow.json"
    cele.write_text('{"625": [1]}', encoding="utf-8")
    assert uruchom.main(["--config", str(kat / "odsiew.toml"), "--tylko-id", str(cele)]) == 0

    mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
    try:
        o = mag.wiersz(625, 1)
        assert o["triaz"] == "DO_POTWIERDZENIA_KRYTERIUM"
        assert o["ocena"] == ""
        assert o["kanal"] == "Ashby"
        zapis = json.loads(o[skrypt_zapis.POLE])
        assert zapis["model"]["wartosci"]["obszar_roli"] == "marketing automation, CRM, martech"
    finally:
        mag.zamknij()


def test_panel_pokazuje_stan_i_czas_trwania_kroku_modelu_na_zywo(tmp_path):
    import pomoc_panel

    dzis = datetime.date(2026, 12, 14)
    kon, s, _ = pomoc_panel.swiat(tmp_path, dzis=dzis)
    try:
        kat = Path(kon["sciezki.stan_db"]).parent
        start_cyklu = "2026-12-14T10:00:00+00:00"
        dziennik.zapisz_krok(s.db, {
            "cykl": start_cyklu, "czas": "2026-12-14T10:00:10+00:00",
            "krok": "czujka", "status": "ok", "uwagi": "nowych ofert: 4",
        })
        (kat / "cykl.lock").write_text(f"{os.getpid()}\n{start_cyklu}\n", encoding="utf-8")

        od_kiedy = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=75)).isoformat(timespec="seconds")
        model_krok.zapisz_stan_panelu(kat, "trwa", zrobione=2, razem=5, od_kiedy=od_kiedy)

        aktywny = strona_cykl.aktywny(s.db, kat)
        assert aktywny is not None
        assert aktywny["podkrok"]["nazwa"] == model_krok.NAZWA_PANELU
        assert aktywny["podkrok"]["zrobione"] == 2
        assert aktywny["podkrok"]["razem"] == 5
        assert aktywny["podkrok"]["czas_s"] >= 70

        w = Widok(kon, s, "zn", dzis=dzis)
        html = strona_dziennik.strona_dziennik(w)
        frag = strona_dziennik.fragment_paska(w)
        assert model_krok.NAZWA_PANELU in html
        assert "2/5" in html
        assert "1 min" in html
        assert model_krok.NAZWA_PANELU in frag["html"]
        assert "2/5" in frag["html"]
        assert frag["dalej"] is True

        # Po zakończeniu kroku wpis znika ze stanu aktywnego
        model_krok.zapisz_stan_panelu(kat, "ok", zrobione=5, razem=5, od_kiedy=od_kiedy)
        aktywny_po = strona_cykl.aktywny(s.db, kat)
        assert "podkrok" not in aktywny_po
    finally:
        s.zamknij()


def test_cykl_zapisuje_powod_bledu_modelu_w_dzienniku(monkeypatch, tmp_path):
    import pomoc_panel

    kon, s, _ = pomoc_panel.swiat(tmp_path, dzis=datetime.date(2026, 12, 14))
    s.zamknij()
    kat = Path(kon["sciezki.stan_db"]).parent
    (tmp_path / "odsiew.toml").write_text("[progi]\nokno_nowych_h = 24\n", encoding="utf-8")
    (tmp_path / "czujka.toml").write_text("", encoding="utf-8")

    args = type("A", (), {"config": str(kon.plik), "czujka": None, "odsiew": str(tmp_path / "odsiew.toml"),
                          "na_sucho": False, "portal": [], "wymus": False})()
    c = cykl.Cykl(args, kon, kat / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp"
    c.tmp.mkdir()

    monkeypatch.setattr(cykl, "pula_do_triazu", lambda *a: {625: {1}})
    monkeypatch.setattr(cykl, "pula_ponowien", lambda *a: {})
    monkeypatch.setattr(cykl, "pula_pustego_triazu", lambda *a: {})
    monkeypatch.setattr(cykl, "sa_dawniej_uciete_opisy", lambda *a: False)
    monkeypatch.setattr(cykl.logowanie_chatgpt, "wylogowany", lambda *a: False)
    monkeypatch.setattr(cykl.logowanie_chatgpt, "dostawca_na_biezaco", lambda *a: "claude-cli")

    def fake_podproces(arg):
        model_krok.zapisz_stan_panelu(kat, "blad", zrobione=0, razem=1, blad="model odczytu pól: brak połączenia")
        return 1

    monkeypatch.setattr(cykl, "podproces", fake_podproces)
    status, kod, uwagi = c.odsiew()
    assert status == "blad"
    assert kod == 1
    assert "brak połączenia" in uwagi
