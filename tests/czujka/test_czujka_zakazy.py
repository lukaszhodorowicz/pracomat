"""Test zakazów z zadania fazy 2: w pakiecie czujka/ nie ma ścieżek /root, adresu Baserow ani komunikatora na stałe; pliki do 300 linii z docstringiem."""

import ast
import unittest
from pathlib import Path

from atrapy import KORZEN

PLIKI = sorted((KORZEN / "czujka").rglob("*.py"))
# składane z kawałków, żeby ten plik sam nie zawierał zakazanych słów (grep -ri w czujka/ ma dać zero)
ZAKAZANE = ("/ro" + "ot", "prywatna" + "-domena", "tele" + "gram")


class TestZakazy(unittest.TestCase):
    def test_pakiet_ma_pliki(self):
        self.assertGreaterEqual(len(PLIKI), 25)

    def test_zero_zakazanych_slow_w_calym_pakiecie(self):
        for p in PLIKI:
            tekst = p.read_text(encoding="utf-8").lower()
            for slowo in ZAKAZANE:
                self.assertNotIn(slowo, tekst, f"{p.relative_to(KORZEN)} zawiera {slowo!r}")

    def test_zero_danych_prywatnych_w_kodzie_testow_czujki(self):
        znaczniki = ("/Us" + "ers/", "hodoro" + "wicz", "198." + "18." + "250")  # fixtures pomijamy: to cudze odpowiedzi portali
        for p in sorted(Path(__file__).parent.glob("*.py")):
            tekst = p.read_text(encoding="utf-8").lower()
            for z in znaczniki:
                self.assertNotIn(z.lower(), tekst, f"{p.name} zawiera znacznik prywatny")

    def test_pliki_do_300_linii_z_docstringiem(self):
        for p in PLIKI:
            tekst = p.read_text(encoding="utf-8")
            self.assertLessEqual(len(tekst.splitlines()), 300, f"{p.relative_to(KORZEN)} ma za dużo linii")
            self.assertTrue(ast.get_docstring(ast.parse(tekst)), f"{p.relative_to(KORZEN)} bez docstringu")


if __name__ == "__main__":
    unittest.main()
