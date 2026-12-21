"""Potok fazy 2 na atrapie bramy: kolejność kroków, pliki teczki, stan końcowy i wpisy kosztów w `kroki`."""

import json
import unittest
from unittest import mock

import atrapa_bramy as ab
from automat import stan as st

KOLEJNOSC = [
    "wiersz",
    "tryb",
    "kanal",
    "zywotnosc",
    "formularz",
    "oferta",
    "ocena",
    "research",
    "cv",
    "list",
    "odpowiedzi",
    "jak-aplikowac",
    "weryfikacja",
    "pdf",
    "wyjscie",
]
PLIKI = [
    "oferta.md",
    "ocena.md",
    "research-firmy.md",
    "cv-dopasowane.html",
    "cv-dopasowane.md",
    "uzasadnienie-zmian.md",
    "list-motywacyjny.md",
    "odpowiedzi-formularza-alfa-studio.md",
    "weryfikacja.md",
    "jak-aplikowac.md",
    "do-wysylki.json",
    "pytania.md",
    "raport.html",
    "formularz.json",
    "CV-Anna-Przykladowa-Alfa-Studio.pdf",
    "Cover-Letter-Anna-Przykladowa-Alfa-Studio.pdf",
]


def uruchom(test, **kw):
    p, stan, wyniki = ab.zbuduj(test=test, **kw)
    with (
        mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
        mock.patch(
            "automat.teczka.strony_pdf",
            return_value=kw.pop("strony", 2) if "strony" in kw else 2,
        ),
    ):
        wynik = p.przetworz(625, 7)
    return wynik, stan, wyniki, p


class TestSciezkaSzczesliwa(unittest.TestCase):
    def setUp(self):
        self.wynik, self.stan, self.wyniki, self.p = uruchom(self)
        self.kat = next(self.wyniki.glob("alfa-studio-*"))

    def test_stan_koncowy_cv_gotowe(self):
        self.assertEqual(self.wynik, st.CV_GOTOWE)
        self.assertTrue(
            self.stan.aplikacja(625, 7)["powod"].startswith("teczka: alfa-studio-")
        )

    def test_kolejnosc_krokow(self):
        self.assertEqual([k["krok"] for k in self.stan.kroki_oferty(625, 7)], KOLEJNOSC)
        self.assertTrue(all(k["wynik"] == "ok" for k in self.stan.kroki_oferty(625, 7)))

    def test_pliki_teczki(self):
        brak = [n for n in PLIKI if not (self.kat / n).is_file()]
        self.assertEqual(brak, [])

    def test_do_wysylki_ma_sha256_plikow(self):
        d = json.loads((self.kat / "do-wysylki.json").read_text())
        self.assertEqual(set(d["sha256"]), {d["cv"], d["list"]})
        self.assertTrue(all(len(h) == 64 for h in d["sha256"].values()))

    def test_koszt_krokow_modelu_i_zero_dla_kodu(self):
        kroki = {k["krok"]: k for k in self.stan.kroki_oferty(625, 7)}
        self.assertEqual(kroki["tryb"]["usd"], 0)
        self.assertEqual(kroki["cv"]["usd"], 0.25)
        self.assertEqual(kroki["cv"]["model"], "claude-opus-5-5")
        self.assertEqual(kroki["ocena"]["model"], "claude-sonnet-5-5")
        self.assertEqual(kroki["ocena"]["usd"], 0.25)  # jedno wywołanie: zdania o brakach i luki
        self.assertEqual(
            kroki["weryfikacja"]["usd"], 5 * 0.25
        )  # pięć filtrów, jedna runda
        self.assertGreater(self.stan.koszt_oferty(625, 7)["usd"], 2)

    def test_piec_filtrow_osobno(self):
        filtry = [w for w in self.p.brama.wywolania if w.startswith("filtr-")]
        self.assertEqual(len(filtry), 5)
        self.assertEqual(len(set(filtry)), 5)

    def test_baserow_bez_zapisu(self):
        self.assertEqual(self.p.magazyn.zapisy, [])

    def test_przejscia_w_dzienniku(self):
        do = [
            r["do_stanu"]
            for r in self.stan.db.execute("SELECT do_stanu FROM decyzje ORDER BY id")
        ]
        self.assertEqual(do, [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE])


class TestWarianty(unittest.TestCase):
    def test_tylko_cv_bez_listu(self):
        n = ab.AtrapaNarzedzi()
        n.ustaw["zwiad_api"]["werdykt_kanalu"] = "TYLKO CV"
        wynik, stan, wyniki, p = uruchom(self, narzedzia=n)
        kat = next(wyniki.glob("alfa-studio-*"))
        self.assertEqual(wynik, st.CV_GOTOWE)
        self.assertFalse((kat / "list-motywacyjny.md").exists())
        self.assertIn("List pominięty", (kat / "weryfikacja.md").read_text())
        self.assertNotIn("list", p.brama.wywolania)

    def test_deklaracja_wymagana_daje_czeka(self):
        n = ab.AtrapaNarzedzi()
        n.ustaw["zwiad_api"]["pola"].append(
            {
                "id": "5",
                "etykieta": "What is your expected salary?",
                "typ": "tekst",
                "wymagane": True,
                "opcje": [],
            }
        )
        wynik, stan, wyniki, _ = uruchom(self, narzedzia=n)
        self.assertEqual(wynik, st.CZEKA)
        tekst = (next(wyniki.glob("alfa-studio-*")) / "pytania.md").read_text()
        self.assertIn("expected salary", tekst)
        self.assertIn("(blokuje)", tekst)

    def test_brak_kandydata_daje_czeka_na_pola_kontaktowe(self):
        wynik, *_ = uruchom(self, kandydat=False)
        self.assertEqual(wynik, st.CZEKA)

    def test_ponowny_bieg_uzywa_tej_samej_teczki(self):
        wynik, stan, wyniki, p = uruchom(self)
        stan.przejdz(625, 7, st.ODRZUCONA, "test")
        stan.db.execute("DELETE FROM aplikacje")
        stan.przejdz(
            625, 7, st.WYBRANA, "test", "", {"firma": "Alfa Studio", "tytul": "x"}
        )
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            p.przetworz(625, 7)
        self.assertEqual(len(list(wyniki.glob("alfa-studio-*"))), 1)


if __name__ == "__main__":
    unittest.main()
