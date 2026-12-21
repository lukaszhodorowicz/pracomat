"""Testy wzorów harmonogramu: pliki dla launchd, systemd i Harmonogramu zadań się parsują i budzą cykl stale co 15 minut."""

import configparser
import plistlib
import unittest
import xml.etree.ElementTree as ET

from automat import harmonogram
from pomoc import KORZEN

KAT = KORZEN / "config" / "przyklad" / "harmonogram"
POLECENIE = ("automat.cykl", "--config")
BUDZENIE_MIN = harmonogram.BUDZENIE_MIN


def wczytaj_ini(nazwa: str) -> configparser.ConfigParser:
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    c.read(KAT / nazwa, encoding="utf-8")
    return c


class TestHarmonogram(unittest.TestCase):
    def test_launchd(self):
        with open(KAT / "pl.cv-match.cykl.plist", "rb") as f:
            p = plistlib.load(f)
        self.assertEqual(p["StartInterval"], BUDZENIE_MIN * 60)
        self.assertEqual(p["ProgramArguments"][1:4], ["-m", *POLECENIE][:3])
        self.assertIn("--config", p["ProgramArguments"])

    def test_systemd(self):
        t = wczytaj_ini("cv-match-cykl.timer")
        self.assertEqual(t["Timer"]["OnCalendar"], f"*-*-* *:00/{BUDZENIE_MIN}:00")
        self.assertEqual(t["Timer"]["Unit"], "cv-match-cykl.service")
        u = wczytaj_ini("cv-match-cykl.service")
        self.assertEqual(u["Service"]["Type"], "oneshot")
        self.assertIn("-m automat.cykl --config", u["Service"]["ExecStart"])
        self.assertEqual(u["Service"]["SuccessExitStatus"], "4")  # kod blokady cyklu nie jest błędem usługi

    def test_harmonogram_zadan_windows(self):
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        korzen = ET.parse(KAT / "cv-match-cykl.xml").getroot()
        self.assertEqual(korzen.find("t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", ns).text, f"PT{BUDZENIE_MIN}M")
        self.assertEqual(korzen.find("t:Settings/t:MultipleInstancesPolicy", ns).text, "IgnoreNew")
        self.assertIn("-m automat.cykl --config", korzen.find("t:Actions/t:Exec/t:Arguments", ns).text)


if __name__ == "__main__":
    unittest.main()
