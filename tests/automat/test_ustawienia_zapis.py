"""Testy zapisu ustawień przez tomlkit: round-trip wzorów, jedna linia różnicy, kopie, konflikt czasu, odmowy czytników."""

import difflib
import os
import tempfile
import time
import unittest
from pathlib import Path

import pomoc_ustawienia as pu
import tomlkit

from automat import ustawienia_zapis as uz
from automat.ustawienia_typy import USUN


def roznica(przed: str, po: str) -> list:
    return [
        l
        for l in difflib.unified_diff(
            przed.splitlines(), po.splitlines(), lineterm="", n=0
        )
        if l[:1] in "+-" and l[:3] not in ("+++", "---")
    ]


class Podstawa(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        pu.kopia_wzorow(self.dir)

    def plik(self, nazwa: str) -> Path:
        return self.dir / nazwa

    def tekst(self, nazwa: str) -> str:
        return self.plik(nazwa).read_text(encoding="utf-8")


class TestRoundTrip(Podstawa):
    def test_wzory_i_kopie_z_wielowierszowymi_listami_wracaja_bez_zmian(self):
        pliki = list(pu.WZORY.glob("*.toml")) + [
            self.plik(n)
            for n in ("automat.toml", "kandydat.toml", "czujka.toml", "odsiew.toml")
        ]
        self.assertGreaterEqual(len({p.name for p in pliki}), 7)
        for p in pliki:
            t = p.read_text(encoding="utf-8")
            self.assertEqual(tomlkit.dumps(tomlkit.parse(t)), t, str(p))

    def test_zapis_bez_zmian_nie_dotyka_pliku(self):
        przed = self.plik("automat.toml").stat().st_mtime_ns
        self.assertEqual(
            uz.zapisz_wiele({"A": self.plik("automat.toml")}, {"A": {}}), {}
        )
        self.assertEqual(self.plik("automat.toml").stat().st_mtime_ns, przed)
        self.assertEqual(list(self.dir.glob("*.bak-ui-*")), [])


class TestZmiana(Podstawa):
    def test_jedna_wartosc_to_jedna_linia_komentarz_zostaje_i_jest_kopia(self):
        przed = self.tekst("automat.toml")
        uz.zapisz(self.plik("automat.toml"), {("okno_dni",): 10}, litera="A")
        po = self.tekst("automat.toml")
        r = roznica(przed, po)
        self.assertEqual(len(r), 2, r)
        self.assertIn("okno_dni = 10", r[1])
        self.assertIn("# oferty nie starsze niż tyle dni (po dacie publikacji)", r[1])
        kopie = list(self.dir.glob("automat.toml.bak-ui-*"))
        self.assertEqual(len(kopie), 1)
        self.assertEqual(kopie[0].read_text(encoding="utf-8"), przed)

    def test_zmiana_w_zagniezdzonej_sekcji_i_liscie_jednowierszowej(self):
        przed = self.tekst("czujka.toml")
        uz.zapisz(
            self.plik("czujka.toml"),
            {
                ("portale", "pracuj", "dni"): 3,
                ("portale", "pracuj", "frazy"): ["a", "b"],
            },
            litera="C",
        )
        r = roznica(przed, self.tekst("czujka.toml"))
        self.assertEqual(len(r), 4, r)
        self.assertIn("# tylko oferty z ostatniej doby", "".join(r))

    def test_lista_wielowierszowa_zostaje_wielowierszowa(self):
        k = self.plik("kandydat.toml")
        jednowierszowa = 'stanowiska = ["Specjalista ds. marketingu", "Specjalista ds. e-mail marketingu"]'
        self.assertIn(jednowierszowa, self.tekst("kandydat.toml"))
        k.write_text(
            self.tekst("kandydat.toml").replace(jednowierszowa, 'stanowiska = [\n  "Analityk",\n  "Tester",\n]'),
            encoding="utf-8",
        )
        uz.zapisz(
            self.plik("kandydat.toml"),
            {("preferencje", "stanowiska"): ["Analityk", "Tester", "Redaktor"]},
            litera="K",
        )
        t = self.tekst("kandydat.toml")
        self.assertIn("stanowiska = [\n", t)
        self.assertIn('"Redaktor"', t)
        self.assertIn("[stale_odpowiedzi]", t)

    def test_nowy_klucz_w_nieistniejacej_sekcji_i_usuniecie_klucza(self):
        uz.zapisz(
            self.plik("kandydat.toml"), {("stopka", "pl"): "<p>x</p>"}, litera="K"
        )
        self.assertIn('[stopka]\npl = "<p>x</p>"', self.tekst("kandydat.toml"))
        uz.zapisz(self.plik("kandydat.toml"), {("stopka", "pl"): USUN}, litera="K")
        self.assertNotIn("<p>x</p>", self.tekst("kandydat.toml"))
        uz.zapisz(
            self.plik("kandydat.toml"), {("nie", "ma", "tego"): USUN}, litera="K"
        )  # usunięcie czegoś, czego nie ma, nic nie psuje

    def test_zostaje_najwyzej_piec_kopii(self):
        for i in range(8):
            uz.zapisz(self.plik("automat.toml"), {("okno_dni",): 10 + i}, litera="A")
        self.assertEqual(
            len(list(self.dir.glob("automat.toml.bak-ui-*"))), uz.ZACHOWAJ_KOPII
        )

    def test_po_zapisie_nie_zostaja_pliki_tymczasowe_a_prawa_pliku_te_same(self):
        os.chmod(self.plik("automat.toml"), 0o640)
        uz.zapisz(self.plik("automat.toml"), {("okno_dni",): 9}, litera="A")
        self.assertEqual([p.name for p in self.dir.glob(".*ui-tmp*")], [])
        self.assertEqual(self.plik("automat.toml").stat().st_mode & 0o777, 0o640)

    def test_wartosci_zmienione_czytaja_sie_jak_zlecono(self):
        uz.zapisz(
            self.plik("czujka.toml"),
            {
                ("portale", "linkedin", "tempo_s"): [5.0, 9.5],
                ("agregatory", "okno_h"): 72,
            },
            litera="C",
        )
        import tomllib

        d = tomllib.loads(self.tekst("czujka.toml"))
        self.assertEqual(d["portale"]["linkedin"]["tempo_s"], [5.0, 9.5])
        self.assertEqual(d["agregatory"]["okno_h"], 72)
        self.assertEqual(d["portale"]["linkedin"]["grupy"]["wdrozenia"], pu.GRUPY_LINKEDIN["wdrozenia"])  # reszta pliku bez zmian


class TestOdmowy(Podstawa):
    def test_nieaktualny_czas_to_konflikt_i_plik_bez_zmiany(self):
        przed, czas = (
            self.tekst("automat.toml"),
            self.plik("automat.toml").stat().st_mtime_ns,
        )
        time.sleep(0.01)
        os.utime(self.plik("automat.toml"))  # ktoś zapisał plik po pokazaniu formularza
        with self.assertRaises(uz.KonfliktCzasu):
            uz.zapisz(self.plik("automat.toml"), {("okno_dni",): 10}, czas, litera="A")
        self.assertEqual(self.tekst("automat.toml"), przed)
        self.assertEqual(list(self.dir.glob("*.bak-ui-*")), [])

    def test_zepsuty_plik_nie_jest_zapisywany(self):
        self.plik("automat.toml").write_text("to nie jest = [toml", encoding="utf-8")
        with self.assertRaises(uz.BladZapisu):
            uz.zapisz(self.plik("automat.toml"), {("okno_dni",): 10}, litera="A")
        self.assertEqual(self.tekst("automat.toml"), "to nie jest = [toml")

    def test_czytnik_automatu_odmawia_poziomu_3_bez_zgody(self):
        przed = self.tekst("automat.toml")
        with self.assertRaises(uz.BladZapisu) as e:
            uz.zapisz(self.plik("automat.toml"), {("poziom",): 3}, litera="A")
        self.assertIn("poziom 3", str(e.exception))
        self.assertEqual(self.tekst("automat.toml"), przed)

    def test_czytnik_modeli_odmawia_api_bez_klucza(self):
        przed = self.tekst("modele.toml")
        with self.assertRaises(uz.BladZapisu):
            uz.zapisz(
                self.plik("modele.toml"), {("model", "dostawca"): "api"}, litera="M"
            )
        self.assertEqual(self.tekst("modele.toml"), przed)

    def test_czytnik_czujki_odmawia_pustej_kolejnosci_linkedina(self):
        przed = self.tekst("czujka.toml")
        with self.assertRaises(uz.BladZapisu):
            uz.zapisz(
                self.plik("czujka.toml"),
                {("portale", "linkedin", "kolejnosc"): []},
                litera="C",
            )
        self.assertEqual(self.tekst("czujka.toml"), przed)

    def test_stary_blad_nie_blokuje_innej_poprawki(self):
        """Gdy plik był zły już przed zmianą, czytnik go nie ocenia (inaczej nie dałoby się go naprawić z ekranu)."""
        t = self.tekst("automat.toml").replace(
            "przelom_dnia = \"18:00\"", "przelom_dnia = \"25:99\""
        )
        self.plik("automat.toml").write_text(t, encoding="utf-8")
        uz.zapisz(self.plik("automat.toml"), {("okno_dni",): 8}, litera="A")
        self.assertIn("okno_dni = 8", self.tekst("automat.toml"))

    def test_blad_w_drugim_pliku_oznacza_brak_zapisu_w_pierwszym(self):
        a, c = self.tekst("automat.toml"), self.tekst("czujka.toml")
        with self.assertRaises(uz.BladZapisu):
            uz.zapisz_wiele(
                {"A": self.plik("automat.toml"), "C": self.plik("czujka.toml")},
                {
                    "A": {("okno_dni",): 10},
                    "C": {("portale", "linkedin", "kolejnosc"): []},
                },
            )
        self.assertEqual(
            (self.tekst("automat.toml"), self.tekst("czujka.toml")), (a, c)
        )
        self.assertEqual(list(self.dir.glob("*.bak-ui-*")), [])

    def test_zapis_do_wielu_plikow_naraz(self):
        wynik = uz.zapisz_wiele(
            {"A": self.plik("automat.toml"), "O": self.plik("odsiew.toml")},
            {
                "A": {("sqlite", "plik"): "nowy.db"},
                "O": {("sqlite", "plik"): "nowy.db"},
            },
        )
        self.assertEqual(set(wynik), {"A", "O"})
        self.assertIn('plik = "nowy.db"', self.tekst("automat.toml"))
        self.assertIn('plik = "nowy.db"', self.tekst("odsiew.toml"))


if __name__ == "__main__":
    unittest.main()
