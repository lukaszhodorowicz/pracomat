"""cv-match-143: ponowna ocena oferty NIEOCENIONA z bezpiecznikiem daje werdykt, nie zostawia NIEOCENIONA.

Test bez atrapy odsiewu: prawdziwa `odsiew.przebieg.tabela()` i prawdziwy odsiew skryptem; podmienione są tylko
wywołania modeli i zwiadu (`pomoc_odsiew.AtrapaModelu`).
"""

import contextlib
import io
import unittest

import pomoc_odsiew as po

from automat.magazyn_sqlite import MagazynSqlite
from odsiew import przebieg, wiersze, zwiad
from odsiew import ustawienia as ust
from odsiew.nieocenione import NIEOCENIONA, POWOD, nieoceniona

STARY = "bezpiecznik: brak werdyktu triażu po 3 próbach"  # zapis sprzed NIEOCENIONA (DO_POTWIERDZENIA)
OPIS_STACJONARNY = "Praca stacjonarna. " + "Zadania w zespole marketingu. " * 20
OPIS_BEZ_TRYBU = "Dołącz do zespołu marketingu. " + "You will run marketing automation flows. " * 15


class TestPonowienieNieocenionych(unittest.TestCase):
    def setUp(self):
        self.enterContext(po.osobna_pula())
        self.kat = po.konfiguracja([
            po.wiersz(1, triaz=NIEOCENIONA, powod_odsiewu=POWOD, opis=po.OPIS_ZDALNY),
            po.wiersz(2, triaz=NIEOCENIONA, powod_odsiewu=POWOD, opis=OPIS_STACJONARNY, firma="Beta"),
            po.wiersz(3, triaz=NIEOCENIONA, powod_odsiewu=POWOD, opis=OPIS_BEZ_TRYBU, firma="Gamma"),
            po.wiersz(4, triaz="DO_POTWIERDZENIA", powod_odsiewu=STARY, opis=OPIS_STACJONARNY, firma="Delta"),
            po.wiersz(5, triaz="ODRZUC", powod_odsiewu="inna rola", opis=po.OPIS_ZDALNY, firma="Epsilon"),
        ], test=self)
        self.atrapa = po.AtrapaModelu({})
        self.atrapa.podmien(self)
        stare = zwiad.warstwy
        zwiad.warstwy = None
        self.addCleanup(setattr, zwiad, "warstwy", stare)
        wiersze.TYLKO_ID = {625: {1, 2, 3, 4, 5}, 624: set()}
        wiersze.SCISLE_ID = True

    def _bieg(self):
        wiersze.otworz(False)
        try:
            b = przebieg.Bieg()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                przebieg.tabela(625, b)
                przebieg.zapisz_reszte(b)
        finally:
            wiersze.MAG.zamknij()
        mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
        try:
            wynik = {r["id"]: (r["triaz"], r["powod_odsiewu"]) for r in mag._zapytanie(
                "SELECT id, triaz, powod_odsiewu FROM oferty WHERE tab = 625")}
        finally:
            mag.zamknij()
        return b, wynik

    def test_kazda_nieoceniona_dostaje_werdykt(self):
        b, t = self._bieg()
        self.assertEqual(t[1][0], "KANDYDAT")
        self.assertTrue(t[1][1].startswith("odsiew: kryteria z ustawień konta przeszły"))
        self.assertEqual(t[2][0], "ODRZUC")  # tryb nie pasuje → odrzut z cytatem trybu
        self.assertTrue(t[2][1].startswith("odsiew skryptem: tryb pracy: "))
        self.assertIn("\nCYTAT: ", t[2][1])
        self.assertEqual(t[3][0], "DO_POTWIERDZENIA_KRYTERIUM")
        self.assertIn("do potwierdzenia: tryb pracy:", t[3][1])
        self.assertEqual(t[4][0], "ODRZUC")  # stary zapis bezpiecznika tak samo
        for oid in (1, 2, 3, 4):
            self.assertFalse(nieoceniona(*t[oid]), (oid, t[oid]))
            self.assertNotEqual(t[oid][0], NIEOCENIONA)
        self.assertEqual(t[5], ("ODRZUC", "inna rola"))  # prawdziwy werdykt bez zmian
        self.assertCountEqual(self.atrapa.wywolania, ["zwiad"] * 2)
        self.assertEqual(b.nieocenione, 0)
        self.assertEqual(b.odrzuty, 2)

    def test_postep_liczy_oferty_z_werdyktem(self):
        from automat import ponow_triaz

        self._bieg()
        klucze = [(625, i) for i in (1, 2, 3, 4)]
        self.assertEqual(ponow_triaz._oceniono(ust.KON, klucze), 4)


if __name__ == "__main__":
    unittest.main()
