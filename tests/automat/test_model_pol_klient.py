"""Klient modelu odczytu pól z udawanym serwerem llama.cpp: odpowiedź, błędy jako BladModelu i ustawienia z modele.toml.

Serwer HTTP jest tematem testu (połączenie, limit czasu, odmowa połączenia), więc startuje raz na plik (fixture modułu).
"""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from unittest.mock import patch

from automat import ustawienia_klucze as uk
from automat.ustawienia_typy import BladWartosci, parsuj
from odsiew.model_pol import klient
import model_ustawienia
import modele_plik

ODPOWIEDZ = {"content": '{"work_mode": "zdalna"}', "completion_probabilities": [], "timings": {"prompt_n": 12, "cache_n": 30}}


class Serwer(BaseHTTPRequestHandler):
    zapytania: list = []

    def do_POST(self):
        cialo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).zapytania.append((self.server.server_address[1], self.path, cialo))
        tryb = cialo["prompt"]
        if tryb == "czekaj":
            time.sleep(1.5)
        kod, tresc = {"nie-json": (200, b"<html>blad</html>"), "http-500": (500, b"{}"),
                      "bez-content": (200, b'{"error": "x"}')}.get(tryb, (200, json.dumps(ODPOWIEDZ).encode()))
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(tresc)))
        self.end_headers()
        self.wfile.write(tresc)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def serwery():
    uruchomione = [ThreadingHTTPServer(("127.0.0.1", 0), Serwer) for _ in range(2)]
    for s in uruchomione:
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield [s.server_address[1] for s in uruchomione]
    for s in uruchomione:
        s.shutdown()
        s.server_close()


@pytest.fixture
def plik(tmp_path):
    sciezka = tmp_path / "modele.toml"

    def zapisz(port, limit=30):
        sciezka.write_text(f'[model]\nmodel = "default"\n\n[model_pol]\nadres = "http://127.0.0.1:{port}"\nlimit_czasu_s = {limit}\n',
                           encoding="utf-8")
        return sciezka

    Serwer.zapytania = []
    return zapisz


def test_zapytanie_idzie_na_completion_z_parametrami_prototypu(serwery, plik):
    odp = klient.zapytaj("tekst zapytania", sciezka=plik(serwery[0]))
    assert odp["content"] == ODPOWIEDZ["content"]
    [(port, sciezka, cialo)] = Serwer.zapytania
    assert (port, sciezka) == (serwery[0], "/completion")
    assert cialo == {"prompt": "tekst zapytania", "temperature": 0.2, "n_predict": 4096, "cache_prompt": True, "n_probs": 5}


def test_rozgrzewka_wysyla_sam_przedrostek_z_jednym_tokenem(serwery, plik):
    klient.rozgrzej("przedrostek", sciezka=plik(serwery[0]))
    [(_, _, cialo)] = Serwer.zapytania
    assert cialo == {"prompt": "przedrostek", "temperature": 0.2, "n_predict": 1, "cache_prompt": True}


def test_zmiana_adresu_w_pliku_kieruje_nastepne_zapytanie(serwery, plik):
    klient.zapytaj("a", sciezka=plik(serwery[0]))
    klient.zapytaj("b", sciezka=plik(serwery[1]))
    assert [port for port, *_ in Serwer.zapytania] == serwery


def test_zmiana_limitu_skraca_czas_oczekiwania(serwery, plik):
    start = time.monotonic()
    with pytest.raises(klient.BladModelu, match="limit czasu"):
        klient.zapytaj("czekaj", sciezka=plik(serwery[0], limit=0.2))
    assert time.monotonic() - start < 1.0


@pytest.mark.parametrize("tryb, komunikat", [
    ("nie-json", "nieczytelna odpowiedź"), ("http-500", "HTTP 500"), ("bez-content", "bez pola content"),
])
def test_zla_odpowiedz_to_blad_modelu(serwery, plik, tryb, komunikat):
    with pytest.raises(klient.BladModelu, match=komunikat):
        klient.zapytaj(tryb, sciezka=plik(serwery[0]))


def test_odrzucone_polaczenie_to_blad_modelu(plik):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        wolny = s.getsockname()[1]
    with pytest.raises(klient.BladModelu, match="brak połączenia"):
        klient.zapytaj("a", sciezka=plik(wolny))


def test_ustawienia_domyslne_bez_sekcji(tmp_path):
    sciezka = tmp_path / "modele.toml"
    sciezka.write_text('[model]\nmodel = "default"\n', encoding="utf-8")
    assert klient.ustawienia(sciezka) == {"adres": "http://127.0.0.1:8904", "limit_czasu_s": 2400}


@pytest.mark.parametrize("wartosc", ["31536000", "1800", "0"])
def test_stary_plik_z_limit_biegu_s_wczytuje_sie_bez_bledu(tmp_path, wartosc):
    sciezka = tmp_path / "modele.toml"
    sciezka.write_text(f'[model]\nmodel = "default"\n\n[model_pol]\nlimit_biegu_s = {wartosc}\n', encoding="utf-8")
    assert klient.ustawienia(sciezka) == {"adres": "http://127.0.0.1:8904", "limit_czasu_s": 2400}


@pytest.mark.parametrize("adres", ["http://192.0.2.1:8904", "http://127.0.0.1", "https://localhost:8904", "http://example.test:8904"])
def test_adres_spoza_komputera_odrzucony_przy_zapisie_i_odczycie(tmp_path, adres):
    k = uk.po_nazwie()["model_pol.adres"]
    with pytest.raises(BladWartosci):
        parsuj(k, [adres], modele_plik.DOMYSLNY_ADRES_MODELU_POL)
    sciezka = tmp_path / "modele.toml"
    sciezka.write_text(f'[model]\nmodel = "default"\n\n[model_pol]\nadres = "{adres}"\n', encoding="utf-8")
    with pytest.raises(klient.BladModelu, match="model_pol"):
        klient.ustawienia(sciezka)


@pytest.mark.parametrize("adres", ["http://127.0.0.1:9000", "http://localhost:8904", "http://[::1]:8904"])
def test_adres_lokalny_przyjety_przy_zapisie(adres):
    assert parsuj(uk.po_nazwie()["model_pol.adres"], [adres], "") == adres


def test_brak_klucza_wylaczajacego_model():
    assert sorted(n for n in uk.po_nazwie() if n.startswith("model_pol.")) == ["model_pol.adres", "model_pol.limit_czasu_s"]


def test_bez_jawnej_sciezki_czyta_plik_modeli_z_konfiguracji_bramy(serwery, plik, monkeypatch, tmp_path):
    monkeypatch.setattr(model_ustawienia, "PLIK_MODELI", plik(serwery[1]))
    klient.zapytaj("a")
    assert [port for port, *_ in Serwer.zapytania] == [serwery[1]]
    (tmp_path / "automat.toml").write_text("", encoding="utf-8")
    monkeypatch.delenv(modele_plik.ZMIENNA, raising=False)
    with patch.dict(model_ustawienia.USTAWIENIA):
        model_ustawienia.skonfiguruj_z_plikow({}, str(tmp_path), sciezka_automatu=str(tmp_path / "automat.toml"))
    assert model_ustawienia.PLIK_MODELI == tmp_path / "modele.toml"
