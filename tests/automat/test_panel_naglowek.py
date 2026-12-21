"""Układ wspólnego nagłówka panelu na komputerze."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

import pomoc
from automat import strona_cykl
from test_panel_strony import Podstawa, TOKEN


class TestPanelNaglowek(Podstawa):
    def test_menu_w_jednym_wierszu_i_caly_stan_szukania(self):
        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")

            self.uruchom()
            stan = strona_cykl.Wskaznik("Gotowe o 19:18, znalazłem 3 oferty", False)
            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            try:
                strona = browser.new_page()
                with (
                    patch("automat.strona_cykl.wskaznik", return_value=stan),
                    patch("automat.harmonogram.nastepne_szukanie", return_value=(None, True)),
                ):
                    for szerokosc in (1280, 1440, 1920):
                        with self.subTest(szerokosc=szerokosc):
                            strona.set_viewport_size({"width": szerokosc, "height": 900})
                            odpowiedz = strona.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/dziennik")
                            self.assertEqual(odpowiedz.status, 200)
                            menu = strona.locator(".cv-nav a")
                            self.assertEqual(menu.count(), 6)
                            pozycje_x = [link.bounding_box()["x"] for link in menu.all()]
                            self.assertAlmostEqual(max(pozycje_x), min(pozycje_x), delta=1)
                            pasek = strona.locator("#cv-cykl")
                            self.assertIn("przy najbliższym uruchomieniu", pasek.inner_text())
                            self.assertTrue(pasek.evaluate("(el) => el.scrollWidth <= el.clientWidth"))
            finally:
                browser.close()
