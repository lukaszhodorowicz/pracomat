"""Duble w odsiewie: kopia bierze z poprzedniego biegu tylko ważny kanał; procentu odsiew nie przepisuje ani nie liczy."""

import json
import unittest

import pomoc_odsiew as po

from automat.magazyn_sqlite import MagazynSqlite
from odsiew import koszty, kopie, skrypt_zapis, uruchom, zwiad
from odsiew import ustawienia as ust

STARA_OCENA = "86% (z wymogów: 3 pełnych, 0 częściowych, 0 braków)"


ADRES = "https://jobs.example.test/wzorzec"


class Baza(unittest.TestCase):
    def przygotuj(self, wiersze, drugie=(), atrapa=None):
        """Magazyn z `wiersze` w tabeli 625 i `drugie` w 624."""
        self.enterContext(po.osobna_pula())
        self.kat = po.konfiguracja(wiersze, test=self)
        if drugie:
            mag = MagazynSqlite(ust.KON)
            mag.wstaw(624, [dict(w) for w in drugie], zachowaj_id=True)
            mag.zamknij()
        self.atrapa = atrapa or po.AtrapaModelu({})
        self.atrapa.podmien(self)
        stare = (zwiad.warstwy, koszty.kurs_nbp)
        zwiad.warstwy, koszty.kurs_nbp = po.ATRAPA_WARSTW, lambda: (4.0, "test")
        self.addCleanup(
            lambda: (
                setattr(zwiad, "warstwy", stare[0]),
                setattr(koszty, "kurs_nbp", stare[1]),
            )
        )

    def oznacz_kanal(self, id_, tab=625):
        """Dopisuje wierszowi ważny wynik szukania kanału (sygnatura bieżących ustawień i adres)."""
        mag = MagazynSqlite(ust.KON)
        try:
            mag.zapisz_odsiew(tab, [{
                "id": id_, "Kanał": "Greenhouse", "Kanał URL": ADRES,
                **skrypt_zapis.zapisz_kanal_meta({"id": id_}, kopie.sygnatura_kanalu(ust)),
            }])
        finally:
            mag.zamknij()

    def bieg(self, *argumenty):
        self.assertEqual(
            uruchom.main(["--config", str(self.kat / "odsiew.toml"), *argumenty]), 0
        )

    def wiersz(self, id_, tab=625):
        mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
        try:
            kol = "status_aplikacji, triaz, kanal, kanal_url, ocena_wstepna, powod_odsiewu"
            return dict(
                mag._zapytanie(
                    f"SELECT {kol} FROM oferty WHERE tab = ? AND id = ?", (tab, id_)
                )[0]
            )
        finally:
            mag.zamknij()

    def licz(self, rodzaj):
        return self.atrapa.wywolania.count(rodzaj)


class TestDubleWBiegu(Baza):
    def test_mozna_wylaczyc_przejmowanie_oceny_dubla(self):
        stary = po.wiersz(10, triaz="KANDYDAT", ocena=STARA_OCENA)
        self.przygotuj([stary, po.wiersz(11)])
        self.oznacz_kanal(10)  # ważny kanał wzorca: bez wyłącznika kopia wzięłaby go bez szukania
        plik = self.kat / "odsiew.toml"
        with plik.open("a", encoding="utf-8") as f:
            f.write("\n[ocena]\nuzyj_oceny_dubla = false\n")
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 1))
        self.assertEqual(self.wiersz(11)["ocena_wstepna"], "")
        self.assertEqual(self.wiersz(11)["kanal"], "Ashby")

    def test_nowe_blizniaki_w_tym_samym_biegu_nie_wolaja_modelu_oceny(self):
        self.przygotuj([po.wiersz(1), po.wiersz(2), po.wiersz(3, tytul="Growth Lead")])
        self.bieg()
        # Wiersz 2 jest kopią wiersza 1 (ta sama firma, tytuł i treść), więc bierze kanał bez drugiego zwiadu.
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 2))
        for i in (1, 2, 3):
            w = self.wiersz(i)
            self.assertEqual((w["triaz"], w["ocena_wstepna"], w["kanal"]), ("KANDYDAT", "", "Ashby"))
        self.assertIn("Wynik wzięty z tego samego ogłoszenia: 625/1", self.wiersz(2)["powod_odsiewu"])

    def test_blizniak_wiersza_ocenionego_w_poprzednim_biegu_bierze_pelny_kanal_bez_procentu(self):
        stary = po.wiersz(10, triaz="KANDYDAT", ocena=STARA_OCENA)
        self.przygotuj([stary, po.wiersz(11)])
        self.oznacz_kanal(10)
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 0))
        w = self.wiersz(11)
        self.assertEqual((w["ocena_wstepna"], w["kanal"], w["kanal_url"]), ("", "Greenhouse", ADRES))
        self.assertIn("Wynik wzięty z tego samego ogłoszenia: 625/10", w["powod_odsiewu"])
        self.assertNotIn("dubel wiersza", w["powod_odsiewu"])
        self.assertEqual(self.wiersz(10)["ocena_wstepna"], STARA_OCENA)

    def test_kanal_wzorca_bez_sygnatury_jest_szukany_od_nowa(self):
        stary = po.wiersz(10, triaz="KANDYDAT", ocena=STARA_OCENA, kanal="Greenhouse")
        self.przygotuj([stary, po.wiersz(11)])
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 1))
        self.assertEqual((self.wiersz(11)["ocena_wstepna"], self.wiersz(11)["kanal"]), ("", "Ashby"))

    def test_blizniak_z_drugiej_tabeli(self):
        stary = po.wiersz(20, triaz="KANDYDAT", ocena="90% (z wymogów: 3 pełnych, 0 częściowych, 0 braków)")
        self.przygotuj([po.wiersz(21)], drugie=[stary])
        self.oznacz_kanal(20, tab=624)
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 0))
        w = self.wiersz(21)
        self.assertEqual((w["ocena_wstepna"], w["kanal"], w["kanal_url"]), ("", "Greenhouse", ADRES))
        self.assertIn("Wynik wzięty z tego samego ogłoszenia: 624/20", w["powod_odsiewu"])

    def test_wzorzec_z_bledem_oceny_z_poprzedniego_biegu_sie_nie_liczy(self):
        self.przygotuj(
            [po.wiersz(30, triaz="KANDYDAT", ocena="błąd oceny"), po.wiersz(31)]
        )
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 1))
        self.assertEqual(self.wiersz(31)["ocena_wstepna"], "")
        self.assertEqual(self.wiersz(31)["kanal"], "Ashby")

    def test_wiersz_ze_statusem_nie_jest_wzorcem(self):
        stary = po.wiersz(
            40,
            triaz="KANDYDAT",
            ocena=STARA_OCENA,
            status="ODRZUCONE 2026-11-01 (auto-kanał: rola wygasła)",
        )
        self.przygotuj([stary, po.wiersz(41)])
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 1))
        self.assertEqual(self.wiersz(41)["ocena_wstepna"], "")
        self.assertEqual(self.wiersz(41)["kanal"], "Ashby")

    def test_wiersz_nie_jest_wlasnym_wzorcem(self):
        self.przygotuj(
            [po.wiersz(50, ocena=STARA_OCENA)]
        )  # ocena jest, ale triaż pusty: wiersz wraca do odsiewu
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 1))
        self.assertEqual(self.wiersz(50)["kanal"], "Ashby")

    def test_inna_rola_tej_samej_firmy_i_inna_firma_nie_sa_dublem(self):
        stary = po.wiersz(10, triaz="KANDYDAT", ocena=STARA_OCENA, kanal="Ashby")
        self.przygotuj(
            [
                stary,
                po.wiersz(2, tytul="Brand Automation Manager"),
                po.wiersz(3, firma="Gamma"),
            ]
        )
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 2))

    def test_firma_z_sufiksem_i_tytul_z_dopiskiem_to_ten_sam_klucz(self):
        stary = po.wiersz(
            1,
            firma="Alfa Sp. z o.o.",
            tytul="Marketing Automation Specialist (m/f/d)",
            triaz="KANDYDAT",
            ocena=STARA_OCENA,
        )
        self.przygotuj([stary, po.wiersz(2)])
        self.oznacz_kanal(1)
        self.bieg()
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 0))
        self.assertEqual((self.wiersz(2)["kanal"], self.wiersz(2)["kanal_url"]), ("Greenhouse", ADRES))

    def test_dubel_zachowuje_wlasny_wynik_odsiewu(self):
        opis_neutralny = "Analiza raportów i usprawnianie procesów. " * 15
        stary = po.wiersz(1, opis=opis_neutralny, triaz="KANDYDAT", ocena=STARA_OCENA, kanal="Ashby")
        self.przygotuj([
            stary,
            po.wiersz(2, opis=opis_neutralny),
            po.wiersz(3, opis=opis_neutralny, work_mode="praca stacjonarna"),
        ])
        self.oznacz_kanal(1)
        self.bieg()
        self.assertEqual(self.atrapa.wywolania, [])
        w2, w3 = self.wiersz(2), self.wiersz(3)
        self.assertEqual(w2["triaz"], "DO_POTWIERDZENIA_KRYTERIUM")
        self.assertEqual((w2["ocena_wstepna"], w2["kanal"]), ("", "Greenhouse"))
        self.assertIn("do potwierdzenia: tryb pracy:", w2["powod_odsiewu"])
        self.assertEqual(w3["triaz"], "ODRZUC")
        self.assertTrue(w3["status_aplikacji"].startswith("ODRZUCONE"))
        self.assertEqual(w3["ocena_wstepna"], "")

    def test_na_sucho_plan_ma_kanal_kopii_a_magazyn_zostaje_bez_zmian(self):
        stary = po.wiersz(1, triaz="KANDYDAT", ocena=STARA_OCENA)
        self.przygotuj([stary, po.wiersz(2)])
        self.oznacz_kanal(1)
        przed = [self.wiersz(i) for i in (1, 2)]
        self.bieg("--na-sucho")
        self.assertEqual([self.wiersz(i) for i in (1, 2)], przed)
        plan = [
            json.loads(l)
            for p in (ust.KATALOG / "na-sucho").glob("*.jsonl")
            for l in p.read_text().splitlines()
        ]
        wpisy = [p["wpis"] for p in plan if p["etap"] == "pula" and "Kanał" in p["wpis"]]
        self.assertEqual([(w["id"], w["Kanał"], w["Kanał URL"]) for w in wpisy], [(2, "Greenhouse", ADRES)])
        self.assertFalse(any("Ocena wstępna" in p["wpis"] for p in plan))
        self.assertEqual((self.licz("ocena"), self.licz("zwiad")), (0, 0))


if __name__ == "__main__":
    unittest.main()
