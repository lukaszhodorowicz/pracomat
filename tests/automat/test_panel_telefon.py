"""Układ panelu w Chromium przy rozmiarze telefonu 390 × 844."""

import datetime
import os
import shutil
from pathlib import Path

import pytest

import pomoc
import pomoc_oferty
import pomoc_ustawienia
from automat.stan import Stan
from automat.stan_wysylki import Wysylki
from automat.strona_ustawienia import ADRESY
from test_panel_strony import Podstawa, TOKEN


class TestPanelTelefon(Podstawa):
    def test_ekrany_mieszcza_sie_w_oknie(self):
        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get(
                "CV_MATCH_CHROMIUM", pw.chromium.executable_path
            ))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            pomoc_ustawienia.izoluj_srodowisko(self)
            self.uruchom()
            self.kon.katalog = self.kat
            self.kon.plik = pomoc_ustawienia.kopia_wzorow(self.kat)
            pomoc_oferty.zasiej(self.kon, self.kat, datetime.date.today())
            dane = self.kat / "dane"
            shutil.copytree(Path(__file__).resolve().parents[2] / "dane/przyklad", dane)
            self.kon.dane["sciezki"]["dane"] = str(dane)
            stan = Stan(self.kat / "stan.db", 2)
            try:
                Wysylki(stan).potwierdz(625, 103, "Potwierdzenie odbioru. " * 20)
            finally:
                stan.zamknij()

            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            strona = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
            strona.set_default_timeout(5000)
            adresy = (
                "", "oferty", "oferta/625/101", "oferta/625/103", "wyslane",
                "baza", "baza/fakty/jezyki", "baza/cv", "baza/wklej",
                "ustawienia", *(f"ustawienia/{a}" for a in ADRESY),
                "zaawansowane", *(f"start/{n}" for n in range(1, 8)), "dziennik",
            )
            for adres in adresy:
                with self.subTest(adres=adres or "Dziś"):
                    odpowiedz = strona.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/{adres}")
                    self.assertEqual(odpowiedz.status, 200)
                    if adres == "wyslane":
                        cv = strona.get_by_label("Pokaż wysłane CV")
                        rozmiar = cv.bounding_box()["height"]
                        przycisk = strona.get_by_role("button", name="Potwierdzenie wysyłki")
                        okno_potwierdzenia = strona.get_by_role("dialog", name="Potwierdzenie wysyłki")
                        przycisk.click()
                        self.assertTrue(okno_potwierdzenia.is_visible())
                        self.assertEqual(cv.bounding_box()["height"], rozmiar)
                        strona.keyboard.press("Escape")
                        self.assertFalse(okno_potwierdzenia.is_visible())
                        przycisk.click()
                        okno_potwierdzenia.click(position={"x": 1, "y": 1})
                        self.assertFalse(okno_potwierdzenia.is_visible())
                    if adres.startswith("oferta/"):
                        for sekcja in strona.locator(".cv-steps-wrap, .cv-tabs-head").all():
                            self.assertTrue(sekcja.evaluate("(el) => el.scrollWidth <= el.clientWidth"))
                    if adres == "dziennik":
                        for sekcja in strona.locator(".cv-dziennik-karta > summary").all():
                            sekcja.click()
                    if adres == "oferty":
                        self.assertTrue(strona.get_by_role("link", name="Następna").is_visible())
                        tabela = strona.locator(".cv-oferty-tabela")
                        self.assertTrue(tabela.evaluate("(el) => el.scrollWidth <= el.clientWidth"))
                    szerokosc, okno = strona.evaluate(
                        "[document.documentElement.scrollWidth, document.documentElement.clientWidth]"
                    )
                    self.assertEqual(okno, 390)
                    self.assertLessEqual(szerokosc, okno)
                    if adres.startswith("start/"):
                        self.assertEqual(strona.locator(".cv-rail").count(), 0)
                        self.assertLessEqual(strona.locator(".onboarding-header").bounding_box()["height"], 65)
                        self.assertTrue(strona.get_by_role("link", name="Pomiń konfigurację").is_visible())
                    else:
                        self.assertLessEqual(strona.locator(".cv-topbar").bounding_box()["height"], 65)
                    if adres.startswith("ustawienia") or adres == "zaawansowane":
                        self.assertTrue(strona.get_by_role("tab", name="Jedna grupa").is_visible())
                        self.assertTrue(strona.get_by_role("tab", name="Wszystkie (7)").is_visible())

            menu = strona.get_by_text("Menu", exact=True)
            nawigacja = strona.get_by_role("navigation", name="Główne")
            self.assertFalse(nawigacja.is_visible())
            menu.click()
            strona.keyboard.press("Escape")
            self.assertFalse(nawigacja.is_visible())
            menu.click()
            nawigacja.get_by_role("link", name="Oferty").click()
            strona.wait_for_url("**/oferty")
            self.assertLessEqual(strona.locator(".cv-topbar").bounding_box()["height"], 65)
            strona.locator(".cv-cykl").click()
            strona.wait_for_url("**/dziennik")
            strona.get_by_role("link", name="Pracomat").click()
            strona.wait_for_url(f"**/{TOKEN}/")
            browser.close()
