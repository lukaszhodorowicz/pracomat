"""Testy tras panelu dopisane po przeglądzie krytyka: Chrome bez programu, plik w innym kodowaniu, „Sprawdź” na pliku binarnym, edycja grupy."""

import difflib
import unittest

from test_strona_ustawienia import Podstawa


class TestUwagiKrytyka(Podstawa):
    serwer_http = False

    def test_wyczyszczony_program_przy_chrome_to_400_a_plik_bez_zmiany(self):
        w = self.plik("wysylka-mac.toml")
        w.write_text(
            w.read_text(encoding="utf-8")
            .replace('rodzaj = "safari"', 'rodzaj = "chrome"')
            .replace('# program = "/usr/bin/google-chrome"', 'program = "/usr/bin/google-chrome"')
            .replace('# profil = "~/.local/state/cv-automat/chrome-profil"', 'profil = "/tmp/p"'),
            encoding="utf-8",
        )
        czas = w.stat().st_mtime_ns
        pola = self.formularz("konta")
        pola["przegladarka.program"] = [""]
        kod, html, _ = self.post("ustawienia/konta", pola)
        self.assertEqual(kod, 400)
        self.assertIn("przy Chrome to pole jest wymagane", html)
        self.assertEqual(w.stat().st_mtime_ns, czas)

    def test_plik_w_innym_kodowaniu_to_baner_a_nie_zerwane_polaczenie(self):
        self.plik("kandydat.toml").write_bytes('imie = "Łucja"\n'.encode("cp1250"))
        kod, html, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        self.assertIn("nie jest zapisany w UTF-8", html)

    def test_sprawdz_na_pliku_binarnym_to_komunikat_a_nie_500(self):
        binarny = self.dir / "binarny"
        binarny.write_bytes(bytes(range(128, 256)) * 4)
        pola = self.formularz("modele")
        pola["model.klucz"], pola["sprawdz"] = [f"plik:{binarny}"], ["model.klucz"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 200)
        self.assertIn("błąd odczytu", html)

    def test_dopisanie_stanowiska_do_grupy_linkedina_zmienia_jedna_linie(self):
        przed = self.plik("czujka.toml").read_text(encoding="utf-8")
        pola = self.formularz("szukanie")
        pola["portale.linkedin.grupy.marketing"] = [pola["portale.linkedin.grupy.marketing"][0] + "\nGrowth Lead"]
        self.assertEqual(self.post("ustawienia/szukanie", pola)[0], 303)
        po = self.plik("czujka.toml").read_text(encoding="utf-8")
        r = [l for l in difflib.unified_diff(przed.splitlines(), po.splitlines(), lineterm="", n=0) if l[:1] in "+-" and l[:3] not in ("+++", "---")]
        self.assertEqual(r, ['+    "Growth Lead",'])


if __name__ == "__main__":
    unittest.main()
