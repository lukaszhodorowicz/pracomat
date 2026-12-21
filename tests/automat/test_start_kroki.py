"""Kreator krok po kroku na świeżej instalacji, wywołaniami funkcji w procesie testu (bez serwera HTTP), na danych zmyślonych.

Powitanie ze sprawdzeniami, pola wymagane, „Połącz” przed „Dalej”, „Pomiń”, wgranie pliku CV, usługa harmonogramu,
mini-cykl z liczbami, „Wstecz” bez utraty danych, powrót do tego samego kroku i czas zapisu kroku.
"""

import contextlib
import io
import json
import os
import re
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import atrapa_claude as ac
import pomoc_ustawienia as pu
import probki_cv as probki

from automat import agent_ai_test, cv_plik, instaluj, konfiguracja, stan, strona, strona_start
from automat import logowanie_claude as lc
from automat import model_lokalny as ml
from automat import start_cykl, start_krok3, start_krok6, start_krok7, start_minicykl, start_polaczenie, start_usluga
from automat import start_powitanie as pow0
from automat import start_stan as ss
from automat.strona_widok import Widok

DANE_1 = {"imie": "Maria", "nazwisko": "Testowa", "email": "maria@example.com", "telefon": "", "linkedin": "", "kraj": "Polska"}
ZIELONE = [pow0.Sprawdzenie(i, n, "ok", "Gotowe.") for i, n in (("panel", "Panel"), ("model", "Model lokalny"), ("chrome", "Chrome do PDF"))]
BRAK_MODELU = [ZIELONE[0], pow0.Sprawdzenie("model", "Model lokalny", "brak", "Nie jest zainstalowany.", "Zainstaluj"), ZIELONE[2]]
LIMIT_ZAPISU_S = 1.0


class Podstawa(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dom = Path(t.name).resolve()
        p = mock.patch.dict(os.environ, {"HOME": str(self.dom)})
        p.start()
        self.addCleanup(p.stop)
        self.config = self.dom / "config"
        with contextlib.redirect_stdout(io.StringIO()):
            instaluj.main(["--katalog-config", str(self.config), "--bez-serwera", "--port", "0"])
        self.kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.stan = stan.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.kon["sciezki.wyniki"])
        self.addCleanup(self.stan.zamknij)
        self.w = Widok(self.kon, self.stan, strona.znacznik(self.kon["strona.token"]), True)
        start_polaczenie._PRACE.clear()

    def pola(self, n, **zmiany) -> dict:
        pola = pu.pola_formularza(strona_start.strona(self.w, n))
        for nazwa, wartosc in zmiany.items():
            pola[nazwa.replace("__", ".")] = [wartosc]
        return pola

    def post(self, seg: str, pola: dict | None = None, **zmiany):
        pola = {"znacznik": [self.w.zn], **(pola or {})}
        for nazwa, wartosc in zmiany.items():
            pola[nazwa.replace("__", ".")] = [wartosc]
        return strona_start.obsluz_post(self.w, seg.split("/"), pola)

    def toml(self, nazwa):
        return tomllib.loads((self.config / nazwa).read_text(encoding="utf-8"))

    def zalicz(self, *kroki):
        for n in kroki:
            ss.oznacz(self.kon, n)

    def kroki_1_2(self):
        self.zalicz(ss.POWITANIE)
        self.assertEqual(self.post("1", self.pola(1, **DANE_1)).kod, 303)
        self.zapisana_rozmowa()

    def zapisana_rozmowa(self):
        """Krok „Czego szukasz” to rozmowa z modelem (`test_kreator_rozmowa.py`); tu tylko jej skutek: listy i znacznik kroku."""
        pu.wypelnij_szukanie(self.config)
        self.zalicz(2)


class TestPowitanie(Podstawa):
    def test_swieza_instalacja_zaczyna_od_listy_sprawdzen_z_napraw(self):
        with mock.patch.object(pow0, "sprawdzenia", return_value=BRAK_MODELU):
            html = strona_start.strona(self.w, None)
        self.assertIn("Sprawdźmy, czy wszystko jest na miejscu", html)
        for nazwa in ("Panel: gotowe", "Model lokalny: do naprawy", "Chrome do PDF: gotowe"):
            self.assertIn(nazwa, html)
        self.assertIn('name="napraw" value="model"', html)
        self.assertIn("Nie jest zainstalowany.", html)  # jedno zdanie przy pozycji
        self.assertRegex(html, r'<button class="cv-btn-primary kr-btn-dalej"[^>]*disabled')
        self.assertIn('data-odswiez="fragment/start/0"', html)  # lista odświeża się sama

    def test_bez_kompletu_zielonych_dalej_sie_nie_da(self):
        with mock.patch.object(pow0, "sprawdzenia", return_value=BRAK_MODELU):
            odp = self.post("0", dalej="1")
            self.assertEqual(odp.kod, 409)
            self.assertIn("Najpierw napraw pozycje", odp.tresc)
            self.assertFalse(ss.powitanie_zaliczone(self.kon))
            self.assertIn("Sprawdźmy, czy wszystko", strona_start.strona(self.w, None))

    def test_komplet_zielonych_przepuszcza_do_kroku_1_i_juz_nie_wraca(self):
        with mock.patch.object(pow0, "sprawdzenia", return_value=ZIELONE):
            html = strona_start.strona(self.w, None)
            self.assertNotRegex(html, r'kr-btn-dalej"[^>]*disabled')
            self.assertNotIn("data-odswiez=", html.split('id="kr-powitanie"')[1][:40])
            odp = self.post("0", dalej="1")
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/1"))
        with mock.patch.object(pow0, "sprawdzenia", return_value=BRAK_MODELU):  # późniejsza awaria modelu nie cofa kreatora
            self.assertIn("Krok 1 z 7", strona_start.strona(self.w, None))

    def test_fragment_mowi_skryptowi_czy_odswiezac_dalej(self):
        with mock.patch.object(pow0, "sprawdzenia", return_value=BRAK_MODELU):
            self.assertTrue(strona_start.fragment(self.w, ["0"])["dalej"])
        with mock.patch.object(pow0, "sprawdzenia", return_value=ZIELONE):
            self.assertFalse(strona_start.fragment(self.w, ["0"])["dalej"])

    def test_napraw_modelu_instaluje_albo_uruchamia_ponownie(self):
        for usluga, akcja in ((False, "zainstaluj"), (True, "uruchom")):
            wywolania = []
            with mock.patch.object(ml, "stan", return_value=ml.Stan("nie_dziala", "opis", usluga=usluga)):
                blad = pow0.napraw(self.w, "model", model=lambda w, a: wywolania.append(a) or (303, ""))
            self.assertEqual((blad, wywolania), ("", [akcja]))

    def test_nieudana_naprawa_pokazuje_przyczyne(self):
        with mock.patch.object(pow0, "sprawdzenia", return_value=BRAK_MODELU), mock.patch.object(
            pow0, "napraw", return_value="Za mało miejsca na dysku."
        ):
            odp = self.post("0", napraw="model")
        self.assertEqual(odp.kod, 409)
        self.assertIn("Za mało miejsca na dysku.", odp.tresc)

    def test_napraw_panelu_odtwarza_brakujacy_plik_ustawien(self):
        (self.config / "systemy.toml").unlink()
        (self.config / "odsiew.toml").unlink()
        self.assertEqual(pow0._panel(self.kon).stan, "brak")
        self.assertEqual(pow0.napraw(self.w, "panel"), "")
        self.assertEqual(pow0._panel(self.kon).stan, "ok")

    def test_sprawdzenie_modelu_rozroznia_dziala_pobieranie_i_brak(self):
        przypadki = (
            (ml.Stan("dziala"), "ok", ""),
            (ml.Stan("pobieranie", procent=37, trwa=True), "trwa", ""),
            (ml.Stan("nie_dziala", "Nie jest zainstalowany na tym komputerze."), "brak", "Zainstaluj"),
            (ml.Stan("nie_dziala", "Usługa nie odpowiada.", usluga=True), "brak", "Uruchom ponownie"),
        )
        for s, oczekiwany, przycisk in przypadki:
            wynik = pow0._model(self.w, lambda plik, s=s: s)
            self.assertEqual((wynik.stan, wynik.napraw), (oczekiwany, przycisk), s)
        self.assertIn("37%", pow0._model(self.w, lambda plik: przypadki[1][0]).zdanie)

    def test_chrome_bez_programu_ma_naprawe_zalezna_od_systemu(self):
        brak = lambda: ""  # noqa: E731
        self.assertEqual(pow0._chrome(lambda: "/usr/bin/chromium").stan, "ok")
        mac = pow0._chrome(brak, ktory=lambda n: "/opt/homebrew/bin/brew", platforma="darwin")
        self.assertEqual((mac.stan, mac.napraw, mac.adres), ("brak", "Zainstaluj", ""))
        linux = pow0._chrome(brak, ktory=lambda n: None, platforma="linux")
        self.assertEqual((linux.stan, linux.napraw, linux.adres), ("brak", "Pobierz Chrome", pow0.ADRES_CHROME))

    def test_lista_miejsc_chrome_pochodzi_ze_skryptu_pdf(self):
        self.assertIn("/usr/bin/chromium", pow0.kandydaci_chrome())
        self.assertEqual(pow0.znajdz_chrome([str(self.dom / "nie-ma"), str(self.config)]), str(self.config))


class TestKrok2(Podstawa):
    def test_krok_czego_szukasz_nie_ma_pol_formularza_tylko_rozmowe(self):
        """Pola stanowisk, trybu i umowy ustala rozmowa z asystentem (test_kreator_rozmowa.py), nie formularz."""
        self.zalicz(ss.POWITANIE)
        self.post("1", self.pola(1, **DANE_1))
        html = strona_start.strona(self.w, 2)
        self.assertEqual(html.count('class="required-tag"'), 0)
        for pole in ("stanowiska", "preferencje.tryb_pracy", "preferencje.forma_umowy"):
            self.assertNotIn(f'name="{pole}"', html)


class TestKrok3(Podstawa):
    def setUp(self):
        super().setUp()
        self.kroki_1_2()

    def test_kazda_droga_ma_polacz(self):
        html = strona_start.strona(self.w, 3)
        for droga in ("claude-cli", "chatgpt", "api"):
            self.assertIn(f'name="polacz" value="{droga}"', html)
        self.assertIn("Niepołączone", html)

    def test_dalej_bez_udanej_proby_odpowiedzi_nie_przepuszcza(self):
        odp = self.post("3", self.pola(3, model__dostawca="claude-cli"))
        self.assertEqual(odp.kod, 400)
        self.assertIn(start_krok3.BRAK_POLACZENIA, odp.tresc)
        self.assertNotIn(3, ss.zrobione(self.kon))

    def test_polaczenie_innej_drogi_nie_przepuszcza_wybranej(self):
        ss.zapisz_polaczenie(self.kon, "chatgpt", "Działa.")
        self.assertEqual(self.post("3", self.pola(3, model__dostawca="claude-cli")).kod, 400)

    def test_polacz_claude_pokazuje_link_i_pole_kodu_a_po_kodzie_polaczone(self):
        wyniki = [agent_ai_test.Wynik("logowanie", "zaloguj się"), agent_ai_test.Wynik("dziala", "Działa. Odpowiedź po 2 s.")]
        zapisane = []
        z = start_polaczenie.Zaleznosci(
            znajdz_claude=lambda: "/dom/claude", logowanie_claude=lambda: lc.Logowanie(ac.AtrapaTerminala()),
            zapisz_token=zapisane.append, proba=lambda kon, nadpisz=None: wyniki.pop(0),
        )
        self.assertEqual(start_krok3.polacz(self.w, {"polacz": ["claude-cli"]}, z), {})
        praca = start_polaczenie.stan(self.kon)
        self.assertTrue(praca.czeka_na_kod.wait(10))
        html = strona_start.strona(self.w, 3)
        self.assertIn(f'href="{ac.LINK.replace("&", "&amp;")}"', html)
        self.assertIn('name="kod_claude"', html)
        self.assertIn('name="polacz" value="kod"', html)
        self.assertNotIn('data-odswiez="fragment/start/3"', html)  # wpisywany kod nie znika przy odświeżeniu
        self.assertFalse(strona_start.fragment(self.w, ["3"])["dalej"])
        odp = self.post("3", self.pola(3), polacz="kod", kod_claude=ac.KOD)
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/3"))
        praca.watek.join(10)
        html = strona_start.strona(self.w, 3)
        self.assertIn("Połączone: Konto Claude", html)
        self.assertNotIn(ac.TOKEN, html)
        self.assertNotIn(ac.KOD, html)
        self.assertEqual(zapisane, [ac.TOKEN])
        odp = self.post("3", self.pola(3, model__dostawca="claude-cli"))
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/5"))
        self.assertIn(3, ss.zrobione(self.kon))

    def test_po_polaczonym_ekran_odswieza_sie_caly_i_dalej_przechodzi(self):
        """Po „Połączone” fragment każe odświeżyć ekran i kasuje szkic „Wstecz”, więc kafelek, plakietka i `mt.M` są świeże."""
        klucz = "sk-ant-test-0123456789abcdefghijklmnopqrstuvwxyz"
        z = start_polaczenie.Zaleznosci(
            znajdz_claude=lambda: "/dom/claude", codex_jest=lambda: True, codex_zalogowany=lambda: True,
            proba=lambda kon, nadpisz=None: agent_ai_test.Wynik("dziala", "Działa. Odpowiedź po 1 s."),
        )
        drogi = ("claude-cli", "chatgpt", "api")
        for i, droga in enumerate(drogi):
            with self.subTest(droga=droga):
                inny = drogi[i - 1]
                ss.zapisz_polaczenie(self.kon, "", "")
                self.assertEqual(self.post("3", self.pola(3, model__dostawca=inny), wstecz="1").kod, 303)
                self.assertEqual(ss.szkic(self.kon, 3)["model.dostawca"], [inny])
                pola = {"polacz": [droga], "klucz_api": [klucz], "znacznik": [self.w.zn]}
                self.assertEqual(start_krok3.polacz(self.w, pola, z), {})
                start_polaczenie.stan(self.kon).watek.join(10)
                frag = strona_start.fragment(self.w, ["3"])
                self.assertEqual((frag["dalej"], frag.get("odswiez_ekran")), (False, True))
                self.assertIsNone(ss.szkic(self.kon, 3))
                html = strona_start.strona(self.w, 3)
                pola = pu.pola_formularza(html)
                self.assertEqual(pola["model.dostawca"], [droga])
                odp = self.post("3", pola)
                self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/5"), odp.tresc[:400])

    def test_w_fazie_kodu_ekran_stoi_i_szkic_zostaje(self):
        self.assertEqual(self.post("3", self.pola(3, model__dostawca="chatgpt"), wstecz="1").kod, 303)
        praca = start_polaczenie.Praca("claude-cli")
        praca.faza = "kod"
        start_polaczenie._PRACE[str(self.kon.katalog)] = praca
        frag = strona_start.fragment(self.w, ["3"])
        self.assertFalse(frag["dalej"])
        self.assertNotIn("odswiez_ekran", frag)
        self.assertIsNotNone(ss.szkic(self.kon, 3))

    def test_pusty_kod_bez_czekajacego_logowania_to_komunikat(self):
        odp = self.post("3", self.pola(3), polacz="kod", kod_claude="")
        self.assertEqual(odp.kod, 400)
        self.assertIn("Wklej kod ze strony Claude", odp.tresc)

    def test_polacz_klucz_api_najpierw_sprawdza_i_zapisuje_klucz(self):
        odp = self.post("3", self.pola(3), polacz="api", klucz_api="")
        self.assertEqual(odp.kod, 400)
        self.assertIn("wklej klucz", odp.tresc)
        klucz = "sk-ant-test-0123456789abcdefghijklmnopqrstuvwxyz"
        with mock.patch.object(start_polaczenie, "rozpocznij", return_value=True) as start:
            odp = self.post("3", self.pola(3), polacz="api", klucz_api=klucz)
        self.assertEqual(odp.kod, 303)
        self.assertEqual(start.call_args.args[1], "api")
        self.assertTrue(self.toml("modele.toml")["model"]["klucz"].startswith("plik:"))
        self.assertNotIn(klucz, (self.config / "modele.toml").read_text(encoding="utf-8"))

    def test_praca_w_toku_wylacza_przyciski_i_wlacza_odswiezanie(self):
        start_polaczenie._PRACE[str(self.kon.katalog)] = start_polaczenie.Praca("chatgpt", faza="instalacja")
        html = strona_start.strona(self.w, 3)
        self.assertIn('data-odswiez="fragment/start/3"', html)
        self.assertIn("Konto ChatGPT: Łączę…", html)
        self.assertRegex(html, r'name="polacz" value="claude-cli"\s+formnovalidate disabled')

    def test_kod_urzadzenia_chatgpt_jest_na_ekranie_z_linkiem(self):
        start_polaczenie._PRACE[str(self.kon.katalog)] = start_polaczenie.Praca(
            "chatgpt", faza="chatgpt", link="https://auth.openai.com/codex/device", kod="ABCD-12345"
        )
        html = start_krok3.wnetrze(self.w)[0]
        self.assertIn("ABCD-12345", html)
        self.assertIn('href="https://auth.openai.com/codex/device"', html)


class TestKrok4(Podstawa):
    def setUp(self):
        super().setUp()
        self.kroki_1_2()

    def test_pomin_zalicza_krok_bez_narzedzi_i_prowadzi_do_samodzielnosci(self):
        html = strona_start.strona(self.w, 4)
        self.assertIn('name="pomin" value="1"', html)
        odp = self.post("4", self.pola(4), pomin="1")
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/6"))
        self.assertIn(4, ss.zrobione(self.kon))
        self.assertEqual(self.toml("odsiew.toml")["narzedzia_bez_odrzutu"], [])

    def test_kazda_droga_przez_krok_4_bez_narzedzi_zostawia_dzialajacy_odsiew(self):
        """„Pomiń”, „Dalej” z pustą listą i „Dalej” z `?kryteria=1`: odsiew.toml wczytuje się, bramka nic nie łapie."""
        import pomoc_odsiew as po
        from odsiew import bramki, ustawienia as ust

        po._przywroc_ustawienia_odsiewu(self)
        baza = ss.baza_gotowosc.dane_z_konfiguracji(self.kon) / "baza-nowa" / "00-rdzen"
        baza.mkdir(parents=True)
        (baza / "profil.md").write_text("# Profil\n\n- Prowadziła kampanie e-mail. [2026-12-17, z CV]\n", encoding="utf-8")
        drogi = {
            "pomin": lambda: self.post("4", self.pola(4), pomin="1"),
            "dalej": lambda: self.post("4", self.pola(4, narzedzia_bez_odrzutu="")),
            "kryteria": lambda: self.post("4", {**pu.pola_formularza(strona_start.strona(self.w, 4, {"kryteria": ["1"]})),
                                               "narzedzia_bez_odrzutu": [""]}),
        }
        for nazwa, droga in drogi.items():
            with self.subTest(droga=nazwa):
                odp = droga()
                self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/6"), odp.tresc[:300])
                self.assertEqual(self.toml("odsiew.toml").get("narzedzia_bez_odrzutu", []), [])
                ust.wczytaj(str(self.config / "odsiew.toml"))  # dawniej SystemExit „pusta lista narzedzia_bez_odrzutu”
                self.assertEqual(bramki.narzedzie_bez_odrzutu({"cytat": "Wymóg: HubSpot i Jira"}), "")

    def test_zapis_ustawien_w_panelu_przyjmuje_pusta_liste_narzedzi(self):
        from automat import ustawienia_klucze as uk, ustawienia_schemat as us

        klucz = uk.po_nazwie()["narzedzia_bez_odrzutu"]
        zmiany, bledy = us.zbierz_zmiany((klucz,), {"narzedzia_bez_odrzutu": [""]},
                                        {"O": {**self.toml("odsiew.toml"), "narzedzia_bez_odrzutu": ["HubSpot"]}})
        self.assertEqual((bledy, zmiany["O"][("narzedzia_bez_odrzutu",)]), ({}, []))

    def test_strona_kroku_jest_lekka_a_kryteria_laduja_sie_na_zadanie(self):
        """Przyczyna 8 s zapisu: krok 4 niósł ok. 1400 pól kryteriów (2,7 MB HTML). Teraz są pod `?kryteria=1`."""
        html = strona_start.strona(self.w, 4)
        self.assertLess(len(html), 400_000)
        self.assertIn('href="start/4?kryteria=1"', html)
        self.assertLess(len(self.pola(4)), 10)
        pelna = strona_start.strona(self.w, 4, {"kryteria": ["1"]})
        self.assertGreater(len(pu.pola_formularza(pelna)), 100)


class TestKrok5(Podstawa):
    def setUp(self):
        super().setUp()
        self.zalicz(ss.POWITANIE)

    def wgraj(self, nazwa: str, dane: bytes):
        typ, cialo = probki.multipart({"znacznik": self.w.zn}, ("plik", nazwa, dane))
        return strona_start.obsluz_post(self.w, ["5", "plik"], cv_plik.pola_formularza(typ, cialo))

    def test_ekran_ma_wgranie_pliku_i_wklejenie_tekstu(self):
        html = strona_start.strona(self.w, 5)
        self.assertRegex(html, r'<form method="post" action="start/5/plik" enctype="multipart/form-data"[^>]*data-bez-fragmentu="1"')
        self.assertRegex(html, r'<input type="file"[^>]*name="plik"[^>]*accept="\.pdf,\.docx')
        self.assertRegex(html, r'<textarea[^>]*name="tekst"')

    def test_wgrany_pdf_i_docx_trafiaja_do_pola_tresci(self):
        for nazwa, dane in (("cv.pdf", probki.pdf([probki.LINIE_CV])), ("cv.docx", probki.docx(probki.LINIE_CV))):
            odp = self.wgraj(nazwa, dane)
            self.assertEqual(odp.kod, 200, nazwa)
            pole = odp.tresc.split('name="tekst"', 1)[1].split("</textarea>", 1)[0]
            for linia in probki.LINIE_CV:
                self.assertIn(linia, pole, nazwa)
            self.assertIn(f"Wczytałem tekst z pliku {nazwa}", odp.tresc)

    def test_zly_plik_to_komunikat_przy_polu_a_nie_blad_serwera(self):
        odp = self.wgraj("zdjecie.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64)
        self.assertEqual(odp.kod, 400)
        self.assertIn("Obsługuję pliki PDF i DOCX", odp.tresc)

    def test_wgranie_wymaga_znacznika_formularza(self):
        typ, cialo = probki.multipart({"znacznik": "zly"}, ("plik", "cv.pdf", probki.pdf([probki.LINIE_CV])))
        self.assertEqual(strona_start.obsluz_post(self.w, ["5", "plik"], cv_plik.pola_formularza(typ, cialo)).kod, 403)

    def test_dalej_dopiero_gdy_baza_ma_zatwierdzone_fakty(self):
        html = strona_start.strona(self.w, 5)
        self.assertNotIn('kr-btn-dalej" href="start/2"', html)
        self.assertIn("Dalej przejdziesz, gdy w bazie będzie choć jeden zatwierdzony fakt", html)
        self.assertNotIn(5, ss.zrobione(self.kon))
        baza = ss.baza_gotowosc.dane_z_konfiguracji(self.kon) / "baza-nowa" / "00-rdzen"
        baza.mkdir(parents=True)
        (baza / "doswiadczenie.md").write_text("# Doświadczenie\n\n- Prowadziła kampanie e-mail dla 12 klientów. [2026-12-17, z CV]\n", encoding="utf-8")
        self.assertEqual(ss.fakty_w_bazie(self.kon), 1)
        html = strona_start.strona(self.w, 5)
        self.assertIn('kr-btn-dalej" href="start/2"', html)
        self.assertIn("W bazie masz 1 zatwierdzony fakt", html)
        self.assertIn(5, ss.zrobione(self.kon))


class TestKrok6(Podstawa):
    def setUp(self):
        super().setUp()
        self.zalicz(ss.POWITANIE)

    def test_przycisk_ustawia_rytm_co_godzine_i_rejestruje_usluge(self):
        html = strona_start.strona(self.w, 6)
        self.assertIn("Włącz szukanie co godzinę", html)
        self.assertNotIn("start/6/plik/", html)  # bez plików do pobrania i poleceń
        self.assertNotIn("launchctl", html)
        self.assertNotIn("systemctl", html)
        rejestracje = []
        with mock.patch.object(start_usluga, "zarejestruj", rejestracje.append), mock.patch.object(
            start_krok6.usluga, "wlaczona", return_value=True
        ):
            odp = self.post("6", self.pola(6, harmonogram__co="3", harmonogram__jednostka="godzin"), usluga="wlacz")
            po = strona_start.strona(self.w, 6)
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/6"))
        self.assertEqual(len(rejestracje), 1)
        h = self.toml("automat.toml")["harmonogram"]
        self.assertEqual((h["tryb"], h["co"], h["jednostka"]), ("co", 1, "godzin"))
        self.assertIn("Szukanie co godzinę jest włączone", po)
        self.assertIn('name="usluga" value="wylacz"', po)

    def test_odmowa_systemu_wraca_jako_zdanie_przy_karcie(self):
        def odmowa(kon):
            raise start_usluga.BladUslugi("System odmówił włączenia usługi (systemctl): Failed to connect to bus")

        with mock.patch.object(start_usluga, "zarejestruj", odmowa):
            odp = self.post("6", self.pola(6), usluga="wlacz")
        self.assertEqual(odp.kod, 400)
        self.assertIn("Failed to connect to bus", odp.tresc)

    def test_poziom_i_dzienny_limit_zapisuja_sie_jak_dotad(self):
        odp = self.post("6", self.pola(6, poziom="1", limit_cv_dziennie="4"))
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/7"))
        self.assertEqual(self.toml("automat.toml")["limit_cv_dziennie"], 4)

    def test_windows_zostaje_przy_plikach_do_pobrania(self):
        with mock.patch.object(start_krok6.harm, "wykryty_system", return_value="windows"):
            html = start_krok6.karta(self.w)
        self.assertIn("start/6/plik/cv-match-cykl.xml", html)
        self.assertNotIn("Włącz szukanie co godzinę", html)


class TestKrok7(Podstawa):
    def setUp(self):
        super().setUp()
        self.zalicz(ss.POWITANIE, 2)  # próba i mini-cykl ruszają po zapisanej rozmowie „Czego szukasz”
        self.katalog = Path(self.kon["sciezki.stan_db"]).expanduser().parent
        self.katalog.mkdir(parents=True, exist_ok=True)

    def stan_cyklu(self, kod, mini=True):
        start_cykl._zapisz(self.kon, {"bieg_id": "b", "start": "2026-12-17T10:00:00+01:00", "koniec": "2026-12-17T10:03:00+01:00", "kod": kod, "pid": 1, "mini": mini})

    def liczby(self, **dane):
        start_minicykl.plik_wyniku(self.kon).write_text(json.dumps({"cykl": "c", **dane}), encoding="utf-8")

    def test_najpierw_proba_na_sucho(self):
        html = start_krok7.formularz(self.w)
        self.assertIn("Uruchom próbę na sucho", html)
        self.assertNotIn("start/7/mini", html)

    def test_po_udanej_probie_glowny_przycisk_to_kilka_ofert(self):
        (self.katalog / "kreator-proba.json").write_text('{"start": "2026-12-17T09:00:00", "koniec": "2026-12-17T09:00:01", "kod": 0, "pid": 1}', encoding="utf-8")
        html = start_krok7.formularz(self.w)
        self.assertRegex(html, r'action="start/7/mini".*?cv-btn-primary kr-btn-mini.*?Sprawdź kilka ofert')
        self.assertIn(f"do {start_minicykl.ILE_OFERT} najnowszych", html)

    def test_post_mini_startuje_mini_cykl_a_nie_pelny(self):
        with mock.patch.object(start_cykl, "uruchom", return_value=True) as start:
            odp = self.post("7/mini")
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/7"))
        self.assertEqual(start.call_args.kwargs, {"mini": True})
        self.assertEqual(start_cykl.polecenie(self.kon, mini=True)[1:3], ["-m", "automat.start_minicykl"])
        self.assertNotIn("automat.start_minicykl", start_cykl.polecenie(self.kon))

    def test_wynik_mini_cyklu_pokazuje_liczby_i_napisz_pierwsze_cv_przy_najlepszej(self):
        self.stan_cyklu(0)
        self.liczby(pobrane=20, do_oceny=5, z_procentem=3, procenty=[82, 64, 41],
                    najlepsza={"tab": 3, "id": 17, "tytul": "Marketing Automation Specialist", "firma": "Firma Zmyślona", "procent": 82})
        html = start_krok7.formularz(self.w)
        self.assertIn("Pierwszy procent: 82%", html)
        for liczba, podpis in ((20, "pobranych ofert"), (5, "wziętych do oceny"), (3, "z procentem dopasowania"), ("82%", "najlepsze dopasowanie")):
            self.assertIn(f"<strong>{liczba}</strong><span>{podpis}</span>", html)
        self.assertIn("Marketing Automation Specialist · Firma Zmyślona", html)
        self.assertRegex(html, r'<form method="post" action="klik" data-bez-fragmentu="1">.*?name="akcja" value="napisz".*?name="tab" value="3".*?name="wiersz" value="17".*?Napisz pierwsze CV')
        self.assertIn('href="oferta/3/17"', html)

    def test_napisz_pierwsze_cv_przechodzi_na_strone_oferty_w_pelnej_ramie(self):
        """Fragment `/klik` celuje w `cv-oferta`/`cv-nav`, których nie ma w ramie kreatora: formularz idzie zwykłym POST-em,
        a serwer przekierowuje na stronę oferty i przy `akcja=napisz`, i przy pytaniu o tryb pracy."""
        from automat import serwer_klik

        self.stan_cyklu(0)
        self.liczby(pobrane=4, do_oceny=2, z_procentem=1, procenty=[70],
                    najlepsza={"tab": 3, "id": 17, "tytul": "Specjalistka CRM", "firma": "Firma Zmyślona", "procent": 70})
        html = start_krok7.formularz(self.w)
        formularze = re.findall(r'<form\b[^>]*>', html)
        cudze = [f for f in formularze if 'action="start/' not in f]  # POST-y poza `start/…` nie mają fragmentu kreatora
        self.assertTrue(cudze)
        for f in cudze:
            self.assertIn('data-bez-fragmentu="1"', f)
        pola = dict(re.findall(r'name="(akcja|tab|wiersz)" value="([^"]*)"', html))
        self.assertEqual(serwer_klik.adres_po_kliku(pola), "oferta/3/17")
        self.assertEqual(serwer_klik.adres_po_kliku({**pola, "akcja": "napisz", "seria": ""}), "oferta/3/17")  # gałąź PYTANIE

    def test_mini_cykl_bez_procentu_mowi_dlaczego_i_daje_ponowienie(self):
        self.stan_cyklu(0)
        self.liczby(pobrane=0, do_oceny=0, z_procentem=0, procenty=[], najlepsza=None)
        html = start_krok7.formularz(self.w)
        self.assertIn("Sprawdzenie zakończone bez procentu", html)
        self.assertIn("nie miał teraz nowych ofert", html)
        self.assertNotIn("Napisz pierwsze CV", html)
        self.assertIn('action="start/7/mini"', html)

    def test_nieudany_mini_cykl_pokazuje_kod_i_nie_proponuje_cv_ze_starego_wyniku(self):
        self.liczby(pobrane=9, do_oceny=5, z_procentem=1, procenty=[70], najlepsza={"tab": 1, "id": 2, "tytul": "Stara", "firma": "", "procent": 70})
        self.stan_cyklu(1)
        html = start_krok7.formularz(self.w)
        self.assertIn("Sprawdzenie ofert nie udało się (kod 1)", html)
        self.assertNotIn("Napisz pierwsze CV", html)

    def test_pelny_cykl_pokazuje_sie_jak_dotad(self):
        self.stan_cyklu(0, mini=False)
        self.assertIn("Cykl zakończył się (kod 0)", start_krok7.formularz(self.w))

    def test_fragment_po_zakonczeniu_kaze_odswiezyc_ekran(self):
        f = strona_start.fragment(self.w, ["7"])
        self.assertEqual((f["dalej"], f["odswiez_ekran"]), (False, True))
        self.assertIsNone(strona_start.fragment(self.w, ["9"]))


class TestWsteczPowrotICzas(Podstawa):
    def setUp(self):
        super().setUp()
        self.kroki_1_2()

    def test_wstecz_nie_gubi_wpisanych_danych_nawet_niepoprawnych(self):
        przed = self.toml("automat.toml")["limit_cv_dziennie"]
        odp = self.post("6", self.pola(6, limit_cv_dziennie="dużo"), wstecz="1")
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/4"))  # przed „Samodzielność” są „Narzędzia”
        self.assertEqual(self.toml("automat.toml")["limit_cv_dziennie"], przed)  # nic nie zapisane
        self.assertIn('value="dużo"', strona_start.strona(self.w, 6))
        odp = self.post("6", self.pola(6, limit_cv_dziennie="7"))
        self.assertEqual(odp.kod, 303)
        self.assertIsNone(ss.szkic(self.kon, 6))  # po zapisie szkic znika, ekran pokazuje dane z pliku
        self.assertEqual(self.toml("automat.toml")["limit_cv_dziennie"], 7)

    def test_szkic_nie_przechowuje_sekretow(self):
        self.post("3", self.pola(3, klucz_api="sk-ant-test-0123456789abcdefghijklmnopqrstuvwxyz", kod_claude="kod"), wstecz="1")
        zapisane = (self.config / ss.NAZWA_PLIKU).read_text(encoding="utf-8")
        self.assertNotIn("sk-ant-test", zapisane)
        self.assertNotIn("kod_claude", zapisane)
        self.assertNotIn("znacznik", zapisane)

    def test_wstecz_w_formularzu_to_przycisk_zapisu_a_enter_zapisuje_krok(self):
        html = strona_start.strona(self.w, 4)
        self.assertRegex(html, r'<button type="submit" class="cv-btn-outline kr-btn-wstecz" name="wstecz" value="1" formnovalidate>')
        pierwszy = html.split('class="kr-form"', 1)[1].split("<button", 2)[1]
        self.assertIn('class="kr-domyslny"', pierwszy)  # pierwszy przycisk formularza nie ma nazwy: Enter to zwykły zapis

    def test_powrot_do_kreatora_trafia_w_ostatnio_otwarty_krok(self):
        self.assertIn("Krok 2 z 7", strona_start.strona(self.w, None))  # po zapisie kroku 1: „Model AI”
        strona_start.strona(self.w, 6)
        self.assertIn("Krok 6 z 7", strona_start.strona(self.w, None))
        strona_start.strona(self.w, 5)
        self.assertIn("Twoje CV", strona_start.strona(self.w, None))

    def test_podglad_bez_zapisu_nie_zmienia_zapamietanego_kroku(self):
        strona_start.strona(Widok(self.kon, self.stan, self.w.zn, False), 7)
        self.assertEqual(ss.krok_powrotu(self.kon), 3)

    def test_zapis_kazdego_kroku_miesci_sie_w_sekundzie(self):
        """Mierzy cały obieg kroku: POST (walidacja i zapis plików) oraz render strony, na którą trafia przeglądarka."""
        ss.zapisz_polaczenie(self.kon, "claude-cli", "Działa.")
        przypadki = (
            ("1", lambda: self.pola(1, **DANE_1), 3),
            ("3", lambda: self.pola(3, model__dostawca="claude-cli"), 5),
            ("4", lambda: self.pola(4, narzedzia_bez_odrzutu="HubSpot\nJira"), 6),
            ("6", lambda: self.pola(6, poziom="1"), 7),
        )
        for seg, pola, nastepny in przypadki:
            dane = pola()
            start = time.perf_counter()
            odp = self.post(seg, dane)
            html = strona_start.strona(self.w, nastepny)
            czas = time.perf_counter() - start
            self.assertEqual(odp.kod, 303, seg)
            self.assertLess(czas, LIMIT_ZAPISU_S, f"krok {seg}: {czas:.2f} s")
            self.assertLess(len(html), 400_000, f"strona po kroku {seg} waży {len(html)} bajtów")


class TestTrybTylkoDoOdczytu(Podstawa):
    def test_zaden_ekran_kreatora_nie_zapisuje_stanu_w_trybie_na_sucho(self):
        """`--na-sucho` (`w.aktywna == False`): kroki 0-7, `/start/5`, `/start/5/fakty` i fragmenty nie ruszają `.kreator-stan.json`."""
        from automat import serwer_trasy

        self.zalicz(ss.POWITANIE)
        ss.zapisz_szkic(self.kon, 3, {"model.dostawca": ["chatgpt"]})
        praca = start_polaczenie.Praca("chatgpt")
        praca.faza = "polaczone"  # fragment kroku 3 po „Połączone” w trybie aktywnym kasuje szkic
        start_polaczenie._PRACE[str(self.kon.katalog)] = praca
        plik = ss.plik_stanu(self.kon)
        przed = plik.read_bytes()
        w = Widok(self.kon, self.stan, self.w.zn, False)
        adresy = [(["start"], {}), *((["start", str(n)], {}) for n in range(8)),
                  (["start", "5", "fakty"], {"id": ["0123456789abcdef"]})]  # wyciąg wygasły: ta sama rama kroku 5
        with mock.patch.object(pow0, "sprawdzenia", return_value=ZIELONE):
            for seg, zap in adresy:
                with self.subTest(adres="/".join(seg)):
                    self.assertIn("Krok", serwer_trasy.strona(w, seg, zap))
                    self.assertEqual(plik.read_bytes(), przed)
            for n in ("0", "3", "7"):
                with self.subTest(fragment=n):
                    strona_start.fragment(w, [n])
                    self.assertEqual(plik.read_bytes(), przed)
