"""Testy powłoki bin/linkedin-api.py: zapis do pliku w kolumnach Baserow, cień JSONL, zapis do magazynu z czujka.toml, kody wyjścia."""

import contextlib
import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atrapy import AtrapaHttp, fx
from atrapy import KORZEN
from czujka.http import Blokada
from czujka.zrodla import linkedin

spec = importlib.util.spec_from_file_location("linkedin_api", KORZEN / "bin" / "linkedin-api.py")
linkedin_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(linkedin_api)

YAML = "kolejnosc: [g]\ngrupy:\n  g:\n    - AI Consultant\nzapytan_naraz: 1\nodmow_pod_rzad: 1\nplik_stanu: {stan}\n"
KOLUMNY = {"Job Title", "Company", "Location", "Salary", "Seniority Level", "Employment Type", "Posted", "Job URL", "Job ID",
           "Job Description", "Applicants", "Job Function", "Industry type", "Stawka od", "Stawka do", "User Id"}


def atrapa(lista=None, oferta=None):
    listing = fx("li-listing.html")
    return AtrapaHttp([
        (linkedin.BAZA_LISTING, lista or (lambda u, p, d: listing if p.get("start") == 0 else "")),
        (linkedin.BAZA_OFERTA, oferta or fx("li-oferta.html")),
    ])


class TestPowlokaLinkedIn(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.k = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        self.yaml = self.k / "l.yaml"
        self.yaml.write_text(YAML.format(stan=self.k / "stan.json"))

    def uruchom(self, *argv, http=None):
        http = http or atrapa()
        wy, bl = io.StringIO(), io.StringIO()
        with mock.patch.object(linkedin_api, "Http", lambda odstep_s=0: http), mock.patch.object(sys, "argv", ["linkedin-api.py", "--konfig", str(self.yaml), *argv]):
            with contextlib.redirect_stdout(wy), contextlib.redirect_stderr(bl):
                try:
                    linkedin_api.main()
                    kod = 0  # tryby bez `sys.exit` (np. --porownanie) kończą się zwykłym powrotem
                except SystemExit as e:
                    kod = e.code
        return kod, wy.getvalue(), bl.getvalue()

    def test_do_pliku_ma_kolumny_baserow_i_user_id(self):
        kod, wy, _ = self.uruchom("--do-pliku", str(self.k / "w.json"))
        self.assertEqual(kod, 0)
        wiersze = json.loads((self.k / "w.json").read_text())
        self.assertEqual(len(wiersze), 8)
        self.assertEqual(set(wiersze[0]), KOLUMNY)
        self.assertEqual((wiersze[0]["Job ID"], wiersze[0]["User Id"]), ("4485825855", "6"))
        self.assertRegex(wy, r"KONIEC grupy=g nowych=8 .* OK")
        self.assertTrue((self.k / "stan.json").exists())

    def test_cien_dopisuje_jsonl_i_drugi_bieg_pomija_to_co_cien_juz_zebral(self):
        cien = self.k / "cien.jsonl"
        self.uruchom("--cien", str(cien), "--bez-stanu")
        self.assertEqual(len(cien.read_text().splitlines()), 8)
        kod, wy, _ = self.uruchom("--cien", str(cien), "--bez-stanu")
        self.assertEqual(len(cien.read_text().splitlines()), 8)
        self.assertIn("nowych=0", wy)
        self.assertFalse((self.k / "stan.json").exists())

    def test_zapisz_wymaga_config_a_z_config_pisze_do_magazynu(self):
        wy, bl = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["x", "--konfig", str(self.yaml), "--zapisz"]), contextlib.redirect_stderr(bl), self.assertRaises(SystemExit):
            linkedin_api.main()
        self.assertIn("--zapisz wymaga --config", bl.getvalue())
        toml = self.k / "czujka.toml"
        toml.write_text(f'[magazyn]\nplik = "{self.k}/oferty.db"\n[stan]\nplik = "{self.k}/stan2.json"\n[agregatory]\nfrazy = ["accountant"]\n[portale.pracuj]\nfrazy = ["księgowa"]\n[portale.linkedin]\nkolejnosc = ["g"]\n[portale.linkedin.grupy]\ng = ["x"]\n')
        kod, wy, _ = self.uruchom("--config", str(toml), "--zapisz")
        self.assertEqual(kod, 0)
        self.assertIn("magazyn: zapisano 8 ofert", wy)
        db = sqlite3.connect(self.k / "oferty.db")
        self.assertEqual(db.execute("select count(*), min(tab), min(zrodlo) from oferty").fetchone(), (8, 625, "czujka:linkedin"))
        self.assertTrue((self.k / "stan2.json").exists())  # stan z [stan] w czujka.toml, nie z YAML
        kod, wy, _ = self.uruchom("--config", str(toml), "--zapisz")
        self.assertIn("nowych=0", wy)  # dedup względem magazynu z --config

    def test_blokada_to_kod_2(self):
        kod, wy, _ = self.uruchom("--do-pliku", str(self.k / "w.json"), http=atrapa(lista=lambda u, p, d: Blokada(u)))
        self.assertEqual(kod, 2)
        self.assertEqual(json.loads((self.k / "w.json").read_text()), [])  # plik powstaje zawsze
        self.assertIn("PRZERWANY", wy)

    def test_bezpiecznik_parsera_to_kod_3_i_stan_bez_zmian(self):
        kod, _, bl = self.uruchom("--do-pliku", str(self.k / "w.json"), http=atrapa(oferta="<html>pusto</html>"))
        self.assertEqual(kod, 3)
        self.assertIn("parser pękł", bl)
        self.assertFalse((self.k / "stan.json").exists())

    def test_okno_s_wymusza_okno_zapytania(self):
        http = atrapa()
        self.uruchom("--cien", str(self.k / "c.jsonl"), "--okno-s", "86400", "--bez-stanu", http=http)
        self.assertEqual(http.zapytania[0][1]["f_TPR"], "r86400")

    def test_porownanie_zapisuje_same_numery_po_filtrze(self):
        kod, wy, _ = self.uruchom("--porownanie", str(self.k / "p.json"))
        self.assertEqual(json.loads((self.k / "p.json").read_text())["g"]["4485825855"], "AI Consultant")
        self.assertIn("razem unikalnych: 8", wy)

    def test_brak_trybu_i_nieznana_grupa(self):
        with mock.patch.object(sys, "argv", ["x", "--konfig", str(self.yaml)]), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            linkedin_api.main()
        self.assertEqual(e.exception.code, 2)
        with mock.patch.object(sys, "argv", ["x", "--konfig", str(self.yaml), "--grupa", "nie-ma", "--cien", str(self.k / "c")]), self.assertRaises(SystemExit) as e:
            linkedin_api.main()
        self.assertIn("nieznana grupa", str(e.exception.code))


if __name__ == "__main__":
    unittest.main()
