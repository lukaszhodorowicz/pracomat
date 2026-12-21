"""Agregatory: pojedyncza odmowa 403/429 nie kończy biegu portalu, zapytanie wraca po odczekaniu.

Przypadek z serwera (20-21.11.2026): Jobicy, EU Remote Jobs i Remote Rocketship stoją za Cloudflare, który co jakiś czas
odrzuca pojedyncze zapytanie. Czujka nie ponawiała go, tylko kończyła bieg portalu jako przerwany (Jobicy w 15 z 25 cykli,
EU Remote Jobs w 13, Remote Rocketship w 8), a te same zapytania wysłane ponownie przechodziły (11 z 11 do Jobicy).
"""

import unittest

from atrapy import fx, kontekst
from czujka.zrodla import jobicy
from czujka.zrodla.pomoc import ODCZEKANIA_ODMOWY, bezpiecznie
from czujka.oferta import Wynik
from test_czujka_http import Odp, blad, klient


def bieg_jobicy(*odpowiedzi):
    http, spij = klient(*odpowiedzi)
    w = jobicy.zbierz(kontekst({"frazy": ["trainer", "AI Operations"]}, http))
    return w, spij


class TestPonowieniePoOdmowie(unittest.TestCase):
    def test_odmowa_429_raz_nie_przerywa_portalu(self):
        w, spij = bieg_jobicy(blad(429), Odp(fx("jobicy.json")), Odp(fx("jobicy.json")))
        self.assertFalse(w.przerwany)
        self.assertEqual(w.bledy, [])
        self.assertGreater(len(w.oferty), 0)
        self.assertEqual([s for s in spij if s], [ODCZEKANIA_ODMOWY[0]])

    def test_odmowa_403_raz_nie_przerywa_portalu(self):
        w, _ = bieg_jobicy(blad(403), Odp(fx("jobicy.json")), Odp(fx("jobicy.json")))
        self.assertFalse(w.przerwany)
        self.assertGreater(len(w.oferty), 0)

    def test_odmowa_przy_kazdej_probie_dalej_przerywa_portal(self):
        prob = 1 + len(ODCZEKANIA_ODMOWY)
        w, spij = bieg_jobicy(*(blad(429) for _ in range(prob)))
        self.assertTrue(w.przerwany)
        self.assertTrue(w.bledy and w.bledy[0].startswith("blokada:"))
        self.assertEqual([s for s in spij if s], list(ODCZEKANIA_ODMOWY))

    def test_jawne_odczekania_wywolujacego_maja_pierwszenstwo(self):
        http, spij = klient(blad(429))
        w = Wynik("x")
        self.assertIsNone(bezpiecznie(w, http.tekst, "https://x.test/", odczekania=()))
        self.assertTrue(w.przerwany)
        self.assertEqual([s for s in spij if s], [])

    def test_404_nie_ponawia(self):
        http, spij = klient(blad(404), Odp("nie powinno pójść"))
        w = Wynik("x")
        self.assertIsNone(bezpiecznie(w, http.tekst, "https://x.test/"))
        self.assertEqual(http.licznik["zapytania"], 1)
        self.assertEqual([s for s in spij if s], [])
        self.assertFalse(w.przerwany)
        self.assertEqual(len(w.bledy), 1)


if __name__ == "__main__":
    unittest.main()
