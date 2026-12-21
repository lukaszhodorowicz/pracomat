"""Polecenie logowania w Chrome (faza 2): blokada, sprawdzenie sesji po Enterze, czyste wyjście, Origin w CDP, wzór systemów."""

import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import blokada
from automat import chrome_logowanie as cl
from automat import safari_js as sj
from automat.chrome import Chrome
from automat.chrome_start import BladChrome
from automat.konfiguracja import Konfiguracja, System, wczytaj_systemy

LOGOWANIE = "https://www.linkedin.com/login"
SESJA = "https://www.linkedin.com/feed/"
FEED = {
    "adres": SESJA,
    "tytul": "Kanał informacji | LinkedIn",
    "haslo": False,
    "bledy": [],
    "captcha": [],
    "pola": [],
    "przyciski": [],
}
STRONA_LOGOWANIA = {**FEED, "adres": LOGOWANIE, "tytul": "Zaloguj się", "haslo": True}
CLOUDFLARE = {**FEED, "adres": "https://www.pracuj.pl/", "tytul": "Cierpliwości..."}


class AtrapaChrome:
    """Chrome w pamięci: strona zależy od adresu; zapisuje wywołania i czyste wyjście."""

    def __init__(self, strony, start="about:blank", blad_otworz=None):
        self.strony, self.adres_biezacy, self.wywolania = strony, start, []
        self.blad_otworz, self.sprzatniete, self.karta = blad_otworz, False, False

    def _karta(self):
        """Jak prawdziwy `Chrome` zaraz po `uruchom`: `okno=None`, więc `idz`, `czy_laduje` i `js` działają dopiero po `otworz`."""
        if not self.karta:
            raise BladChrome("okno biegu nie jest otwarte")

    def otworz(self, adres):
        self.wywolania.append(("otworz", adres))
        if self.blad_otworz:
            raise self.blad_otworz
        self.adres_biezacy, self.karta = adres, True

    def idz(self, adres):
        self._karta()
        self.wywolania.append(("idz", adres))
        self.adres_biezacy = adres

    def czy_laduje(self):
        self._karta()
        return False

    def js(self, kod):
        self._karta()
        strona = self.strony.get(self.adres_biezacy, FEED)
        if kod == sj.SPIS:
            return strona
        if kod == sj.TEKST:
            return {"adres": strona["adres"], "tekst": strona.get("tekst", "")}
        raise AssertionError(kod[:40])

    def sprzatnij(self):
        self.sprzatniete = True


def konfiguracja(stan, rodzaj="chrome", sesja=SESJA):
    systemy = {
        "linkedin": System(
            "linkedin",
            ("linkedin.com",),
            adres_logowania=LOGOWANIE,
            adres_sprawdzenia_sesji=sesja,
        ),
        "bez": System("bez", ("example.test",)),
    }
    dane = {
        "przegladarka": {"rodzaj": rodzaj, "program": "chrome", "profil": "p"},
        "sciezki": {"stan": str(stan)},
    }
    return Konfiguracja(dane, systemy)


def zaloguj(kon, chrome, nazwa="linkedin"):
    wyjscie = []
    kod = cl.zaloguj(
        kon,
        nazwa,
        wejscie=lambda: "",
        fabryka=lambda _u: chrome,
        spij=lambda _s: None,
        wypisz=wyjscie.append,
    )
    return kod, " | ".join(wyjscie)


class TestLogowanie(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.stan = Path(t.name)

    def test_sesja_zyje_po_enterze_kod_0_i_chrome_zamkniety(self):
        c = AtrapaChrome({SESJA: FEED})
        kod, tekst = zaloguj(konfiguracja(self.stan), c)
        self.assertEqual(kod, 0, tekst)
        self.assertIn("sesja linkedin: zalogowana", tekst)
        self.assertEqual(
            c.wywolania, [("otworz", LOGOWANIE), ("idz", SESJA)]
        )  # strona logowania, potem sprawdzenie sesji
        self.assertTrue(c.sprzatniete)

    def test_ekran_logowania_po_enterze_to_brak_sesji(self):
        c = AtrapaChrome({SESJA: STRONA_LOGOWANIA})
        kod, tekst = zaloguj(konfiguracja(self.stan), c)
        self.assertEqual(kod, 1)
        self.assertIn("NIEzalogowana", tekst)
        self.assertIn("wygasła", tekst)
        self.assertTrue(c.sprzatniete)

    def test_odmowa_portalu_po_enterze_to_kod_1_z_powodem(self):
        c = AtrapaChrome({SESJA: CLOUDFLARE})
        kod, tekst = zaloguj(konfiguracja(self.stan), c)
        self.assertEqual(kod, 1)
        self.assertIn("portal odrzucił połączenie", tekst)

    def test_bez_adresu_sprawdzenia_ocenia_strone_okna(self):
        """pracuj.pl: adres_sprawdzenia_sesji puste, więc bez przejścia (idz) ocenia stronę, na której zostało okno."""
        c = AtrapaChrome({LOGOWANIE: FEED}, start=LOGOWANIE)
        kod, tekst = zaloguj(konfiguracja(self.stan, sesja=""), c)
        self.assertEqual(kod, 0, tekst)
        self.assertNotIn("idz", [w[0] for w in c.wywolania])

    def test_inny_bieg_trzyma_blokade_kod_2_i_chrome_nie_startuje(self):
        zamek = blokada.zajmij(self.stan / "wysylka.lock")
        try:
            fabryka = mock.Mock()
            wyjscie = []
            kod = cl.zaloguj(
                konfiguracja(self.stan),
                "linkedin",
                fabryka=fabryka,
                wypisz=wyjscie.append,
            )
        finally:
            zamek.close()
        self.assertEqual(kod, 2)
        self.assertIn("inny bieg wysyłki trwa", wyjscie[0])
        fabryka.assert_not_called()

    def test_blokada_zwolniona_po_logowaniu(self):
        zaloguj(konfiguracja(self.stan), AtrapaChrome({SESJA: FEED}))
        zamek = blokada.zajmij(self.stan / "wysylka.lock")
        self.assertIsNotNone(zamek)
        zamek.close()

    def test_chrome_nie_wystartowal_kod_1_i_blokada_zwolniona(self):
        wyjscie = []

        def fabryka(_u):
            raise BladChrome("profil zajęty przez inny Chrome")

        kod = cl.zaloguj(
            konfiguracja(self.stan), "linkedin", fabryka=fabryka, wypisz=wyjscie.append
        )
        self.assertEqual(kod, 1)
        self.assertIn("profil zajęty", wyjscie[0])
        zamek = blokada.zajmij(self.stan / "wysylka.lock")
        self.assertIsNotNone(zamek)
        zamek.close()

    def test_blad_chrome_w_trakcie_to_kod_1_ale_chrome_posprzatany(self):
        c = AtrapaChrome({}, blad_otworz=BladChrome("karta zniknęła"))
        kod, tekst = zaloguj(konfiguracja(self.stan), c)
        self.assertEqual(kod, 1)
        self.assertIn("przerwane", tekst)
        self.assertTrue(c.sprzatniete)

    def test_zle_ustawienia_nic_nie_uruchamiaja(self):
        for kon, nazwa in (
            (konfiguracja(self.stan, rodzaj="safari"), "linkedin"),
            (konfiguracja(self.stan), "bez"),
            (konfiguracja(self.stan), "nie-ma"),
        ):
            fabryka = mock.Mock()
            self.assertEqual(
                cl.zaloguj(kon, nazwa, fabryka=fabryka, wypisz=lambda _t: None),
                1,
                nazwa,
            )
            fabryka.assert_not_called()


class TestPolecenie(unittest.TestCase):
    def test_help_dziala(self):
        w = subprocess.run(
            [sys.executable, "-m", "automat.chrome_logowanie", "--help"],
            cwd=pomoc.KORZEN,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(w.returncode, 0, w.stderr)
        self.assertIn("--system", w.stdout)

    def test_system_jest_wymagany(self):
        w = subprocess.run(
            [sys.executable, "-m", "automat.chrome_logowanie"],
            cwd=pomoc.KORZEN,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(w.returncode, 0)


class TestOriginWCdp(unittest.TestCase):
    """Chrome 155 odrzuca websocket z nagłówkiem Origin (403): gniazdo musi być otwarte z suppress_origin=True."""

    def test_gniazdo_bez_nagłówka_origin(self):
        wywolania = []

        class Gniazdo:
            def send(self, tekst):
                wywolania.append(("send", tekst))

            def recv(self):
                return '{"id": 1, "result": {"result": {"value": "ok"}}}'

            def close(self):
                pass

        def create_connection(url, **kw):
            wywolania.append(("connect", url, kw))
            return Gniazdo()

        atrapa = types.SimpleNamespace(
            create_connection=create_connection,
            WebSocketException=type("WebSocketException", (Exception,), {}),
            WebSocketConnectionClosedException=type("Zamkniete", (Exception,), {}),
        )
        c = Chrome(4321, "KARTA1", http=lambda m, s: {}, spij=lambda _s: None)
        with mock.patch.dict(sys.modules, {"websocket": atrapa}):
            c.cdp("Runtime.evaluate", {"expression": "1"})
        polaczenie = next(w for w in wywolania if w[0] == "connect")
        self.assertTrue(polaczenie[2].get("suppress_origin"))
        self.assertEqual(polaczenie[1], "ws://127.0.0.1:4321/devtools/page/KARTA1")


class TestWzorSystemow(unittest.TestCase):
    def setUp(self):
        self.systemy = wczytaj_systemy(
            pomoc.KORZEN / "config" / "przyklad" / "systemy.toml"
        )

    def test_adresy_ze_zwiadu_08_11(self):
        self.assertEqual(
            self.systemy["linkedin"].adres_logowania, "https://www.linkedin.com/login"
        )
        self.assertEqual(
            self.systemy["linkedin"].adres_sprawdzenia_sesji,
            "https://www.linkedin.com/feed/",
        )
        self.assertEqual(
            self.systemy["pracuj"].adres_logowania, "https://www.pracuj.pl/logowanie"
        )

    def test_pracuj_bez_adresu_sprawdzenia_sesji_bo_niezmierzony(self):
        self.assertEqual(self.systemy["pracuj"].adres_sprawdzenia_sesji, "")

    def test_systemy_bez_pol_maja_puste_adresy(self):
        self.assertEqual(
            (
                self.systemy["ashby"].adres_logowania,
                self.systemy["ashby"].adres_sprawdzenia_sesji,
            ),
            ("", ""),
        )


if __name__ == "__main__":
    unittest.main()
