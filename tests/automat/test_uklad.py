"""Testy układu: każdy plik automat/*.py i odsiew/*.py ma do 300 linii i docstring; w kodzie i wzorach nie ma danych prywatnych."""

import ast
import unittest

from pomoc import KORZEN

# Znaczniki złożone z kawałków, żeby ten plik sam ich nie zawierał (grep z kryterium „gotowe” ma dać zero).
ZNACZNIKI = ("/Us" + "ers/", "hodoro" + "wicz", "prywatna" + "-domena", "198." + "18." + "250")
KATALOGI = ("automat", "czujka", "odsiew", "config/przyklad", "tests/automat")  # tests/czujka: kod sprawdza test_czujka_zakazy (fixtures to cudze odpowiedzi portali)
# Odsiew bez serwera właściciela, bez zapasowego silnika i bez komunikatora na stałe (faza 3 planu bez n8n).
ZNACZNIKI_ODSIEWU = ("/ro" + "ot", "deep" + "seek", "tele" + "gram", "112" + "35")


class TestUklad(unittest.TestCase):
    def test_kazdy_modul_ma_do_300_linii_i_docstring(self):
        pliki = sorted((KORZEN / "automat").glob("*.py"))
        self.assertGreaterEqual(len(pliki), 9)
        odsiew = sorted((KORZEN / "odsiew").glob("*.py"))
        self.assertGreaterEqual(len(odsiew), 10)
        for p in pliki + odsiew:
            tekst = p.read_text(encoding="utf-8")
            self.assertLessEqual(
                len(tekst.splitlines()), 300, f"{p.name} ma za dużo linii"
            )
            doc = ast.get_docstring(ast.parse(tekst))
            self.assertTrue(doc and len(doc.strip()) > 10, f"{p.name} bez docstringu")

    def test_wymagane_moduly_istnieja(self):
        for nazwa in (
            "__init__",
            "konfiguracja",
            "magazyn",
            "dedup",
            "wybor",
            "stan",
            "strona",
            "serwer_strony",
            "uruchom",
        ):
            self.assertTrue((KORZEN / "automat" / f"{nazwa}.py").is_file(), nazwa)

    def test_odsiew_ma_moduly_z_planu(self):
        for nazwa in ("uruchom", "opisy", "worek", "ocena_wymogow", "ocena_uruchom", "zwiad", "koszty", "raport", "prompty"):
            self.assertTrue((KORZEN / "odsiew" / f"{nazwa}.py").is_file(), nazwa)

    def test_odsiew_bez_serwera_i_starych_silnikow(self):
        for p in (KORZEN / "odsiew").glob("*.py"):
            tekst = p.read_text(encoding="utf-8").lower()
            for z in ZNACZNIKI_ODSIEWU:
                self.assertNotIn(z, tekst, f"{p.relative_to(KORZEN)} zawiera {z!r}")

    def test_zero_danych_prywatnych_w_kodzie_wzorach_i_testach(self):
        for kat in KATALOGI:
            for p in (KORZEN / kat).rglob("*"):
                if not p.is_file() or p.suffix == ".pyc" or any(c.startswith(".") or c == "__pycache__" for c in p.relative_to(KORZEN).parts):
                    continue
                tekst = p.read_text(encoding="utf-8", errors="replace").lower()
                for z in ZNACZNIKI:
                    self.assertNotIn(
                        z.lower(),
                        tekst,
                        f"{p.relative_to(KORZEN)} zawiera znacznik prywatny",
                    )

    def test_wzory_konfiguracji_sa_poprawnym_toml(self):
        import tomllib

        wzory = sorted((KORZEN / "config" / "przyklad").glob("*.toml"))
        self.assertEqual(
            {p.name for p in wzory},
            {"automat.toml", "czujka.toml", "kandydat.toml", "systemy.toml", "wysylka-mac.toml", "modele.toml", "odsiew.toml"},
        )
        for p in wzory:
            with open(p, "rb") as f:
                tomllib.load(f)

    def test_wzor_automatu_przechodzi_walidacje_a_systemy_maja_sii_z_logowaniem(self):
        from automat import konfiguracja as k

        import shutil
        import tempfile
        from pathlib import Path

        wzor = KORZEN / "config" / "przyklad" / "automat.toml"
        with self.assertRaises(k.BladKonfiguracji) as e:  # wzorcowy token nie jest dozwolony
            k.wczytaj(str(wzor))
        self.assertIn("strona.token", str(e.exception))
        with tempfile.TemporaryDirectory() as t:
            kat = Path(t)
            shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", kat / "systemy.toml")
            tekst = wzor.read_text(encoding="utf-8").replace("ZMIEN-NA-LOSOWY-CIAG", "wylosowany-token-0123456789")
            (kat / "automat.toml").write_text(tekst, encoding="utf-8")
            kon = k.wczytaj(str(kat / "automat.toml"))
        self.assertEqual(kon.poziom, 1)
        self.assertEqual(
            set(kon.systemy),
            {
                "lever",
                "ashby",
                "workable",
                "greenhouse",
                "sii",
                "pracuj",
                "linkedin",
                "mail",
                "smartrecruiters",
            },
        )
        self.assertTrue(kon.systemy["smartrecruiters"].captcha)
        self.assertTrue(kon.systemy["sii"].wymaga_logowania)
        self.assertFalse(
            any(s.wymaga_logowania for n, s in kon.systemy.items() if n != "sii")
        )


if __name__ == "__main__":
    unittest.main()
