"""LinkedIn: pierwszy bieg grupy bez znacznika w stanie to zasiew krótkim oknem (`okno_zasiew_s`), lista zawsze od najnowszych."""

import unittest

from atrapy import AtrapaHttp, fx, kontekst
from pomoc_frazy import sprawdz
from czujka.zrodla import linkedin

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


def okna(stan: dict, **zmiany) -> set:
    listing = fx("li-listing.html")
    http = AtrapaHttp([(linkedin.BAZA_LISTING, lambda u, p, d: listing if p.get("start") == 0 else ""),
                       (linkedin.BAZA_OFERTA, fx("li-oferta.html"))])  # fmt: skip
    k = kontekst({**UST, **zmiany}, http, stan=stan)
    linkedin.zbierz(k)
    return {
        p["f_TPR"] for u, p, _ in http.zapytania if u.startswith(linkedin.BAZA_LISTING)
    }, k


class TestZasiew(unittest.TestCase):
    def test_pusty_stan_to_okno_zasiewu_i_znacznik_po_biegu(self):
        f_tpr, k = okna({})
        self.assertEqual(f_tpr, {"r7200"})  # domyślne okno_zasiew_s, nie sufit 86400
        self.assertEqual(
            k.stan["linkedin"]["grupy"]["g"]["ostatni_sukces"],
            "2026-11-06T14:00:00+00:00",
        )

    def test_okno_zasiewu_z_konfiguracji_w_granicach_podlogi_i_sufitu(self):
        self.assertEqual(okna({}, okno_zasiew_s=14400)[0], {"r14400"})
        self.assertEqual(
            okna({}, okno_zasiew_s=60)[0], {"r7200"}
        )  # nie mniej niż podłoga
        self.assertEqual(
            okna({}, okno_zasiew_s=10**6)[0], {"r86400"}
        )  # nie więcej niż sufit

    def test_grupa_ze_znacznikiem_liczy_okno_jak_dotad(self):
        stan = {
            "linkedin": {
                "grupy": {"g": {"ostatni_sukces": "2026-11-06T09:00:00+00:00"}},
                "cisza_biegi": 0,
            }
        }
        self.assertEqual(
            okna(stan)[0], {f"r{5 * 3600 + 3600}"}
        )  # 5 h od sukcesu + margines


class TestKolejnoscListy(unittest.TestCase):
    def test_kazda_strona_listy_prosi_o_kolejnosc_od_najnowszych(self):
        listing = fx("li-listing.html")
        http = AtrapaHttp([(linkedin.BAZA_LISTING, lambda u, p, d: listing if p.get("start") == 0 else ""),
                           (linkedin.BAZA_OFERTA, fx("li-oferta.html"))])  # fmt: skip
        linkedin.zbierz(kontekst({**UST, "wspolne": {"location": "Poland", "sortBy": "R"}}, http, stan={}))
        strony = [p for u, p, _ in http.zapytania if u.startswith(linkedin.BAZA_LISTING)]
        self.assertEqual(len(strony), 2)
        self.assertTrue(all(p["sortBy"] == "DD" for p in strony))  # konfiguracja nie wyłączy sortowania


if __name__ == "__main__":
    unittest.main()
