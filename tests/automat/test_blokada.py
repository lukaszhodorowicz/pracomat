"""Testy przenośnej blokady: drugi zamek na tym samym pliku odmawia, po zamknięciu pierwszego znów można zająć."""

import tempfile
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import blokada


class TestBlokada(unittest.TestCase):
    def test_druga_blokada_odmawia_a_po_zwolnieniu_przechodzi(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "pod" / "cykl.lock"
            pierwsza = blokada.zajmij(plik)
            self.assertIsNotNone(pierwsza)
            self.assertIsNone(blokada.zajmij(plik))
            pierwsza.close()
            trzecia = blokada.zajmij(plik)
            self.assertIsNotNone(trzecia)
            trzecia.close()


if __name__ == "__main__":
    unittest.main()
