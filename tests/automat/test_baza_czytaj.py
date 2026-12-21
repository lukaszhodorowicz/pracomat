"""Testy odczytu bazy faktów (automat/baza_czytaj.py) na wzorze Anny Wzorcowej."""

import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pomoc import KORZEN

from automat import baza_czytaj as bc

WZOR = KORZEN / "dane" / "przyklad"


class TestBazaCzytaj(unittest.TestCase):
    def test_liczby_wzoru(self):
        self.assertEqual(bc.policz(WZOR), {"fakty": 33, "zakazy": 4, "granice": 3})

    def test_polecenie_policz(self):
        bufor = io.StringIO()
        with redirect_stdout(bufor):
            self.assertEqual(bc.main([str(WZOR), "--policz"]), 0)
        self.assertEqual(bufor.getvalue().strip(), "fakty=33 zakazy=4 granice=3")

    def test_rdzen_ma_osiem_plikow_we_wzorze(self):
        nazwy = {
            Path(p["plik"]).stem
            for p in bc.czytaj(WZOR)
            if p["plik"].startswith("00-rdzen/")
        }
        self.assertEqual(len(bc.RDZEN), 8)
        self.assertEqual(nazwy, set(bc.RDZEN))

    def test_pola_wpisu(self):
        w = next(w for w in bc.wpisy(WZOR) if w["nazwa"] == "Angielski")
        self.assertEqual(w["plik"], "00-rdzen/jezyki.md")
        self.assertEqual(w["sekcja"], "Angielski — poziom")
        self.assertEqual(w["znacznik"], "")
        self.assertEqual(w["zrodlo"], "wzór")
        self.assertEqual(w["data"], "")
        self.assertTrue(w["tresc"].startswith("**Angielski** — poziom B2"))
        linia = (
            (WZOR / "baza-nowa" / w["plik"])
            .read_text(encoding="utf-8")
            .splitlines()[w["nr"] - 1]
        )
        self.assertEqual(w["skrot"], bc.skrot_linii(linia))

    def test_znaczniki_i_adnotacja_z_data(self):
        w = bc.czytaj_linie("- ⛔ Nie pisz o C1. _(potw. 2026-11-08, z CV)_\n")
        self.assertEqual(
            (w["znacznik"], w["tresc"], w["data"], w["zrodlo"]),
            ("⛔", "Nie pisz o C1.", "2026-11-08", "z CV"),
        )
        self.assertFalse(w["nietypowa"])
        self.assertIsNone(bc.czytaj_linie("## Nagłówek\n"))
        self.assertTrue(bc.czytaj_linie("- spacja na końcu  \n")["nietypowa"])

    def test_wzor_bez_linii_nietypowych(self):
        self.assertEqual([w for w in bc.wpisy(WZOR) if w["nietypowa"]], [])

    def test_brak_bazy_to_blad(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(bc.BladBazy):
            bc.wpisy(t)

    def test_pomija_readme(self):
        with tempfile.TemporaryDirectory() as t:
            shutil.copytree(WZOR, Path(t) / "d")
            (Path(t) / "d/baza-nowa/00-rdzen/README.md").write_text(
                "- To nie fakt.\n", encoding="utf-8"
            )
            self.assertEqual(bc.policz(Path(t) / "d")["fakty"], 33)


if __name__ == "__main__":
    unittest.main()
