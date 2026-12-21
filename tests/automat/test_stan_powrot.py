"""Testy dozwolonych przejść z CZEKA_NA_ODPOWIEDZI."""

import unittest

from automat import stan as st


class TestPowrotZCzeka(unittest.TestCase):
    """Ponowienie pisania z CZEKA może wymagać decyzji o trybie pracy."""

    def setUp(self):
        self.s = st.Stan(":memory:", poziom=1)
        self.addCleanup(self.s.zamknij)
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA):
            self.s.przejdz(625, 1, do, "automat", "x")

    def test_czeka_wraca_do_wybranej_ze_zrodlem_i_wpisem_w_dzienniku(self):
        self.s.przejdz(625, 1, st.WYBRANA, "wlasciciel:strona", "napisz CV")
        self.assertEqual(self.s.stan_wiersza(625, 1), st.WYBRANA)
        wpis = self.s.db.execute(
            "SELECT z_stanu, do_stanu, zrodlo FROM decyzje ORDER BY id DESC LIMIT 1"
        ).fetchone()
        self.assertEqual(tuple(wpis), (st.CZEKA, st.WYBRANA, "wlasciciel:strona"))

    def test_z_czeka_nie_ma_drogi_do_cv_gotowe_wprost(self):
        self.assertFalse(self.s.mozna(625, 1, st.CV_GOTOWE))
        with self.assertRaises(st.PrzejscieZabronione):
            self.s.przejdz(625, 1, st.CV_GOTOWE, "wlasciciel:strona")
        self.assertEqual(self.s.stan_wiersza(625, 1), st.CZEKA)

    def test_dozwolone_przejscia_z_czeka(self):
        self.assertEqual(
            st.PRZEJSCIA[st.CZEKA],
            {st.CV_W_TOKU, st.DO_WYSYLKI, st.ODRZUCONA, st.WYBRANA, st.DECYZJA},
        )


if __name__ == "__main__":
    unittest.main()
