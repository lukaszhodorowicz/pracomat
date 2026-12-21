"""Odczekanie po odmowie portalu (faza 2): plik odmowy.json, wstrzymanie systemu w biegu, inne systemy bez zmian."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import AtrapaKlienta, teczka
from automat import konfiguracja_mac as km
from automat import stan as st
from automat import wysylka_mac as wm
from automat.konfiguracja import Konfiguracja, System
from automat.odmowy import Odmowy, system_zadania

ZADANIE = {"id": 5, "tab": 625, "wiersz": 7, "tryb": "proba", "system": "ashby"}
ODMOWA = (
    "portal odrzucił połączenie: cierpliwosci przeprowadzanie weryfikacji zabezpieczen"
)


class Zegar:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class TestPlikOdmow(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plik = Path(t.name) / "stan" / "odmowy.json"
        self.zegar = Zegar()
        self.o = Odmowy(self.plik, self.zegar)

    def test_bez_pliku_system_jest_wolny(self):
        self.assertEqual(self.o.pozostalo_min("pracuj"), 0)

    def test_po_odmowie_system_stoi_a_potem_sie_zwalnia(self):
        self.o.zapisz("pracuj", 120)
        self.assertEqual(self.o.pozostalo_min("pracuj"), 120)
        self.zegar.t += 60 * 119
        self.assertEqual(self.o.pozostalo_min("pracuj"), 1)
        self.zegar.t += 60
        self.assertEqual(self.o.pozostalo_min("pracuj"), 0)

    def test_stan_jest_w_pliku_json_per_system(self):
        self.o.zapisz("pracuj", 30)
        dane = json.loads(self.plik.read_text(encoding="utf-8"))
        self.assertEqual(dane, {"pracuj": self.zegar.t + 1800})
        self.assertEqual(self.o.pozostalo_min("linkedin"), 0)
        self.o.zapisz("linkedin", 10)
        self.assertEqual(
            set(json.loads(self.plik.read_text(encoding="utf-8"))),
            {"pracuj", "linkedin"},
        )

    def test_zero_minut_wylacza_odczekanie(self):
        self.o.zapisz("pracuj", 0)
        self.assertFalse(self.plik.exists())

    def test_uszkodzony_plik_nie_blokuje_wysylki(self):
        self.plik.parent.mkdir(parents=True)
        for tresc in ("{nie json", "[1, 2]", '{"pracuj": "kiedyś"}'):
            self.plik.write_text(tresc, encoding="utf-8")
            self.assertEqual(self.o.pozostalo_min("pracuj"), 0, tresc)

    def test_rozpoznanie_powodu_takze_po_klikniecia(self):
        self.assertTrue(Odmowy.po_odmowie(ODMOWA))
        self.assertTrue(Odmowy.po_odmowie("po kliknięciu wysyłki: " + ODMOWA))
        self.assertFalse(Odmowy.po_odmowie("inna firma albo tytuł na stronie"))


def kon_z_systemami(wyniki, minuty=45):
    systemy = {
        "ashby": System("ashby", ("jobs.ashbyhq.com",)),
        "pracuj": System("pracuj", ("pracuj.pl",)),
    }
    dane = {
        "kto": "mac",
        "sciezki": {"wyniki": wyniki},
        "przegladarka": {"odczekanie_po_odmowie_min": minuty},
    }
    return Konfiguracja(dane, systemy)


def przebieg_zwraca(stan, powod):
    p = mock.patch.object(wm, "Przebieg")
    atrapa = p.start()
    atrapa.return_value.uruchom.return_value = (stan, powod, {"tryb": "proba"})
    return p, atrapa


class TestBiegPoOdmowie(unittest.TestCase):
    def setUp(self):
        self.kat = teczka(list_=False, test=self)  # kanal_url na jobs.ashbyhq.com
        self.kon = kon_z_systemami(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dz = wm.Dziennik(Path(t.name))
        self.zegar = Zegar()
        self.o = Odmowy(self.dz.plik.parent / "odmowy.json", self.zegar)
        self.logi = []

    def bieg(self, klient, fabryka=lambda kon: (None, None, {})):
        return wm.bieg(
            self.kon, klient, self.dz, fabryka, self.logi.append, odmowy=self.o
        )

    def test_system_zadania_z_teczki(self):
        self.assertEqual(system_zadania(self.kon, self.kat), "ashby")
        self.assertIsNone(
            system_zadania(Konfiguracja({"sciezki": {}}), self.kat)
        )  # kon bez systemów
        self.assertIsNone(
            system_zadania(self.kon, self.kat.parent)
        )  # brak do-wysylki.json

    def test_wynik_z_odmowa_wpisuje_odczekanie_dla_systemu(self):
        p, _ = przebieg_zwraca(st.ZATRZYMANA, ODMOWA)
        try:
            self.assertEqual(self.bieg(AtrapaKlienta([ZADANIE])), 1)
        finally:
            p.stop()
        self.assertEqual(self.o.pozostalo_min("ashby"), 45)
        self.assertEqual(self.o.pozostalo_min("pracuj"), 0)
        self.assertTrue(any("portal odmówił" in t for t in self.logi))

    def test_drugi_bieg_nie_przejmuje_zadania_tego_systemu(self):
        self.o.zapisz("ashby", 45)
        k = AtrapaKlienta([ZADANIE])
        fabryka = mock.Mock()
        self.assertEqual(self.bieg(k, fabryka), 0)
        self.assertEqual(k.przejete, [])
        fabryka.assert_not_called()  # Chrome nawet nie startuje
        self.assertTrue(any("stoi po odmowie portalu" in t for t in self.logi))

    def test_zadanie_innego_systemu_jest_przejmowane(self):
        self.o.zapisz("pracuj", 45)  # stoi pracuj, a zadanie jest na ashby
        k = AtrapaKlienta([ZADANIE])
        p, _ = przebieg_zwraca(st.PROBA, "próba ok")
        try:
            self.assertEqual(self.bieg(k), 1)
        finally:
            p.stop()
        self.assertEqual(k.przejete, [5])

    def test_po_uplywie_odczekania_system_znow_pracuje(self):
        self.o.zapisz("ashby", 45)
        self.zegar.t += 45 * 60
        p, _ = przebieg_zwraca(st.PROBA, "próba ok")
        try:
            self.assertEqual(self.bieg(AtrapaKlienta([ZADANIE])), 1)
        finally:
            p.stop()

    def test_blad_zapisu_odmowy_nie_gubi_wyniku(self):
        p, _ = przebieg_zwraca(st.ZATRZYMANA, ODMOWA)
        k = AtrapaKlienta([ZADANIE])
        try:
            with mock.patch.object(Odmowy, "zapisz", side_effect=OSError("dysk pełny")):
                self.assertEqual(self.bieg(k), 1)
        finally:
            p.stop()
        self.assertEqual(k.wyniki, [(5, st.ZATRZYMANA, ODMOWA)])
        self.assertEqual(self.dz.stan_zadan()[5]["wynik"]["stan"], st.ZATRZYMANA)

    def test_zwykle_zatrzymanie_nie_wstrzymuje_systemu(self):
        p, _ = przebieg_zwraca(
            st.ZATRZYMANA, "inna firma albo tytuł na stronie: brak słów nazwy firmy"
        )
        try:
            self.bieg(AtrapaKlienta([ZADANIE]))
        finally:
            p.stop()
        self.assertEqual(self.o.pozostalo_min("ashby"), 0)

    def test_odczekanie_zero_w_konfiguracji_wylacza_wstrzymanie(self):
        self.kon = kon_z_systemami(str(self.kat.parent), minuty=0)
        p, _ = przebieg_zwraca(st.ZATRZYMANA, ODMOWA)
        try:
            self.bieg(AtrapaKlienta([ZADANIE]))
        finally:
            p.stop()
        self.assertEqual(self.o.pozostalo_min("ashby"), 0)

    def test_domyslny_plik_odmowy_lezy_obok_dziennika(self):
        p, _ = przebieg_zwraca(st.ZATRZYMANA, ODMOWA)
        try:
            wm.bieg(
                self.kon,
                AtrapaKlienta([ZADANIE]),
                self.dz,
                lambda kon: (None, None, {}),
                self.logi.append,
            )
        finally:
            p.stop()
        self.assertTrue((self.dz.plik.parent / "odmowy.json").is_file())


class TestUstawienieOdczekania(unittest.TestCase):
    def test_domyslne_120_minut_i_sprawdzenie_typu(self):
        self.assertEqual(km.DOMYSLNE["przegladarka"]["odczekanie_po_odmowie_min"], 120)
        p = {**km.DOMYSLNE["przegladarka"], "odczekanie_po_odmowie_min": -1}
        from automat.konfiguracja import BladKonfiguracji

        with self.assertRaises(BladKonfiguracji):
            km.sprawdz_przegladarke(p)
        km.sprawdz_przegladarke(
            {**km.DOMYSLNE["przegladarka"], "odczekanie_po_odmowie_min": 0}
        )  # 0 = bez odczekania


if __name__ == "__main__":
    unittest.main()
