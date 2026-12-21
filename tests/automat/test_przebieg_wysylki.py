"""Przebieg wysyłki (faza 3) z atrapą bramki i Safari: próba, wysyłka, tryb ręczny, zatrzymania, dowód."""

import contextlib
import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_safari import (
    KANDYDAT,
    AtrapaBramyAgenta,
    AtrapaKlienta,
    AtrapaSafari,
    BladModelu,
    pole,
    teczka,
)
from automat import dowod
from automat import narzedzia_agenta as na
from automat import stan as st
from automat.konfiguracja import Konfiguracja, System
from automat.przebieg_wysylki import Przebieg

ASHBY = System(
    "ashby",
    ("jobs.ashbyhq.com",),
    przycisk_wysylki=("Submit Application",),
    wzorzec_potwierdzenia=("Thanks for applying",),
)


def kon(zaliczony=False):
    systemy = {"ashby": System(**{**ASHBY.__dict__, "zaliczony": zaliczony})}
    dane = {
        "sciezki": {"repo": str(pomoc.KORZEN)},
        "limity": {"agent_s": 60, "czekaj_na_potwierdzenie_s": 10},
        "modele": {
            "dostawca": "claude-cli",
            "wysilek": "medium",
            "wysylka": "sonnet",
            "nowy_system": "opus",
        },
    }
    return Konfiguracja(dane, systemy)


def strona(tekst="Alfa Studio — Marketing Automation Specialist. Apply now."):
    return {
        "adres": "https://jobs.ashbyhq.com/alfa/1/application",
        "tekst": tekst,
        "pola": [
            pole("p1", "text", "Name", wymagane=True, wartosc=""),
            pole("p2", "file", "Resume", wymagane=True, pliki=[]),
            pole("p3", "textarea", "Cover letter", wartosc=""),
        ],
        "przyciski": [{"sel": "p9", "tekst": "Submit Application", "typ": "submit"}],
    }


def agent_wypelnia(pliki=("CV-Anna-Alfa.pdf",)):
    """Atrapa modelu: wypełnia imię i pliki przez prawdziwe narzędzie agenta na atrapie Safari."""

    def dzialanie(zadanie, dozwolone):
        b = na.Bieg(os.environ["CVM_BIEG"], safari=dzialanie.safari)
        na.wykonaj(b, "wpisz", ["p1", "Anna"])
        for p in pliki:
            na.wykonaj(b, "plik", ["p2", p])
        return 'Gotowe. {"status": "gotowe"}'

    return dzialanie


def uruchom(
    tryb="proba",
    safari=None,
    dzialanie=None,
    zaliczony=False,
    teczka_=None,
    po_kliku=None,
):
    s = safari or AtrapaSafari(strona(), po_kliku)
    d = dzialanie or agent_wypelnia()
    d.safari = s
    k = AtrapaKlienta()
    brama = AtrapaBramyAgenta(d)
    with contextlib.ExitStack() as stos:
        t = teczka_ or teczka(
            list_=False,
            katalog=stos.enter_context(tempfile.TemporaryDirectory()),
        )
        p = Przebieg(
            kon(zaliczony),
            {"id": 3, "tab": 625, "wiersz": 7, "tryb": tryb},
            t,
            s,
            brama,
            k,
            KANDYDAT,
            spij=lambda _s: None,
        )
        with mock.patch.object(na.time, "sleep"):
            stan, powod, wynik = p.uruchom()
    return stan, powod, wynik, k, brama, s


class TestPrzebieg(unittest.TestCase):
    def test_proba_wypelnia_i_nie_klika(self):
        stan, powod, wynik, k, brama, s = uruchom("proba")
        self.assertEqual(stan, st.PROBA, powod)
        self.assertEqual(k.kliki, [])
        self.assertNotIn(("klik", "p9"), s.wywolania)
        self.assertEqual(dowod.braki_schematu(wynik), [])
        self.assertTrue(wynik["firma"]["zgodna"])
        self.assertTrue(wynik["pliki"][0]["potwierdzony"], wynik["pliki"])
        self.assertIn("narzedzia_agenta.py:*)", brama.wywolania[0]["dozwolone"])
        self.assertEqual(brama.wywolania[0]["model"], "opus")  # system niezaliczony

    def test_dowod_w_teczce(self):
        t = teczka(list_=False, test=self)
        uruchom("proba", teczka_=t)
        kat = next((t / "_wysylka").iterdir())
        self.assertTrue((kat / "wynik.json").is_file())
        self.assertTrue((kat / "tekst-przed.txt").is_file())
        self.assertEqual(json.loads((kat / "wynik.json").read_text())["tryb"], "proba")

    def test_dlugi_raport_agenta_w_dowodzie_w_calosci(self):
        """Surowy tekst raportu jest ucinany do 1500 znaków, ale sparsowany raport trafia do dowodu cały."""
        adres = "https://www.pracuj.pl/aplikowanie/formularz-pracodawcy/1005195867?apid=" + "a1b2c3d4-" * 20
        sposob = [
            {"adres": adres, "sposob": "ekran pośredni", "cytat": "Pracodawca prosi o wypełnienie " * 20},
            {"adres": adres + "&oca=None&acv=0", "sposob": "ekran pośredni", "cytat": "Kontynuuj aplikowanie " * 20},
        ]
        raport = json.dumps(
            {"status": "stop", "powod": "ekran pośredni", "wypelnione": [], "pominiete": [], "sposob": sposob},
            ensure_ascii=False,
        )
        self.assertGreater(len(raport), 1500)
        t = teczka(list_=False, test=self)
        stan, *_ = uruchom("proba", teczka_=t, dzialanie=lambda z, d: raport)
        self.assertEqual(stan, st.ZATRZYMANA)
        kat = next((t / "_wysylka").iterdir())
        agent = json.loads((kat / "wynik.json").read_text(encoding="utf-8"))["agent"]
        self.assertEqual(len(agent["raport"]), 1500)
        self.assertEqual(agent["raport_json"]["status"], "stop")
        self.assertEqual(agent["raport_json"]["powod"], "ekran pośredni")
        self.assertEqual(agent["raport_json"]["sposob"], sposob)

    def test_inna_firma_zatrzymuje_przed_agentem(self):
        stan, powod, _, _, brama, _ = uruchom(
            "proba", AtrapaSafari(strona("Beta Corp — Data Scientist"))
        )
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("inna firma", powod)
        self.assertEqual(brama.wywolania, [])

    def test_zmieniony_plik_zatrzymuje_bez_safari(self):
        t = teczka(list_=False, test=self)
        (t / "CV-Anna-Alfa.pdf").write_bytes(b"inne")
        stan, powod, _, _, _, s = uruchom("proba", teczka_=t)
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("sha256", powod)
        self.assertEqual(s.wywolania, [])

    def test_blad_modelu_to_zatrzymanie(self):
        stan, powod, *_ = uruchom("proba", dzialanie=lambda z, d: BladModelu("limit"))
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("błąd modelu", powod)

    def test_agent_stop_to_zatrzymanie(self):
        stan, powod, *_ = uruchom(
            "proba", dzialanie=lambda z, d: '{"status": "stop", "powod": "logowanie"}'
        )
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("logowanie", powod)

    def test_wymagane_puste_to_zatrzymanie(self):
        stan, powod, wynik, *_ = uruchom(
            "proba", dzialanie=lambda z, d: '{"status": "gotowe"}'
        )
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("Name", " ".join(wynik["puste_wymagane"]))

    def test_wyslij_klika_po_znaczniku_i_znajduje_potwierdzenie(self):
        po = {
            "p9": {
                "adres": "https://jobs.ashbyhq.com/alfa/1/done",
                "tekst": "Thanks for applying!",
            }
        }
        stan, powod, wynik, k, _, s = uruchom("wyslij", zaliczony=True, po_kliku=po)
        self.assertEqual(stan, st.WYSLANA, powod)
        self.assertEqual(k.kliki, [3])
        self.assertIn(("klik", "p9"), s.wywolania)
        self.assertTrue(wynik["kliknieto_wyslij"])

    def test_wyslij_bez_potwierdzenia_to_niepotwierdzona(self):
        stan, *_ = uruchom("wyslij", zaliczony=True)
        self.assertEqual(stan, st.WYSLANA_NIEPOTW)

    def test_reczna_czeka_na_wlasciciela_i_nie_klika(self):
        class SafariWlasciciela(AtrapaSafari):
            """Czwarty odczyt adresu: właściciel kliknął wysyłkę, strona pokazuje podziękowanie."""

            n = 0

            def adres(self):
                self.n += 1
                if self.n >= 4:
                    self.strona.update(adres="https://jobs.ashbyhq.com/alfa/1/done", tekst="Thanks for applying!")
                return self.strona["adres"]

        stan, powod, wynik, k, _, s = uruchom("reczna", safari=SafariWlasciciela(strona()))
        self.assertEqual(stan, st.WYSLANA, powod)
        self.assertEqual(k.kliki, [])
        self.assertNotIn(("klik", "p9"), s.wywolania)
        self.assertIn("thanks for applying", wynik["potwierdzenie"]["cytat"])

    def test_reczna_bez_reakcji_to_zatrzymanie(self):
        stan, powod, *_ = uruchom("reczna")
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("Nie potwierdzono wysyłki", powod)

    def test_klikam_bez_serwera_to_zatrzymanie_bez_kliku(self):
        from automat.klient_serwera import BladSerwera

        class KlientBezSerwera(AtrapaKlienta):
            def klikam(self, id_):
                raise BladSerwera("serwer strony nie odpowiada")

        s = AtrapaSafari(strona())
        d = agent_wypelnia()
        d.safari = s
        p = Przebieg(kon(True), {"id": 3, "tab": 625, "wiersz": 7, "tryb": "wyslij"}, teczka(list_=False, test=self),
                     s, AtrapaBramyAgenta(d), KlientBezSerwera(), KANDYDAT, spij=lambda _s: None)
        with mock.patch.object(na.time, "sleep"):
            stan, powod, wynik = p.uruchom()
        self.assertEqual(stan, st.ZATRZYMANA, powod)
        self.assertNotIn(("klik", "p9"), s.wywolania)
        self.assertFalse(wynik["kliknieto_wyslij"])

    def test_potwierdzenie_widoczne_po_agencie_w_probie_to_wyslana(self):
        def agent_wysyla_bokiem(zadanie, dozwolone):
            agent_wysyla_bokiem.safari.strona.update(tekst="Thanks for applying!")
            return '{"status": "gotowe"}'

        stan, powod, *_ = uruchom("proba", dzialanie=agent_wysyla_bokiem)
        self.assertEqual(stan, st.WYSLANA, powod)

    def test_system_spoza_listy(self):
        stan, powod, *_ = uruchom(
            "proba", teczka_=teczka(kanal="https://inny.example.test/1", list_=False, test=self)
        )
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn("Brak ustawień wysyłki dla tej strony", powod)


if __name__ == "__main__":
    unittest.main()
