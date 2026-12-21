"""Testy skryptu bin/porownaj-czujki.py: rozpoznanie portalu po kluczu, okno czasu, liczenie zgodności (Baserow z atrapy)."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atrapy import KORZEN

spec = importlib.util.spec_from_file_location("porownaj_czujki", KORZEN / "bin" / "porownaj-czujki.py")
porownaj_czujki = importlib.util.module_from_spec(spec)
spec.loader.exec_module(porownaj_czujki)


class Zrodlo:
    """Atrapa MagazynBaserow: `strony(tab, parametry)` oddaje przygotowane strony (najnowsze pierwsze)."""

    def __init__(self, tabele):
        self.tabele = tabele
        self.zapytania = []

    def strony(self, tab, parametry=""):
        self.zapytania.append((tab, parametry))
        yield from self.tabele[tab]


def wiersz(pobrano, job_id="", url=""):
    return {"Pobrano": pobrano, "Job ID": job_id, "Job URL": url}


class TestPortalKlucza(unittest.TestCase):
    def test_rozpoznanie(self):
        k = porownaj_czujki.portal_klucza
        self.assertEqual(k("4485825855"), "linkedin")
        self.assertEqual(k("https://www.pracuj.pl/praca/x,oferta,1"), "pracuj")
        self.assertEqual(k("eurj_60197"), "euremotejobs")
        self.assertEqual(k("nofluff_abc"), "nofluffjobs")
        self.assertEqual(k("rr_firma/rola"), "remoterocketship")
        self.assertEqual(k("cokolwiek"), "inne")


class TestKluczeN8n(unittest.TestCase):
    def test_okno_czasu_pomija_za_nowe_i_konczy_na_pierwszym_starym(self):
        z = Zrodlo({
            625: [{"results": [wiersz("2026-11-06T15:00:00Z", "111"), wiersz("2026-11-06T14:00:00Z", "222"), wiersz("2026-11-06T13:00:00Z", "333"),
                               wiersz("2026-11-06T12:00:00Z", "444")]}, {"results": [wiersz("2026-11-06T11:00:00Z", "555")]}],
            624: [{"results": [wiersz("2026-11-06T14:10:00Z", url="https://www.pracuj.pl/praca/a,oferta,1")]}],
        })
        wynik = porownaj_czujki.klucze_n8n(z, [625, 624], "2026-11-06T12:30:00Z", "2026-11-06T14:30:00Z")
        self.assertEqual(wynik["linkedin"], {"222", "333"})  # 111 po oknie, 444 i 555 przed oknem
        self.assertEqual(wynik["pracuj"], {"https://www.pracuj.pl/praca/a,oferta,1"})
        self.assertEqual(z.zapytania[0], (625, "order_by=-Pobrano"))

    def test_remote_rocketship_jest_pomijany(self):
        z = Zrodlo({625: [{"results": [wiersz("2026-11-06T14:00:00Z", "rr_x/y"), wiersz("2026-11-06T14:00:00Z", "999")]}]})
        wynik = porownaj_czujki.klucze_n8n(z, [625], "2026-11-06T12:00:00Z", "2026-11-06T15:00:00Z")
        self.assertEqual(wynik, {"linkedin": {"999"}})


class TestPorownaj(unittest.TestCase):
    def test_pokrycie_braki_i_nadmiar(self):
        czujka = {"linkedin": {"1", "2", "3"}, "pracuj": {"u1"}}
        n8n = {"linkedin": {"2", "3", "4"}, "pracuj": {"u1"}}
        wiersze, razem_n8n, wspolne, pokrycie = porownaj_czujki.porownaj(czujka, n8n)
        self.assertEqual((razem_n8n, wspolne), (4, 3))
        self.assertAlmostEqual(pokrycie, 0.75)
        li = next(w for w in wiersze if w[0] == "linkedin")
        self.assertEqual((li[1], li[2], li[3], li[4], li[5]), (3, 3, 2, ["4"], ["1"]))

    def test_brak_wierszy_n8n_to_brak_pokrycia(self):
        self.assertIsNone(porownaj_czujki.porownaj({"linkedin": {"1"}}, {})[3])

    def test_klucze_czujki_bez_rr(self):
        wynik = porownaj_czujki.klucze_czujki([{"klucz": "5"}, {"klucz": "rr_a/b"}, {"klucz": "wwr_x"}])
        self.assertEqual(wynik, {"linkedin": {"5"}, "weworkremotely": {"wwr_x"}})


class TestMain(unittest.TestCase):
    def test_kod_wyjscia_zalezy_od_progu(self):
        z = Zrodlo({625: [{"results": [wiersz("2026-11-06T14:00:00Z", "1"), wiersz("2026-11-06T14:00:00Z", "2")]}], 624: [{"results": []}]})
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "w.json"
            plik.write_text(json.dumps([{"klucz": "1"}]))
            argv = ["--wynik-json", str(plik), "--url", "https://b.test", "--od", "2026-11-06T13:00:00Z", "--do", "2026-11-06T15:00:00Z"]
            with mock.patch.object(porownaj_czujki, "MagazynBaserow", return_value=z), contextlib.redirect_stdout(io.StringIO()) as wy:
                kod = porownaj_czujki.main(argv)
                kod_niski_prog = porownaj_czujki.main(argv + ["--prog", "0.4"])
        self.assertEqual(kod, 1)  # pokrycie 50% < 90%
        self.assertEqual(kod_niski_prog, 0)
        self.assertIn("ZGODNOŚĆ: czujka pokrywa 50.0%", wy.getvalue())


class TestPustaOdpowiedz(unittest.TestCase):
    def test_zero_wierszy_n8n_w_oknie_to_kod_niezerowy(self):
        z = Zrodlo({625: [{"results": []}], 624: [{"results": []}]})
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "w.json"
            plik.write_text(json.dumps([{"klucz": "1"}]))
            argv = ["--wynik-json", str(plik), "--url", "https://b.test", "--od", "2026-11-06T13:00:00Z", "--do", "2026-11-06T15:00:00Z"]
            with mock.patch.object(porownaj_czujki, "MagazynBaserow", return_value=z), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as blad:
                kod = porownaj_czujki.main(argv)
        self.assertNotEqual(kod, 0)
        self.assertIn("brak wierszy n8n", blad.getvalue())


class TestFiltrPortali(unittest.TestCase):
    def test_portal_ogranicza_porownanie(self):
        z = Zrodlo({625: [{"results": [wiersz("2026-11-06T14:00:00Z", "1"), wiersz("2026-11-06T14:00:00Z", "wwr_x")]}], 624: [{"results": []}]})
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "w.json"
            plik.write_text(json.dumps([{"klucz": "1"}]))
            argv = ["--wynik-json", str(plik), "--url", "https://b.test", "--od", "2026-11-06T13:00:00Z", "--do", "2026-11-06T15:00:00Z"]
            with mock.patch.object(porownaj_czujki, "MagazynBaserow", return_value=z), contextlib.redirect_stdout(io.StringIO()) as wy:
                self.assertEqual(porownaj_czujki.main(argv), 1)  # wwr_x jest tylko w n8n: pokrycie 50%
                self.assertEqual(porownaj_czujki.main(argv + ["--portal", "linkedin"]), 0)  # sam LinkedIn: 100%
        self.assertNotIn("weworkremotely", wy.getvalue().split("ZGODNOŚĆ")[-1])


if __name__ == "__main__":
    unittest.main()
