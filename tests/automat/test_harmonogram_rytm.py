"""Testy działającego harmonogramu (cv-match-39): tryb „co X” i „o wybranych godzinach”, bramka w cykl.py, panel i migracja co_minut."""

from __future__ import annotations

import contextlib
import datetime
import io
import shutil
import sqlite3
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
import pomoc_ustawienia as pu
from pomoc import KORZEN
from test_cykl import TOML, Pracownik
from test_strona_ustawienia import Podstawa

from automat import cykl, harmonogram, konfiguracja, serwer_trasy, stan, strona, strona_ustawienia
from automat.strona_widok import Widok

WAW = ZoneInfo("Europe/Warsaw")


def dt_waw(rok: int, miesiac: int, dzien: int, godz: int, minuta: int) -> datetime.datetime:
    return datetime.datetime(rok, miesiac, dzien, godz, minuta, tzinfo=WAW)


class TestLogikaHarmonogramu(unittest.TestCase):
    def test_tryb_o_godzinach_12_00_wczoraj_12_00_teraz_11_50_nie_szuka_a_12_05_szuka(self):
        ust = {"tryb": "godziny", "godziny": ["12:00"]}
        ost = dt_waw(2026, 12, 1, 12, 0)
        self.assertFalse(harmonogram.czy_szukac(ust, ost, dt_waw(2026, 12, 2, 11, 50)))
        self.assertTrue(harmonogram.czy_szukac(ust, ost, dt_waw(2026, 12, 2, 12, 5)))
        # Po uruchomieniu o 12:05 kolejne budzenie o 12:20 nie szuka
        self.assertFalse(harmonogram.czy_szukac(ust, dt_waw(2026, 12, 2, 12, 5), dt_waw(2026, 12, 2, 12, 20)))

    def test_tryb_co_3_godziny_2h50_nie_szuka_3h05_szuka(self):
        ust = {"tryb": "co", "co": 3, "jednostka": "godzin"}
        teraz = dt_waw(2026, 12, 2, 15, 0)
        ost_za_wczesnie = teraz - datetime.timedelta(hours=2, minutes=50)
        ost_pora = teraz - datetime.timedelta(hours=3, minutes=5)
        self.assertFalse(harmonogram.czy_szukac(ust, ost_za_wczesnie, teraz))
        self.assertTrue(harmonogram.czy_szukac(ust, ost_pora, teraz))

    def test_stara_konfiguracja_co_minut_60_dziala_jako_co_60_minut(self):
        ust = harmonogram.odczytaj_ustawienia({"co_minut": 60})
        self.assertEqual(ust["tryb"], "co")
        self.assertEqual(ust["co"], 60)
        self.assertEqual(ust["jednostka"], "minut")
        teraz = dt_waw(2026, 12, 2, 14, 0)
        self.assertFalse(harmonogram.czy_szukac(ust, teraz - datetime.timedelta(minutes=50), teraz))
        self.assertTrue(harmonogram.czy_szukac(ust, teraz - datetime.timedelta(minutes=65), teraz))

    def test_nastepne_szukanie_wyliczane_poprawnie_dla_obu_trybow(self):
        ost = dt_waw(2026, 12, 2, 10, 0)
        teraz = dt_waw(2026, 12, 2, 11, 0)
        cel_co, juz_co = harmonogram.nastepne_szukanie({"tryb": "co", "co": 3, "jednostka": "godzin"}, ost, teraz)
        self.assertEqual((cel_co, juz_co), (dt_waw(2026, 12, 2, 13, 0), False))
        self.assertEqual(harmonogram.formatuj_nastepne(cel_co, juz_co), "2.12.2026, 13:00")

        cel_g1, juz_g1 = harmonogram.nastepne_szukanie({"tryb": "godziny", "godziny": ["12:00"]}, dt_waw(2026, 12, 1, 12, 0), dt_waw(2026, 12, 2, 11, 50))
        self.assertEqual((cel_g1, juz_g1), (dt_waw(2026, 12, 2, 12, 0), False))
        self.assertEqual(harmonogram.formatuj_nastepne(cel_g1, juz_g1), "2.12.2026, 12:00")

        cel_g2, juz_g2 = harmonogram.nastepne_szukanie({"tryb": "godziny", "godziny": ["12:00"]}, dt_waw(2026, 12, 2, 12, 5), dt_waw(2026, 12, 2, 12, 20))
        self.assertEqual((cel_g2, juz_g2), (dt_waw(2026, 12, 3, 12, 0), False))
        self.assertEqual(harmonogram.formatuj_nastepne(cel_g2, juz_g2), "3.12.2026, 12:00")

    def test_kilka_godzin_dziennie(self):
        ust = {"tryb": "godziny", "godziny": ["08:00", "18:00"]}
        self.assertFalse(harmonogram.czy_szukac(ust, dt_waw(2026, 12, 2, 8, 5), dt_waw(2026, 12, 2, 17, 55)))
        self.assertTrue(harmonogram.czy_szukac(ust, dt_waw(2026, 12, 2, 8, 5), dt_waw(2026, 12, 2, 18, 2)))
        cel, juz = harmonogram.nastepne_szukanie(ust, dt_waw(2026, 12, 2, 8, 5), dt_waw(2026, 12, 2, 10, 0))
        self.assertEqual((cel, juz), (dt_waw(2026, 12, 2, 18, 0), False))


class TestBramkaWCyklu(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml")
        (self.kat / "czujka.toml").write_text("", encoding="utf-8")
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")
        self.stan_db = self.kat / "stan" / "stan.db"
        self.zamek = self.kat / "stan" / "cykl.lock"

    def zapisz_konfig(self, sekcja_harmonogram: str) -> Path:
        plik = self.kat / "automat.toml"
        plik.write_text(TOML.format(kat=self.kat) + "\n" + sekcja_harmonogram + "\n", encoding="utf-8")
        return plik

    def uruchom_o(self, plik: Path, chwila: datetime.datetime, praca: Pracownik) -> int:
        with (
            mock.patch.object(cykl, "podproces", praca),
            mock.patch.object(cykl, "pula_do_triazu", lambda kon, dni: {}),
            mock.patch.object(harmonogram, "teraz", return_value=chwila),
            mock.patch.object(cykl, "teraz", return_value=chwila.isoformat(timespec="seconds")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return cykl.main(["--config", str(plik)])

    def test_o_godzinach_12_00_przed_pora_wychodzi_bez_szukania_i_bez_blokady_a_po_porze_szuka(self):
        plik = self.zapisz_konfig('[harmonogram]\ntryb = "godziny"\ngodziny = ["12:00"]')
        harmonogram.zapisz_ostatni_start(self.stan_db, dt_waw(2026, 12, 1, 12, 0))

        p1 = Pracownik()
        with mock.patch.object(cykl.blokada, "zajmij", wraps=cykl.blokada.zajmij) as zajmij:
            kod1 = self.uruchom_o(plik, dt_waw(2026, 12, 2, 11, 50), p1)
        self.assertEqual(kod1, 0)
        self.assertEqual(p1.wywolania, [])
        self.assertFalse(zajmij.called, "cykl przed porą nie zakłada blokady cykl.lock")
        self.assertFalse(self.zamek.exists())

        p2 = Pracownik()
        kod2 = self.uruchom_o(plik, dt_waw(2026, 12, 2, 12, 5), p2)
        self.assertEqual(kod2, 0)
        self.assertIn("czujka", p2.kroki())
        self.assertEqual(harmonogram.odczytaj_ostatni_start(self.stan_db), dt_waw(2026, 12, 2, 12, 5))

        # Kolejne budzenie o 12:20 znów wychodzi bez pracy i bez blokady
        p3 = Pracownik()
        self.zamek.unlink(missing_ok=True)
        with mock.patch.object(cykl.blokada, "zajmij", wraps=cykl.blokada.zajmij) as zajmij3:
            kod3 = self.uruchom_o(plik, dt_waw(2026, 12, 2, 12, 20), p3)
        self.assertEqual(kod3, 0)
        self.assertEqual(p3.wywolania, [])
        self.assertFalse(zajmij3.called)

    def test_co_3_godziny_2h50_bez_szukania_3h05_szuka(self):
        plik = self.zapisz_konfig('[harmonogram]\ntryb = "co"\nco = 3\njednostka = "godzin"')
        start = dt_waw(2026, 12, 2, 9, 0)
        harmonogram.zapisz_ostatni_start(self.stan_db, start)

        p1 = Pracownik()
        with mock.patch.object(cykl.blokada, "zajmij", wraps=cykl.blokada.zajmij) as zajmij:
            kod1 = self.uruchom_o(plik, start + datetime.timedelta(hours=2, minutes=50), p1)
        self.assertEqual(kod1, 0)
        self.assertEqual(p1.wywolania, [])
        self.assertFalse(zajmij.called)

        p2 = Pracownik()
        kod2 = self.uruchom_o(plik, start + datetime.timedelta(hours=3, minutes=5), p2)
        self.assertEqual(kod2, 0)
        self.assertIn("czujka", p2.kroki())

    def test_po_zajeciu_blokady_uwzglednia_start_z_innego_cyklu(self):
        plik = self.zapisz_konfig("[harmonogram]\nco = 60")
        chwila = dt_waw(2026, 12, 2, 12, 5)
        zajmij = cykl.blokada.zajmij

        def zajmij_po_innym_cyklu(sciezka):
            harmonogram.zapisz_ostatni_start(self.stan_db, chwila)
            return zajmij(sciezka)

        praca = Pracownik()
        with mock.patch.object(cykl.blokada, "zajmij", side_effect=zajmij_po_innym_cyklu):
            self.assertEqual(self.uruchom_o(plik, chwila, praca), 0)
        self.assertEqual(praca.wywolania, [])

    def test_stara_konfiguracja_co_minut_60_w_automat_toml_dziala_w_cyklu(self):
        plik = self.zapisz_konfig("[harmonogram]\nco_minut = 60")
        kon = konfiguracja.wczytaj(str(plik))
        self.assertEqual(kon["harmonogram.tryb"], "co")
        self.assertEqual(kon["harmonogram.co"], 60)
        self.assertEqual(kon["harmonogram.jednostka"], "minut")

        start = dt_waw(2026, 12, 2, 10, 0)
        harmonogram.zapisz_ostatni_start(self.stan_db, start)

        p1 = Pracownik()
        kod1 = self.uruchom_o(plik, start + datetime.timedelta(minutes=50), p1)
        self.assertEqual(kod1, 0)
        self.assertEqual(p1.wywolania, [])

        p2 = Pracownik()
        kod2 = self.uruchom_o(plik, start + datetime.timedelta(minutes=65), p2)
        self.assertEqual(kod2, 0)
        self.assertIn("czujka", p2.kroki())


class TestPanelHarmonogramBezSerwera(unittest.TestCase):
    """Zapis i renderowanie zakładki Harmonogram wywołaniem funkcji panelu, bez serwera HTTP."""

    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(self.dir)))
        self.stan = stan.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.kon["sciezki.wyniki"])
        self.addCleanup(self.stan.zamknij)

    def _stan_db(self) -> Path:
        return Path(self.kon["sciezki.stan_db"]).expanduser()

    def widok(self) -> Widok:
        """Nowy widok dla każdego żądania, jak w serwerze."""
        return Widok(self.kon, self.stan, strona.znacznik(self.kon["strona.token"]), True)

    def get(self, *seg: str) -> str:
        html = serwer_trasy.strona(self.widok(), list(seg), {})
        self.assertIsNotNone(html, seg)
        return html

    def formularz(self, html: str) -> dict:
        """Pola formularza z wyświetlonej strony, jak wysłałaby je przeglądarka bez zmian."""
        return pu.pola_formularza(html, "ustawienia/harmonogram")

    def automat_toml(self) -> dict:
        return tomllib.loads((self.dir / "automat.toml").read_text(encoding="utf-8"))

    def test_zapis_w_panelu_zmienia_plik_i_pokazuje_nastepne_szukanie_bez_starego_dopisku(self):
        harmonogram.zapisz_ostatni_start(self._stan_db(), dt_waw(2026, 12, 1, 12, 0))
        teraz = dt_waw(2026, 12, 2, 10, 30)

        with mock.patch.object(harmonogram, "teraz", return_value=teraz):
            html0 = self.get("ustawienia", "harmonogram")
            self.assertNotIn("Plik harmonogramu systemu trzeba dopasować", html0)

            pola = self.formularz(html0)
            pola["harmonogram.tryb"] = ["godziny"]
            pola["harmonogram.godziny"] = ["12:00"]
            odp = strona_ustawienia.obsluz_post(self.widok(), ["harmonogram"], pola)
            self.assertEqual(odp.kod, 303, odp.tresc[:400])

            dane = self.automat_toml()
            self.assertEqual(dane["harmonogram"]["tryb"], "godziny")
            self.assertEqual(dane["harmonogram"]["godziny"], ["12:00"])

            html1 = self.get("ustawienia", "harmonogram")
            self.assertIn("Następne szukanie: 2.12.2026, 12:00", html1)
            self.assertIn("Pobieranie ofert potrwa najwyżej 23 godz. 30 min.", html1)
            self.assertIn('id="headerStatusPill"', html1)
            self.get("start")

            # Zmiana na „co 3 godziny” i zwykły zapis odświeża Następne szukanie i limit pobierania
            harmonogram.zapisz_ostatni_start(self._stan_db(), dt_waw(2026, 12, 2, 9, 0))
            pola2 = self.formularz(html1)
            pola2["harmonogram.tryb"] = ["co"]
            pola2["harmonogram.co"] = ["3"]
            pola2["harmonogram.jednostka"] = ["godzin"]
            odp2 = strona_ustawienia.obsluz_post(self.widok(), ["harmonogram"], pola2)
            self.assertEqual(odp2.kod, 303, odp2.tresc[:400])

            dane2 = self.automat_toml()
            self.assertEqual(dane2["harmonogram"]["tryb"], "co")
            self.assertEqual(dane2["harmonogram"]["co"], 3)
            self.assertEqual(dane2["harmonogram"]["jednostka"], "godzin")

            html2 = self.get("ustawienia", "harmonogram")
            self.assertIn("Następne szukanie: 2.12.2026, 12:00", html2)
            self.assertIn("Pobieranie ofert potrwa najwyżej 2 godz. 30 min.", html2)

            # Zapis bez przeładowania (fragment) odświeża #ust-nastepne-szukanie i #ust-limit-pobierania
            pola3 = self.formularz(html2)
            pola3["harmonogram.tryb"] = ["co"]
            pola3["harmonogram.co"] = ["12"]
            pola3["harmonogram.jednostka"] = ["godzin"]
            odp3 = strona_ustawienia.obsluz_post(
                self.widok(), ["harmonogram"], pola3, fragment=True, pole_auto="harmonogram.co"
            )
            frag = odp3.tresc
            self.assertEqual(odp3.kod, 200, frag)
            self.assertIn('data-podmien="ust-nastepne-szukanie"', frag)
            self.assertIn("Następne szukanie: 2.12.2026, 21:00", frag)
            self.assertIn('data-podmien="ust-limit-pobierania"', frag)
            self.assertIn("Pobieranie ofert potrwa najwyżej 11 godz. 30 min.", frag)
            self.assertIn('data-podmien="headerStatusPill"', frag)


class TestPanelHarmonogram(Podstawa):
    def _stan_db(self) -> Path:
        return Path(self.kon["sciezki.stan_db"]).expanduser()

    def test_stary_klucz_co_minut_przechodzi_na_nowy_zapis_bez_utraty_wartosci(self):
        sciezka = self.plik("automat.toml")
        tekst = sciezka.read_text(encoding="utf-8")
        sekcja_start = tekst.index("[harmonogram]")
        sciezka.write_text(tekst[:sekcja_start] + "[harmonogram]\nco_minut = 90\n", encoding="utf-8")

        pola = self.formularz("harmonogram")
        self.assertEqual(pola["harmonogram.tryb"], ["co"])
        self.assertEqual(pola["harmonogram.co"], ["90"])
        self.assertEqual(pola["harmonogram.jednostka"], ["minut"])

        pola["harmonogram.tryb"] = ["godziny"]
        pola["harmonogram.godziny"] = ["12:00"]
        kod, tresc, _ = self.post("ustawienia/harmonogram", pola)
        self.assertEqual(kod, 303, tresc[:400])

        dane = tomllib.loads(sciezka.read_text(encoding="utf-8"))["harmonogram"]
        self.assertNotIn("co_minut", dane)
        self.assertEqual(dane["tryb"], "godziny")
        self.assertEqual(dane["co"], 90)
        self.assertEqual(dane["jednostka"], "minut")
        self.assertEqual(dane["godziny"], ["12:00"])

    def test_walidacja_zakresow_i_formatu_godzin(self):
        przypadki = (
            {"harmonogram.tryb": ["co"], "harmonogram.co": ["10"], "harmonogram.jednostka": ["minut"]},
            {"harmonogram.tryb": ["co"], "harmonogram.co": ["25"], "harmonogram.jednostka": ["godzin"]},
            {"harmonogram.tryb": ["godziny"], "harmonogram.godziny": [""]},
            {"harmonogram.tryb": ["godziny"], "harmonogram.godziny": ["25:99"]},
            {"harmonogram.tryb": ["godziny"], "harmonogram.godziny": ["12:00, 12:00"]},
        )
        for zm in przypadki:
            with self.subTest(zm=zm):
                pola = self.formularz("harmonogram")
                pola.update(zm)
                kod, _, _ = self.post("ustawienia/harmonogram", pola)
                self.assertEqual(kod, 400)


if __name__ == "__main__":
    unittest.main()
