"""Strażnicy narzędzia agenta (faza 3) na atrapie Safari: wysyłka, wartości spoza teczki, zgody, pliki, kolejność, przeskok."""

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import KANDYDAT, TRESC_WIADOMOSCI, AtrapaSafari, pole, teczka
from automat import narzedzia_agenta as na
from automat.przebieg_wysylki import pliki_teczki

STRONA = {
    "adres": "https://www.pracuj.pl/aplikowanie/formularz/1",
    "tekst": "Formularz aplikacyjny",
    "pola": [
        pole("p1", "textarea", "Wiadomość do pracodawcy", maxlength=500),
        pole(
            "p2", "email", "Adres e-mail", readOnly=True, wartosc="konto@example.test"
        ),
        pole("p3", "file", "Dodatkowe załączniki", pliki=[]),
        pole("p4", "file", "CV", wymagane=True, pliki=[]),
        pole("p5", "checkbox", "Zgoda na przyszłe rekrutacje"),
        pole("p6", "radio", "Yes", nazwa="angielski"),
    ],
    "przyciski": [
        {"sel": "p7", "tekst": "Wyślij formularz", "typ": "submit"},
        {"sel": "p8", "tekst": "Dalej", "typ": "button"},
    ],
}
SYSTEM = {
    "nazwa": "pracuj",
    "przycisk_wysylki": ["Wyślij formularz"],
    "kolejnosc_plikow": ["list", "cv"],
    "pliki_w_probie": False,
    "wzorzec_potwierdzenia": ["kwestionariusz.pracuj.pl"],
}


def bieg(test, tryb="proba", system=None, strona=None):
    kat = teczka(test=test)
    _, pliki = pliki_teczki(kat)
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    plik = Path(t.name) / "bieg.json"
    dane = {
        "okno": 7,
        "teczka": str(kat),
        "kandydat": KANDYDAT,
        "tryb": tryb,
        "system": system or SYSTEM,
        "pliki": pliki,
        "wgrane": [],
        "dziennik": str(plik.parent / "polecenia.jsonl"),
    }
    plik.write_text(json.dumps(dane))
    safari = AtrapaSafari(json.loads(json.dumps(strona or STRONA)))
    return na.Bieg(str(plik), safari), safari


class TestStraznicy(unittest.TestCase):
    def test_wiadomosc_z_sekcji_odpowiedzi(self):
        b, s = bieg(self)
        wynik = json.loads(
            na.wykonaj(
                b,
                "wpisz",
                ["p1", "--sekcja", "Wiadomość do pracodawcy"],
            )
        )
        self.assertTrue(wynik["ok"])
        self.assertEqual(s._element("p1")["wartosc"], TRESC_WIADOMOSCI)

    def test_wartosc_spoza_teczki_odmowa(self):
        b, s = bieg(self)
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "wpisz", ["p1", "Oczekuję 30 000 zł"])
        self.assertNotIn("ustaw", [w[0] for w in s.wywolania])

    def test_pole_tylko_do_odczytu_odmowa(self):
        b, _ = bieg(self)
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "wpisz", ["p2", "anna@example.test"])

    def test_przycisk_wysylki_odmowa_a_dalej_wolno(self):
        b, s = bieg(self)
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "klik", ["p7"])
        na.wykonaj(b, "klik", ["p8"])
        self.assertEqual([w for w in s.wywolania if w[0] == "klik"], [("klik", "p8")])

    def test_zgoda_opcjonalna_odmowa_odznaczenie_wolno(self):
        b, _ = bieg(self)
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "zaznacz", ["p5"])
        na.wykonaj(b, "odznacz", ["p5"])

    def test_radio_z_odpowiedzia_z_kandydata(self):
        b, s = bieg(self)
        na.wykonaj(b, "zaznacz", ["p6"])
        self.assertTrue(s._element("p6")["zaznaczone"])

    def test_w_probie_na_pracuj_nic_nie_wgrywamy(self):
        b, s = bieg(self, "proba")
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "plik", ["p3", "List-Anna-Alfa.pdf"])
        self.assertNotIn("plik", [w[0] for w in s.wywolania])

    def test_kolejnosc_list_przed_cv(self):
        b, _ = bieg(self, "wyslij")
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "plik", ["p4", "CV-Anna-Alfa.pdf"])
        with mock.patch.object(na.time, "sleep"):
            na.wykonaj(b, "plik", ["p3", "List-Anna-Alfa.pdf"])
            na.wykonaj(b, "plik", ["p4", "CV-Anna-Alfa.pdf"])
        self.assertEqual(b.d["wgrane"], ["List-Anna-Alfa.pdf", "CV-Anna-Alfa.pdf"])

    def test_plik_spoza_do_wysylki_odmowa(self):
        b, _ = bieg(self, "wyslij")
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "plik", ["p3", "inny.pdf"])

    def test_zmieniony_plik_odmowa(self):
        b, _ = bieg(self, "wyslij")
        Path(b.d["pliki"]["List-Anna-Alfa.pdf"]["sciezka"]).write_bytes(b"inna tresc")
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "plik", ["p3", "List-Anna-Alfa.pdf"])

    def test_przeskok_po_wgraniu_konczy_biegiem_stop(self):
        b, s = bieg(self, "wyslij")
        s.strona["adres"] = (
            "https://kwestionariusz.pracuj.pl/?aid=5"  # strona przeskoczyła po pliku
        )
        with mock.patch.object(na.time, "sleep"):
            wynik = json.loads(na.wykonaj(b, "plik", ["p3", "List-Anna-Alfa.pdf"]))
        self.assertIn("STOP", wynik["uwaga"])
        self.assertEqual(
            json.loads(Path(b.sciezka).read_text())["przeskok"], s.strona["adres"]
        )

    def test_dziennik_polecen(self):
        b, _ = bieg(self)
        b.dziennik("klik", ["p8"], "ok")
        self.assertIn('"klik"', Path(b.d["dziennik"]).read_text())


class TestUwagiKrytyka(unittest.TestCase):
    def test_zaznacz_na_przycisku_odmowa(self):
        b, s = bieg(self)
        for polecenie in ("zaznacz", "odznacz"):
            with self.assertRaises(na.Odmowa):
                na.wykonaj(b, polecenie, ["p7"])
        self.assertNotIn("zaznacz", [w[0] for w in s.wywolania])

    def test_plik_linkedin_na_przycisku_wysylki_odmowa(self):
        b, s = bieg(self, "wyslij", system={**SYSTEM, "pliki_w_probie": True})
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "plik-linkedin", ["p7", "List-Anna-Alfa.pdf"])
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "plik-linkedin", ["p1", "List-Anna-Alfa.pdf"])  # pole, nie przycisk
        self.assertNotIn(("klik", "p7"), s.wywolania)

    def test_przycisk_wysylki_na_ekranie_przegladu_odmowa(self):
        przeglad = {"adres": "https://www.linkedin.com/jobs/view/1", "tekst": "Przejrzyj aplikację",
                    "pola": [pole("p1", "checkbox", "Obserwuj firmę")],
                    "przyciski": [{"sel": "p2", "tekst": "Wyślij aplikację", "typ": ""}]}
        system = {"nazwa": "linkedin", "przycisk_wysylki": ["Wyślij aplikację"], "pliki_w_probie": True}
        b, s = bieg(self, "reczna", system=system, strona=przeglad)
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "klik", ["p2"])
        self.assertNotIn("klik", [w[0] for w in s.wywolania])

    def test_klik_na_polu_formularza_odmowa(self):
        b, _ = bieg(self)
        with self.assertRaises(na.Odmowa):
            na.wykonaj(b, "klik", ["p5"])  # zgoda opcjonalna nie przejdzie bokiem przez klik

    def test_w_trybie_recznym_plik_wysylajacy_wgrywa_wlasciciel(self):
        b, s = bieg(self, "reczna")
        with mock.patch.object(na.time, "sleep"):
            na.wykonaj(b, "plik", ["p3", "List-Anna-Alfa.pdf"])
            with self.assertRaises(na.Odmowa):
                na.wykonaj(b, "plik", ["p4", "CV-Anna-Alfa.pdf"])
        self.assertNotIn("kliknieto", b.d)

    def test_w_trybie_wysylki_plik_wysylajacy_po_znaczniku(self):
        b, _ = bieg(self, "wyslij")
        dz = Path(b.d["dziennik"]).with_name("dziennik-mac.jsonl")
        b.d.update(dziennik_mac=str(dz), zadanie_id=12)
        with mock.patch.object(na.time, "sleep"):
            na.wykonaj(b, "plik", ["p3", "List-Anna-Alfa.pdf"])
            self.assertFalse(dz.exists())  # list nie wysyła
            na.wykonaj(b, "plik", ["p4", "CV-Anna-Alfa.pdf"])
        wpis = json.loads(dz.read_text().splitlines()[-1])
        self.assertEqual((wpis["zdarzenie"], wpis["id"]), ("klikam", 12))
        self.assertIn("kliknieto", json.loads(Path(b.sciezka).read_text()))


if __name__ == "__main__":
    unittest.main()
