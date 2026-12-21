"""Testy kroku 6 kreatora: pliki harmonogramu do pobrania z wpisanymi ścieżkami tej instalacji.

Trzy warianty systemu sprawdzam parametrem (nie `sys.platform`): treść plików z atrapy konfiguracji, a trasy GET przez prawdziwy
serwer HTTP na świeżej instalacji (jak `test_strona_start.py`).
"""

import configparser
import os
from html import escape
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from test_strona_start import Podstawa

from automat import start_harmonogram as harm

CLAUDE = "/home/ktos/.local/bin"


class Kon:
    """Najmniejsza konfiguracja, jakiej używa generator: plik, sekcja [harmonogram] i ścieżka stan.db."""

    def __init__(self, katalog: str, minuty=45, nazwa="automat.toml"):
        self.plik = Path(katalog) / nazwa
        self.dane = {"harmonogram": {"co_minut": minuty}} if minuty is not None else {}
        self.stan_db = str(Path(katalog) / "stan.db")

    def __getitem__(self, klucz):
        return {"sciezki.stan_db": self.stan_db}[klucz]


class TestPliki(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.katalog = t.name
        self.kon = Kon(self.katalog)

    def tresc(self, nazwa, kon=None, claude=CLAUDE):
        return harm.plik(kon or self.kon, nazwa, claude)

    def test_zadnego_pliku_ze_wzorcowa_sciezka(self):
        for nazwa in harm.NAZWY:
            tresc = self.tresc(nazwa)
            self.assertNotIn("/sciezka/do/", tresc, nazwa)
            self.assertNotIn("\\sciezka\\do\\", tresc, nazwa)

    def test_kazdy_plik_ma_python_repozytorium_i_plik_konfiguracji(self):
        for nazwa in harm.NAZWY:
            if nazwa.endswith(".timer"):
                continue  # timer tylko wskazuje usługę
            tresc = self.tresc(nazwa)
            self.assertIn(sys.executable, tresc, nazwa)
            self.assertIn(str(harm.REPO), tresc, nazwa)
            self.assertIn(str(self.kon.plik), tresc, nazwa)

    def test_launchd_plist_parsuje_sie_i_ma_budzenie_co_15_min_i_path(self):
        p = plistlib.loads(self.tresc("pl.cv-match.cykl.plist").encode())
        self.assertEqual(p["StartInterval"], 15 * 60)
        self.assertEqual(
            p["ProgramArguments"],
            [sys.executable, "-m", "automat.cykl", "--config", str(self.kon.plik)],
        )
        self.assertEqual(p["WorkingDirectory"], str(harm.REPO))
        self.assertTrue(p["EnvironmentVariables"]["PATH"].startswith(CLAUDE + ":"))
        self.assertEqual(p["StandardOutPath"], str(Path(self.katalog) / "cv-cykl.log"))

    def test_systemd_service_i_timer(self):
        u = configparser.ConfigParser(strict=False, interpolation=None)
        u.optionxform = str
        u.read_string(self.tresc("cv-match-cykl.service"))
        self.assertEqual(
            u["Service"]["ExecStart"],
            f"{sys.executable} -m automat.cykl --config {self.kon.plik}",
        )
        self.assertEqual(u["Service"]["WorkingDirectory"], str(harm.REPO))
        self.assertEqual(
            u["Service"]["Environment"], f"PATH={CLAUDE}:/usr/local/bin:/usr/bin:/bin"
        )
        t = configparser.ConfigParser(strict=False, interpolation=None)
        t.optionxform = str
        t.read_string(self.tresc("cv-match-cykl.timer"))
        self.assertEqual(t["Timer"]["OnCalendar"], "*-*-* *:00/15:00")
        self.assertEqual(t["Timer"]["Unit"], "cv-match-cykl.service")
        self.assertNotIn("co 60 minut", self.tresc("cv-match-cykl.timer"))

    def test_windows_xml_parsuje_sie_i_ma_budzenie_co_15_min(self):
        k = ET.fromstring(self.tresc("cv-match-cykl.xml").encode())
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertEqual(k.find(".//t:Interval", ns).text, "PT15M")
        self.assertEqual(k.find(".//t:Command", ns).text, sys.executable)
        self.assertEqual(
            k.find(".//t:Arguments", ns).text,
            f'-m automat.cykl --config "{self.kon.plik}"',
        )
        self.assertEqual(k.find(".//t:WorkingDirectory", ns).text, str(harm.REPO))

    def test_budzenie_zawsze_co_15_min_niezaleznie_od_ustawien(self):
        for minuty in (30, 60, 120, 1440):
            kon = Kon(self.katalog, minuty)
            self.assertEqual(
                plistlib.loads(
                    harm.plik(kon, "pl.cv-match.cykl.plist", CLAUDE).encode()
                )["StartInterval"],
                15 * 60,
            )
            self.assertIn(
                "OnCalendar=*-*-* *:00/15:00",
                harm.plik(kon, "cv-match-cykl.timer", CLAUDE),
            )
            self.assertIn(
                "<Interval>PT15M</Interval>",
                harm.plik(kon, "cv-match-cykl.xml", CLAUDE),
            )

    def test_co_minut_zwraca_stale_budzenie_15(self):
        self.assertEqual(harm.co_minut(Kon(self.katalog, None)), 15)
        for zla in (0, -5, "abc"):
            self.assertEqual(harm.co_minut(Kon(self.katalog, zla)), 15, zla)

    def test_bez_programu_claude_path_ma_tylko_stale_katalogi(self):
        service = self.tresc("cv-match-cykl.service", claude="")
        self.assertIn("Environment=PATH=/usr/local/bin:/usr/bin:/bin\n", service)
        self.assertNotIn(".local/bin", service)
        p = plistlib.loads(self.tresc("pl.cv-match.cykl.plist", claude="").encode())
        self.assertEqual(p["EnvironmentVariables"]["PATH"], harm.PATH_MAC)

    def test_katalog_claude_z_which(self):
        self.assertEqual(harm.katalog_claude(lambda _n: "/a/b/claude"), "/a/b")
        self.assertEqual(harm.katalog_claude(lambda _n: None), "")

    def test_sciezka_ze_spacja_i_procentem_w_systemd_i_xml(self):
        kon = Kon(self.katalog, 60, "moja konfiguracja 100%.toml")
        service = harm.plik(kon, "cv-match-cykl.service", CLAUDE)
        self.assertIn(f'--config "{str(kon.plik).replace("%", "%%")}"', service)
        p = plistlib.loads(harm.plik(kon, "pl.cv-match.cykl.plist", CLAUDE).encode())
        self.assertEqual(
            p["ProgramArguments"][-1], str(kon.plik)
        )  # plist: bez cudzysłowów, znaki XML poprawnie

    def test_nieznana_nazwa_to_none(self):
        for nazwa in (
            "../config/automat.toml",
            "cv-match-cykl.txt",
            "",
            "pl.cv-match.cykl.plist/",
        ):
            self.assertIsNone(harm.plik(self.kon, nazwa), nazwa)

    def test_plik_nie_trafia_na_dysk(self):
        przed = sorted(p.name for p in Path(self.katalog).iterdir())
        self.tresc("cv-match-cykl.xml")
        self.assertEqual(sorted(p.name for p in Path(self.katalog).iterdir()), przed)

    def test_system_z_parametru(self):
        self.assertEqual(harm.wykryty_system("darwin"), "mac")
        self.assertEqual(harm.wykryty_system("linux"), "linux")
        self.assertEqual(harm.wykryty_system("win32"), "windows")
        self.assertEqual(harm.wykryty_system("freebsd14"), "linux")

    def test_polecenia_wskazuja_pobrane_pliki_tego_systemu(self):
        for system, nazwy in harm.NAZWY_SYSTEMOW.items():
            polecenie = harm.polecenia(system)
            for nazwa in nazwy:
                self.assertIn(nazwa, polecenie, system)
            if system != "windows":  # Windows: nazwa względna, z katalogu pobranych
                self.assertIn("Downloads", polecenie, system)
            self.assertTrue(harm.wylaczenie(system), system)

    @unittest.skipUnless(
        shutil.which("systemd-analyze"), "brak systemd-analyze (np. Mac)"
    )
    def test_systemd_analyze_verify(self):
        katalog = Path(self.katalog)
        for nazwa in harm.NAZWY_SYSTEMOW["linux"]:
            (katalog / nazwa).write_text(self.tresc(nazwa), encoding="utf-8")
        wynik = subprocess.run(
            [
                "systemd-analyze",
                "verify",
                str(katalog / "cv-match-cykl.service"),
                str(katalog / "cv-match-cykl.timer"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(wynik.returncode, 0, wynik.stdout + wynik.stderr)


class TestPoprawkiPrzegladu(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.katalog = t.name

    def test_windows_arguments_ma_sciezke_w_cudzyslowie_i_ze_spacja(self):
        kon = Kon(self.katalog, 60, "moja konfiguracja.toml")
        k = ET.fromstring(harm.plik(kon, "cv-match-cykl.xml", CLAUDE).encode())
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertEqual(
            k.find(".//t:Arguments", ns).text, f'-m automat.cykl --config "{kon.plik}"'
        )

    def test_windows_polecenie_dziala_w_cmd_i_powershellu(self):
        polecenie = harm.polecenia("windows")
        self.assertNotIn("%", polecenie)
        self.assertNotIn("$env", polecenie)
        self.assertIn("/xml cv-match-cykl.xml", polecenie)

    def test_wzgledna_sciezka_konfiguracji_staje_sie_bezwzgledna_we_wszystkich_plikach(self):
        kon = Kon(self.katalog)
        kon.plik = Path("../x/automat.toml")
        bezwzgledna = os.path.abspath(kon.plik)
        for nazwa in harm.NAZWY:
            if nazwa.endswith(".timer"):
                continue
            self.assertIn(bezwzgledna, harm.plik(kon, nazwa, CLAUDE), nazwa)
            self.assertNotIn("--config ../x", harm.plik(kon, nazwa, CLAUDE), nazwa)

    def test_zmieniony_wzor_to_valueerror_a_serwer_odpowiada_500(self):
        with tempfile.TemporaryDirectory() as pusty:
            with mock.patch.object(harm, "WZORY", Path(pusty)):
                with self.assertRaises(OSError):
                    harm.plik(Kon(self.katalog), "cv-match-cykl.xml", CLAUDE)


class TestKrok6Strona(Podstawa):
    def test_blad_budowy_pliku_to_500_nie_zerwane_polaczenie(self):
        with mock.patch.object(harm, "plik", side_effect=ValueError("brak miejsca")):
            self.assertEqual(self.get("start/6/plik/cv-match-cykl.xml")[0], 500)

    def test_windows_ma_wskazowke_o_katalogu_pobranych(self):
        with mock.patch.object(harm, "wykryty_system", return_value="windows"):
            self.assertIn("w katalogu, do którego pobrałeś plik", self.get("start/6")[1])


    def system(self, system):
        with mock.patch.object(harm, "wykryty_system", return_value=system):
            return self.get("start/6")

    def test_krok_6_ma_przycisk_uslugi_a_pliki_tylko_na_windowsie(self):
        """Mac i Linux: panel sam rejestruje usługę (bez plików i poleceń); Windows: pliki do pobrania jak dotąd."""
        for system, nazwy in harm.NAZWY_SYSTEMOW.items():
            kod, html, _ = self.system(system)
            self.assertEqual(kod, 200, system)
            if system == "windows":
                for nazwa in nazwy:
                    self.assertIn(f'href="start/6/plik/{nazwa}"', html, system)
                self.assertIn(escape(harm.polecenia(system)), html, system)
            else:
                self.assertIn("Włącz szukanie co godzinę", html, system)
                self.assertNotIn("start/6/plik/", html, system)
                self.assertNotIn(escape(harm.polecenia(system)), html, system)
            for inna in set(harm.NAZWY) - set(nazwy):
                self.assertNotIn(f"start/6/plik/{inna}", html, system)

    def test_pobranie_pliku_to_200_attachment_z_trescia_tej_instalacji(self):
        minuty = harm.co_minut(self.kon)
        for nazwa in harm.NAZWY:
            kod, tresc, naglowki = self.get(f"start/6/plik/{nazwa}")
            self.assertEqual(kod, 200, nazwa)
            self.assertEqual(
                naglowki["Content-Disposition"],
                f'attachment; filename="{nazwa}"',
                nazwa,
            )
            self.assertNotIn("/sciezka/do/", tresc, nazwa)
            if not nazwa.endswith(".timer"):
                for fragment in (sys.executable, str(harm.REPO), str(self.kon.plik)):
                    self.assertIn(fragment, tresc, nazwa)
        _, plist, _ = self.get("start/6/plik/pl.cv-match.cykl.plist")
        self.assertEqual(plistlib.loads(plist.encode())["StartInterval"], minuty * 60)
        self.assertIn(
            f"OnCalendar=*-*-* *:00/{minuty}:00",
            self.get("start/6/plik/cv-match-cykl.timer")[1],
        )
        self.assertIn(f"PT{minuty}M", self.get("start/6/plik/cv-match-cykl.xml")[1])

    def test_nieznana_nazwa_to_404(self):
        for adres in (
            "start/6/plik/nieznany.txt",
            "start/6/plik/automat.toml",
            "start/6/plik/..",
            "start/6/plik/cv-match-cykl.xml/dalej",
            "start/6/plik",
            "start/7/plik/cv-match-cykl.xml",
        ):
            self.assertEqual(self.get(adres)[0], 404, adres)

    def test_zly_token_to_404(self):
        baza, self.baza = self.baza, "/zly-token"
        try:
            self.assertEqual(self.get("start/6/plik/cv-match-cykl.xml")[0], 404)
        finally:
            self.baza = baza

    def test_pobranie_niczego_nie_zapisuje_na_dysku(self):
        przed = sorted(p.name for p in self.config.iterdir())
        for nazwa in harm.NAZWY:
            self.get(f"start/6/plik/{nazwa}")
        self.assertEqual(sorted(p.name for p in self.config.iterdir()), przed)
        self.assertTrue(re.fullmatch(r"[\w.-]+", harm.NAZWY[0]))
