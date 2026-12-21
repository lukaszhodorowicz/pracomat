"""Faza 5: kliknięcie i polecenie `napisz` pytają regułę dubli (odmowa 409, wpis `dubel-odmowa`, akcja `aktualizuj`)."""

import datetime
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from pomoc_serwer import AtrapaMagazynu, Podstawa
from test_dubel import bliznik, teczka

from automat import serwer_strony as sv
from automat import stan as st
from automat import strona, uruchom_potok, wybor

DZIS = datetime.date(2026, 11, 10)
FIRMA, TYTUL = "Alfa Studio", "Marketing Lead"


class Baza(Podstawa):
    """Oferta 625/1 i 625/2 z ostatniego biegu; bliźniak zakłada się w tabeli 624."""

    def setUp(self):
        super().setUp()
        wspolne = {"firma": FIRMA, "tytul": TYTUL, "job_id": ""}  # oferty ostatniego biegu o firmie i tytule bliźniaka
        o = [pomoc.oferta(id=1, url="https://x.test/1", **wspolne), pomoc.oferta(id=2, url="https://x.test/2", ocena="50%", **wspolne)]
        self.stan.zapisz_bieg(wybor.wybierz(o, [], [], self.kon, None, pomoc.DZIS, 0))
        for wiersz in (1, 2):
            self.stan.db.execute(
                "UPDATE aplikacje SET firma=?, tytul=? WHERE tab=625 AND wiersz=?",
                (FIRMA, TYTUL, wiersz),
            )
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.wyniki = Path(t.name)
        self.kon.dane["sciezki"]["wyniki"] = str(self.wyniki)
        zegar = mock.patch("automat.dubel.dzis", return_value=DZIS)
        zegar.start()
        self.addCleanup(zegar.stop)

    def bliznik(self, do, data="2026-11-07"):
        bliznik(
            self.stan,
            624,
            63,
            do,
            data=data,
            url="https://pracuj.example.test/a",
            firma=FIRMA,
            tytul=TYTUL,
        )

    def klik_oferty(self, mag, akcja, **pola):
        """Kliknięcie dla oferty 625/1 o firmie i tytule bliźniaka (zapis w stan.db, jak po biegu)."""
        self.stan.przejdz(
            625,
            1,
            st.NOWA,
            "automat",
            "",
            {"firma": FIRMA, "tytul": TYTUL, "url": "https://x.test/1"},
        )
        return self.klik(mag, akcja=akcja, **pola)

    def odmowy(self):
        return self.stan.db.execute(
            "SELECT * FROM decyzje WHERE akcja='dubel-odmowa'"
        ).fetchall()


class TestKlikOdmowy(Baza):
    def test_napisz_przy_swiezym_cv_to_409_i_wpis_w_dzienniku(self):
        self.bliznik(st.CV_GOTOWE)
        kod, tekst = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual(kod, 409)
        self.assertIn("CV do tej oferty: 7.11.2026.", tekst)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)
        wpisy = self.odmowy()
        self.assertEqual(len(wpisy), 1)
        self.assertEqual(
            (wpisy[0]["tab"], wpisy[0]["wiersz"], wpisy[0]["zrodlo"]),
            (625, 1, "wlasciciel:strona"),
        )
        self.assertIn(
            "duplikat: CV już napisane (2026-11-07, oferta 624/63", wpisy[0]["powod"]
        )

    def test_mimo_przy_swiezym_cv_to_409(self):
        self.bliznik(st.CV_GOTOWE)
        self.stan.przejdz(
            625, 2, st.NOWA, "automat", "", {"firma": FIRMA, "tytul": TYTUL}
        )
        self.stan.przejdz(625, 2, st.POMINIETA, "automat", "duplikat: coś")
        kod, _ = self.klik(AtrapaMagazynu(), akcja="mimo", wiersz="2")
        self.assertEqual(kod, 409)
        self.assertEqual(self.stan.stan_wiersza(625, 2), st.POMINIETA)

    def test_napisz_przy_cv_do_aktualizacji_odsyla_do_przycisku(self):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        kod, tekst = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual(kod, 409)
        self.assertIn("ponad 30 dni temu", tekst)
        self.assertIn("Zaktualizuj CV", tekst)

    def test_napisz_gdy_bliznik_w_toku_albo_wyslany(self):
        for stan_b, fragment in (
            (st.CV_W_TOKU, "jest już w przygotowaniu"),
            (st.WYSLANA, "już poszło"),
        ):
            with self.subTest(stan=stan_b):
                self.setUp()
                self.bliznik(stan_b)
                kod, tekst = self.klik_oferty(AtrapaMagazynu(), "napisz")
                self.assertEqual(kod, 409)
                self.assertIn(fragment, tekst)

    def test_aktualizuj_przy_swiezym_cv_przechodzi(self):
        self.bliznik(st.CV_GOTOWE)
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "aktualizuj")
        self.assertEqual(kod, 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(self.odmowy(), [])

    def test_aktualizuj_bez_bliznika_to_409(self):
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "aktualizuj")
        self.assertEqual(kod, 409)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_aktualizuj_przy_podobnym_to_409(self):
        self.bliznik(st.CV_GOTOWE)
        self.stan.db.execute(
            "UPDATE aplikacje SET url='', tytul='Marketing Lead Senior' WHERE tab=624"
        )
        self.assertEqual(self.klik_oferty(AtrapaMagazynu(), "aktualizuj")[0], 409)


class TestKlikPrzechodzi(Baza):
    def test_aktualizuj_przy_cv_do_aktualizacji_ustawia_wybrana_z_powodem(self):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        mag = AtrapaMagazynu()
        kod, _ = self.klik_oferty(mag, "aktualizuj")
        self.assertEqual(kod, 303)
        a = self.stan.aplikacja(625, 1)
        self.assertEqual(a["stan"], st.WYBRANA)
        self.assertEqual(a["zrodlo"], "wlasciciel:strona")
        self.assertEqual(
            a["powod"], "aktualizacja CV (poprzednie: 2026-10-01, oferta 624/63)"
        )
        self.assertEqual(mag.zapisy, [])
        self.assertEqual(
            self.stan.stan_wiersza(624, 63), st.CV_GOTOWE
        )  # stary wiersz nietknięty
        self.assertEqual(self.odmowy(), [])

    def test_napisz_bez_bliznika_jak_dzis(self):
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual(kod, 303)
        self.assertEqual(self.stan.aplikacja(625, 1)["powod"], "napisz CV")

    def test_napisz_i_mimo_przy_podobnym_przechodza(self):
        self.bliznik(st.CV_GOTOWE)
        self.stan.db.execute("UPDATE aplikacje SET url='' WHERE tab=624")
        self.stan.db.execute(
            "UPDATE aplikacje SET tytul='Marketing Lead Senior' WHERE tab=624"
        )
        self.assertEqual(self.klik_oferty(AtrapaMagazynu(), "napisz")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)

    def test_odrzuc_przy_blizniaku_bez_zmian(self):
        self.bliznik(st.CV_GOTOWE)
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.ODRZUCONA)

    def test_klik_z_magazynem_none_nie_wywraca_sie(self):
        self.assertEqual(self.klik_oferty(None, "napisz")[0], 303)
        self.bliznik(st.CV_GOTOWE)
        self.assertEqual(self.klik(None, akcja="napisz", wiersz="2")[0], 409)


class TestPonowieniePoAktualizacji(Baza):
    """Wiersz, który po „Zaktualizuj CV” zatrzymał się w CZEKA albo ZATRZYMANA, da się ponowić („napisz jeszcze raz”)."""

    class Magazyn:
        def wiersz(self, tab, wiersz):
            return {"status": "", "firma": FIRMA, "tytul": TYTUL, "url": "https://x.test/1"}

    class Arg:
        oferta_cel, na_sucho, zrodlo = "625/1", False, "wlasciciel:CLI"

    def aktualizacja_do(self, *stany):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        self.assertEqual(self.klik_oferty(AtrapaMagazynu(), "aktualizuj")[0], 303)
        for s_ in stany:
            self.stan.przejdz(625, 1, s_, "potok", "teczka: nowa")

    def test_napisz_po_aktualizuj_i_czeka(self):
        self.aktualizacja_do(st.ZWIAD, st.CV_W_TOKU, st.CZEKA)
        kod, _ = self.klik(AtrapaMagazynu(), akcja="napisz")
        self.assertEqual(kod, 303)
        a = self.stan.aplikacja(625, 1)
        self.assertEqual(a["stan"], st.WYBRANA)
        self.assertEqual(a["powod"], "aktualizacja CV (poprzednie: 2026-10-01, oferta 624/63)")  # ciąg aktualizacji trwa

    def test_napisz_po_aktualizuj_i_zatrzymanej(self):
        self.aktualizacja_do(st.ZATRZYMANA)
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="napisz")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)

    def test_kolejne_ponowienie_tez_przechodzi(self):
        self.aktualizacja_do(st.ZATRZYMANA)
        self.klik(AtrapaMagazynu(), akcja="napisz")
        self.stan.przejdz(625, 1, st.ZATRZYMANA, "potok", "znów stop")
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="napisz")[0], 303)

    def test_polecenie_napisz_po_aktualizuj_i_czeka(self):
        self.aktualizacja_do(st.ZWIAD, st.CV_W_TOKU, st.CZEKA)
        self.assertEqual(uruchom_potok.napisz(self.Arg, self.kon, self.Magazyn(), self.stan), 0)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)

    def test_wiersz_nie_z_aktualizacji_nadal_odmowa(self):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        self.stan.przejdz(625, 1, st.NOWA, "automat", "", {"firma": FIRMA, "tytul": TYTUL, "url": "https://x.test/1"})
        self.stan.przejdz(625, 1, st.WYBRANA, "wlasciciel:strona", "napisz CV")
        self.stan.przejdz(625, 1, st.ZATRZYMANA, "potok", "stop")
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="napisz")[0], 409)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.ZATRZYMANA)

    def test_aktualizacja_zlecona_przez_automat_nie_przepuszcza(self):
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        self.stan.przejdz(625, 1, st.NOWA, "automat", "", {"firma": FIRMA, "tytul": TYTUL, "url": "https://x.test/1"})
        self.stan.przejdz(625, 1, st.WYBRANA, "automat", "aktualizacja CV (poprzednie: 2026-10-01, oferta 624/63)")
        self.stan.przejdz(625, 1, st.ZATRZYMANA, "potok", "stop")
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="napisz")[0], 409)

    def test_stan_inny_niz_czeka_i_zatrzymana_nie_przepuszcza(self):
        self.aktualizacja_do()  # zostaje WYBRANA po aktualizuj
        self.stan.przejdz(625, 1, st.ZWIAD, "potok", "start")
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="napisz")[0], 409)  # w potoku: „poczekaj” albo odmowa

    def test_swieze_cv_bliznika_mozna_ponowic_w_ciagu_aktualizacji(self):
        self.aktualizacja_do(st.ZATRZYMANA)
        self.stan.db.execute("UPDATE decyzje SET czas='2026-11-09T10:00:00+01:00' WHERE tab=624 AND akcja='przejscie' AND do_stanu='CV_GOTOWE'")
        self.stan.db.commit()
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="napisz")[0], 303)


class TestPoleceniaNapisz(Baza):
    class Magazyn:
        def wiersz(self, tab, wiersz):
            return {
                "status": "",
                "firma": FIRMA,
                "tytul": TYTUL,
                "url": "https://x.test/9",
            }

    class Arg:
        oferta_cel, na_sucho, zrodlo = "625/9", False, "wlasciciel:CLI"

    def test_przy_trafieniu_kod_1_i_wpis_w_dzienniku(self):
        self.bliznik(st.CV_GOTOWE)
        self.assertEqual(
            uruchom_potok.napisz(self.Arg, self.kon, self.Magazyn(), self.stan), 1
        )
        self.assertEqual(self.stan.stan_wiersza(625, 9), st.NOWA)
        self.assertEqual(len(self.odmowy()), 1)

    def test_przy_cv_do_aktualizacji_tez_kod_1(self):  # aktualizacja wyłącznie z panelu
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        self.assertEqual(
            uruchom_potok.napisz(self.Arg, self.kon, self.Magazyn(), self.stan), 1
        )

    def test_bez_bliznika_jak_dzis(self):
        self.assertEqual(
            uruchom_potok.napisz(self.Arg, self.kon, self.Magazyn(), self.stan), 0
        )
        self.assertEqual(self.stan.stan_wiersza(625, 9), st.WYBRANA)


class TestNowaAkcjaWPanelu(Baza):
    def test_nieznana_akcja_nadal_400(self):
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="wymysl")[0], 400)

    def test_znacznik_nadal_wymagany(self):
        pola = {"znacznik": "zly", "akcja": "aktualizuj", "tab": "625", "wiersz": "1"}
        self.assertEqual(sv.obsluz_klik(self.kon, None, self.stan, pola, DZIS)[0], 403)
        self.assertTrue(strona.znacznik(self.kon["strona.token"]))


if __name__ == "__main__":
    unittest.main()
