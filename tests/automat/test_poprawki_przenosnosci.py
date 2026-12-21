"""Testy poprawek po przeglądzie fazy 5: Crawl4AI, kodowanie stron, baza faktów, konfiguracja, stopka listu, raport ofert."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

from pomoc import KORZEN
from automat import dane, konfiguracja, poczta_wysylka
from automat.konfiguracja import BladKonfiguracji, Konfiguracja
from automat.narzedzia import czytaj_strone


def _modul(nazwa, sciezka):
    spec = importlib.util.spec_from_file_location(nazwa, sciezka)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Odp:
    """Atrapa odpowiedzi urlopen: nagłówki, treść bajtowa albo JSON."""

    def __init__(self, tresc: bytes, typ: str = "text/html"):
        self.tresc, self.headers = tresc, Message()
        self.headers["Content-Type"] = typ

    def read(self):
        return self.tresc

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestCrawl4AI(unittest.TestCase):
    def test_ladunek_ma_crawler_config_jak_stary_skrypt(self):
        wyslano = {}

        def otworz(req, timeout=None):
            wyslano["dane"] = json.loads(req.data)
            wyslano["naglowki"] = dict(req.header_items())
            return Odp(json.dumps({"results": [{"success": True, "markdown": {"raw_markdown": "# Tytuł"}}]}).encode(), "application/json")

        with mock.patch.object(czytaj_strone.urllib.request, "urlopen", otworz):
            md = czytaj_strone.przez_crawl4ai("https://x.test", "http://h/crawl", "tok")
        self.assertEqual(md, "# Tytuł")
        self.assertEqual(wyslano["dane"]["crawler_config"], {"wait_until": "networkidle", "page_timeout": 30000})
        self.assertEqual(wyslano["dane"]["urls"], ["https://x.test"])
        self.assertEqual(wyslano["naglowki"]["Authorization"], "Bearer tok")

    def test_success_false_wraca_do_zwyklego_pobrania_z_ostrzezeniem(self):
        odp = Odp(json.dumps({"results": [{"success": False, "error_message": "timeout"}]}).encode(), "application/json")
        with mock.patch.object(czytaj_strone.urllib.request, "urlopen", return_value=odp), mock.patch.object(
            czytaj_strone, "pobierz", return_value="<p>zwykła treść</p>"
        ):
            w = czytaj_strone.czytaj("https://x.test", "http://h/crawl")
        self.assertEqual((w["status"], w["markdown"]), ("ok", "zwykła treść"))
        self.assertIn("success=false", w["warning"])


class TestKodowanieStron(unittest.TestCase):
    def test_charset_z_naglowka_iso_8859_2(self):
        odp = Odp("<p>zażółć gęślą</p>".encode("iso-8859-2"), "text/html; charset=iso-8859-2")
        with mock.patch.object(czytaj_strone.urllib.request, "urlopen", return_value=odp):
            self.assertIn("zażółć gęślą", czytaj_strone.pobierz("https://x.test"))

    def test_typ_nietekstowy_jest_pominiety_z_ostrzezeniem(self):
        with mock.patch.object(czytaj_strone.urllib.request, "urlopen", return_value=Odp(b"%PDF-1.4", "application/pdf")):
            with self.assertRaises(czytaj_strone.NieTekst):
                czytaj_strone.pobierz("https://x.test/a.pdf")
            w = czytaj_strone.czytaj("https://x.test/a.pdf")
        self.assertEqual(w["status"], "error")
        self.assertIn("pominięto", w["error"])

    def test_polecenie_cytuje_sciezki_ze_spacja(self):
        p = czytaj_strone.polecenie("/moje repo")
        self.assertIn("'/moje repo/automat/narzedzia/czytaj_strone.py'", p)


class TestBazaFaktow(unittest.TestCase):
    def test_sprawdz_odmawia_z_nazwa_katalogu(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(BladKonfiguracji) as e:
                dane.sprawdz({"dane": t}, KORZEN)
            self.assertIn(str(Path(t).resolve() / "baza-nowa"), str(e.exception))

    def test_sprawdz_przechodzi_dla_szablonu_i_wzglednej_sciezki(self):
        self.assertEqual(dane.sprawdz({"dane": "dane/przyklad"}, KORZEN), KORZEN / "dane" / "przyklad")

    def test_baza_faktow_rzuca_blad_przy_braku_katalogu(self):
        with tempfile.TemporaryDirectory() as t:
            env = {**os.environ, "CV_MATCH_DANE": t}
            w = subprocess.run(
                [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(KORZEN / 'bin')!r}); import baza_faktow; baza_faktow.wczytaj('nowa')"],
                env=env, capture_output=True, text=True,
            )
        self.assertNotEqual(w.returncode, 0)
        self.assertIn("BrakBazy", w.stderr)

    def test_cykl_przed_potokiem_odmawia_bez_bazy(self):
        from automat import cykl

        c = cykl.Cykl.__new__(cykl.Cykl)
        c.a = mock.Mock(na_sucho=True)
        c.kon = Konfiguracja({"sciezki": {"dane": "/nie/ma/takiego/katalogu", "repo": str(KORZEN)}})
        status, kod, uwagi = c.automat("potok", "potok", False)
        self.assertEqual((status, kod), ("blad", 2))
        self.assertIn("baza-nowa", uwagi)

    def test_szukaj_fakt_bez_zmiennej_i_repo_konczy_sie_bledem_z_nazwa(self):
        env = {k: v for k, v in os.environ.items() if k not in ("CV_MATCH_DANE",)}
        w = subprocess.run(
            [sys.executable, str(KORZEN / "skills/cv-zweryfikuj/bin/szukaj-fakt.py"), "Prowadzi kampanie"],
            env=env, capture_output=True, text=True,
        )
        self.assertNotEqual(w.returncode, 0)
        self.assertIn("CV_MATCH_DANE", w.stderr + w.stdout)

    def test_szukaj_fakt_czyta_szablon_z_zmiennej(self):
        env = {**os.environ, "CV_MATCH_DANE": str(KORZEN / "dane/przyklad")}
        w = subprocess.run(
            [sys.executable, str(KORZEN / "skills/cv-zweryfikuj/bin/szukaj-fakt.py"), "Prowadzi kampanie w Google Ads i Meta Ads"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(w.returncode, 0, w.stderr)


class TestKonfiguracja(unittest.TestCase):
    def test_wlaczona_poczty_musi_byc_bool(self):
        with self.assertRaises(BladKonfiguracji):
            poczta_wysylka.wlaczona(Konfiguracja({"poczta": {"wlaczona": "tak"}}))

    def test_api_token_wysylki_surowy_albo_wskazanie(self):
        podstawa = {"poziom": 1, "sciezki": {"wyniki": "/w"}, "strona": {"bind": "127.0.0.1", "port": 1, "token": "a" * 24}}
        surowy = "A" * 24
        self.assertEqual(konfiguracja.sprawdz({**podstawa, "wysylka": {"api_token": surowy}})["wysylka"]["api_token"], surowy)
        with mock.patch.dict(os.environ, {"CV_TEST_API": "b" * 30}):
            self.assertEqual(konfiguracja.sprawdz({**podstawa, "wysylka": {"api_token": "env:CV_TEST_API"}})["wysylka"]["api_token"], "b" * 30)
        with self.assertRaises(BladKonfiguracji):
            konfiguracja.sprawdz({**podstawa, "wysylka": {"api_token": "env:CV_NIE_MA_TAKIEJ"}})


class TestStopkaListu(unittest.TestCase):
    def test_stopka_z_pliku_kandydata_albo_wlasny_html_albo_brak(self):
        m = _modul("list_md2html", KORZEN / "bin/list-md2html.py")
        with tempfile.TemporaryDirectory() as t:
            k = Path(t) / "k.toml"
            k.write_text('imie="Anna"\nnazwisko="Wzorcowa"\nemail="a@example.test"\ntelefon="+48 000 000 000"\nkraj="Polska"\n', encoding="utf-8")
            s = m.stopka(k, "pl")
            self.assertIn("<strong>Anna Wzorcowa</strong>", s)
            self.assertIn("a@example.test", s)
            k.write_text('imie="Anna"\n[stopka]\npl="<p>moja stopka</p>"\n', encoding="utf-8")
            self.assertEqual(m.stopka(k, "pl"), "<p>moja stopka</p>")
            self.assertIn("Anna", m.stopka(k, "en"))
        self.assertEqual(m.stopka(None, "pl"), "")


class TestPustaStopka(unittest.TestCase):
    def test_list_bez_stopki_zglasza_uwage_na_stderr_a_krok_dopisuje_pytanie(self):
        with tempfile.TemporaryDirectory() as t:
            md = Path(t) / "list.md"
            md.write_text("Szanowni Państwo,\ntreść\n", encoding="utf-8")
            w = subprocess.run([sys.executable, str(KORZEN / "bin/list-md2html.py"), str(md)], capture_output=True, text=True)
            self.assertEqual(w.returncode, 0)
            self.assertIn("UWAGA: brak stopki", w.stderr)
        zrodlo = (KORZEN / "automat/kroki_wyjscie.py").read_text(encoding="utf-8")
        self.assertIn('"UWAGA: brak stopki" in (w.stderr or "")', zrodlo)


class TestRaportOfert(unittest.TestCase):
    def test_bez_zmiennych_raport_powstaje_z_niedostepnym_statusem_i_kodem_0(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t)
            (repo / "wyniki").mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith("CV_MATCH_BASEROW")}
            env["CV_MATCH_DOMKNIETE"] = str(repo / "nie-ma-domkniete.json")
            w = subprocess.run(
                [sys.executable, str(KORZEN / "skills/raport-ofert/bin/raport-ofert.py"), "--base", str(repo), "--out", str(repo / "r.html")],
                env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(w.returncode, 0, w.stderr[-400:])
            self.assertIn("NIEDOSTĘPNE", w.stdout)
            self.assertIn("brak domknięć ręcznych", w.stdout)
            self.assertTrue((repo / "r.html").is_file())


if __name__ == "__main__":
    unittest.main()
