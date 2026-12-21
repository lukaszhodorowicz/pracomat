"""Prawdziwy opis 625/2339: każda sekcja, także wymagania i benefity, ma nagłówek `<h3>`."""

import json
import re
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import oferta_tresc as t

FIXTURES = Path(__file__).parent / "fixtures"

NAGLOWKI_HARZA = (
    "About Us",
    "The Role",
    "What You Will Own",
    "Requirements What We Are Looking For",
    "Benefits What We Offer",
)


class TestWszystkieSekcjeHarza(unittest.TestCase):
    def test_kazdy_naglowek_jako_h3(self):
        dane = json.loads((FIXTURES / "opis-magazyn-625-2339.json").read_text(encoding="utf-8"))
        naglowki = re.findall(r"<h3>(.*?)</h3>", t.tresc(dane["opis"]), re.S)
        for naglowek in NAGLOWKI_HARZA:
            with self.subTest(naglowek=naglowek):
                self.assertIn(naglowek, dane["opis"])
                self.assertIn(naglowek, naglowki)
        self.assertEqual(naglowki, list(NAGLOWKI_HARZA))

    def test_zdanie_z_what_we_offer_w_srodku_nie_dzieli(self):
        html = t.tresc("We like Benefits What We Offer is nice.")
        self.assertEqual(html.count("<p>"), 1)
        self.assertNotIn("<h3>", html)


if __name__ == "__main__":
    unittest.main()
