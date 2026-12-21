"""Kolumny Stawka od / Stawka do w magazynie: zapis z czujki do SQLite, dołożenie kolumn w starym pliku, import z Baserow, POST do Baserow."""

import contextlib
import importlib.util
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pomoc
from atrapa_baserow import AtrapaBaserow, wiersz_baserow
from automat.magazyn import Magazyn
from automat.magazyn_baserow import MagazynBaserow
from automat.magazyn_sqlite import MagazynSqlite

SKRYPT = pomoc.KORZEN / "bin" / "import-z-baserow.py"
spec = importlib.util.spec_from_file_location("import_z_baserow_stawka", SKRYPT)
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)


def kolumny(plik: Path) -> set:
    return {r[1] for r in sqlite3.connect(plik).execute("PRAGMA table_info(oferty)")}


class TestStawkaSqlite(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plik = Path(t.name) / "oferty.db"
        self.kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(self.plik)})

    def test_oferta_czujki_zapisuje_stawke_od_i_do(self):
        m = Magazyn(self.kon)
        m.dodaj_oferty(
            [
                pomoc.oferta(job_id="s1", stawka_od="18000", stawka_do="24000"),
                pomoc.oferta(job_id="s2"),
            ]
        )
        m.zamknij()
        self.assertTrue({"stawka_od", "stawka_do"} <= kolumny(self.plik))
        wiersze = (
            sqlite3.connect(self.plik)
            .execute("SELECT job_id, stawka_od, stawka_do FROM oferty ORDER BY id")
            .fetchall()
        )
        self.assertEqual(wiersze, [("s1", "18000", "24000"), ("s2", "", "")])

    def test_stary_plik_bez_kolumn_stawki_dostaje_je_przy_otwarciu_do_zapisu(self):
        with sqlite3.connect(self.plik) as db:
            db.execute("CREATE TABLE oferty (tab INTEGER NOT NULL, id INTEGER NOT NULL, job_id TEXT NOT NULL DEFAULT '', "
                       "url TEXT NOT NULL DEFAULT '', PRIMARY KEY (tab, id))")  # fmt: skip
            db.execute(
                "INSERT INTO oferty (tab, id, job_id, url) VALUES (625, 7, 'stara', 'https://x.test/7')"
            )
        m = Magazyn(self.kon)
        self.assertEqual(
            m.dodaj_oferty(
                [pomoc.oferta(job_id="nowa", stawka_od="10000", stawka_do="12000")]
            ),
            1,
        )
        m.zamknij()
        self.assertTrue(
            {"stawka_od", "stawka_do", "zrodlo", "status_aplikacji"}
            <= kolumny(self.plik)
        )
        wiersze = (
            sqlite3.connect(self.plik)
            .execute("SELECT id, job_id, stawka_od FROM oferty ORDER BY id")
            .fetchall()
        )
        self.assertEqual(wiersze, [(7, "stara", ""), (8, "nowa", "10000")])


class TestStawkaBaserow(unittest.TestCase):
    def test_import_przenosi_stawke_z_baserow(self):
        w = wiersz_baserow(pomoc.oferta(tab=625, id=3, job_id="b3"))
        w.update({"Stawka od": "15000", "Stawka do": "20000"})
        bez = wiersz_baserow(pomoc.oferta(tab=625, id=4, job_id="b4"))
        bez.update(
            {"Stawka od": None, "Stawka do": None}
        )  # tak Baserow oddaje pustą liczbę
        http = AtrapaBaserow({625: [w, bez], 624: []})
        b = {
            "url": "https://b.test",
            "tabele": [625, 624],
            "token_plik": pomoc._sciezka,
        }
        zrodlo = MagazynBaserow(
            SimpleNamespace(dane={"baserow": b}, tabele=[625, 624]),
            tylko_odczyt=True,
            otworz=http,
        )
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        plik = Path(t.name) / "oferty.db"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(imp.importuj(zrodlo, [625, 624], plik), 0)
        m = MagazynSqlite(
            pomoc.kon(magazyn="sqlite", sqlite={"plik": str(plik)}), tylko_odczyt=True
        )
        wiersze = m._zapytanie(
            "SELECT id, stawka_od, stawka_do FROM oferty ORDER BY id"
        )
        self.assertEqual(
            [tuple(r) for r in wiersze], [(3, "15000", "20000"), (4, "", "")]
        )

    def test_nowa_oferta_idzie_do_baserow_ze_stawka_a_bez_stawki_bez_tych_pol(self):
        http = AtrapaBaserow({625: [], 624: []})
        m = Magazyn(pomoc.kon(), otworz=http)
        m.dodaj_oferty(
            [
                pomoc.oferta(job_id="z1", stawka_od="18000", stawka_do="24000"),
                pomoc.oferta(job_id="z2"),
            ]
        )
        items = http.zapisy()[0][2]["items"]
        self.assertEqual(
            (items[0]["Stawka od"], items[0]["Stawka do"]), ("18000", "24000")
        )
        self.assertNotIn(
            "Stawka od", items[1]
        )  # pusta stawka nie idzie (tabela 624 tych kolumn nie ma)


if __name__ == "__main__":
    unittest.main()
