"""Sekcja „Konta portali” na ekranie ustawień przez prawdziwy serwer HTTP: trzy stany, przyciski, przekierowanie, znacznik „gotowe”, brak pliku wysyłki."""

import os
import re
import shutil
from unittest import mock

import pomoc_ustawienia as pu
import test_strona_ustawienia as tsu

from automat import sesje_portali as sesje
from automat import strona
from automat import strona_konta_portali as skp
from automat import ustawienia_schemat as us

WYSYLKA = """serwer = "http://127.0.0.1:8898/tokenprobny"
[sciezki]
wyniki = "{d}/wyniki"
kandydat = "{d}/kandydat.toml"
systemy = "{d}/systemy.toml"
stan = "{d}/stan-wysylki"
[przegladarka]
rodzaj = "{rodzaj}"
program = "chrome"
profil = "{d}/profil"
"""


class Podstawa(tsu.Podstawa):
    rodzaj = "chrome"
    z_plikiem = True

    def setUp(self):
        super().setUp()
        self.stan = self.dir / "stan-wysylki"
        self.plik = self.dir / "wysylka-mac.toml"  # miejsce, w którym szuka go też formularz tej zakładki (obok automat.toml)
        if not self.z_plikiem:
            self.plik.unlink()  # kopia wzorów ma własny wysylka-mac.toml
        else:
            self.plik.write_text(
                WYSYLKA.format(d=self.dir, rodzaj=self.rodzaj), encoding="utf-8"
            )
            shutil.copy(pu.WZORY / "modele.toml", self.dir / "modele.toml")
        self.znacznik = strona.znacznik(pu.TOKEN)

    def konta(self):
        kod, html, _ = self.get("ustawienia/konta")
        self.assertEqual(kod, 200)
        return html

    def klik(self, akcja, system="pracuj", znacznik=None):
        return self.post(
            "ustawienia/konta",
            {"znacznik": znacznik or self.znacznik, "system": system, "portal": akcja},
        )

    def wiersz(self, html, system):
        """Znaczniki jednej karty portalu (od atrybutu data-portal do końca jej przycisków)."""
        for czesc in html.split('class="card ust-card ust-konto-card"'):
            if f'data-portal="{system}"' in czesc:
                return czesc.split("</section>")[0]
        self.fail(f"brak karty {system}")

    def tekst(self, html, system):
        return " ".join(re.sub(r"<[^>]+>", " ", self.wiersz(html, system)).split())


class TestSekcja(Podstawa):
    def test_systemy_z_adresem_logowania_maja_wiersz_a_bez_adresu_nie(self):
        html = self.konta()
        self.assertIn("Konta portali", html)
        self.assertIn('data-portal="pracuj"', html)
        self.assertIn('data-portal="linkedin"', html)
        self.assertNotIn(
            'data-portal="ashby"', html
        )  # we wzorze ashby nie ma adresu logowania

    def test_nie_sprawdzono_z_dwoma_przyciskami(self):
        w = self.tekst(self.konta(), "pracuj")
        self.assertIn("Nie sprawdzono", w)
        self.assertIn("Zaloguj się", w)
        self.assertIn("Sprawdź logowanie", w)
        self.assertNotIn("Gotowe", w)

    def test_zalogowane_i_niezalogowane_zwyklymi_slowami(self):
        sesje.zapisz(self.stan, "pracuj", sesje.ZALOGOWANE)
        sesje.zapisz(self.stan, "linkedin", sesje.NIEZALOGOWANE, "sesja linkedin wygasła: uruchom python3 -m x")
        html = self.konta()
        self.assertRegex(self.tekst(html, "pracuj"), r"Zalogowane, sprawdzone \d{1,2}\.\d{1,2}\.\d{4} \d\d:\d\d")
        w = self.tekst(html, "linkedin")
        self.assertIn("Niezalogowane: sesja linkedin wygasła", w)
        self.assertNotIn("python3", w)  # polecenie z terminala nie jest instrukcją dla panelu

    def test_trwa_logowanie_ma_tylko_przycisk_gotowe(self):
        sesje.zapisz(self.stan, "pracuj", sesje.LOGOWANIE_TRWA)
        w = self.tekst(self.konta(), "pracuj")
        self.assertIn("Trwa logowanie: zaloguj się w oknie Chrome, potem kliknij Gotowe", w)
        self.assertIn('value="gotowe"', self.wiersz(self.konta(), "pracuj"))
        self.assertNotIn('value="zaloguj"', self.wiersz(self.konta(), "pracuj"))
        self.assertIn('value="zaloguj"', self.wiersz(self.konta(), "linkedin"))  # inny system dalej ma „Zaloguj się”

    def test_nie_dokonczono_logowania(self):
        sesje.zapisz(self.stan, "pracuj", sesje.NIE_DOKONCZONO, "nie kliknięto „Gotowe” w ciągu 15 min")
        self.assertIn("Nie dokończono logowania: nie kliknięto", self.tekst(self.konta(), "pracuj"))


class TestBladSprawdzenia(Podstawa):
    def test_blad_pokazany_obok_poprzedniego_stanu(self):
        sesje.zapisz(self.stan, "pracuj", sesje.ZALOGOWANE)
        sesje.zapisz_blad(self.stan, "pracuj", "za mało wolnej pamięci na Chrome")
        w = self.tekst(self.konta(), "pracuj")
        self.assertIn("Zalogowane, sprawdzone", w)
        self.assertIn("Nie udało się sprawdzić: Za mało wolnej pamięci, żeby uruchomić przeglądarkę.", w)
        self.assertNotIn("Niezalogowane", w)

    def test_blad_bez_poprzedniego_stanu_to_nie_sprawdzono_z_bledem(self):
        sesje.zapisz_blad(self.stan, "pracuj", "brak sieci")
        w = self.tekst(self.konta(), "pracuj")
        self.assertIn("Nie sprawdzono", w)
        self.assertIn("Nie udało się sprawdzić: Brak połączenia z siecią.", w)


class TestJednaDrogaDoPlikuWysylki(Podstawa):
    """Sekcja i formularz tej samej zakładki czytają ten sam wysylka-mac.toml."""

    def test_plik_obok_automat_toml(self):
        self.assertEqual(us.sciezki_plikow(self.kon)["W"], skp.sciezka_wysylki(self.kon))
        self.assertEqual(skp.sciezka_wysylki(self.kon), self.plik)

    def test_zmienna_srodowiska_wygrywa_w_obu_miejscach(self):
        inny = self.dir / "inny" / "ustawienia-wysylki.toml"
        inny.parent.mkdir()
        inny.write_text(WYSYLKA.format(d=self.dir, rodzaj="chrome"), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CV_MATCH_MAC_CONFIG": str(inny)}):
            self.assertEqual(us.sciezki_plikow(self.kon)["W"], skp.sciezka_wysylki(self.kon))
            self.assertEqual(skp.sciezka_wysylki(self.kon), inny)

    def test_post_uruchamia_proces_z_plikiem_ze_zmiennej_a_nie_z_pliku_obok(self):
        inny = self.dir / "inny.toml"
        inny.write_text(WYSYLKA.format(d=self.dir, rodzaj="chrome"), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CV_MATCH_MAC_CONFIG": str(inny)}), mock.patch.object(sesje, "uruchom_w_tle") as u:
            self.assertEqual(self.klik("zaloguj")[0], 303)
        self.assertEqual(str(u.call_args.args[1]), str(inny))


class TestBrakPliku(Podstawa):
    z_plikiem = False

    def test_zdanie_zamiast_przyciskow(self):
        html = self.konta()
        self.assertIn("Logowanie do portali będzie dostępne po skonfigurowaniu wysyłki z Chrome", html)
        self.assertNotIn("config/przyklad", html)
        self.assertNotIn("Zaloguj się</button>", html)
        self.assertNotIn('name="portal"', html)

    def test_post_bez_pliku_nic_nie_uruchamia(self):
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, _ = self.klik("zaloguj")
        self.assertEqual(kod, 409)
        u.assert_not_called()


class TestZlyPlik(Podstawa):
    def test_plik_z_bledem_to_zdanie_bez_nazw_plikow(self):
        self.plik.write_text("to nie jest toml [[[", encoding="utf-8")
        html = self.konta()
        self.assertIn("Logowanie do portali wymaga poprawnych ustawień wysyłki", html)
        self.assertNotIn('name="portal"', html)


class TestInnaPrzegladarka(Podstawa):
    rodzaj = "safari"

    def test_safari_to_zdanie_o_chrome(self):
        html = self.konta()
        self.assertIn("działa tylko z Chrome", html)
        self.assertNotIn('name="portal"', html)


class TestPrzyciski(Podstawa):
    def test_zaloguj_sie_uruchamia_start_w_tle_i_przekierowuje(self):
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, naglowki = self.klik("zaloguj", "pracuj")
        self.assertEqual(kod, 303)
        self.assertEqual(naglowki["Location"], f"/{pu.TOKEN}/ustawienia/konta")
        args = u.call_args.args
        self.assertEqual(
            (str(args[1]), args[2], args[3], str(args[4])),
            (str(self.plik), "pracuj", "start", str(self.stan)),
        )

    def test_sprawdz_logowanie_uruchamia_tryb_sprawdz(self):
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, _ = self.klik("sprawdz", "linkedin")
        self.assertEqual(kod, 303)
        self.assertEqual(u.call_args.args[2:4], ("linkedin", "sprawdz"))

    def test_gotowe_tworzy_znacznik_gdy_logowanie_trwa(self):
        sesje.zapisz(self.stan, "pracuj", sesje.LOGOWANIE_TRWA)
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, naglowki = self.klik("gotowe", "pracuj")
        self.assertEqual(kod, 303)
        self.assertTrue(sesje.znacznik(self.stan, "pracuj").exists())
        self.assertFalse(sesje.znacznik(self.stan, "linkedin").exists())
        u.assert_not_called()
        self.assertEqual(naglowki["Location"], f"/{pu.TOKEN}/ustawienia/konta")

    def test_gotowe_bez_trwajacego_logowania_to_409_bez_znacznika(self):
        kod, _, _ = self.klik("gotowe", "pracuj")
        self.assertEqual(kod, 409)
        self.assertFalse(sesje.znacznik(self.stan, "pracuj").exists())

    def test_zaloguj_przy_trwajacym_logowaniu_nie_dubluje_procesu(self):
        sesje.zapisz(self.stan, "pracuj", sesje.LOGOWANIE_TRWA)
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, _ = self.klik("zaloguj", "pracuj")
        self.assertEqual(kod, 303)
        u.assert_not_called()

    def test_zly_znacznik_formularza_403_i_nic_sie_nie_dzieje(self):
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, _ = self.klik("zaloguj", znacznik="zly")
        self.assertEqual(kod, 403)
        u.assert_not_called()

    def test_zly_system_albo_akcja_to_400(self):
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            self.assertEqual(
                self.klik("zaloguj", "ashby")[0], 400
            )  # system bez adresu logowania
            self.assertEqual(self.klik("zaloguj", "../etc")[0], 400)
            self.assertEqual(self.klik("usun", "pracuj")[0], 400)
        u.assert_not_called()

    def test_blad_uruchomienia_procesu_to_500_z_komunikatem(self):
        with mock.patch.object(sesje, "uruchom_w_tle", side_effect=OSError("brak")):
            kod, tresc, _ = self.klik("zaloguj", "pracuj")
        self.assertEqual(kod, 500)
        self.assertIn("Nie udało się uruchomić logowania", tresc)

    def test_blad_uruchomienia_sprawdzania_zatrzymuje_postep(self):
        with mock.patch.object(sesje, "uruchom_w_tle", side_effect=OSError("błąd programu")):
            kod, tresc, _ = self.klik("sprawdz", "pracuj")
        self.assertEqual(kod, 500)
        self.assertIn("Nie udało się rozpocząć sprawdzania logowania", tresc)
        self.assertNotIn("OSError", tresc)
        self.assertNotIn("Sprawdzam logowanie", self.tekst(self.konta(), "pracuj"))


class TestNaSucho(Podstawa):
    tylko_odczyt = True

    def test_tryb_na_sucho_odmawia_zapisu(self):
        with mock.patch.object(sesje, "uruchom_w_tle") as u:
            kod, _, _ = self.klik("zaloguj")
        self.assertEqual(kod, 403)
        u.assert_not_called()
