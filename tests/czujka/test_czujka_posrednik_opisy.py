"""Pobieranie opisów ofert (bin/dociagnij_opisy.py, odsiew i bramka potoku) przez pośrednika portalu z czujka.toml, wybranego po domenie adresu."""

import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atrapy import KORZEN

from czujka import posrednik

SOCKS = "socks5h://127.0.0.1:1080"  # adres wymyślony do testów
HTTP = "http://127.0.0.1:3128"


def modul_opisow():
    spec = importlib.util.spec_from_file_location("dociagnij_opisy_test", str(KORZEN / "bin" / "dociagnij_opisy.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Odp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Zapis:
    """Atrapa otwieracza: zapisuje pełne adresy i treść żądań, odpowiada podaną treścią (albo JSON-em FlareSolverr)."""

    def __init__(self, tresc="<html>strona</html>"):
        self.adresy, self.ladunki, self.tresc = [], [], tresc

    def __call__(self, zapytanie, timeout=None):
        self.adresy.append(zapytanie.full_url)
        if zapytanie.data:
            self.ladunki.append(json.loads(zapytanie.data))
            return Odp(json.dumps({"status": "ok", "solution": {"status": 200, "response": "<html>z flaresolverr</html>"}}).encode())
        return Odp(self.tresc.encode())


class Srodowisko:
    """Wspólne tło: brak zmiennych konfiguracji, atrapa otwieracza pośrednika i atrapa `urllib.request.urlopen` (droga bezpośrednia)."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.bezp, self.przez = Zapis(), Zapis()
        self.fabryka = mock.Mock(side_effect=lambda adres: self.przez)
        env = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith(("CV_CZUJKA", "CV_MATCH_"))}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for p in (
            mock.patch("czujka.posrednik.otwieracz_przez_posrednika", self.fabryka),
            mock.patch("czujka.http.otwieracz_przez_posrednika", self.fabryka),
            mock.patch("urllib.request.urlopen", self.bezp),
            mock.patch("czujka.posrednik._otwieracze", {}),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.d = modul_opisow()

    def konfiguracja(self, tresc: str, nazwa="czujka.toml") -> Path:
        p = self.kat / nazwa
        p.write_text(tresc, encoding="utf-8")
        os.environ["CV_CZUJKA_CONFIG"] = str(p)
        return p


class TestPosrednikDlaOpisow(Srodowisko, unittest.TestCase):
    def test_strona_oferty_euremotejobs_idzie_przez_posrednika_portalu_a_nie_z_adresu_serwera(self):
        self.konfiguracja(f'[portale.euremotejobs]\nposrednik = "{SOCKS}"\n')
        tekst = self.d.fetch_txt("https://euremotejobs.com/job/abc/")
        self.assertEqual(tekst, "<html>strona</html>")
        self.assertEqual(self.przez.adresy, ["https://euremotejobs.com/job/abc/"])
        self.assertEqual(self.fabryka.call_args_list, [mock.call(SOCKS)])
        self.assertEqual([a for a in self.bezp.adresy if "euremotejobs.com" in a], [])

    def test_to_samo_dla_linkedin_com_a_portal_bez_klucza_idzie_bezposrednio(self):
        self.konfiguracja(f'[portale.linkedin]\nposrednik = "{HTTP}"\n[portale.jobicy]\n')
        self.d.fetch_txt("https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/123")
        self.d.fetch_txt("https://jobicy.com/jobs/1")
        self.assertEqual(self.przez.adresy, ["https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/123"])
        self.assertEqual(self.bezp.adresy, ["https://jobicy.com/jobs/1"])

    def test_bez_konfiguracji_albo_z_pustym_kluczem_strona_idzie_bezposrednio(self):
        self.d.fetch_txt("https://euremotejobs.com/job/abc/")  # brak pliku czujka.toml
        self.konfiguracja('[portale.euremotejobs]\nposrednik = ""\n')
        self.d.fetch_txt("https://euremotejobs.com/job/def/")
        self.assertEqual(self.przez.adresy, [])
        self.assertEqual(len(self.bezp.adresy), 2)

    def test_opis_dla_eurj_z_zapasem_flaresolverr_wysyla_posrednika_do_przegladarki_a_nie_idzie_z_serwera(self):
        # strona bez JobPosting → zapas przez FlareSolverr: ten też musi iść przez pośrednika (adres serwera dostaje wyzwanie Cloudflare)
        self.konfiguracja(f'[portale.euremotejobs]\nposrednik = "{SOCKS}"\n')
        self.d.opis_dla({"Job ID": "eurj_1", "Job URL": "https://euremotejobs.com/job/abc/"})
        self.assertEqual(self.przez.adresy, ["https://euremotejobs.com/job/abc/"])
        (zadanie,) = self.bezp.ladunki
        self.assertEqual(zadanie["url"], "https://euremotejobs.com/job/abc/")
        self.assertEqual(zadanie["proxy"], {"url": "socks5://127.0.0.1:1080"})  # socks5h → socks5: przeglądarka sama rozwiązuje nazwy
        self.assertEqual([a for a in self.bezp.adresy if "euremotejobs.com" in a], [])

    def test_crawl4ai_nie_dostaje_adresu_portalu_z_posrednikiem(self):
        self.konfiguracja(f'[portale.remoterocketship]\nposrednik = "{HTTP}"\n')
        self.d.CRAWL4AI_URL = "http://crawl.test/crawl"
        self.d.fetch_crawl4ai("https://www.remoterocketship.com/pl/company/x/jobs/y")
        self.assertEqual(self.przez.adresy, ["https://www.remoterocketship.com/pl/company/x/jobs/y"])
        self.assertEqual(self.bezp.adresy, [])

    def test_plik_obok_odsiewu_i_poprawne_adresy_w_funkcji_pomocniczej(self):
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")
        (self.kat / "czujka.toml").write_text(f'[portale.pracuj]\nposrednik = "{HTTP}"\n', encoding="utf-8")
        os.environ["CV_MATCH_ODSIEW"] = str(self.kat / "odsiew.toml")
        self.assertEqual(posrednik.posrednik_dla_adresu("https://www.pracuj.pl/praca/x,oferta,1"), HTTP)
        self.assertEqual(posrednik.posrednik_dla_adresu("https://nie-pracuj.pl.example.test/"), "")
        self.assertEqual(posrednik.posrednik_dla_adresu(""), "")
        self.assertEqual(posrednik.dla_flaresolverra(HTTP), {"proxy": {"url": HTTP}})
        self.assertEqual(posrednik.dla_flaresolverra("socks5://u%40:h@127.0.0.1:1"), {"proxy": {"url": "socks5://127.0.0.1:1", "username": "u@", "password": "h"}})
        self.assertEqual(posrednik.dla_flaresolverra(""), {})

    def test_zmiana_pliku_widoczna_od_razu_takze_przy_tym_samym_czasie_modyfikacji(self):
        # zegar pliku bywa zgrubny (CI): zapis w tej samej chwili nie może oddawać starego wyniku
        p = self.konfiguracja(f'[portale.linkedin]\nposrednik = "{SOCKS}"\n')
        os.utime(p, ns=(10**18, 10**18))
        self.assertEqual(posrednik.posrednik_dla_adresu("https://www.linkedin.com/x"), SOCKS)
        p.write_text('[portale.linkedin]\nposrednik = ""\n', encoding="utf-8")
        os.utime(p, ns=(10**18, 10**18))
        self.assertEqual(posrednik.posrednik_dla_adresu("https://www.linkedin.com/x"), "")

    def test_zepsuty_plik_to_polaczenie_bezposrednie_z_ostrzezeniem(self):
        self.konfiguracja('[portale.euremotejobs]\nposrednik = "zly adres"\n')
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err, mock.patch("czujka.posrednik._ostrzezono", set()):
            self.assertEqual(posrednik.posrednik_dla_adresu("https://euremotejobs.com/x"), "")
        self.assertIn("UWAGA (pośrednik)", err.getvalue())

    def test_odsiew_pobierz_strone_ma_ta_sama_droge_dla_pracuj_przez_flaresolverr_i_dla_zwyklej_strony(self):
        from odsiew import opisy

        self.konfiguracja(f'[portale.pracuj]\nposrednik = "{HTTP}"\n[portale.euremotejobs]\nposrednik = "{SOCKS}"\n')
        with mock.patch.dict(opisy.ust.OPISY, {"flaresolverr_url": "http://fs.test/v1", "crawl4ai_url": "http://crawl.test/crawl"}, clear=True):
            opisy.pobierz_strone("https://www.pracuj.pl/praca/x,oferta,1")
            opisy.pobierz_strone("https://euremotejobs.com/job/abc/")
        (zadanie,) = self.bezp.ladunki
        self.assertEqual(zadanie["proxy"], {"url": HTTP})  # FlareSolverr dostaje pośrednika portalu
        self.assertEqual(self.przez.adresy, ["https://euremotejobs.com/job/abc/"])  # Crawl4AI pominięty: strona przez pośrednika
        self.assertNotIn("http://crawl.test/crawl", self.bezp.adresy)


class TestLinkedInPrzezPosrednika(Srodowisko, unittest.TestCase):
    """Dociąganie opisów LinkedIna w odsiewie i bin/linkedin-api.py: klient dostaje pośrednika z `[portale.linkedin] posrednik`."""

    def test_dociagacz_odsiewu_bez_wlasnego_klienta_ma_posrednika_a_z_podanym_klientem_go_nie_rusza(self):
        from czujka.http import Http
        from odsiew import opisy_linkedin

        self.konfiguracja(f'[portale.linkedin]\nposrednik = "{SOCKS}"\n')
        self.assertEqual(opisy_linkedin.Dociagacz().http.posrednik, SOCKS)
        wlasny = Http(odstep_s=0)
        self.assertEqual(opisy_linkedin.Dociagacz(http=wlasny).http.posrednik, "")
        self.konfiguracja('[portale.linkedin]\nposrednik = ""\n')
        self.assertEqual(opisy_linkedin.Dociagacz().http.posrednik, "")

    def test_dociagacz_wysyla_strone_ogloszenia_przez_posrednika(self):
        from odsiew import opisy_linkedin

        self.konfiguracja(f'[portale.linkedin]\nposrednik = "{HTTP}"\n')
        dociagacz = opisy_linkedin.Dociagacz(spij=lambda s: None)
        dociagacz.http.odstep_s = 0
        dociagacz.opis({"Job ID": "123", "Job URL": "https://www.linkedin.com/jobs/view/123"})
        self.assertEqual(self.fabryka.call_args_list, [mock.call(HTTP)])
        self.assertEqual(len(self.przez.adresy), 1)
        self.assertIn("linkedin.com/jobs-guest/jobs/api/jobPosting/123", self.przez.adresy[0])
        self.assertEqual(self.bezp.adresy, [])

    def test_linkedin_api_cli_ustawia_posrednika_klientowi_czujki(self):
        import sys
        import tempfile

        from atrapy import AtrapaHttp, fx

        from czujka.zrodla import linkedin

        spec = importlib.util.spec_from_file_location("linkedin_api_test", KORZEN / "bin" / "linkedin-api.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        class Klient(AtrapaHttp):
            posrednik = None

            def ustaw_posrednika(self, adres):
                self.posrednik = adres

        listing = fx("li-listing.html")
        klient = Klient([(linkedin.BAZA_LISTING, lambda u, p, d: listing if p.get("start") == 0 else ""), (linkedin.BAZA_OFERTA, fx("li-oferta.html"))])
        self.konfiguracja(f'[portale.linkedin]\nposrednik = "{SOCKS}"\n')
        with tempfile.TemporaryDirectory() as t:
            yaml = Path(t) / "l.yaml"
            yaml.write_text(f"kolejnosc: [g]\ngrupy:\n  g:\n    - AI Consultant\nzapytan_naraz: 1\nplik_stanu: {t}/stan.json\n")
            argv = ["linkedin-api.py", "--konfig", str(yaml), "--do-pliku", str(Path(t) / "w.json"), "--bez-stanu"]
            with mock.patch.object(cli, "Http", lambda odstep_s=0: klient), mock.patch.object(sys, "argv", argv), mock.patch("sys.stdout", io.StringIO()):
                try:
                    cli.main()
                except SystemExit:
                    pass
        self.assertEqual(klient.posrednik, SOCKS)


if __name__ == "__main__":
    unittest.main()
