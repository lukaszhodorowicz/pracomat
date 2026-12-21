"""Testy poprawek po przeglądzie PR #17: pominięte bez limitu, strona pominiętej oferty, dziennik bez tabel, przyciski przy --na-sucho, kafelki, powody."""

import re
import tempfile
import unittest
from pathlib import Path

import pomoc
import pomoc_panel
from automat import stan as st
from automat import strona, strona_dziennik, strona_oferta, strona_oferty, strona_pulpit
from automat.strona_widok import Widok

ZN = "znacznik-proby"


def pominiete(n: int, powod="ocena wstępna poniżej 60%", od=1000) -> list:
    return [
        {
            "tab": 625,
            "id": od + i,
            "firma": f"Firma{i}",
            "tytul": f"Rola {i}",
            "url": f"https://pracuj.pl/praca/{od + i}",
            "kanal_url": "",
            "lokalizacja": "Zdalnie",
            "powod": powod,
        }
        for i in range(n)
    ]


def widok(test, bieg=None, aktywna=True, db=":memory:", tylko_odczyt=False) -> Widok:
    kon = pomoc.kon(2)
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    kon.dane["sciezki"]["wyniki"] = t.name
    s = st.Stan(db, 2, tylko_odczyt=tylko_odczyt)
    test.addCleanup(s.zamknij)
    if bieg is not None:
        s.zapisz_bieg(
            {
                "data": "2026-11-08",
                "poziom": 2,
                "kolejka": [],
                "do_potwierdzenia": [],
                "masowi": [],
                "liczby": {"kolejka": 0, "pominiete": len(bieg["pominiete"])},
                **bieg,
            }
        )
    return Widok(kon, s, ZN, aktywna)


class TestPominiete(unittest.TestCase):
    def test_wszystkie_pominiete_sa_na_liscie_zwiniete_po_powodzie_z_przyciskiem_mimo(
        self,
    ):
        w = widok(
            self,
            {
                "pominiete": pominiete(30)
                + pominiete(
                    15, "duplikat: ta sama oferta jest już w kolejce dnia", 2000
                )
            }
        )
        h = strona_oferty.strona_oferty(w)
        self.assertEqual(h.count('name="akcja" value="mimo"'), 45)
        self.assertEqual(len(re.findall(r'<details class="powod-grupa">', h)), 2)
        self.assertIn("Słabo pasuje do Twojego CV <b>30</b>", h)
        self.assertIn("Duplikat ogłoszenia <b>15</b>", h)

    def test_strona_pominietej_oferty_ma_tylko_mimo_a_przy_juz_w_toku_nic(self):
        w = widok(
            self,
            {"pominiete": pominiete(1) + pominiete(1, "już w toku: CV_GOTOWE", 3000)}
        )
        self.assertEqual(
            re.findall(
                r'name="akcja" value="(\w+)"', strona_oferta.strona_oferta(w, 625, 1000)
            ),
            ["mimo"],
        )
        h = strona_oferta.strona_oferta(w, 625, 3000)
        self.assertNotIn('name="akcja"', h)
        self.assertIn("Pominąłem tę ofertę", h)


class TestDziennikBezTabel(unittest.TestCase):
    def test_dziennik_i_pulpit_nie_wywracaja_sie_bez_tabel_w_bazie_tylko_do_odczytu(
        self,
    ):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        plik = Path(t.name) / "stan.db"
        st.Stan(plik).zamknij()  # plik z tabelami stanu, bez tabel dziennika
        w = widok(self, db=plik, tylko_odczyt=True)
        h = strona_dziennik.strona_dziennik(w)
        self.assertIn("pojawi się po pierwszym szukaniu", h)
        self.assertIn("Praca automatu i koszty", h)
        pulpit = strona_pulpit.strona_pulpit(w)
        self.assertIn("Od wczoraj automat przejrzał 0 ogłoszeń", pulpit)
        self.assertIn("odrzucił 0 i przygotował 0 gotowych CV.", pulpit)


class TestPrzyciskiNaSucho(unittest.TestCase):
    def test_przy_aktywna_false_kazdy_przycisk_kart_ma_disabled(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        kon, s, _ = pomoc_panel.swiat(kat)
        self.addCleanup(s.zamknij)
        w = Widok(kon, s, ZN, aktywna=False)
        for nazwa, html in (
            ("pulpit", strona_pulpit.strona_pulpit(w)),
            ("oferty", strona_oferty.strona_oferty(w)),
            ("wyslane", strona_oferty.strona_wyslane(w)),
            ("oferta", strona_oferta.strona_oferta(w, 625, 101)),
            ("nowa", strona_oferta.strona_oferta(w, 625, 1)),
        ):
            # W podglądzie nadal można wyszukiwać. Tylko formularze zmieniające stan są zablokowane.
            formularze_post = re.findall(r'<form\b[^>]*method="post"[^>]*>(.*?)</form>', html, re.S)
            przyciski = re.findall(r'<button type="submit"[^>]*>', "".join(formularze_post))
            with self.subTest(strona=nazwa):
                self.assertTrue(przyciski, "strona bez przycisków nie sprawdza niczego")
                self.assertEqual(
                    sum(1 for p in przyciski if " disabled" in p), len(przyciski)
                )


class TestKafelkiISlowa(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kon, s, _ = pomoc_panel.swiat(Path(t.name))
        self.addCleanup(s.zamknij)
        self.w = Widok(self.kon, s, ZN)

    def test_kafelki_wynikaja_z_jednego_zbioru_dnia(self):
        l = strona_pulpit.liczby_dnia(self.w)
        self.assertGreaterEqual(l["pasowaly"], l["przygotowane"])
        self.assertGreaterEqual(l["pasowaly"], l["czekaja"])
        self.assertGreaterEqual(l["przygotowane"], l["wyslane"])
        self.assertEqual(
            (l["pasowaly"], l["przygotowane"], l["wyslane"], l["czekaja"]), (6, 3, 1, 3)
        )  # 5 w potoku + 1 nowa do oceny

    def test_lista_powodow_ma_pelne_polskie_zdania_a_wartosc_zostaje_techniczna(self):
        h = strona_oferty.strona_oferty(self.w)
        self.assertIn(
            '<option value="tryb pracy: nie w pełni zdalna">Praca nie jest w pełni zdalna</option>',
            h,
        )
        self.assertNotIn("<option>tryb pracy", h)
        for napis in re.findall(r'<option value="[^"]*">([^<]+)</option>', h):
            self.assertLessEqual(
                len(napis), 32, napis
            )  # mieści się w kontrolce bez ucięcia
        for powod in strona.POWODY_ODRZUTU:
            self.assertIn(f'value="{powod}"', h)


if __name__ == "__main__":
    unittest.main()
