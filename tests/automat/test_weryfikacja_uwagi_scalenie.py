"""cv-match-37 × cv-match-45: uzgodnione wzorce werdyktu twierdzenia filtra faktów."""

from __future__ import annotations

import unittest

import pomoc  # noqa: F401 — ścieżka repozytorium

from automat import weryfikacja_uwagi as wu


class TestWerdyktTwierdzeniaPoScaleniu(unittest.TestCase):
    def _sporne(self, tekst: str) -> list[str]:
        return [r["sporna_rzecz"] for r in wu.parsuj_filtr_faktow(tekst)]

    def test_werdykt_po_dwukropku_daje_rozstrzygniecie(self):
        t = "# Filtr faktów\n1. „Prowadziłem zespół 12 osób”: BRAK POKRYCIA w części „12 osób”\n\nWERDYKT: POPRAW\n"
        self.assertEqual(self._sporne(t), ["Prowadziłem zespół 12 osób"])

    def test_werdykt_po_strzalce_i_etykiecie_zostaje(self):
        t = (
            "1. „Zdanie pierwsze” → PRZEKŁAMANE\n"
            "2. „Zdanie drugie”\n   - **Werdykt:** PRZEKŁAMANE, bo rozszerza zakres.\n"
            "WERDYKT: POPRAW\n"
        )
        self.assertEqual(self._sporne(t), ["Zdanie pierwsze", "Zdanie drugie"])

    def test_etykieta_z_trescia_zerowa_nie_jest_spornym_twierdzeniem(self):
        for linia in ("BRAK POKRYCIA: brak.", "**BRAK POKRYCIA:** brak", "PRZEKŁAMANE: 0", "PRZEKŁAMANE: żadnych."):
            with self.subTest(linia=linia):
                t = f"1. Podsumowanie: {linia}\nWERDYKT: OK BEZ ZMIAN\n"
                self.assertEqual(self._sporne(t), [])

    def test_brak_pokrycia_z_opisem_braku_jest_spornym_twierdzeniem(self):
        t = "1. „Mam certyfikat PMP”: BRAK POKRYCIA: brak potwierdzenia certyfikatu PMP w bazie faktów.\nWERDYKT: POPRAW\n"
        self.assertEqual(self._sporne(t), ["Mam certyfikat PMP"])

    def test_proponowane_brzmienie_i_proponuje_sa_propozycja(self):
        for etykieta in ("Proponowane brzmienie", "Proponuję"):
            with self.subTest(etykieta=etykieta):
                t = f"1. „Zdanie” → PRZEKŁAMANE\n   - {etykieta}: „Zdanie poprawione”\nWERDYKT: POPRAW\n"
                (r,) = wu.parsuj_filtr_faktow(t)
                self.assertIn("Zdanie poprawione", str(r))

    def test_ogolny_werdykt_nie_zjada_werdyktu_twierdzenia(self):
        self.assertTrue(wu.czy_linia_werdyktu("WERDYKT: POPRAW"))
        self.assertFalse(wu.czy_linia_werdyktu("- **Werdykt:** PRZEKŁAMANE, bo …"))
        self.assertTrue(wu.czy_linia_zarzutu_faktu("- **BRAK POKRYCIA:** brak potwierdzenia certyfikatu PMP w bazie faktów."))
        self.assertFalse(wu.czy_linia_zarzutu_faktu("- **BRAK POKRYCIA:** brak."))


if __name__ == "__main__":
    unittest.main()
