"""Logowanie z panelu: tryby `--start` i `--sprawdz` polecenia logowania, zapis stanu sesji (sesje.json) i zapis po wygaśnięciu w biegu wysyłki."""

import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import KANDYDAT, AtrapaBramyAgenta, AtrapaKlienta, teczka
from test_chrome_logowanie import (
    FEED,
    SESJA,
    STRONA_LOGOWANIA,
    AtrapaChrome,
    konfiguracja,
)
from test_przebieg_wysylki import ASHBY, agent_wypelnia, kon
from test_sesja_przebieg import (
    NIEZALOGOWANY,
    OGLOSZENIE,
    ZALOGOWANY,
    AtrapaZSesja,
)
from test_sesja_przebieg import SESJA as SESJA_ASHBY

from automat import blokada
from automat import chrome_logowanie as cl
from automat import narzedzia_agenta as na
from automat import sesje_portali as sesje
from automat.chrome_start import BladChrome
from automat.konfiguracja import System
from automat.przebieg_wysylki import Przebieg


def uruchom(kon_, chrome, tryb, spij=lambda _s: None, nazwa="linkedin"):
    wyjscie = []
    kod = cl.zaloguj(
        kon_,
        nazwa,
        wejscie=lambda: "",
        fabryka=lambda _u: chrome,
        spij=spij,
        wypisz=wyjscie.append,
        tryb=tryb,
    )
    return kod, " | ".join(wyjscie)


class Podstawa(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.stan = Path(t.name)
        self.znacznik = sesje.znacznik(self.stan, "linkedin")

    def wpis(self, system="linkedin"):
        return sesje.wczytaj(self.stan).get(system, {})

    def spij_ze_znacznikiem(self, po):
        """Zegar atrapy: po `po` odpytaniach (spij(2)) „panel” kładzie znacznik; reszta wywołań (spij(1)) nic nie robi."""
        licznik = {"n": 0}

        def spij(sekundy):
            if sekundy == cl.CO_S:
                licznik["n"] += 1
                if licznik["n"] == po:
                    self.znacznik.touch()

        return spij


class TestStart(Podstawa):
    def test_znacznik_i_zywa_sesja_to_zalogowane(self):
        c = AtrapaChrome({SESJA: FEED})
        kod, tekst = uruchom(
            konfiguracja(self.stan), c, "start", self.spij_ze_znacznikiem(3)
        )
        self.assertEqual(kod, 0, tekst)
        self.assertEqual(self.wpis()["stan"], sesje.ZALOGOWANE)
        self.assertEqual(
            c.wywolania, [("otworz", "https://www.linkedin.com/login"), ("idz", SESJA)]
        )
        self.assertTrue(c.sprzatniete)
        self.assertFalse(
            self.znacznik.exists(), "znacznik zostaje usunięty po logowaniu"
        )

    def test_znacznik_i_ekran_logowania_to_niezalogowane_z_powodem(self):
        kod, _ = uruchom(
            konfiguracja(self.stan),
            AtrapaChrome({SESJA: STRONA_LOGOWANIA}),
            "start",
            self.spij_ze_znacznikiem(1),
        )
        self.assertEqual(kod, 1)
        self.assertEqual(self.wpis()["stan"], sesje.NIEZALOGOWANE)
        self.assertIn("wygasła", self.wpis()["powod"])

    def test_limit_bez_znacznika_to_nie_dokonczono(self):
        kon_ = konfiguracja(self.stan)
        kon_.dane["przegladarka"]["limit_logowania_s"] = 6
        spij = mock.Mock()
        c = AtrapaChrome({SESJA: FEED})
        kod, tekst = uruchom(kon_, c, "start", spij)
        self.assertEqual(kod, 1)
        self.assertEqual(self.wpis()["stan"], sesje.NIE_DOKONCZONO)
        self.assertIn("Gotowe", self.wpis()["powod"])
        self.assertEqual(
            [w.args for w in spij.call_args_list].count((cl.CO_S,)), 3
        )  # 6 s przy odpytywaniu co 2 s
        self.assertTrue(c.sprzatniete)
        self.assertIn("nie dokończono", tekst)

    def test_domyslny_limit_to_900_s_a_zla_wartosc_go_nie_zmienia(self):
        kon_ = konfiguracja(self.stan)
        self.assertEqual(cl.limit_logowania(kon_), 900)
        for zle in (0, -5, "dużo", True):
            kon_.dane["przegladarka"]["limit_logowania_s"] = zle
            self.assertEqual(cl.limit_logowania(kon_), 900, zle)

    def test_w_trakcie_czekania_stan_to_logowanie_trwa_i_stary_znacznik_nie_konczy_logowania(
        self,
    ):
        self.znacznik.touch()  # zostało po poprzednim logowaniu
        widziane = []

        def spij(sekundy):
            if sekundy == cl.CO_S:
                widziane.append(self.wpis().get("stan"))
                if len(widziane) == 2:
                    self.znacznik.touch()

        uruchom(konfiguracja(self.stan), AtrapaChrome({SESJA: FEED}), "start", spij)
        self.assertEqual(
            widziane, [sesje.LOGOWANIE_TRWA, sesje.LOGOWANIE_TRWA]
        )  # stary znacznik skasowany na starcie

    def test_blokada_zwolniona_po_logowaniu(self):
        uruchom(
            konfiguracja(self.stan),
            AtrapaChrome({SESJA: FEED}),
            "start",
            self.spij_ze_znacznikiem(1),
        )
        zamek = blokada.zajmij(self.stan / "wysylka.lock")
        self.assertIsNotNone(zamek)
        zamek.close()

    def test_chrome_nie_wystartowal_to_nie_dokonczono_z_powodem(self):
        def fabryka(_u):
            raise BladChrome("profil zajęty przez inny Chrome")

        kod = cl.zaloguj(
            konfiguracja(self.stan),
            "linkedin",
            fabryka=fabryka,
            wypisz=lambda _t: None,
            tryb="start",
        )
        self.assertEqual(kod, 1)
        self.assertEqual(self.wpis()["stan"], sesje.NIE_DOKONCZONO)
        self.assertIn("profil zajęty", self.wpis()["powod"])


class TestSprawdz(Podstawa):
    def test_zywa_sesja_zapisuje_zalogowane_i_zamyka_chrome(self):
        c = AtrapaChrome({SESJA: FEED})
        kod, tekst = uruchom(konfiguracja(self.stan), c, "sprawdz")
        self.assertEqual(kod, 0, tekst)
        self.assertEqual(self.wpis()["stan"], sesje.ZALOGOWANE)
        self.assertEqual(
            c.wywolania, [("otworz", SESJA), ("idz", SESJA)]
        )  # najpierw karta (świeży Chrome jej nie ma), potem sprawdzenie; bez strony logowania
        self.assertTrue(c.sprzatniete)

    def test_ekran_logowania_zapisuje_niezalogowane(self):
        kod, _ = uruchom(
            konfiguracja(self.stan), AtrapaChrome({SESJA: STRONA_LOGOWANIA}), "sprawdz"
        )
        self.assertEqual(kod, 1)
        self.assertEqual(self.wpis()["stan"], sesje.NIEZALOGOWANE)

    def test_bez_adresu_sprawdzenia_ocenia_strone_logowania_a_nie_pusta_karte(self):
        c = AtrapaChrome({"https://www.linkedin.com/login": FEED})
        kod, tekst = uruchom(konfiguracja(self.stan, sesja=""), c, "sprawdz")
        self.assertEqual(kod, 0, tekst)
        self.assertEqual(c.wywolania, [("otworz", "https://www.linkedin.com/login")])

    def test_blad_chrome_nie_zmienia_stanu_sesji_tylko_dopisuje_blad(self):
        sesje.zapisz(self.stan, "linkedin", sesje.ZALOGOWANE)
        przed = self.wpis()
        c = AtrapaChrome({}, blad_otworz=BladChrome("karta zniknęła"))
        kod, _ = uruchom(konfiguracja(self.stan, sesja=""), c, "sprawdz")
        self.assertEqual(kod, 1)
        wpis = self.wpis()
        self.assertEqual(wpis["stan"], sesje.ZALOGOWANE)
        self.assertNotEqual(wpis["stan"], sesje.NIEZALOGOWANE)
        self.assertEqual({k: wpis[k] for k in przed}, przed)  # stan, czas i powód bez zmian
        self.assertIn("karta zniknęła", wpis["blad"])
        self.assertTrue(c.sprzatniete)

    def test_chrome_nie_wystartowal_w_sprawdz_po_zalogowane_zostaje_zalogowane(self):
        sesje.zapisz(self.stan, "linkedin", sesje.ZALOGOWANE)

        def fabryka(_u):
            raise BladChrome("profil zajęty przez inny Chrome")

        kod = cl.zaloguj(konfiguracja(self.stan), "linkedin", fabryka=fabryka, wypisz=lambda _t: None, tryb="sprawdz")
        self.assertEqual(kod, 1)
        self.assertEqual(self.wpis()["stan"], sesje.ZALOGOWANE)
        self.assertIn("profil zajęty", self.wpis()["blad"])

    def test_blad_bez_wczesniejszego_stanu_nie_tworzy_werdyktu_i_udane_sprawdzenie_kasuje_blad(self):
        uruchom(konfiguracja(self.stan), AtrapaChrome({}, blad_otworz=BladChrome("brak sieci")), "sprawdz")
        self.assertNotIn("stan", self.wpis())
        self.assertIn("brak sieci", self.wpis()["blad"])
        uruchom(konfiguracja(self.stan), AtrapaChrome({SESJA: FEED}), "sprawdz")
        self.assertEqual(self.wpis()["stan"], sesje.ZALOGOWANE)
        self.assertNotIn("blad", self.wpis())

    def test_atrapa_odmawia_idz_i_js_przed_pierwszym_otworz(self):
        c = AtrapaChrome({SESJA: FEED})
        for dzialanie in (lambda: c.idz(SESJA), c.czy_laduje, lambda: c.js("x")):
            with self.assertRaises(BladChrome):
                dzialanie()


class TestZajetaBlokada(Podstawa):
    def test_kod_2_stan_bez_zmian_i_chrome_nie_startuje(self):
        sesje.zapisz(self.stan, "linkedin", sesje.ZALOGOWANE)
        przed = self.wpis()
        zamek = blokada.zajmij(self.stan / "wysylka.lock")
        try:
            for tryb in ("start", "sprawdz", "enter"):
                fabryka = mock.Mock()
                kod = cl.zaloguj(
                    konfiguracja(self.stan),
                    "linkedin",
                    fabryka=fabryka,
                    wypisz=lambda _t: None,
                    tryb=tryb,
                )
                self.assertEqual(kod, 2, tryb)
                fabryka.assert_not_called()
        finally:
            zamek.close()
        self.assertEqual(self.wpis(), przed)


class TestEnterZapisujeStan(Podstawa):
    def test_enter_zapisuje_zalogowane_i_niezalogowane(self):
        kod, _ = uruchom(konfiguracja(self.stan), AtrapaChrome({SESJA: FEED}), "enter")
        self.assertEqual((kod, self.wpis()["stan"]), (0, sesje.ZALOGOWANE))
        kod, _ = uruchom(
            konfiguracja(self.stan), AtrapaChrome({SESJA: STRONA_LOGOWANIA}), "enter"
        )
        self.assertEqual((kod, self.wpis()["stan"]), (1, sesje.NIEZALOGOWANE))

    def test_przerwanie_enterem_to_nie_dokonczono(self):
        def wejscie():
            raise EOFError

        cl.zaloguj(
            konfiguracja(self.stan),
            "linkedin",
            wejscie=wejscie,
            fabryka=lambda _u: AtrapaChrome({}),
            wypisz=lambda _t: None,
        )
        self.assertEqual(self.wpis()["stan"], sesje.NIE_DOKONCZONO)


class TestPlikStanu(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.stan = Path(t.name) / "jeszcze" / "nie-ma"

    def test_zapis_tworzy_katalog_i_zachowuje_inne_systemy(self):
        sesje.zapisz(self.stan, "pracuj", sesje.ZALOGOWANE)
        sesje.zapisz(self.stan, "linkedin", sesje.NIEZALOGOWANE, "powód")
        dane = json.loads((self.stan / "sesje.json").read_text(encoding="utf-8"))
        self.assertEqual(set(dane), {"pracuj", "linkedin"})
        self.assertEqual(dane["linkedin"]["powod"], "powód")
        self.assertRegex(dane["pracuj"]["czas"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")

    def test_zapis_jest_atomowy_przez_plik_tymczasowy_i_podmiane(self):
        sesje.zapisz(self.stan, "pracuj", sesje.ZALOGOWANE)
        with mock.patch.object(sesje.os, "replace", side_effect=OSError("dysk")), self.assertRaises(OSError):
            sesje.zapisz(self.stan, "pracuj", sesje.NIEZALOGOWANE)
        self.assertEqual(
            sesje.wczytaj(self.stan)["pracuj"]["stan"], sesje.ZALOGOWANE
        )  # stary plik cały, nie ucięty
        with mock.patch.object(sesje.os, "replace", wraps=sesje.os.replace) as podmiana:
            sesje.zapisz(self.stan, "pracuj", sesje.NIEZALOGOWANE)
        zrodlo, cel = podmiana.call_args.args
        self.assertEqual(Path(cel), self.stan / "sesje.json")
        self.assertNotEqual(Path(zrodlo), Path(cel))
        self.assertEqual(
            sorted(p.name for p in self.stan.iterdir()), ["sesje.json"]
        )  # po zapisie nie zostaje plik tymczasowy

    def test_uszkodzony_plik_to_pusty_stan_a_nieznany_stan_to_blad(self):
        self.stan.mkdir(parents=True)
        (self.stan / "sesje.json").write_text("{nie json", encoding="utf-8")
        self.assertEqual(sesje.wczytaj(self.stan), {})
        with self.assertRaises(ValueError):
            sesje.zapisz(self.stan, "pracuj", "dziwny")

    def test_logowanie_trwa_bez_zywego_procesu_po_limicie_to_nie_dokonczono(self):
        sesje.zapisz(self.stan, "pracuj", sesje.LOGOWANIE_TRWA)
        wpis = sesje.wczytaj(self.stan)["pracuj"]
        pozniej = datetime.datetime.fromisoformat(wpis["czas"]) + datetime.timedelta(
            seconds=900 + sesje.ZAPAS_S + 1
        )
        self.assertEqual(
            sesje.aktualny(wpis, 900, pozniej)["stan"], sesje.NIE_DOKONCZONO
        )
        self.assertEqual(sesje.aktualny(wpis, 900)["stan"], sesje.LOGOWANIE_TRWA)


class TestBiegZapisujeWygasniecie(Podstawa):
    def bieg(self, strony, z_katalogiem=True):
        s = AtrapaZSesja(strony)
        d = agent_wypelnia()
        d.safari = s
        k = kon()
        if z_katalogiem:
            k.dane["sciezki"]["stan"] = str(self.stan)
        k.systemy["ashby"] = System(
            **{**ASHBY.__dict__, "adres_sprawdzenia_sesji": SESJA_ASHBY}
        )
        p = Przebieg(
            k,
            {"id": 3, "tab": 625, "wiersz": 7, "tryb": "proba"},
            teczka(list_=False, kanal=OGLOSZENIE, test=self),
            s,
            AtrapaBramyAgenta(d),
            AtrapaKlienta(),
            KANDYDAT,
            spij=lambda _s: None,
        )
        with mock.patch.object(na.time, "sleep"):
            return p.uruchom()

    def test_wygasla_sesja_zapisuje_niezalogowane(self):
        _stan, powod, _w = self.bieg({SESJA_ASHBY: NIEZALOGOWANY})
        wpis = self.wpis("ashby")
        self.assertEqual(wpis["stan"], sesje.NIEZALOGOWANE)
        self.assertIn("sesja ashby wygasła", wpis["powod"])
        self.assertIn("sesja ashby wygasła", powod)

    def test_zywa_sesja_nie_zapisuje_nic(self):
        self.bieg({SESJA_ASHBY: ZALOGOWANY})
        self.assertEqual(sesje.wczytaj(self.stan), {})

    def test_brak_katalogu_stanu_w_konfiguracji_nie_psuje_biegu(self):
        _stan, powod, _w = self.bieg({SESJA_ASHBY: NIEZALOGOWANY}, z_katalogiem=False)
        self.assertIn("sesja ashby wygasła", powod)


class TestUruchomWTle(Podstawa):
    def test_proces_odlaczony_z_wyjsciem_do_dziennika(self):
        popen = mock.Mock()
        sesje.uruchom_w_tle(
            "/repo", "/konf/wysylka-mac.toml", "pracuj", "start", self.stan, popen=popen
        )
        argumenty = popen.call_args
        self.assertEqual(
            argumenty.args[0][1:],
            [
                "-m",
                "automat.chrome_logowanie",
                "--config",
                "/konf/wysylka-mac.toml",
                "--system",
                "pracuj",
                "--start",
            ],
        )
        self.assertTrue(argumenty.kwargs["start_new_session"])
        self.assertEqual(argumenty.kwargs["cwd"], "/repo")
        self.assertTrue((self.stan / "logowanie-pracuj.log").exists())

    def test_nieznany_tryb_to_blad(self):
        with self.assertRaises(ValueError):
            sesje.uruchom_w_tle(
                "/repo", "/k", "pracuj", "enter", self.stan, popen=mock.Mock()
            )


class TestPolecenie(unittest.TestCase):
    def test_start_i_sprawdz_wykluczaja_sie(self):
        with self.assertRaises(SystemExit):
            cl.main(["--system", "x", "--start", "--sprawdz"])


if __name__ == "__main__":
    unittest.main()
