"""Testy prawdziwego serwera HTTP strony: token, znacznik, przekierowania, czytanie treści żądania, tryb --na-sucho."""

import http.client
import re
import socket
import threading
import unittest
import urllib.parse

from automat import serwer_strony as sv
from automat import stan as st
from pomoc_serwer import AtrapaMagazynu, Podstawa


class TestHttp(Podstawa):
    """Prawdziwy serwer na porcie wybranym przez system; stan w pliku, bo każde żądanie otwiera własne połączenie."""

    def setUp(self):
        super().setUp()
        import tempfile
        from pathlib import Path

        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        plik = Path(t.name) / "stan.db"
        self.kon.dane["sciezki"]["stan_db"] = str(plik)
        s = st.Stan(plik)
        s.zapisz_bieg(self.stan.ostatni_bieg()["wynik"])
        s.zamknij()
        self.mag = AtrapaMagazynu()
        self.serwer = sv.zrob_serwer(self.kon, self.mag)
        self.port = self.serwer.server_address[1]
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)

    def zadanie(self, metoda, sciezka, cialo=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        naglowki = (
            {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
        )
        c.request(
            metoda, sciezka, urllib.parse.urlencode(cialo) if cialo else None, naglowki
        )
        r = c.getresponse()
        return r.status, r.read().decode(), dict(r.getheaders())

    def test_zly_token_to_404_dla_get_i_post(self):
        self.assertEqual(self.zadanie("GET", "/zly-token/")[0], 404)
        self.assertEqual(self.zadanie("GET", "/")[0], 404)
        self.assertEqual(
            self.zadanie("POST", "/zly-token/klik", {"akcja": "napisz"})[0], 404
        )
        self.assertEqual(self.mag.zapisy, [])

    def test_dobry_token_zwraca_strone_z_naglowkami_bezpieczenstwa(self):
        kod, tresc, nag = self.zadanie("GET", "/tajny-token-strony-testowy-01/")
        self.assertEqual(kod, 200)
        self.assertIn("Masz dziś 0 spraw do załatwienia", tresc)
        self.assertIn("Od wczoraj automat przejrzał", tresc)
        self.assertIn("<strong>Starsze niż wczoraj:</strong> 1 oferta</div>", tresc)
        self.assertEqual(nag["Referrer-Policy"], "no-referrer")
        self.assertIn("img-src 'self'", nag["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", nag["Content-Security-Policy"])
        self.assertEqual(nag["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", nag["Content-Security-Policy"])

    def test_post_ze_zlym_tokenem_z_trescia_nie_zrywa_polaczenia_wiele_razy(self):
        """KB1: serwer czyta treść przed odpowiedzią; bez tego Python 3.13 dawał ConnectionResetError."""
        for _ in range(10):
            kod, _, _ = self.zadanie("POST", "/zly-token/klik", {"akcja": "napisz", "tab": "625", "wiersz": "1", "znacznik": "x"})
            self.assertEqual(kod, 404)
            kod, _, _ = self.zadanie("POST", "/zly-token/", {"a": "b" * 500})
            self.assertEqual(kod, 404)
            kod, _, _ = self.zadanie("POST", "/tajny-token-strony-testowy-01/klik", {"akcja": "napisz", "znacznik": "zly"})
            self.assertEqual(kod, 403)

    def test_serwer_odpowiada_dopiero_po_przeczytaniu_tresci_zadania(self):
        """KB1, deterministycznie: nagłówki z Content-Length, treść dochodzi później; odpowiedź ma przyjść po niej.

        Stary kod odsyłał 404 od razu, bez czytania treści (zrywało połączenie na Pythonie 3.13).
        """
        trescpola = b"akcja=napisz&tab=625"
        for sciezka, oczekiwany in (("/zly-token/klik", "404"), ("/tajny-token-strony-testowy-01/klik", "403")):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
                s.sendall(
                    f"POST {sciezka} HTTP/1.1\r\nHost: x\r\nContent-Type: application/x-www-form-urlencoded\r\n"
                    f"Content-Length: {len(trescpola)}\r\n\r\n".encode()
                )
                s.settimeout(0.4)
                with self.assertRaises(TimeoutError, msg=f"{sciezka}: odpowiedź przed treścią żądania"):
                    s.recv(4096)
                s.settimeout(5)
                s.sendall(trescpola)
                self.assertIn(oczekiwany, s.recv(4096).split(b"\r\n")[0].decode())

    def test_get_tokenu_bez_ukosnika_przekierowuje_na_adres_z_ukosnikiem(self):
        kod, _, nag = self.zadanie("GET", "/tajny-token-strony-testowy-01")
        self.assertEqual(kod, 303)
        self.assertEqual(nag["Location"], "/tajny-token-strony-testowy-01/")
        self.assertEqual(self.zadanie("GET", "/zly-token")[0], 404)

    def test_formularz_na_stronie_trafia_po_przekierowaniu_na_adres_klik(self):
        _, tresc, _ = self.zadanie("GET", "/tajny-token-strony-testowy-01/")
        self.assertIn('action="klik"', tresc)  # względne: działa pod /<token>/, dlatego GET bez ukośnika przekierowuje

    def test_inna_sciezka_pod_dobrym_tokenem_to_404(self):
        self.assertEqual(self.zadanie("GET", "/tajny-token-strony-testowy-01/cokolwiek")[0], 404)
        self.assertEqual(self.zadanie("POST", "/tajny-token-strony-testowy-01/")[0], 404)

    def test_post_bez_znacznika_403_a_z_znacznikiem_przekierowuje(self):
        sc = "/tajny-token-strony-testowy-01/klik"
        self.assertEqual(
            self.zadanie("POST", sc, {"akcja": "napisz", "tab": "625", "wiersz": "1"})[
                0
            ],
            403,
        )
        kod, _, nag = self.zadanie(
            "POST",
            sc,
            {"akcja": "napisz", "tab": "625", "wiersz": "1", "znacznik": self.zn},
        )
        self.assertEqual(kod, 303)
        self.assertEqual(
            nag["Location"], "/tajny-token-strony-testowy-01/oferta/625/1"
        )  # skutek 3: po „Napisz CV” strona oferty z postępem pisania, nie pulpit
        # W1: sekcji „CV w pisaniu” na /oferty już nie ma (ani na Pulpicie); stan pokazuje strona oferty z przekierowania
        kod, tresc, _ = self.zadanie("GET", "/tajny-token-strony-testowy-01/oferty")
        self.assertNotIn("CV w pisaniu (1)", tresc)
        kod, tresc, _ = self.zadanie("GET", "/tajny-token-strony-testowy-01/oferta/625/1")
        self.assertEqual(kod, 200)
        self.assertIn("Wybrana, pisanie CV zacznie się wkrótce", tresc)


class TestSerwerNaSucho(Podstawa):
    """KD2: `serwuj --na-sucho` nie zapisuje do stan.db i nie tworzy go."""

    def test_post_napisz_w_trybie_na_sucho_to_403_i_plik_stan_db_nie_powstaje(self):
        import tempfile
        from pathlib import Path

        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        plik = Path(t.name) / "nie-ma" / "stan.db"
        self.kon.dane["sciezki"]["stan_db"] = str(plik)
        mag = AtrapaMagazynu()
        serwer = sv.zrob_serwer(self.kon, mag, tylko_odczyt=True)
        threading.Thread(target=serwer.serve_forever, daemon=True).start()
        self.addCleanup(serwer.server_close)
        self.addCleanup(serwer.shutdown)
        port = serwer.server_address[1]

        def zadanie(metoda, sciezka, cialo=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            naglowki = {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
            c.request(metoda, sciezka, urllib.parse.urlencode(cialo) if cialo else None, naglowki)
            r = c.getresponse()
            return r.status, r.read().decode()

        kod, tresc = zadanie("GET", "/tajny-token-strony-testowy-01/")
        self.assertEqual(kod, 200)
        self.assertEqual(re.findall(r"<script[^>]*>", tresc), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", tresc)
        kod, _ = zadanie("POST", "/tajny-token-strony-testowy-01/klik",
                         {"akcja": "napisz", "tab": "625", "wiersz": "1", "znacznik": self.zn})
        self.assertEqual(kod, 403)
        self.assertFalse(plik.exists())
        self.assertFalse(plik.parent.exists())
        self.assertEqual(mag.zapisy, [])


if __name__ == "__main__":
    unittest.main()
