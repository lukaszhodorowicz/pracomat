"""Testy strażnika TMPDIR z tests/conftest.py."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pomoc import KORZEN

CONFTEST = KORZEN / "tests" / "conftest.py"


class TestStraznikTmp(unittest.TestCase):
    def _uruchom_pytest(self, kod_testu: str) -> tuple[subprocess.CompletedProcess, list[str]]:
        with tempfile.TemporaryDirectory() as roboczy:
            roboczy_p = Path(roboczy)
            katalog_testow = roboczy_p / "suite"
            katalog_testow.mkdir()
            shutil.copy2(CONFTEST, katalog_testow / "conftest.py")
            (katalog_testow / "test_proba.py").write_text(kod_testu, encoding="utf-8")

            zewn_tmp = roboczy_p / "zewn-tmp"
            zewn_tmp.mkdir()
            env = {**os.environ, "TMPDIR": str(zewn_tmp)}
            wynik = subprocess.run(
                [sys.executable, "-m", "pytest", str(katalog_testow), "-q", "-p", "no:cacheprovider"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            pozostale = [str(p.relative_to(zewn_tmp)) for p in zewn_tmp.rglob("*")]
            return wynik, pozostale

    def test_wykrywa_wyciek_wypisuje_winny_test_i_kasuje_katalog_sesji(self):
        wynik, pozostale = self._uruchom_pytest(
            "import tempfile\n"
            "def test_brudny():\n"
            "    tempfile.mkdtemp(prefix='wyciek-test-')\n"
        )
        self.assertNotEqual(wynik.returncode, 0, wynik.stdout + wynik.stderr)
        wyjscie = wynik.stdout + wynik.stderr
        self.assertIn("test_brudny", wyjscie)
        self.assertIn("wyciek-test-", wyjscie)
        self.assertEqual(pozostale, [])

    def test_czyste_testy_z_temporary_directory_i_tmp_path_przechodza_bez_resztek(self):
        wynik, pozostale = self._uruchom_pytest(
            "import tempfile\n"
            "from pathlib import Path\n"
            "def test_kontekst():\n"
            "    with tempfile.TemporaryDirectory() as d:\n"
            "        (Path(d) / 'a.txt').write_text('ok')\n"
            "def test_pytest_tmp_path(tmp_path):\n"
            "    (tmp_path / 'b.txt').write_text('ok')\n"
        )
        self.assertEqual(wynik.returncode, 0, wynik.stdout + wynik.stderr)
        self.assertEqual(pozostale, [])

    def test_setupclass_z_teardownclass_przechodzi_bez_falszywego_alarmu(self):
        wynik, pozostale = self._uruchom_pytest(
            "import shutil, tempfile, unittest\n"
            "class T(unittest.TestCase):\n"
            "    @classmethod\n"
            "    def setUpClass(cls):\n"
            "        cls.d = tempfile.mkdtemp(prefix='klasa-')\n"
            "    @classmethod\n"
            "    def tearDownClass(cls):\n"
            "        shutil.rmtree(cls.d, ignore_errors=True)\n"
            "    def test_1(self):\n"
            "        assert self.d\n"
            "    def test_2(self):\n"
            "        assert self.d\n"
        )
        self.assertEqual(wynik.returncode, 0, wynik.stdout + wynik.stderr)
        self.assertEqual(pozostale, [])


if __name__ == "__main__":
    unittest.main()
