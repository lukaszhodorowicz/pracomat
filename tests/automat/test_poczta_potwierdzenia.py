"""Kanał mail (próba bez wysyłki, wysyłka po „klikam”), potwierdzenia z migawki poczty, parametr `dozwolone` bramki modelu."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from atrapa_safari import AtrapaKlienta, teczka
from automat import dowod, poczta_wysylka
from automat import stan as st
from automat.agent_wysylki import Stop
from automat.konfiguracja import Konfiguracja
from automat.przebieg_wysylki import pliki_teczki


def _modul(nazwa, plik):
    spec = importlib.util.spec_from_file_location(nazwa, plik)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class P:
    """Minimalny Przebieg dla kanału mail."""

    def __init__(self, tryb, kat):
        self.kon = Konfiguracja(
            {
                "poczta": {
                    "host": "smtp.example.test",
                    "port": 465,
                    "nadawca": "anna@example.test",
                    "haslo_keychain": "wpis",
                }
            }
        )
        self.z, self.teczka, self.klient = {"id": 4, "tryb": tryb}, kat, AtrapaKlienta()
        self.wynik = dowod.szkielet(self.z, "mail")


class AtrapaSMTP:
    wyslane = []

    def __init__(self, host, port, timeout):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, kto, haslo):
        pass

    def send_message(self, m):
        AtrapaSMTP.wyslane.append(m)
        return {}


class TestMail(unittest.TestCase):
    def setUp(self):
        self.kat = teczka(kanal="mailto:rekrutacja@example.test", list_=False, test=self)
        (self.kat / "mail-do-pracodawcy.md").write_text(
            "Temat: Aplikacja\n\nDzień dobry, w załączeniu CV.\n"
        )
        self.d, self.pliki = pliki_teczki(self.kat)

    def test_proba_zapisuje_eml_i_nic_nie_wysyla(self):
        with tempfile.TemporaryDirectory() as t:
            p, kat = P("proba", self.kat), Path(t)
            stan, _ = poczta_wysylka.wyslij(p, self.d, self.pliki, kat, smtp=None)
            self.assertEqual(stan, st.PROBA)
            self.assertIn(b"rekrutacja@example.test", (kat / "mail-proba.eml").read_bytes())
            self.assertEqual(p.klient.kliki, [])

    def test_wysylka_po_klikam(self):
        p = P("reczna", self.kat)
        with tempfile.TemporaryDirectory() as t, mock.patch.object(poczta_wysylka, "haslo", return_value="x"):
            stan, _ = poczta_wysylka.wyslij(
                p, self.d, self.pliki, Path(t), smtp=AtrapaSMTP
            )
        self.assertEqual((stan, p.klient.kliki), (st.WYSLANA, [4]))
        self.assertEqual(AtrapaSMTP.wyslane[-1]["Subject"], "Aplikacja")

    def test_brak_tresci_to_stop(self):
        (self.kat / "mail-do-pracodawcy.md").unlink()
        with tempfile.TemporaryDirectory() as t, self.assertRaises(Stop):
            poczta_wysylka.wyslij(
                P("proba", self.kat), self.d, self.pliki, Path(t)
            )


class TestPotwierdzenia(unittest.TestCase):
    def setUp(self):
        self.m = _modul(
            "sprawdz_potwierdzenia", pomoc.KORZEN / "bin" / "sprawdz-potwierdzenia.py"
        )
        self.w = {
            "tab": 625,
            "wiersz": 7,
            "firma": "Alfa Studio",
            "zakonczono": "2026-11-04T10:00:00+01:00",
        }

    def mail(self, **kw):
        return {
            "from": "Alfa <no-reply@ashbyhq.com>",
            "subject": "Thanks for applying to Alfa Studio",
            "date": "Wed, 04 Nov 2026 10:30:00 +0100",
            "body": "",
            **kw,
        }

    def test_trafienie_z_systemu_z_nazwa_firmy(self):
        self.assertTrue(self.m.pasuje(self.mail(), self.w, ("ashbyhq.com",)))

    def test_mail_sprzed_wysylki_albo_innej_firmy(self):
        self.assertFalse(
            self.m.pasuje(
                self.mail(date="Tue, 03 Nov 2026 10:00:00 +0100"),
                self.w,
                ("ashbyhq.com",),
            )
        )
        self.assertFalse(
            self.m.pasuje(
                self.mail(subject="Thanks for applying to Beta"),
                self.w,
                ("ashbyhq.com",),
            )
        )

    def test_bez_frazy_potwierdzenia(self):
        self.assertFalse(
            self.m.pasuje(
                self.mail(subject="Alfa Studio newsletter"), self.w, ("ashbyhq.com",)
            )
        )


class TestDozwoloneWBramce(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(pomoc.KORZEN / "vps"))
        self.model = _modul("model_test_dozwolone", pomoc.KORZEN / "vps" / "model.py")
        self.cmd = []
        self.polityka = None

        def run(cmd, **kw):
            self.cmd.append(cmd)
            if "--mcp-config" in cmd:
                konfig = json.loads(cmd[cmd.index("--mcp-config") + 1])
                args = konfig["mcpServers"]["cv_match_narzedzia"]["args"]
                self.polityka = json.loads(Path(args[1]).read_text(encoding="utf-8"))
            return mock.Mock(
                returncode=0,
                stdout=json.dumps({"result": "ok", "is_error": False}),
                stderr="",
            )

        p = mock.patch.object(self.model.subprocess, "run", side_effect=run)
        p.start()
        self.addCleanup(p.stop)
        self.model.os.environ["CLAUDE_BIN"] = sys.executable

    def _flagi(self, i):
        c = self.cmd[i]
        return c[c.index("--tools") + 1], (
            c[c.index("--allowedTools") + 1] if "--allowedTools" in c else None
        )

    def test_goly_bash_bez_dozwolone_odmowa(self):
        with self.assertRaises(self.model.BladModelu):
            self.model.uruchom_agenta("zadanie", "Bash")
        self.assertEqual(self.cmd, [])

    def test_dozwolone_zaweza_zgode(self):
        self.model.uruchom_agenta(
            "zadanie", "Bash", dozwolone="Bash(python3 /x/narzedzia_agenta.py:*)"
        )
        self.assertEqual(self._flagi(0), ("", "mcp__cv_match_narzedzia__bash"))
        self.assertEqual(self.polityka["dozwolone"], ["Bash(python3 /x/narzedzia_agenta.py:*)"])

    def test_odsiew_bez_narzedzi_bez_zmian(self):
        self.model.zapytaj_model("system", "treść", model="m", wysilek="low", prob=1)
        self.assertEqual(self._flagi(0), ("", None))


if __name__ == "__main__":
    unittest.main()
