"""Treść ogłoszenia na stronie oferty: bez dopisków automatu, nagłówki `<h3>`, listy `<ul><li>`, akapity `<p>`, tekst po `escape`."""

import json
import re
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import oferta_tresc as t
from czujka.zrodla import remoteok

FIXTURES = Path(__file__).parent / "fixtures"
REMOTEOK_FIXTURE = FIXTURES.parents[1] / "czujka" / "fixtures" / "remoteok.json"


class TestTresc(unittest.TestCase):
    def test_ucina_dopisek_automatu(self):
        html = t.tresc(
            "Opis roli.\n\n[DOCIĄGNIĘTE 3b 2026-11-07, próba 1]: Nie, hybryda."
        )
        self.assertIn("Opis roli.", html)
        self.assertNotIn("DOCIĄGNIĘTE", html)
        self.assertNotIn("hybryda", html)

    def test_punkty_w_osobnych_liniach(self):
        html = t.tresc("Obowiązki: pisanie · testy · wdrożenia")
        self.assertIn("<h3>Obowiązki</h3><ul><li>pisanie</li><li>testy</li><li>wdrożenia</li></ul>", html)

    def test_akapity_z_pustych_linii(self):
        html = t.tresc("Pierwszy akapit.\n\nDrugi akapit.")
        self.assertEqual(html.count("<p>"), 2)

    def test_zabezpieczenie_przed_html(self):
        html = t.tresc('Rola <script>alert(1)</script> i <a href="x">link</a> & więcej')
        self.assertNotIn("<script>", html)
        self.assertNotIn('<a href="x">', html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&amp; więcej", html)

    def test_pusta_tresc(self):
        for opis in ("", "   ", None, "[DOCIĄGNIĘTE 3b]: tylko dopisek"):
            self.assertIn(
                "Treść tego ogłoszenia nie została pobrana.", t.tresc(opis), repr(opis)
            )

    def test_prawdziwy_opis_z_magazynu_daje_kazdy_naglowek_i_punkty(self):
        opis = (FIXTURES / "opis-pracuj.txt").read_text(encoding="utf-8")
        html = t.tresc(opis)
        self.assertNotIn("DOCIĄGNIĘTE", html)
        akapity = re.findall(r"<p>(.*?)</p>", html, re.S)
        naglowki = re.findall(r"<h3>(.*?)</h3>", html, re.S)
        for meta in (
            "Miejsce pracy:",
            "Tryb pracy:",
            "Praca w pełni zdalna:",
            "Poziom stanowiska:",
            "Rodzaj umowy:",
        ):
            self.assertTrue(
                any(a.startswith(meta) for a in akapity),
                f"Brak metadanych {meta!r} na początku akapitu w: {akapity}",
            )
        for sekcja in (
            "O projekcie",
            "Twój zakres obowiązków",
            "Nasze wymagania",
            "Mile widziane",
            "Technologie wymagane",
            "Technologie mile widziane",
            "Organizacja pracy",
            "Praktyki rozwoju",
            "To oferujemy",
            "Benefity",
            "Etapy rekrutacji",
            "O firmie",
        ):
            self.assertIn(sekcja, naglowki)
        self.assertIn(
            "<li>projektowanie i wdrażanie przepływów pracy w n8n</li><li>budowanie agentów AI w Pythonie</li>",
            html,
        )

    def test_angielskie_naglowki_bez_dwukropka_jako_h3(self):
        opis = (
            "Great company building AI tools. "
            "Who We're Looking For AI Consultant with experience. "
            "Key Responsibilities Design agent workflows. "
            "Required Skills & Competencies Python and APIs."
        )
        html = t.tresc(opis)
        self.assertEqual(
            re.findall(r"<h3>(.*?)</h3>", html, re.S),
            [
                "Who We&#x27;re Looking For",
                "Key Responsibilities",
                "Required Skills &amp; Competencies",
            ],
        )
        self.assertEqual(len(re.findall(r"<p>(.*?)</p>", html, re.S)), 4)

    def test_male_litery_w_srodku_zdania_nie_dziela_akapitu(self):
        opis = "Szukamy osoby do zespołu. Doświadczenie w AI będzie mile widziane w codziennej pracy."
        html = t.tresc(opis)
        self.assertEqual(html.count("<p>"), 1)
        self.assertNotIn("<h3>", html)

    def test_wielowyrazowe_naglowki_z_dwukropkiem_nie_sa_rozrywane_w_srodku(self):
        opis = (
            "Intro. "
            "Key Responsibilities: Design workflows. "
            "Required Qualifications: Python. "
            "Benefits & Perks: Remote work. "
            "Nasze Wymagania: SQL."
        )
        html = t.tresc(opis)
        self.assertEqual(
            re.findall(r"<h3>(.*?)</h3>", html, re.S),
            [
                "Key Responsibilities",
                "Required Qualifications",
                "Benefits &amp; Perks",
                "Nasze Wymagania",
            ],
        )
        self.assertEqual(
            re.findall(r"<p>(.*?)</p>", html, re.S),
            ["Intro.", "Design workflows.", "Python.", "Remote work.", "SQL."],
        )

    def test_remoteok_naglowek_w_tagu_html_nie_dzieli_sie_w_srodku(self):
        dane = json.loads(REMOTEOK_FIXTURE.read_text(encoding="utf-8"))
        rekord = next(r for r in dane if str(r.get("id")) == "1137680")
        wiersz = remoteok.wiersz(rekord)
        html = t.tresc(wiersz["opis"])
        self.assertIn("<h3>Key Responsibilities</h3>", html)
        self.assertNotIn("Key</h3><h3>Responsibilities", html)
        self.assertNotIn("Key</p><p>Responsibilities", html)


if __name__ == "__main__":
    unittest.main()
