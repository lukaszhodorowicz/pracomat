"""Ogłoszenie zdjęte przed wysyłką: bieg na Macu (bez przeglądarki), znaczniki w tekście strony, wynik na serwerze."""

import html
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from atrapa_safari import KANDYDAT, AtrapaBramyAgenta, AtrapaKlienta, AtrapaSafari, teczka
from automat import stan as st
from automat import wysylka_mac as wm
from automat import oferta_ekran
from automat.magazyn import BladMagazynu, sprawdz_zapis
from automat.przebieg_wysylki import Przebieg
from automat.stan_wysylki import Wysylki
from automat.strona_widok import Widok
from pomoc_serwer import AtrapaMagazynu
from test_api_wysylki import api, przygotuj
from test_przebieg_wysylki import kon as kon_przebiegu
from test_przebieg_wysylki import strona
from test_wysylka_mac import kon_mac, log

CYTAT = "oferta archiwalna"
MARTWA = {"werdykt": "MARTWA", "cytat": CYTAT, "znaczniki": [CYTAT]}
POWOD = "Ogłoszenie zostało zdjęte (oferta archiwalna). Nic nie wysłano."


def zadanie(tryb="proba"):
    return {"id": 5, "tab": 625, "wiersz": 7, "tryb": tryb, "system": "ashby"}


class TestBiegMac(unittest.TestCase):
    def setUp(self):
        self.kat = teczka(list_=False, test=self)
        self.kon = kon_mac(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dz = wm.Dziennik(Path(t.name))
        self.fabryka = mock.Mock(return_value=(None, None, {}))

    def uruchom(self, werdykt, tryb="proba"):
        k = AtrapaKlienta([zadanie(tryb)])
        wolane = []

        def zywotnosc(url):
            wolane.append(url)
            return werdykt

        n = wm.bieg(self.kon, k, self.dz, self.fabryka, log, zywotnosc=zywotnosc)
        return n, k, wolane

    def test_martwa_nie_startuje_przegladarki_i_zapisuje_dowod(self):
        for tryb in ("proba", "reczna", "wyslij"):
            with self.subTest(tryb=tryb):
                self.fabryka.reset_mock()
                n, k, wolane = self.uruchom(MARTWA, tryb)
                self.assertEqual(n, 1)
                self.fabryka.assert_not_called()
                self.assertEqual(wolane, ["https://jobs.ashbyhq.com/alfa/1"])
                self.assertEqual(k.wyniki[-1], (5, st.ZATRZYMANA, POWOD))
                self.assertEqual(k.kliki, [])
                kat = sorted((self.kat / "_wysylka").iterdir())[-1]
                z = json.loads((kat / "zywotnosc.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    (z["werdykt"], z["adres"], z["cytat"]), ("MARTWA", "https://jobs.ashbyhq.com/alfa/1", CYTAT)
                )
                wynik = json.loads((kat / "wynik.json").read_text(encoding="utf-8"))
                self.assertEqual(wynik["ogloszenie_zdjete"]["cytat"], CYTAT)
                self.assertIn("zywotnosc.json", wynik["pliki_dowodu"])
                self.assertEqual(wynik["zatrzymanie"]["powod"], POWOD)

    def test_wynik_idzie_do_dziennika_z_dowodem(self):
        self.uruchom(MARTWA)
        w = self.dz.stan_zadan()[5]["wynik"]
        self.assertEqual((w["stan"], w["powod"]), (st.ZATRZYMANA, POWOD))
        self.assertEqual(w["dowod"]["ogloszenie_zdjete"]["zrodlo"], "http")

    def test_zywa_niepewna_i_blad_puszczaja_bieg_normalnie(self):
        for werdykt in (
            {"werdykt": "ZYWA"},
            {"werdykt": "NIEPEWNA"},
            {"werdykt": "BLAD", "szczegol": "HTTP Error 403: Forbidden"},
        ):
            with self.subTest(werdykt=werdykt["werdykt"]):
                self.fabryka.reset_mock()
                with mock.patch.object(wm, "Przebieg") as P:
                    P.return_value.uruchom.return_value = (st.PROBA, "próba ok", {})
                    n, k, _ = self.uruchom(werdykt)
                self.assertEqual(n, 1)
                self.fabryka.assert_called_once()
                self.assertIsNone(P.call_args.kwargs["zdjete"])
                self.assertEqual(k.wyniki[-1], (5, st.PROBA, "próba ok"))

    def test_bez_funkcji_zywotnosci_nic_nie_sprawdza(self):
        k = AtrapaKlienta([zadanie()])
        with mock.patch.object(wm, "Przebieg") as P:
            P.return_value.uruchom.return_value = (st.PROBA, "ok", {})
            wm.bieg(self.kon, k, self.dz, self.fabryka, log)
        self.fabryka.assert_called_once()


class TestZnacznikiWPrzegladarce(unittest.TestCase):
    def uruchom(self, tekst):
        t = teczka(list_=False, test=self)
        s = AtrapaSafari(strona(tekst))
        wolane = []

        def dzialanie(zad, dozwolone):
            wolane.append(zad)
            return 'Gotowe. {"status": "gotowe"}'

        k = AtrapaKlienta()
        p = Przebieg(
            kon_przebiegu(), {"id": 3, "tab": 625, "wiersz": 7, "tryb": "proba"}, t, s,
            AtrapaBramyAgenta(dzialanie), k, KANDYDAT, spij=lambda _s: None,
        )
        stan, powod, wynik = p.uruchom()
        return stan, powod, wynik, wolane, t

    def test_znacznik_zatrzymuje_przed_agentem(self):
        stan, powod, wynik, agent, t = self.uruchom(
            "Alfa Studio — Marketing Automation Specialist.\nOferta\n  ARCHIWALNA\nApply now."
        )
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertTrue(powod.startswith("Ogłoszenie zostało zdjęte (") and "oferta archiwalna" in powod, powod)
        self.assertTrue(powod.endswith("). Nic nie wysłano."), powod)
        self.assertEqual(agent, [])
        self.assertEqual(wynik["ogloszenie_zdjete"]["zrodlo"], "przegladarka")
        kat = next((t / "_wysylka").iterdir())
        self.assertTrue((kat / "zywotnosc.json").is_file())

    def test_zywa_strona_idzie_do_agenta(self):
        stan, powod, wynik, agent, _ = self.uruchom("Alfa Studio — Marketing Automation Specialist. Apply now.")
        self.assertNotIn("ogloszenie_zdjete", wynik)
        self.assertEqual(len(agent), 1, powod)


class TestSerwer(unittest.TestCase):
    def setUp(self):
        self.kon, self.s = przygotuj()
        self.w = Wysylki(self.s)
        self.id = self.w.zlec(625, 7, "proba", "ashby", "wlasciciel:strona", "t")
        self.w.przyjmij(self.id, "mac")
        self.dowod = {"ogloszenie_zdjete": {"werdykt": "MARTWA", "cytat": CYTAT, "adres": "https://x.test/7"}}

    def wynik(self, mag, stan=st.ZATRZYMANA):
        return api(
            self.kon, self.s, "POST", "wynik",
            {"id": self.id, "stan": stan, "powod": "co innego", "dowod": self.dowod}, mag=mag,
        )

    def test_martwa_odrzuca_ofertę_przez_magazyn_raz(self):
        mag = AtrapaMagazynu()
        kod, odp = self.wynik(mag)
        self.assertEqual((kod, odp["stan"], odp["baserow"]), (200, st.ODRZUCONA, "zapisane"))
        self.assertEqual(self.s.stan_wiersza(625, 7), st.ODRZUCONA)
        self.assertEqual(len(mag.zapisy), 1)
        tab, wiersz, status, zrodlo = mag.zapisy[0]
        self.assertEqual((tab, wiersz, zrodlo), (625, 7, "automat"))
        self.assertIn("(auto: rola wygasła — oferta archiwalna)", status)
        sprawdz_zapis(status, zrodlo, ["rola wygasła"])  # bramka magazynu przepuszcza ten zapis
        z = self.w.zadanie(self.id)
        self.assertEqual((z["wynik"], z["powod"]), (st.ODRZUCONA, POWOD))
        self.assertEqual(self.s.aplikacja(625, 7)["powod"], POWOD)

    def test_drugi_wynik_tego_samego_zadania_to_konflikt_i_brak_drugiego_zapisu(self):
        mag = AtrapaMagazynu()
        self.wynik(mag)
        kod, _ = self.wynik(mag)
        self.assertEqual(kod, 409)
        self.assertEqual(len(mag.zapisy), 1)

    def test_zapis_wylaczony_to_zatrzymana_z_tym_samym_powodem(self):
        self.kon.dane["potok"]["auto_odrzut_zapis"] = False
        mag = AtrapaMagazynu()
        kod, odp = self.wynik(mag)
        self.assertEqual((kod, odp["stan"]), (200, st.ZATRZYMANA))
        self.assertEqual(mag.zapisy, [])
        self.assertEqual(self.s.stan_wiersza(625, 7), st.ZATRZYMANA)
        self.assertEqual(self.w.zadanie(self.id)["powod"], POWOD)

    def test_blad_magazynu_to_zatrzymana(self):
        kod, odp = self.wynik(AtrapaMagazynu(BladMagazynu("sieć")))
        self.assertEqual((kod, odp["stan"]), (200, st.ZATRZYMANA))
        self.assertIn("Zapis odrzutu nieudany", self.w.zadanie(self.id)["powod"])

    def test_zwykle_zatrzymanie_bez_dowodu_nie_odrzuca(self):
        self.dowod = {}
        mag = AtrapaMagazynu()
        kod, odp = self.wynik(mag)
        self.assertEqual((kod, odp["stan"], mag.zapisy), (200, st.ZATRZYMANA, []))

    def test_zdjete_ogloszenie_nie_liczy_sie_jako_nieudana_wysylka_systemu(self):
        kon, s = przygotuj()
        w = Wysylki(s)
        w.zalicz("ashby", "wlasciciel:strona")
        i = w.zlec(625, 7, "wyslij", "ashby", "wlasciciel:strona", "t")
        w.przyjmij(i, "mac")
        api(kon, s, "POST", "wynik", {"id": i, "stan": st.ZATRZYMANA, "dowod": self.dowod}, mag=AtrapaMagazynu())
        r = s.db.execute("SELECT nieudane, zaliczony FROM systemy_stan WHERE system='ashby'").fetchone()
        self.assertEqual((r["nieudane"], r["zaliczony"]), (0, 1))


class TestPanel(unittest.TestCase):
    """Po POST „wynik” z ogłoszeniem zdjętym karta i strona oferty pokazują dokładnie jedno zdanie powodu."""

    def strona(self, odrzut: bool, mag=None):
        kon, s = przygotuj()
        kon.dane["potok"]["auto_odrzut_zapis"] = odrzut
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kon.dane["sciezki"]["wyniki"] = t.name
        w = Wysylki(s)
        i = w.zlec(625, 7, "proba", "ashby", "wlasciciel:strona", "t")
        w.przyjmij(i, "mac")
        dowod = {"ogloszenie_zdjete": {"werdykt": "MARTWA", "cytat": CYTAT, "adres": "https://x.test/7"}}
        kod, odp = api(kon, s, "POST", "wynik", {"id": i, "stan": st.ZATRZYMANA, "dowod": dowod}, mag=mag or AtrapaMagazynu())
        self.assertEqual(kod, 200)
        widok = Widok(kon, s, "znacznik-proby", True)
        return odp["stan"], oferta_ekran.strona_oferta(widok, 625, 7), s.aplikacja(625, 7)

    @staticmethod
    def linia_stanu(h: str) -> str:
        m = re.search(r'<p class="r-state[^"]*">(.*?)</p>', h, re.S)
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())

    def test_odrzucona_pokazuje_zdanie_na_stronie_oferty_i_karcie(self):
        from automat import oferty_karta as ok

        stan, h, a = self.strona(True)
        self.assertEqual(stan, st.ODRZUCONA)
        self.assertIn(POWOD, self.linia_stanu(h))
        karta, _ = ok.stan_html(a, None, pomoc.DZIS)
        self.assertIn(POWOD, self.linia_stanu(karta))

    def test_zatrzymana_przy_wylaczonym_zapisie_ma_dokladne_zdanie_bez_wznowienia(self):
        from automat import oferty_karta as ok

        stan, h, a = self.strona(False)
        self.assertEqual(stan, st.ZATRZYMANA)
        for linia in (self.linia_stanu(h), self.linia_stanu(ok.stan_html(a, None, pomoc.DZIS)[0])):
            self.assertIn(POWOD, linia)
            self.assertNotIn("wznowić pisanie", linia)
            self.assertNotIn("Oferta została zatrzymana", linia)
        self.assertNotIn("wznowić pisanie", h)

    def test_zatrzymana_po_bledzie_zapisu_pokazuje_zdanie_bez_dopisku_o_bledzie(self):
        stan, h, _ = self.strona(True, AtrapaMagazynu(BladMagazynu("sieć")))
        self.assertEqual(stan, st.ZATRZYMANA)
        linia = self.linia_stanu(h)
        self.assertIn(POWOD, linia)
        self.assertNotIn("wznowić pisanie", linia)


if __name__ == "__main__":
    unittest.main()
