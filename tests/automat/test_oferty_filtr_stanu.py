"""Filtry „Stan” i „Ocena automatu od” na ekranie „Oferty”: odczyt z adresu, klucz stanu oferty, działanie na listę."""

import datetime
import unittest

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_oferty_ekran import Baza, wiersze
from test_panel_oferty_dzis import warszawa

from automat import oferty_filtry as f
from automat import oferty_stan as ostan
from automat import stan as st
from automat.magazyn_sqlite import MagazynSqlite

DZIS = datetime.date(2026, 11, 17)
STARY = "bezpiecznik: brak werdyktu triażu po 3 próbach"


class TestAdres(unittest.TestCase):
    def test_stan_i_prog_z_adresu_i_z_powrotem(self):
        fl = f.Filtry.z_zapytania({"stan": ["odrzucona"], "ocena_od": ["75"]}, DZIS)
        self.assertEqual((fl.stan, fl.ocena_od), ("odrzucona", "75"))
        self.assertTrue(fl.aktywne)
        self.assertEqual(fl.adres(), "oferty?stan=odrzucona&ocena_od=75")
        self.assertIn(
            "stan=odrzucona", fl.szybkie(DZIS)[0][1]
        )  # „Dziś” zachowuje oba filtry
        self.assertIn("ocena_od=75", fl.adres(strona=2))

    def test_zle_wartosci_sa_pomijane(self):
        for stan, prog in (
            ("X!", "abc"),
            ("a" * 41, "101"),
            ("<b>", "-5"),
            ("", "7.5"), ("foo", "0" * 5000), ("bez-stanux", "1000"),
        ):
            fl = f.Filtry.z_zapytania({"stan": [stan], "ocena_od": [prog]}, DZIS)
            self.assertEqual((fl.stan, fl.ocena_od), ("", ""), (stan, prog))
            self.assertFalse(fl.aktywne)
        self.assertEqual(f.Filtry.z_zapytania({"ocena_od": ["0"]}, DZIS).ocena_od, "0")
        self.assertEqual(
            f.Filtry.z_zapytania({"ocena_od": ["075"]}, DZIS).ocena_od, "75"
        )


class TestPasuje(unittest.TestCase):
    def test_stan(self):
        fl = f.Filtry(stan="nieoceniona")
        self.assertTrue(fl.pasuje({"stan_klucz": "nieoceniona"}))
        self.assertFalse(fl.pasuje({"stan_klucz": "bez-stanu"}))
        self.assertFalse(fl.pasuje({}))

    def test_prog_oceny(self):
        fl = f.Filtry(ocena_od="75")
        self.assertTrue(fl.pasuje({"ocena": "75% (mediana z 3, wstępna)"}))
        self.assertTrue(fl.pasuje({"ocena": 82.0}))
        self.assertFalse(fl.pasuje({"ocena": "74,5% (mediana z 3, wstępna)"}))
        for brak in ("", "błąd oceny", -1.0, None):
            self.assertFalse(fl.pasuje({"ocena": brak}), brak)
        self.assertFalse(
            f.Filtry(ocena_od="0").pasuje({"ocena": -1.0})
        )  # „od 0” to oferty z oceną, nie wszystkie
        self.assertTrue(f.Filtry(ocena_od="0").pasuje({"ocena": "0%"}))


class TestKluczStanu(unittest.TestCase):
    def test_klucz_i_napis_zgodne_z_kolumna(self):
        przypadki = (
            ({}, st.ODRZUCONA, "odrzucona", "Odrzucona przez Ciebie"),
            ({}, st.CV_GOTOWE, "cv-gotowe", "CV gotowe"),
            ({"status": "WYSŁANE 2026-05-02"}, st.NOWA, "wyslane", "Wysłane"),
            ({}, st.WYSLANA, "wyslane", "Wysłane"),
            (
                {"status": "ODRZUCONE 2026-05-03 (decyzja właściciela: x)"},
                st.NOWA,
                "odrzucona",
                "Odrzucona przez Ciebie",
            ),
            (
                {"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": STARY},
                st.NOWA,
                "nieoceniona",
                "Nieoceniona",
            ),
            (
                {"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": STARY},
                st.POMINIETA,
                "pominieta",
                "Pominięta przez automat",
            ),
            (
                {"triaz": "ODRZUC", "status": "ODRZUCONE 2026-11-10 (auto)"},
                st.NOWA,
                "pominieta",
                "Pominięta przez automat",
            ),
            ({"triaz": "KANDYDAT"}, st.NOWA, "bez-stanu", ""),
        )
        for o, stan, klucz, napis in przypadki:
            self.assertEqual(ostan.klucz(o, stan), klucz, (o, stan))
            self.assertEqual(ostan.etykieta(o, stan), napis, (o, stan))

    def test_opcje_obejmuja_kazdy_klucz(self):
        klucze = [kl for kl, _ in ostan.OPCJE]
        self.assertEqual(len(klucze), len(set(klucze)))
        self.assertEqual(
            set(klucze),
            {
                ostan.BEZ_STANU,
                "odlozona",
                *ostan.KLUCZE_POTOKU.values(),
                *ostan.KLUCZE_MAGAZYNU.values(),
            },
        )
        self.assertIn(("nieoceniona", "Nieoceniona"), ostan.OPCJE)
        for kl in klucze:
            self.assertRegex(kl, f.KLUCZ_STANU)


class TestEkran(Baza):
    """Prawdziwy serwer panelu z magazynem SQLite i światem aplikacji (`pomoc_panel.swiat`)."""

    def setUp(self):
        self.uruchom()
        dzis = warszawa().isoformat()
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": 950,
                    "tytul": "Nieoceniony Specjalista",
                    "firma": "Omega",
                    "zrodlo": "czujka:linkedin",
                    "pobrano": f"{dzis}T07:00:00Z",
                    "url": "https://x.example.test/950",
                    "triaz": "DO_POTWIERDZENIA",
                    "powod_odsiewu": STARY,
                },
                {
                    "id": 951,
                    "tytul": "Wysoko Oceniony",
                    "firma": "Sigma",
                    "zrodlo": "czujka:linkedin",
                    "pobrano": f"{dzis}T07:01:00Z",
                    "url": "https://x.example.test/951",
                    "triaz": "KANDYDAT",
                    "ocena": "80% (mediana z 3, wstępna)",
                },
                {
                    "id": 952,
                    "tytul": "Nisko Oceniony",
                    "firma": "Tau",
                    "zrodlo": "czujka:linkedin",
                    "pobrano": f"{dzis}T07:02:00Z",
                    "url": "https://x.example.test/952",
                    "triaz": "KANDYDAT",
                    "ocena": "60% (mediana z 3, wstępna)",
                },
            ],
            zachowaj_id=True,
        )
        m.zamknij()

    def test_stan_nieoceniona_na_liscie(self):
        html = self.html("oferty?stan=nieoceniona")
        self.assertEqual(wiersze(html), ["Nieoceniony Specjalista"])
        self.assertIn("Stan: Nieoceniona", html)
        self.assertNotIn("<select", html)

    def test_stan_odrzucona_tylko_odrzucone(self):
        s = st.Stan(self.kon["sciezki.stan_db"])
        s.przejdz(
            625,
            900,
            st.ODRZUCONA,
            "wlasciciel:strona",
            "test",
            {
                "tab": 625,
                "id": 900,
                "tytul": "Retail Manager",
                "firma": "Sklep Beta",
                "url": "",
            },
        )
        s.zamknij()
        # Odrzucone ze stan.db i z magazynu (decyzja właściciela) mają jeden wspólny klucz „odrzucona”
        self.assertEqual(sorted(wiersze(self.html("oferty?stan=odrzucona"))), ["Brand Marketer", "Retail Manager"])
        self.assertEqual(
            sorted(wiersze(self.html("oferty?stan=odrzucona-przez-ciebie"))),
            ["Brand Marketer", "Retail Manager"],
        )
        self.assertEqual(
            sorted(wiersze(self.html("oferty?stan=wyslane"))),
            ["Growth Marketer", "Lead CRM Consultant"],
        )

    def test_prog_oceny(self):
        html = self.html("oferty?ocena_od=75&sort=ocena")  # kolejność: najlepiej ocenione na górze
        self.assertIn('aria-label="Ocena od"', html)
        self.assertIn("Ocena od: 75%+", html)
        wysoko = "Wysoko Oceniony"
        dodatkowe = ["Analityk Biznesowy AI", "Specjalistka e-mail marketingu i automatyzacji"]
        self.assertEqual(wiersze(html), ["Kierowniczka marketingu", wysoko, *dodatkowe])
        self.assertEqual(
            wiersze(self.html("oferty?ocena_od=60&sort=ocena")),
            ["Kierowniczka marketingu", wysoko, "Nisko Oceniony", *dodatkowe],
        )
        self.assertEqual(wiersze(self.html("oferty?ocena_od=81&sort=ocena")), ["Kierowniczka marketingu", *dodatkowe])
        self.assertRegex(html, r'class="[^"]*\bcv-clear\b[^"]*" href="oferty\?sort=ocena[^"]*"')
        self.assertIn("Wyczyść wszystkie filtry</a>", html)

    def test_oba_filtry_razem_z_dniem(self):
        html = self.html("oferty?dzien=dzis&stan=bez-stanu&ocena_od=70")
        self.assertEqual(sorted(wiersze(html)), ["Kierowniczka marketingu", "Wysoko Oceniony"])



class TestOcenaSlowem(unittest.TestCase):
    def test_adres_i_zle_wartosci(self):
        fl = f.Filtry.z_zapytania({"ocena": ["nie-pasuje"]}, DZIS)
        self.assertEqual(fl.ocena, "nie-pasuje")
        self.assertTrue(fl.aktywne)
        self.assertEqual(fl.adres(), "oferty?ocena=nie-pasuje")
        # Stary alias `?ocena=odrzucona` nadal działa i mapuje na „nie-pasuje”
        self.assertEqual(f.Filtry.z_zapytania({"ocena": ["odrzucona"]}, DZIS).ocena, "nie-pasuje")
        for zla in ("Odrzucona", "foo", "<b>", "x" * 500):
            self.assertEqual(f.Filtry.z_zapytania({"ocena": [zla]}, DZIS).ocena, "", zla)

    def test_klucz_zgodny_z_kolumna(self):
        przypadki = (
            ({"triaz": "KANDYDAT"}, "pasuje"),
            ({"triaz": "SZKOLENIE_AI"}, "pasuje"),
            ({"triaz": "DO_POTWIERDZENIA_TRYB", "powod_odsiewu": "milczy"}, "do-potwierdzenia"),
            ({"triaz": "DO_POTWIERDZENIA_WYMOG"}, "do-potwierdzenia"),
            ({"triaz": "ODRZUC"}, "nie-pasuje"),
            ({"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": STARY}, "bez-oceny"),
            ({"triaz": ""}, "bez-oceny"),
            ({}, "bez-oceny"),
        )
        for o, klucz in przypadki:
            self.assertEqual(ostan.ze_stanem(o, st.NOWA)["ocena_klucz"], klucz, o)
        self.assertEqual(f.Filtry(ocena="pasuje").pasuje({"ocena_klucz": "pasuje"}), True)
        self.assertEqual(f.Filtry(ocena="pasuje").pasuje({"ocena_klucz": "nie-pasuje"}), False)


class TestEkranOcenySlowem(TestEkran):
    """Każde słowo ze znacznika oceny jest w grupie przycisków „Ocena automatu”, a wyniki po wszystkich wartościach sumują się do listy bez filtra."""

    def test_suma_po_wartosciach_to_lista_bez_filtra(self):
        import re

        from automat import oferty_magazyn as om

        for dzien in ("", "dzien=dzis&"):
            html = self.html(f"oferty?{dzien}strona=1")
            wszystkich = int(re.search(r'data-count="(\d+)"', html).group(1))
            suma = 0
            for kl, slowo in om.OCENY_FILTRA:
                czesc = self.html(f"oferty?{dzien}ocena={kl}")
                n = int(re.search(r'data-count="(\d+)"', czesc).group(1))
                suma += n
                kolumna = set(re.findall(r'<div class="score-card-label">([^<]+)</div>', czesc))
                self.assertEqual(bool(kolumna), n > 0, (dzien, kl))
                etykieta = "Do potw." if slowo == "Do potwierdzenia" else slowo
                self.assertEqual(kolumna - {etykieta, "Bez oceny"}, set(), (dzien, kl))
            self.assertEqual(suma, wszystkich, dzien)

    def test_odrzucona_i_pole_formularza(self):
        html = self.html("oferty?ocena=nie-pasuje")
        self.assertEqual(wiersze(html), ["Retail Manager"])
        self.assertIn('aria-label="Werdykt automatu"', html)
        self.assertRegex(html, r'class="facet-chip active" aria-current="true"[^>]*><span[^>]*></span>Nie pasuje</a>')
        self.assertIn(">Wszystkie</a>", html)
        self.assertEqual(wiersze(self.html("oferty?ocena=do-potwierdzenia")), ["Data&amp;AI Lead"])
        self.assertIn("Nieoceniony Specjalista", wiersze(self.html("oferty?ocena=bez-oceny")))
        self.assertEqual(
            wiersze(self.html("oferty?ocena=pasuje&ocena_od=75")),
            ["Kierowniczka marketingu", "Wysoko Oceniony"],
        )


if __name__ == "__main__":
    unittest.main()
