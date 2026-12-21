"""Testy modele.toml: jeden model dla etapów, nadpisania, błędy, pierwszeństwo, podpięcie w konfiguracjach."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from automat import konfiguracja as k
from automat import konfiguracja_mac as km
from automat.ustawienia_klucze_modele import ETAPY as ETAPY_PANELU

sys.path.insert(0, str(pomoc.KORZEN / "vps"))
import model_ustawienia as mu  # noqa: E402
import modele_plik as mp  # noqa: E402

PODSTAWA = '[model]\nmodel = "m-jeden"\n'
AUTOMAT = (
    'poziom = 1\n[baserow]\nurl = "https://b.test"\ntabele = [625]\n[sciezki]\nwyniki = "/x"\n'
    'stan_db = ":memory:"\n[strona]\nbind = "127.0.0.1"\nport = 1\ntoken = "token-testowy-0123456789"\n'
)
WYSYLKA = (
    'serwer = "http://127.0.0.1:1/t"\n[sciezki]\nwyniki = "/x"\nkandydat = "/k"\n'
    'systemy = "{sys}"\nstan = "/s"\n'
)


def zapisz(katalog, nazwa, tekst):
    p = Path(katalog) / nazwa
    p.write_text(tekst, encoding="utf-8")
    return p


class Podstawa(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        env = {k_: v for k_, v in os.environ.items() if k_ != mp.ZMIENNA}
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(mu.skonfiguruj, None)
        zapisz(self.d, "systemy.toml", '[lever]\ndomeny = ["jobs.lever.co"]\n')


class TestPlik(Podstawa):
    def test_jeden_model_wypelnia_wszystkie_etapy(self):
        r = mp.wczytaj(zapisz(self.d, "modele.toml", PODSTAWA))
        self.assertCountEqual(mp.ETAPY, (etap for etap, _ in ETAPY_PANELU))
        self.assertIn("baza_koszyki", mp.ETAPY)
        self.assertIn("baza_koszyki_porzadek", mp.ETAPY)
        self.assertIn("agent_oferty", mp.ETAPY)
        self.assertIn("baza_wyciag", mp.ETAPY)
        self.assertIn("baza_pytania", mp.ETAPY)
        self.assertIn("baza_odpowiedz", mp.ETAPY)
        self.assertEqual(r["etapy"], {e: "m-jeden" for e in mp.ETAPY})
        self.assertEqual((r["dostawca"], r["wysilek"], r["klucz"]), ("claude-cli", "medium", ""))

    def test_nadpisanie_zmienia_tylko_swoj_etap(self):
        r = mp.wczytaj(zapisz(self.d, "modele.toml", PODSTAWA + '[nadpisania]\ncv = "m-cv"\n'))
        self.assertEqual(r["etapy"]["cv"], "m-cv")
        self.assertEqual({v for e, v in r["etapy"].items() if e != "cv"}, {"m-jeden"})

    def test_wycofany_etap_ocena_ze_starszego_konta_nie_zatrzymuje_wczytania(self):
        r = mp.wczytaj(zapisz(self.d, "modele.toml", PODSTAWA + '[nadpisania]\nocena = "m-ocena"\ncv = "m-cv"\n'))
        self.assertNotIn("ocena", r["etapy"])
        self.assertEqual((r["etapy"]["cv"], r["etapy"]["research"]), ("m-cv", "m-jeden"))

    def test_bledy(self):
        przypadki = {
            "[model]\ndostawca = 'claude-cli'\n": "[model].model",
            PODSTAWA + 'dostawca = "inny"\n': "nieznany dostawca",
            PODSTAWA + "[nadpisania]\nzly_etap = 'x'\n": "nieznany etap",
            PODSTAWA + 'klucz = "sekret"\n': "keychain:",
        }
        for tekst, fraza in przypadki.items():
            with self.subTest(fraza):
                with self.assertRaises(mp.BladPlikuModeli) as c:
                    mp.wczytaj(zapisz(self.d, "modele.toml", tekst))
                self.assertIn(fraza, str(c.exception))
                self.assertIn("modele.toml", str(c.exception))

    def test_poprawne_klucze(self):
        for klucz in ("keychain:a", "plik:/x", "env:ZMIENNA"):
            r = mp.wczytaj(zapisz(self.d, "modele.toml", PODSTAWA + f'klucz = "{klucz}"\n'))
            self.assertEqual(r["klucz"], klucz)

    def test_zmienna_wygrywa_z_plikiem_obok(self):
        obok = zapisz(self.d, "modele.toml", PODSTAWA)
        inny = zapisz(self.d, "inny.toml", PODSTAWA)
        self.assertEqual(mp.znajdz(katalog_obok=self.d), obok)
        with mock.patch.dict(os.environ, {mp.ZMIENNA: str(inny)}):
            self.assertEqual(mp.znajdz(katalog_obok=self.d), inny)
            self.assertEqual(mp.znajdz(sciezka=obok), obok)

    def test_brak_pliku_to_none(self):
        self.assertIsNone(mp.znajdz(katalog_obok=self.d))


class TestPodpiecie(Podstawa):
    def test_konfiguracja_z_modele_toml(self):
        zapisz(self.d, "modele.toml", PODSTAWA + '[nadpisania]\ncv = "m-cv"\n')
        kon = k.wczytaj(str(zapisz(self.d, "automat.toml", AUTOMAT)))
        self.assertEqual(kon["modele.cv"], "m-cv")
        self.assertEqual(kon["modele.filtry"], "m-jeden")
        self.assertEqual(kon["modele.dostawca"], "claude-cli")

    def test_konfiguracja_bez_pliku_stare_wartosci(self):
        kon = k.wczytaj(str(zapisz(self.d, "automat.toml", AUTOMAT)))
        self.assertEqual(kon["modele.cv"], k.MODELE_DOMYSLNE["cv"])
        self.assertEqual(kon["modele.research"], k.MODELE_DOMYSLNE["research"])

    def test_konfiguracja_bez_pliku_ostrzega_na_stderr(self):
        bufor = io.StringIO()
        with contextlib.redirect_stderr(bufor):
            k.wczytaj(str(zapisz(self.d, "automat.toml", AUTOMAT)))
        self.assertIn("OSTRZEŻENIE: brak modele.toml", bufor.getvalue())

    def test_konfiguracja_bez_pliku_stara_sekcja_modele(self):
        kon = k.wczytaj(str(zapisz(self.d, "automat.toml", AUTOMAT + '[modele]\ncv = "x"\n')))
        self.assertEqual(kon["modele"]["cv"], "x")

    def test_skonfiguruj_z_plikow_bez_pliku_ostrzega(self):
        bufor = io.StringIO()
        with contextlib.redirect_stderr(bufor):
            mu.skonfiguruj_z_plikow({}, str(self.d))
        self.assertIn("OSTRZEŻENIE: brak modele.toml", bufor.getvalue())

    def test_konfiguracja_mac_z_modele_toml_i_bez(self):
        sys_plik = self.d / "systemy.toml"
        plik = zapisz(self.d, "wysylka-mac.toml", WYSYLKA.format(sys=sys_plik))
        self.assertEqual(km.wczytaj(str(plik))["modele.wysylka"], km.DOMYSLNE["modele"]["wysylka"])
        zapisz(self.d, "modele.toml", PODSTAWA)
        kon = km.wczytaj(str(plik))
        self.assertEqual((kon["modele.wysylka"], kon["modele.nowy_system"]), ("m-jeden", "m-jeden"))

    def test_skonfiguruj_z_plikow_z_plikiem(self):
        zapisz(self.d, "modele.toml", PODSTAWA + '[nadpisania]\nodsiew_agent = "m-agent"\n')
        mu.skonfiguruj_z_plikow({"model": {"prosty": "stary", "limit_agentow_3b": 9}}, str(self.d))
        u = mu.USTAWIENIA
        self.assertEqual((u["prosty"], u["agent"]), ("m-jeden", "m-agent"))
        self.assertEqual(u["limit_agentow_3b"], 9)

    def test_skonfiguruj_z_plikow_bez_pliku(self):
        mu.skonfiguruj_z_plikow({"model": {"prosty": "stary", "agent": "s2"}}, str(self.d))
        self.assertEqual((mu.USTAWIENIA["prosty"], mu.USTAWIENIA["agent"]), ("stary", "s2"))
        mu.skonfiguruj_z_plikow({}, str(self.d))
        self.assertEqual(mu.USTAWIENIA, mu.DOMYSLNE)


if __name__ == "__main__":
    unittest.main()
