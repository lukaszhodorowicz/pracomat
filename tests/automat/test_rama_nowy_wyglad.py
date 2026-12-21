"""Testy wspólnej ramy nowego wyglądu (cv-match-86): arkusz stylów, czcionki OFL, menu boczne, podpowiedzi, Asystent."""

from __future__ import annotations

import json
import os
import re
import unittest
from pathlib import Path

import pomoc
from test_rama_tabler import ARKUSZ_TABLER, SwiatPelny
from test_panel_strony import TOKEN

from automat import stan as st

MENU_NOWE = (
    ("Do zrobienia", "./"),
    ("Oferty", "oferty"),
    ("Wysłane", "wyslane"),
    ("Moje CV", "baza"),
    ("Automat", "dziennik"),
    ("Ustawienia", "ustawienia"),
)

WYMAGANE_CZCIONKI = (
    "inter-latin.woff2",
    "inter-latin-ext.woff2",
    "plus-jakarta-sans-latin.woff2",
    "plus-jakarta-sans-latin-ext.woff2",
)


class TestArkuszICzcionki(unittest.TestCase):
    def test_wyglad_css_istnieje_obok_panel_css_i_ma_wspolne_elementy_bez_sieci(self):
        kat = pomoc.KORZEN / "automat"
        arkusz = kat / "wyglad.css"
        self.assertTrue((kat / "panel.css").is_file())
        self.assertTrue(arkusz.is_file(), "brak automat/wyglad.css")
        css = arkusz.read_text(encoding="utf-8")

        # Brak zasobów z sieci (@import, http://, https://)
        self.assertNotIn("@import", css)
        self.assertNotIn("http://", css.lower())
        self.assertNotIn("https://", css.lower())

        # @font-face dla Inter i Plus Jakarta Sans z lokalnymi plikami woff2
        bloki_font = re.findall(r"@font-face\s*\{[^}]+\}", css, re.S)
        self.assertGreaterEqual(len(bloki_font), 4, "oczekiwane @font-face dla Inter i Plus Jakarta Sans")
        wszystkie_font = "\n".join(bloki_font)
        self.assertIn("Inter", wszystkie_font)
        self.assertIn("Plus Jakarta Sans", wszystkie_font)
        for plik in WYMAGANE_CZCIONKI:
            self.assertIn(f"czcionki/{plik}", wszystkie_font)
        for blok in bloki_font:
            self.assertNotIn("http://", blok.lower())
            self.assertNotIn("https://", blok.lower())

        # Wspólne elementy z makiet: kolory, odstępy, karty, przyciski, plakietki, tabele, formularze, przełączniki, chipy, podpowiedź
        for selektor in (
            "--bg-canvas:",
            "--mint:",
            "--font-sans:",
            "--font-display:",
            ".cv-shell",
            ".cv-rail",
            ".cv-nav-item",
            ".cv-nav-badge",
            ".cv-card",
            ".cv-btn-primary",
            ".cv-btn-outline",
            ".static-badge",
            ".cv-table",
            ".text-input",
            ".toggle-switch",
            ".tag-chip",
            ".floating-tooltip",
            ".tip-indicator",
        ):
            self.assertIn(selektor, css, f"brak stylu {selektor} w wyglad.css")

    def test_czcionki_woff2_i_licencja_ofl_leza_w_repozytorium(self):
        kat = pomoc.KORZEN / "automat" / "czcionki"
        self.assertTrue(kat.is_dir(), "brak katalogu automat/czcionki")
        for nazwa in WYMAGANE_CZCIONKI:
            plik = kat / nazwa
            self.assertTrue(plik.is_file(), f"brak pliku czcionki {nazwa}")
            dane = plik.read_bytes()
            self.assertTrue(dane.startswith(b"wOF2"), f"{nazwa} nie jest poprawnym plikiem WOFF2")
            self.assertGreater(len(dane), 4000, f"{nazwa} jest podejrzanie mały")

        ofl = kat / "OFL.txt"
        self.assertTrue(ofl.is_file(), "brak pliku licencji OFL.txt w automat/czcionki/")
        tekst = ofl.read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE", tekst.upper())
        self.assertIn("Inter", tekst)
        self.assertIn("Plus Jakarta Sans", tekst)


class TestRamaNowyWygladMenu(unittest.TestCase):
    def test_menu_boczne_ma_6_punktow_kreske_liczniki_i_podswietlenie(self):
        from automat import rama

        html = rama.strona_html(
            "Tytuł",
            "oferty",
            "<p>x</p>",
            "tok",
            liczniki={"pulpit": 5, "wyslane": 3, "baza": 2},
        )
        self.assertRegex(html, r'<aside class="cv-rail\b')
        nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*aria-label="Główne"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav)
        grupy = re.findall(r'<div class="cv-nav-group[^"]*">(.*?)</div>', nav.group(1), re.S)
        self.assertEqual(len(grupy), 2, "menu boczne ma górną grupę (4) i dolną pod kreską (2)")
        self.assertIn("cv-nav-group-bottom", nav.group(1))

        gorne = re.findall(r"<a\b[^>]*>.*?</a>", grupy[0], re.S)
        dolne = re.findall(r"<a\b[^>]*>.*?</a>", grupy[1], re.S)
        self.assertEqual(len(gorne), 4)
        self.assertEqual(len(dolne), 2)

        linki = gorne + dolne
        for a, (etykieta, adres) in zip(linki, MENU_NOWE):
            self.assertIn(f'href="{adres}"', a)
            self.assertIn(etykieta, a)
            self.assertIn("<svg", a)

        # Liczniki: Do zrobienia (5), Wysłane (3), Moje CV (2); brak licznika przy Oferty, Automat, Ustawienia
        self.assertIn('<span class="cv-nav-badge">5</span>', linki[0])
        self.assertNotIn("cv-nav-badge", linki[1])
        self.assertIn('<span class="cv-nav-badge subtle">3</span>', linki[2])
        self.assertIn('<span class="cv-nav-badge warn"', linki[3])
        self.assertIn(">2</span>", linki[3])
        self.assertNotIn("cv-nav-badge", linki[4])
        self.assertNotIn("cv-nav-badge", linki[5])

        # Aktywny punkt podświetlony (Oferty)
        self.assertIn("active", linki[1])
        self.assertIn('aria-current="page"', linki[1])
        for i, a in enumerate(linki):
            if i != 1:
                self.assertNotIn('aria-current="page"', a)

    def test_liczniki_zerowe_nie_pokazuja_plakietek(self):
        from automat import rama

        html = rama.strona_html(
            "Tytuł", "pulpit", "<p>x</p>", "tok", liczniki={"pulpit": 0, "wyslane": 0, "baza": 0}
        )
        nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav)
        self.assertNotIn("cv-nav-badge", nav.group(1))

    def test_pomocnik_podpowiedzi_zwraca_data_tooltip_i_ikone_i(self):
        from automat import rama

        atr = rama.atrybuty_podpowiedzi('Opis "opcji" z <tagiem>', pozycja="bottom")
        self.assertIn('data-tooltip="Opis &quot;opcji&quot; z &lt;tagiem&gt;"', atr)
        self.assertIn('data-tooltip-pos="bottom"', atr)
        ik = rama.ikona_podpowiedzi()
        self.assertIn("tip-indicator", ik)
        self.assertIn(">i<", ik)


class TestRamaNowyWygladHTTP(SwiatPelny):
    def _ekrany_html(self) -> tuple[str, ...]:
        return (
            "",
            "oferty",
            "oferty?dzien=dzis",
            "wyslane",
            "oferta/625/101",
            "dziennik",
            "dziennik?okno=dzis",
            "dziennik?okno=7",
            "dziennik?okno=30",
            "baza",
            f"baza/fakty/{self.temat}",
            "baza/cv",
            "baza/wklej",
            f"baza/popraw?skrot={self.skrot}",
            f"baza/usun?skrot={self.skrot}",
            "baza/rozmowa",
            "baza/pytania",
            "ustawienia",
            "ustawienia/profil",
            "ustawienia/szukanie",
            "ustawienia/ocena",
            "ustawienia/samodzielnosc",
            "ustawienia/modele",
            "ustawienia/konta",
            "ustawienia/harmonogram",
            "zaawansowane",
            "start",
            "start/1",
            "start/2",
            "start/3",
            "start/4",
            "start/6",
            "start/7",
            "start/5",
            "start/5/rozmowa/1",
        )

    def test_kazdy_ekran_get_ma_nowy_arkusz_menu_6_punktow_asystenta_tooltip_i_zero_sieci(self):
        # Dodaj otwarte pytanie przy ofercie CZEKA, aby potwierdzić licznik pytań przy „Moje CV”
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        try:
            o = {"tab": 625, "id": 777, "firma": "Beta", "tytul": "Lead", "url": "https://example.test/777"}
            s.przejdz(625, 777, st.WYBRANA, "test", "napisz", o)
            s.przejdz(625, 777, st.ZWIAD, "test", "zwiad", o)
            s.przejdz(625, 777, st.CV_W_TOKU, "test", "cv", o)
            s.przejdz(625, 777, st.CZEKA, "test", "pytania", o)
        finally:
            s.zamknij()
        teczka_777 = self.kat / "wyniki" / "beta-lead-2026-12-07"
        teczka_777.mkdir(parents=True, exist_ok=True)
        (teczka_777 / "_automat.json").write_text(
            json.dumps({"tab": 625, "wiersz": 777}), encoding="utf-8"
        )
        (teczka_777 / "pytania.md").write_text(
            "# Pytania\n\n## 1. Zwiad (blokuje)\n- **Pytanie:** Czy masz prawo jazdy?\n",
            encoding="utf-8",
        )

        for sciezka in self._ekrany_html():
            with self.subTest(sciezka=sciezka or "/"):
                kod, nag, dane = self.get_panel(sciezka)
                self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
                html = dane.decode("utf-8")

                # Nowy arkusz bez usuniętego arkusza Tablera
                self.assertNotIn(ARKUSZ_TABLER, html)
                self.assertIn('<link rel="stylesheet" href="wyglad.css">', html)
                self.assertIn("font-src 'self'", nag.get("Content-Security-Policy", ""))

                # Brak ładowania z sieci w <link>, <script> i @font-face
                for tag in re.findall(r"<(?:link|script)\b[^>]*>", html, re.I):
                    self.assertNotIn("http://", tag.lower(), tag)
                    self.assertNotIn("https://", tag.lower(), tag)
                for blok in re.findall(r"@font-face\s*\{[^}]*\}", html, re.S | re.I):
                    self.assertNotIn("http://", blok.lower(), blok)
                    self.assertNotIn("https://", blok.lower(), blok)

                # Silnik podpowiedzi obecny na każdej stronie (element dymka + skrypt panel.js)
                self.assertIn('id="floatingTooltip"', html)
                self.assertIn('role="tooltip"', html)
                self.assertIn('<script src="panel.js" defer></script>', html)

                # Kreator (/start*) używa skupionej ramy bez menu bocznego i bez górnego paska Asystenta
                if sciezka == "start" or sciezka.startswith("start/"):
                    self.assertNotRegex(html, r'<aside class="cv-rail\b')
                    self.assertNotIn('aria-label="Główne"', html)
                    self.assertNotIn("cv-topbar", html)
                    self.assertIn('id="cv-main"', html)
                    self.assertIn("onboarding-shell", html)
                    continue

                # Menu boczne z 6 punktami w kolejności z makiety
                self.assertRegex(html, r'<aside class="cv-rail\b')
                nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*aria-label="Główne"[^>]*>(.*?)</nav>', html, re.S)
                self.assertIsNotNone(nav)
                linki = re.findall(r"<a\b[^>]*>.*?</a>", nav.group(1), re.S)
                self.assertEqual(len(linki), 6)
                for a, (etykieta, adres) in zip(linki, MENU_NOWE):
                    self.assertIn(f'href="{adres}"', a)
                    self.assertIn(etykieta, a)
                aktywne = [a for a in linki if 'aria-current="page"' in a]
                self.assertEqual(len(aktywne), 1, f"dokładnie 1 aktywny punkt menu: {sciezka}")
                self.assertRegex(linki[3], r'class="cv-nav-badge warn"[^>]*>1</span>')
                self.assertIn("nav-status-dot", linki[4], "Automat pokazuje kropkę stanu")

                # Guzik Asystent w górnym pasku po prawej
                topbar = re.search(r'<header\b[^>]*class="[^"]*cv-topbar[^"]*"[^>]*>(.*?)</header>', html, re.S)
                self.assertIsNotNone(topbar, f"brak .cv-topbar na {sciezka}")
                self.assertIn("data-agent-katalog", topbar.group(1))
                self.assertIn("Asystent", topbar.group(1))

    def test_serwer_podaje_wyglad_css_czcionki_i_skrypt_z_podpowiedziami_tylko_z_tokenem(self):
        kod, nag, dane = self.get_panel("wyglad.css")
        self.assertEqual(kod, 200)
        self.assertEqual(nag.get("Content-Type"), "text/css; charset=utf-8")
        css = dane.decode("utf-8")
        self.assertNotIn("http://", css.lower())
        self.assertNotIn("https://", css.lower())
        self.assertEqual(self.get("/zly-token/wyglad.css")[0], 404)

        for nazwa in WYMAGANE_CZCIONKI:
            kod, nag, dane = self.get_panel(f"czcionki/{nazwa}")
            self.assertEqual(kod, 200, nazwa)
            self.assertEqual(nag.get("Content-Type"), "font/woff2")
            self.assertTrue(dane.startswith(b"wOF2"))
            self.assertEqual(self.get(f"/zly-token/czcionki/{nazwa}")[0], 404)

        self.assertEqual(self.get_panel("czcionki/nie-ma.woff2")[0], 404)
        self.assertEqual(self.get_panel("czcionki/../panel.css")[0], 404)

        kod, _, js = self.get_panel("panel.js")
        self.assertEqual(kod, 200)
        tekst_js = js.decode("utf-8")
        self.assertIn("floatingTooltip", tekst_js)
        self.assertIn("data-tooltip", tekst_js)

    def test_podpowiedz_data_tooltip_dziala_myszka_i_klawiatura_oraz_asystent_otwiera_rozmowe(self):
        import pytest

        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")

            browser = pw.chromium.launch(
                executable_path=str(chromium),
                env=pomoc.env_chrome(kat_tmp),
            )
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                zewnetrzne = []
                page.on("request", lambda req: zewnetrzne.append(req.url) if not req.url.startswith(f"http://127.0.0.1:{self.port}/") else None)

                odp = page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/ustawienia")
                self.assertEqual(odp.status, 200)
                self.assertEqual(zewnetrzne, [], f"strona wczytała zasoby z sieci: {zewnetrzne}")

                # Wstrzyknij element z data-tooltip i ikoną „i” — silnik podpowiedzi musi go obsłużyć
                page.evaluate(
                    """() => {
                    const btn = document.createElement('button');
                    btn.id = 'test-tip-btn';
                    btn.type = 'button';
                    btn.setAttribute('data-tooltip', 'Podpowiedź testowa dla opcji');
                    btn.innerHTML = 'Opcja <span class="tip-indicator" aria-hidden="true">i</span>';
                    document.getElementById('cv-main').prepend(btn);
                }"""
                )
                tip = page.locator("#floatingTooltip")
                self.assertEqual(tip.get_attribute("aria-hidden"), "true")

                # 1. Myszka (hover)
                page.locator("#test-tip-btn").hover()
                playwright.expect(tip).to_have_class(re.compile(r"\bvisible\b"))
                self.assertEqual(tip.get_attribute("aria-hidden"), "false")
                self.assertIn("Podpowiedź testowa dla opcji", tip.inner_text())

                # Zjazd myszką ukrywa dymek
                page.mouse.move(5, 5)
                playwright.expect(tip).not_to_have_class(re.compile(r"\bvisible\b"))

                # 2. Klawiatura (focus + Escape)
                page.locator("#test-tip-btn").focus()
                playwright.expect(tip).to_have_class(re.compile(r"\bvisible\b"))
                self.assertIn("Podpowiedź testowa dla opcji", tip.inner_text())
                page.keyboard.press("Escape")
                playwright.expect(tip).not_to_have_class(re.compile(r"\bvisible\b"))

                # 3. Guzik Asystent w prawym górnym rogu otwiera dzisiejszą rozmowę z agentem
                asystent = page.locator(".cv-topbar [data-agent-katalog]")
                playwright.expect(asystent).to_be_visible()
                box = asystent.bounding_box()
                self.assertGreater(box["x"], 900, "guzik Asystent powinien być w prawym górnym rogu")
                self.assertLess(box["y"], 100, "guzik Asystent powinien być w prawym górnym rogu")
                asystent.click()
                okno = page.get_by_role("dialog", name="Asystent")
                playwright.expect(okno).to_be_visible()
                playwright.expect(okno.locator('[data-agent-zakres="katalog"]')).to_have_attribute("aria-selected", "true")
                page.keyboard.press("Escape")
                playwright.expect(okno).to_be_hidden()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
