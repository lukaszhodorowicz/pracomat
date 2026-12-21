"""Zrzuty ekranu jako dowód wysyłki (faza 1 sterownika Chrome): zrzut-przed.png tuż przed wysyłką, zrzut-po.png na końcu każdego biegu."""

import json
import unittest

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import AtrapaSafari, teczka
from automat import dowod
from automat import stan as st
from test_przebieg_wysylki import strona, uruchom

PO_WYSLANIU = {"p9": {"adres": "https://jobs.ashbyhq.com/alfa/1/done", "tekst": "Thanks for applying!"}}


class AtrapaZeZrzutem(AtrapaSafari):
    """Atrapa okna, która umie zrobić zrzut: zapisuje niepusty PNG i notuje kolejność wobec kliknięć."""

    def zrzut(self, plik):
        with open(plik, "wb") as f:
            f.write(b"\x89PNG atrapa")
        self.wywolania.append(("zrzut", plik.rsplit("/", 1)[-1]))
        return True


def katalog_dowodu(t):
    return next((t / "_wysylka").iterdir())


class TestZrzuty(unittest.TestCase):
    def sprawdz(self, t, wynik, oczekiwane):
        kat = katalog_dowodu(t)
        self.assertEqual(wynik["zrzuty"], oczekiwane)
        for plik in oczekiwane.values():
            self.assertGreater((kat / plik).stat().st_size, 0, plik)
            self.assertIn(plik, wynik["pliki_dowodu"])
        zapisany = json.loads((kat / "wynik.json").read_text(encoding="utf-8"))
        self.assertEqual(zapisany["zrzuty"], oczekiwane)
        self.assertEqual(dowod.braki_schematu(wynik), [])

    def test_wyslana_ma_oba_zrzuty_a_przed_poprzedza_klik(self):
        t = teczka(list_=False, test=self)
        s = AtrapaZeZrzutem(strona(), PO_WYSLANIU)
        stan, powod, wynik, k, _, _ = uruchom("wyslij", safari=s, zaliczony=True, teczka_=t)
        self.assertEqual(stan, st.WYSLANA, powod)
        self.sprawdz(t, wynik, {"przed": "zrzut-przed.png", "po": "zrzut-po.png"})
        kolejnosc = [w for w in s.wywolania if w[0] == "zrzut" or w == ("klik", "p9")]
        self.assertEqual(kolejnosc[0], ("zrzut", "zrzut-przed.png"))
        self.assertEqual(kolejnosc[1], ("klik", "p9"))
        self.assertEqual(kolejnosc[-1], ("zrzut", "zrzut-po.png"))

    def test_niepotwierdzona_ma_oba_zrzuty(self):
        t = teczka(list_=False, test=self)
        stan, _, wynik, *_ = uruchom("wyslij", safari=AtrapaZeZrzutem(strona()), zaliczony=True, teczka_=t)
        self.assertEqual(stan, st.WYSLANA_NIEPOTW)
        self.sprawdz(t, wynik, {"przed": "zrzut-przed.png", "po": "zrzut-po.png"})

    def test_zatrzymanie_przed_formularzem_ma_tylko_zrzut_po(self):
        t = teczka(list_=False, test=self)
        s = AtrapaZeZrzutem(strona("Beta Corp — Data Scientist"))
        stan, _, wynik, *_ = uruchom("proba", safari=s, teczka_=t)
        self.assertEqual(stan, st.ZATRZYMANA)
        self.sprawdz(t, wynik, {"po": "zrzut-po.png"})

    def test_reczna_robi_zrzut_przed_czekaniem_na_czlowieka(self):
        class Wlasciciel(AtrapaZeZrzutem):
            """Człowiek klika wysyłkę dopiero po zrzucie „przed”: strona pokazuje podziękowanie."""

            def zrzut(self, plik):
                ok = super().zrzut(plik)
                if plik.endswith("zrzut-przed.png"):
                    self.strona.update(adres="https://jobs.ashbyhq.com/alfa/1/done", tekst="Thanks for applying!")
                return ok

        t = teczka(list_=False, test=self)
        stan, powod, wynik, k, *_ = uruchom("reczna", safari=Wlasciciel(strona()), teczka_=t)
        self.assertEqual(stan, st.WYSLANA, powod)
        self.assertIn("wysłano ręcznie", powod)  # ścieżka czekania na człowieka, nie przeskok w trakcie pracy agenta
        self.assertEqual(k.kliki, [])
        self.sprawdz(t, wynik, {"przed": "zrzut-przed.png", "po": "zrzut-po.png"})

    def test_proba_ma_tylko_zrzut_po(self):
        t = teczka(list_=False, test=self)
        stan, _, wynik, *_ = uruchom("proba", safari=AtrapaZeZrzutem(strona()), teczka_=t)
        self.assertEqual(stan, st.PROBA)
        self.sprawdz(t, wynik, {"po": "zrzut-po.png"})

    def test_sterownik_bez_zrzutu_nie_psuje_biegu(self):
        t = teczka(list_=False, test=self)
        stan, _, wynik, *_ = uruchom("wyslij", safari=AtrapaSafari(strona(), PO_WYSLANIU), zaliczony=True, teczka_=t)
        self.assertEqual(stan, st.WYSLANA)
        self.assertEqual(wynik["zrzuty"], {})
        self.assertFalse(list(katalog_dowodu(t).glob("*.png")))


if __name__ == "__main__":
    unittest.main()
