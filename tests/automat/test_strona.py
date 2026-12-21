"""Testy strony przeglądu: sekcje, przyciski poziomu 1, ucieczka znaków, ukrywanie ofert z innym stanem."""

import unittest

from automat import stan as st
from automat import strona
from pomoc import kon, oferta
from automat import wybor
from pomoc import DZIS


def bieg(oferty, **nad):
    wynik = wybor.wybierz(oferty, [], [], kon(1, **nad), None, DZIS, 0)
    return {
        "czas": "2026-11-04T07:00:00+01:00",
        "poziom": 1,
        "wynik": wynik,
        "bledy": "",
    }


class TestStrona(unittest.TestCase):
    def setUp(self):
        self.oferty = [
            oferta(id=1, tytul="Marketing Lead"),
            oferta(id=2, tytul="Za niska ocena", ocena="50%"),
            oferta(id=3, tytul="Do potwierdzenia Rola", triaz="DO_POTWIERDZENIA_TRYB"),
        ]
        self.b = bieg(self.oferty)

    def html(self, stany=None, wybrane=(), aktywna=True):
        return strona.zloz(self.b, stany or {}, list(wybrane), "znacznik123", aktywna)

    def test_pelna_strona_ma_wszystkie_sekcje_i_oba_motywy(self):
        h = self.html()
        for sekcja in (
            "Do decyzji, kolejka na 2026-11-04 (1)",
            "W kolejce do potoku (0)",
            "Do potwierdzenia (1)",
            "Pominięte przez automat (1)",
            "Ostatni bieg",
        ):
            self.assertIn(sekcja, h)
        self.assertIn("prefers-color-scheme:dark", h)
        self.assertIn("ocena wstępna poniżej 75%", h)

    def test_zadnych_zasobow_z_sieci(self):
        h = self.html()
        for zakazane in ("<script", "<link", "@import", 'src="http'):
            self.assertNotIn(zakazane, h)

    def test_przyciski_poziomu_1_i_znacznik_w_formularzu(self):
        h = self.html()
        self.assertIn("napisz CV", h)
        self.assertIn(">odrzuć<", h)
        self.assertIn(">mimo to<", h)
        self.assertIn('name="znacznik" value="znacznik123"', h)
        self.assertIn("<option>rola wygasła</option>", h)

    def test_podglad_na_sucho_ma_wylaczone_przyciski(self):
        h = self.html(aktywna=False)
        self.assertIn("disabled", h)
        self.assertNotIn('<button type="submit">', h)

    def test_tytul_z_kodem_html_jest_zabezpieczony(self):
        self.b = bieg(
            [oferta(id=1, tytul="<script>alert(1)</script>", url="javascript:alert(1)")]
        )
        h = self.html()
        self.assertNotIn("<script>alert(1)</script>", h)
        self.assertIn("&lt;script&gt;", h)
        self.assertNotIn('href="javascript:', h)

    def test_oferta_wybrana_znika_z_decyzji_i_pojawia_sie_w_kolejce_do_potoku(self):
        wybrane = [
            {
                "tab": 625,
                "wiersz": 1,
                "tytul": "Marketing Lead",
                "firma": "F",
                "url": "",
                "zmieniono": "2026-11-04T08:00:00",
            }
        ]
        h = self.html(stany={(625, 1): st.WYBRANA}, wybrane=wybrane)
        self.assertIn("Do decyzji, kolejka na 2026-11-04 (0)", h)
        self.assertIn("W kolejce do potoku (1)", h)
        self.assertIn("w kolejce do potoku</span>", h)

    def test_oferta_odrzucona_znika_z_listy_pominietych_nie_znika_pominieta_automatu(
        self,
    ):
        h = self.html(stany={(625, 2): st.ODRZUCONA})
        self.assertIn("Pominięte przez automat (0)", h)
        h2 = self.html(stany={(625, 2): st.POMINIETA})
        self.assertIn("Pominięte przez automat (1)", h2)

    def test_oferta_w_toku_nie_dostaje_przycisku_mimo_to(self):
        self.b["wynik"]["pominiete"][0]["powod"] = "już w toku: WYBRANA"
        self.assertNotIn(">mimo to<", self.html())

    def test_pusty_bieg_nie_wywraca_strony(self):
        h = strona.zloz(None, {}, [], "z")
        self.assertIn("brak zapisanego biegu", h)

    def test_znacznik_zalezy_od_tokenu(self):
        self.assertEqual(strona.znacznik("a"), strona.znacznik("a"))
        self.assertNotEqual(strona.znacznik("a"), strona.znacznik("b"))


if __name__ == "__main__":
    unittest.main()
