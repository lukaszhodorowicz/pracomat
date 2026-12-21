"""Filtr „Kiedy znaleziona” z godziną i minutą: ostatnia godzina, ostatnie 3 godziny i własny zakres od-do.

Dane zmyślone. Czas w grudniu: Europe/Warsaw = UTC+1, więc `08:30Z` to 9:30 w Warszawie.
Funkcje i ekran wywoływane w procesie testu, bez serwera; zegar „ostatnich godzin” podany jawnie.
"""

import dataclasses
import datetime
import itertools
import re
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pomoc  # noqa: F401 — ścieżka repozytorium
from pomoc_panel import swiat

from automat import oferty_czas as oczas, oferty_ekran, oferty_filtry as f, oferty_liczniki as ol, oferty_pusto, oferty_wszystkie as ow, strona
from automat import stan as st
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok

WAW = ZoneInfo("Europe/Warsaw")
DZIS = datetime.date(2031, 12, 17)
TERAZ = datetime.datetime(2031, 12, 17, 12, 0, tzinfo=WAW)


def _oferta(pobrano: str, portal: str = "pracuj") -> dict:
    return {"pobrano": pobrano, "dzien": oczas.minuta_znalezienia(pobrano)[:10], "portal": portal}


def _z_adresu(adres: str, teraz=TERAZ) -> f.Filtry:
    return f.Filtry.z_zapytania(parse_qs(urlsplit(adres).query), DZIS, teraz=teraz)


class TestOstatnieGodziny(unittest.TestCase):
    def test_ostatnia_godzina_30_min_tak_2_h_nie(self):
        fl = f.Filtry.z_zapytania({"okres": ["1h"]}, DZIS, teraz=TERAZ)
        self.assertEqual((fl.ostatnie, fl.od, fl.do), ("1h", "", ""))
        self.assertTrue(fl.pasuje(_oferta("2031-12-17T11:30:00+01:00")))
        self.assertTrue(fl.pasuje(_oferta("2031-12-17T10:30:00Z")))  # 11:30 w Warszawie
        self.assertFalse(fl.pasuje(_oferta("2031-12-17T10:00:00+01:00")))
        self.assertFalse(fl.pasuje(_oferta("")))

    def test_ostatnie_3_godziny(self):
        fl = f.Filtry.z_zapytania({"okres": ["3h"]}, DZIS, teraz=TERAZ)
        self.assertTrue(fl.pasuje(_oferta("2031-12-17T10:00:00+01:00")))
        self.assertFalse(fl.pasuje(_oferta("2031-12-17T08:59:00+01:00")))

    def test_przyciski_obok_obecnych_i_wlaczony(self):
        fl = f.Filtry.z_zapytania({"okres": ["1h"]}, DZIS, teraz=TERAZ)
        przyciski = fl.szybkie(DZIS)
        self.assertEqual(
            [n for n, _, _ in przyciski],
            ["Kiedykolwiek", "Ostatnia godzina", "Ostatnie 3 godziny", "Dziś", "7 dni", "30 dni"],
        )
        self.assertEqual([n for n, _, wl in przyciski if wl], ["Ostatnia godzina"])
        self.assertEqual(dict((n, a) for n, a, _ in przyciski)["Ostatnie 3 godziny"], "oferty?okres=3h")
        self.assertEqual(dict((n, a) for n, a, _ in przyciski)["Dziś"], "oferty?od=2031-12-17&do=2031-12-17")


class TestJednoTeraz(unittest.TestCase):
    """„Teraz” odcina oferty późniejsze i jest jedno dla całego ekranu; godziny to upływ czasu, nie wskazania zegara."""

    def test_oferty_po_teraz_odpadaja(self):
        teraz = datetime.datetime(2031, 12, 17, 9, 33, 0, tzinfo=WAW)
        for adres in ("oferty?od=2031-12-17T09:30", "oferty?od=2031-12-17", "oferty?okres=1h", "oferty?okres=3h"):
            fl = _z_adresu(adres, teraz)
            for pobrano, tak in (
                ("2031-12-17T08:32:59Z", True),
                ("2031-12-17T08:33:00Z", True),
                ("2031-12-17T08:33:01Z", False),  # ta sama minuta, ale po „teraz”
                ("2031-12-17T08:36:00Z", False),
            ):
                with self.subTest(adres=adres, pobrano=pobrano):
                    self.assertEqual(fl.pasuje(_oferta(pobrano)), tak)

    def test_podane_do_nie_jest_ucinane_do_teraz(self):
        fl = _z_adresu("oferty?od=2031-12-17T09:30&do=2031-12-17T09:35", datetime.datetime(2031, 12, 17, 9, 33, tzinfo=WAW))
        self.assertTrue(fl.pasuje(_oferta("2031-12-17T08:35:59Z")))

    def test_zmiana_czasu_liczy_uplyw_w_utc(self):
        for teraz_utc in ("2026-03-29T01:15:00+00:00", "2026-10-25T01:15:00+00:00", "2026-10-25T02:15:00+00:00"):
            chwila = datetime.datetime.fromisoformat(teraz_utc)
            for okres, minuty, tak in (
                ("1h", 20, True), ("1h", 60, True), ("1h", 61, False), ("1h", 80, False),
                ("3h", 140, True), ("3h", 180, True), ("3h", 181, False), ("3h", 200, False),
            ):
                fl = _z_adresu(f"oferty?okres={okres}", chwila.astimezone(WAW))
                pobrano = (chwila - datetime.timedelta(minutes=minuty)).isoformat()
                with self.subTest(teraz=teraz_utc, okres=okres, minuty=minuty):
                    self.assertEqual(fl.pasuje(_oferta(pobrano)), tak)

    def test_zmiana_czasu_puste_do(self):
        # 25.10.2026 o 2:10 drugi raz tej nocy; 2:40 sprzed zmiany już było, 2:40 po zmianie dopiero będzie
        teraz = datetime.datetime.fromisoformat("2026-10-25T01:10:00+00:00").astimezone(WAW)
        fl = _z_adresu("oferty?od=2026-10-25T01:00", teraz)
        self.assertTrue(fl.pasuje(_oferta("2026-10-25T00:40:00Z")))
        self.assertFalse(fl.pasuje(_oferta("2026-10-25T01:40:00Z")))

    def test_zegar_odczytany_raz_przy_budowie_filtrow(self):
        with mock.patch.object(oczas, "teraz_warszawa", return_value=TERAZ) as zegar:
            for fl in (f.Filtry.z_zapytania({"okres": ["1h"]}, DZIS), f.Filtry(od="2031-12-17T09:30")):
                zegar.reset_mock()
                self.assertTrue(fl.pasuje(_oferta("2031-12-17T11:00:00+01:00")))
                self.assertIs(dataclasses.replace(fl, zakladka="", strona=1).teraz, TERAZ)
                zegar.assert_not_called()


class TestWlasnyZakres(unittest.TestCase):
    def test_zakres_930_935_tylko_te_minuty(self):
        fl = _z_adresu("oferty?od=2031-12-17T09:30&do=2031-12-17T09:35")
        self.assertEqual((fl.od, fl.do), ("2031-12-17T09:30", "2031-12-17T09:35"))
        for pobrano, tak in (
            ("2031-12-17T08:29:59Z", False),
            ("2031-12-17T08:30:00Z", True),
            ("2031-12-17T09:33:10+01:00", True),
            ("2031-12-17T08:35:59Z", True),
            ("2031-12-17T08:36:00Z", False),
            ("2031-12-16T09:32:00+01:00", False),
        ):
            self.assertEqual(fl.pasuje(_oferta(pobrano)), tak, pobrano)

    def test_puste_do_to_teraz(self):
        fl = _z_adresu("oferty?od=2031-12-17T09:30&do=")
        self.assertEqual((fl.od, fl.do), ("2031-12-17T09:30", ""))
        self.assertTrue(fl.pasuje(_oferta("2031-12-17T11:59:00+01:00")))
        self.assertFalse(fl.pasuje(_oferta("2031-12-17T09:29:00+01:00")))
        self.assertEqual(oczas.opis(fl.od, fl.do, ""), "od 17.12.2031 9:30 do teraz")

    def test_zakres_w_adresie_przezywa_odswiezenie(self):
        fl = _z_adresu("oferty?od=2031-12-17T09:30&do=2031-12-17T09:35&portal=pracuj&q=analityk")
        adres = fl.adres(strona=2)
        self.assertIn("od=2031-12-17T09%3A30", adres)
        po = _z_adresu(adres)
        self.assertEqual(po, fl.__class__(**{**fl.__dict__, "strona": 2}))
        self.assertEqual(_z_adresu(_z_adresu("oferty?okres=3h").adres()).ostatnie, "3h")

    def test_zle_zapisy_pomijane(self):
        for zly in ("2031-12-17T9:30", "2031-13-01T09:30", "jutro", "2031-12-17T25:00"):
            self.assertEqual(_z_adresu(f"oferty?od={zly}").od, "", zly)
        self.assertEqual(_z_adresu("oferty?okres=5h").ostatnie, "")

    def test_razem_z_filtrem_zrodla(self):
        fl = _z_adresu("oferty?od=2031-12-17T09:30&do=2031-12-17T09:32&portal=pracuj")
        self.assertTrue(fl.pasuje(_oferta("2031-12-17T08:31:00Z", "pracuj")))
        self.assertFalse(fl.pasuje(_oferta("2031-12-17T08:31:00Z", "linkedin")))
        self.assertFalse(fl.pasuje(_oferta("2031-12-17T08:40:00Z", "pracuj")))

    def test_sprzecznosc_i_opis(self):
        fl = _z_adresu("oferty?od=2031-12-17T10:00&do=2031-12-17T09:00")
        self.assertIn("wykluczają się", oferty_pusto.sprzecznosc(fl))
        self.assertEqual(oferty_pusto.sprzecznosc(_z_adresu("oferty?od=2031-12-17T10:00&do=2031-12-17")), "")
        self.assertEqual(oczas.opis("2031-12-17T09:30", "2031-12-17T09:35", ""), "17.12.2031 9:30–9:35")


class TestEkran(unittest.TestCase):
    """Cały ekran `/oferty` wyrenderowany w procesie: lista, liczby na zakładkach, formularz i kolumna „Znaleziona”."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path

        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        kat = Path(t.name)
        kon, s, _ = swiat(kat, dzis=DZIS)
        kon.dane.update(magazyn="sqlite", sqlite={"plik": str(kat / "oferty.db"), "tabele": [625]})
        m = MagazynSqlite(kon)
        cls.addClassCleanup(m.zamknij)
        for i, minuta, zrodlo in (
            (1, "08:29:30", "pracuj"), (2, "08:30:05", "pracuj"), (3, "08:32:40", "linkedin"),
            (4, "08:35:59", "pracuj"), (5, "08:36:00", "pracuj"), (6, "10:45:00", "pracuj"),
        ):
            m.wstaw(625, [{
                "id": 700 + i, "tytul": f"Analityk {i}", "firma": f"Firma {i}", "zrodlo": f"czujka:{zrodlo}",
                "pobrano": f"2031-12-17T{minuta}Z", "url": f"https://{zrodlo}.example.test/{i}", "triaz": "KANDYDAT",
            }], zachowaj_id=True)
        s.przejdz(625, 702, st.ODRZUCONA, "test")
        cls.addClassCleanup(s.zamknij)
        zn = strona.znacznik(kon["strona.token"])
        cls.widok = staticmethod(lambda: Widok(kon, s, zn, dzis=DZIS, dzis_warszawa=DZIS))

    def _html(self, adres: str) -> str:
        with mock.patch.object(oczas, "teraz_warszawa", return_value=TERAZ):
            return oferty_ekran.strona(self.widok(), parse_qs(urlsplit(adres).query))

    def test_lista_i_liczby_zakladek_z_zakresem(self):
        adres = "oferty?od=2031-12-17T09:30&do=2031-12-17T09:35"
        html = self._html(adres)
        self.assertEqual(sorted(re.findall(r'>(Analityk \d)</a>', html)), ["Analityk 2", "Analityk 3", "Analityk 4"])
        self.assertIn('data-count="3"', html)
        liczby = ow.liczby_zakladek(self.widok(), _z_adresu(adres))
        self.assertEqual(liczby[""], 3)
        w_zakresie = [o for o in ol.katalog_ofert(self.widok()) if o["id"] in (702, 703, 704)]
        for kl in liczby:
            self.assertEqual(liczby[kl], sum(kl == "" or kl in o["zakladki"] for o in w_zakresie), kl)
        self.assertLess(liczby[""], ow.liczby_zakladek(self.widok(), f.Filtry())[""])
        self.assertIn("Znaleziona: 17.12.2031 9:30–9:35", html)
        # formularz zachowuje zakres i jest otwarty, a kolumna „Znaleziona” pokazuje godzinę i minutę
        self.assertIn('name="od" value="2031-12-17T09:30"', html)
        self.assertIn('name="do" value="2031-12-17T09:35"', html)
        self.assertRegex(html, r'id="o-wlasny-zakres">')
        self.assertEqual(
            sorted(re.findall(r'<span class="date-cell">([^<]+)', html)), ["17 gru, 09:30", "17 gru, 09:32", "17 gru, 09:35"]
        )

    def test_zakres_ze_zrodlem_i_ostatnia_godzina_na_ekranie(self):
        html = self._html("oferty?od=2031-12-17T09:30&do=2031-12-17T09:35&portal=pracuj")
        self.assertEqual(sorted(re.findall(r'>(Analityk \d)</a>', html)), ["Analityk 2", "Analityk 4"])
        self.assertIn('<input type="hidden" name="portal" value="pracuj">', html)
        html = self._html("oferty?okres=1h")
        self.assertEqual(re.findall(r'>(Analityk \d)</a>', html), ["Analityk 6"])
        self.assertIn('id="o-wlasny-zakres" hidden', html)
        self.assertIn("Znaleziona: ostatnia godzina", html)

    def test_liczby_zakladek_i_lista_z_jednego_teraz(self):
        """Zegar rusza między liczeniem zakładek a listą: oferta na granicy okresu i oferta „za chwilę” są spójne."""
        for adres, start, ile in (
            ("oferty?okres=1h", "2031-12-17T11:45:00+00:00", 1),
            ("oferty?okres=3h", "2031-12-17T11:29:30+00:00", 6),
            ("oferty?od=2031-12-17T09:30", "2031-12-17T08:35:58.999000+00:00", 2),
        ):
            poczatek = datetime.datetime.fromisoformat(start).astimezone(WAW)
            tyk = itertools.count()
            zegar = lambda p=poczatek, t=tyk: p + datetime.timedelta(milliseconds=5 * next(t))  # noqa: E731
            with self.subTest(adres=adres), mock.patch.object(oczas, "teraz_warszawa", side_effect=zegar):
                html = oferty_ekran.strona(self.widok(), parse_qs(urlsplit(adres).query))
                zakladka = re.search(r'data-tab="all".*?<span class="tab-count tabular">(\d+)</span>', html, re.S)
                self.assertEqual(int(zakladka.group(1)), ile)
                self.assertEqual(len(re.findall(r">(Analityk \d)</a>", html)), ile)
