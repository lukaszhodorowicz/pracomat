"""Prawdziwe opisy z magazynu: sekcje pracuj.pl pisane małą literą i nagłówek ze strzałką stają się `<h3>` i `<ul><li>`."""

import json
import re
import unittest
from html import unescape
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import oferta_tresc as t

FIXTURES = Path(__file__).parent / "fixtures"


def _naglowki(plik):
    dane = json.loads((FIXTURES / plik).read_text(encoding="utf-8"))
    return [unescape(h) for h in re.findall(r"<h3>(.*?)</h3>", t.tresc(dane["opis"]), re.S)]


class TestNaglowkiPrzedMalaLitera(unittest.TestCase):
    """625/224 (pracuj.pl): po nagłówku bez dwukropka treść sekcji zaczyna się małą literą."""

    def test_sekcje_pracuj_jako_naglowki_h3(self):
        naglowki = _naglowki("opis-magazyn-625-224.json")
        for naglowek in (
            "Opis stanowiska",
            "Twój zakres obowiązków",
            "Nasze wymagania",
            "To oferujemy",
        ):
            with self.subTest(naglowek=naglowek):
                self.assertIn(naglowek, naglowki)

    def test_naglowek_ze_strzalka_daje_h3_i_liste(self):
        dane = json.loads((FIXTURES / "opis-magazyn-625-404.json").read_text(encoding="utf-8"))
        html = t.tresc(dane["opis"])
        naglowki = [unescape(h) for h in re.findall(r"<h3>(.*?)</h3>", html, re.S)]
        punkty = [unescape(li) for li in re.findall(r"<li>(.*?)</li>", html, re.S)]
        self.assertIn("What You'll Do", naglowki)
        self.assertIn("What We're Looking For", naglowki)
        self.assertGreaterEqual(len(punkty), 8)


if __name__ == "__main__":
    unittest.main()
