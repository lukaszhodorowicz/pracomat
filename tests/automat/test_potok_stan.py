"""Stan potoku fazy 2: bezpiecznik serwera, sprzątanie przerwanego biegu, blokada pliku, brama, ponowienia Baserow."""

import signal
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

import atrapa_bramy as ab
import pomoc
from automat import bezpiecznik, brama
from automat import stan as st
from automat import straznik_krokow as sk
from automat.konfiguracja import BladKonfiguracji, sprawdz
from automat.magazyn import BladMagazynu, Magazyn
from automat.potok import blokada


class TestBezpiecznik(unittest.TestCase):
    PROGI = {"min_wolna_pamiec_mb": 3000, "max_obciazenie": 24}

    def test_progi(self):
        self.assertEqual(bezpiecznik.sprawdz(self.PROGI, pamiec=5000, load=10), "")
        self.assertIn(
            "wolna pamięć 1000 MB < 3000 MB",
            bezpiecznik.sprawdz(self.PROGI, pamiec=1000, load=10),
        )
        self.assertIn(
            "obciążenie 170.0 > 24",
            bezpiecznik.sprawdz(self.PROGI, pamiec=5000, load=170),
        )

    def test_meminfo(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "meminfo"
            plik.write_text("MemTotal: 32000000 kB\nMemAvailable:    5242880 kB\n")
            self.assertEqual(bezpiecznik.wolna_pamiec_mb(plik), 5120)
            self.assertIsNone(bezpiecznik.wolna_pamiec_mb(plik.parent / "brak"))

    def test_serwer_zajety_oferta_czeka_z_powodem(self):
        p, stan, _ = ab.zbuduj(potok={"max_obciazenie": 24}, test=self)
        with mock.patch("automat.bezpiecznik.obciazenie", return_value=170.0):
            self.assertEqual(p.przetworz(625, 7), "czeka")
            self.assertEqual(p.uruchom(), [(625, 7, "czeka")])
        a = stan.aplikacja(625, 7)
        self.assertEqual(a["stan"], st.WYBRANA)
        self.assertTrue(a["powod"].startswith("czeka: serwer zajęty"))
        self.assertEqual(p.brama.wywolania, [])


class TestBiegi(unittest.TestCase):
    def test_sigint_w_kroku_zostawia_straznikowi_zapis_przerwania(self):
        p, poprzedni_stan, katalog = ab.zbuduj(test=self)
        self.addCleanup(poprzedni_stan.zamknij)
        plik = katalog / "stan.db"
        p.kon.dane["sciezki"]["stan_db"] = str(plik)
        p.stan = stan = st.Stan(plik, p.kon.poziom)
        self.addCleanup(stan.zamknij)
        stan.przejdz(625, 7, st.WYBRANA, "test")
        stan.przejdz(625, 7, st.ZWIAD, "automat")
        stan.przejdz(625, 7, st.CV_W_TOKU, "automat")
        stan.zapisz_krok(625, 7, {
            "bieg": "stara próba", "krok": "weryfikacja", "poczatek": st.teraz(),
            "czas_s": 1, "wynik": "stop", "powod": "Powód pierwszej próby",
        })
        k = types.SimpleNamespace(oferta={"tab": 625, "id": 7})

        def przerwij(kontekst):
            sk.podkrok(stan, kontekst.ident_kroku, "Filtr faktów")
            signal.raise_signal(signal.SIGINT)

        with blokada(p.kon["sciezki.stan_db"]), self.assertRaises(KeyboardInterrupt):
            p._krok(k, "nowa próba", "weryfikacja", przerwij)

        self.assertEqual(len(stan.kroki_oferty(625, 7)), 1)
        sk.sprawdz_plik(p.kon)
        sk.sprawdz_plik(p.kon)

        kroki = stan.kroki_oferty(625, 7)
        self.assertEqual(len(kroki), 2)
        wynik = kroki[-1]
        self.assertEqual(wynik["bieg"], "nowa próba")
        self.assertEqual(wynik["wynik"], "stop")
        self.assertEqual(wynik["powod"], "Proces potoku został przerwany")
        self.assertGreaterEqual(wynik["czas_s"], 0)
        self.assertIsNone(sk.biezacy(stan, 625, 7))
        self.assertEqual(stan.stan_wiersza(625, 7), st.ZATRZYMANA)

    def test_sprzatanie_przerwanego_biegu(self):
        p, stan, _ = ab.zbuduj(test=self)
        stan.przejdz(625, 7, st.ZWIAD, "automat")
        stan.przejdz(625, 7, st.CV_W_TOKU, "automat")
        stan.zapisz_krok(
            625,
            7,
            {
                "bieg": "b",
                "krok": "research",
                "poczatek": "t",
                "czas_s": 1,
                "wynik": "ok",
            },
        )
        self.assertEqual(p.sprzatnij(), [(625, 7)])
        a = stan.aplikacja(625, 7)
        self.assertEqual(
            (a["stan"], a["powod"]), (st.ZATRZYMANA, "bieg przerwany na kroku research")
        )

    def test_druga_blokada_odmawia(self):
        with tempfile.TemporaryDirectory() as t:
            db = str(Path(t) / "stan.db")
            pierwsza = blokada(db)
            self.assertIsNotNone(pierwsza)
            self.assertIsNone(blokada(db))
            pierwsza.close()
            trzecia = blokada(db)
            self.assertIsNotNone(trzecia)
            trzecia.close()

    def test_tylko_oferty_wybrane(self):
        p, stan, _ = ab.zbuduj(test=self)
        stan.db.execute("UPDATE aplikacje SET stan='CV_GOTOWE'")
        self.assertEqual(p.przetworz(625, 7), st.CV_GOTOWE)
        self.assertEqual(p.brama.wywolania, [])

    def test_zly_wynik_kroku_odmowa(self):
        s = st.Stan(":memory:")
        with self.assertRaises(ValueError):
            s.zapisz_krok(
                1,
                1,
                {
                    "bieg": "b",
                    "krok": "x",
                    "poczatek": "t",
                    "czas_s": 0,
                    "wynik": "dobrze",
                },
            )


class TestBrama(unittest.TestCase):
    def model(self, blad=None):
        class Blad(RuntimeError):
            pass

        m = types.SimpleNamespace(
            RODZAJE={}, BladModelu=Blad, skonfiguruj=lambda u: setattr(m, "ust", u)
        )

        def zapytaj_model(
            system,
            tresc,
            model=None,
            wysilek=None,
            prob=4,
            rodzaj="",
            log=None,
            timeout=None,
        ):
            m.RODZAJE[rodzaj] = {"we": 10, "wy": 5, "usd": 0.5}
            m.ostatni = {
                "model": model,
                "wysilek": wysilek,
                "timeout": timeout,
                "prob": prob,
            }
            if blad:
                raise Blad(blad)
            return '```json\n{"a": 1}\n```'

        m.zapytaj_model = zapytaj_model
        return m

    def test_uzycie_wywolania_i_ustawienia(self):
        m = self.model()
        b = brama.Brama(pomoc.kon(2), model=m)
        tekst, uz = b.zapytaj("cv", "s", "t", "claude-opus-5-5", 1200)
        self.assertEqual(brama.wyciag_json(tekst), {"a": 1})
        self.assertEqual((uz["usd"], uz["we"], uz["we_cache_odczyt"]), (0.5, 10, 0))
        self.assertEqual(
            m.ostatni,
            {
                "model": "claude-opus-5-5",
                "wysilek": "medium",
                "timeout": 1200,
                "prob": 1,
            },
        )
        self.assertEqual(m.ust["dostawca"], "claude-cli")

    def test_blad_modelu_niesie_uzycie(self):
        b = brama.Brama(pomoc.kon(2), model=self.model("padł"))
        with self.assertRaises(b.BladModelu) as e:
            b.zapytaj("cv", "s", "t", "m", 10)
        self.assertEqual(e.exception.uzycie["usd"], 0.5)

    def test_wyciag_json_bez_obiektu(self):
        with self.assertRaises(brama.BladOdpowiedzi):
            brama.wyciag_json("nie wiem")


class TestMagazynPonowienie(unittest.TestCase):
    def magazyn(self, bledy):
        licznik = {"n": 0}

        def otworz(metoda, url, dane, naglowki):
            licznik["n"] += 1
            if licznik["n"] <= bledy:
                raise OSError("timed out")
            return {
                "id": 7,
                "Status aplikacji": "",
                "Job Description": "opis",
                "Work Mode": [{"value": "zdalna"}],
            }

        m = Magazyn(pomoc.kon(2), otworz=otworz)
        m.przerwy = []
        m.czekaj = m.przerwy.append
        return m, licznik

    def test_dwie_porazki_trzecia_proba_przechodzi(self):
        m, licznik = self.magazyn(2)
        w = m.wiersz(625, 7)
        self.assertEqual((licznik["n"], m.przerwy), (3, [5, 15]))
        self.assertEqual(
            (w["opis"], w["work_mode"], w["status"]), ("opis", "zdalna", "")
        )

    def test_trzy_porazki_to_blad(self):
        m, licznik = self.magazyn(3)
        with self.assertRaises(BladMagazynu):
            m.status(625, 7)
        self.assertEqual(licznik["n"], 3)


class TestKonfiguracjaPotoku(unittest.TestCase):
    def dane(self, **potok):
        d = {
            "poziom": 2,
            "baserow": {"url": "u", "tabele": [625]},
            "sciezki": {"wyniki": "/w"},
            "strona": {"bind": "127.0.0.1", "port": 1, "token": "a" * 24},
        }
        if potok:
            d["potok"] = potok
        return d

    def test_domyslne(self):
        w = sprawdz(self.dane())
        self.assertEqual(
            (w["potok"]["rundy_poprawek"], w["potok"]["auto_odrzut_zapis"]), (2, True)
        )
        self.assertEqual(w["modele"]["research"], "claude-sonnet-5-5")
        self.assertTrue(Path(w["sciezki"]["repo"], "automat").is_dir())

    def test_zle_wartosci(self):
        for zle in (
            {"min_wolna_pamiec_mb": 0},
            {"max_obciazenie": "duże"},
            {"rundy_poprawek": 9},
            {"auto_odrzut_zapis": "tak"},
        ):
            with self.assertRaises(BladKonfiguracji, msg=str(zle)):
                sprawdz(self.dane(**zle))

    def test_stary_automat_toml_z_wycofanymi_limitami_wczytuje_sie_bez_bledu(self):
        w = sprawdz(
            self.dane(
                limit_kroku_s=31536000,
                limit_oferty_s=31536000,
                limity={"research": 31536000, "filtr": 0, "cv": -1},
            )
        )
        self.assertEqual(w["potok"]["rundy_poprawek"], 2)
        self.assertNotIn("limit_kroku_s", sprawdz(self.dane())["potok"])
        self.assertNotIn("limit_oferty_s", sprawdz(self.dane())["potok"])
        self.assertNotIn("limity", sprawdz(self.dane())["potok"])


if __name__ == "__main__":
    unittest.main()


class TestKolejkaPoziomu2(unittest.TestCase):
    def test_poziom_2_kolejka_dnia_na_wybrana(self):
        from automat import uruchom, wybor

        for poziom, oczekiwany in ((1, st.NOWA), (2, st.WYBRANA)):
            s = st.Stan(":memory:", poziom)
            o = pomoc.oferta(id=11)
            uruchom.zapisz_wynik(s, wybor.wybierz([o], [], [], pomoc.kon(poziom), None, pomoc.DZIS, 0))
            self.assertEqual(s.stan_wiersza(625, 11), oczekiwany, f"poziom {poziom}")
