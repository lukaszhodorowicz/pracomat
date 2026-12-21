"""Testy filtrów: tytuły (cztery profile), czarna lista firm, stawka z opisu, wspólny filtr agregatorów i dedup."""

import json
import tempfile
import unittest
from pathlib import Path

from atrapy import TERAZ
from czujka.filtry import filtruj_agregatory, powod_odrzucenia
from czujka.oferta import Wynik, oferta
from czujka.stawka import stawka_z_opisu
from czujka.tytuly import firma_zablokowana, powod_tytulu, wczytaj_firmy_blokowane

TERAZ_MS = int(TERAZ.timestamp() * 1000)
META = {"seniority": [], "employment": "", "salmin": None, "salmax": None, "salperiod": "", "desc": "", "categories": [], "location": "Worldwide"}


class TestTytuly(unittest.TestCase):
    def test_ban_kod_i_wyjatek_devrel(self):
        self.assertEqual(powod_tytulu("Senior Python Developer", "linkedin"), "ban")
        self.assertIsNone(powod_tytulu("Developer Relations Manager", "linkedin"))
        self.assertEqual(powod_tytulu("Programista Java", "pracuj"), "ban")

    def test_szum_i_pusty_tytul(self):
        # Na wspólnych domyślnych tytul_szum jest pusty; szum działa z listy ustawionej w filtrach
        self.assertEqual(powod_tytulu("Trener personalny", {"tytul_szum": ["*personaln*"]}), "szum")
        self.assertEqual(powod_tytulu("Instruktor sportowy", {"tytul_szum": ["*sportow*"]}), "szum")
        self.assertIsNone(powod_tytulu("Instruktor sportowy", "linkedin"))
        self.assertEqual(powod_tytulu("   ", "linkedin"), "pusty tytuł")

    def test_engineer_z_granica_slowa_wspolnie_i_wlasny_wzorzec_bez_granicy(self):
        # Wspólny wzorzec ma `*engineer` (z granicą po prawej): Engineering Manager przechodzi, Software Engineer odpada
        self.assertIsNone(powod_tytulu("Engineering Manager", "linkedin"))
        self.assertIsNone(powod_tytulu("Engineering Manager", "agregator"))
        self.assertEqual(powod_tytulu("Software Engineer", "agregator"), "ban")
        self.assertEqual(powod_tytulu("Engineering Manager", {"tytul_zakazane": ["*engineer*"]}), "ban")

    def test_n8n_zlecenia_wspolne_domyslne_i_wlasna_lista_bez_engineer(self):
        self.assertEqual(powod_tytulu("[ZLECENIE n8n] Automation Engineer", "n8n_zlecenia"), "ban")
        wlasne_bez_eng = {"tytul_zakazane": ["*developer*", "*python*"], "tytul_wyjatki": ["*developer relations*"]}
        self.assertIsNone(powod_tytulu("[ZLECENIE n8n] Automation Engineer", wlasne_bez_eng))
        self.assertEqual(powod_tytulu("[ZLECENIE n8n] Python Automation Engineer", wlasne_bez_eng), "ban")
        self.assertEqual(powod_tytulu("[ZLECENIE n8n] AI Chatbot Developer", wlasne_bez_eng), "ban")
        self.assertIsNone(powod_tytulu("[ZLECENIE n8n] Developer Relations Manager", wlasne_bez_eng))

    def test_czarna_lista_firm_z_pliku(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "firmy.json"
            p.write_text(json.dumps({"firmy": [{"nazwa": "Mglarnik", "wzorzec": r"\b(mglarnik|zefiryn)\b"}, {"nazwa": "zły", "wzorzec": "("}]}))
            lista = wczytaj_firmy_blokowane(p)
        self.assertEqual(len(lista), 1)  # zły wzorzec pominięty
        self.assertEqual(firma_zablokowana("Mglarnik / Zefiryn", lista), "Mglarnik")
        self.assertIsNone(firma_zablokowana("Acme", lista))

    def test_brak_pliku_albo_zly_json_to_pusta_lista(self):
        self.assertEqual(wczytaj_firmy_blokowane("/nie/ma/takiego.json"), [])
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "zly.json"
            p.write_text("{nie json")
            self.assertEqual(wczytaj_firmy_blokowane(p), [])

    def test_domyslna_lista_nie_blokuje_pracodawcow(self):
        self.assertEqual(wczytaj_firmy_blokowane(), [])


class TestStawka(unittest.TestCase):
    def test_zakres_z_waluta_i_slowem_o_wynagrodzeniu(self):
        # pierwszy trafiony wzorzec wygrywa (zakres z walutą stoi przed wzorcem z „netto + VAT”), jak w węźle n8n
        self.assertEqual(stawka_z_opisu("Oferujemy wynagrodzenie 18 000 - 24 000 PLN netto + VAT miesięcznie."), "18 000 - 24 000 PLN")

    def test_zakres_w_tysiacach(self):
        self.assertIn("tys", stawka_z_opisu("Stawka: 15-20 tys. zł brutto"))

    def test_kwota_bez_slowa_o_pensji_i_bez_tysiaca_to_nie_stawka(self):
        self.assertEqual(stawka_z_opisu("Dopłata do karty sportowej 50 PLN per month."), "")

    def test_lata_bez_waluty_to_nie_stawka(self):
        self.assertEqual(stawka_z_opisu("Doświadczenie w latach 2015-2020, wynagrodzenie do uzgodnienia"), "")

    def test_pusty_opis(self):
        self.assertEqual(stawka_z_opisu(""), "")

    def test_dolary_roczne(self):
        self.assertTrue(stawka_z_opisu("Salary range: 90,000 - 120,000 USD per year").startswith("90,000 - 120,000 USD"))


class TestWspolnyFiltr(unittest.TestCase):
    def odrzut(self, tytul, posted="2026-11-06", **meta):
        return powod_odrzucenia(tytul, posted, {**META, **meta}, TERAZ_MS)

    def test_przechodzi_rola_z_rdzeniem(self):
        self.assertIsNone(self.odrzut("Marketing Automation Manager", desc="n8n and zapier workflows"))

    def test_powody_odrzucenia(self):
        self.assertIsNone(self.odrzut("Marketing Manager (Hybrid)"))
        self.assertEqual(self.odrzut("Marketing Manager", posted="2026-10-01"), "za stare")
        self.assertEqual(self.odrzut("Backend Developer"), "czarna lista")
        self.assertEqual(self.odrzut("SAP Consultant"), "WYKL_TYTUL")
        self.assertEqual(self.odrzut("Office Assistant"), "brak rdzenia")
        self.assertEqual(self.odrzut("AI Manager", location="Japan"), "geo")
        self.assertEqual(self.odrzut("AI Manager", seniority="entry"), "poziom")
        self.assertEqual(self.odrzut("AI Manager", employment="Internship"), "typ umowy")
        self.assertEqual(self.odrzut("AI Manager", salmax=20000, salperiod="annual"), "stawka")
        self.assertEqual(self.odrzut("AI Manager", desc="requires security clearance"), "blokery")
        self.assertEqual(self.odrzut("AI Manager", desc="pytorch tensorflow"), "sygnały/anty")

    def test_trener_omija_hybryde_i_otwiera_rdzen(self):
        self.assertIsNone(self.odrzut("Trener AI (hybrid)", desc="prompt gpt"))

    def test_mapowanie_poziomow_polskich_api(self):
        self.assertIsNone(self.odrzut("AI Manager", seniority=["mid"], desc="gpt prompt"))

    def test_stawka_godzinowa_i_miesieczna(self):
        self.assertIsNone(self.odrzut("AI Manager", salmax=20, salperiod="hour", desc="gpt"))  # 20 × 160 = 3200 >= 2500
        self.assertEqual(self.odrzut("AI Manager", salmax=2000, salperiod="month", desc="gpt"), "stawka")

    def test_dedup_tytul_firma_miedzy_portalami_pierwszy_wygrywa(self):
        def o(portal, jid):
            x = oferta(portal, tytul="AI Operations Manager", firma="Acme", job_id=jid, posted="2026-11-06", lokalizacja="Worldwide")
            x["meta"] = {**META, "desc": "gpt prompt"}
            return x

        a, b = Wynik("a", oferty=[o("a", "a_1")]), Wynik("b", oferty=[o("b", "b_1")])
        filtruj_agregatory([a, b], TERAZ_MS)
        self.assertEqual(len(a.oferty), 1)
        self.assertEqual(b.oferty, [])
        self.assertEqual(b.odrzucone, {"duplikat tytuł+firma": 1})

    def test_oferta_bez_meta_omija_filtr_ale_nie_dedup_po_kluczu(self):
        z = oferta("n8n_zlecenia", tytul="[ZLECENIE n8n] Cokolwiek", firma="n8n community", job_id="n8njobs_1")
        zz = oferta("n8n_zlecenia", tytul="[ZLECENIE n8n] Cokolwiek", firma="n8n community", job_id="n8njobs_1")
        w = Wynik("n8n_zlecenia", oferty=[z, zz])
        filtruj_agregatory([w], TERAZ_MS)
        self.assertEqual(len(w.oferty), 1)


if __name__ == "__main__":
    unittest.main()
