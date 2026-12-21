"""Testy kliknięć na stronie (obsluz_klik): zapis do Baserow i stan.db, odmowy, błędy sieci i wyścigi przejść."""

import json
import unittest
import urllib.error

import pomoc
from automat import serwer_strony as sv
from automat import stan as st
from automat.magazyn import BladMagazynu, Magazyn, OdmowaZapisu
from pomoc_serwer import AtrapaMagazynu, Podstawa


class TestKlikniecia(Podstawa):
    def test_odrzuc_zapisuje_do_baserow_ze_zrodlem_strona_i_do_stanu(self):
        mag = AtrapaMagazynu()
        kod, _ = self.klik(mag, akcja="odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 303)
        self.assertEqual(
            mag.zapisy,
            [
                (
                    625,
                    1,
                    "ODRZUCONE 2026-11-04 (decyzja właściciela: strona, rola wygasła)",
                    "wlasciciel:strona",
                )
            ],
        )
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.ODRZUCONA)
        dz = self.stan.db.execute(
            "SELECT zrodlo, powod FROM decyzje WHERE wiersz=1"
        ).fetchall()
        self.assertEqual(
            (dz[0]["zrodlo"], dz[0]["powod"]), ("wlasciciel:strona", "rola wygasła")
        )

    def test_odrzuc_z_powodem_spoza_listy_nic_nie_zapisuje(self):
        mag = AtrapaMagazynu()
        kod, _ = self.klik(mag, akcja="odrzuc", powod="wymyślony powód")
        self.assertEqual(kod, 400)
        self.assertEqual(mag.zapisy, [])
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_odmowa_magazynu_nie_zmienia_stanu(self):
        kod, _ = self.klik(
            AtrapaMagazynu(OdmowaZapisu("ma już status")),
            akcja="odrzuc",
            powod="rola wygasła",
        )
        self.assertEqual(kod, 409)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_blad_sieci_magazynu_to_502_i_stan_bez_zmian(self):
        kod, _ = self.klik(
            AtrapaMagazynu(BladMagazynu("sieć")), akcja="odrzuc", powod="rola wygasła"
        )
        self.assertEqual(kod, 502)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_napisz_cv_ustawia_wybrana_bez_zapisu_do_baserow(self):
        mag = AtrapaMagazynu()
        self.assertEqual(self.klik(mag, akcja="napisz")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(mag.zapisy, [])
        self.assertEqual(self.stan.aplikacje(st.WYBRANA)[0]["tytul"], "Marketing Lead")

    def test_mimo_to_dla_pominietej_ustawia_wybrana(self):
        mag = AtrapaMagazynu()
        self.assertEqual(self.klik(mag, akcja="mimo", wiersz="2")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 2), st.WYBRANA)
        self.assertEqual(mag.zapisy, [])

    def test_drugi_klik_w_ta_sama_oferte_to_przejscie_zabronione(self):
        mag = AtrapaMagazynu()
        self.klik(mag, akcja="napisz")
        self.assertEqual(self.klik(mag, akcja="napisz")[0], 409)

    def test_zly_znacznik_403_i_zadnych_skutkow(self):
        mag = AtrapaMagazynu()
        kod, _ = sv.obsluz_klik(
            self.kon,
            mag,
            self.stan,
            {"znacznik": "zly", "akcja": "napisz", "tab": "625", "wiersz": "1"},
        )
        self.assertEqual(kod, 403)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_zle_dane_wejsciowe(self):
        mag = AtrapaMagazynu()
        self.assertEqual(self.klik(mag, akcja="napisz", wiersz="abc")[0], 400)
        self.assertEqual(self.klik(mag, akcja="napisz", tab="999")[0], 400)
        self.assertEqual(self.klik(mag, akcja="usun")[0], 400)
        self.assertEqual(self.klik(mag, akcja="napisz", wiersz="777")[0], 404)


class TestBledyMagazynuIStanu(Podstawa):
    """KD3: błędy sieci, zły JSON i wyścig przejść kończą się odpowiedzią HTTP, nie wyjątkiem."""

    def _magazyn(self, wyjatek):
        def odp(metoda, url, dane):
            raise wyjatek

        mag = Magazyn(self.kon, otworz=pomoc.AtrapaHttp(odp))
        przerwy = []
        mag.czekaj = przerwy.append
        return mag

    def test_url_error_z_status_to_502_i_stan_bez_zmian(self):
        mag = self._magazyn(urllib.error.URLError("brak sieci"))
        kod, komunikat = self.klik(mag, akcja="odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 502)
        self.assertIn("magazyn nie odpowiada", komunikat)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_http_error_z_status_to_502(self):
        blad = urllib.error.HTTPError("https://x.test", 503, "niedostępny", {}, None)
        kod, _ = self.klik(self._magazyn(blad), akcja="odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 502)

    def test_zly_json_z_magazynu_to_502(self):
        kod, _ = self.klik(self._magazyn(json.JSONDecodeError("zły", "x", 0)), akcja="odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 502)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)

    def test_atrapa_magazynu_z_urlerror_rowniez_daje_502(self):
        kod, _ = self.klik(AtrapaMagazynu(urllib.error.URLError("x")), akcja="odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 502)

    def test_dwa_przejscia_do_wybrana_pod_rzad_to_409(self):
        mag = AtrapaMagazynu()
        self.assertEqual(self.klik(mag, akcja="napisz")[0], 303)
        self.assertEqual(self.klik(mag, akcja="napisz")[0], 409)

    def test_wyscig_miedzy_sprawdzeniem_a_zapisem_to_409_a_nie_wyjatek(self):
        self.stan.przejdz(625, 1, st.WYBRANA, "inny klik")
        self.stan.mozna = lambda *a: True  # sprawdzenie przeszło, zapis już nie
        kod, komunikat = self.klik(AtrapaMagazynu(), akcja="napisz")
        self.assertEqual(kod, 409)
        self.assertIn("zabronione", komunikat)


if __name__ == "__main__":
    unittest.main()
