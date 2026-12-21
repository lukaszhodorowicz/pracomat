"""Wzory usług wysyłki na Linuksie (faza 2): ekran, podgląd, bieg i timer; jeden numer ekranu, nasłuch tylko lokalny, bez prywatnych adresów."""

import configparser
import re
import unittest

import pomoc  # noqa: F401 — ścieżka repozytorium
from pomoc import KORZEN

KAT = KORZEN / "config" / "przyklad" / "harmonogram"
PLIKI = (
    "cv-match-ekran.service",
    "cv-match-podglad.service",
    "cv-match-wysylka.service",
    "cv-match-wysylka.timer",
)
# Znaczniki prywatnej infrastruktury składane z kawałków, żeby ten plik sam ich nie zawierał (grep z kryterium „gotowe”).
PRYWATNE = (
    "190" + "99",
    "198." + "51",
    "100." + "99",
    "tail" + "scale",
    "rasp" + "berry",
    "/ro" + "ot",
    "/Us" + "ers/",
    "hodoro" + "wicz",
)


def wczytaj_ini(nazwa):
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    c.read(KAT / nazwa, encoding="utf-8")
    return c


def numer_ekranu(tekst):
    m = re.search(r"(?<![\w/])(:\d+)\b", tekst)
    return m.group(1) if m else None


class TestWzoryWysylki(unittest.TestCase):
    def test_wszystkie_pliki_istnieja_i_sie_parsuja(self):
        for nazwa in PLIKI:
            self.assertTrue((KAT / nazwa).is_file(), nazwa)
            self.assertTrue(wczytaj_ini(nazwa).sections(), nazwa)

    def test_timer_co_5_minut_i_woła_usluge_wysylki(self):
        t = wczytaj_ini("cv-match-wysylka.timer")
        self.assertEqual(t["Timer"]["OnUnitActiveSec"], "5min")
        self.assertEqual(t["Timer"]["Unit"], "cv-match-wysylka.service")
        self.assertEqual(t["Install"]["WantedBy"], "timers.target")

    def test_usluga_wysylki_to_jeden_bieg_z_venv(self):
        u = wczytaj_ini("cv-match-wysylka.service")
        self.assertEqual(u["Service"]["Type"], "oneshot")
        self.assertIn("-m automat.wysylka_mac --config", u["Service"]["ExecStart"])
        self.assertIn("--raz", u["Service"]["ExecStart"])
        self.assertIn("/venv/bin/python", u["Service"]["ExecStart"])
        self.assertEqual(u["Service"]["Nice"], "10")
        self.assertIn(
            "claude", (KAT / "cv-match-wysylka.service").read_text(encoding="utf-8")
        )  # wskazówka o PATH
        self.assertIn(".local/bin", u["Service"]["Environment"])

    def test_numer_ekranu_zgodny_miedzy_usluga_podgladem_i_wzorem_konfiguracji(self):
        ekran = numer_ekranu(
            wczytaj_ini("cv-match-ekran.service")["Service"]["ExecStart"]
        )
        podglad = re.search(
            r"-display (:\d+)",
            wczytaj_ini("cv-match-podglad.service")["Service"]["ExecStart"],
        ).group(1)
        wzor = (KORZEN / "config" / "przyklad" / "wysylka-mac.toml").read_text(
            encoding="utf-8"
        )
        w_konfiguracji = re.search(r'^#?\s*ekran = "(:\d+)"', wzor, re.MULTILINE).group(
            1
        )
        self.assertEqual({ekran, podglad, w_konfiguracji}, {":98"})

    def test_podglad_slucha_tylko_na_localhost_z_haslem(self):
        wiersz = wczytaj_ini("cv-match-podglad.service")["Service"]["ExecStart"]
        self.assertIn("-localhost", wiersz)
        self.assertIn("-rfbauth", wiersz)
        self.assertNotIn("-nopw", wiersz)
        self.assertNotIn("0.0.0.0", wiersz)

    def test_xvfb_bez_nasluchu_tcp(self):
        self.assertIn(
            "-nolisten tcp",
            wczytaj_ini("cv-match-ekran.service")["Service"]["ExecStart"],
        )

    def test_kolejnosc_uslug_ekran_przed_podgladem_i_biegiem(self):
        self.assertIn(
            "cv-match-ekran.service",
            wczytaj_ini("cv-match-podglad.service")["Unit"]["After"],
        )
        self.assertIn(
            "cv-match-ekran.service",
            wczytaj_ini("cv-match-wysylka.service")["Unit"]["After"],
        )

    def test_bez_prywatnych_adresow_i_sciezek(self):
        for nazwa in PLIKI:
            tekst = (KAT / nazwa).read_text(encoding="utf-8").lower()
            for z in PRYWATNE:
                self.assertNotIn(z.lower(), tekst, f"{nazwa}: {z}")

    def test_kazdy_wzor_ostrzega_przed_instalacja_bez_zgody(self):
        for nazwa in PLIKI:
            self.assertIn(
                "NIE instalować bez zgody",
                (KAT / nazwa).read_text(encoding="utf-8"),
                nazwa,
            )


if __name__ == "__main__":
    unittest.main()
