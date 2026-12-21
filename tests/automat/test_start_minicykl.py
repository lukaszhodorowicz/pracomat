"""Mini-cykl kroku 7 kreatora: wybór kilku najnowszych ofert, kolejność kroków na atrapie podprocesu i liczby na ekran."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import blokada, cykl, konfiguracja, start_minicykl as mini
from pomoc import KORZEN
from test_cykl import TOML, Pracownik


def oferta(tab, i, ocena="", tytul="Specjalistka ds. marketingu", firma="Firma Zmyślona"):
    return {"tab": tab, "id": i, "tytul": tytul, "firma": firma, "ocena": ocena}


class TestPulaILiczby(unittest.TestCase):
    def test_pula_to_najnowsze_oferty_z_zachowaniem_tabel(self):
        self.assertEqual(mini.wybierz_pule({1: {3, 9, 4}, 2: {8, 1}}, 3), {1: {9, 4}, 2: {8}})
        self.assertEqual(mini.wybierz_pule({1: {3}}, 5), {1: {3}})
        self.assertEqual(mini.wybierz_pule({1: {3}}, 0), {})
        self.assertEqual(mini.wybierz_pule({}, 5), {})

    def test_liczby_obejmuja_tylko_oferty_z_puli_a_najlepsza_ma_najwyzszy_procent(self):
        oferty = [
            oferta(1, 9, "64% (mediana z 3, wstępna)"), oferta(1, 4, 82, tytul="Marketing Automation Specialist"),
            oferta(1, 3, ""), oferta(1, 2, 99),  # 2 jest spoza puli: stara oferta nie wygrywa
        ]
        wynik = mini.podsumuj(oferty, {1: {9, 4, 3}}, pobrane=20)
        self.assertEqual((wynik["pobrane"], wynik["do_oceny"], wynik["z_procentem"], wynik["procenty"]), (20, 3, 2, [82, 64]))
        self.assertEqual(wynik["najlepsza"], {"tab": 1, "id": 4, "tytul": "Marketing Automation Specialist", "firma": "Firma Zmyślona", "procent": 82})

    def test_bez_procentu_nie_ma_najlepszej(self):
        wynik = mini.podsumuj([oferta(1, 9)], {1: {9}}, pobrane=1)
        self.assertEqual((wynik["z_procentem"], wynik["najlepsza"]), (0, None))


class TestBieg(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        (self.kat / "automat.toml").write_text(TOML.format(kat=self.kat), encoding="utf-8")
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml")
        (self.kat / "czujka.toml").write_text("", encoding="utf-8")
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(self.kat / "automat.toml"))

    def uruchom(self, praca, pula, oferty=(), *flagi):
        with mock.patch.object(cykl, "podproces", praca), mock.patch.object(mini, "pula_do_triazu", lambda kon, h: pula), \
                mock.patch.object(mini.oferty_magazyn, "oferty", lambda kon: list(oferty)), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return mini.main(["--config", str(self.kat / "automat.toml"), *flagi])

    def test_kroki_ida_od_pobrania_do_oceny_bez_kanalu_wyboru_i_pisania(self):
        praca = Pracownik(nowych=20)
        kod = self.uruchom(praca, {1: set(range(1, 21))}, [oferta(1, 20, 71), oferta(1, 19, 55), oferta(1, 3, 90)])
        self.assertEqual(kod, 0)
        self.assertEqual(praca.kroki(), ["czujka", "odsiew", "pytania_trybu", "wymogi", "ocena"])
        czujka, odsiew = praca.wywolania[0], praca.wywolania[1]
        self.assertEqual(czujka[czujka.index("--portal") + 1], mini.PORTAL)
        self.assertEqual(czujka.count("--portal"), 1)
        self.assertNotIn("--na-sucho", czujka)
        self.assertEqual(praca.id_plik, {"1": [16, 17, 18, 19, 20]})  # tylko pięć najnowszych
        self.assertIn("--scisle-id", odsiew)
        wynik = mini.wynik(self.kon)
        self.assertEqual((wynik["pobrane"], wynik["do_oceny"], wynik["z_procentem"], wynik["kod"]), (20, 5, 2, 0))
        self.assertEqual(wynik["najlepsza"]["id"], 20)

    def test_ile_z_polecenia_zmienia_wielkosc_puli(self):
        praca = Pracownik(nowych=4)
        self.uruchom(praca, {1: {1, 2, 3, 4}}, (), "--ile", "2")
        self.assertEqual(praca.id_plik, {"1": [3, 4]})

    def test_brak_ofert_z_ostatniej_godziny_pomija_odsiew_i_konczy_bez_bledu(self):
        praca = Pracownik(nowych=0)
        self.assertEqual(self.uruchom(praca, {}), 0)
        self.assertNotIn("odsiew", praca.kroki())
        wynik = mini.wynik(self.kon)
        self.assertEqual((wynik["pobrane"], wynik["do_oceny"], wynik["najlepsza"]), (0, 0, None))

    def test_blad_oceny_daje_kod_1_zapisany_w_wyniku(self):
        self.assertEqual(self.uruchom(Pracownik(kody={"ocena": 1}, nowych=1), {1: {1}}), 1)
        self.assertEqual(mini.wynik(self.kon)["kod"], 1)

    def test_przy_trwajacym_cyklu_odmawia_i_nie_rusza_podprocesow(self):
        (self.kat / "stan").mkdir(exist_ok=True)
        zamek = blokada.zajmij(self.kat / "stan" / "cykl.lock")
        self.addCleanup(zamek.close)
        praca = Pracownik()
        self.assertEqual(self.uruchom(praca, {1: {1}}), cykl.KOD_BLOKADY)
        self.assertEqual(praca.wywolania, [])

    def test_zla_konfiguracja_to_kod_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mini.main(["--config", str(self.kat / "nie-ma.toml")]), 2)

    def test_brak_wyniku_przed_pierwszym_biegiem(self):
        self.assertIsNone(mini.wynik(self.kon))
        (self.kat / "stan").mkdir(exist_ok=True)
        mini.plik_wyniku(self.kon).write_text("{zepsute", encoding="utf-8")
        self.assertIsNone(mini.wynik(self.kon))


if __name__ == "__main__":
    unittest.main()
