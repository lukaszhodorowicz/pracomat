"""Testy składania bazowego CV z bazy faktów (automat/baza_cv.py) na wzorze Anny Wzorcowej."""

import re
import unittest

from pomoc import KORZEN

from automat import baza_cv
from automat import baza_czytaj as bc

WZOR = KORZEN / "dane" / "przyklad"


class TestBazaCv(unittest.TestCase):
    def setUp(self):
        self.cv = baza_cv.zloz_tekst(WZOR, czas="2026-11-08 12:00")

    def test_naglowek_z_czasem(self):
        self.assertEqual(
            self.cv.splitlines()[0],
            "<!-- złożone z bazy faktów 2026-11-08 12:00; nie edytuj ręcznie, zmień fakt -->",
        )

    def test_bez_adnotacji_zakazow_i_granic(self):
        self.assertEqual(len(re.findall(r"_\(potw\.|⛔|⚠", self.cv)), 0)

    def test_kazda_linia_zakresu_z_doswiadczenia(self):
        dosw = {
            w["tresc"]
            for w in bc.wpisy(WZOR)
            if w["plik"] == "00-rdzen/doswiadczenie.md" and not w["znacznik"]
        }
        linie = {x[2:] for x in self.cv.splitlines() if x.startswith("- ")}
        self.assertTrue(dosw)
        self.assertLessEqual(dosw, linie)
        for firma in (
            "### Firma Przykładowa sp. z o.o. · 2021 – obecnie",
            "### Agencja Wzorowa · 2019 – 2021",
        ):
            self.assertIn(firma, self.cv)

    def test_sekcje_i_bez_banku(self):
        sekcje = [x for x in self.cv.splitlines() if x.startswith("## ")]
        self.assertEqual(
            sekcje,
            [
                "## Profil",
                "## Doświadczenie",
                "## Umiejętności",
                "## Wykształcenie",
                "## Języki",
            ],
        )
        self.assertNotIn("korporacyjnych frazesów", self.cv)
        self.assertIn("- Marketing kampanie: Kampanie płatne, Newsletter", self.cv)
        self.assertIn("# Anna Wzorcowa (postać zmyślona) — bazowe CV", self.cv)

    def test_bez_naglowka(self):
        inny = baza_cv.zloz_tekst(WZOR, czas="2030-01-01 00:00")
        self.assertEqual(baza_cv.bez_naglowka(self.cv), baza_cv.bez_naglowka(inny))


if __name__ == "__main__":
    unittest.main()
