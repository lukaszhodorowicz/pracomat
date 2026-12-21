"""Sprawdzenie sesji i odmowy portalu w przebiegu wysyłki (faza 2): zatrzymanie z powodem, zanim agent z modelem ruszy."""

import tempfile
import unittest
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import (
    KANDYDAT,
    AtrapaBramyAgenta,
    AtrapaKlienta,
    AtrapaSafari,
    teczka,
)
from automat import narzedzia_agenta as na
from automat import stan as st
from automat.konfiguracja import System
from automat.przebieg_wysylki import Przebieg
from test_przebieg_wysylki import ASHBY, agent_wypelnia, kon, strona

SESJA = "https://jobs.ashbyhq.com/konto"
OGLOSZENIE = "https://jobs.ashbyhq.com/alfa/1"
CLOUDFLARE_TRESC = "Przeprowadzanie weryfikacji zabezpieczeń. Ta witryna jest chroniona przed złośliwymi botami. Dzięki Cloudflare"
ZALOGOWANY = {
    "adres": SESJA,
    "tekst": "Twoje konto",
    "pola": [],
    "przyciski": [],
    "tytul": "Konto",
}
NIEZALOGOWANY = {
    "adres": "https://jobs.ashbyhq.com/login",
    "tekst": "Zaloguj się",
    "pola": [],
    "przyciski": [],
    "haslo": True,
}
CLOUDFLARE = {
    "adres": SESJA,
    "tekst": CLOUDFLARE_TRESC,
    "pola": [],
    "przyciski": [],
    "tytul": "Cierpliwości...",
}


class AtrapaZSesja(AtrapaSafari):
    """Safari w pamięci z wieloma stronami: `otworz` i `idz` ładują stronę o podanym adresie (brak = ogłoszenie)."""

    def __init__(self, strony):
        super().__init__(strona())
        self.ogloszenie, self.strony = dict(self.strona), strony

    def _ladunek(self, adres):
        self.strona = (
            {**self.ogloszenie, **self.strony.get(adres, {})}
            if adres in self.strony
            else dict(self.ogloszenie)
        )

    def otworz(self, adres):
        self._ladunek(adres)
        return super().otworz(adres)

    def idz(self, adres):
        self.wywolania.append(("idz", adres))
        self._ladunek(adres)


def bieg(strony, sprawdzenie_sesji=SESJA, kanal=OGLOSZENIE):
    s = AtrapaZSesja(strony)
    d = agent_wypelnia()
    d.safari = s
    k = kon()
    k.systemy["ashby"] = System(
        **{**ASHBY.__dict__, "adres_sprawdzenia_sesji": sprawdzenie_sesji}
    )
    brama = AtrapaBramyAgenta(d)
    with tempfile.TemporaryDirectory() as kat:
        p = Przebieg(
            k,
            {"id": 3, "tab": 625, "wiersz": 7, "tryb": "proba"},
            teczka(list_=False, kanal=kanal, katalog=kat),
            s,
            brama,
            AtrapaKlienta(),
            KANDYDAT,
            spij=lambda _s: None,
        )
        with mock.patch.object(na.time, "sleep"):
            stan, powod, wynik = p.uruchom()
    return stan, powod, wynik, brama, s


class TestSesjaWPrzebiegu(unittest.TestCase):
    def test_zalogowany_sprawdza_sesje_potem_idzie_do_ogloszenia(self):
        stan, powod, _w, brama, s = bieg({SESJA: ZALOGOWANY})
        self.assertEqual(stan, st.PROBA, powod)
        kroki = [w for w in s.wywolania if w[0] in ("otworz", "idz")]
        self.assertEqual(kroki, [("otworz", SESJA), ("idz", OGLOSZENIE)])
        self.assertEqual(len(brama.wywolania), 1)

    def test_wygasla_sesja_zatrzymuje_bez_modelu_z_poleceniem_logowania(self):
        stan, powod, wynik, brama, s = bieg({SESJA: NIEZALOGOWANY})
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("sesja ashby wygasła", powod)
        self.assertIn("python3 -m automat.chrome_logowanie --system ashby", powod)
        self.assertEqual(brama.wywolania, [])  # bez modelu, bez kosztu
        self.assertEqual(wynik["zatrzymanie"]["powod"], powod[:300])
        self.assertNotIn(("idz", OGLOSZENIE), s.wywolania)

    def test_odmowa_portalu_na_stronie_sesji(self):
        stan, powod, _w, brama, _s = bieg({SESJA: CLOUDFLARE})
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertTrue(powod.startswith("portal odrzucił połączenie"), powod)
        self.assertEqual(brama.wywolania, [])

    def test_odmowa_zamiast_ogloszenia_zatrzymuje_przed_porownaniem_firmy(self):
        stan, powod, wynik, brama, _s = bieg(
            {
                OGLOSZENIE: {
                    "adres": OGLOSZENIE,
                    "tekst": CLOUDFLARE_TRESC,
                    "pola": [],
                    "przyciski": [],
                }
            },
            sprawdzenie_sesji="",
        )
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertTrue(
            powod.startswith("portal odrzucił połączenie"), powod
        )  # nie „inna firma albo tytuł”
        self.assertEqual(brama.wywolania, [])
        self.assertNotIn(
            "firma",
            {
                k
                for k, v in wynik.items()
                if v and k == "firma" and v.get("zgodna") is not None
            },
        )

    def test_odmowa_tylko_w_tytule_dlugiej_strony_ogloszenia(self):
        dluga = "Opis. " * 600  # powyżej limitu tekstu odmowy: rozpoznanie tylko po tytule
        strona_odmowy = {"adres": OGLOSZENIE, "tytul": "Just a moment...", "tekst": dluga, "pola": [], "przyciski": []}
        stan, powod, _w, brama, _s = bieg({OGLOSZENIE: strona_odmowy}, sprawdzenie_sesji="")
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertTrue(powod.startswith("portal odrzucił połączenie"), powod)
        self.assertEqual(brama.wywolania, [])

    def test_bez_adresu_sprawdzenia_sesji_jedno_otwarcie_jak_dawniej(self):
        stan, powod, _w, _b, s = bieg({}, sprawdzenie_sesji="")
        self.assertEqual(stan, st.PROBA, powod)
        self.assertEqual(
            [w for w in s.wywolania if w[0] in ("otworz", "idz")],
            [("otworz", OGLOSZENIE)],
        )


if __name__ == "__main__":
    unittest.main()
