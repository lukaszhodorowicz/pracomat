"""LinkedIn: postęp i okno świeżości liczone dla każdej frazy (grupa + fraza), nie dla całej grupy.

Przypadek z serwera (20.11.2026): grupa z 12 frazami nigdy się nie kończyła w budżecie czasu, więc znacznik grupy stał
od 8.11, a grupy dalej w kolejności w ogóle nie były odwiedzane. Teraz przerwany bieg zostawia postęp tych fraz, które
przejrzał, a następny zaczyna od najdawniej przejrzanych.
"""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from atrapy import TERAZ, AtrapaHttp, fx, kontekst
from czujka import stan as modul_stanu
from czujka.http import Blokada
from pomoc_frazy import sprawdz
from czujka.zrodla import linkedin, linkedin_frazy

GRUPY = {"a": ["a1", "a2", "a3"], "b": ["b1", "b2", "b3"]}
UST = sprawdz(
    {
        "portale": {
            "linkedin": {"kolejnosc": ["a", "b"], "grupy": GRUPY, "zapytan_naraz": 1, "max_stron_na_fraze": 1}
        }
    }
).portale["linkedin"]


def iso(godzin_temu: float) -> str:
    return (TERAZ - dt.timedelta(hours=godzin_temu)).isoformat(timespec="seconds")


def bieg(stan: dict, limit_fraz: int | None = None, po_godzinach: float = 0, **zmiany):
    """Bieg na atrapie; po `limit_fraz` frazach lista odmawia (blokada, jak przy wyczerpanym budżecie). Zwraca (wynik, kontekst, zapytania o listę)."""
    rozpoczete: list = []

    def lista(url, p, d):
        fraza = p["keywords"]
        if fraza not in rozpoczete:
            if limit_fraz is not None and len(rozpoczete) >= limit_fraz:
                return Blokada(url)
            rozpoczete.append(fraza)
        return fx("li-listing.html") if p.get("start") == 0 else ""

    http = AtrapaHttp(
        [(linkedin.BAZA_LISTING, lista), (linkedin.BAZA_OFERTA, fx("li-oferta.html"))]
    )
    k = kontekst(
        {**UST, **zmiany},
        http,
        teraz=TERAZ + dt.timedelta(hours=po_godzinach),
        stan=stan,
    )
    w = linkedin.zbierz(k)
    # zapytania, na które lista odpowiedziała (zapytanie odrzucone blokadą nie jest przejrzeniem frazy)
    zapytania = [p for u, p, _ in http.zapytania if u.startswith(linkedin.BAZA_LISTING) and p["keywords"] in rozpoczete]
    return w, k, zapytania


def frazy_w_kolejnosci(zapytania: list) -> list:
    wynik: list = []
    for p in zapytania:
        if p["keywords"] not in wynik:
            wynik.append(p["keywords"])
    return wynik


def zapisane(stan: dict, grupa: str) -> set:
    return set(linkedin_frazy.wpisy_frazy(stan["linkedin"]["grupy"].get(grupa)))


class TestPostepPerFraza(unittest.TestCase):
    def test_przerwany_bieg_zapisuje_postep_przejrzanych_fraz(self):
        stan: dict = {}
        w, k, _ = bieg(stan, limit_fraz=2)
        self.assertTrue(w.przerwany)
        self.assertEqual(zapisane(stan, "a"), {"a1", "a2"})
        self.assertEqual(
            stan["linkedin"]["grupy"]["a"]["frazy"]["a1"], "2026-11-06T14:00:00+00:00"
        )
        self.assertNotIn("b", stan["linkedin"]["grupy"])
        self.assertNotIn(
            "ostatni_sukces", stan["linkedin"]["grupy"]["a"]
        )  # grupa jeszcze nie obejrzana w całości
        self.assertGreater(
            len(w.oferty), 0
        )  # oferty przejrzanych fraz dochodzą do zapisu

    def test_fraza_przerwana_w_trakcie_nie_dostaje_wpisu(self):
        stan: dict = {}
        bieg(stan, limit_fraz=0)
        self.assertEqual(stan["linkedin"]["grupy"], {})

    def test_cala_grupa_przejrzana_ustawia_znacznik_najstarszego_przejrzenia(self):
        stan = {
            "linkedin": {
                "grupy": {"a": {"frazy": {"a1": iso(5), "a2": iso(2)}}},
                "cisza_biegi": 0,
            }
        }
        bieg(stan, limit_fraz=1)  # a3 (bez wpisu) jako jedyna
        self.assertEqual(stan["linkedin"]["grupy"]["a"]["ostatni_sukces"], iso(5))

    def test_trzy_przerwane_biegi_z_budzetem_na_trzecia_czesc_obchodza_wszystkie_frazy(
        self,
    ):
        stan: dict = {}
        for nr in range(3):
            w, _, _ = bieg(stan, limit_fraz=2, po_godzinach=nr)
            self.assertTrue(w.przerwany)
        self.assertEqual(zapisane(stan, "a"), set(GRUPY["a"]))
        self.assertEqual(zapisane(stan, "b"), set(GRUPY["b"]))
        self.assertTrue(
            all("ostatni_sukces" in stan["linkedin"]["grupy"][g] for g in GRUPY)
        )


class TestKolejnoscFraz(unittest.TestCase):
    def test_nastepny_bieg_zaczyna_od_nieprzejrzanych_potem_od_najdawniejszych(self):
        stan: dict = {}
        bieg(stan, limit_fraz=2)
        _, _, zapytania = bieg(stan, limit_fraz=2, po_godzinach=1)
        self.assertEqual(
            frazy_w_kolejnosci(zapytania), ["a3", "b1"]
        )  # nieprzejrzane przed przejrzanymi, remis wg kolejności grup
        _, _, zapytania = bieg(stan, limit_fraz=3, po_godzinach=2)
        self.assertEqual(
            frazy_w_kolejnosci(zapytania), ["b2", "b3", "a1"]
        )  # a1 z godziny 0 jest starsze niż a3 i b1 z godziny 1

    def test_kolejnosc_wedlug_czasu_a_nie_grupy(self):
        stan = {
            "grupy": {
                "a": {"frazy": {"a1": iso(1), "a2": iso(3), "a3": iso(2)}},
                "b": {"frazy": {"b1": iso(10), "b2": iso(2)}},
            }
        }
        kolejnosc = linkedin_frazy.kolejnosc_fraz(UST, stan)
        self.assertEqual(
            kolejnosc,
            [
                ("b", "b3"),
                ("b", "b1"),
                ("a", "a2"),
                ("a", "a3"),
                ("b", "b2"),
                ("a", "a1"),
            ],
        )  # b3 bez wpisu pierwsza

    def test_pusty_stan_daje_kolejnosc_z_konfiguracji(self):
        self.assertEqual(
            linkedin_frazy.kolejnosc_fraz(UST, {}),
            [
                ("a", "a1"),
                ("a", "a2"),
                ("a", "a3"),
                ("b", "b1"),
                ("b", "b2"),
                ("b", "b3"),
            ],
        )


class TestOknoFrazy(unittest.TestCase):
    def test_okno_od_wlasnego_przejrzenia_plus_margines_w_granicach(self):
        stan_grupy = {"frazy": {"x": iso(3), "stara": iso(40), "swieza": iso(0.1)}}
        self.assertEqual(
            linkedin.okno_frazy(stan_grupy, "x", UST, TERAZ), 3 * 3600 + 3600
        )
        self.assertEqual(
            linkedin.okno_frazy(stan_grupy, "stara", UST, TERAZ), 86400
        )  # sufit
        self.assertEqual(
            linkedin.okno_frazy(stan_grupy, "swieza", UST, TERAZ), 7200
        )  # podłoga

    def test_okno_frazy_przejrzanej_godzine_temu_jest_krotsze_niz_sufit_w_zapytaniu(
        self,
    ):
        stan = {
            "linkedin": {"grupy": {"a": {"frazy": {"a1": iso(3)}}}, "cisza_biegi": 0}
        }
        _, _, zapytania = bieg(stan, limit_fraz=6)
        okna = {p["keywords"]: p["f_TPR"] for p in zapytania}
        self.assertEqual(okna["a1"], "r14400")  # 3 h + margines, nie sufit
        self.assertEqual(okna["a2"], "r7200")  # bez wpisu: zasiew
        self.assertLess(int(okna["a1"][1:]), UST["okno_sufit_s"])

    def test_wlasne_okno_frazy_nie_zalezy_od_innych_fraz_grupy(self):
        stan_grupy = {"frazy": {"a1": iso(20)}, "ostatni_sukces": iso(1)}
        self.assertEqual(linkedin.okno_frazy(stan_grupy, "a1", UST, TERAZ), 21 * 3600)


class TestPrzejscieZeStaregoStanu(unittest.TestCase):
    STARY = {
        "linkedin": {
            "grupy": {
                "a": {"ostatni_sukces": "2026-10-25T09:52:19+00:00"},
                "b": {"ostatni_sukces": "2026-10-25T09:52:19+00:00"},
            },
            "cisza_biegi": 4,
        }
    }

    def test_stary_zapis_z_plikiem_json_wczytuje_sie_i_czujka_rusza(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "stan.json"
            plik.write_text(json.dumps(self.STARY), encoding="utf-8")
            stan = modul_stanu.wczytaj(plik)
            w, k, zapytania = bieg(stan, limit_fraz=2)
            self.assertTrue(w.przerwany)
            self.assertEqual(zapisane(stan, "a"), {"a1", "a2"})
            self.assertEqual(
                {p["f_TPR"] for p in zapytania}, {"r86400"}
            )  # znacznik sprzed 12 dni: sufit jak dawne okno grupy, nie zasiew
            self.assertEqual(stan["linkedin"]["cisza_biegi"], 0 if w.oferty else 5)
            modul_stanu.zapisz(plik, stan)
            self.assertEqual(modul_stanu.wczytaj(plik), stan)

    def test_okno_frazy_bez_wpisu_nie_maleje_z_wiekiem_znacznika_grupy(self):
        okna = [
            linkedin.okno_frazy({"ostatni_sukces": iso(godzin)}, "x", UST, TERAZ)
            for godzin in (2, 23, 25, 12 * 24)
        ]
        self.assertEqual(okna, [2 * 3600 + 3600, 86400, 86400, 86400])
        self.assertEqual(okna, sorted(okna))  # starszy znacznik nigdy nie daje krótszego okna
        # stan serwera z 20.11: znacznik grup z 8.11 -> sufit, nie zasiew
        serwer = {"ostatni_sukces": "2026-11-08T09:52:19+00:00"}
        teraz = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(linkedin.okno_frazy(serwer, "x", UST, teraz), 86400)
        self.assertEqual(linkedin.okno_frazy({}, "x", UST, teraz), 7200)  # ani fraza, ani grupa: zasiew

    def test_swiezy_stary_znacznik_grupy_daje_okno_frazom_bez_wpisu(self):
        stan = {
            "linkedin": {"grupy": {"a": {"ostatni_sukces": iso(5)}}, "cisza_biegi": 0}
        }
        _, _, zapytania = bieg(stan, limit_fraz=3)
        self.assertEqual(
            {p["f_TPR"] for p in zapytania if p["keywords"] in GRUPY["a"]},
            {f"r{5 * 3600 + 3600}"},
        )

    def test_cisza_biegi_dziala_dalej(self):
        znane = {"4485825855"}
        stan = {"linkedin": {"grupy": {}, "cisza_biegi": 2}}
        http = AtrapaHttp(
            [
                (
                    linkedin.BAZA_LISTING,
                    lambda u, p, d: (
                        fx("li-listing.html") if p.get("start") == 0 else ""
                    ),
                ),
                (linkedin.BAZA_OFERTA, fx("li-oferta.html")),
            ]
        )
        znane |= {c["job_id"] for c in linkedin.parsuj_liste(fx("li-listing.html"))}
        k = kontekst({**UST, "alarm_cisza_biegi": 3}, http, znane=znane, stan=stan)
        w = linkedin.zbierz(k)
        self.assertEqual(stan["linkedin"]["cisza_biegi"], 3)
        self.assertIn("zero nowych ofert", w.alarmy[0])

    def test_uszkodzony_wpis_grupy_nie_blokuje_startu(self):
        for zly in (
            {"linkedin": {"cisza_biegi": 1}},
            {"linkedin": {"grupy": {"a": "śmieć", "b": {"frazy": ["x"]}}}},
            {"linkedin": {"grupy": {"a": {"frazy": {"a1": "nie-data"}}}}},
        ):
            with self.subTest(zly=zly):
                stan = json.loads(json.dumps(zly))
                w, _, _ = bieg(stan, limit_fraz=1)
                self.assertTrue(w.przerwany)
                self.assertGreaterEqual(
                    len(zapisane(stan, "a")) + len(zapisane(stan, "b")), 1
                )


if __name__ == "__main__":
    unittest.main()
