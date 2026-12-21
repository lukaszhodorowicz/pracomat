"""KB1: klucz `[wysylka] z_panelu` zapisany w Ustawieniach działa w już uruchomionym panelu, bez restartu serwera."""

import test_strona_ustawienia as tsu
import pomoc_ustawienia as pu

from automat import stan as st
from automat import strona
from automat.stan_wysylki import Wysylki

TAB, WIERSZ = 625, 7
OFERTA = {"tab": TAB, "id": WIERSZ, "firma": "Alfa", "tytul": "Rola", "url": "https://x.test/7"}


class TestZPaneluBezRestartu(tsu.Podstawa):
    """Prawdziwe pliki wzorów w katalogu tymczasowym, poziom 1 (wzór automat.toml), serwer działa przez cały test."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.kon.poziom, 1)
        self.stan_db = self.kon["sciezki.stan_db"]
        self.doprowadz_do_cv_gotowe()

    def doprowadz_do_cv_gotowe(self):
        s = st.Stan(self.stan_db, 1)
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            s.przejdz(TAB, WIERSZ, do, "automat", "", OFERTA)
        s.zamknij()

    def zapisz_klucz(self, wartosc: str):
        pola = self.formularz("samodzielnosc")
        self.assertIn("wysylka.z_panelu", pola)
        pola["wysylka.z_panelu"] = [wartosc]
        kod, tresc, _ = self.post("ustawienia/samodzielnosc", pola)
        self.assertEqual(kod, 303, tresc[:300])

    def kliknij_wyslij(self) -> int:
        return self.post("klik", {"znacznik": strona.znacznik(pu.TOKEN), "akcja": "wyslij",
                                  "tab": str(TAB), "wiersz": str(WIERSZ)})[0]

    def zadania(self) -> int:
        s = st.Stan(self.stan_db, 1, tylko_odczyt=True)
        try:
            return s.db.execute("SELECT COUNT(*) FROM wysylki").fetchone()[0]
        finally:
            s.zamknij()

    def test_wlaczenie_i_wylaczenie_w_ustawieniach_dziala_od_razu(self):
        self.assertEqual(self.kliknij_wyslij(), 403)  # wzór: z_panelu = false, poziom 1
        self.assertEqual(self.zadania(), 0)
        self.zapisz_klucz("1")
        self.assertEqual(self.kliknij_wyslij(), 303)
        self.assertEqual(self.zadania(), 1)
        s = st.Stan(self.stan_db, 1, tylko_odczyt=True)
        self.assertIn(Wysylki(s).ostatnie(TAB, WIERSZ)["tryb"], ("wyslij", "reczna"))
        s.zamknij()
        s = st.Stan(self.stan_db, 1)  # zadanie wycofane, oferta wraca do CV_GOTOWE
        Wysylki(s).anuluj_niezaczete(TAB, WIERSZ, "test")
        s.zamknij()
        self.zapisz_klucz("0")
        self.assertEqual(self.kliknij_wyslij(), 403)
        self.assertEqual(self.zadania(), 1)  # bez nowego wiersza
