"""Wybór sterownika przeglądarki (faza 1): według `[przegladarka] rodzaj`, odtworzenie z bieg.json, zrzut, sprzątanie, ustawienia."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import AtrapaSafari
from automat import konfiguracja_mac as km
from automat import przegladarka as pr
from automat.chrome import Chrome
from automat.konfiguracja import BladKonfiguracji, Konfiguracja
from automat.safari import BladSafari, Safari


class TestWybor(unittest.TestCase):
    def test_bez_sekcji_to_safari(self):
        self.assertEqual(pr.rodzaj(Konfiguracja({})), "safari")
        self.assertIsInstance(pr.nowa(Konfiguracja({})), Safari)

    def test_chrome_uruchamiany_z_ustawien(self):
        ust = {"rodzaj": "chrome", "program": "/opt/chrome/chrome", "profil": "/tmp/p"}
        with mock.patch.object(Chrome, "uruchom", return_value="chrome-atrapa") as u:
            self.assertEqual(pr.nowa(Konfiguracja({"przegladarka": ust})), "chrome-atrapa")
        u.assert_called_once_with(ust)

    def test_z_biegu_bez_klucza_to_safari_z_oknem(self):  # stary bieg.json
        s = pr.z_biegu({"okno": 4242})
        self.assertIsInstance(s, Safari)
        self.assertEqual(s.okno, 4242)

    def test_z_biegu_safari(self):
        s = pr.z_biegu({"okno": 7, "przegladarka": {"rodzaj": "safari"}})
        self.assertIsInstance(s, Safari)
        self.assertEqual(s.okno, 7)

    def test_z_biegu_chrome_podlacza_sie_bez_wlasnego_procesu(self):
        c = pr.z_biegu({"okno": "K1", "przegladarka": {"rodzaj": "chrome", "port": 4321, "okno": "K1"}})
        self.assertIsInstance(c, Chrome)
        self.assertEqual((c.port, c.okno, c.proces), (4321, "K1", None))
        self.assertEqual(c.polaczenie, {"rodzaj": "chrome", "port": 4321, "okno": "K1"})

    def test_polaczenie_atrapy_to_safari(self):
        self.assertEqual(pr.polaczenie(AtrapaSafari({"adres": "", "tekst": "", "pola": []})), {"rodzaj": "safari"})
        self.assertEqual(pr.polaczenie(Safari()), {"rodzaj": "safari"})

    def test_blad_safari_to_blad_przegladarki(self):
        self.assertTrue(issubclass(BladSafari, pr.BladPrzegladarki))


class TestZrzutISprzatanie(unittest.TestCase):
    def test_zrzut_deleguje_do_sterownika_ktory_go_ma(self):
        sterownik = mock.Mock()
        sterownik.zrzut.return_value = True
        self.assertTrue(pr.zrzut(sterownik, "/tmp/x.png"))
        sterownik.zrzut.assert_called_once_with("/tmp/x.png")

    def test_zrzut_safari_idzie_przez_screencapture_i_bez_okna_to_false(self):
        class Bez:
            def granice(self):
                raise BladSafari("brak okna")

        self.assertFalse(pr.zrzut(Bez(), "/tmp/x.png"))
        with mock.patch("automat.safari.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=1)
            s = mock.Mock(spec=["granice"])
            s.granice.return_value = (0, 0, 10, 10)
            with tempfile.TemporaryDirectory() as t:
                self.assertFalse(pr.zrzut(s, str(Path(t) / "z.png")))
            self.assertEqual(run.call_args[0][0][0], "screencapture")

    def test_sprzatnij_tylko_gdy_sterownik_ma_metode(self):
        pr.sprzatnij(None)
        pr.sprzatnij(AtrapaSafari({"adres": "", "tekst": "", "pola": []}))
        sterownik = mock.Mock()
        pr.sprzatnij(sterownik)
        sterownik.sprzatnij.assert_called_once_with()
        Safari().sprzatnij()  # nic do zrobienia


class TestUstawienia(unittest.TestCase):
    def wczytaj(self, sekcja=""):
        with tempfile.TemporaryDirectory() as t:
            k = Path(t)
            plik = k / "wysylka-mac.toml"
            plik.write_text(
                'serwer = "http://127.0.0.1:8898/token"\n'
                f'[sciezki]\nwyniki = "{k}"\nkandydat = "{k}/kandydat.toml"\nsystemy = "{pomoc.KORZEN}/config/przyklad/systemy.toml"\nstan = "{k}"\n'
                + sekcja,
                encoding="utf-8",
            )
            return km.wczytaj(str(plik))

    def test_domyslnie_safari(self):
        p = self.wczytaj().dane["przegladarka"]
        self.assertEqual((p["rodzaj"], p["program"], p["proxy"], p["ekran"], p["bez_piaskownicy"]), ("safari", "", "", "", False))
        self.assertEqual(p["proxy_adres_oczekiwany"], [])

    def test_chrome_z_programem_i_profilem(self):
        p = self.wczytaj('[przegladarka]\nrodzaj = "chrome"\nprogram = "/opt/chrome/chrome"\nprofil = "/tmp/p"\nekran = ":98"\n').dane["przegladarka"]
        self.assertEqual((p["rodzaj"], p["ekran"], p["limit_startu_s"]), ("chrome", ":98", 30))

    def test_bledy_ustawien(self):
        zle = (
            '[przegladarka]\nrodzaj = "firefox"\n',
            '[przegladarka]\nrodzaj = "chrome"\nprofil = "/tmp/p"\n',  # brak programu
            '[przegladarka]\nrodzaj = "chrome"\nprogram = "/c"\n',  # brak profilu
            '[przegladarka]\nproxy_adres_oczekiwany = "1.2.3.4"\n',  # nie lista
            '[przegladarka]\nbez_piaskownicy = "false"\n',  # tekst zamiast true/false
            '[przegladarka]\nlimit_startu_s = -1\n',
        )
        for sekcja in zle:
            with self.subTest(sekcja=sekcja), self.assertRaises(BladKonfiguracji):
                self.wczytaj(sekcja)

    def test_wzor_konfiguracji_wczytuje_sie_jako_safari(self):
        t = (pomoc.KORZEN / "config/przyklad/wysylka-mac.toml").read_text(encoding="utf-8")
        self.assertIn("[przegladarka]", t)
        self.assertEqual(self.wczytaj(t[t.index("[przegladarka]") :]).dane["przegladarka"]["rodzaj"], "safari")


if __name__ == "__main__":
    unittest.main()
