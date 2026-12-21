"""Faza 6a: napis w panelu o ofercie, która wróciła (`automat/strona_dubel.py`): teksty, odnośnik, przycisk, bezpieczeństwo HTML."""

import datetime
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from test_dubel import bliznik, teczka

from automat import dubel, strona, strona_dubel
from automat import stan as st
from automat.strona_widok import Widok

DZIS = datetime.date(2026, 11, 10)
FIRMA, TYTUL = "Alfa Studio", "Marketing Lead"
OFERTA = {
    "tab": 625,
    "id": 1,
    "firma": FIRMA,
    "tytul": TYTUL,
    "url": "https://x.test/1",
    "job_id": "",
}
AKCJA = re.compile(r'name="akcja" value="(\w+)"')


class Baza(unittest.TestCase):
    def setUp(self):
        self.kon = pomoc.kon(2)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.wyniki = Path(t.name)
        self.kon.dane["sciezki"]["wyniki"] = str(self.wyniki)
        self.stan = st.Stan(":memory:", 2)
        self.addCleanup(self.stan.zamknij)
        zegar = mock.patch("automat.dubel.dzis", return_value=DZIS)
        zegar.start()
        self.addCleanup(zegar.stop)

    def widok(self, aktywna=True):
        return Widok(
            self.kon,
            self.stan,
            strona.znacznik(self.kon["strona.token"]),
            aktywna,
            dzis=DZIS,
        )

    def bliznik(self, do, data="2026-11-07"):
        bliznik(
            self.stan,
            624,
            63,
            do,
            data=data,
            url="https://pracuj.example.test/a",
            firma=FIRMA,
            tytul=TYTUL,
        )

    def blok(self, o=OFERTA):
        return strona_dubel.blok(self.widok(), o)


class TestTeksty(Baza):
    def test_brak_trafienia_to_pusty_blok_i_pisanie_wolne(self):
        self.assertEqual(self.blok(), ("", True))

    def test_swieze_cv(self):
        self.bliznik(st.CV_GOTOWE)
        html, wolno = self.blok()
        self.assertFalse(wolno)
        self.assertIn("CV do tej oferty: 7.11.2026.", html)
        self.assertNotIn("ponad", html)
        self.assertEqual(AKCJA.findall(html), ["aktualizuj"])

    def test_cv_po_progu_ma_dopisek_i_jeden_przycisk_aktualizuj(self):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        html, wolno = self.blok()
        self.assertFalse(wolno)
        self.assertIn("CV do tej oferty: 1.10.2026, ponad 30 dni temu.", html)
        self.assertEqual(AKCJA.findall(html), ["aktualizuj"])
        self.assertIn("Zaktualizuj CV", html)

    def test_prog_z_konfiguracji(self):
        self.kon.dane["dni_aktualizacji_cv"] = 3
        self.bliznik(st.CV_GOTOWE, data="2026-11-07")
        html, _ = self.blok()
        self.assertIn(", ponad 3 dni temu", html)
        self.assertEqual(AKCJA.findall(html), ["aktualizuj"])

    def test_przycisk_aktualizuj_nieaktywny_w_podgladzie_na_sucho(self):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        html, _ = strona_dubel.blok(self.widok(aktywna=False), OFERTA)
        self.assertIn("disabled", html)

    def test_bliznik_w_toku(self):
        self.bliznik(st.CV_W_TOKU)
        html, wolno = self.blok()
        self.assertFalse(wolno)
        self.assertIn("Duplikat ogłoszenia — jest już w przygotowaniu.", html)
        self.assertEqual(AKCJA.findall(html), [])

    def test_bliznik_wyslany(self):
        self.bliznik(st.WYSLANA)
        html, wolno = self.blok()
        self.assertFalse(wolno)
        self.assertIn("Zgłoszenie na to ogłoszenie już poszło.", html)

    def test_podobne_to_ostrzezenie_a_pisanie_wolne(self):
        teczka(self.wyniki, "alfa-studio-marketing-lead-senior-2026-11-07")
        html, wolno = self.blok()
        self.assertTrue(wolno)
        self.assertIn(
            "Do tej firmy jest CV na podobne stanowisko: 7.11.2026.", html
        )
        self.assertEqual(AKCJA.findall(html), [])


class TestOdnosnik(Baza):
    def test_odnosnik_do_oferty_blizniaka(self):
        self.bliznik(st.CV_GOTOWE)
        html, _ = self.blok()
        self.assertIn('href="oferta/624/63"', html)
        self.assertIn("Zobacz CV i list", html)

    def test_podobne_z_blizniaka_ma_odnosnik(self):
        bliznik(
            self.stan,
            624,
            63,
            st.CV_GOTOWE,
            firma=FIRMA,
            tytul="Marketing Lead Senior",
            url="u",
        )
        teczka(self.wyniki, "alfa-studio-marketing-lead-senior-2026-11-07", 624, 63)
        html, wolno = self.blok()
        self.assertTrue(wolno)
        self.assertIn('href="oferta/624/63"', html)

    def test_brak_odnosnika_gdy_trafienie_to_sama_teczka_bez_wiersza(self):
        teczka(
            self.wyniki, "alfa-studio-marketing-lead-2026-11-07"
        )  # dokładna nazwa, bez aplikacji
        html, wolno = self.blok()
        self.assertFalse(wolno)
        self.assertIn("CV do tej oferty: 7.11.2026.", html)
        self.assertNotIn('href="oferta/', html)


class TestBezpieczenstwo(Baza):
    def test_tekst_w_napisie_przechodzi_przez_escape(self):
        t = dubel.Trafienie("cv_napisane", 624, 63, "t", DZIS, 3, False, "x")
        with mock.patch("automat.dubel_teksty.opis", return_value='<script>alert(1)</script> & "x"'):
            html = strona_dubel.napis(t, 30)
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp;", html)

    def test_oferta_z_wstrzyknieciem_w_firmie_nie_psuje_bloku(self):
        self.bliznik(st.CV_GOTOWE)
        o = {**OFERTA, "firma": "<img src=x onerror=alert(1)>", "tytul": TYTUL}
        html, _ = self.blok(o)
        self.assertNotIn("<img", html)


class TestRejestrRazNaZadanie(Baza):
    def test_rejestr_budowany_raz_dla_widoku(self):
        self.bliznik(st.CV_GOTOWE)
        w = self.widok()
        with mock.patch("automat.dubel.Rejestr", wraps=dubel.Rejestr) as rej:
            for i in range(5):
                strona_dubel.blok(w, {**OFERTA, "id": i + 10})
        self.assertEqual(rej.call_count, 1)


if __name__ == "__main__":
    unittest.main()
