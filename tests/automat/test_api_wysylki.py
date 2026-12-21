"""Serwer w fazie 3: zadania w stan.db, kliknięcia wysyłki na stronie, API dla Maca (token, przejęcie, wynik, Baserow)."""

import json
import unittest

import pomoc
from automat import api_wysylki as aw
from automat import stan as st
from automat.konfiguracja import System
from automat.magazyn import ZRODLO_WYSYLKA, OdmowaZapisu, sprawdz_zapis
from automat.stan_wysylki import Konflikt, Wysylki
from pomoc_serwer import AtrapaMagazynu

TOKEN = "token-api-testowy-123456789"
NAGLOWKI = {"Authorization": f"Bearer {TOKEN}"}


def przygotuj(poziom=2, stan_koncowy=st.CV_GOTOWE, **wysylka):
    kon = pomoc.kon(poziom, wysylka={"api_token": TOKEN, "milczenie_min": 45, **wysylka})
    s = st.Stan(":memory:", poziom)
    for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, stan_koncowy):
        s.przejdz(
            625,
            7,
            do,
            "automat",
            "",
            {"firma": "Alfa", "tytul": "Rola", "url": "https://x.test/7"},
        )
    return kon, s


def api(kon, s, metoda, sciezka, dane=None, mag=None, naglowki=NAGLOWKI):
    cialo = json.dumps(dane or {}).encode()
    return aw.obsluz_api(
        kon, mag or AtrapaMagazynu(), s, metoda, sciezka, naglowki, cialo
    )


class TestZadania(unittest.TestCase):
    def setUp(self):
        self.kon, self.s = przygotuj()
        self.w = Wysylki(self.s)

    def test_zlecenie_przejecie_i_drugie_przejecie(self):
        i = self.w.zlec(625, 7, "proba", "ashby", "wlasciciel:strona", "test")
        self.assertEqual(self.s.stan_wiersza(625, 7), st.DO_WYSYLKI)
        self.w.przyjmij(i, "mac")
        self.assertEqual(self.s.stan_wiersza(625, 7), st.W_WYSYLCE)
        with self.assertRaises(Konflikt):
            self.w.przyjmij(i, "mac2")

    def test_po_klikam_proba_staje_sie_niepotwierdzona(self):
        i = self.w.zlec(625, 7, "wyslij", "ashby", "wlasciciel:strona", "test")
        self.w.przyjmij(i, "mac")
        self.w.klikam(i)
        self.assertEqual(
            self.w.zakoncz(i, st.ZATRZYMANA, "błąd", {}, "agent:mac"),
            st.WYSLANA_NIEPOTW,
        )

    def test_dwie_nieudane_cofaja_zaliczenie(self):
        self.w.zalicz("ashby", "wlasciciel:strona")
        for _ in range(2):
            i = self.w.zlec(625, 7, "wyslij", "ashby", "wlasciciel:strona", "t")
            self.w.przyjmij(i, "mac")
            self.w.zakoncz(i, st.ZATRZYMANA, "captcha", {}, "agent:mac")
        self.assertFalse(self.w.zaliczony("ashby", True))

    def test_nie_poszlo_po_klikam_daje_niepotwierdzona(self):
        i = self.w.zlec(625, 7, "wyslij", "ashby", "wlasciciel:strona", "t")
        self.w.przyjmij(i, "mac")
        self.w.klikam(i)
        self.assertEqual(self.w.zamknij_recznie(i, st.ZATRZYMANA, "wlasciciel:strona"), st.WYSLANA_NIEPOTW)
        self.assertEqual(aw.obsluz_klik(self.kon, AtrapaMagazynu(), self.s, "wyslij", 625, 7, {})[0], 409)

    def test_drugie_otwarte_zadanie_tej_oferty_odmowa(self):
        self.w.zlec(625, 7, "proba", "", "wlasciciel:strona", "t")
        with self.assertRaises(Konflikt):
            self.w.zlec(625, 7, "proba", "", "wlasciciel:strona", "t")


class TestKlik(unittest.TestCase):
    def test_proba_dziala_od_poziomu_1_a_wyslij_od_2(self):
        kon, s = przygotuj(poziom=1)
        self.assertEqual(
            aw.obsluz_klik(kon, AtrapaMagazynu(), s, "wyslij", 625, 7, {})[0], 403
        )
        self.assertEqual(
            aw.obsluz_klik(kon, AtrapaMagazynu(), s, "proba", 625, 7, {})[0], 303
        )
        self.assertEqual(Wysylki(s).ostatnie(625, 7)["tryb"], "proba")

    def test_poziom_1_z_panelu_przyjmuje_wyslij_i_reczna(self):
        for akcja in ("wyslij", "reczna"):
            kon, s = przygotuj(poziom=1, z_panelu=True)
            kod = aw.obsluz_klik(kon, AtrapaMagazynu(), s, akcja, 625, 7, {})[0]
            self.assertEqual(kod, 303, akcja)
            self.assertEqual(s.stan_wiersza(625, 7), st.DO_WYSYLKI)
            self.assertIn(Wysylki(s).ostatnie(625, 7)["tryb"], ("wyslij", "reczna"))

    def test_poziom_1_z_panelu_false_odrzuca_wyslij_i_reczna(self):
        for akcja in ("wyslij", "reczna"):
            kon, s = przygotuj(poziom=1, z_panelu=False)
            self.assertEqual(aw.obsluz_klik(kon, AtrapaMagazynu(), s, akcja, 625, 7, {})[0], 403, akcja)
            self.assertIsNone(Wysylki(s).ostatnie(625, 7))

    def test_poziom_2_bez_klucza_wysyla_jak_dotad(self):
        kon, s = przygotuj(poziom=2)
        self.assertFalse(kon.z_panelu)
        self.assertEqual(aw.obsluz_klik(kon, AtrapaMagazynu(), s, "wyslij", 625, 7, {})[0], 303)
        self.assertIsNotNone(Wysylki(s).ostatnie(625, 7))

    def test_wyslij_w_systemie_niezaliczonym_to_tryb_reczny(self):
        kon, s = przygotuj()
        system = System("ashby", ("jobs.ashbyhq.com",))
        self.assertEqual(aw.tryb_dla(kon, Wysylki(s), system, "wyslij"), "reczna")
        Wysylki(s).zalicz("ashby", "wlasciciel:strona")
        self.assertEqual(aw.tryb_dla(kon, Wysylki(s), system, "wyslij"), "wyslij")
        self.assertEqual(
            aw.tryb_dla(
                kon, Wysylki(s), System("linkedin", tryb_wysylki="reczna"), "wyslij"
            ),
            "reczna",
        )
        self.assertEqual(aw.tryb_dla(kon, Wysylki(s), None, "wyslij"), "reczna")

    def test_cofnij_zadanie_nieprzejete(self):
        kon, s = przygotuj()
        aw.obsluz_klik(kon, AtrapaMagazynu(), s, "proba", 625, 7, {})
        self.assertEqual(
            aw.obsluz_klik(kon, AtrapaMagazynu(), s, "cofnij", 625, 7, {})[0], 303
        )
        self.assertEqual(s.stan_wiersza(625, 7), st.CV_GOTOWE)
        self.assertEqual(Wysylki(s).otwarte_oferty(625, 7), [])

    def test_zatrzymana_w_potoku_bez_wysylki(self):
        kon, s = przygotuj(stan_koncowy=st.ZATRZYMANA)
        self.assertEqual(
            aw.obsluz_klik(kon, AtrapaMagazynu(), s, "proba", 625, 7, {})[0], 409
        )


class TestApi(unittest.TestCase):
    def setUp(self):
        self.kon, self.s = przygotuj()
        self.i = Wysylki(self.s).zlec(625, 7, "proba", "ashby", "wlasciciel:strona", "t")

    def test_bez_tokenu_i_ze_zlym_tokenem(self):
        self.assertEqual(api(self.kon, self.s, "GET", "wysylki", naglowki={})[0], 403)
        kon = pomoc.kon(2)
        self.assertEqual(api(kon, self.s, "GET", "wysylki")[0], 404)

    def test_lista_przejecie_wynik_proby_bez_baserow(self):
        kod, d = api(self.kon, self.s, "GET", "wysylki")
        self.assertEqual(
            (kod, d["zadania"][0]["id"], d["zadania"][0]["firma"]),
            (200, self.i, "Alfa"),
        )
        self.assertEqual(
            api(self.kon, self.s, "POST", "przyjmij", {"id": self.i})[0], 200
        )
        self.assertEqual(
            api(self.kon, self.s, "POST", "przyjmij", {"id": self.i})[0], 409
        )
        mag = AtrapaMagazynu()
        kod, d = api(
            self.kon,
            self.s,
            "POST",
            "wynik",
            {"id": self.i, "stan": st.PROBA, "dowod": {"pola": []}},
            mag,
        )
        self.assertEqual((kod, d["stan"], mag.zapisy), (200, st.PROBA, []))
        self.assertEqual(self.s.stan_wiersza(625, 7), st.PROBA)

    def test_pelny_powod_alarmu_trafia_do_zadania_wysylki(self):
        api(self.kon, self.s, "POST", "przyjmij", {"id": self.i})
        api(self.kon, self.s, "POST", "klikam", {"id": self.i})
        link = "https://example.com/" + "dlugi-adres-" * 50 + "koniec"
        kod, _ = api(self.kon, self.s, "POST", "wynik", {
            "id": self.i, "stan": st.WYSLANA, "powod": link,
        })
        self.assertEqual(kod, 200)
        self.assertTrue(Wysylki(self.s).zadanie(self.i)["powod"].endswith(link))

    def test_wynik_wyslana_zapisuje_baserow_przez_bramke(self):
        api(self.kon, self.s, "POST", "przyjmij", {"id": self.i})
        mag = AtrapaMagazynu()
        api(
            self.kon,
            self.s,
            "POST",
            "wynik",
            {"id": self.i, "stan": st.WYSLANA, "dowod": {}},
            mag,
        )
        self.assertEqual(len(mag.zapisy), 1)
        status, zrodlo = mag.zapisy[0][2], mag.zapisy[0][3]
        self.assertEqual(zrodlo, ZRODLO_WYSYLKA)
        sprawdz_zapis(status, zrodlo, [])  # bramka przepuszcza
        self.assertIn("automat", status)

    def test_potwierdzenie_niepotwierdzonej_zapisuje_baserow(self):
        api(self.kon, self.s, "POST", "przyjmij", {"id": self.i})
        api(
            self.kon,
            self.s,
            "POST",
            "wynik",
            {"id": self.i, "stan": st.WYSLANA_NIEPOTW, "dowod": {}},
        )
        self.assertEqual(
            len(api(self.kon, self.s, "GET", "do-potwierdzenia")[1]["wysylki"]), 1
        )
        mag = AtrapaMagazynu()
        kod, _ = api(
            self.kon,
            self.s,
            "POST",
            "potwierdzenie",
            {"tab": 625, "wiersz": 7, "cytat": "Thanks"},
            mag,
        )
        self.assertEqual((kod, len(mag.zapisy)), (200, 1))
        self.assertEqual(
            api(self.kon, self.s, "GET", "do-potwierdzenia")[1]["wysylki"], []
        )


class TestBramkaWyslane(unittest.TestCase):
    def test_wyslane_tylko_ze_zrodla_wysylki_z_dopiskiem(self):
        sprawdz_zapis(
            "WYSŁANE 2026-11-04 (Alfa / ashby, automat, zadanie 1)", ZRODLO_WYSYLKA, []
        )
        for status, zrodlo in (
            ("WYSŁANE 2026-11-04 (Alfa)", ZRODLO_WYSYLKA),
            ("WYSŁANE 2026-11-04 (Alfa, automat)", "wlasciciel:strona"),
            ("WYSŁANE 2026-11-04 (Alfa, automat)", "automat"),
        ):
            with self.assertRaises(OdmowaZapisu, msg=(status, zrodlo)):
                sprawdz_zapis(status, zrodlo, [])


if __name__ == "__main__":
    unittest.main()
