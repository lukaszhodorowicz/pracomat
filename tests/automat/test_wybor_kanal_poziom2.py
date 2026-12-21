"""Testy bramki b na poziomie 2: CV dla każdej oferty powyżej progu, kanał tylko jako etykieta (właściciel 08.11)."""

import unittest

from pomoc import ids, oferta, powod_dla, uruchom

from automat import stan as st
from automat import uruchom as ur


class TestKanalPoziom2(unittest.TestCase):
    def test_nieznany_system_brak_adresu_i_logowanie_ida_do_kolejki_z_etykieta(self):
        o = [
            oferta(id=1, kanal_url="https://careers.ey.com/ey/job/x/1425163933/"),
            oferta(id=2, kanal_url=""),
            oferta(id=3, kanal_url="https://sii.pl/x"),
            oferta(id=4, kanal_url="https://jobs.ashbyhq.com/a/1"),
        ]
        w = uruchom(o, poziom=2)
        self.assertEqual(sorted(ids(w["kolejka"])), [1, 2, 3, 4])
        etyk = {x["id"]: x["etykieta"] for x in w["kolejka"]}
        self.assertEqual(etyk[1], "nieznany system")
        self.assertEqual(etyk[2], "wymaga zwiadu")
        self.assertIn("wymaga logowania", etyk[3])

    def test_przypadek_ey_88_procent_trafia_do_kolejki(self):
        o = [
            oferta(
                id=65,
                ocena="88% (mediana z 3, wstępna)",
                kanal_url="https://careers.ey.com/ey/job/x/1/",
            )
        ]
        w = uruchom(o, poziom=2)
        self.assertEqual(ids(w["kolejka"]), [65])
        self.assertEqual(w["pominiete"], [])

    def test_ponizej_dolnego_progu_dalej_odpada(self):
        o = [
            oferta(id=1, ocena="74%", kanal_url="https://careers.ey.com/x"),
            oferta(id=2, ocena="76%", kanal_url="https://careers.ey.com/y"),
        ]
        w = uruchom(o, poziom=2)
        self.assertEqual(ids(w["kolejka"]), [2])
        self.assertIn("poniżej 75%", powod_dla(w, 1))

    def test_prog_ustawiony_w_panelu_jest_respektowany(self):
        o = [oferta(id=1, ocena="80%", kanal_url="https://careers.ey.com/x")]
        w = uruchom(o, poziom=2, progi_kolejki=[90, 85])
        self.assertEqual(w["kolejka"], [])
        self.assertIn("poniżej 85%", powod_dla(w, 1))

    def test_kolejka_z_nieznanym_systemem_dostaje_wybrana(self):
        o = [oferta(id=7, kanal_url="https://careers.ey.com/x")]
        w = uruchom(o, poziom=2)
        s = st.Stan(":memory:", poziom=2)
        self.addCleanup(s.zamknij)
        ur.zapisz_wynik(s, w)
        self.assertEqual(s.stan_wiersza(625, 7), st.WYBRANA)


class TestKanalPoziom3BezZmian(unittest.TestCase):
    def test_poziom_3_dalej_odrzuca_nieznany_brak_adresu_logowanie_niezaliczony(self):
        o = [
            oferta(id=1, kanal_url="https://careers.ey.com/x"),
            oferta(id=2, kanal_url=""),
            oferta(id=3, kanal_url="https://sii.pl/x"),
            oferta(id=4, kanal_url="https://jobs.ashbyhq.com/a/1"),
            oferta(id=5, kanal_url="https://jobs.lever.co/a/1"),
        ]
        w = uruchom(o, poziom=3)
        self.assertEqual(ids(w["kolejka"]), [5])
        self.assertIn("nieznany system", powod_dla(w, 1))
        self.assertIn("brak adresu", powod_dla(w, 2))
        self.assertIn("wymaga logowania", powod_dla(w, 3))
        self.assertIn("niezaliczony", powod_dla(w, 4))


if __name__ == "__main__":
    unittest.main()
