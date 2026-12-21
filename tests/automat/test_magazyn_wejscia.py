"""Testy tego, co różni wejścia magazynu: plik SQLite, wybór wejścia z konfiguracji, wsadowe zapisy Baserow."""

import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

import pomoc
from atrapa_baserow import AtrapaBaserow, wiersz_baserow
from automat import konfiguracja as k
from automat.magazyn import BladMagazynu, Magazyn, OdmowaZapisu
from automat.magazyn_baserow import MagazynBaserow
from automat.magazyn_sqlite import MagazynSqlite

STRONA = "ODRZUCONE 2026-11-04 (decyzja właściciela: strona, rola wygasła)"
BAZA = (
    'poziom = 1\n[sciezki]\nwyniki = "/x"\n'
    '[strona]\nbind = "127.0.0.1"\nport = 1\ntoken = "token-testowy-0123456789"\n'
)
BASEROW = '[baserow]\nurl = "https://b.test"\ntabele = [625]\n'


def wczytaj(tekst: str):
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        (d / "automat.toml").write_text(tekst, encoding="utf-8")
        (d / "systemy.toml").write_text(
            '[lever]\ndomeny = ["jobs.lever.co"]\n', encoding="utf-8"
        )
        return k.wczytaj(str(d / "automat.toml"))


class TestKonfiguracjaMagazynu(unittest.TestCase):
    def test_domyslnie_sqlite_bez_sekcji_baserow(self):
        kon = wczytaj(BAZA)
        self.assertEqual(kon.dane["magazyn"], "sqlite")
        self.assertEqual(kon.tabele, [625, 624])
        self.assertTrue(kon["sqlite.plik"].endswith("cv-automat/oferty.db"))
        self.assertIsInstance(Magazyn(kon), MagazynSqlite)

    def test_sqlite_z_wlasnym_plikiem_i_tabelami(self):
        kon = wczytaj(BAZA + '[sqlite]\nplik = "/tmp/x.db"\ntabele = [7]\n')
        self.assertEqual((kon["sqlite.plik"], kon.tabele), ("/tmp/x.db", [7]))

    def test_baserow_jako_przelacznik_wymaga_swojej_sekcji(self):
        kon = wczytaj('magazyn = "baserow"\n' + BAZA + BASEROW)
        self.assertEqual(kon.tabele, [625])
        self.assertIsInstance(Magazyn(kon, otworz=lambda *a: {}), MagazynBaserow)
        with self.assertRaises(k.BladKonfiguracji) as e:
            wczytaj('magazyn = "baserow"\n' + BAZA)
        self.assertIn("baserow.url", str(e.exception))

    def test_zly_magazyn_albo_tabele(self):
        with self.assertRaises(k.BladKonfiguracji):
            wczytaj('magazyn = "excel"\n' + BAZA)
        with self.assertRaises(k.BladKonfiguracji):
            wczytaj(BAZA + "[sqlite]\ntabele = []\n")

    def test_pliki_nie_czytaja_sekcji_baserow_poza_wejsciem_baserow(self):
        """Poza magazyn_baserow.py, konfiguracją i skryptem importu nikt nie sięga do `baserow.*` w konfiguracji."""
        korzen = pomoc.KORZEN / "automat"
        for p in korzen.glob("*.py"):
            if p.name in ("magazyn_baserow.py", "konfiguracja.py"):
                continue
            tekst = p.read_text(encoding="utf-8")
            self.assertNotIn('kon["baserow', tekst, p.name)
            self.assertNotIn('dane["baserow', tekst, p.name)


class TestPlikSqlite(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plik = Path(t.name) / "pod" / "oferty.db"
        self.kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(self.plik)})

    def test_zapis_przetrwa_ponowne_otwarcie_pliku(self):
        m = Magazyn(self.kon)
        m.dodaj_oferty(
            [
                pomoc.oferta(job_id="a", firma="Alfa"),
                pomoc.oferta(job_id="b", firma="Beta"),
            ]
        )
        m.ustaw_status(625, 1, STRONA, "wlasciciel:strona")
        m.zamknij()
        m2 = Magazyn(self.kon)
        self.assertEqual([o["firma"] for o in m2.kandydaci()], ["Beta"])
        self.assertEqual(m2.status(625, 1), STRONA)
        self.assertEqual(m2.znane_klucze(), {"a", "b"})

    def test_brak_pliku_w_trybie_odczytu_to_blad_z_podpowiedzia_i_plik_nie_powstaje(
        self,
    ):
        with self.assertRaises(BladMagazynu) as e:
            Magazyn(self.kon, tylko_odczyt=True).kandydaci()
        self.assertIn("import-z-baserow", str(e.exception))
        self.assertFalse(self.plik.exists())

    def test_brak_pliku_w_zwyklym_trybie_to_blad_a_nie_pusta_kolejka(self):
        m = Magazyn(self.kon)
        for odczyt in (m.kandydaci, m.wyslane, m.znane_klucze, lambda: m.status(625, 1)):
            with self.assertRaises(BladMagazynu) as e:
                odczyt()
            self.assertIn("import-z-baserow", str(e.exception))
        self.assertFalse(self.plik.exists())  # nic nie założone przy odczycie

    def test_dwa_obiekty_na_tym_samym_pliku_dopisuja_bez_dubli_i_bez_bledu_numerow(self):
        a, b = Magazyn(self.kon), Magazyn(self.kon)
        a.dodaj_oferty([pomoc.oferta(job_id="x0")])
        bledy = []

        def dopisuj(m):
            try:
                for i in range(30):
                    m.dodaj_oferty([pomoc.oferta(job_id=f"x{i}", url=f"https://x.test/{i}")])
            except Exception as e:  # noqa: BLE001 — test zbiera każdy błąd
                bledy.append(e)

        watki = [threading.Thread(target=dopisuj, args=(m,)) for m in (a, b)]
        [w.start() for w in watki]
        [w.join() for w in watki]
        self.assertEqual(bledy, [])
        ids = [r["id"] for r in a._zapytanie("SELECT id FROM oferty")]
        self.assertEqual((len(ids), len(set(ids))), (30, 30))  # trzydzieści różnych ofert, bez powtórzeń

    def test_tryb_odczytu_czyta_istniejacy_plik_i_nie_pozwala_pisac(self):
        m = Magazyn(self.kon)
        m.dodaj_oferty([pomoc.oferta(job_id="a")])
        m.zamknij()
        ro = Magazyn(self.kon, tylko_odczyt=True)
        self.assertEqual(len(ro.kandydaci()), 1)
        with self.assertRaises(OdmowaZapisu):
            ro.ustaw_status(625, 1, STRONA, "wlasciciel:strona")
        with self.assertRaises(
            BladMagazynu
        ):  # nawet obejście bramki nie zapisze: plik otwarty tylko do odczytu
            ro._zmien("DELETE FROM oferty")

    def test_status_zapisany_w_miedzyczasie_nie_zostaje_nadpisany(self):
        m = Magazyn(self.kon)
        m.dodaj_oferty([pomoc.oferta(job_id="a")])
        m._zmien(
            "UPDATE oferty SET status_aplikacji = 'WYSŁANE 2026-11-04 (ktoś był szybszy)'"
        )
        with self.assertRaises(OdmowaZapisu):
            m._zapisz_status(625, 1, STRONA, "wlasciciel:strona")
        self.assertTrue(m.status(625, 1).startswith("WYSŁANE"))

    def test_kolumny_tabeli_oferty_zgodne_ze_specyfikacja(self):
        m = Magazyn(self.kon)
        m.dodaj_oferty([pomoc.oferta(job_id="a")])  # pierwsze dopisanie zakłada plik i tabelę
        m.zamknij()
        kolumny = {
            r[1]
            for r in sqlite3.connect(self.plik).execute("PRAGMA table_info(oferty)")
        }
        self.assertTrue(
            {
                "tab",
                "id",
                "tytul",
                "firma",
                "lokalizacja",
                "salary",
                "seniority",
                "employment_type",
                "posted",
                "url",
                "job_id",
                "opis",
                "applicants",
                "job_function",
                "industry",
                "triaz",
                "ocena_wstepna",
                "powod_odsiewu",
                "kanal",
                "kanal_url",
                "research_szkic",
                "work_mode",
                "pobrano",
                "status_aplikacji",
                "zrodlo",
            }
            <= kolumny
        )

    def test_wstaw_z_zachowaniem_numerow_pomija_istniejace(self):
        m = Magazyn(self.kon)
        o = pomoc.oferta(id=500, job_id="x", firma="Stara")
        self.assertEqual(m.wstaw(625, [o], zachowaj_id=True), 1)
        self.assertEqual(
            m.wstaw(625, [{**o, "firma": "Zmieniona"}], zachowaj_id=True), 0
        )
        self.assertEqual(m.wiersz(625, 500)["firma"], "Stara")
        m.dodaj_oferty([pomoc.oferta(job_id="nowa")])  # nowy numer = największy + 1
        self.assertEqual(sorted(o["id"] for o in m.kandydaci()), [500, 501])


class TestZapisyBaserow(unittest.TestCase):
    def _magazyn(self, n=3, na_strone=2):
        tabele = {
            625: [
                wiersz_baserow(pomoc.oferta(tab=625, id=i, job_id=f"j{i}", status=""))
                for i in range(1, n + 1)
            ],
            624: [],
        }
        self.http = AtrapaBaserow(tabele, na_strone=na_strone)
        return Magazyn(pomoc.kon(), otworz=self.http)

    def test_znane_klucze_prosza_serwer_tylko_o_dwa_pola_i_czytaja_wszystkie_strony(
        self,
    ):
        m = self._magazyn(n=5)
        self.assertEqual(m.znane_klucze(), {f"j{i}" for i in range(1, 6)})
        listy = [
            w[1]
            for w in self.http.wywolania
            if w[0] == "GET" and "/table/625/?" in w[1]
        ]
        self.assertEqual(len(listy), 3)  # pięć wierszy po dwa na stronę
        self.assertTrue(all("include=Job+ID%2CJob+URL" in u for u in listy[:1]))

    def test_werdykt_idzie_jednym_wsadowym_patchem_z_nazwami_kolumn_baserow(self):
        m = self._magazyn()
        m.zapisz_werdykt(
            625,
            2,
            {
                "triaz": "KANDYDAT",
                "ocena": "88% (odsiew)",
                "kanal_url": "https://jobs.lever.co/x",
            },
        )
        ((metoda, url, dane, _),) = self.http.zapisy()
        self.assertEqual((metoda, "/table/625/batch/" in url), ("PATCH", True))
        self.assertEqual(
            dane,
            {
                "items": [
                    {
                        "id": 2,
                        "Triaż": "KANDYDAT",
                        "Ocena wstępna": "88% (odsiew)",
                        "Kanał URL": "https://jobs.lever.co/x",
                    }
                ]
            },
        )

    def test_nowe_oferty_ida_wsadowym_postem_po_dwiescie(self):
        m = self._magazyn()
        nowe = [
            pomoc.oferta(job_id=f"n{i}", url=f"https://x.test/{i}") for i in range(201)
        ]
        self.assertEqual(m.dodaj_oferty(nowe), 201)
        posty = self.http.zapisy()
        self.assertEqual(
            [(w[0], len(w[2]["items"])) for w in posty], [("POST", 200), ("POST", 1)]
        )
        self.assertEqual(posty[0][2]["items"][0]["Job ID"], "n0")

    def test_serwer_nie_potwierdza_wsadu_to_blad(self):
        m = self._magazyn()
        m.otworz = lambda metoda, url, dane, naglowki: (
            {"items": []} if metoda != "GET" else self.http(metoda, url, dane, naglowki)
        )
        with self.assertRaises(BladMagazynu):
            m.zapisz_werdykt(625, 1, {"triaz": "ODRZUC"})


if __name__ == "__main__":
    unittest.main()
