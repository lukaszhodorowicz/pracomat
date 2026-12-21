"""Testy klienta HTTP czujki: odczekania po błędach, blokada 429, ściana logowania, 404 jako pusta treść, odstęp między zapytaniami."""

import io
import unittest
import urllib.error

from atrapy import KORZEN  # noqa: F401 — ustawia ścieżkę
from czujka.http import BladHttp, Blokada, Http


class Odp(io.BytesIO):
    def __init__(self, tresc: str, adres: str = "https://x.test/"):
        super().__init__(tresc.encode())
        self._adres = adres

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def geturl(self):
        return self._adres


def blad(kod: int):
    return urllib.error.HTTPError("https://x.test/", kod, "x", {}, None)


class AtrapaOtworz:
    def __init__(self, *odpowiedzi):
        self.odpowiedzi = list(odpowiedzi)
        self.wywolania = []

    def __call__(self, zapytanie, timeout=None):
        self.wywolania.append(zapytanie)
        o = self.odpowiedzi.pop(0)
        if isinstance(o, Exception):
            raise o
        return o


def klient(*odp, odstep=0.0):
    spij = []
    http = Http(odstep_s=odstep, otworz=AtrapaOtworz(*odp), spij=spij.append, zegar=lambda: 0.0)
    return http, spij


class TestHttp(unittest.TestCase):
    def test_zwraca_tresc_i_liczy_zapytania(self):
        http, _ = klient(Odp("ok"))
        self.assertEqual(http.tekst("https://x.test/a"), "ok")
        self.assertEqual(http.licznik["zapytania"], 1)

    def test_odczekania_po_429_i_sukces_w_trzeciej_probie(self):
        http, spij = klient(blad(429), blad(429), Odp("wreszcie"))
        self.assertEqual(http.tekst("https://x.test/a", odczekania=(30, 60)), "wreszcie")
        self.assertEqual([s for s in spij if s], [30, 60])
        self.assertEqual(http.licznik["bledy_http"], 2)

    def test_blokada_gdy_wszystkie_proby_to_429(self):
        http, _ = klient(blad(429), blad(429))
        with self.assertRaises(Blokada):
            http.tekst("https://x.test/a", odczekania=(5,))

    def test_blad_5xx_to_blad_http_nie_blokada(self):
        http, _ = klient(blad(500))
        with self.assertRaises(BladHttp):
            http.tekst("https://x.test/a")

    def test_trwale_4xx_nie_ponawiaja(self):
        for kod in (400, 404, 410):
            with self.subTest(kod=kod):
                http, spij = klient(blad(kod), Odp("nie powinno pójść"))
                with self.assertRaises(BladHttp):
                    http.tekst("https://x.test/a", odczekania=(15, 45))
                self.assertEqual(http.licznik["zapytania"], 1)
                self.assertEqual([s for s in spij if s], [])

    def test_5xx_i_blad_sieci_ponawiaja(self):
        for pierwsza in (blad(500), blad(503), urllib.error.URLError("brak sieci")):
            with self.subTest(pierwsza=pierwsza):
                http, spij = klient(pierwsza, Odp("ok"))
                self.assertEqual(http.tekst("https://x.test/a", odczekania=(15, 45)), "ok")
                self.assertEqual(http.licznik["zapytania"], 2)
                self.assertEqual([s for s in spij if s], [15])

    def test_404_jako_pusta_tresc_tylko_na_zadanie(self):
        http, _ = klient(blad(404))
        self.assertEqual(http.tekst("https://x.test/a", puste_404=True), "")
        http, _ = klient(blad(404))
        with self.assertRaises(BladHttp):
            http.tekst("https://x.test/a")

    def test_sciana_logowania_liczy_sie_jak_blokada(self):
        sciana = Odp("<html>authwall</html>", "https://www.linkedin.com/authwall?x=1")
        http, _ = klient(sciana)
        with self.assertRaises(Blokada):
            http.tekst("https://x.test/a", odrzuc=lambda adres, tresc: "authwall" in adres)
        self.assertEqual(http.licznik["blokady"], 1)

    def test_blad_sieci_to_blad_http(self):
        http, _ = klient(urllib.error.URLError("brak sieci"))
        with self.assertRaises(BladHttp):
            http.tekst("https://x.test/a")

    def test_json_i_wysylanie_json_jako_post(self):
        http, _ = klient(Odp('{"a": 1}'))
        self.assertEqual(http.json("https://x.test/a", dane_json={"q": 1}), {"a": 1})
        zapytanie = http._otworz.wywolania[0]
        self.assertEqual(zapytanie.data, b'{"q": 1}')
        self.assertEqual(zapytanie.get_header("Content-type"), "application/json")

    def test_odpowiedz_nie_jest_json(self):
        http, _ = klient(Odp("<html>"))
        with self.assertRaises(BladHttp):
            http.json("https://x.test/a")

    def test_odstep_miedzy_zapytaniami_do_jednego_hosta(self):
        czas = iter([0.0, 0.0, 0.5, 0.5])
        spij = []
        http = Http(odstep_s=2.0, otworz=AtrapaOtworz(Odp("1"), Odp("2")), spij=spij.append, zegar=lambda: next(czas))
        http.tekst("https://x.test/a")
        http.tekst("https://x.test/b")
        self.assertEqual(spij, [1.5])


if __name__ == "__main__":
    unittest.main()
