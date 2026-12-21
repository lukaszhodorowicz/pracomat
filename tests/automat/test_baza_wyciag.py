"""Testy wyciągu faktów z tekstu CV (automat/baza_wyciag.py): bramka cytatu, liczby, ranga, zapis zużycia; atrapa modelu."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pomoc import KORZEN

from automat import baza_wyciag as bw
from automat import cv_plik
from automat import obca_tresc as obca
from automat import stan as st
from automat.brama import BladOdpowiedzi

CV = (KORZEN / "dane" / "przyklad" / "zrodla" / "cv-anna.txt").read_text(
    encoding="utf-8"
)
UZYCIE = {
    "we": 1200,
    "we_cache_odczyt": 0,
    "we_cache_zapis": 0,
    "wy": 800,
    "usd": 0.0123,
}


class BladModelu(RuntimeError):
    pass


class Atrapa:
    """Brama zwracająca gotowy tekst (albo rzucająca wyjątek) i zapamiętująca wywołanie."""

    BladModelu = BladModelu

    def __init__(self, odpowiedz):
        self.odpowiedz = odpowiedz
        self.wywolania = []

    def zapytaj(self, krok, system, tresc, model, timeout, prob=1, system_staly=""):
        self.wywolania.append(
            {"krok": krok, "system": system, "tresc": tresc, "model": model}
        )
        if isinstance(self.odpowiedz, Exception):
            self.odpowiedz.uzycie = dict(UZYCIE)
            raise self.odpowiedz
        return self.odpowiedz, dict(UZYCIE)


def fakt(
    tresc,
    cytat,
    temat="doswiadczenie",
    sekcja="Firma Przykładowa sp. z o.o. · 2021 – obecnie",
    znacznik="",
):
    return {
        "temat": temat,
        "sekcja": sekcja,
        "tresc": tresc,
        "cytat": cytat,
        "znacznik": znacznik,
        "liczba": False,
    }


def odp(*fakty):
    return json.dumps({"fakty": list(fakty)}, ensure_ascii=False)


class TestBramkaCytatu(unittest.TestCase):
    def test_bez_cytatu_i_cytat_spoza_tekstu_ida_do_niepewnych(self):
        w = bw.wyciagnij(
            CV,
            Atrapa(
                odp(
                    fakt("Prowadzi kampanie płatne.", ""),
                    fakt(
                        "Prowadzi kampanie w TikToku.",
                        "kampanie w TikToku dla marek modowych",
                    ),
                )
            ),
            "m",
        )
        self.assertEqual(w["pewne"], [])
        self.assertEqual(len(w["niepewne"]), 2)
        self.assertTrue(all(f["powod"] == bw.POWODY["cytat"] for f in w["niepewne"]))

    def test_dobry_fakt_jest_pewny_z_plikiem(self):
        w = bw.wyciagnij(
            CV,
            Atrapa(
                odp(
                    fakt(
                        "Wysyła newsletter do bazy 12 tysięcy adresów.",
                        "newsletter dla bazy 12 tysięcy adresów",
                    ),
                    fakt(
                        "**Angielski** — B2.", "angielski B2", temat="jezyki", sekcja=""
                    ),
                    fakt(
                        "Podstawy HTML.",
                        "podstawy HTML",
                        temat="umiejetnosci",
                        sekcja="Strony internetowe",
                        znacznik="⚠",
                    ),
                )
            ),
            "m",
        )
        self.assertEqual(len(w["pewne"]), 3, w["niepewne"])
        self.assertEqual(
            [f["plik"] for f in w["pewne"]],
            [
                "00-rdzen/doswiadczenie.md",
                "00-rdzen/jezyki.md",
                "10-umiejetnosci/strony-internetowe.md",
            ],
        )
        self.assertTrue(w["pewne"][0]["liczba"])
        self.assertEqual(w["pewne"][2]["znacznik"], "⚠")

    def test_cytat_z_innymi_odstepami_wielkoscia_liter_i_bez_ogonkow(self):
        w = bw.wyciagnij(
            CV,
            Atrapa(
                odp(
                    fakt("Raportuje wyniki w arkuszu.", "RAPORTUJE  wyniki\nw arkuszu"),
                    fakt(
                        "Licencjat.",
                        "licencjat z zarzadzania",
                        temat="edukacja",
                        sekcja="",
                    ),
                )
            ),
            "m",
        )
        self.assertEqual(len(w["pewne"]), 2, w["niepewne"])

    def test_liczba_spoza_cytatu_i_podniesiona_ranga_ida_do_niepewnych(self):
        w = bw.wyciagnij(
            CV,
            Atrapa(
                odp(
                    fakt(
                        "Wysyła newsletter do bazy 15 tysięcy adresów.",
                        "Buduje i wysyła newsletter",
                    ),
                    fakt(
                        "Zarządzała zespołem przygotowującym treści.",
                        "Przygotowywała treści do mediów społecznościowych",
                        sekcja="Agencja Wzorowa · 2019 – 2021",
                    ),
                    fakt("Coś.", "Google Ads", temat="hobby"),
                    fakt("Coś.", "Google Ads", znacznik="⛔"),
                    fakt("", "Google Ads"),
                )
            ),
            "m",
        )
        self.assertEqual(w["pewne"], [])
        self.assertEqual(
            [f["powod_klucz"] for f in w["niepewne"]],
            ["liczba", "ranga", "temat", "znacznik", "pusty"],
        )

    def test_powtorzony_fakt_raz(self):
        f = fakt("Prowadzi kampanie płatne.", "Prowadzi kampanie płatne")
        self.assertEqual(len(bw.wyciagnij(CV, Atrapa(odp(f, f)), "m")["pewne"]), 1)

    def test_odpowiedz_bez_json_albo_bez_listy(self):
        for tekst in ("nie wiem", '{"inne": 1}'):
            with self.assertRaises(BladOdpowiedzi):
                bw.wyciagnij(CV, Atrapa(tekst), "m")

    def test_pusty_tekst(self):
        with self.assertRaises(ValueError):
            bw.wyciagnij("  \n", Atrapa(odp()), "m")

    def test_uklad_firmy_i_dat_nie_odrzuca_faktow_roli(self):
        self.assertNotIn("sekcja", bw.POWODY)
        fakty_odp = {
            "fakty": [
                fakt(
                    "**Stanowisko** — Specjalistka.",
                    "Specjalistka",
                    sekcja="Firma Alfa · 03/2019 – 05/2022",
                ),
                fakt(
                    "Prowadziła wdrożenia dla 8 klientów rocznie.",
                    "Prowadziła wdrożenia dla 8 klientów rocznie",
                    sekcja="Firma Alfa · 03/2019 – 05/2022",
                ),
                fakt(
                    "Przygotowywała raporty kwartalne.",
                    "Przygotowywała raporty kwartalne",
                    sekcja="Firma Alfa · 03/2019 – 05/2022",
                ),
            ]
        }
        wiersze_obowiazkow = (
            "- Prowadziła wdrożenia dla 8 klientów rocznie.\n"
            "- Przygotowywała raporty kwartalne.\n"
        )
        uklady = {
            "daty_pod_firma": f"Specjalistka | Firma Alfa\n03/2019 – 05/2022\n{wiersze_obowiazkow}",
            "daty_nad_firma": f"03/2019 – 05/2022\nSpecjalistka | Firma Alfa\n{wiersze_obowiazkow}",
            "w_jednej_linii": f"Specjalistka | Firma Alfa · 03/2019 – 05/2022\n{wiersze_obowiazkow}",
        }
        for nazwa, tekst in uklady.items():
            with self.subTest(uklad=nazwa):
                w = bw.rozdziel(fakty_odp, tekst)
                self.assertEqual(w["niepewne"], [], nazwa)
                self.assertEqual(len(w["pewne"]), 3, nazwa)
                self.assertTrue(
                    all(f["sekcja"] == "Firma Alfa · 03/2019 – 05/2022" for f in w["pewne"]),
                    nazwa,
                )

    def test_cytat_i_liczba_nadal_odrzucaja_przy_rozdzielonych_datach(self):
        tekst = (
            "Specjalistka | Firma Alfa\n"
            "03/2019 – 05/2022\n"
            "- Prowadziła wdrożenia dla 8 klientów rocznie.\n"
        )
        w = bw.rozdziel(
            {
                "fakty": [
                    fakt(
                        "Tworzyła aplikacje mobilne.",
                        "Tworzyła aplikacje mobilne dla banków",
                        sekcja="Firma Alfa · 03/2019 – 05/2022",
                    ),
                    fakt(
                        "Prowadziła wdrożenia dla 12 klientów rocznie.",
                        "Prowadziła wdrożenia dla 8 klientów rocznie",
                        sekcja="Firma Alfa · 03/2019 – 05/2022",
                    ),
                ]
            },
            tekst,
        )
        self.assertEqual(w["pewne"], [])
        self.assertEqual([f["powod_klucz"] for f in w["niepewne"]], ["cytat", "liczba"])

    def test_pdf_zlozony_przez_zrob_pdf_bez_odrzucania_firmy_ani_dat(self):
        spec = importlib.util.spec_from_file_location("zrob_pdf_test", KORZEN / "bin/zrob-pdf.py")
        druk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(druk)
        if not any(Path(p).exists() for p in druk.CHROME_KANDYDACI):
            self.skipTest("Brak Chrome/Chromium")
        html = (
            "<h1>Zofia Przykładowa</h1>"
            "<p>Specjalistka ds. operacji i analityki.</p>"
            "<section><h2>Doświadczenie</h2>"
            "<article><h3>Specjalistka | Firma Alfa</h3>\n"
            "<time>03/2019 – 05/2022</time>\n"
            "<ul><li>Prowadziła wdrożenia dla 8 klientów rocznie.</li>"
            "<li>Przygotowywała raporty kwartalne dla zarządu.</li></ul></article>"
            "<article><h3>Starsza analityczka | Studio Beta</h3>\n"
            "<time>06/2022 – 11/2025</time>\n"
            "<ul><li>Automatyzowała zestawienia z 4 baz danych.</li>"
            "<li>Współpracowała z działem sprzedaży przy ofertowaniu.</li></ul></article>"
            "</section>"
        )
        with tempfile.TemporaryDirectory() as t:
            kat = Path(t)
            plik_html = kat / "cv.html"
            plik_pdf = kat / "cv.pdf"
            plik_html.write_text(html, encoding="utf-8")
            with mock.patch.object(sys, "argv", ["zrob-pdf.py", str(plik_html), "-o", str(plik_pdf)]):
                druk.main()
            tekst = cv_plik.tekst_z_pliku("cv.pdf", plik_pdf.read_bytes())
        w = bw.rozdziel(
            {
                "fakty": [
                    fakt("**Stanowisko** — Specjalistka.", "Specjalistka", sekcja="Firma Alfa · 03/2019 – 05/2022"),
                    fakt("Prowadziła wdrożenia dla 8 klientów rocznie.", "Prowadziła wdrożenia dla 8 klientów rocznie", sekcja="Firma Alfa · 03/2019 – 05/2022"),
                    fakt("Przygotowywała raporty kwartalne dla zarządu.", "Przygotowywała raporty kwartalne dla zarządu", sekcja="Firma Alfa · 03/2019 – 05/2022"),
                    fakt("**Stanowisko** — Starsza analityczka.", "Starsza analityczka", sekcja="Studio Beta · 06/2022 – 11/2025"),
                    fakt("Automatyzowała zestawienia z 4 baz danych.", "Automatyzowała zestawienia z 4 baz danych", sekcja="Studio Beta · 06/2022 – 11/2025"),
                    fakt("Współpracowała z działem sprzedaży przy ofertowaniu.", "Współpracowała z działem sprzedaży przy ofertowaniu", sekcja="Studio Beta · 06/2022 – 11/2025"),
                ]
            },
            tekst,
        )
        self.assertEqual(w["niepewne"], [])
        self.assertEqual(len(w["pewne"]), 6)

    def test_tresc_ze_znakiem_albo_adnotacja_do_niepewnych(self):
        w = bw.wyciagnij(
            CV,
            Atrapa(odp(fakt("⛔ Nie robiła X.", "Google Ads", temat="umiejetnosci", sekcja="A"), fakt("x _(potw. 2026-01-01, z CV)_", "Google Ads", temat="umiejetnosci", sekcja="A"))),
            "m",
        )
        self.assertEqual([f["powod_klucz"] for f in w["niepewne"]], ["format", "format"])

    def test_kontakt_nie_trafia_do_pliku_skladanego_z_ustawien(self):
        self.assertEqual(bw.plik_tematu("kontakt", ""), "00-rdzen/profil.md")


class TestWywolanieIZuzycie(unittest.TestCase):
    def test_krok_etap_prompt_i_tresc(self):
        a = Atrapa(odp())
        bw.wyciagnij(CV, a, "model-x")
        w = a.wywolania[0]
        self.assertEqual((w["krok"], w["model"]), ("baza_wyciag", "model-x"))
        self.assertIn("fakt to skrót cytatu", w["system"])
        self.assertTrue(obca.w_granicach(w["tresc"], "12 tysięcy"))

    def test_zuzycie_w_stan_db(self):
        s = st.Stan(":memory:")
        bw.wyciagnij(
            CV,
            Atrapa(odp(fakt("Prowadzi kampanie płatne.", "Prowadzi kampanie płatne"))),
            "m",
            stan=s,
            wysilek="medium",
        )
        k = s.kroki_oferty(0, 0)
        self.assertEqual(len(k), 1)
        self.assertEqual(
            (k[0]["bieg"], k[0]["krok"], k[0]["wynik"], k[0]["usd"], k[0]["wysilek"]),
            ("baza", "baza_wyciag", "ok", 0.0123, "medium"),
        )
        self.assertEqual(k[0]["powod"], "pewne=1 niepewne=0")

    def test_blad_modelu_zapisany_i_przekazany(self):
        s = st.Stan(":memory:")
        with self.assertRaises(BladModelu):
            bw.wyciagnij(CV, Atrapa(BladModelu("brak odpowiedzi")), "m", stan=s)
        self.assertEqual(s.kroki_oferty(0, 0)[0]["wynik"], "blad")

    def test_zapis_zrodla(self):
        with tempfile.TemporaryDirectory() as t:
            a = bw.zapisz_zrodlo(t, "tekst", "2026-11-08")
            b = bw.zapisz_zrodlo(t, "tekst 2", "2026-11-08")
            self.assertEqual(
                (a.name, b.name), ("cv-2026-11-08.txt", "cv-2026-11-08-2.txt")
            )
            self.assertEqual(Path(b).read_text(encoding="utf-8"), "tekst 2")


if __name__ == "__main__":
    unittest.main()
