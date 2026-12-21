"""Prawdziwe opisy z magazynu ofert: nagłówki sekcji bez dwukropka stają się `<h3>`."""

import json
import re
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import oferta_tresc as t

FIXTURES = Path(__file__).parent / "fixtures"


class TestPrawdziweOpisyZMagazynu(unittest.TestCase):
    """Opisy 625/2339 i 625/1046 (fixtures/opis-magazyn-*.json): jedna linia tekstu, nagłówki bez dwukropka."""

    def _naglowki(self, plik):
        dane = json.loads((FIXTURES / plik).read_text(encoding="utf-8"))
        return re.findall(r"<h3>(.*?)</h3>", t.tresc(dane["opis"]), re.S)

    def test_harza_naglowki_jako_h3(self):
        naglowki = self._naglowki("opis-magazyn-625-2339.json")
        for naglowek in ("About Us", "The Role", "What You Will Own"):
            self.assertIn(naglowek, naglowki)

    def test_beyondcreator_naglowki_jako_h3(self):
        naglowki = self._naglowki("opis-magazyn-625-1046.json")
        for naglowek in ("The work", "Show us something you built"):
            self.assertIn(naglowek, naglowki)

    def test_zwykle_zdanie_z_the_work_nie_dzieli(self):
        html = t.tresc("Done. The work is hard and long.")
        self.assertEqual(html.count("<p>"), 1)
        self.assertNotIn("<h3>", html)
