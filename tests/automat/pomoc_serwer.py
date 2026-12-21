"""Wspólne narzędzia testów serwera strony."""

import http.client
import io
import threading
import unittest
from types import SimpleNamespace

from automat import serwer_strony as sv
from automat import stan as st
from automat import strona, wybor
from pomoc import DZIS, kon, oferta


def get_w_pamieci(kon, sciezka):
    """Obsłuż prawdziwą trasę GET i przechwyć odpowiedź HTTP w buforze."""
    klasa = sv.zrob_handler(kon, AtrapaMagazynu())
    handler = klasa.__new__(klasa)
    handler.rfile = io.BytesIO(f"GET {sciezka} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    handler.wfile = io.BytesIO()
    handler.client_address = ("127.0.0.1", 0)
    handler.handle_one_request()
    handler.wfile.seek(0)
    odpowiedz = http.client.HTTPResponse(SimpleNamespace(makefile=lambda *_: handler.wfile))
    odpowiedz.begin()
    return odpowiedz.status, dict(odpowiedz.getheaders()), odpowiedz.read()


def zadanie_w_pamieci(kon, metoda, sciezka, cialo: bytes = b"", naglowki=None, magazyn=None, tylko_odczyt=False):
    """Dowolne żądanie przez prawdziwą obsługę tras panelu, bez gniazda i portu: (kod, treść, nagłówki)."""
    klasa = sv.zrob_handler(kon, magazyn if magazyn is not None else AtrapaMagazynu(), tylko_odczyt)
    handler = klasa.__new__(klasa)
    linie = [f"{metoda} {sciezka} HTTP/1.1", "Host: localhost", f"Content-Length: {len(cialo)}"]
    linie += [f"{k}: {v}" for k, v in (naglowki or {}).items()]
    handler.rfile = io.BytesIO(("\r\n".join(linie) + "\r\n\r\n").encode() + cialo)
    handler.wfile = io.BytesIO()
    handler.client_address = ("127.0.0.1", 0)
    handler.handle_one_request()
    handler.wfile.seek(0)
    odpowiedz = http.client.HTTPResponse(SimpleNamespace(makefile=lambda *_: handler.wfile))
    odpowiedz.begin()
    return odpowiedz.status, odpowiedz.read().decode(), dict(odpowiedz.getheaders())


def fragment_w_pamieci(kon, sciezka):
    """Wywołaj trasę odświeżania na widoku z bieżącym stanem."""
    from automat import odswiez_trasy
    from automat.strona_widok import Widok

    stan = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    try:
        widok = Widok(kon, stan, strona.znacznik(kon["strona.token"]), True)
        return odswiez_trasy.obsluz(widok, sciezka.split("/"))
    finally:
        stan.zamknij()


def uruchom_w_tle(test, serwer):
    threading.Thread(
        target=serwer.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    ).start()
    test.addCleanup(serwer.server_close)
    test.addCleanup(serwer.shutdown)


class AtrapaMagazynu:
    def __init__(self, blad=None):
        self.zapisy, self.cofniecia, self.blad = [], [], blad

    def ustaw_status(self, tab, wiersz, status, zrodlo):
        if self.blad:
            raise self.blad
        self.zapisy.append((tab, wiersz, status, zrodlo))

    def cofnij_odrzucenie(self, tab, wiersz, zrodlo):
        if self.blad:
            raise self.blad
        self.cofniecia.append((tab, wiersz, zrodlo))


class Podstawa(unittest.TestCase):
    def setUp(self):
        self.kon = kon(1)
        self.stan = st.Stan(":memory:")
        self.addCleanup(self.stan.zamknij)
        o = [
            oferta(id=1, tytul="Marketing Lead"),
            oferta(id=2, tytul="Zła ocena", ocena="50%"),
        ]
        self.stan.zapisz_bieg(wybor.wybierz(o, [], [], self.kon, None, DZIS, 0))
        self.zn = strona.znacznik(self.kon["strona.token"])

    def klik(self, mag, **pola):
        dane = {"znacznik": self.zn, "tab": "625", "wiersz": "1", **pola}
        return sv.obsluz_klik(self.kon, mag, self.stan, dane, DZIS)
