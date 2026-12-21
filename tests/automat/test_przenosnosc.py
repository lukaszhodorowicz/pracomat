"""Testy przenośności (faza 5): odczyt sekretów, czytaj_strone, agenci i baza faktów z repozytorium, przełącznik poczty."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pomoc import KORZEN
from automat import poczta_wysylka, sekret, weryfikacja
from automat.konfiguracja import Konfiguracja
from automat.narzedzia import czytaj_strone


class TestSekret(unittest.TestCase):
    def test_env_plik_z_przedrostkiem(self):
        with mock.patch.dict(os.environ, {"CV_TEST_SEKRET": " abc "}):
            self.assertEqual(sekret.odczytaj("env:CV_TEST_SEKRET"), "abc")
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "k.env"
            p.write_text("# komentarz\nKLUCZ='wartosc'\n", encoding="utf-8")
            self.assertEqual(sekret.odczytaj(f"plik:{p}"), "wartosc")

    def test_wskazanie_bez_przedrostka_jest_odrzucone_bez_cytowania(self):
        surowy = "abcdefghijklmnopqrstuvwx"  # 24 znaki, wygląda jak token
        for spec in (surowy, "/sciezka/bez/przedrostka", ""):
            with self.assertRaises(sekret.BladSekretu) as e:
                sekret.odczytaj(spec)
            if spec:
                self.assertNotIn(spec, str(e.exception))

    def test_brak_sekretu_to_blad(self):
        for spec in ("env:CV_NIE_MA_TAKIEJ_ZMIENNEJ", "plik:/nie/ma/takiego/pliku", "env:"):
            with self.assertRaises(sekret.BladSekretu):
                sekret.odczytaj(spec)

    def test_plik_z_sama_wartoscia_z_rownosciami_wraca_w_calosci(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "k"
            for tresc, oczekiwane in (("AbC123xyz==\n", "AbC123xyz=="), ("abc=def\n", "abc=def"), ("TOKEN_X=ab=cd\n", "ab=cd")):
                p.write_text(tresc, encoding="utf-8")
                self.assertEqual(sekret.odczytaj(f"plik:{p}"), oczekiwane, tresc)

    def test_rozwin_zostawia_surowa_wartosc(self):
        self.assertEqual(sekret.rozwin("abc-def_0123456789abcdefgh"), "abc-def_0123456789abcdefgh")
        with mock.patch.dict(os.environ, {"CV_TEST_SEKRET": "x1"}):
            self.assertEqual(sekret.rozwin("env:CV_TEST_SEKRET"), "x1")


class TestCzytajStrone(unittest.TestCase):
    def test_tekst_bez_skryptow_z_tytulem(self):
        tytul, tekst = czytaj_strone.tekst_ze_strony(
            "<html><title>Oferta &amp; firma</title><script>var x=1;</script><body><h1>Praca</h1><p>Opis stanowiska</p></body></html>"
        )
        self.assertEqual(tytul, "Oferta & firma")
        self.assertIn("Praca", tekst)
        self.assertIn("Opis stanowiska", tekst)
        self.assertNotIn("var x", tekst)

    def test_blad_sieci_to_wynik_z_bledem_a_crawl4ai_wraca_do_zwyklego_pobrania(self):
        with mock.patch.object(czytaj_strone, "pobierz", side_effect=OSError("brak sieci")):
            w = czytaj_strone.czytaj("https://x.test")
        self.assertEqual(w["status"], "error")
        with mock.patch.object(czytaj_strone, "przez_crawl4ai", side_effect=OSError("padl")), mock.patch.object(
            czytaj_strone, "pobierz", return_value="<p>tresc</p>"
        ):
            w = czytaj_strone.czytaj("https://x.test", "http://127.0.0.1:1/crawl")
        self.assertEqual((w["status"], w["markdown"]), ("ok", "tresc"))

    def test_konfiguracja_crawl4ai_trafia_tylko_do_srodowiska(self):
        opisy = {"crawl4ai_url": "http://h/crawl", "crawl4ai_klucz": "env:T"}
        self.assertEqual(czytaj_strone.polecenie("/r"), "python3 /r/automat/narzedzia/czytaj_strone.py")
        self.assertEqual(
            czytaj_strone.srodowisko(opisy),
            {"CVM_CRAWL4AI_URL": "http://h/crawl", "CVM_CRAWL4AI_KLUCZ": "env:T"},
        )


class TestAgenciIDane(unittest.TestCase):
    def test_tresc_agenta_podstawia_katalog_danych(self):
        t = weryfikacja.tresc_agenta(KORZEN / "automat/agenci/cv-filtr-faktow.md", "/moje/dane")
        self.assertIn("/moje/dane/baza-nowa/", t)
        self.assertNotIn("${CV_MATCH_DANE}", t)
        self.assertFalse(t.startswith("---"))

    def test_zadanie_filtra_ma_bezwzgledne_sciezki_z_konfiguracji(self):
        class K:
            narzedzia = type("N", (), {"repo": KORZEN, "baza": lambda self: "Baza faktów"})()
            kon = {"sciezki": {"dane": "dane/przyklad"}}
            kat = Path("/tmp/teczka-proba")
            oferta = {"firma": "X"}
            dane = {}

        z = weryfikacja._zadanie(K(), "cv-filtr-faktow", [])
        self.assertIn(str(KORZEN / "dane/przyklad/baza-nowa") + "/", z)
        self.assertIn(str(KORZEN / "skills/cv-zweryfikuj/bin/szukaj-fakt.py"), z)
        self.assertNotIn("--dane", z)


class TestPoczta(unittest.TestCase):
    def test_wylaczona_domyslnie_i_przy_wlaczona_false(self):
        self.assertFalse(poczta_wysylka.wlaczona(Konfiguracja({})))
        self.assertTrue(poczta_wysylka.wlaczona(Konfiguracja({"poczta": {"host": "smtp.example.test"}})))
        self.assertFalse(poczta_wysylka.wlaczona(Konfiguracja({"poczta": {"host": "h", "wlaczona": False}})))
        self.assertTrue(poczta_wysylka.wlaczona(Konfiguracja({"poczta": {"wlaczona": True}})))


if __name__ == "__main__":
    unittest.main()


class TestWzorOdsiewu(unittest.TestCase):
    """Wzór odsiew.toml: lista narzędzi na najwyższym poziomie (nie w sekcji), inaczej odsiew odmawia startu."""

    def test_lista_narzedzi_na_najwyzszym_poziomie(self):
        import tomllib

        d = tomllib.loads((Path(__file__).resolve().parents[2] / "config" / "przyklad" / "odsiew.toml").read_text(encoding="utf-8"))
        self.assertTrue(d.get("narzedzia_bez_odrzutu"))
        for sekcja in d.values():
            if isinstance(sekcja, dict):
                self.assertNotIn("narzedzia_bez_odrzutu", sekcja)


class TestCvWBlokuSystemuOceny(unittest.TestCase):
    """CV kandydata leży w bloku systemu oceny (pamięć podręczna), nie w treści użytkownika."""

    def test_cv_tylko_w_systemie(self):
        from odsiew.prompty import system_oceny, tresc_oceny

        cv = "UNIKALNY-ZNACZNIK-CV-12345"
        o = {"desc": "opis", "id": 1, "title": "t", "company": "c"}
        self.assertNotIn(cv, tresc_oceny(o))
        self.assertIn(cv, system_oceny("SYSTEM", cv))
