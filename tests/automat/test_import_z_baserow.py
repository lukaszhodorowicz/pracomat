"""Testy bin/import-z-baserow.py na atrapie serwera: liczby, odwzorowanie pól, odmowa drugiego importu, kolejka z SQLite."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pomoc
from atrapa_baserow import AtrapaBaserow
from automat import uruchom
from automat.magazyn_baserow import MagazynBaserow
from automat.magazyn_sqlite import MagazynSqlite

FIX = Path(__file__).parent / "fixtures"
SKRYPT = pomoc.KORZEN / "bin" / "import-z-baserow.py"
spec = importlib.util.spec_from_file_location("import_z_baserow", SKRYPT)
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)


def wiersze_z_fixtur() -> list:
    wynik = []
    for nazwa in ("baserow-strona1.json", "baserow-strona2.json"):
        for w in json.loads((FIX / nazwa).read_text(encoding="utf-8"))["results"]:
            wynik.append({**w, "id": int(w["id"])})
    return wynik


def atrapa() -> AtrapaBaserow:
    pracuj = [
        {
            "id": 5,
            "Company": "Pracodawca Sp. z o.o.",
            "Job Title": "Specjalista ds. AI",
            "Job URL": "https://www.pracuj.pl/praca/x,1",
            "Work Mode": [
                "Praca zdalna",
                "Praca hybrydowa",
            ],  # lista wyboru w tabeli 624
            "Job Description": "Opis z pracuj.pl",
            "Status aplikacji": "ODRZUCONE 2026-07-30 (auto-triaż: x)",
            "Pobrano": "2026-07-13T09:43:43.422518Z",
        }
    ]
    return AtrapaBaserow({625: wiersze_z_fixtur(), 624: pracuj}, na_strone=2)


def zrodlo(http) -> MagazynBaserow:
    b = {"url": "https://baserow.example.test", "tabele": [625, 624], "token_plik": pomoc._sciezka}
    return MagazynBaserow(
        SimpleNamespace(dane={"baserow": b}, tabele=[625, 624]),
        tylko_odczyt=True,
        otworz=http,
    )


def cicho(funkcja, *a):
    wyjscie = io.StringIO()
    with contextlib.redirect_stdout(wyjscie):
        kod = funkcja(*a)
    return kod, wyjscie.getvalue()


class TestImport(unittest.TestCase):
    def setUp(self):
        self.http = atrapa()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plik = Path(t.name) / "oferty.db"
        self.razem = sum(len(w) for w in self.http.tabele.values())

    def test_na_sucho_podaje_liczby_tabel_i_sume_bez_zapisu(self):
        kod, out = cicho(imp.na_sucho, zrodlo(self.http), [625, 624])
        self.assertEqual(kod, 0)
        self.assertIn(
            f"tabela 625: serwer podaje {len(self.http.tabele[625])}, odczytano {len(self.http.tabele[625])}",
            out,
        )
        self.assertIn(f"SUMA wierszy do przeniesienia: {self.razem}", out)
        self.assertEqual(self.http.zapisy(), [])
        self.assertFalse(self.plik.exists())

    def test_import_przenosi_wszystkie_wiersze_z_numerami_statusami_i_polami(self):
        kod, out = cicho(imp.importuj, zrodlo(self.http), [625, 624], self.plik)
        self.assertEqual(kod, 0, out)
        self.assertIn(f"SUMA: Baserow {self.razem}, plik {self.razem} -> ZGODNE", out)
        self.assertEqual(self.http.zapisy(), [])  # z Baserow tylko odczyt
        kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(self.plik)})
        m = MagazynSqlite(kon, tylko_odczyt=True)
        alfa = m.wiersz(625, 101)
        self.assertEqual(
            (alfa["firma"], alfa["tytul"], alfa["kanal"], alfa["triaz"]),
            (
                "Testowa Spółka Alfa",
                "Marketing Automation Specialist",
                "Lever",
                "KANDYDAT",
            ),
        )
        self.assertEqual(alfa["ocena"], "92% (mediana z 3, wstępna)")
        p = m.wiersz(624, 5)
        self.assertEqual(
            (p["work_mode"], p["status"]),
            ("Praca zdalna, Praca hybrydowa", "ODRZUCONE 2026-07-30 (auto-triaż: x)"),
        )
        zrodla = {r["zrodlo"] for r in m._zapytanie("SELECT zrodlo FROM oferty")}
        self.assertEqual(zrodla, {"import:baserow:625", "import:baserow:624"})

    def test_import_nie_zmienia_danych_zrodlowych_pusty_pobrano_zostaje_pusty(self):
        self.http.tabele[625][0]["Pobrano"] = ""
        id_ = self.http.tabele[625][0]["id"]
        cicho(imp.importuj, zrodlo(self.http), [625, 624], self.plik)
        m = MagazynSqlite(pomoc.kon(magazyn="sqlite", sqlite={"plik": str(self.plik)}), tylko_odczyt=True)
        self.assertEqual(m.wiersz(625, id_)["pobrano"], "")

    def test_drugi_import_do_tego_samego_pliku_odmowa(self):
        cicho(imp.importuj, zrodlo(self.http), [625, 624], self.plik)
        with self.assertRaises(SystemExit) as e:
            cicho(imp.importuj, zrodlo(self.http), [625, 624], self.plik)
        self.assertIn("już ma oferty", str(e.exception))

    def test_ustawienia_z_argumentow(self):
        a = SimpleNamespace(
            config=None,
            url="https://b.test",
            tabele="625, 624",
            token_plik="/t",
            token_keychain=None,
        )
        self.assertEqual(
            imp.ustawienia(a),
            {"url": "https://b.test", "tabele": [625, 624], "token_plik": "/t"},
        )
        with self.assertRaises(SystemExit):
            imp.ustawienia(
                SimpleNamespace(
                    config=None,
                    url=None,
                    tabele=None,
                    token_plik=None,
                    token_keychain=None,
                )
            )


class TestKolejkaZSqlite(unittest.TestCase):
    """`uruchom.py wybierz --na-sucho` na pliku SQLite z importu: pełna droga bez Baserow."""

    def test_wybierz_na_sucho_wypisuje_kolejke_z_pliku_sqlite(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        katalog = Path(t.name)
        plik = katalog / "oferty.db"
        cicho(imp.importuj, zrodlo(atrapa()), [625, 624], plik)
        (katalog / "systemy.toml").write_text(
            '[lever]\ndomeny = ["jobs.lever.co"]\n', encoding="utf-8"
        )
        konfiguracja = katalog / "automat.toml"
        konfiguracja.write_text(
            "poziom = 1\nlimit_cv_dziennie = 5\n"
            f'[sqlite]\nplik = "{plik}"\n'
            f'[sciezki]\nwyniki = "{katalog / "wyniki"}"\nstan_db = "{katalog / "stan.db"}"\n'
            '[strona]\nbind = "127.0.0.1"\nport = 0\ntoken = "token-testowy-0123456789"\n',
            encoding="utf-8",
        )
        wyjscie, blad = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(wyjscie), contextlib.redirect_stderr(blad):
            kod = uruchom.main(
                [
                    "wybierz",
                    "--na-sucho",
                    "--config",
                    str(konfiguracja),
                    "--na-dzien",
                    "2026-11-04",
                ]
            )
        self.assertEqual(kod, 0, blad.getvalue())
        out = wyjscie.getvalue()
        self.assertIn("KOLEJKA NA DZIEŃ 2026-11-04", out)
        self.assertIn("Marketing Automation Specialist", out)
        self.assertIn("ZGODNE", out)
        self.assertFalse((katalog / "stan.db").exists())


if __name__ == "__main__":
    unittest.main()
