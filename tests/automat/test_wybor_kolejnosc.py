"""Testy wyboru, część 1: klucz kolejności, bramka a (status, stan) i bramka b (kanał, systemy)."""

import unittest

from automat import stan as st
from automat import wybor
from pomoc import DZIS, ids, kon, oferta, powod_dla, uruchom


class TestKolejnosc(unittest.TestCase):
    def test_szkolenia_potem_prog_gorny_potem_dolny_w_progu_data_malejaco(self):
        o = [
            oferta(id=1, ocena="76%", posted="2026-11-01"),
            oferta(id=2, ocena="80%", posted="2026-11-03"),
            oferta(id=3, ocena="90%", posted="2026-11-02"),
            oferta(id=4, ocena="88%", posted="2026-11-03"),
            oferta(id=5, ocena="50%", posted="2026-10-30", triaz="SZKOLENIE_AI"),
        ]
        self.assertEqual(ids(uruchom(o)["kolejka"]), [5, 4, 3, 2, 1])

    def test_remis_dat_rozstrzyga_pobrano_pozniejsze_pierwsze(self):
        o = [
            oferta(id=1, pobrano="2026-11-03T08:00:00Z"),
            oferta(id=2, pobrano="2026-11-03T12:00:00Z"),
        ]
        self.assertEqual(ids(uruchom(o)["kolejka"]), [2, 1])

    def test_posted_tekstem_spada_na_pobrano(self):
        o = [
            oferta(id=1, posted="16 hours ago", pobrano="2026-11-04T05:00:00Z"),
            oferta(id=2, posted="2026-11-03"),
        ]
        self.assertEqual(ids(uruchom(o)["kolejka"]), [1, 2])

    def test_ponizej_75_nigdy_do_kolejki(self):
        w = uruchom([oferta(id=1, ocena="74%"), oferta(id=2, ocena="brak oceny")])
        self.assertEqual(w["kolejka"], [])
        self.assertIn("poniżej 75%", powod_dla(w, 1))
        self.assertIn("poniżej 75%", powod_dla(w, 2))

    def test_granice_progow_85_i_75_wchodza(self):
        w = uruchom([oferta(id=1, ocena="85%"), oferta(id=2, ocena="75%")])
        self.assertEqual(ids(w["kolejka"]), [1, 2])

    def test_szkolenie_ai_poza_progiem_procentowym_zostaje(self):
        w = uruchom([oferta(id=1, ocena="40%", triaz="SZKOLENIE_AI")])
        self.assertEqual(ids(w["kolejka"]), [1])

    def test_kolejnosc_i_wyjatki_od_progu_sa_niezalezne(self):
        szkolenie = oferta(id=1, triaz="SZKOLENIE_AI", ocena="60%")
        kandydat = oferta(id=2)
        zasady = {"priorytety_triazu": ["KANDYDAT", "SZKOLENIE_AI"]}
        self.assertEqual(ids(uruchom([szkolenie, kandydat], kolejka=zasady)["kolejka"]), [2, 1])
        zasady["werdykty_bez_progu"] = []
        self.assertEqual(ids(uruchom([szkolenie, kandydat], kolejka=zasady)["kolejka"]), [2])

    def test_data_lub_ocena_z_konta(self):
        starsza = oferta(id=1, posted="2026-11-02", ocena="99%")
        nowsza = oferta(id=2, posted="2026-11-03", ocena="85%")
        self.assertEqual(ids(uruchom([starsza, nowsza])["kolejka"]), [2, 1])
        wynik = uruchom([starsza, nowsza], kolejka={"sortowanie": "ocena"})
        self.assertEqual(ids(wynik["kolejka"]), [1, 2])

    def test_oferta_bez_daty_moze_byc_pominieta(self):
        bez_daty = oferta(id=1, posted="", pobrano="")
        self.assertEqual(ids(uruchom([bez_daty])["kolejka"]), [1])
        wynik = uruchom([bez_daty], kolejka={"bez_daty": "pomin"})
        self.assertEqual(wynik["kolejka"], [])


class TestBramkaA(unittest.TestCase):
    def test_wiersz_ze_statusem_odpada(self):
        w = uruchom([oferta(id=1, status="ODRZUCONE 2026-11-01 (x)")])
        self.assertIn("bramka a", powod_dla(w, 1))

    def test_wiersz_z_pustym_statusem_przechodzi(self):
        self.assertEqual(ids(uruchom([oferta(id=1)])["kolejka"]), [1])

    def test_stan_w_toku_odpada_a_pominieta_wraca(self):
        o = [oferta(id=1), oferta(id=2), oferta(id=3)]
        stany = {(625, 1): st.WYBRANA, (625, 2): st.POMINIETA, (625, 3): st.ODRZUCONA}
        w = uruchom(o, stany=stany)
        self.assertEqual(ids(w["kolejka"]), [2])
        self.assertIn("już w toku: WYBRANA", powod_dla(w, 1))
        self.assertIn("już w toku: ODRZUCONA", powod_dla(w, 3))


class TestBramkaB(unittest.TestCase):
    def test_poziom_1_pokazuje_nieznany_system_i_brak_adresu_z_etykieta(self):
        w = uruchom(
            [
                oferta(id=1, kanal_url="https://example.test/x"),
                oferta(id=2, kanal_url=""),
            ]
        )
        self.assertEqual(ids(w["kolejka"]), [1, 2])
        self.assertEqual(w["kolejka"][0]["etykieta"], "nieznany system")
        self.assertEqual(w["kolejka"][1]["etykieta"], "wymaga zwiadu")

    def test_poziom_2_bierze_nieznany_brak_adresu_i_logowanie_z_etykieta(self):
        o = [
            oferta(id=1, kanal_url="https://example.test/x"),
            oferta(id=2, kanal_url=""),
            oferta(id=3, kanal_url="https://sii.pl/x"),
            oferta(id=4, kanal_url="https://jobs.ashbyhq.com/a/1"),
        ]
        w = uruchom(o, poziom=2)
        self.assertEqual(sorted(ids(w["kolejka"])), [1, 2, 3, 4])
        self.assertEqual(w["pominiete"], [])
        etykiety = {x["id"]: x["etykieta"] for x in w["kolejka"]}
        self.assertEqual(etykiety[1], "nieznany system")
        self.assertEqual(etykiety[2], "wymaga zwiadu")
        self.assertIn("wymaga logowania", etykiety[3])

    def test_poziom_1_pokazuje_system_z_logowaniem_z_etykieta(self):
        w = uruchom([oferta(id=1, kanal_url="https://sii.pl/x")])
        self.assertEqual(ids(w["kolejka"]), [1])
        self.assertIn("wymaga logowania", w["kolejka"][0]["etykieta"])

    def test_reguly_kanalu_sa_osobne_dla_poziomu(self):
        o = oferta(id=1, kanal_url="")
        ustawienia = {"reguly_kanalu": {"poziom_1": ["brak_adresu"], "poziom_3": []}}
        self.assertIn("brak adresu formularza", powod_dla(uruchom([o], kolejka=ustawienia), 1))
        self.assertEqual(ids(uruchom([o], poziom=2, kolejka=ustawienia)["kolejka"]), [1])
        self.assertEqual(ids(uruchom([o], poziom=3, kolejka=ustawienia)["kolejka"]), [1])

    def test_poziom_3_tylko_systemy_zaliczone(self):
        o = [
            oferta(id=1, kanal_url="https://jobs.lever.co/a/1"),
            oferta(id=2, kanal_url="https://jobs.ashbyhq.com/a/1"),
        ]
        w = uruchom(o, poziom=3)
        self.assertEqual(ids(w["kolejka"]), [1])
        self.assertIn("niezaliczony", powod_dla(w, 2))

class TestUstawieniaFirmWKolejce(unittest.TestCase):
    def test_limit_masowego_nadawcy_z_konta(self):
        oferty = [oferta(id=n, firma="Jedna firma") for n in (1, 2, 3)]
        self.assertEqual(ids(uruchom(oferty, prog_masowy=2)["kolejka"]), [1])
        wynik = uruchom(oferty, prog_masowy=2, kolejka={"limit_dzienny_masowego": 2})
        self.assertEqual(ids(wynik["kolejka"]), [1, 2])

    def test_odkladanie_po_wysylce_z_konta(self):
        o = oferta(id=1, firma="Firma")
        wyslane = [oferta(id=2, firma="Firma", status="WYSŁANE 2026-11-04")]
        self.assertEqual(uruchom([o], wyslane=wyslane)["kolejka"], [])
        wynik = uruchom([o], wyslane=wyslane, kolejka={"odloz_po_wysylce_do_firmy": False})
        self.assertEqual(ids(wynik["kolejka"]), [1])



if __name__ == "__main__":
    unittest.main()
