"""Testy dnia kolejki: bieg o 23:00 układa kolejkę na następny dzień, limit i reguła firmy liczą się dla tego dnia."""

import datetime
import unittest

from automat import wybor
from pomoc import kon, oferta

DZIEN_BIEGU = datetime.date(2026, 11, 4)


def o_godzinie(godz: int, minuty: int = 0) -> datetime.datetime:
    return datetime.datetime(2026, 11, 4, godz, minuty)


def kolejka_z_biegu(teraz, oferty, wyslane=(), katalogi=(), przelom=None, **nad):
    """Odtwarza to, co robi uruchom.policz: dzień kolejki z godziny biegu, zużycie limitu dla tego dnia."""
    if przelom:
        nad["przelom_dnia"] = przelom
    k = kon(1, limit_cv_dziennie=3, **nad)
    dzien = wybor.dzien_kolejki(k, teraz=teraz)
    zuzyte = wybor.ile_dzis(list(wyslane), list(katalogi), 0, dzien)
    return dzien, wybor.wybierz(list(oferty), list(wyslane), list(katalogi), k, None, dzien, zuzyte)


class TestDzienKolejki(unittest.TestCase):
    def test_przed_przelomem_dzis_od_przelomu_jutro(self):
        k = kon(1)
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(7, 40)), DZIEN_BIEGU)
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(17, 59)), DZIEN_BIEGU)
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(18, 0)), datetime.date(2026, 11, 5))
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(23, 0)), datetime.date(2026, 11, 5))

    def test_przelom_z_konfiguracji(self):
        k = kon(1, przelom_dnia="06:30")
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(6, 29)), DZIEN_BIEGU)
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(6, 30)), datetime.date(2026, 11, 5))

    def test_na_dzien_ma_pierwszenstwo(self):
        k = kon(1)
        zadany = datetime.date(2026, 12, 24)
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(23, 0), na_dzien=zadany), zadany)
        self.assertEqual(wybor.dzien_kolejki(k, teraz=o_godzinie(7, 0), na_dzien=zadany), zadany)

    def test_przelom_konca_miesiaca(self):
        koniec = datetime.datetime(2026, 11, 30, 23, 0)
        self.assertEqual(wybor.dzien_kolejki(kon(1), teraz=koniec), datetime.date(2026, 12, 1))


class TestLimitDlaDniaKolejki(unittest.TestCase):
    KATALOGI = [f"Firma{i}-Rola-{DZIEN_BIEGU.isoformat()}" for i in range(3)]  # trzy teczki z dnia biegu

    def _oferty(self):
        return [oferta(id=i) for i in range(1, 6)]

    def test_bieg_o_23_po_pracowitym_dniu_daje_pelna_kolejke_na_jutro(self):
        dzien, w = kolejka_z_biegu(o_godzinie(23, 0), self._oferty(), katalogi=self.KATALOGI)
        self.assertEqual(dzien, datetime.date(2026, 11, 5))
        self.assertEqual(len(w["kolejka"]), 3)  # limit_cv_dziennie
        self.assertEqual(w["data"], "2026-11-05")

    def test_ten_sam_bieg_rano_widzi_wyczerpany_limit_dnia_biegu(self):
        dzien, w = kolejka_z_biegu(o_godzinie(10, 0), self._oferty(), katalogi=self.KATALOGI)
        self.assertEqual(dzien, DZIEN_BIEGU)
        self.assertEqual(w["kolejka"], [])
        self.assertTrue(all("limit dnia" in p["powod"] for p in w["pominiete"]))


class TestRegulaFirmyDlaDniaKolejki(unittest.TestCase):
    WYSLANE = [oferta(id=900, firma="Zeta Labs", tytul="Coś Innego Zupełnie", status="WYSŁANE 2026-11-04 (Zeta Labs / mail)")]

    def _o(self):
        return [oferta(id=1, firma="Zeta Labs", tytul="Backend Engineer")]

    def test_firma_wyslana_dzis_nie_blokuje_kolejki_na_jutro(self):
        _, w = kolejka_z_biegu(o_godzinie(23, 0), self._o(), wyslane=self.WYSLANE)
        self.assertEqual([o["id"] for o in w["kolejka"]], [1])

    def test_firma_wyslana_dzis_blokuje_kolejke_na_dzis(self):
        _, w = kolejka_z_biegu(o_godzinie(10, 0), self._o(), wyslane=self.WYSLANE)
        self.assertEqual(w["kolejka"], [])
        self.assertIn("2026-11-04", w["pominiete"][0]["powod"])
        self.assertIn("na następny dzień", w["pominiete"][0]["powod"])


if __name__ == "__main__":
    unittest.main()
