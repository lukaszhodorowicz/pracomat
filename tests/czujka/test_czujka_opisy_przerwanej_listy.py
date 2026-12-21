"""Regresja e3d7c28: przerwana lista LinkedIna nie może zostawiać ofert bez opisu; dociąganie pustych tym samym kodem.

Od 08.11 13:05 każdy bieg czujki kończył się na budżecie czasu w trakcie listy, a przerwana lista pomijała strony
ogłoszeń wszystkich kart i zapisywała je z pustym opisem (112 wierszy w oferty.db). Teraz: opis pobierany jest także po
przerwanej liście, lista zostawia rezerwę budżetu na opisy, a karta bez opisu nie idzie do zapisu.
"""

import unittest
import urllib.parse

from atrapy import TERAZ, AtrapaHttp, fx, kontekst
from czujka.http import BladHttp, Blokada, Http
from pomoc_frazy import sprawdz
from czujka.pula_linkedin import PulaLinkedin
from czujka.zrodla import linkedin
from test_czujka_http import Odp

from odsiew import opisy_linkedin

UST = sprawdz(
    {
        "portale": {
            "linkedin": {
                "kolejnosc": ["g"],
                "grupy": {"g": ["AI Consultant"]},
                "zapytan_naraz": 1,
            }
        }
    }
).portale["linkedin"]


def ust(**zmiany):
    return {**UST, **zmiany}


class Zegar:
    def __init__(self):
        self.t = 0.0

    def spij(self, s):
        self.t += s

    def __call__(self):
        return self.t


def karty(start: int, ile: int) -> str:
    """Strona listy z `ile` kartami o numerach od `start` (tytuły przechodzą filtr)."""
    return "".join(
        f'<li><div data-entity-urn="urn:li:jobPosting:{n}"><a class="base-card__full-link" '
        f'href="https://www.linkedin.com/jobs/view/{n}"></a>'
        f'<h3 class="base-search-card__title">AI Consultant {n}</h3>'
        f'<h4 class="base-search-card__subtitle">Firma {n}</h4>'
        f'<span class="job-search-card__location">Poland</span><time datetime="2026-11-06"></time></div></li>'
        for n in range(start, start + ile)
    )


class TestPrzerwanaLista(unittest.TestCase):
    def test_blokada_listy_na_drugiej_stronie_karty_z_pierwszej_maja_opis(self):
        """Dokładnie przypadek z serwera: lista przerwana (429 / budżet), opisy kart już zebranych mają przyjść."""
        listing = fx("li-listing.html")

        def lista(url, p, d):
            return listing if p.get("start") == 0 else Blokada("HTTP 429")

        http = AtrapaHttp(
            [
                (linkedin.BAZA_LISTING, lista),
                (linkedin.BAZA_OFERTA, fx("li-oferta.html")),
            ]
        )
        k = kontekst(ust(), http, stan={})
        w = linkedin.zbierz(k)
        self.assertTrue(w.przerwany)
        self.assertEqual(len(w.oferty), 8)
        self.assertTrue(all(o["opis"].strip() for o in w.oferty))
        self.assertNotIn(
            "g", k.stan["linkedin"]["grupy"]
        )  # znacznik stoi: następny bieg ma szersze okno

    def test_blokada_przy_stronie_ogloszenia_karta_bez_opisu_nie_idzie_do_zapisu(self):
        licznik = {"n": 0}

        def oferta(url, p, d):
            licznik["n"] += 1
            return fx("li-oferta.html") if licznik["n"] <= 3 else BladHttp("HTTP 429")

        http = AtrapaHttp(
            [
                (
                    linkedin.BAZA_LISTING,
                    lambda u, p, d: (
                        fx("li-listing.html") if p.get("start") == 0 else ""
                    ),
                ),
                (linkedin.BAZA_OFERTA, oferta),
            ]
        )
        k = kontekst(ust(min_probka=100), http, stan={})
        w = linkedin.zbierz(k)
        self.assertTrue(w.przerwany)
        self.assertEqual(len(w.oferty), 3)  # tylko te z pobranym opisem
        self.assertTrue(all(o["opis"].strip() for o in w.oferty))
        self.assertEqual(
            licznik["n"], 4
        )  # po blokadzie nie walimy dalej w strony ogłoszeń
        self.assertNotIn("g", k.stan["linkedin"]["grupy"])

    def test_budzet_zostawia_rezerwe_na_opisy_i_nic_nie_zapisuje_sie_bez_opisu(self):
        """Lista dłuższa niż budżet (20 stron po 10 kart, zapytanie 4 s, budżet 200 s): każda zapisana karta ma opis."""
        z = Zegar()

        def otworz(zapytanie, timeout=None):
            z.spij(4)  # samo zapytanie trwa 4 s zegara testu
            adres = urllib.parse.urlparse(zapytanie.full_url)
            if adres.path.startswith("/jobs-guest/jobs/api/jobPosting/"):
                return Odp(fx("li-oferta.html"))
            start = int(urllib.parse.parse_qs(adres.query)["start"][0])
            return Odp(karty(5000000 + start, 10) if start < 200 else "")

        http = Http(odstep_s=0, otworz=otworz, spij=z.spij, zegar=z)
        http.ustaw_budzet(200)
        k = kontekst(ust(odmow_pod_rzad=1), http, stan={})
        w = linkedin.zbierz(k)
        self.assertTrue(w.przerwany)
        self.assertGreater(len(w.oferty), 0)
        self.assertTrue(all(o["opis"].strip() for o in w.oferty))
        self.assertLessEqual(z.t, 200)

    def test_rezerwa_liczy_zapytanie_na_karte_przy_zapytaniach_naraz(self):
        self.assertEqual(linkedin.rezerwa_s(kontekst(ust(), AtrapaHttp([]), stan={}), 10), 10 * linkedin.ZAPAS_ZAPYTANIA_S)
        k5 = kontekst(ust(zapytan_naraz=5), AtrapaHttp([]), stan={})
        self.assertEqual(linkedin.rezerwa_s(k5, 10), 2 * linkedin.ZAPAS_ZAPYTANIA_S)  # 10 opisów po 5 naraz


class TestDociaganiePustych(unittest.TestCase):
    def wiersz(self, nr="4451270735", **reszta):
        return {
            "Job URL": f"https://www.linkedin.com/jobs/view/{nr}",
            "Job ID": nr,
            **reszta,
        }

    def test_numer_oferty_z_job_id_albo_z_adresu(self):
        self.assertEqual(opisy_linkedin.numer_oferty(self.wiersz()), "4451270735")
        self.assertEqual(
            opisy_linkedin.numer_oferty(
                {
                    "Job URL": "https://pl.linkedin.com/jobs/view/ai-consultant-at-firma-4416438271?trk=x"
                }
            ),
            "4416438271",
        )
        self.assertEqual(
            opisy_linkedin.numer_oferty(
                {"Job URL": "https://www.pracuj.pl/praca/x,oferta,1"}
            ),
            "",
        )

    def test_pusty_wiersz_dostaje_opis_tym_samym_adresem_i_parserem_co_czujka(self):
        http = AtrapaHttp([(linkedin.BAZA_OFERTA, fx("li-oferta.html"))])
        li = opisy_linkedin.Dociagacz(http=http, spij=lambda s: None)
        opis, info = li.opis(self.wiersz())
        self.assertEqual(info, "opis")
        self.assertIn("Creatio is an AI CRM", opis)
        self.assertEqual(http.zapytania[0][0], linkedin.BAZA_OFERTA + "4451270735")

    def test_blokada_konczy_linkedina_w_tym_biegu_bez_kolejnych_zapytan(self):
        """Odmowa wraca po 3 s; 20 odmów pod rząd (domyślne ustawienia puli) kończy LinkedIna do następnego biegu."""
        przerwy = []
        http = AtrapaHttp([(linkedin.BAZA_OFERTA, Blokada("HTTP 429"))])
        li = opisy_linkedin.Dociagacz(http=http, spij=przerwy.append, zamek=PulaLinkedin())
        self.assertIsNone(li.opis(self.wiersz("1"))[0])
        opis, info = li.opis(self.wiersz("2"))
        self.assertIsNone(opis)
        self.assertIn("wstrzymany", info)
        self.assertEqual(len(http.zapytania), 20)
        self.assertEqual(przerwy, [3.0] * 19)

    def test_limit_na_bieg_i_brak_przerwy_po_sukcesie(self):
        przerwy = []
        http = AtrapaHttp([(linkedin.BAZA_OFERTA, fx("li-oferta.html"))])
        li = opisy_linkedin.Dociagacz(http=http, spij=przerwy.append, limit=2)
        wyniki = [li.opis(self.wiersz(str(n)))[0] for n in range(3)]
        self.assertIsNotNone(wyniki[0])
        self.assertIsNotNone(wyniki[1])
        self.assertIsNone(wyniki[2])
        self.assertEqual(len(http.zapytania), 2)
        self.assertEqual(przerwy, [])  # po udanym zapytaniu nie ma przerwy (D-2026-12-17-02)


class TestRotacjaDociagania(unittest.TestCase):
    def test_wiersze_bez_szansy_na_opis_nie_blokuja_reszty(self):
        """12 pustych wierszy, limit 10: drugi bieg bierze 2 pozostałe, a w dwóch biegach każdy wiersz ma próbę."""
        wiersze = [{"id": n} for n in range(1, 13)]
        bieg1 = {r["id"] for r in opisy_linkedin.wybierz_na_bieg(wiersze, 10, nr_biegu=0)}
        bieg2 = {r["id"] for r in opisy_linkedin.wybierz_na_bieg(wiersze, 10, nr_biegu=1)}
        self.assertEqual(len(bieg1), 10)
        self.assertEqual(bieg1 | bieg2, set(range(1, 13)))
        self.assertTrue({11, 12} <= bieg2)

    def test_112_wierszy_w_12_biegow(self):
        wiersze = [{"id": n} for n in range(112)]
        widziane = set()
        for nr in range(12):
            widziane |= {r["id"] for r in opisy_linkedin.wybierz_na_bieg(wiersze, 10, nr_biegu=nr)}
        self.assertEqual(widziane, set(range(112)))


if __name__ == "__main__":
    unittest.main()
