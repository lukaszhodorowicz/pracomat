"""Testy panelu dla filtrów czujki: wszystkie 13 źródeł, wspólne + nadpisania, zapis przez obsługę tras, wpływ tylko na jedno źródło."""

import tomllib
import unittest

from test_strona_ustawienia import Podstawa

from automat import serwer_baza, serwer_strony, ustawienia_klucze as uk
from automat.ustawienia_klucze_szukanie import PORTALE
from czujka import konfiguracja as ck
from czujka.filtry import powod_odrzucenia
from czujka.tytuly import powod_tytulu


class TestPanelFiltryCzujki(Podstawa):
    serwer_http = False

    def test_wszystkie_13_zrodel_maja_klucze_filtrow_w_schemacie(self):
        nazwy = set(uk.po_nazwie())
        self.assertIn("filtry.tytul_zakazane", nazwy)
        self.assertIn("filtry.firmy_blokowane", nazwy)
        self.assertIn("filtry.min_roczne", nazwy)
        self.assertIn("filtry.min_mies", nazwy)
        self.assertIn("filtry.max_wiek_dni", nazwy)
        for portal, _ in PORTALE:
            self.assertIn(f"portale.{portal}.filtry.tytul_zakazane", nazwy)
            self.assertIn(f"portale.{portal}.filtry.tytul_wyjatki", nazwy)
            self.assertIn(f"portale.{portal}.filtry.tytul_szum", nazwy)
            self.assertIn(f"portale.{portal}.filtry.firmy_blokowane", nazwy)

    def test_zapis_filtra_jednego_zrodla_przez_panel_zmienia_tylko_to_zrodlo(self):
        pola = self.formularz("filtry")
        pola["portale.jobicy.filtry.tytul_zakazane"] = ["java\npython*"]
        pola["portale.jobicy.filtry.min_roczne"] = ["50000"]
        kod, _, nag = self.post("ustawienia/filtry", pola)
        self.assertEqual(kod, 303)
        self.assertTrue(nag["Location"].endswith("/ustawienia/filtry?zapisano=1"), nag["Location"])

        dane = tomllib.loads(self.plik("czujka.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane["portale"]["jobicy"]["filtry"]["tytul_zakazane"], ["java", "python*"])
        self.assertEqual(dane["portale"]["jobicy"]["filtry"]["min_roczne"], 50000)
        self.assertNotIn("filtry", dane["portale"].get("himalayas", {}))

        ust = ck.wczytaj(self.plik("czujka.toml"))
        meta = {"seniority": [], "employment": "", "salmin": None, "salmax": 40000, "salperiod": "annual", "desc": "n8n automation", "categories": [], "location": "Worldwide"}
        self.assertIsNone(powod_tytulu("Automation Engineer", ust.portale["jobicy"]["filtry"]))
        self.assertEqual(powod_tytulu("Automation Engineer", ust.portale["himalayas"]["filtry"]), "ban")
        self.assertEqual(powod_odrzucenia("AI Automation Manager", "2026-11-06", meta, 1793973600000, ust.portale["jobicy"]["filtry"]), "stawka")
        self.assertIsNone(powod_odrzucenia("AI Automation Manager", "2026-11-06", meta, 1793973600000, ust.portale["himalayas"]["filtry"]))

    def test_firmy_blokowane_sa_edytowalne_w_panelu(self):
        pola = self.formularz("filtry")
        pola["filtry.firmy_blokowane"] = ["zla firma"]
        pola["portale.linkedin.filtry.firmy_blokowane"] = ["mglarnik\nzefiryn\nzla firma li"]
        kod, _, _ = self.post("ustawienia/filtry", pola)
        self.assertEqual(kod, 303)
        ust = ck.wczytaj(self.plik("czujka.toml"))
        self.assertEqual(ust.portale["linkedin"]["filtry"]["firmy_blokowane"], ["zla firma", "mglarnik", "zefiryn", "zla firma li"])
        self.assertEqual(ust.portale["pracuj"]["filtry"]["firmy_blokowane"], ["zla firma"])
        self.assertEqual(ust.portale["himalayas"]["filtry"]["firmy_blokowane"], ["zla firma"])

    def test_zakladka_filtry_ma_uklad_tabler_i_ikony(self):
        kod, html, _ = self.get("ustawienia/filtry")
        self.assertEqual(kod, 200)
        self.assertIn('class="ust-page"', html)
        self.assertNotIn("<select", html.lower())
        self.assertIn("card ust-card", html)

    def test_globalny_limit_ciala_zostaje_8kb_a_filtry_maja_wlasny_limit_trasy(self):
        self.assertEqual(serwer_strony.MAKS_CIALO, 8192)
        self.assertGreater(
            serwer_baza.limit_tresci(["ustawienia", "filtry"], serwer_strony.MAKS_CIALO),
            serwer_strony.MAKS_CIALO,
        )
        self.assertEqual(
            serwer_baza.limit_tresci(["klik"], serwer_strony.MAKS_CIALO),
            8192,
        )


if __name__ == "__main__":
    unittest.main()
