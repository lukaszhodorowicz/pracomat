"""Powód zatrzymania i oczekiwania na karcie oraz stronie oferty: zwykłe zdanie po polsku bez nazw kroków i słów technicznych."""

import datetime
import html as html_mod
import re
import unittest

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_panel_strony import Podstawa

from automat import oferty_karta as ok
from automat import stan as st
from automat import strona_karty as sk
from automat import strona_slowa as ss

DZIS = datetime.date(2026, 11, 17)
ZAKAZANE = ("krok", "teczka:", "pytania.md", "BladModelu")


def _widoczne_zdanie_karty(html: str) -> str:
    """Wyciąga widoczny tekst z linii stanu `<p class="r-state ...">...</p>` (bez zwiniętego `<details>`)."""
    m = re.search(r'<p class="r-state[^"]*">(.*?)</p>', html, re.S)
    if not m:
        return ""
    czysty = re.sub(r"<[^>]+>", " ", m.group(1))
    return " ".join(html_mod.unescape(czysty).split())


class TestPowodZatrzymania(unittest.TestCase):
    def test_karta_ukrywa_slowa_techniczne_dla_trzech_powodow_z_potoku(self):
        przypadki = (
            (st.ZATRZYMANA, "krok research: BladModelu: HTTP 503"),
            (st.ZATRZYMANA, "bieg przerwany na kroku cv"),
            (st.CZEKA, "czeka na odpowiedzi: 2 (pytania.md), teczka: x"),
            (st.ZATRZYMANA, "czeka na odpowiedzi: 2 (pytania.md), teczka: x"),
        )
        for stan, powod in przypadki:
            with self.subTest(stan=stan, powod=powod):
                linia, klasa = ok.stan_html(
                    {"tab": 625, "id": 7, "stan": stan, "powod": powod, "zmieniono": "2026-11-17T10:00:00Z"},
                    None,
                    DZIS,
                )
                self.assertEqual(klasa, "ask")
                widoczne = _widoczne_zdanie_karty(linia)
                self.assertTrue(widoczne, linia)
                for z in ZAKAZANE:
                    self.assertNotIn(z, widoczne, (stan, powod, widoczne))
                self.assertNotIn("research", widoczne.lower())
                self.assertNotIn("<details open", linia)

    def test_stara_karta_tez_tlumaczy_zatrzymanie_i_czeka(self):
        for stan, powod in (
            (st.ZATRZYMANA, "krok research: BladModelu: limit"),
            (st.CZEKA, "czeka na odpowiedzi: 1 (pytania.md), teczka: y"),
        ):
            _, _, _, podpis = sk.zdanie_stanu(
                {"stan": stan, "powod": powod, "zmieniono": "2026-11-17T10:00:00Z"},
                None,
                DZIS.isoformat(),
            )
            for z in ZAKAZANE:
                self.assertNotIn(z, podpis)

    def test_inne_powody_daja_jedno_zdanie_po_polsku(self):
        for surowy, fragment in (
            ("krok cv: przekroczony czas: limit czasu kroku cv", "limit czasu"),
            ("ocena 28%: za niska", "28%"),
            ("tryb: praca w biurze albo hybryda", "biura lub hybrydowej"),
            ("spór filtrów: fakty", "Kontrola faktów"),
            ("formularz wymagał zalogowania się", "wymaga zalogowania"),
            ("nieznany problem techniczny (teczka: abc)", "Oferta została zatrzymana"),
        ):
            zdanie = ss.powod_zatrzymania(surowy)
            self.assertIn(fragment, zdanie, surowy)
            for z in ZAKAZANE:
                self.assertNotIn(z, zdanie)


class TestSerwerZatrzymanaOferta(Podstawa):
    def test_strona_zatrzymanej_oferty_i_lista_pokazuja_zdanie_bez_nazw_krokow(self):
        self.uruchom()
        db = st.Stan(self.kon["sciezki.stan_db"])
        try:
            db.db.execute(
                "UPDATE aplikacje SET powod=? WHERE tab=625 AND wiersz=104",
                ("krok research: BladModelu: przekroczono limit zapytań",),
            )
            db.db.commit()
        finally:
            db.zamknij()

        # Na ekranie Dziś (`/`) wybieramy wstrzymaną ofertę 625/104 przez parametr adresu
        pulpit = self.html("?oferta=625-104")
        strefy = [
            z
            for z in re.findall(r'<div class="cv-dzis-status[^"]*">(.*?)</div>', pulpit, re.S)
            if "Model AI nie odpowiedział podczas sprawdzania firmy" in z
        ]
        self.assertEqual(len(strefy), 1, "pulpit")
        tekst = re.sub(r"<[^>]+>", " ", strefy[0])
        for z in (*ZAKAZANE, "research"):
            self.assertNotIn(z, tekst, ("pulpit", tekst))
        for sciezka in ("oferta/625/104",):
            html = self.html(sciezka)
            self.assertIn("Model AI nie odpowiedział podczas sprawdzania firmy", html, sciezka)
            bloki = re.findall(r'<p class="r-state[^"]*">.*?</p>', html, re.S)
            zatrzymane = [b for b in bloki if "Model AI nie odpowiedział" in b]
            self.assertTrue(zatrzymane, sciezka)
            self.assertNotIn("Wstrzymana", html, sciezka)
            for blok in zatrzymane:
                tekst = re.sub(r"<[^>]+>", " ", blok)
                for z in (*ZAKAZANE, "research"):
                    self.assertNotIn(z, tekst, (sciezka, tekst))
            self.assertNotIn("<details class=\"r-raw\" open", html)


if __name__ == "__main__":
    unittest.main()
