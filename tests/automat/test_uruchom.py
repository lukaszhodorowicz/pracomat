"""Testy punktu wejścia: --na-sucho nie zapisuje nigdzie, `wybierz` zapisuje stan, odmowa poziomu 3 bez zgody."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from automat import uruchom
from automat.magazyn import Magazyn

FIX = Path(__file__).parent / "fixtures"


def odczyt(metoda, url, dane):
    plik = "baserow-strona2.json" if "page=2" in url else "baserow-strona1.json"
    return json.loads((FIX / plik).read_text(encoding="utf-8"))


class TestUruchom(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.katalog = Path(t.name)
        (self.katalog / "wyniki" / "Inna-Firma-Zupelnie-Inna-Rola-2026-10-01").mkdir(
            parents=True
        )
        self.stan_db = self.katalog / "stan.db"
        self.dzien = "2026-11-04"  # stały dzień kolejki: fixture mają daty z 1-3.11, test nie zależy od zegara
        self.http = pomoc.AtrapaHttp(odczyt)
        (self.katalog / "systemy.toml").write_text(
            '[lever]\ndomeny = ["jobs.lever.co"]\n', encoding="utf-8"
        )
        self.config = self.katalog / "automat.toml"
        self._zapisz_config(poziom=1)
        zrob = lambda kon, tylko_odczyt=False: Magazyn(
            kon, tylko_odczyt=tylko_odczyt, otworz=self.http
        )  # noqa: E731
        patcher = mock.patch.object(uruchom, "Magazyn", zrob)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _zapisz_config(self, poziom, zgoda=""):
        self.config.write_text(
            f'poziom = {poziom}\nzgoda_poziom_3 = "{zgoda}"\nlimit_cv_dziennie = 5\nmagazyn = "baserow"\n'
            f'[baserow]\nurl = "https://baserow.example.test"\ntabele = [625]\ntoken_plik = "{pomoc._sciezka}"\n'
            f'[sciezki]\nwyniki = "{self.katalog / "wyniki"}"\nstan_db = "{self.stan_db}"\n'
            '[strona]\nbind = "127.0.0.1"\nport = 0\ntoken = "token-testowy-0123456789"\n',
            encoding="utf-8",
        )

    def start(self, *argv):
        wyjscie, blad = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(wyjscie), contextlib.redirect_stderr(blad):
            kod = uruchom.main([*argv, "--na-dzien", self.dzien] if "--na-dzien" not in argv else list(argv))
        return kod, wyjscie.getvalue(), blad.getvalue()

    def test_wybierz_na_sucho_wypisuje_kolejke_i_nie_tworzy_stan_db(self):
        kod, out, _ = self.start("wybierz", "--na-sucho", "--config", str(self.config))
        self.assertEqual(kod, 0)
        self.assertIn("KOLEJKA NA DZIEŃ 2026-11-04", out)
        self.assertIn("ZGODNE", out)
        self.assertFalse(self.stan_db.exists())
        self.assertEqual(self.http.zapisy(), [])

    def test_wybierz_zapisuje_stan_i_bieg_a_strona_czyta_ostatni_bieg(self):
        kod, out, _ = self.start("wybierz", "--config", str(self.config))
        self.assertEqual(kod, 0)
        self.assertTrue(self.stan_db.exists())
        self.assertEqual(self.http.zapisy(), [])  # z Baserow tylko odczyt
        kod, out, _ = self.start("strona", "--config", str(self.config))
        self.assertEqual(kod, 0)
        html = (self.katalog / "strona.html").read_text(encoding="utf-8")
        self.assertIn("Do decyzji, kolejka na", html)
        self.assertIn("Marketing Automation Specialist", html)

    def test_strona_na_sucho_zapisuje_html_i_nie_dotyka_stan_db(self):
        cel = self.katalog / "podglad.html"
        kod, out, _ = self.start(
            "strona", "--na-sucho", "--config", str(self.config), "--wyjscie", str(cel)
        )
        self.assertEqual(kod, 0)
        self.assertIn("disabled", cel.read_text(encoding="utf-8"))
        self.assertFalse(self.stan_db.exists())

    def test_oferta_wziala_sie_z_kolejki_raz_stan_zapamietany_miedzy_biegami(self):
        self.start("wybierz", "--config", str(self.config))
        db = uruchom.st.Stan(self.stan_db)
        self.addCleanup(db.zamknij)
        self.assertEqual(db.stan_wiersza(625, 101), uruchom.st.NOWA)
        self.assertEqual(
            db.ostatni_bieg()["wynik"]["liczby"]["kolejka"],
            len(db.ostatni_bieg()["wynik"]["kolejka"]),
        )

    def test_na_dzien_ustawia_dzien_kolejki_w_wydruku_i_na_stronie(self):
        kod, out, _ = self.start("wybierz", "--na-sucho", "--config", str(self.config), "--na-dzien", "2026-11-05")
        self.assertEqual(kod, 0)
        self.assertIn("KOLEJKA NA DZIEŃ 2026-11-05", out)
        cel = self.katalog / "dzien.html"
        self.start("strona", "--na-sucho", "--config", str(self.config), "--na-dzien", "2026-11-05", "--wyjscie", str(cel))
        html = cel.read_text(encoding="utf-8")
        self.assertIn("kolejka na dzień: <b>2026-11-05</b>", html)
        self.assertIn("Do decyzji, kolejka na 2026-11-05", html)

    def test_zla_data_w_na_dzien_to_blad_argumentu(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                uruchom.main(["wybierz", "--na-dzien", "jutro"])

    def test_poziom_3_bez_zgody_to_kod_2_i_komunikat(self):
        self._zapisz_config(poziom=3, zgoda="")
        kod, _, blad = self.start("wybierz", "--na-sucho", "--config", str(self.config))
        self.assertEqual(kod, 2)
        self.assertIn("zgoda_poziom_3", blad)
        self.assertEqual(self.http.wywolania, [])


if __name__ == "__main__":
    unittest.main()
