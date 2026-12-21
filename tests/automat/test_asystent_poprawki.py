"""Testy poprawek 1:1 panelu Asystenta do makiety docs/wyglad-2026-12/asystent.html (cv-match-105)."""

from __future__ import annotations

import os
import re
import unittest
import urllib.parse
from pathlib import Path

import pomoc
import test_agent_oferty as tao

from automat import ikony, stan as st, strona


def _panel_okna(html: str, id_: str = "agent") -> str:
    m = re.search(rf'<dialog\b[^>]*id="{re.escape(id_)}"[^>]*>(.*?)</dialog>', html, re.S)
    assert m is not None, f'brak <dialog id="{id_}">'
    return m.group(1)


class TestAsystentPoprawki1do1(tao.Serwer):
    def _post_agent(self, adres: str, akcja: str, **pola) -> tuple[int, str]:
        dane = {"akcja": akcja, "znacznik": strona.znacznik(self.token), **pola}
        kod, _, html = self.zadanie("POST", adres, urllib.parse.urlencode(dane))
        return kod, html

    def test_pozycja_5_ikona_dymka_z_pytajnikiem_i_grubosc_x_w_naglowku(self):
        # Pozycja #5: okrągły dymek ze znakiem „?” w .cv-agent-icon-badge (nie kanciasty message-question)
        # oraz grubsza kreska ikony × (stroke-width="2.4") w przycisku Zamknij.
        self.assertIn("assistant-bubble", ikony.SCIEZKI)
        kod, panel = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod, 200)

        badge = re.search(r'<div class="cv-agent-icon-badge"[^>]*>(.*?)</div>', panel, re.S)
        self.assertIsNotNone(badge)
        self.assertIn(ikony.SCIEZKI["assistant-bubble"], badge.group(1))
        self.assertNotIn(ikony.SCIEZKI["message-question"], badge.group(1))
        self.assertIn('stroke-width="2.1"', badge.group(1))

        zamknij = re.search(r'<button\b[^>]*class="[^"]*cv-agent-close[^"]*"[^>]*>(.*?)</button>', panel, re.S)
        self.assertIsNotNone(zamknij)
        self.assertIn(ikony.SCIEZKI["x"], zamknij.group(1))
        self.assertIn('stroke-width="2.4"', zamknij.group(1))

        # Szablon JS w ramie również używa assistant-bubble i grubszego ×
        kod_str, _, html = self.zadanie("GET", f"oferta/{tao.TAB}/{tao.WIERSZ}")
        self.assertEqual(kod_str, 200)
        tpl = re.search(r'<template id="cv-agent-szablon">(.*?)</template>', html, re.S)
        self.assertIsNotNone(tpl)
        self.assertIn(ikony.SCIEZKI["assistant-bubble"], tpl.group(1))
        self.assertIn('stroke-width="2.4"', tpl.group(1))

    def test_pozycja_6_dwukolumnowy_przelacznik_zakresu_zawsze_dwie_zakladki(self):
        # Pozycja #6: w trybie oferty i w trybie katalogu tor .cv-agent-segmented ma 2 kolumny i 2 zakładki
        kod_o, panel_o = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_o, 200)
        self.assertNotIn("is-single", panel_o)
        tab_o = re.search(r'<button\b[^>]*data-agent-zakres="oferta"[^>]*>(.*?)</button>', panel_o, re.S)
        tab_k = re.search(r'<button\b[^>]*data-agent-zakres="katalog"[^>]*>(.*?)</button>', panel_o, re.S)
        self.assertIsNotNone(tab_o)
        self.assertIsNotNone(tab_k)
        self.assertIn('aria-selected="true"', tab_o.group(0))
        self.assertIn(f"Ta oferta (#{tao.WIERSZ})", tab_o.group(1))
        self.assertIn('aria-selected="false"', tab_k.group(0))
        self.assertIn("Wszystkie oferty i automat", tab_k.group(1))

        # Poza widokiem oferty: nadal 2 zakładki (bez is-single), lewa wyraźnie nieaktywna (aria-disabled="true")
        kod_k, panel_k = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod_k, 200)
        self.assertNotIn("is-single", panel_k)
        tab_o_k = re.search(r'<button\b[^>]*data-agent-zakres="oferta"[^>]*>(.*?)</button>', panel_k, re.S)
        tab_k_k = re.search(r'<button\b[^>]*data-agent-zakres="katalog"[^>]*>(.*?)</button>', panel_k, re.S)
        self.assertIsNotNone(tab_o_k)
        self.assertIsNotNone(tab_k_k)
        self.assertIn('aria-disabled="true"', tab_o_k.group(0))
        self.assertIn('aria-selected="false"', tab_o_k.group(0))
        self.assertIn("Ta oferta", tab_o_k.group(1))
        self.assertIn('data-tooltip="', tab_o_k.group(0))
        self.assertIn('aria-selected="true"', tab_k_k.group(0))
        self.assertIn("Wszystkie oferty i automat", tab_k_k.group(1))
        # Kolejność: Ta oferta przed Wszystkie oferty i automat
        self.assertLess(panel_k.index('data-agent-zakres="oferta"'), panel_k.index('data-agent-zakres="katalog"'))

    def test_pozycja_7_ikona_pojedynczej_strzalki_cofania_w_nowa_rozmowa(self):
        # Pozycja #7: pojedyncza strzałka cofania (rotate-ccw) zamiast dwóch strzałek w kółku (refresh)
        self.assertIn("rotate-ccw", ikony.SCIEZKI)
        kod, panel = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod, 200)
        btn = re.search(r'<button\b[^>]*class="[^"]*cv-agent-new-chat[^"]*"[^>]*>(.*?)</button>', panel, re.S)
        self.assertIsNotNone(btn)
        self.assertIn(ikony.SCIEZKI["rotate-ccw"], btn.group(1))
        self.assertNotIn(ikony.SCIEZKI["refresh"], btn.group(1))
        self.assertIn('stroke-width="2.2"', btn.group(1))

    def test_pozycja_8_karta_pustego_stanu_ma_dokladne_napisy_i_liste_3_przykladow(self):
        # Pozycja #8 (katalog): dokładny tytuł ze słowem „cały”, dokładny opis i lista 3 pytań
        kod_k, panel_k = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod_k, 200)
        empty_k = re.search(r'<div class="cv-agent-empty">(.*?)</div>', panel_k, re.S)
        self.assertIsNotNone(empty_k)
        self.assertIn("Zapytaj o cały katalog ofert i pracę automatu", empty_k.group(1))
        self.assertIn(
            "Sprawdzę, co automat właśnie przetwarza, które oferty czekają na Twoje odpowiedzi i wyszukam najlepsze dopasowania.",
            empty_k.group(1),
        )
        lista_k = re.search(r'<ul class="cv-agent-empty-list">(.*?)</ul>', empty_k.group(1), re.S)
        self.assertIsNotNone(lista_k, "brak wypunktowanej listy 3 przykładowych pytań w pustym stanie katalogu")
        punkty_k = re.findall(r"<li>(.*?)</li>", lista_k.group(1), re.S)
        self.assertEqual(len(punkty_k), 3)
        self.assertIn("Co teraz robi automat i czy coś go blokuje?", punkty_k[0])
        self.assertIn("Pokaż zdalne oferty powyżej 24 000 zł.", punkty_k[1])
        self.assertIn("Porównaj", punkty_k[2])

        # Pozycja #8 (oferta): dokładny tytuł, opis i lista 3 pytań z makiety
        kod_o, panel_o = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_o, 200)
        empty_o = re.search(r'<div class="cv-agent-empty">(.*?)</div>', panel_o, re.S)
        self.assertIsNotNone(empty_o)
        self.assertIn(f"Zadaj pytanie o ofertę #{tao.WIERSZ}", empty_o.group(1))
        self.assertIn(
            "Pomogę Ci przejrzeć wymagania, wyłapać braki w CV oraz ocenić warunki ogłoszenia bez wychodzenia z Teczki oferty.",
            empty_o.group(1),
        )
        lista_o = re.search(r'<ul class="cv-agent-empty-list">(.*?)</ul>', empty_o.group(1), re.S)
        self.assertIsNotNone(lista_o, "brak wypunktowanej listy 3 przykładowych pytań w pustym stanie oferty")
        punkty_o = re.findall(r"<li>(.*?)</li>", lista_o.group(1), re.S)
        self.assertEqual(
            punkty_o,
            [
                "„Czego brakuje w moim CV do tej oferty?”",
                "„Podsumuj najważniejsze wymagania i widełki.”",
                "„Na co uważać przed wysłaniem zgłoszenia?”",
            ],
        )

    def test_pozycja_9_trzy_zwiezle_szybkie_pytania_bez_kropki_w_obu_zakresach(self):
        # Dodaj 2 wstrzymane CV w bazie stanu ponad stan początkowy, żeby sprawdzić żywy licznik w 2. przycisku katalogu
        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            ile_przed = sum(len(s.aplikacje(stan)) for stan in (st.CZEKA, st.ZATRZYMANA, st.DECYZJA))
            for nr in (10, 11):
                o = {"tab": 625, "id": nr, "firma": f"Firma{nr}", "tytul": f"Rola {nr}", "url": f"https://example.test/{nr}"}
                s.przejdz(625, nr, st.WYBRANA, "test", "napisz", o)
                s.przejdz(625, nr, st.ZWIAD, "test", "zwiad", o)
                s.przejdz(625, nr, st.CV_W_TOKU, "test", "cv", o)
                s.przejdz(625, nr, st.CZEKA, "test", "pytania", o)
        finally:
            s.zamknij()
        oczekiwane_n = ile_przed + 2

        # Zakres katalogu: 3 krótkie przyciski bez kropki na końcu
        kod_k, panel_k = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod_k, 200)
        chipy_k = re.findall(r'<button\b[^>]*data-agent-propozycja[^>]*>(.*?)</button>', panel_k, re.S)
        self.assertEqual(len(chipy_k), 3)
        self.assertEqual(chipy_k[0], "Status automatu i kolejki")
        self.assertEqual(chipy_k[1], f"Czemu {oczekiwane_n} CV stoją?")
        self.assertTrue(chipy_k[2].startswith("Porównaj #"), chipy_k[2])
        for chip in chipy_k:
            self.assertFalse(chip.endswith("."), f"Szybkie pytanie nie powinno kończyć się kropką: {chip!r}")
        self.assertNotIn("Ustawienia pytań", panel_k)

        # Zakres oferty: domyślnie 3 zwięzłe przyciski zgodne z makietą, bez kropki na końcu i bez linku Ustawienia pytań
        kod_o, panel_o = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_o, 200)
        chipy_o = re.findall(r'<button\b[^>]*data-agent-propozycja[^>]*>(.*?)</button>', panel_o, re.S)
        self.assertEqual(
            chipy_o,
            ["Podsumuj wymagania", f"Ryzyka w ofercie #{tao.WIERSZ}", "Pytania na rozmowę"],
        )
        for chip in chipy_o:
            self.assertFalse(chip.endswith("."), f"Szybkie pytanie nie powinno kończyć się kropką: {chip!r}")
        self.assertNotIn("Ustawienia pytań", panel_o)

    def test_pozycja_10_wielokropek_i_brak_podwojnego_obramowania_pola_wpisywania(self):
        # Placeholdery kończą się znakiem wielokropka „…” (U+2026), nigdy trzema kropkami „...”
        kod_o, panel_o = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_o, 200)
        self.assertIn(f'placeholder="Zapytaj o ofertę #{tao.WIERSZ}…"', panel_o)
        self.assertNotIn('...', panel_o)

        kod_k, panel_k = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod_k, 200)
        self.assertIn('placeholder="Zapytaj o oferty lub pracę automatu…"', panel_k)
        self.assertNotIn('...', panel_k)

        # CSS nie nakłada outline na .cv-agent-textarea przy :focus-visible (reguła nie może przegrać specyficznością)
        css = (Path(__file__).resolve().parents[2] / "automat" / "agent_oferty.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"\.cv-agent\s+textarea:focus-visible\s*,")
        self.assertRegex(css, r"\.cv-agent\s+\.cv-agent-textarea:focus-visible[^{]*\{[^}]*outline:\s*none")

    def test_pozycje_1_2_3_4_teczka_oferty_w_tle_aktywne_oferty_i_spojny_gorny_pasek(self):
        # Na Teczce oferty: brak paska „CV Match”, w lewym menu aktywne „Oferty”, ikona file-lines przy „Moje CV”,
        # kropka .nav-status-dot przy „Automat”, a przycisk „Asystent” otwiera kontekst oferty.
        kod, _, html = self.zadanie("GET", f"oferta/{tao.TAB}/{tao.WIERSZ}")
        self.assertEqual(kod, 200)
        self.assertNotIn("CV Match", html)
        nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav)
        link_oferty = re.search(r'<a\b[^>]*href="oferty"[^>]*>.*?</a>', nav.group(1), re.S)
        self.assertIsNotNone(link_oferty)
        self.assertIn("active", link_oferty.group(0))
        self.assertIn('aria-current="page"', link_oferty.group(0))
        self.assertIn(ikony.SCIEZKI["file-lines"], nav.group(1))
        self.assertIn("nav-status-dot", nav.group(1))

    def test_przegladarka_brak_podwojnej_ramki_textarea_i_dwie_kolumny_przelacznika(self):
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
                page = browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
                page.route("https://**/*", lambda route: route.abort())
                page.set_default_timeout(5000)

                # Poza ofertą (Dziś): 2 kolumny w .cv-agent-segmented, 3 szybkie pytania, lista 3 przykładów, brak outline na textarea
                page.goto(f"http://127.0.0.1:{self.port}/{self.token}/")
                page.locator(".cv-topbar [data-agent-katalog]").click()
                drawer = page.get_by_role("dialog", name="Asystent")
                playwright.expect(drawer).to_be_visible()

                tabs = drawer.locator(".cv-agent-tab")
                playwright.expect(tabs).to_have_count(2)
                b0 = tabs.nth(0).bounding_box()
                b1 = tabs.nth(1).bounding_box()
                self.assertAlmostEqual(b0["y"], b1["y"], delta=2)
                self.assertAlmostEqual(b0["width"], b1["width"], delta=4)
                playwright.expect(tabs.nth(0)).to_have_attribute("aria-disabled", "true")
                playwright.expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")

                playwright.expect(drawer.locator(".cv-agent-empty-list li")).to_have_count(3)
                playwright.expect(drawer.locator("[data-agent-propozycja]")).to_have_count(3)

                # Fokus klawiaturą/myszą na textarea nie daje wewnętrznego outline
                textarea = drawer.locator(".cv-agent-textarea")
                textarea.focus()
                outline = textarea.evaluate("el => getComputedStyle(el).outlineStyle")
                self.assertEqual(outline, "none", "Pole textarea nie może mieć wewnętrznej obwódki outline")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
