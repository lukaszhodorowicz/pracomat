"""Testy dziennika w stan.db: tabele `cykle` i `portale_biegi`, czyszczenie po 90 dniach, okna, koszt odsiewu i wpisy z cyklu."""

import contextlib
import datetime
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import cykl, dziennik
from pomoc import KORZEN
from test_cykl import TOML, Pracownik

DZIS = datetime.date(2026, 11, 8)


def portal(nazwa, **kw):
    return {
        "portal": nazwa,
        "tabela": 625,
        "pobrane": 10,
        "po_filtrach": 5,
        "nowe": 3,
        "zapytania": 4,
        "bledy_http": 0,
        "blokady": 0,
        "przerwany": False,
        "wstrzymany": False,
        "bledy": [],
        "odrzucone": {},
        **kw,
    }


class TestDziennik(unittest.TestCase):
    def setUp(self):
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        self.db = dziennik.otworz(self.kat / "x" / "stan.db")
        self.addCleanup(self.db.close)

    def test_czyszczenie_kasuje_tylko_starsze_niz_90_dni_w_obu_tabelach(self):
        stare, granica, nowe = (
            "2026-08-01T10:00:00+02:00",
            "2026-08-10T10:00:00+02:00",
            "2026-11-08T10:00:00+01:00",
        )
        for czas in (stare, granica, nowe):
            dziennik.zapisz_krok(
                self.db, {"cykl": czas, "czas": czas, "krok": "czujka", "status": "ok"}
            )
            dziennik.zapisz_portale(self.db, czas, czas, [portal("pracuj")])
        self.assertEqual(dziennik.wyczysc(self.db, DZIS), 2)
        for tabela in ("cykle", "portale_biegi"):
            czasy = [
                r[0][:10]
                for r in self.db.execute(f"select czas from {tabela} order by czas")
            ]
            self.assertEqual(czasy, ["2026-08-10", "2026-11-08"])

    def test_okna_i_sumy_per_portal_zgadzaja_sie_z_zapytaniem_do_bazy(self):
        dziennik.zapisz_portale(
            self.db,
            "a",
            "2026-11-08T08:00:00+01:00",
            [
                portal("pracuj", nowe=2),
                portal("himalayas", nowe=1, bledy_http=1, bledy=["503 Himalayas"]),
            ],
        )
        dziennik.zapisz_portale(
            self.db, "b", "2026-11-05T08:00:00+01:00", [portal("pracuj", nowe=7)]
        )
        dzis = {
            p["portal"]: p
            for p in dziennik.portale_okno(self.db, dziennik.od_daty("dzis", DZIS))
        }
        tydz = {
            p["portal"]: p
            for p in dziennik.portale_okno(self.db, dziennik.od_daty("7", DZIS))
        }
        self.assertEqual((dzis["pracuj"]["nowe"], dzis["pracuj"]["biegi"]), (2, 1))
        self.assertEqual((tydz["pracuj"]["nowe"], tydz["pracuj"]["biegi"]), (9, 2))
        self.assertEqual(dzis["himalayas"]["bledy_http"], 1)
        self.assertEqual(dzis["himalayas"]["ostatni_blad"], "503 Himalayas")
        self.assertEqual(
            dziennik.nowe_per_portal(self.db, "2026-11-08"),
            [("pracuj", 2), ("himalayas", 1)],
        )
        sql = self.db.execute(
            "select sum(nowe) from portale_biegi where substr(czas,1,10) >= '2026-11-08'"
        ).fetchone()[0]
        self.assertEqual(
            sum(n for _, n in dziennik.nowe_per_portal(self.db, "2026-11-08")), sql
        )

    def test_portal_z_trzema_pustymi_biegami_jest_slaby(self):
        for i in range(3):
            dziennik.zapisz_portale(
                self.db,
                str(i),
                f"2026-11-0{i + 1}T08:00:00+01:00",
                [portal("jobicy", pobrane=0, nowe=0), portal("pracuj")],
            )
        self.assertTrue(dziennik.zly_od_trzech_biegow(self.db, "jobicy"))
        self.assertFalse(dziennik.zly_od_trzech_biegow(self.db, "pracuj"))

    def test_koszt_odsiewu_tylko_z_tego_cyklu_i_bez_prob_na_sucho(self):
        (self.kat / "koszty.jsonl").write_text(
            json.dumps({"czas": "2026-11-08T07:00:00", "usd": 9.0})
            + "\n"
            + json.dumps({"czas": "2026-11-08T09:30:12", "usd": 0.42, "dry_run": False})
            + "\n",
            encoding="utf-8",
        )
        self.assertEqual(
            dziennik.koszt_odsiewu(self.kat, "2026-11-08T09:00:00+01:00"), 0.42
        )
        self.assertEqual(
            dziennik.koszt_odsiewu(self.kat, "2026-11-08T10:00:00+01:00"), 0.0
        )
        self.assertEqual(
            dziennik.koszt_odsiewu(self.kat / "brak", "2026-11-08T09:00:00+01:00"), 0.0
        )


class TestCyklPiszeDziennik(unittest.TestCase):
    def setUp(self):
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        (self.kat / "automat.toml").write_text(
            TOML.format(kat=self.kat), encoding="utf-8"
        )
        shutil.copy(
            KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml"
        )
        (self.kat / "czujka.toml").write_text("", encoding="utf-8")
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")

    def uruchom(self, *flagi, portale=None):
        class Praca(Pracownik):
            def __call__(inner, arg):
                if arg[0] == "czujka.uruchom":
                    Path(arg[arg.index("--portale-json") + 1]).write_text(
                        json.dumps([portal("pracuj"), portal("jobicy", bledy_http=2)]) if portale is None else portale,
                        encoding="utf-8",
                    )
                return super().__call__(arg)

        with (
            mock.patch.object(cykl, "podproces", Praca(nowych=1)),
            mock.patch.object(cykl, "pula_do_triazu", lambda kon, dni: {}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return cykl.main(["--config", str(self.kat / "automat.toml"), "--wymus", *flagi])

    def baza(self):
        return sqlite3.connect(self.kat / "stan" / "stan.db")

    def test_cykl_dopisuje_po_wierszu_na_krok_i_portal(self):
        self.assertEqual(self.uruchom(), 0)
        db = self.baza()
        ile = len(cykl.KROKI) + 1  # kroki i wiersz „koniec”
        self.assertEqual(db.execute("select count(*) from cykle").fetchone()[0], ile)
        self.assertEqual(
            db.execute("select krok from cykle order by id").fetchall()[-1][0], "koniec"
        )
        self.assertEqual(
            db.execute(
                "select portal, bledy_http from portale_biegi order by portal"
            ).fetchall(),
            [("jobicy", 2), ("pracuj", 0)],
        )
        self.assertEqual(
            db.execute("select uwagi from cykle where krok='czujka'").fetchone()[0],
            "nowych ofert: 1",
        )
        self.assertEqual(
            db.execute("select uwagi from cykle where krok='pytania_trybu'").fetchone()[0],
            "pytań o tryb: przed 3, zamknięte 2, zostaje 1",
        )
        self.uruchom()
        self.assertEqual(db.execute("select count(*) from cykle").fetchone()[0], 2 * ile)

    def test_zepsuty_albo_niepelny_plik_portali_nie_psuje_cyklu_ani_czujki(self):
        for tresc in ("{zły", "[{}]", '[{"portal": "x", "pobrane": "abc"}]', '"napis"', "[1, null]"):
            with self.subTest(tresc=tresc):
                self.assertEqual(self.uruchom(portale=tresc), 0)
                db = self.baza()
                statusy = dict(db.execute(
                    "select krok, status from cykle order by id desc limit ?", (len(cykl.KROKI) + 1,)
                ).fetchall())
                self.assertEqual(statusy["czujka"], "ok")
                self.assertEqual(statusy["odsiew"], "pominiety")  # nie „zalezny”: czujka nie padła
                self.assertEqual(db.execute("select count(*) from portale_biegi").fetchone()[0], 0)

    def test_na_sucho_niczego_nie_zapisuje_w_bazie(self):
        self.assertEqual(self.uruchom("--na-sucho"), 0)
        self.assertFalse((self.kat / "stan" / "stan.db").exists())


if __name__ == "__main__":
    unittest.main()
