"""Odsiew skryptem w zwykłym biegu, na testowej bazie SQLite."""

import datetime
import json
from unittest import TestCase
from unittest.mock import patch

import pomoc_odsiew as po

from automat import oferty_stan, oferty_tabela, pula_cyklu, stan
from automat.magazyn_sqlite import MagazynSqlite
from automat.preferencje_trybu import profil
from odsiew import przebieg, wiersze, zwiad
from odsiew import ustawienia as ust


class TestWlaczenie(TestCase):
    def przygotuj(self, oferty):
        self.enterContext(po.osobna_pula())
        self.enterContext(patch.object(zwiad, "warstwy", po.ATRAPA_WARSTW))
        self.kat = po.konfiguracja(oferty, test=self, prog_opisu_znakow=30)
        self.enterContext(patch.object(ust, "KANDYDAT", {"preferencje": {"forma_umowy": ["UoP"]}}))
        atrapa = po.AtrapaModelu({})
        atrapa.podmien(self)
        wiersze.otworz(False)
        self.addCleanup(wiersze.MAG.zamknij)
        return atrapa

    def bieg(self):
        bieg = przebieg.Bieg()
        przebieg.tabela(625, bieg)
        przebieg.zapisz_reszte(bieg)
        return bieg

    def test_jezyk_odrzucony_przed_modelem_z_cytatem_w_panelu(self):
        cytat = "Wymagany język niemiecki B2"
        atrapa = self.przygotuj([po.wiersz(1, opis=f"{cytat}. {po.OPIS_ZDALNY}")])
        self.assertEqual(self.bieg().odrzuty, 1)
        self.assertEqual(atrapa.wywolania, [])
        oferta = wiersze.MAG.wiersz(625, 1)
        self.assertTrue(oferta["status"].startswith("ODRZUCONE"))
        self.assertEqual(oferta["triaz"], "ODRZUC")
        self.assertEqual(json.loads(oferta["odsiew_skryptem"])["status"], "odpadła w kroku 5")
        self.assertEqual(oferty_stan.zakladka(oferta, stan.NOWA), "pominieta")
        etykieta, klasa = oferty_stan.plakietka_stanu(oferta, stan.NOWA)
        html, powod, _ = oferty_tabela._wskaznik_stanu(oferta, stan.NOWA, "", etykieta, klasa)
        self.assertIn("has-reason", html)
        self.assertIn(f"CYTAT: {cytat}", powod)

    def test_stary_rekord_nieznany_tryb_i_umowa_do_weryfikacji(self):
        tekst = "Forma współpracy: do wyboru B2B. " + "Analiza raportów i usprawnianie procesów. " * 3
        atrapa = self.przygotuj([po.wiersz(1, opis=tekst)])
        with wiersze.MAG._db() as db:
            db.execute("UPDATE oferty SET oferta_pola = ? WHERE tab = 625 AND id = 1", ("stary",))
        bieg = self.bieg()
        self.assertEqual(bieg.odrzuty, 0)
        self.assertEqual(atrapa.wywolania, ["zwiad"])
        oferta = wiersze.MAG.wiersz(625, 1)
        self.assertEqual(wiersze.MAG.wiersze_odsiewu(625)[0]["Oferta pola"], "stary")
        wynik = json.loads(oferta["odsiew_skryptem"])
        decyzje = {o["kryterium"]: o["decyzja"] for o in wynik["odsiew"] if o["krok"] != "model"}
        self.assertEqual(decyzje["tryb pracy"], "nie wiem")
        self.assertEqual(decyzje["forma umowy"], "do weryfikacji")
        self.assertEqual(wynik["status"], "w grze")

    def test_odrzut_w_kroku_modelu_nie_dostaje_oceny_ani_zwiadu(self):
        from odsiew.model_pol import klient

        opis = "Forma współpracy: do wyboru B2B. " + po.OPIS_ZDALNY
        atrapa = self.przygotuj([po.wiersz(1, opis=opis)])
        with patch.object(klient, "zapytaj", return_value={"content": '{"contract_type": ["B2B"]}'}):
            bieg = self.bieg()
        oferta = wiersze.MAG.wiersz(625, 1)
        self.assertEqual(json.loads(oferta["odsiew_skryptem"])["status"], "odpadła w kroku 8")
        self.assertEqual(oferta["triaz"], "ODRZUC")
        self.assertEqual(oferta["ocena"], "")
        self.assertEqual(oferta["kanal"], "")
        self.assertEqual(bieg.odrzuty, 1)
        self.assertEqual(atrapa.wywolania, [])

    def test_drugi_bieg_i_pula_cyklu_pomijaja_zapisany_wynik(self):
        stary = json.dumps({"profil": profil({}), "werdykt": "pasuje"})
        atrapa = self.przygotuj([po.wiersz(1), po.wiersz(2, triaz="KANDYDAT", ocena_trybu=stary),
                                po.wiersz(3, triaz="KANDYDAT")])
        with patch.object(przebieg, "kanal_recon", return_value={"ats": "test"}):
            self.assertEqual([o["id"] for o in self.bieg().patches[625]], [1])
            atrapa.wywolania.clear()
            self.assertEqual(self.bieg().patches[625], [])
        self.assertEqual(atrapa.wywolania, [])
        self.assertEqual(pula_cyklu.pula_ponowien(ust.KON, 30, 30, datetime.date(2026, 11, 6))[625], set())

    def test_odrzut_jest_w_bazie_przed_awaria_oceny_innej_oferty(self):
        opis = "Wymagany język niemiecki B2. " + po.OPIS_ZDALNY
        self.przygotuj([po.wiersz(1, opis=opis), po.wiersz(2)])
        with patch.object(przebieg, "ocen_kandydata", side_effect=RuntimeError("brak odpowiedzi")):
            with self.assertRaisesRegex(RuntimeError, "brak odpowiedzi"):
                self.bieg()
        self.assertTrue(wiersze.MAG.wiersz(625, 1)["status"].startswith("ODRZUCONE"))
        self.assertEqual(wiersze.MAG.wiersz(625, 2)["triaz"], "")

    def test_zapis_przyrostowy_przed_przerwaniem_oceny(self):
        self.przygotuj([po.wiersz(i, firma=f"Firma {i}") for i in range(1, 7)])
        ocen = przebieg.ocen_kandydata

        def przerwij(o, *args):
            if o["id"] == 6:
                raise RuntimeError("przerwany bieg")
            return ocen(o, *args)

        with patch.object(przebieg, "ocen_kandydata", przerwij):
            with self.assertRaisesRegex(RuntimeError, "przerwany bieg"):
                self.bieg()
        for i in range(1, 6):
            oferta = wiersze.MAG.wiersz(625, i)
            self.assertEqual(oferta["ocena"], "")
            self.assertEqual(oferta["kanal"], "Ashby")
        self.assertEqual(wiersze.MAG.wiersz(625, 6)["triaz"], "")

    def test_zapis_skryptu_pomija_wiersz_ktory_dostal_status(self):
        from automat.magazyn_wspolne import BazaMagazynu, POLA_ODSIEWU, POLA_WSZYSTKIE
        from odsiew.skrypt_zapis import POLE

        self.przygotuj([po.wiersz(1, status="WYSŁANE 2026-11-06")])
        for pola in (POLA_ODSIEWU, POLA_WSZYSTKIE, BazaMagazynu._kolumny_odsiewu):
            self.assertNotIn(POLE, pola)
        self.assertEqual(wiersze.MAG.zapisz_odsiew(625, [{"id": 1, POLE: "{}"}]), 1)
        self.assertEqual(wiersze.MAG.wiersz(625, 1)[POLE], "")

    def test_odczyt_starego_schematu_bez_migracji(self):
        self.przygotuj([po.wiersz(1)])
        with wiersze.MAG._db() as db:
            db.execute("ALTER TABLE oferty DROP COLUMN odsiew_skryptem")
        mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
        self.addCleanup(mag.zamknij)
        self.assertEqual(mag.wiersze_odsiewu(625)[0]["id"], 1)
        self.assertNotIn("odsiew_skryptem", mag.wiersz(625, 1))
        wiersze.MAG.zamknij()
        self.assertEqual(wiersze.MAG.wiersz(625, 1)["odsiew_skryptem"], "")


def test_dopisz_oceny_i_stan_oferty():
    from odsiew.skrypt_ocena import ocena
    from odsiew.skrypt_zapis import POLE, dopisz_oceny, w_grze

    for decyzja, oczekiwany, aktywna in (
        ("przechodzi", "w grze", True),
        ("nie wiem", "w grze", True),
        ("do weryfikacji", "w grze", True),
        ("odpada", "odpadła w kroku 5", False),
        ("do sprawdzenia", "do sprawdzenia", False),
    ):
        wpis = dopisz_oceny({"id": 1}, [ocena("język", decyzja, "powód")], 5)
        assert json.loads(wpis[POLE])["status"] == oczekiwany
        assert w_grze(wpis) is aktywna
        po_modelu = dopisz_oceny(wpis, [ocena("forma umowy", "przechodzi", "powód")], "model")
        assert [o["krok"] for o in json.loads(po_modelu[POLE])["odsiew"]] == [5, "model"]
        assert w_grze(po_modelu) is aktywna


def test_stary_wynik_trybu_nie_blokuje_wyboru_po_ponowieniu(tmp_path, monkeypatch):
    from automat import wybor_trybu

    opis = "Tryb pracy: stacjonarny. " + "Analiza raportów i usprawnianie procesów. " * 3
    poprzedni = json.dumps({"profil": profil({}), "werdykt": "nie_pasuje"})
    po.konfiguracja([po.wiersz(1, opis=opis, triaz="ODRZUC", ocena_trybu=poprzedni)], katalog=tmp_path)
    kandydat = {"preferencje": {"tryb_pracy": ["stacjonarna"]}}
    monkeypatch.setattr(ust, "KANDYDAT", kandydat)
    monkeypatch.setattr("automat.potok.wczytaj_kandydata", lambda kon: kandydat)
    def ocena(o, kandydat, werdykt, powod):
        return {"id": o["id"], "Triaż": werdykt, "Powód odsiewu": powod}, "test"

    monkeypatch.setattr(przebieg, "ocen_kandydata", ocena)
    po.atrapa_modelu_pol(monkeypatch)
    with po.osobna_pula():
        wiersze.otworz(False)
        try:
            bieg = przebieg.Bieg()
            przebieg.tabela(625, bieg)
            przebieg.zapisz_reszte(bieg)
            oferta = wiersze.MAG.wiersz(625, 1)
            assert not oferta["ocena_trybu"]
            with patch.object(stan, "Stan", autospec=True) as stan_ofert:
                stan_ofert.stan_wiersza.return_value = stan.NOWA
                assert wybor_trybu.zatrzymaj({}, wiersze.MAG, stan_ofert, tmp_path, oferta, "test") == ""
        finally:
            wiersze.MAG.zamknij()
