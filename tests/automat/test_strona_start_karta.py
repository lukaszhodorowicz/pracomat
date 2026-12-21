"""Testy kroku 1 kreatora `/start`: karta kandydata nie zostaje po błędzie i przeżywa równoległe zapisy."""

import threading
import unittest

import tomllib
from test_strona_start import DANE_KROKU_1, Podstawa

from automat import ustawienia_zapis as uz


class KartaKroku1(Podstawa):
    def karta(self):
        return self.plik("kandydat.toml")

    def test_zepsuty_automat_toml_nie_zostawia_karty(self):
        self.assertFalse(self.karta().exists())
        pola = self.formularz("start/1")
        for nazwa, wartosc in DANE_KROKU_1.items():
            pola[nazwa] = [wartosc]
        with open(self.plik("automat.toml"), "a", encoding="utf-8") as f:
            f.write("\n[zepsute\n")
        kod, _, _ = self.zadanie("POST", "start/1", pola)
        self.assertNotEqual(kod, 403)
        self.assertFalse(self.karta().exists())

    def test_rownolegle_posty_zostawiaja_karte_z_danymi(self):
        self.assertFalse(self.karta().exists())
        pola = self.formularz("start/1")
        for nazwa, wartosc in DANE_KROKU_1.items():
            pola[nazwa] = [wartosc]
        bariera = threading.Barrier(2)
        orygin = uz.utworz_brakujacy

        def czekaj(*a, **k):
            wynik = orygin(*a, **k)
            try:
                bariera.wait(2)
            except threading.BrokenBarrierError:
                pass
            return wynik

        uz.utworz_brakujacy = czekaj
        self.addCleanup(setattr, uz, "utworz_brakujacy", orygin)
        w = [
            threading.Thread(
                target=self.zadanie, args=("POST", "start/1", pola)
            )
            for _ in range(2)
        ]
        for t in w:
            t.start()
        for t in w:
            t.join()
        self.assertTrue(self.karta().is_file())
        with open(self.karta(), "rb") as f:
            self.assertEqual(tomllib.load(f)["imie"], DANE_KROKU_1["imie"])


if __name__ == "__main__":
    unittest.main()
