"""Testy serwera MCP i kanału Claude Code (`python3 -m automat.mcp_agenta`).

Sprawdzają:
- każde z 11 narzędzi MCP wywołuje właściwy adres API agenta z nagłówkiem Bearer i zwraca wynik;
- opis narzędzia `odpowiedz` nakazuje podanie uzasadnienia i wybór „zostaw właścicielowi” w razie niewiedzy;
- błędy API (403, 409, 400, 404, błąd sieci) wracają jako czytelne komunikaty po polsku bez śladu stosu;
- kanał Claude Code (`claude/channel`): `initialize` deklaruje `experimental["claude/channel"]`,
  po starcie najpierw wychodzą pozycje z `czeka`, potem zdarzenia ze strumienia `zdarzenia` jako
  `notifications/claude/channel` z krótką treścią (oferta, rodzaj, co czeka, narzędzie);
- zerwane połączenie SSE wznawia się samo z `Last-Event-ID`, rosnącą przerwą i ponownym `czeka`;
- klient MCP bez kanałów korzysta normalnie z narzędzi (`co_czeka` zwraca wynik `/czeka`);
- moduły `automat/mcp_agenta*.py` nie czytają plików, bazy ani `stan.db` bezpośrednio;
- w Ustawieniach panelu przy tokenie agenta jest gotowe polecenie do skopiowania.
"""

from __future__ import annotations

import ast
import http.server
import io
import json
import os
import queue
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import pomoc
import pomoc_ustawienia as pu

from automat import (
    agent_tokeny,
    agent_zdarzenia,
    konfiguracja,
    stan as st,
    strona,
    strona_agent_tokeny as sat,
)
from automat.strona_widok import Widok

KORZEN = pomoc.KORZEN
PANEL_TOKEN = "T" * 24
AGENT_TOKEN = "cvm_agent_testowy_token_123456"


class _PodstawionySerwerAPI:
    """Lekki lokalny serwer HTTP udający API agenta (JSON + SSE) z rejestrem wszystkich żądań."""

    def __init__(self) -> None:
        self.zadania: list[dict] = []
        self.odpowiedzi: dict[tuple[str, str], tuple[int, dict]] = {}
        self.czeka_odpowiedzi: list[tuple[int, dict]] = []
        self.sse_scenariusze: list[list[str | None]] = []
        self.sse_naglowki: list[dict] = []
        self.sse_polaczenie_otwarte = threading.Event()
        self.sse_drugie_polaczenie = threading.Event()
        self._lock = threading.Lock()
        self._sse_nr = 0
        self._stop = threading.Event()
        self._serwer = self._zbuduj()
        self.port = self._serwer.server_address[1]
        self.panel_url = f"http://127.0.0.1:{self.port}/{PANEL_TOKEN}"
        self._watek = threading.Thread(target=self._serwer.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._watek.start()

    def _zbuduj(self):
        rodzic = self

        class _ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        class _Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def _zapisz_zadanie(self, metoda: str, sciezka: str, cialo: bytes) -> dict:
                dane_json = None
                if cialo:
                    try:
                        dane_json = json.loads(cialo.decode("utf-8"))
                    except ValueError:
                        dane_json = cialo.decode("utf-8", "replace")
                wpis = {
                    "metoda": metoda,
                    "sciezka": sciezka,
                    "auth": self.headers.get("Authorization", ""),
                    "last_event_id": self.headers.get("Last-Event-ID"),
                    "cialo": dane_json,
                }
                with rodzic._lock:
                    rodzic.zadania.append(wpis)
                return wpis

            def _wyslij_json(self, kod: int, dane: dict) -> None:
                surowe = json.dumps(dane, ensure_ascii=False).encode("utf-8")
                self.send_response(kod)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(surowe)))
                self.end_headers()
                self.wfile.write(surowe)

            def do_GET(self):
                self._obsluz("GET")

            def do_POST(self):
                dl = int(self.headers.get("Content-Length") or "0")
                cialo = self.rfile.read(dl) if dl > 0 else b""
                self._obsluz("POST", cialo)

            def _obsluz(self, metoda: str, cialo: bytes = b"") -> None:
                prefiks = f"/{PANEL_TOKEN}/api/agent/"
                if not self.path.startswith(prefiks):
                    self._wyslij_json(404, {"blad": f"nieznana ścieżka: {self.path}"})
                    return
                reszta = self.path[len(prefiks):]
                self._zapisz_zadanie(metoda, reszta, cialo)

                if self.headers.get("Authorization") != f"Bearer {AGENT_TOKEN}":
                    self._wyslij_json(403, {"blad": "brak lub nieaktywny token agenta"})
                    return

                if metoda == "GET" and reszta == "zdarzenia":
                    self._obsluz_sse()
                    return

                if metoda == "GET" and reszta == "czeka":
                    with rodzic._lock:
                        if rodzic.czeka_odpowiedzi:
                            kod, dane = (
                                rodzic.czeka_odpowiedzi.pop(0)
                                if len(rodzic.czeka_odpowiedzi) > 1
                                else rodzic.czeka_odpowiedzi[0]
                            )
                            self._wyslij_json(kod, dane)
                            return

                with rodzic._lock:
                    odp = rodzic.odpowiedzi.get((metoda, reszta))
                if odp is not None:
                    self._wyslij_json(odp[0], odp[1])
                    return
                self._wyslij_json(200, {"ok": True, "metoda": metoda, "sciezka": reszta})

            def _obsluz_sse(self) -> None:
                with rodzic._lock:
                    nr = rodzic._sse_nr
                    rodzic._sse_nr += 1
                    rodzic.sse_naglowki.append({
                        "auth": self.headers.get("Authorization", ""),
                        "last_event_id": self.headers.get("Last-Event-ID"),
                    })
                    scen = rodzic.sse_scenariusze[nr] if nr < len(rodzic.sse_scenariusze) else ["__CZEKAJ__"]
                rodzic.sse_polaczenie_otwarte.set()
                if nr >= 1:
                    rodzic.sse_drugie_polaczenie.set()

                if scen and scen[0] == "__BLAD_503__":
                    self._wyslij_json(503, {"blad": "serwer chwilowo niedostępny"})
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.close_connection = True
                try:
                    self.wfile.write(b": polaczono\n\n")
                    self.wfile.flush()
                    for krok in scen:
                        if krok is None:
                            return
                        if krok == "__CZEKAJ__":
                            rodzic._stop.wait(timeout=5.0)
                            return
                        if isinstance(krok, str):
                            self.wfile.write(krok.encode("utf-8"))
                            self.wfile.flush()
                except OSError:
                    return

        return _ThreadingHTTPServer(("127.0.0.1", 0), _Handler)

    def zamknij(self) -> None:
        self._stop.set()
        self._serwer.shutdown()
        self._serwer.server_close()


def _ramka_sse(ev_id: int, rodzaj: str, dane: dict) -> str:
    return f"id: {ev_id}\nevent: {rodzaj}\ndata: {json.dumps(dane, ensure_ascii=False)}\n\n"


class _AtrapaUrlopen:
    def __init__(self):
        self.panel_url = f"http://panel.test/{PANEL_TOKEN}"
        self.odpowiedzi: dict[tuple[str, str], tuple[int, dict]] = {}
        self.zadania: list[dict] = []

    def otworz(self, req: urllib.request.Request, *, timeout: float):
        prefiks = f"{self.panel_url}/api/agent/"
        assert req.full_url.startswith(prefiks), req.full_url
        metoda = req.get_method()
        sciezka = req.full_url[len(prefiks):]
        auth = req.get_header("Authorization")
        self.zadania.append({
            "metoda": metoda,
            "sciezka": sciezka,
            "auth": auth,
            "cialo": json.loads(req.data) if req.data else None,
        })
        if auth == f"Bearer {AGENT_TOKEN}":
            kod, dane = self.odpowiedzi[metoda, sciezka]
        else:
            kod, dane = 403, {"blad": "brak lub nieaktywny token agenta"}
        odp = io.BytesIO(json.dumps(dane, ensure_ascii=False).encode("utf-8"))
        if kod >= 400:
            raise urllib.error.HTTPError(req.full_url, kod, "", {}, odp)
        return odp


class TestNarzedziaMCP(unittest.TestCase):
    """Każde narzędzie MCP wywołuje właściwy adres API z tokenem agenta i zwraca wynik lub czytelny błąd."""

    def setUp(self):
        self.api = _AtrapaUrlopen()
        self.enterContext(mock.patch("urllib.request.urlopen", side_effect=self.api.otworz))

    def _serwer(self, *, token: str = AGENT_TOKEN):
        from automat import mcp_agenta, mcp_agenta_klient

        klient = mcp_agenta_klient.KlientAPI(self.api.panel_url, token)
        return mcp_agenta.SerwerMCP(klient, wlacz_kanal=False)

    def test_lista_12_narzedzi_z_polskimi_nazwami_i_opisami(self):
        srv = self._serwer()
        definicje = srv.definicje()
        nazwy = [n["name"] for n in definicje]
        oczekiwane = [
            "co_czeka",
            "pokaz_oferte",
            "pokaz_rozstrzygniecia",
            "odpowiedz",
            "napisz_cv",
            "odrzuc",
            "wznow",
            "pokaz_baze",
            "slownik_portali",
            "zmien_baze",
            "uruchom_cykl",
            "stan_cyklu",
        ]
        self.assertEqual(nazwy, oczekiwane)
        po_nazwie = {n["name"]: n for n in definicje}
        for n in definicje:
            self.assertTrue(n["description"].strip(), f"Brak opisu dla {n['name']}")
            self.assertEqual(n["inputSchema"]["type"], "object")
        opis_odp = po_nazwie["odpowiedz"]["description"].lower()
        self.assertIn("uzasadnienie", opis_odp)
        self.assertIn("bazy faktów", opis_odp)
        self.assertNotIn("cv bazowego", opis_odp)
        self.assertIn("zostaw właścicielowi", opis_odp)
        opis_cykl = po_nazwie["uruchom_cykl"]["description"].lower()
        self.assertIn("koszt", opis_cykl)
        self.assertIn("limit", opis_cykl)
        self.assertIn("uzasadnienie", opis_cykl)

    def test_kazde_narzedzie_wywoluje_wlasciwy_adres_api_z_tokenem_i_zwraca_wynik(self):
        self.api.odpowiedzi[("GET", "czeka")] = (200, {"pozycje": [{"id": "roz:624/171:cv-b1"}], "liczba": 1, "ostatnie_zdarzenie_id": 12})
        self.api.odpowiedzi[("GET", "oferta/624/171")] = (200, {"oferta": "624/171", "firma": "Alfa", "stan": "DECYZJA"})
        self.api.odpowiedzi[("GET", "oferta/624/171/rozstrzygniecia")] = (200, {"tab": 624, "wiersz": 171, "rozstrzygniecia": [{"id": "cv-b1"}]})
        self.api.odpowiedzi[("GET", "oferta/624/171/rozstrzygniecia?wszystkie=1")] = (200, {"tab": 624, "wiersz": 171, "rozstrzygniecia": [{"id": "cv-b1"}, {"id": "cv-b0"}]})
        self.api.odpowiedzi[("GET", "rozstrzygniecia")] = (200, {"oferty": [{"oferta": "624/171"}]})
        self.api.odpowiedzi[("POST", "oferta/624/171/rozstrzygnij")] = (200, {"ok": True, "zastosowano": True})
        self.api.odpowiedzi[("POST", "oferta/624/171/rozstrzygnij-pytania")] = (200, {"ok": True, "zastosowano": True})
        self.api.odpowiedzi[("POST", "oferta/624/171/zostaw-wlascicielowi")] = (200, {"ok": True, "zostawiono_wlascicielowi": {"rozstrzygniecie_id": "cv-b1"}})
        self.api.odpowiedzi[("POST", "oferta/624/171/napisz")] = (202, {"ok": True, "tryb": "tylko_proponuje", "zastosowano": False})
        self.api.odpowiedzi[("POST", "oferta/624/171/odrzuc")] = (200, {"ok": True, "zastosowano": True})
        self.api.odpowiedzi[("POST", "oferta/624/171/wznow")] = (200, {"ok": True, "zastosowano": True})
        self.api.odpowiedzi[("POST", "oferta/624/171/kanal")] = (200, {"ok": True, "zastosowano": True})
        self.api.odpowiedzi[("POST", "oferta/624/171/popraw-cv")] = (200, {"ok": True, "zastosowano": True})
        self.api.odpowiedzi[("GET", "baza")] = (200, {"wpisy": [{"skrot": "abc123", "tresc": "**SQL**"}], "pliki": []})
        self.api.odpowiedzi[("POST", "baza/dodaj")] = (200, {"ok": True, "skrot": "nowy1"})
        self.api.odpowiedzi[("POST", "baza/zastap")] = (200, {"ok": True, "skrot": "nowy2"})
        self.api.odpowiedzi[("POST", "baza/usun")] = (200, {"ok": True, "skrot": "abc123"})
        self.api.odpowiedzi[("POST", "cykl")] = (202, {"ok": True, "zastosowano": True, "bieg_id": "cykl-123", "zostalo_dzis": 2})
        self.api.odpowiedzi[("GET", "cykl")] = (200, {"trwa": False, "kto": "agent:asystent", "kod": 0, "zostalo_dzis": 2})
        self.api.odpowiedzi[("GET", "slownik-portali")] = (200, {"odswiezono": "", "portale": [{"portal": "justjoin"}]})

        srv = self._serwer()
        przypadki = [
            ("co_czeka", {}, "GET", "czeka", None, 1),
            ("pokaz_oferte", {"tab": 624, "wiersz": 171}, "GET", "oferta/624/171", None, "Alfa"),
            ("pokaz_rozstrzygniecia", {"tab": 624, "wiersz": 171}, "GET", "oferta/624/171/rozstrzygniecia", None, "cv-b1"),
            ("pokaz_rozstrzygniecia", {"tab": 624, "wiersz": 171, "wszystkie": True}, "GET", "oferta/624/171/rozstrzygniecia?wszystkie=1", None, "cv-b0"),
            ("pokaz_rozstrzygniecia", {}, "GET", "rozstrzygniecia", None, "624/171"),
            (
                "odpowiedz",
                {"tab": 624, "wiersz": 171, "rozstrzygniecie_id": "cv-b1", "dzialanie": "prawdziwy_a", "uzasadnienie": "Z bazy faktów."},
                "POST",
                "oferta/624/171/rozstrzygnij",
                {"odpowiedzi": {"cv-b1": {"dzialanie": "prawdziwy_a"}}, "uzasadnienie": "Z bazy faktów."},
                "true",
            ),
            (
                "odpowiedz",
                {"tab": 624, "wiersz": 171, "rozstrzygniecie_id": "ocena-1", "dzialanie": "tak", "wlasne_brzmienie": "Znam SQL.", "nieblokujace": True, "uzasadnienie": "Z bazy faktów."},
                "POST",
                "oferta/624/171/rozstrzygnij-pytania",
                {"odpowiedzi": {"ocena-1": {"dzialanie": "tak", "wlasne_brzmienie": "Znam SQL."}}, "uzasadnienie": "Z bazy faktów."},
                "true",
            ),
            (
                "odpowiedz",
                {"tab": 624, "wiersz": 171, "rozstrzygniecie_id": "cv-b1", "dzialanie": "zostaw_wlascicielowi", "uzasadnienie": "Nie wiem — wymaga decyzji człowieka."},
                "POST",
                "oferta/624/171/zostaw-wlascicielowi",
                {"rozstrzygniecie_id": "cv-b1", "uzasadnienie": "Nie wiem — wymaga decyzji człowieka."},
                "cv-b1",
            ),
            (
                "napisz_cv",
                {"tab": 624, "wiersz": 171, "tryb": "mimo", "uzasadnienie": "Mocne dopasowanie."},
                "POST",
                "oferta/624/171/napisz",
                {"tryb": "mimo", "uzasadnienie": "Mocne dopasowanie."},
                "tylko_proponuje",
            ),
            (
                "odrzuc",
                {"tab": 624, "wiersz": 171, "powod": "nie ta branża", "uzasadnienie": "Branża poza profilem."},
                "POST",
                "oferta/624/171/odrzuc",
                {"powod": "nie ta branża", "uzasadnienie": "Branża poza profilem."},
                "true",
            ),
            (
                "wznow",
                {"tab": 624, "wiersz": 171, "uzasadnienie": "Limit minął, wznawiam."},
                "POST",
                "oferta/624/171/wznow",
                {"uzasadnienie": "Limit minął, wznawiam."},
                "true",
            ),
            (
                "wznow",
                {"tab": 624, "wiersz": 171, "tryb": "pisz_z_linkiem", "kanal_url": "https://firma.pl/apply", "uzasadnienie": "Znalazłem formularz."},
                "POST",
                "oferta/624/171/kanal",
                {"akcja": "pisz_z_linkiem", "kanal_url": "https://firma.pl/apply", "uzasadnienie": "Znalazłem formularz."},
                "true",
            ),
            (
                "wznow",
                {"tab": 624, "wiersz": 171, "tryb": "popraw_cv", "uzasadnienie": "Nowe fakty w bazie."},
                "POST",
                "oferta/624/171/popraw-cv",
                {"uzasadnienie": "Nowe fakty w bazie."},
                "true",
            ),
            ("pokaz_baze", {}, "GET", "baza", None, "abc123"),
            (
                "zmien_baze",
                {"operacja": "dodaj", "plik": "10-umiejetnosci/analityka.md", "tresc": "**SQL** — BigQuery", "uzasadnienie": "Z rozmowy."},
                "POST",
                "baza/dodaj",
                {"plik": "10-umiejetnosci/analityka.md", "tresc": "**SQL** — BigQuery", "uzasadnienie": "Z rozmowy."},
                "nowy1",
            ),
            (
                "zmien_baze",
                {"operacja": "zastap", "skrot": "abc123", "tresc": "**SQL** — BigQuery i Postgres", "uzasadnienie": "Uściślenie."},
                "POST",
                "baza/zastap",
                {"skrot": "abc123", "tresc": "**SQL** — BigQuery i Postgres", "uzasadnienie": "Uściślenie."},
                "nowy2",
            ),
            (
                "zmien_baze",
                {"operacja": "usun", "skrot": "abc123", "uzasadnienie": "Nieaktualne."},
                "POST",
                "baza/usun",
                {"skrot": "abc123", "uzasadnienie": "Nieaktualne."},
                "abc123",
            ),
            (
                "uruchom_cykl",
                {"uzasadnienie": "Potrzebne świeże oferty po zmianie preferencji."},
                "POST",
                "cykl",
                {"uzasadnienie": "Potrzebne świeże oferty po zmianie preferencji."},
                "cykl-123",
            ),
            ("stan_cyklu", {}, "GET", "cykl", None, "agent:asystent"),
            ("slownik_portali", {}, "GET", "slownik-portali", None, "justjoin"),
        ]

        for nazwa, arg, metoda, sciezka, ocz_cialo, fragment in przypadki:
            with self.subTest(narzedzie=nazwa, sciezka=sciezka):
                self.api.zadania.clear()
                tekst, czy_blad = srv.wywolaj(nazwa, arg)
                self.assertFalse(czy_blad, f"{nazwa} zwróciło błąd: {tekst}")
                self.assertEqual(len(self.api.zadania), 1, f"{nazwa} powinno zrobić dokładnie 1 żądanie HTTP")
                z = self.api.zadania[0]
                self.assertEqual(z["metoda"], metoda)
                self.assertEqual(z["sciezka"], sciezka)
                self.assertEqual(z["auth"], f"Bearer {AGENT_TOKEN}")
                if ocz_cialo is not None:
                    for k, v in ocz_cialo.items():
                        self.assertEqual(z["cialo"].get(k), v)
                self.assertIn(str(fragment), tekst)

    def test_bledy_api_403_i_409_wracaja_po_polsku_bez_sladu_stosu(self):
        self.api.odpowiedzi[("POST", "oferta/624/171/napisz")] = (403, {"blad": "brak zakresu: decyzje"})
        self.api.odpowiedzi[("POST", "baza/zastap")] = (409, {"blad": "ten fakt zmienił się w międzyczasie; odśwież i spróbuj jeszcze raz"})

        srv = self._serwer()
        tekst_403, blad_403 = srv.wywolaj("napisz_cv", {"tab": 624, "wiersz": 171, "uzasadnienie": "Test."})
        self.assertTrue(blad_403)
        self.assertIn("403", tekst_403)
        self.assertIn("brak zakresu: decyzje", tekst_403)
        self.assertNotIn("Traceback", tekst_403)
        self.assertNotIn("HTTPError", tekst_403)

        tekst_409, blad_409 = srv.wywolaj(
            "zmien_baze", {"operacja": "zastap", "skrot": "stary", "tresc": "Nowa", "uzasadnienie": "Test."}
        )
        self.assertTrue(blad_409)
        self.assertIn("409", tekst_409)
        self.assertIn("zmienił się w międzyczasie", tekst_409)
        self.assertNotIn("Traceback", tekst_409)
        self.assertNotIn("HTTPError", tekst_409)

        # Błędny token agenta -> 403 bez śladu stosu i bez ujawnienia tokena
        srv_zly = self._serwer(token="cvm_agent_niewazny_sekret")
        tekst_tok, blad_tok = srv_zly.wywolaj("co_czeka", {})
        self.assertTrue(blad_tok)
        self.assertIn("403", tekst_tok)
        self.assertIn("token", tekst_tok.lower())
        self.assertNotIn("cvm_agent_niewazny_sekret", tekst_tok)
        self.assertNotIn("Traceback", tekst_tok)

    def test_blad_429_cyklu_i_zdarzenie_cykl_koniec_w_kanale(self):
        from automat import mcp_agenta_format

        self.api.odpowiedzi[("POST", "cykl")] = (
            429,
            {"blad": "wyczerpano dzienny limit cykli agenta (3/3); kolejny cykl wolno uruchomić od 2026-12-08 00:00 (Europe/Warsaw)"},
        )
        srv = self._serwer()
        tekst_429, blad_429 = srv.wywolaj("uruchom_cykl", {"uzasadnienie": "Ponad limit."})
        self.assertTrue(blad_429)
        self.assertIn("429", tekst_429)
        self.assertIn("00:00", tekst_429)
        self.assertNotIn("Traceback", tekst_429)

        notif = mcp_agenta_format.formatuj_zdarzenie_sse(
            {
                "id": 99,
                "rodzaj": "cykl_koniec",
                "bieg_id": "cykl-2026-12-07",
                "kto": "agent:asystent",
                "kod": 0,
                "nowe_oferty": 5,
            }
        )
        self.assertIn("cykl_koniec", notif["content"])
        self.assertIn("5", notif["content"])
        self.assertIn("kod: 0", notif["content"])
        self.assertEqual(notif["meta"]["rodzaj"], "cykl_koniec")
        self.assertEqual(notif["meta"]["nowe_oferty"], "5")
        self.assertEqual(notif["meta"]["kod"], "0")

    def test_blad_polaczenia_nie_ujawnia_tokena_panelu_ani_stosu(self):
        from automat import mcp_agenta, mcp_agenta_klient

        self.enterContext(mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("połączenie odrzucone"),
        ))
        klient = mcp_agenta_klient.KlientAPI(self.api.panel_url, AGENT_TOKEN)
        srv = mcp_agenta.SerwerMCP(klient, wlacz_kanal=False)
        tekst, czy_blad = srv.wywolaj("co_czeka", {})
        self.assertTrue(czy_blad)
        self.assertIn("połącz", tekst.lower())
        self.assertNotIn(PANEL_TOKEN, tekst)
        self.assertNotIn(AGENT_TOKEN, tekst)
        self.assertNotIn("Traceback", tekst)


    def test_initialize_deklaruje_claude_channel_i_klient_bez_kanalu_korzysta_z_co_czeka(self):
        self.api.odpowiedzi["GET", "czeka"] = (
            200,
            {"pozycje": [{"id": "wybor:625/9", "rodzaj": "oferta_do_wyboru", "oferta": "625/9", "tab": 625, "wiersz": 9, "firma": "Beta", "tytul": "PM"}], "liczba": 1, "ostatnie_zdarzenie_id": 5},
        )
        from automat import mcp_agenta, mcp_agenta_klient

        klient = mcp_agenta_klient.KlientAPI(self.api.panel_url, AGENT_TOKEN)
        bufor = io.StringIO()
        srv = mcp_agenta.SerwerMCP(klient, wyjscie=bufor, wlacz_kanal=False)
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "method": "notifications/initialized"})
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "co_czeka", "arguments": {}}})

        odp = [json.loads(l) for l in bufor.getvalue().splitlines() if l.strip()]
        self.assertEqual([o["id"] for o in odp], [1, 2, 3])
        init_res = odp[0]["result"]
        self.assertEqual(init_res["protocolVersion"], "2025-03-26")
        self.assertIn("claude/channel", init_res["capabilities"]["experimental"])
        self.assertIn("tools", init_res["capabilities"])
        self.assertTrue(init_res.get("instructions"))

        self.assertEqual(len(odp[1]["result"]["tools"]), 12)
        wynik_czeka = json.loads(odp[2]["result"]["content"][0]["text"])
        self.assertFalse(odp[2]["result"]["isError"])
        self.assertEqual(wynik_czeka["liczba"], 1)
        self.assertEqual(wynik_czeka["pozycje"][0]["oferta"], "625/9")


class TestKanalClaudeCode(unittest.TestCase):
    """Kanał `claude/channel`: `czeka` na starcie, SSE -> `notifications/claude/channel`, wznowienie z `Last-Event-ID` i rosnąca przerwa."""

    def setUp(self):
        self.api = _PodstawionySerwerAPI()
        self.addCleanup(self.api.zamknij)

    def test_start_najpierw_czeka_potem_sse_i_wznowienie_z_last_event_id(self):
        self.api.czeka_odpowiedzi.extend([
            (
                200,
                {
                    "pozycje": [
                        {
                            "id": "roz:624/171:cv-b1",
                            "rodzaj": "rozstrzygniecie",
                            "wstrzymuje": True,
                            "tab": 624,
                            "wiersz": 171,
                            "oferta": "624/171",
                            "firma": "Alfa",
                            "tytul": "Product Manager",
                            "krok": "cv",
                            "rozstrzygniecie_id": "cv-b1",
                            "rozstrzygniecie": {"id": "cv-b1", "rodzaj": "sprzecznosc_bazy", "pytanie": "Która wersja jest prawdziwa?"},
                        }
                    ],
                    "liczba": 1,
                    "ostatnie_zdarzenie_id": 40,
                },
            ),
            (
                200,
                {
                    "pozycje": [],
                    "liczba": 0,
                    "ostatnie_zdarzenie_id": 42,
                },
            ),
        ])
        zdarzenie_41 = {
            "id": 41,
            "czas": "2026-12-07T04:00:00+00:00",
            "rodzaj": "oferta_decyzja",
            "tab": 624,
            "wiersz": 172,
            "oferta": "624/172",
            "stan": "DECYZJA",
            "powod": "sprzeczność w bazie",
            "krok": "cv",
            "rozstrzygniecia_ids": ["cv-b2"],
        }
        zdarzenie_42 = {
            "id": 42,
            "czas": "2026-12-07T04:01:00+00:00",
            "rodzaj": "cv_gotowe",
            "tab": 624,
            "wiersz": 172,
            "oferta": "624/172",
            "stan": "CV_GOTOWE",
            "powod": "teczka gotowa",
        }
        # Pierwsze połączenie SSE dostarcza zdarzenie 41 i zrywa połączenie (None).
        # Drugie połączenie SSE dostarcza zdarzenie 42 i czeka.
        self.api.sse_scenariusze = [
            [_ramka_sse(41, "oferta_decyzja", zdarzenie_41), None],
            [_ramka_sse(42, "cv_gotowe", zdarzenie_42), "__CZEKAJ__"],
        ]

        from automat import mcp_agenta, mcp_agenta_klient

        notifs: list[dict] = []
        odebrano = threading.Event()

        def zapisz_powiadomienie(wiad):
            if wiad.get("method") == "notifications/claude/channel":
                notifs.append(wiad)
                if len(notifs) >= 3:
                    odebrano.set()

        klient = mcp_agenta_klient.KlientAPI(self.api.panel_url, AGENT_TOKEN)
        srv = mcp_agenta.SerwerMCP(
            klient, wyslij=zapisz_powiadomienie, wlacz_kanal=True,
            przerwa_start_s=0.05, przerwa_maks_s=0.4,
        )
        self.addCleanup(srv.zatrzymaj)
        self.addCleanup(self.api._stop.set)
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "method": "notifications/initialized"})

        self.assertTrue(self.api.sse_drugie_polaczenie.wait(timeout=3.0), "Kanał nie wznowił zerwanego połączenia SSE")
        self.assertTrue(odebrano.wait(timeout=2.0), f"Za mało powiadomień: {notifs}")

        # 1. Najpierw przyszła pozycja z `czeka` (624/171)
        p0 = notifs[0]["params"]
        self.assertIn("624/171", p0["content"])
        self.assertIn("odpowiedz", p0["content"])
        self.assertEqual(p0["meta"]["zrodlo"], "czeka")
        self.assertEqual(p0["meta"]["oferta"], "624/171")

        # 2. Potem przyszło zdarzenie SSE #41 (624/172, oferta_decyzja)
        p1 = notifs[1]["params"]
        self.assertIn("624/172", p1["content"])
        self.assertIn("oferta_decyzja", p1["content"])
        self.assertIn("odpowiedz", p1["content"])
        self.assertEqual(p1["meta"]["zdarzenie_id"], "41")

        # 3. Po zerwaniu i wznowieniu przyszło zdarzenie SSE #42 (624/172, cv_gotowe)
        p2 = notifs[2]["params"]
        self.assertIn("624/172", p2["content"])
        self.assertIn("cv_gotowe", p2["content"])
        self.assertIn("pokaz_oferte", p2["content"])
        self.assertEqual(p2["meta"]["zdarzenie_id"], "42")

        # Sprawdź nagłówki Last-Event-ID w kolejnych połączeniach SSE:
        # pierwsze użyło ostatnie_zdarzenie_id z `czeka` (40), drugie — 41 ze strumienia SSE
        self.assertGreaterEqual(len(self.api.sse_naglowki), 2)
        self.assertEqual(self.api.sse_naglowki[0]["last_event_id"], "40")
        self.assertEqual(self.api.sse_naglowki[1]["last_event_id"], "41")
        # Każde ponowne połączenie najpierw odpytało `czeka`
        czeka_wywolania = [z for z in self.api.zadania if z["metoda"] == "GET" and z["sciezka"] == "czeka"]
        self.assertGreaterEqual(len(czeka_wywolania), 2)

    def test_rosnaca_przerwa_przy_kolejnych_zerwanach(self):
        from automat import mcp_agenta_kanal, mcp_agenta_klient

        self.api.czeka_odpowiedzi.append((200, {"pozycje": [], "liczba": 0, "ostatnie_zdarzenie_id": 0}))
        self.api.sse_scenariusze = [["__BLAD_503__"], ["__BLAD_503__"], ["__BLAD_503__"], ["__CZEKAJ__"]]

        klient = mcp_agenta_klient.KlientAPI(self.api.panel_url, AGENT_TOKEN)
        przerwy: list[float] = []
        kanal = mcp_agenta_kanal.KanalZdarzen(
            klient,
            lambda _m: None,
            przerwa_start_s=1.0,
            przerwa_maks_s=8.0,
        )

        def _rejestruj_czekanie(sekundy: float) -> bool:
            przerwy.append(sekundy)
            if len(przerwy) >= 3:
                kanal.zatrzymaj()
                return True
            return False

        with mock.patch.object(kanal, "_czekaj", side_effect=_rejestruj_czekanie):
            kanal._petla()

        self.assertEqual(przerwy, [1.0, 2.0, 4.0])

    def test_proces_stdio_python_m_automat_mcp_agenta_dziala_od_konca_do_konca(self):
        self.api.czeka_odpowiedzi.append((
            200,
            {"pozycje": [{"id": "zatrzymana:624/5", "rodzaj": "oferta_zatrzymana", "oferta": "624/5", "tab": 624, "wiersz": 5, "firma": "Gamma", "tytul": "Lead", "powod": "limit czasu"}], "liczba": 1, "ostatnie_zdarzenie_id": 7},
        ))
        self.api.sse_scenariusze = [[
            _ramka_sse(8, "oferta_do_wyboru", {"id": 8, "rodzaj": "oferta_do_wyboru", "tab": 625, "wiersz": 99, "oferta": "625/99", "firma": "Delta", "tytul": "AI Lead"}),
            "__CZEKAJ__",
        ]]

        env = {
            **os.environ,
            "CV_MATCH_PANEL_URL": self.api.panel_url,
            "CV_MATCH_AGENT_TOKEN": AGENT_TOKEN,
            "PYTHONPATH": str(KORZEN),
        }
        proc = subprocess.Popen(
            [sys.executable, "-m", "automat.mcp_agenta"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(KORZEN),
            env=env,
        )
        self.addCleanup(lambda: (proc.kill(), proc.wait()) if proc.poll() is None else None)

        odpowiedzi: queue.Queue[dict] = queue.Queue()

        def _czytaj():
            assert proc.stdout is not None
            for linia in proc.stdout:
                linia = linia.strip()
                if linia:
                    odpowiedzi.put(json.loads(linia))

        threading.Thread(target=_czytaj, daemon=True).start()

        assert proc.stdin is not None
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}) + "\n")
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "co_czeka", "arguments": {}}}) + "\n")
        proc.stdin.flush()

        zebrane = []
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            try:
                zebrane.append(odpowiedzi.get(timeout=0.1))
            except queue.Empty:
                pass
            ids = {m.get("id") for m in zebrane}
            notifs = [m for m in zebrane if m.get("method") == "notifications/claude/channel"]
            if {1, 2}.issubset(ids) and len(notifs) >= 2:
                break

        proc.stdin.close()
        proc.wait(timeout=5.0)
        self.assertEqual(proc.returncode, 0, proc.stderr.read() if proc.stderr else "")

        notifs = [m for m in zebrane if m.get("method") == "notifications/claude/channel"]
        self.assertGreaterEqual(len(notifs), 2, f"Otrzymano: {zebrane}")
        self.assertIn("624/5", notifs[0]["params"]["content"])
        self.assertIn("625/99", notifs[1]["params"]["content"])
        odp_co_czeka = next(m for m in zebrane if m.get("id") == 2)
        self.assertFalse(odp_co_czeka["result"]["isError"])


class TestArchitekturaMCP(unittest.TestCase):
    """Serwer MCP nie czyta plików, bazy faktów ani `stan.db` bezpośrednio."""

    def test_moduly_mcp_nie_importuja_bazy_stanu_ani_teczki(self):
        zakazane = {"sqlite3", "stan", "baza_czytaj", "baza_zapis", "teczka", "oferty_magazyn", "rozstrzygniecia"}
        pliki = sorted((KORZEN / "automat").glob("mcp_agenta*.py"))
        self.assertTrue(pliki, "Brak plików automat/mcp_agenta*.py")
        for p in pliki:
            drzewo = ast.parse(p.read_text(encoding="utf-8"), str(p))
            for wezel in ast.walk(drzewo):
                if isinstance(wezel, ast.Import):
                    for a in wezel.names:
                        czesci = set(a.name.split("."))
                        self.assertFalse(czesci & zakazane, f"{p.name} importuje {a.name}")
                elif isinstance(wezel, ast.ImportFrom):
                    mod = set((wezel.module or "").split("."))
                    nazwy = {a.name for a in wezel.names}
                    self.assertFalse((mod | nazwy) & zakazane, f"{p.name} importuje z {wezel.module}: {nazwy}")


class TestPolecenieMCPWUstawieniach(unittest.TestCase):
    """W Ustawieniach panelu przy tokenie agenta widoczne jest gotowe polecenie do skopiowania."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        pu.kopia_wzorow(kat)
        self.kon = konfiguracja.wczytaj(kat / "automat.toml")
        self.stan = st.Stan(kat / "stan.db")
        self.addCleanup(self.stan.zamknij)
        self.widok = Widok(self.kon, self.stan, strona.znacznik(self.kon["strona.token"]), aktywna=True)

    def test_przy_nowym_tokenie_jest_gotowe_polecenie_z_adresem_i_tokenem(self):
        html = sat.sekcja(self.widok, nowy_token=("asystent", AGENT_TOKEN))
        self.assertIn("claude mcp add", html)
        self.assertIn("CV_MATCH_PANEL_URL=", html)
        self.assertIn(f"/{self.widok.token}", html)
        self.assertIn(f'CV_MATCH_AGENT_TOKEN="{AGENT_TOKEN}"', html)
        self.assertIn("python3 -m automat.mcp_agenta", html)
        self.assertIn("claude --dangerously-load-development-channels server:cv-match", html)
        self.assertNotIn("claude --channels server:cv-match", html)
        self.assertIn("channelsEnabled: true", html)
        self.assertIn("data-kopiuj-cel", html)

    def test_bez_nowego_tokena_szablon_polecenia_nie_ujawnia_sekretu(self):
        _, surowy = agent_tokeny.utworz(self.stan, "staly", ["odczyt"])
        html = sat.sekcja(self.widok)
        self.assertIn("claude mcp add", html)
        self.assertIn("python3 -m automat.mcp_agenta", html)
        self.assertIn("claude --dangerously-load-development-channels server:cv-match", html)
        self.assertNotIn("claude --channels server:cv-match", html)
        self.assertIn("channelsEnabled: true", html)
        self.assertIn("okno potwierdzenia", html)
        self.assertNotIn(surowy, html)

    def test_polecenie_kanalu_i_dokumentacja_uzywaja_flagi_deweloperskiej(self):
        self.assertEqual(
            sat.polecenie_kanalu(),
            "claude --dangerously-load-development-channels server:cv-match",
        )
        tresc = (KORZEN / "docs" / "api-agenta.md").read_text(encoding="utf-8")
        self.assertIn("claude --dangerously-load-development-channels server:cv-match", tresc)
        self.assertIn(
            "tmux new-session -d -s cv-agent 'cd /sciezka/do/cv-match && "
            "claude --dangerously-load-development-channels server:cv-match'",
            tresc,
        )
        # Usługa systemd musi dawać sesji terminal (PTY przez tmux + Type=forking),
        # a nie uruchamiać `claude` bezpośrednio w Type=simple (stdin=/dev/null kończy się kodem 1).
        self.assertIn("```ini", tresc)
        blok_unit = tresc.split("```ini", 1)[1].split("```", 1)[0]
        self.assertIn("Type=forking", blok_unit)
        self.assertNotIn("Type=simple", blok_unit)
        self.assertNotIn("ExecStart=/usr/bin/env claude", blok_unit)
        self.assertIn(
            "ExecStart=/usr/bin/tmux -L cv-agent new-session -d -s cv-agent "
            "'cd /sciezka/do/cv-match && claude --dangerously-load-development-channels server:cv-match'",
            blok_unit,
        )
        self.assertIn("ExecStop=/usr/bin/tmux -L cv-agent kill-session -t cv-agent", blok_unit)
        # Warunki, bez których kanał milczy: okno potwierdzenia przy starcie i polityka Team/Enterprise.
        self.assertIn("tmux attach -t cv-agent", tresc)
        self.assertIn("tmux -L cv-agent attach -t cv-agent", tresc)
        self.assertIn("okno potwierdzenia", tresc)
        self.assertIn("channelsEnabled: true", tresc)
        self.assertIn("blocked by org policy", tresc)
        self.assertNotIn("może wymagać", tresc)


class TestIntegracjaZPrawdziwymSerweremPanelu(unittest.TestCase):
    """Prawdziwy serwer panelu (`serwer_strony`) + `SerwerMCP`: narzędzia, 403/409 i żywy strumień SSE."""

    def setUp(self):
        from automat import baza_cv, serwer_strony

        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        cfg = pu.kopia_wzorow(kat)
        dane_kat = kat / "dane"
        (dane_kat / "baza-nowa" / "00-rdzen").mkdir(parents=True, exist_ok=True)
        (dane_kat / "baza-nowa" / "00-rdzen" / "doswiadczenie.md").write_text(
            "# Doświadczenie\n\n- **SQL** — analiza w BigQuery _(potw. 2026-12-06, rozmowa)_\n",
            encoding="utf-8",
        )
        (dane_kat / baza_cv.NAZWA_PLIKU).write_text("# CV bazowe\n\nDoświadczenie w SQL.\n", encoding="utf-8")

        tekst = (
            cfg.read_text(encoding="utf-8")
            .replace('dane = "dane/przyklad"', f'dane = "{dane_kat}"')
            .replace('tryb = "tylko_proponuje"', 'tryb = "decyduje_sam"')
        )
        cfg.write_text(tekst, encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(cfg))
        self.wyniki = Path(self.kon["sciezki.wyniki"])
        self.srv_http = serwer_strony.zrob_serwer(self.kon, None)
        self.port = self.srv_http.server_address[1]
        self.watek_http = threading.Thread(target=self.srv_http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.watek_http.start()
        self.addCleanup(self.srv_http.server_close)
        self.addCleanup(self.srv_http.shutdown)
        self.stan = st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.wyniki, dane=dane_kat)
        self.addCleanup(self.stan.zamknij)
        self.panel_url = f"http://127.0.0.1:{self.port}/{self.kon['strona.token']}"

    def test_prawdziwe_api_odczyt_bazy_bledy_403_409_i_kanal_sse(self):
        from automat import mcp_agenta, mcp_agenta_klient

        _, tok_odczyt = agent_tokeny.utworz(self.stan, "tylko-odczyt", ["odczyt"])
        _, tok_pelny = agent_tokeny.utworz(self.stan, "pelny", ["odczyt", "decyzje", "baza"])

        # Token bez zakresu `baza` dostaje czytelny błąd 403 po polsku
        srv_ro = mcp_agenta.SerwerMCP(mcp_agenta_klient.KlientAPI(self.panel_url, tok_odczyt), wlacz_kanal=False)
        t403, b403 = srv_ro.wywolaj(
            "zmien_baze",
            {"operacja": "dodaj", "plik": "00-rdzen/doswiadczenie.md", "tresc": "**Python** — testy", "uzasadnienie": "Test."},
        )
        self.assertTrue(b403)
        self.assertIn("403", t403)
        self.assertIn("baza", t403.lower())
        self.assertNotIn("Traceback", t403)

        # Pełny token: odczyt bazy i konflikt 409 przy nieaktualnym skrócie
        gotowy = threading.Event()
        odebrano = threading.Event()
        powiadomienia = []

        def zapisz_powiadomienie(m):
            if m.get("method") == "notifications/claude/channel" and m["params"]["meta"].get("rodzaj") == "cv_gotowe":
                powiadomienia.append(m)
                odebrano.set()

        klient = mcp_agenta_klient.KlientAPI(self.panel_url, tok_pelny)
        otworz_sse = klient.otworz_sse

        def otworz_i_zglos_gotowosc(*args, **kwargs):
            conn, resp = otworz_sse(*args, **kwargs)
            if resp.status == 200:
                gotowy.set()
            return conn, resp

        self.enterContext(mock.patch.object(klient, "otworz_sse", side_effect=otworz_i_zglos_gotowosc))
        srv = mcp_agenta.SerwerMCP(klient, wyslij=zapisz_powiadomienie, wlacz_kanal=True, przerwa_start_s=0.05)
        self.addCleanup(srv.zatrzymaj)
        self.addCleanup(agent_zdarzenia.powiadom)
        self.addCleanup(self.srv_http._stop_sse.set)

        t_baza, b_baza = srv.wywolaj("pokaz_baze", {})
        self.assertFalse(b_baza, t_baza)
        self.assertIn("BigQuery", t_baza)

        t409, b409 = srv.wywolaj(
            "zmien_baze",
            {"operacja": "zastap", "skrot": "nieistniejacy_skrot", "tresc": "**SQL** — nowy", "uzasadnienie": "Test."},
        )
        self.assertTrue(b409)
        self.assertIn("409", t409)
        self.assertNotIn("Traceback", t409)

        # Żywy strumień SSE -> notifications/claude/channel
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
        srv.obsluz_wiadomosc({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertTrue(gotowy.wait(timeout=3), "Serwer nie otworzył strumienia SSE")
        self.stan.przejdz(624, 501, st.WYBRANA, "strona", "wybór")
        self.stan.przejdz(624, 501, st.CV_W_TOKU, "automat", "start")
        self.stan.przejdz(624, 501, st.CV_GOTOWE, "automat", "gotowe")

        self.assertTrue(odebrano.wait(timeout=3), "Brak powiadomienia SSE dla 624/501")
        znalezione = powiadomienia[0]
        self.assertIn("624/501", znalezione["params"]["content"])
        self.assertIn("cv_gotowe", znalezione["params"]["content"])
        self.assertIn("pokaz_oferte", znalezione["params"]["content"])


if __name__ == "__main__":
    unittest.main()
