"""Testy konfiguracji: wymagane pola, poziomy 1-3, odmowa poziomu 3 bez zgody, dopasowanie systemu."""

import tempfile
import unittest
from pathlib import Path

import pomoc
from automat import konfiguracja as k

BAZA = """
poziom = {poziom}
zgoda_poziom_3 = "{zgoda}"
magazyn = "baserow"
[baserow]
url = "https://baserow.example.test"
tabele = [625]
[sciezki]
wyniki = "/x"
stan_db = ":memory:"
[strona]
bind = "127.0.0.1"
port = 1
token = "token-testowy-0123456789"
"""
SYSTEMY = '[lever]\ndomeny = ["jobs.lever.co"]\n'


class TestKonfiguracja(unittest.TestCase):
    def _katalog(self, poziom=1, zgoda="", tekst=None):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = Path(t.name)
        (d / "automat.toml").write_text(
            tekst or BAZA.format(poziom=poziom, zgoda=zgoda), encoding="utf-8"
        )
        (d / "systemy.toml").write_text(SYSTEMY, encoding="utf-8")
        return d / "automat.toml"

    def test_poprawna_konfiguracja_poziomu_1(self):
        kon = k.wczytaj(str(self._katalog()))
        self.assertEqual(kon.poziom, 1)
        self.assertEqual(kon["baserow.tabele"], [625])
        self.assertEqual(kon.dane["okno_dni"], 7)  # wartość domyślna
        self.assertIn("lever", kon.systemy)

    def test_poziom_3_bez_zgody_to_odmowa_startu(self):
        with self.assertRaises(k.BladKonfiguracji) as e:
            k.wczytaj(str(self._katalog(poziom=3, zgoda="")))
        self.assertIn("zgoda_poziom_3", str(e.exception))

    def test_poziom_3_ze_spacjami_zamiast_zgody_to_odmowa(self):
        with self.assertRaises(k.BladKonfiguracji):
            k.wczytaj(str(self._katalog(poziom=3, zgoda="   ")))

    def test_poziom_3_z_zgoda_przechodzi(self):
        self.assertEqual(
            k.wczytaj(str(self._katalog(poziom=3, zgoda="cytat, data"))).poziom, 3
        )

    def test_poziom_spoza_zakresu(self):
        for zly in (0, 4):
            with self.assertRaises(k.BladKonfiguracji):
                k.wczytaj(str(self._katalog(poziom=zly)))

    def test_brak_pola_podaje_jego_nazwe(self):
        tekst = BAZA.format(poziom=1, zgoda="").replace('token = "token-testowy-0123456789"\n', "")
        with self.assertRaises(k.BladKonfiguracji) as e:
            k.wczytaj(str(self._katalog(tekst=tekst)))
        self.assertIn("strona.token", str(e.exception))

    def test_token_strony_zle_przypadki_to_odmowa_startu(self):
        zle = {
            "wzorcowy": "ZMIEN-NA-LOSOWY-CIAG",
            "za krótki": "krotki-token-19-zn",
            "ze znakiem /": "abcdefghij/klmnopqrstuvwxyz",
            "ze spacją": "abcdefghij klmnopqrstuvwxyz",
        }
        for opis, token in zle.items():
            tekst = BAZA.format(poziom=1, zgoda="").replace("token-testowy-0123456789", token)
            with self.assertRaises(k.BladKonfiguracji, msg=opis) as e:
                k.wczytaj(str(self._katalog(tekst=tekst)))
            self.assertIn("strona.token", str(e.exception), opis)

    def test_token_strony_poprawny_przechodzi(self):
        tekst = BAZA.format(poziom=1, zgoda="").replace("token-testowy-0123456789", "aaaaaaaaaa-bbbbbbbbbb_cccccc")
        self.assertEqual(k.wczytaj(str(self._katalog(tekst=tekst))).poziom, 1)

    def test_przelom_dnia_domyslny_i_walidacja(self):
        self.assertEqual(k.wczytaj(str(self._katalog())).dane["przelom_dnia"], "18:00")
        tekst = "przelom_dnia = \"25:99\"\n" + BAZA.format(poziom=1, zgoda="")
        with self.assertRaises(k.BladKonfiguracji) as e:
            k.wczytaj(str(self._katalog(tekst=tekst)))
        self.assertIn("przelom_dnia", str(e.exception))

    def test_stan_db_ma_domyslna_sciezke_poza_syncthingiem(self):
        kon = k.wczytaj(str(self._katalog(tekst=BAZA.format(poziom=1, zgoda="").replace('stan_db = ":memory:"\n', ""))))
        self.assertEqual(kon["sciezki.stan_db"], k.STAN_DB_DOMYSLNY)
        self.assertIn(".local/state", kon["sciezki.stan_db"])

    def test_brak_pliku_i_brak_sciezki(self):
        with self.assertRaises(k.BladKonfiguracji):
            k.wczytaj("/nie/ma/takiego/automat.toml")

    def test_sciezka_ze_zmiennej_srodowiska(self):
        plik = self._katalog()
        stare = k.os.environ.get(k.ZMIENNA)
        k.os.environ[k.ZMIENNA] = str(plik)
        try:
            self.assertEqual(k.wczytaj().poziom, 1)
        finally:
            k.os.environ.pop(k.ZMIENNA, None)
            if stare is not None:
                k.os.environ[k.ZMIENNA] = stare

    def test_system_dla_adresu(self):
        s = pomoc.kon().systemy
        self.assertEqual(
            k.system_dla_adresu(s, "https://jobs.lever.co/x/1").nazwa, "lever"
        )
        self.assertEqual(
            k.system_dla_adresu(s, "https://job-boards.eu.greenhouse.io/x").nazwa,
            "greenhouse",
        )
        self.assertIsNone(k.system_dla_adresu(s, "https://example.test/praca"))
        self.assertIsNone(
            k.system_dla_adresu(s, "https://nielever.co/x")
        )  # sufiks musi zaczynać się od kropki
        self.assertIsNone(k.system_dla_adresu(s, ""))


class TestDniAktualizacjiCv(unittest.TestCase):
    """Próg „CV do aktualizacji”: domyślnie 30 dni, liczba całkowita od 1."""

    def _plik(self, dopisek=""):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = Path(t.name)
        (d / "automat.toml").write_text(
            BAZA.format(poziom=1, zgoda="") + dopisek, encoding="utf-8"
        )
        (d / "systemy.toml").write_text(SYSTEMY, encoding="utf-8")
        return d / "automat.toml"

    def test_brak_klucza_daje_30(self):
        self.assertEqual(k.wczytaj(str(self._plik())).dane["dni_aktualizacji_cv"], 30)

    def test_wlasna_wartosc(self):
        d = (
            self._plik()
            .read_text(encoding="utf-8")
            .replace("poziom = 1", "poziom = 1\ndni_aktualizacji_cv = 14")
        )
        plik = self._plik()
        plik.write_text(d, encoding="utf-8")
        self.assertEqual(k.wczytaj(str(plik)).dane["dni_aktualizacji_cv"], 14)

    def test_zero_tekst_ulamek_i_bool_to_blad(self):
        for zla in ("0", '"trzydzieści"', "2.5", "true", "-3"):
            with self.subTest(wartosc=zla):
                plik = self._plik()
                plik.write_text(
                    plik.read_text(encoding="utf-8").replace(
                        "poziom = 1", f"poziom = 1\ndni_aktualizacji_cv = {zla}"
                    ),
                    encoding="utf-8",
                )
                with self.assertRaises(k.BladKonfiguracji) as e:
                    k.wczytaj(str(plik))
                self.assertIn("dni_aktualizacji_cv", str(e.exception))

    def test_klucz_jest_w_schemacie_ustawien_i_we_wzorze(self):
        from automat import ustawienia_klucze as uk

        klucz = uk.po_nazwie()["dni_aktualizacji_cv"]
        self.assertEqual(
            (klucz.typ, klucz.zakladka, klucz.domyslna), ("liczba", "ocena", 30)
        )
        wzor = (pomoc.KORZEN / "config" / "przyklad" / "automat.toml").read_text(
            encoding="utf-8"
        )
        self.assertIn("dni_aktualizacji_cv = 30", wzor)


if __name__ == "__main__":
    unittest.main()
