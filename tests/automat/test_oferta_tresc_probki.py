"""Testy formatowania treści ogłoszeń na >= 10 prawdziwych próbkach z różnych portali oraz „Dlaczego pasuje”."""

from __future__ import annotations

import json
import re
import unittest
from html import unescape
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import dzis_szczegoly, oferta_tresc as t
from automat.strona_widok import Widok
from czujka.zrodla import remoteok

FIXTURES = Path(__file__).parent / "fixtures"
CZUJKA_FIXTURES = FIXTURES.parents[1] / "czujka" / "fixtures"


def _naglowki(html: str) -> list[str]:
    return [unescape(h) for h in re.findall(r"<h3>(.*?)</h3>", html, re.S)]


def _punkty(html: str) -> list[str]:
    return [unescape(li) for li in re.findall(r"<li>(.*?)</li>", html, re.S)]


def _akapity(html: str) -> list[str]:
    return [unescape(p) for p in re.findall(r"<p>(.*?)</p>", html, re.S)]


class TestProbkiZPortali(unittest.TestCase):
    """Co najmniej 10 prawdziwych opisów z 5 portali: LinkedIn, Pracuj.pl, RemoteOK, Just Join IT, forum n8n."""

    def test_szesc_probek_z_opisy_portale_json(self):
        probki = json.loads((FIXTURES / "opisy-portale.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(probki), 6)
        portale = {p["portal"] for p in probki}
        self.assertTrue({"LinkedIn", "Pracuj.pl", "Just Join IT", "forum n8n"} <= portale)

        for p in probki:
            with self.subTest(probka=p["id"], portal=p["portal"]):
                html = t.tresc(p["opis"])
                h3 = _naglowki(html)
                li = _punkty(html)
                for ocz in p["oczekiwane_naglowki"]:
                    self.assertTrue(
                        any(h.casefold() == ocz.casefold() for h in h3),
                        f"{p['id']}: brak <h3>{ocz}</h3> w {h3}",
                    )
                if p.get("min_punktow", 0) > 0:
                    self.assertIn("<ul>", html, f"{p['id']}: brak listy <ul>")
                    self.assertGreaterEqual(
                        len(li), p["min_punktow"], f"{p['id']}: za mało <li> ({len(li)}): {li}"
                    )

    def test_istniejace_probki_pracuj_linkedin_n8n_remoteok(self):
        # 7. Pracuj.pl: opis-pracuj.txt
        html_pracuj = t.tresc((FIXTURES / "opis-pracuj.txt").read_text(encoding="utf-8"))
        self.assertNotIn("DOCIĄGNIĘTE", html_pracuj)
        h3_pracuj = _naglowki(html_pracuj)
        for nag in ("O projekcie", "Twój zakres obowiązków", "Nasze wymagania", "Mile widziane", "To oferujemy", "O firmie"):
            self.assertIn(nag, h3_pracuj)
        self.assertGreaterEqual(len(_punkty(html_pracuj)), 15)

        # 8. Pracuj.pl: opis-magazyn-625-224.json (nagłówki przed małą literą)
        opis_224 = json.loads((FIXTURES / "opis-magazyn-625-224.json").read_text(encoding="utf-8"))["opis"]
        h3_224 = _naglowki(t.tresc(opis_224))
        for nag in ("Opis stanowiska", "Twój zakres obowiązków", "Nasze wymagania", "To oferujemy"):
            self.assertIn(nag, h3_224)

        # 9. LinkedIn: opis-magazyn-625-2339.json (długie bloki + 5 sekcji)
        opis_2339 = json.loads((FIXTURES / "opis-magazyn-625-2339.json").read_text(encoding="utf-8"))["opis"]
        html_2339 = t.tresc(opis_2339)
        h3_2339 = _naglowki(html_2339)
        for nag in (
            "About Us",
            "The Role",
            "What You Will Own",
            "Requirements What We Are Looking For",
            "Benefits What We Offer",
        ):
            self.assertIn(nag, h3_2339)
        # Długie bloki prozy podzielone na akapity (więcej <p> niż 5 sekcji)
        self.assertGreater(len(_akapity(html_2339)), 5)

        # 10. LinkedIn: opis-magazyn-625-404.json (nagłówki + punktory →)
        opis_404 = json.loads((FIXTURES / "opis-magazyn-625-404.json").read_text(encoding="utf-8"))["opis"]
        html_404 = t.tresc(opis_404)
        h3_404 = _naglowki(html_404)
        self.assertIn("What You'll Do", h3_404)
        self.assertIn("What We're Looking For", h3_404)
        self.assertIn("Compensation", h3_404)
        self.assertGreaterEqual(len(_punkty(html_404)), 8)

        # 11. forum n8n: opis-magazyn-625-1046.json
        opis_1046 = json.loads((FIXTURES / "opis-magazyn-625-1046.json").read_text(encoding="utf-8"))["opis"]
        h3_1046 = _naglowki(t.tresc(opis_1046))
        self.assertIn("The work", h3_1046)
        self.assertIn("Show us something you built", h3_1046)

        # 12. RemoteOK: remoteok.json id=1137680 (HTML z <p><strong>...</strong></p>)
        rok1 = json.loads((CZUJKA_FIXTURES / "remoteok.json").read_text(encoding="utf-8"))
        rek1 = next(r for r in rok1 if str(r.get("id")) == "1137680")
        html_rok1 = t.tresc(remoteok.wiersz(rek1)["opis"])
        h3_rok1 = _naglowki(html_rok1)
        self.assertIn("About Us", h3_rok1)
        self.assertIn("Position Overview", h3_rok1)
        self.assertIn("Key Responsibilities", h3_rok1)
        self.assertNotIn("Key</h3><h3>Responsibilities", html_rok1)

        # 13. RemoteOK: remoteok-2026-12.json id=1138360 (HTML z <h2> i <ul><li>)
        rok2 = json.loads((CZUJKA_FIXTURES / "remoteok-2026-12.json").read_text(encoding="utf-8"))
        rek2 = next(r for r in rok2 if str(r.get("id")) == "1138360")
        html_rok2 = t.tresc(remoteok.wiersz(rek2)["opis"])
        self.assertTrue(len(_naglowki(html_rok2)) >= 2, _naglowki(html_rok2))
        self.assertGreaterEqual(len(_punkty(html_rok2)), 3)


class TestRegulyFormatowania(unittest.TestCase):
    def test_rozne_punktory_daja_liste_ul_li(self):
        tekst = (
            "Wymagania:\n"
            "- Python i SQL\n"
            "- REST API\n\n"
            "Oferujemy:\n"
            "* 100% zdalnie\n"
            "* Budżet szkoleniowy\n\n"
            "Etapy rekrutacji:\n"
            "1. Rozmowa wstępna\n"
            "2. Zadanie praktyczne\n"
            "3. Spotkanie z zespołem"
        )
        html = t.tresc(tekst)
        self.assertEqual(_naglowki(html), ["Wymagania", "Oferujemy", "Etapy rekrutacji"])
        self.assertEqual(html.count("<ul>"), 3)
        self.assertEqual(
            _punkty(html),
            [
                "Python i SQL",
                "REST API",
                "100% zdalnie",
                "Budżet szkoleniowy",
                "Rozmowa wstępna",
                "Zadanie praktyczne",
                "Spotkanie z zespołem",
            ],
        )

    def test_zdania_sklejone_bez_spacji_po_kropce_dzielone_na_punkty(self):
        tekst = (
            "Responsibilities:\n"
            "Collaborate with engineering teams.You will design APIs.Build automated tests."
        )
        html = t.tresc(tekst)
        self.assertEqual(_naglowki(html), ["Responsibilities"])
        self.assertEqual(
            _punkty(html),
            [
                "Collaborate with engineering teams.",
                "You will design APIs.",
                "Build automated tests.",
            ],
        )

    def test_dlugi_blok_bez_nowych_linii_dzielony_na_akapity(self):
        zdania = [
            f"This is sentence number {i} describing how our distributed engineering team builds scalable AI workflows for clients."
            for i in range(1, 9)
        ]
        html = t.tresc(" ".join(zdania))
        self.assertGreaterEqual(len(_akapity(html)), 2)

    def test_naglowki_w_pliku_danych_a_nie_w_kodzie(self):
        # Decyzja D-2026-12-01-01: żadne słowo nagłówka nie jest wpisane na sztywno w kod Pythona.
        for nazwa in ("oferta_tresc.py", "oferta_tresc_reguly.py", "oferta_tresc_punkty.py"):
            sciezka = pomoc.KORZEN / "automat" / nazwa
            if not sciezka.is_file():
                continue
            kod = sciezka.read_text(encoding="utf-8")
            for zakazane in ("Requirements", "Responsibilities", "Wymagania", "Oferujemy", "Benefits"):
                self.assertNotIn(zakazane, kod, f"{nazwa} zawiera na sztywno słowo {zakazane!r}")

    def test_xss_w_html_i_w_zwyklym_tekscie_zawsze_escapowany(self):
        for tekst in (
            'Rola <script>alert(1)</script> i <a href="x">link</a> & więcej',
            '<p>Opis <script>alert(1)</script></p><ul><li>Item <img src=x onerror=alert(1)></li></ul>',
            '&#2;H&#3;Podszyty nagłówek &lt;script&gt;alert(1)&lt;/script&gt;',
        ):
            html = t.tresc(tekst)
            self.assertNotIn("<script>", html)
            self.assertNotIn("<img", html)
            self.assertIn("&lt;script&gt;", html)
            self.assertNotIn("<h3>Podszyty nagłówek", html)

    def test_samodzielny_naglowek_w_linii_z_nowymi_liniami_daje_h3(self):
        tekst = (
            "About us\n"
            "We build things.\n\n"
            "Requirements\n"
            "- Python\n"
            "- SQL\n\n"
            "🔹 Benefits\n"
            "- Remote"
        )
        html = t.tresc(tekst)
        self.assertEqual(_naglowki(html), ["About us", "Requirements", "Benefits"])
        self.assertIn("<p>We build things.</p>", html)
        self.assertEqual(html.count("<ul>"), 2)
        self.assertEqual(_punkty(html), ["Python", "SQL", "Remote"])

    def test_skrot_wielkimi_literami_pod_naglowkiem_nie_jest_naglowkiem(self):
        tekst = "Wymagania\nPython\nSQL\nAWS\nREST\n\nOferujemy\nZdalna praca"
        html = t.tresc(tekst)
        self.assertEqual(_naglowki(html), ["Wymagania", "Oferujemy"])
        self.assertNotIn("<h3>SQL</h3>", html)
        self.assertNotIn("<h3>AWS</h3>", html)
        self.assertNotIn("<h3>REST</h3>", html)
        self.assertIn("<p>SQL</p>", html)

    def test_encje_html_w_tekscie_bez_tagow_blokowych_sa_dekodowane(self):
        tekst = "Who we are&nbsp;\nWe build &amp; scale products&rsquo; pipelines.&nbsp;\n\nRequirements&nbsp;\n- Python"
        html = t.tresc(tekst)
        self.assertNotIn("&nbsp;", html)
        self.assertNotIn("&amp;nbsp;", html)
        self.assertNotIn("&amp;amp;", html)
        self.assertNotIn("&rsquo;", html)
        self.assertEqual(_naglowki(html), ["Who we are", "Requirements"])
        self.assertIn("We build &amp; scale products’ pipelines.", html)

    def test_numeracja_porzadkowa_w_zdaniu_nie_tworzy_listy(self):
        tekst = "Start: 1. stycznia 2027 lub 2. lutego."
        html = t.tresc(tekst)
        self.assertNotIn("<ul>", html)
        self.assertNotIn("<li>", html)
        self.assertIn("<p>Start: 1. stycznia 2027 lub 2. lutego.</p>", html)


class TestDlaczegoPasujeWspolneReguly(unittest.TestCase):
    def test_dlaczego_pasuje_w_szczegolach_dzis_i_na_ekranie_oferty_uzywa_wspolnego_formatowania(self):
        from automat import stan as st

        powod = (
            "Rola łączy automatyzację procesów i pracę z danymi.\n"
            "CYTAT: Remote within the EU\n\n"
            "Ocena: Rdzeń roli pokryty praktyką w automatyzacji.; "
            "Integracje API i webhooki potwierdzone w projektach.; "
            "Angielski B2+ spełnia wymagania <script>x</script>."
        )
        kon = pomoc.kon(2)
        s = st.Stan(":memory:", 2)
        self.addCleanup(s.zamknij)
        w = Widok(kon, s, "zn")
        oferta = {
            "tab": 625,
            "id": 99,
            "tytul": "Automation Engineer",
            "firma": "NordicTech",
            "portal": "linkedin",
            "dzien": "2026-12-01",
            "ocena_num": 88.0,
            "rodzaj": "kolejka",
            "stan": st.NOWA,
            "teczka": None,
            "lokalizacja": "Polska",
            "work_mode": "Zdalnie",
            "salary": "",
            "powod_odsiewu": powod,
            "triaz": "KANDYDAT",
            "url": "https://example.test/job/99",
        }

        html_dzis = dzis_szczegoly.szczegoly_oferty(w, oferta)

        self.assertIn("<h3>Ocena</h3>", html_dzis)
        self.assertIn("<ul><li>", html_dzis)
        self.assertIn("Rdzeń roli pokryty praktyką w automatyzacji.", html_dzis)
        self.assertIn("Integracje API i webhooki potwierdzone w projektach.", html_dzis)
        self.assertNotIn("<script>", html_dzis)
        self.assertIn("&lt;script&gt;", html_dzis)

    def test_ocena_wyglad_deleguje_do_wspolnej_funkcji_bez_duplikacji(self):
        from automat import ocena_wyglad

        self.assertIs(ocena_wyglad.formatuj_dlaczego, t.formatuj_dlaczego)
        html = ocena_wyglad.formatuj_dlaczego(
            "Ocena:\n- Zakres: projektowanie agentów AI.\n- Tryb: 100% zdalnie."
        )
        self.assertIn("<h3>Ocena</h3>", html)
        self.assertIn("<li><strong>Zakres:</strong> projektowanie agentów AI.</li>", html)
        self.assertIn("<li><strong>Tryb:</strong> 100% zdalnie.</li>", html)


if __name__ == "__main__":
    unittest.main()
