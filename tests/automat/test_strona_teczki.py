"""Strona fazy 2: sekcje teczek, przyciski wg stanu i poziomu, klik „wyślij”/„odrzuć”, pliki teczki tylko do odczytu."""

import http.client
import tempfile
import threading
import unittest
from pathlib import Path

import pomoc
from automat import serwer_strony as sv
from automat import stan as st
from automat import strona, strona_teczki, teczka
from pomoc_serwer import AtrapaMagazynu

ZN = "znacznik123"


def przygotuj(test, poziom=2, stan_koncowy=st.CV_GOTOWE, powod="teczka: x", db=":memory:"):
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    wyniki = Path(t.name)
    kon = pomoc.kon(poziom)
    kon.dane["sciezki"]["wyniki"] = str(wyniki)
    s = st.Stan(db, poziom)
    o = {
        "tab": 625,
        "id": 7,
        "firma": "Alfa",
        "tytul": "Rola",
        "url": "https://x.test/7",
    }
    for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, stan_koncowy):
        s.przejdz(625, 7, do, "automat", powod, o)
    kat = teczka.zaloz(wyniki, o, "b", pomoc.DZIS)
    for n in ("raport.html", "pytania.md", "CV-Anna-Alfa.pdf"):
        (kat / n).write_text(f"treść {n}")
    s.zapisz_krok(
        625,
        7,
        {
            "bieg": "b",
            "krok": "cv",
            "poczatek": "t",
            "czas_s": 120,
            "wynik": "ok",
            "uzycie": {"usd": 1.25},
        },
    )
    return kon, s, kat


class TestSekcje(unittest.TestCase):
    def html(self, **kw):
        kon, s, _ = przygotuj(self, **kw)
        self.addCleanup(s.zamknij)
        return strona_teczki.zloz(
            s, kon["sciezki.wyniki"], ZN, True, strona.POWODY_ODRZUTU, kon.poziom
        )

    def test_gotowe_poziom_2_ma_wyslij_i_odrzuc(self):
        h = self.html()
        self.assertIn("Gotowe do wysyłki (1)", h)
        self.assertIn('value="wyslij"', h)
        self.assertIn('value="odrzuc"', h)
        self.assertIn("teczka/625/7/raport.html", h)
        self.assertIn("CV-Anna-Alfa.pdf", h)
        self.assertIn("1.25 USD", h)

    def test_poziom_1_bez_wyslij(self):
        self.assertNotIn('value="wyslij"', self.html(poziom=1))

    def test_poziom_1_z_panelu_ma_wyslij_i_reczna(self):
        kon, s, _ = przygotuj(self, poziom=1)
        self.addCleanup(s.zamknij)
        kon.dane["wysylka"]["z_panelu"] = True
        h = strona_teczki.zloz(
            s, kon["sciezki.wyniki"], ZN, True, strona.POWODY_ODRZUTU, kon.poziom, z_panelu=kon.z_panelu
        )
        for akcja in ("wyslij", "reczna", "proba", "odrzuc"):
            self.assertIn(f'value="{akcja}"', h)

    def test_zatrzymana_z_powodem_bez_wyslij(self):
        h = self.html(
            stan_koncowy=st.ZATRZYMANA,
            powod="kanał prowadzi do innej oferty: na stronie „Data Scientist”",
        )
        self.assertIn("Zatrzymane przez automat (1)", h)
        self.assertIn("Data Scientist", h)
        self.assertNotIn('value="wyslij"', h)
        self.assertIn('value="odrzuc"', h)

    def test_czeka_pokazuje_pytania(self):
        h = self.html(stan_koncowy=st.CZEKA, powod="czeka na odpowiedzi: 2")
        self.assertIn("Czeka na Twoje odpowiedzi (1)", h)
        # Treść pytań bez nazw plików (cv-match-254): „pytania.md” w treści to na ekranie słowo, plik zostaje bez zmian.
        self.assertIn('<pre style="white-space:pre-wrap">treść pytania</pre>', h)


class TestKlik(unittest.TestCase):
    def klik(self, poziom=2, **pola):
        kon, s, _ = przygotuj(self, poziom)
        self.addCleanup(s.zamknij)
        mag = AtrapaMagazynu()
        dane = {
            "znacznik": strona.znacznik(kon["strona.token"]),
            "tab": "625",
            "wiersz": "7",
            **pola,
        }
        return sv.obsluz_klik(kon, mag, s, dane, pomoc.DZIS), s, mag

    def test_wyslij_daje_do_wysylki_bez_baserow(self):
        (kod, _), s, mag = self.klik(akcja="wyslij")
        self.assertEqual(
            (kod, s.stan_wiersza(625, 7), mag.zapisy), (303, st.DO_WYSYLKI, [])
        )

    def test_wyslij_na_poziomie_1_odmowa(self):
        (kod, _), s, _ = self.klik(poziom=1, akcja="wyslij")
        self.assertEqual((kod, s.stan_wiersza(625, 7)), (403, st.CV_GOTOWE))

    def test_odrzuc_teczke_spoza_ostatniego_biegu(self):
        (kod, _), s, mag = self.klik(akcja="odrzuc", powod="rola wygasła")
        self.assertEqual((kod, s.stan_wiersza(625, 7)), (303, st.ODRZUCONA))
        self.assertIn("decyzja właściciela: strona, rola wygasła", mag.zapisy[0][2])


class TestPlikiTeczki(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        db = Path(t.name) / "stan.db"
        self.kon, s, self.kat = przygotuj(self, db=str(db))
        self.kon.dane["sciezki"]["stan_db"] = str(db)
        s.zamknij()
        (self.kat.parent / "sekret.md").write_text("poza teczką")
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)
        self.token = self.kon["strona.token"]

    def get(self, sciezka):
        c = http.client.HTTPConnection(
            "127.0.0.1", self.serwer.server_address[1], timeout=5
        )
        c.request("GET", sciezka)
        r = c.getresponse()
        return r.status, r.read(), dict(r.getheaders())

    def test_plik_teczki(self):
        kod, tresc, nagl = self.get(f"/{self.token}/teczka/625/7/raport.html")
        self.assertEqual((kod, tresc), (200, b"tre\xc5\x9b\xc4\x87 raport.html"))
        self.assertIn("script-src 'unsafe-inline'", nagl["Content-Security-Policy"])
        self.assertEqual(
            self.get(f"/{self.token}/teczka/625/7/CV-Anna-Alfa.pdf")[2]["Content-Type"],
            "application/pdf",
        )

    def test_odmowy(self):
        for sciezka in (
            f"/{self.token}/teczka/625/7/..%2Fsekret.md",
            f"/{self.token}/teczka/625/7/_automat.json",
            f"/{self.token}/teczka/625/8/raport.html",
            f"/{self.token}/teczka/625/7/x.sh",
            "/zly-token/teczka/625/7/raport.html",
            f"/{self.token}/teczka/625/7",
        ):
            self.assertEqual(self.get(sciezka)[0], 404, sciezka)

    def test_gotowe_cv_ma_osobna_zakladke_i_sekcje(self):
        kod, tresc, _ = self.get(f"/{self.token}/oferty?zakladka=gotowe")
        self.assertEqual(kod, 200)
        self.assertIn('href="oferta/625/7?wroc=oferty%3Fzakladka%3Dgotowe"', tresc.decode())
        kod, tresc, _ = self.get(f"/{self.token}/oferty")
        self.assertEqual(kod, 200)
        self.assertNotIn("CV gotowe: wyślij albo odrzuć", tresc.decode())
        kod, tresc, _ = self.get(f"/{self.token}/")
        self.assertEqual(kod, 200)
        self.assertIn('data-zadania="gotowe" data-liczba="1"', tresc.decode())
        self.assertIn('href="oferta/625/7?wroc=.%2F"', tresc.decode())


if __name__ == "__main__":
    unittest.main()
