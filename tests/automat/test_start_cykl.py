"""Testy kroku 7 kreatora: tabela kroków cyklu po próbie i przycisk „Uruchom pierwszy prawdziwy cykl”.

Prawdziwego cyklu nie uruchamiam nigdzie: polecenie startu (`start_cykl.polecenie`) i próby (`start_proba.polecenie`) podmieniam
na `python3 -c "..."`, który drukuje wiersze takie jak `cykl.py` i czeka na plik-sygnał, więc „w trakcie” jest deterministyczne.
"""

import os
import re
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from atrapa_procesu import proces
from test_strona_start import Podstawa

from automat import start_cykl as cykl
from automat import start_harmonogram as harm
from automat import start_krok7 as k7
from automat import start_proba as proba
from automat import start_stan as ss

WIERSZE_PROBY = (
    "[10:00:00] czujka   ok         kod=0 1.2 s\n"
    "[10:00:02] odsiew   na_sucho   kod=- 0.0 s opisany\n"
    "[10:00:02] wybor    ok         kod=0 0.1 s\n"
    "[10:00:03] potok    na_sucho   kod=- 0.0 s opisany\n"
    "[10:00:03] strona   ok         kod=0 0.3 s\n"
    "[10:00:04] koniec   ok         kod=0 0.0 s\n"
)


def program(kod: int, tresc: str = WIERSZE_PROBY, sygnal: str | None = None) -> list:
    """Polecenie-atrapa: czeka na plik `sygnal` (jeśli podany), drukuje `tresc`, a z PATH drukuje wiersz `PATH=...`."""
    czekaj = (
        f"import os,time\nwhile not os.path.exists({sygnal!r}): time.sleep(0.02)\n"
        if sygnal
        else ""
    )
    kod_pythona = f"{czekaj}import os,sys\nsys.stdout.write({tresc!r})\nprint('PATH=' + os.environ['PATH'])\nsys.exit({kod})"
    return [sys.executable, "-c", kod_pythona]


class TestJednostkowe(unittest.TestCase):
    def test_srodowisko_path_claude_na_poczatku_i_stale_katalogi_na_koncu(self):
        with mock.patch.object(harm, "katalog_claude", return_value="/opt/claude-bin"):
            sciezki = cykl.srodowisko("/a:/usr/bin:/b")["PATH"].split(os.pathsep)
        self.assertEqual(
            sciezki,
            ["/opt/claude-bin", "/a", "/usr/bin", "/b", "/usr/local/bin", "/bin"],
        )

    def test_srodowisko_bez_claude_i_bez_powtorzen(self):
        with mock.patch.object(harm, "katalog_claude", return_value=""):
            sciezki = cykl.srodowisko("")["PATH"].split(os.pathsep)
        self.assertEqual(sciezki, ["/usr/local/bin", "/usr/bin", "/bin"])

    def test_polecenie_to_prawdziwy_cykl_bez_na_sucho(self):
        kon = mock.Mock(plik=Path("/x/automat.toml"))
        self.assertEqual(
            cykl.polecenie(kon),
            [sys.executable, "-m", "automat.cykl", "--config", "/x/automat.toml", "--wymus"],
        )

    def test_kod_4_jest_opisany_slowami(self):
        self.assertIn("Inny cykl już trwa", cykl.opis_kodu(4))
        self.assertIn("kodem 7", cykl.opis_kodu(7))

    def test_tabela_pieciu_krokow_z_wydruku(self):
        html = k7.tabela("jakieś śmieci\n" + WIERSZE_PROBY)
        for nazwa in ("Szukanie ofert", "Ocena ofert", "Wybór ofert", "Przygotowanie zgłoszeń", "Aktualizacja panelu"):
            self.assertIn(f"<td>{nazwa}</td>", html)
        self.assertIn("tylko próba", html)
        self.assertNotIn("koniec", html.lower())
        self.assertEqual(k7.tabela("nic z cyklu"), "")

    def test_wydruk_tlumaczy_etykiety_i_zachowuje_powod(self):
        powod = "strona wymaga logowania, potok formularza 3b; czytam odsiew.toml"
        wydruk = f"[10:00:00] czujka   blad   kod=1 1.0 s {powod}\n[3b] Bez dociągania i bez bramek mechanicznych."
        self.assertEqual(
            k7.opis_wydruku(wydruk),
            f"[10:00:00] Szukanie ofert: błąd, kod=1 1.0 s {powod}\n"
            "Ponowne sprawdzenie opisu: Bez pobierania i bez sprawdzania podstawowych wymagań.",
        )

    def test_tabela_pokazuje_brak_wiersza_i_blad(self):
        html = k7.tabela(
            "[10:00:00] czujka   blad       kod=1 1.0 s boom\n[10:00:01] odsiew   zalezny    kod=- 0.0 s x\n"
        )
        self.assertIn("<td>błąd</td><td>1</td>", html)
        self.assertIn("pominięto", html)
        self.assertIn("brak wyniku", html)


class TestKrok7Cykl(Podstawa):
    def setUp(self):
        super().setUp()
        ss.oznacz(self.kon, 2)  # próba i cykl ruszają po zapisanej rozmowie „Czego szukasz”
        self.sygnal = self.dom / "sygnal"
        for cel, wartosc in (
            (
                cykl,
                "polecenie",
            ),  # zabezpieczenie: nic w tym pliku nie uruchomi prawdziwego cyklu
            (proba, "polecenie"),
        ):
            p = mock.patch.object(cel, wartosc, return_value=program(99))
            p.start()
            self.addCleanup(p.stop)
        self.pola_znacznika = {"znacznik": [self.znacznik()]}

    def znacznik(self):
        return self.formularz("start/7")["znacznik"][0]

    def udana_proba(self):
        with mock.patch.object(proba, "polecenie", return_value=program(0)):
            self.assertEqual(self.wyslij(7)[0], 303)
            self.poczekaj(proba.trwa)

    def poczekaj(self, trwa):
        for _ in range(150):
            if not trwa(self.kon):
                return
            time.sleep(0.05)
        self.fail("bieg nie skończył się w 7 s")

    def start_cyklu(
        self, kod=0, tresc=WIERSZE_PROBY.replace("na_sucho  ", "ok        ")
    ):
        self.udana_proba()
        p = mock.patch.object(
            cykl, "polecenie", return_value=program(kod, tresc, str(self.sygnal))
        )
        p.start()
        self.addCleanup(p.stop)
        return self.zadanie("POST", "start/7/cykl", self.pola_znacznika)

    def dokoncz(self):
        self.sygnal.write_text("ok")
        self.poczekaj(cykl.trwa)

    def test_po_udanej_probie_tabela_przycisk_i_kod(self):
        self.udana_proba()
        kod, html, _ = self.get("start/7")
        self.assertEqual(kod, 200)
        for nazwa in ("Szukanie ofert", "Ocena ofert", "Wybór ofert", "Przygotowanie zgłoszeń", "Aktualizacja panelu"):
            self.assertIn(f"<td>{nazwa}</td>", html)
        self.assertIn("kodem 0", html)
        self.assertIn("Uruchom pierwszy prawdziwy cykl", html)
        self.assertIn('action="start/7/cykl"', html)
        self.assertIn("kosztuje", html)
        self.assertNotIn(
            "python3 -m automat.cykl", html
        )  # zamiast polecenia do skopiowania jest przycisk
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html)

    def test_post_startu_303_i_stan_w_pliku_obok_stan_db(self):
        kod, _, nag = self.start_cyklu()
        self.assertEqual((kod, nag["Location"]), (303, f"{self.baza}/start/7"))
        self.assertTrue(cykl.trwa(self.kon))
        self.assertTrue(
            (cykl._katalog(self.kon) / "kreator-cykl.json").is_file()
        )
        self.dokoncz()

    def test_drugi_post_w_trakcie_to_409(self):
        self.assertEqual(self.start_cyklu()[0], 303)
        self.assertEqual(
            self.zadanie("POST", "start/7/cykl", self.pola_znacznika)[0], 409
        )
        self.dokoncz()

    def test_w_trakcie_strona_pokazuje_cykl_trwa_i_odswiez_bez_przycisku(self):
        self.start_cyklu()
        _, html, _ = self.get("start/7")
        self.assertIn("Cykl trwa", html)
        self.assertRegex(html, r'href="start/7"[^>]*>.*Odśwież')
        self.assertNotIn('action="start/7/cykl"', html)
        self.dokoncz()

    def test_po_koncu_strona_pokazuje_kod_tabele_i_link_do_panelu(self):
        self.start_cyklu()
        self.dokoncz()
        self.assertEqual(cykl.stan(self.kon)["kod"], 0)
        _, html, _ = self.get("start/7")
        self.assertIn("Cykl zakończył się (kod 0)", html)
        self.assertIn("<td>Szukanie ofert</td><td>gotowe</td><td>0</td>", html)
        self.assertRegex(html, r'<a[^>]*class="[^"]*btn-primary[^"]*"[^>]*href=""[^>]*>.*Przejdź do panelu</a>')
        self.assertNotIn("Cykl trwa", html)

    def test_kod_4_jest_pokazany_slowami_z_ponownym_przyciskiem(self):
        self.start_cyklu(4, "cykl: inny cykl już trwa\n")
        self.dokoncz()
        _, html, _ = self.get("start/7")
        self.assertIn("kod 4", html)
        self.assertIn("Inny cykl już trwa", html)
        self.assertIn("Uruchom cykl jeszcze raz", html)
        self.assertEqual(
            self.zadanie("POST", "start/7/cykl", self.pola_znacznika)[0], 303
        )  # po końcu wolno ponowić
        self.sygnal.write_text("ok")
        self.poczekaj(cykl.trwa)

    def test_cykl_dostaje_path_z_claude_i_stalymi_katalogami(self):
        with mock.patch.object(harm, "katalog_claude", return_value="/opt/claude-bin"):
            self.start_cyklu()
            self.dokoncz()
        wydruk = cykl.tekst_logu(self.kon)
        linia = next(l for l in wydruk.splitlines() if l.startswith("PATH="))
        sciezki = linia[len("PATH=") :].split(os.pathsep)
        self.assertEqual(sciezki[0], "/opt/claude-bin")
        for stale in ("/usr/local/bin", "/usr/bin", "/bin"):
            self.assertEqual(sciezki.count(stale), 1, stale)  # są i bez powtórzeń

    def test_zly_znacznik_to_403_i_cykl_nie_rusza(self):
        self.udana_proba()
        kod, _, _ = self.zadanie("POST", "start/7/cykl", {"znacznik": ["zly"]})
        self.assertEqual(kod, 403)
        self.assertIsNone(cykl.stan(self.kon))

    def test_nieznana_trasa_cyklu_to_404(self):
        self.assertEqual(
            self.zadanie("POST", "start/6/cykl", self.pola_znacznika)[0], 404
        )
        self.assertEqual(
            self.zadanie("POST", "start/7/cykl/x", self.pola_znacznika)[0], 404
        )

    def test_w_trakcie_proby_start_cyklu_to_409(self):
        with proces(proba, self.kon):
            self.assertTrue(proba.uruchom(self.kon))
            self.assertEqual(
                self.zadanie("POST", "start/7/cykl", self.pola_znacznika)[0], 409
            )
        self.assertIsNone(cykl.stan(self.kon))

    def test_stan_z_poprzedniego_uruchomienia_strony_nie_blokuje(self):
        cykl._zapisz(
            self.kon,
            {
                "start": cykl._teraz(),
                "koniec": "",
                "kod": None,
                "pid": os.getpid() + 100000,
            },
        )
        self.assertFalse(cykl.trwa(self.kon))
        self.assertEqual(self.start_cyklu()[0], 303)
        self.dokoncz()

    def test_nieudana_proba_nie_ma_przycisku_cyklu(self):
        with mock.patch.object(proba, "polecenie", return_value=program(3, "boom\n")):
            self.wyslij(7)
            self.poczekaj(proba.trwa)
        _, html, _ = self.get("start/7")
        self.assertIn("Próba nie udała się (kod 3)", html)
        self.assertNotIn("Uruchom pierwszy prawdziwy cykl", html)

    def test_nowa_proba_po_cyklu_przywraca_widok_proby(self):
        self.start_cyklu()
        self.dokoncz()
        time.sleep(1.1)  # stan zapisuje czas z dokładnością do sekundy
        with mock.patch.object(proba, "polecenie", return_value=program(0)):
            self.assertEqual(self.zadanie("POST", "start/7", self.pola_znacznika)[0], 303)  # po udanym cyklu strona nie ma formularza próby
            self.poczekaj(proba.trwa)
        _, html, _ = self.get("start/7")
        self.assertIn("Próba udała się", html)
        self.assertNotIn("Cykl zakończył się", html)


class TestNieudanaProba(Podstawa):
    def setUp(self):
        super().setUp()
        ss.oznacz(self.kon, 2)  # próba rusza po zapisanej rozmowie „Czego szukasz”

    def proba_z(self, kod, tresc):
        with mock.patch.object(proba, "polecenie", return_value=program(kod, tresc)):
            self.wyslij(7)
            for _ in range(150):
                if not proba.trwa(self.kon):
                    break
                time.sleep(0.05)
        return self.get("start/7")[1]

    def test_nieudana_proba_pokazuje_tabele_z_krokiem_ktory_padl(self):
        wiersze = "[10:00:00] czujka   ok         kod=0 1.0 s\n[10:00:01] potok    blad       kod=2 0.1 s brak bazy\n"
        html = self.proba_z(1, wiersze)
        self.assertIn("Próba nie udała się (kod 1)", html)
        self.assertIn("<td>Przygotowanie zgłoszeń</td><td>błąd</td><td>2</td>", html)
        self.assertIn("<td>Szukanie ofert</td><td>gotowe</td><td>0</td>", html)
        self.assertNotIn("Uruchom pierwszy prawdziwy cykl", html)

    def test_proba_z_kodem_4_mowi_ze_inny_cykl_trwa(self):
        html = self.proba_z(4, "cykl: inny cykl już trwa (cykl.lock), kończę bez pracy\n")
        self.assertIn("Próba nie udała się (kod 4)", html)
        self.assertIn("Inny cykl już trwa", html)
