"""Testy czujka.toml: wzór z repozytorium się wczytuje, domyślne portale, błędy konfiguracji, kształt konfiguracji magazynu."""

import os
import tempfile
import unittest
from pathlib import Path

from atrapy import KORZEN
from czujka import konfiguracja as ck
from czujka.konfiguracja import ZMIENNA, BladKonfiguracji, DOMYSLNE, sciezka_pliku, wczytaj
from pomoc_frazy import sprawdz

WZOR = KORZEN / "config" / "przyklad" / "czujka.toml"
GRUPY = {"kolejnosc": ["g"], "grupy": {"g": ["AI Consultant"]}}


class TestKonfiguracja(unittest.TestCase):
    def test_wzor_bez_list_wyszukiwania_nie_startuje_az_kreator_ich_nie_wpisze(self):
        """Wzór nie ma cudzych list (grupy, frazy): czujka bez fraz z rozmowy „Czego szukasz” nie rusza, a po ich wpisaniu
        wczytuje się z wszystkimi portalami włączonymi."""
        import tomllib

        with self.assertRaisesRegex(BladKonfiguracji, "kolejnosc|brak fraz"):
            wczytaj(WZOR)
        surowe = tomllib.loads(WZOR.read_text(encoding="utf-8"))
        surowe["portale"]["linkedin"].update(GRUPY)
        surowe["portale"]["pracuj"]["frazy"] = ["księgowa"]
        surowe["agregatory"]["frazy"] = ["accountant"]
        u = sprawdz(surowe)
        self.assertEqual(set(u.portale), set(DOMYSLNE))  # D-2026-11-06-02: LinkedIn i pracuj.pl domyślnie włączone
        self.assertEqual(u.portale["linkedin"]["wspolne"], {"location": "Poland", "f_E": "4"})
        self.assertEqual(u.portale["euremotejobs"]["frazy"], ["accountant"])

    def test_przelaczniki_wylaczaja_portal(self):
        u = sprawdz({"portale": {"linkedin": {"wlaczony": False}, "pracuj": {"wlaczony": False}}})
        self.assertNotIn("linkedin", u.portale)
        self.assertNotIn("pracuj", u.portale)
        self.assertIn("himalayas", u.portale)

    def test_wylaczony_portal_bez_fraz_wczytuje_sie_a_wlaczony_nie(self):
        """Kod nie ma fraz domyślnych: wyłączony Pracuj.pl i wyłączone agregatory frazowe nie potrzebują fraz."""
        frazowe = ("himalayas", "jobicy", "euremotejobs")
        wylaczone = {n: {"wlaczony": False} for n in ("linkedin", "pracuj", *frazowe)}
        u = ck.sprawdz({"portale": wylaczone})
        self.assertFalse(set(frazowe) & set(u.portale))
        for wlaczony in ("pracuj", *frazowe):
            with self.subTest(wlaczony), self.assertRaisesRegex(BladKonfiguracji, f"portale.{wlaczony}: brak fraz"):
                ck.sprawdz({"portale": {**wylaczone, wlaczony: {"wlaczony": True}}})

    def test_agregatory_dziedzicza_wspolne_frazy_i_okno_chyba_ze_maja_wlasne(self):
        u = sprawdz({"portale": {"linkedin": GRUPY | {"wlaczony": True}}, "agregatory": {"okno_h": 24, "frazy": ["x"]}})
        self.assertEqual(u.portale["himalayas"]["frazy"], ["x"])
        self.assertEqual(u.portale["nofluffjobs"]["okno_h"], 24)
        self.assertEqual(u.portale["remoterocketship"]["okno_h"], 24)
        self.assertEqual(u.portale["euremotejobs"]["frazy"], ["x"])  # bez własnej listy w kodzie: frazy wspólne

    def test_pracuj_idzie_do_tabeli_624_a_reszta_do_625(self):
        u = sprawdz({"portale": {"linkedin": GRUPY}})
        self.assertEqual(u.portale["pracuj"]["tabela"], 624)
        self.assertEqual({n: p["tabela"] for n, p in u.portale.items() if n != "pracuj"}, {n: 625 for n in u.portale if n != "pracuj"})

    def test_bledy(self):
        with self.assertRaisesRegex(BladKonfiguracji, "nieznane nazwy"):
            sprawdz({"portale": {"nieznany": {}}})
        with self.assertRaisesRegex(BladKonfiguracji, "pusta `kolejnosc`"):
            sprawdz({})
        with self.assertRaisesRegex(BladKonfiguracji, "nie ma listy fraz"):
            sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {}}}})
        with self.assertRaisesRegex(BladKonfiguracji, "nie jest na liście"):
            sprawdz({"portale": {"linkedin": GRUPY}, "magazyn": {"tabele": [625]}})
        with self.assertRaisesRegex(BladKonfiguracji, "wymaga magazyn.url"):
            sprawdz({"portale": {"linkedin": GRUPY}, "magazyn": {"typ": "baserow"}})
        with self.assertRaisesRegex(BladKonfiguracji, "sqlite"):
            sprawdz({"portale": {"linkedin": GRUPY}, "magazyn": {"typ": "csv"}})
        with self.assertRaisesRegex(BladKonfiguracji, "brak fraz"):
            sprawdz({"portale": {"linkedin": GRUPY, "pracuj": {"frazy": []}}})

    def test_kon_magazynu_ma_ksztalt_oczekiwany_przez_automat(self):
        u = sprawdz({"portale": {"linkedin": GRUPY}, "magazyn": {"plik": "/tmp/x.db"}})
        kon = u.kon_magazynu()
        self.assertEqual(kon.tabele, [625, 624])
        self.assertEqual(kon.dane["magazyn"], "sqlite")
        self.assertEqual(kon.dane["sqlite"]["plik"], "/tmp/x.db")
        b = sprawdz({"portale": {"linkedin": GRUPY}, "magazyn": {"typ": "baserow", "url": "https://b.test", "token_plik": "/t"}}).kon_magazynu()
        self.assertEqual(b.dane["baserow"], {"url": "https://b.test", "token_plik": "/t", "token_keychain": "", "tabele": [625, 624]})

    def test_sciezka_z_argumentu_zmiennej_i_brak_pliku(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.toml"
            p.write_text("")
            self.assertEqual(sciezka_pliku(str(p)), p)
            stare = os.environ.get(ZMIENNA)
            os.environ[ZMIENNA] = str(p)
            try:
                self.assertEqual(sciezka_pliku(None), p)
            finally:
                os.environ.pop(ZMIENNA, None)
                if stare:
                    os.environ[ZMIENNA] = stare
            with self.assertRaisesRegex(BladKonfiguracji, "nie istnieje"):
                sciezka_pliku(str(Path(t) / "nie-ma.toml"))
        with self.assertRaisesRegex(BladKonfiguracji, "brak ścieżki"):
            sciezka_pliku(None)

    def test_zly_toml(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.toml"
            p.write_text("[magazyn\n")
            with self.assertRaisesRegex(BladKonfiguracji, "nieczytelny"):
                wczytaj(p)


if __name__ == "__main__":
    unittest.main()
