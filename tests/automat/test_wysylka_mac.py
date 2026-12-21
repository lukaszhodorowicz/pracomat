"""Pętla na Macu (faza 3): przejęcie tylko z gotową teczką, zaległe wyniki, „klikam” bez wyniku; API przez HTTP; strona."""

import contextlib
import http.client
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from atrapa_safari import AtrapaKlienta, teczka
from automat import serwer_strony as sv
from automat import stan as st
from automat import strona, strona_wysylki
from automat import wysylka_mac as wm
from automat.klient_serwera import BladSerwera, Klient
from automat.konfiguracja import Konfiguracja
from automat.przegladarka import BladPrzegladarki
from automat.stan_wysylki import Wysylki
from pomoc_serwer import AtrapaMagazynu

ZADANIE = {"id": 5, "tab": 625, "wiersz": 7, "tryb": "proba", "system": "ashby"}


def kon_mac(wyniki):
    return Konfiguracja({"kto": "mac", "sciezki": {"wyniki": wyniki}})


def log(_t):
    return None


class TestPetla(unittest.TestCase):
    def setUp(self):
        self.kat = teczka(list_=False, test=self)
        self.kon = kon_mac(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dz = wm.Dziennik(Path(t.name))

    def test_bez_zgodnej_teczki_nie_przejmuje(self):
        (self.kat / "CV-Anna-Alfa.pdf").write_bytes(b"inna wersja")
        k = AtrapaKlienta([ZADANIE])
        self.assertEqual(wm.bieg(self.kon, k, self.dz, None, log), 0)
        self.assertEqual(k.przejete, [])

    def test_przejmuje_uruchamia_i_odsyla_wynik(self):
        k = AtrapaKlienta([ZADANIE])
        with mock.patch.object(wm, "Przebieg") as P:
            P.return_value.uruchom.return_value = (
                st.PROBA,
                "próba ok",
                {"tryb": "proba"},
            )
            self.assertEqual(
                wm.bieg(self.kon, k, self.dz, lambda kon: (None, None, {}), log), 1
            )
        self.assertEqual((k.przejete, k.wyniki), ([5], [(5, st.PROBA, "próba ok")]))

    def test_wynik_nieodeslany_idzie_w_nastepnym_biegu(self):
        k = AtrapaKlienta([ZADANIE], blad_wyniku=BladSerwera("sieć"))
        with mock.patch.object(wm, "Przebieg") as P:
            P.return_value.uruchom.return_value = (st.WYSLANA, "wysłane", {})
            wm.bieg(self.kon, k, self.dz, lambda kon: (None, None, {}), log)
        k2 = AtrapaKlienta([])
        wm.odeslij_zalegle(k2, self.dz, log)
        self.assertEqual(k2.wyniki, [(5, st.WYSLANA, "wysłane")])
        k3 = AtrapaKlienta([])
        wm.odeslij_zalegle(k3, self.dz, log)
        self.assertEqual(k3.wyniki, [])  # drugi raz już nie

    def test_klikam_bez_wyniku_to_niepotwierdzona(self):
        self.dz.dopisz("przyjete", 9)
        self.dz.dopisz("klikam", 9)
        k = AtrapaKlienta([])
        wm.odeslij_zalegle(k, self.dz, log)
        self.assertEqual(k.wyniki[0][:2], (9, st.WYSLANA_NIEPOTW))

    def test_przyjete_bez_klikam_to_zatrzymanie(self):
        self.dz.dopisz("przyjete", 8)
        k = AtrapaKlienta([])
        wm.odeslij_zalegle(k, self.dz, log)
        self.assertEqual(k.wyniki[0][:2], (8, st.ZATRZYMANA))


class TestUwagiKrytyka(unittest.TestCase):
    def setUp(self):
        self.kat = teczka(list_=False, test=self)
        self.kon = kon_mac(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dz = wm.Dziennik(Path(t.name))

    def test_wgranie_ostatniego_pliku_pracuj_to_klikam(self):
        """Narzędzie agenta zapisuje „klikam” w dzienniku Maca; przerwany bieg kończy się NIEPOTW."""
        from automat import pliki_agenta as pa

        class B:
            d = {"zadanie_id": 6, "dziennik_mac": str(self.dz.plik)}

            def zapisz(self):
                pass

        self.dz.dopisz("przyjete", 6)
        pa._klikam(B(), "CV.pdf")
        k = AtrapaKlienta([])
        wm.odeslij_zalegle(k, self.dz, log)
        self.assertEqual(k.wyniki[0][:2], (6, st.WYSLANA_NIEPOTW))

    def test_milczenie_dluzsze_niz_bieg(self):
        from automat import konfiguracja, konfiguracja_mac

        limity = konfiguracja_mac.DOMYSLNE["limity"]
        bieg_s = limity["agent_s"] + limity["czekaj_na_potwierdzenie_s"]
        self.assertGreater(konfiguracja.WYSYLKA_DOMYSLNE["milczenie_min"] * 60, bieg_s)

    def test_inne_sha_niz_na_serwerze_nie_przejmuje(self):
        k = AtrapaKlienta([{**ZADANIE, "sha256": {"CV-Anna-Alfa.pdf": "inny-hash"}}])
        self.assertEqual(wm.bieg(self.kon, k, self.dz, None, log), 0)
        self.assertEqual(k.przejete, [])

    def test_brak_migawki_to_kod_bledu(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("sp", pomoc.KORZEN / "bin" / "sprawdz-potwierdzenia.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.main(["--migawka", "/nie/ma/takiej", "--na-sucho"]), 2)


class TestApiHttp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        db = Path(t.name) / "stan.db"
        self.kon = pomoc.kon(
            2, wysylka={"api_token": "token-api-testowy-123456789", "milczenie_min": 45}
        )
        self.kon.dane["sciezki"]["stan_db"] = str(db)
        s = st.Stan(str(db), 2)
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            s.przejdz(625, 7, do, "automat", "", {"firma": "Alfa", "tytul": "Rola"})
        Wysylki(s).zlec(625, 7, "proba", "ashby", "wlasciciel:strona", "t")
        s.zamknij()
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)
        self.adres = f"http://127.0.0.1:{self.serwer.server_address[1]}/{self.kon['strona.token']}"

    def test_klient_przez_http(self):
        k = Klient(self.adres, "token-api-testowy-123456789")
        zadania = k.zadania()
        self.assertEqual(len(zadania), 1)
        self.assertEqual(k.przyjmij(zadania[0]["id"], "mac")["przyjal"], "mac")
        self.assertEqual(
            k.wynik(zadania[0]["id"], st.PROBA, "ok", {"pola": []})["stan"], st.PROBA
        )

    def test_zly_token_403(self):
        with self.assertRaises(BladSerwera) as e:
            Klient(self.adres, "zly-token-zly-token-zly-token").zadania()
        self.assertEqual(e.exception.kod, 403)

    def test_strona_pokazuje_zadanie(self):
        """W1: sekcji „W wysyłce” na /oferty już nie ma (ani na Pulpicie); zadanie z „Cofnij” pokazuje strona oferty."""
        c = http.client.HTTPConnection(
            "127.0.0.1", self.serwer.server_address[1], timeout=5
        )
        c.request("GET", f"/{self.kon['strona.token']}/oferty")
        self.assertNotIn("W wysyłce (1)", c.getresponse().read().decode())
        c.request("GET", f"/{self.kon['strona.token']}/oferta/625/7")
        html = c.getresponse().read().decode()
        self.assertIn('name="akcja" value="cofnij"', html)
        self.assertIn('name="wiersz" value="7"', html)


class TestStronaWysylki(unittest.TestCase):
    def test_podsumowanie_dowodu(self):
        z = {
            "id": 1,
            "tryb": "proba",
            "system": "pracuj",
            "przyjeto": "",
            "zakonczono": "x",
            "potwierdzenie": "",
            "dowod": {
                "pola": [
                    {
                        "etykieta": "Wiadomość",
                        "wartosc": "Dzień dobry",
                        "wymagane": False,
                    }
                ],
                "pliki": [{"nazwa": "CV.pdf", "w_probie": "pominięty"}],
                "puste_wymagane": [],
                "zatrzymanie": {"powod": ""},
                "potwierdzenie": {"cytat": ""},
            },
        }
        h = strona_wysylki.podsumowanie(z)
        self.assertIn("pola: 1/1", h)
        self.assertIn("pominięty", h)

    def test_przyciski_po_probie_i_poziom(self):
        s = st.Stan(":memory:", 2)
        zn = strona.znacznik("t" * 30)
        o = {"tab": 625, "id": 7}
        self.assertIn(
            'value="reczna"', strona_wysylki.przyciski(s, o, st.PROBA, zn, True, 2, 45)
        )
        self.assertNotIn(
            'value="reczna"', strona_wysylki.przyciski(s, o, st.PROBA, zn, True, 1, 45)
        )

    def test_przyciski_z_panelu_na_poziomie_1(self):
        s = st.Stan(":memory:", 1)
        zn = strona.znacznik("t" * 30)
        o = {"tab": 625, "id": 7}
        self.assertIn(
            'value="reczna"', strona_wysylki.przyciski(s, o, st.PROBA, zn, True, 1, 45, True)
        )
        self.assertIn(
            'value="proba"', strona_wysylki.przyciski(s, o, st.PROBA, zn, True, 1, 45, True)
        )
        self.assertNotIn(
            'value="reczna"', strona_wysylki.przyciski(s, o, st.PROBA, zn, True, 1, 45, False)
        )


class AtrapaSterownika:
    """Sterownik z licznikiem `sprzatnij` (jak Chrome, który trzeba zamknąć po biegu)."""

    def __init__(self):
        self.sprzatniete = 0

    def sprzatnij(self):
        self.sprzatniete += 1


class TestPrzegladarkaWBiegu(unittest.TestCase):
    """Fabryka przeglądarki przed przejęciem, sprzątanie w finally, porażka startu to kod błędu."""

    def setUp(self):
        self.kat = teczka(list_=False, test=self)
        self.kon = kon_mac(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dz = wm.Dziennik(Path(t.name))

    def test_fabryka_dziala_przed_przyjmij(self):
        zdarzenia = []

        class Klient(AtrapaKlienta):
            def przyjmij(self, id_, kto):
                zdarzenia.append("przyjmij")
                return super().przyjmij(id_, kto)

        sterownik = AtrapaSterownika()

        def fabryka(kon):
            zdarzenia.append("fabryka")
            return sterownik, None, {}

        with mock.patch.object(wm, "Przebieg") as P:
            P.return_value.uruchom.return_value = (st.PROBA, "próba ok", {})
            wm.bieg(self.kon, Klient([ZADANIE]), self.dz, fabryka, log)
        self.assertEqual(zdarzenia, ["fabryka", "przyjmij"])
        self.assertEqual(sterownik.sprzatniete, 1)

    def test_sprzatnij_po_udanym_biegu(self):
        sterownik = AtrapaSterownika()
        with mock.patch.object(wm, "Przebieg") as P:
            P.return_value.uruchom.return_value = (st.WYSLANA, "wysłane", {})
            wm.bieg(self.kon, AtrapaKlienta([ZADANIE]), self.dz, lambda kon: (sterownik, None, {}), log)
        self.assertEqual(sterownik.sprzatniete, 1)

    def test_sprzatnij_przy_409(self):
        class Klient409(AtrapaKlienta):
            def przyjmij(self, id_, kto):
                raise BladSerwera("już przejęte", 409)

        sterownik = AtrapaSterownika()
        k = Klient409([ZADANIE])
        self.assertEqual(wm.bieg(self.kon, k, self.dz, lambda kon: (sterownik, None, {}), log), 0)
        self.assertEqual(sterownik.sprzatniete, 1)
        self.assertEqual(k.wyniki, [])

    def test_sprzatnij_przy_wyjatku_w_przebiegu(self):
        sterownik = AtrapaSterownika()
        with mock.patch.object(wm, "Przebieg") as P:
            P.return_value.uruchom.side_effect = RuntimeError("padło w środku")
            with self.assertRaises(RuntimeError):
                wm.bieg(self.kon, AtrapaKlienta([ZADANIE]), self.dz, lambda kon: (sterownik, None, {}), log)
        self.assertEqual(sterownik.sprzatniete, 1)

    def test_blad_startu_przegladarki_nie_przejmuje_zadania_i_idzie_wyzej(self):
        def fabryka(kon):
            raise BladPrzegladarki("bezpiecznik: za mało pamięci (800 MB < 1500 MB)")

        k = AtrapaKlienta([ZADANIE])
        komunikaty = []
        with self.assertRaises(BladPrzegladarki):
            wm.bieg(self.kon, k, self.dz, fabryka, komunikaty.append)
        self.assertEqual(k.przejete, [])
        self.assertTrue(any("za mało pamięci" in m for m in komunikaty), komunikaty)

    def test_main_przy_bledzie_startu_to_kod_bledu_z_powodem_bez_brak_zadan(self):
        kon = kon_mac(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kon.dane["sciezki"]["stan"] = t.name
        kon.dane["serwer"] = "http://127.0.0.1:1/token"

        def fabryka(_kon):
            raise BladPrzegladarki("Chrome zakończył się kodem 1: brak programu")

        wyjscie = io.StringIO()
        with (
            mock.patch.object(wm.km, "wczytaj", return_value=kon),
            mock.patch.object(wm.km, "api_token", return_value="t" * 30),
            mock.patch.object(wm, "Klient", return_value=AtrapaKlienta([ZADANIE])),
            mock.patch.object(wm.zo, "sprawdz", return_value={"werdykt": "ZYWA"}),
            mock.patch.object(wm, "fabryka_prawdziwa", fabryka),
            contextlib.redirect_stdout(wyjscie),
        ):
            kod = wm.main(["--raz"])
        self.assertNotEqual(kod, 0)
        self.assertNotIn("brak zadań do wysyłki", wyjscie.getvalue())
        self.assertIn("Chrome zakończył się kodem 1", wyjscie.getvalue())

    def test_main_bez_zadan_dalej_konczy_kodem_0(self):
        kon = kon_mac(str(self.kat.parent))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kon.dane["sciezki"]["stan"] = t.name
        kon.dane["serwer"] = "http://127.0.0.1:1/token"
        wyjscie = io.StringIO()
        with (
            mock.patch.object(wm.km, "wczytaj", return_value=kon),
            mock.patch.object(wm.km, "api_token", return_value="t" * 30),
            mock.patch.object(wm, "Klient", return_value=AtrapaKlienta([])),
            contextlib.redirect_stdout(wyjscie),
        ):
            self.assertEqual(wm.main(["--raz"]), 0)
        self.assertIn("brak zadań do wysyłki", wyjscie.getvalue())


if __name__ == "__main__":
    unittest.main()
