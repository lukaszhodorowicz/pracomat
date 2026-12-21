"""Testy nowego wyglądu kreatora pierwszego uruchomienia (cv-match-96, makieta docs/wyglad-2026-12/kreator.html).

Sprawdzają wymagania nowego wyglądu:
- brak menu bocznego (skupiona rama kreatora bez `.cv-rail` i `.cv-topbar`),
- pasek 7 kroków (zrobione ✓, aktywny podświetlony, każdy klikalny) na wszystkich krokach w tym kroku 5,
- pytanie kroku z ikoną, kontrolki jak w Ustawieniach (kafelki, chipy, przełączniki, stepper, przyciski rytmu, bez `<select>`),
- brak podpisów pod opcjami — wszystkie opisy siedzą w `data-tooltip`,
- stopka „Wstecz” / „Dalej” oraz wszystkie stany kroku 7 (`start_krok7`).
"""

from __future__ import annotations

import os
import re
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import pomoc
from test_start_cykl import WIERSZE_PROBY, program
from test_strona_start import DANE_KROKU_1, KLUCZ_API, Podstawa

from automat import konfiguracja, rama, start_widok, start_zapis, strona_start
from automat import start_cykl as cykl
from automat import start_proba as proba
from automat import start_stan as ss
from automat import ustawienia_klucze as uk
from automat.ustawienia_klucze_modele import DOSTAWCY_OPIS
from automat.ustawienia_kontrolki_wybor import POZIOMY_OPIS

NAZWY_KROKOW = (  # w kolejności paska; adresy kroków zostają (`ss.KOLEJNOSC`)
    "Kim jesteś",
    "Model AI",
    "Twoje CV",
    "Czego szukasz",
    "Narzędzia",
    "Samodzielność",
    "Próba",
)
PYTANIA = {
    1: "Kim jesteś?",
    2: "Jakiej pracy szukasz?",
    3: "Który model AI pracuje za Ciebie?",
    4: "Czego brak Ci nie przeszkadza?",
    5: "Twoje CV",
    6: "Ile mam robić sam?",
    7: "Próba na sucho",
}


class _ZbieraczTekstuITooltipow(HTMLParser):
    """Rozdziela widoczny tekst dokumentu (poza `<style>`/`<script>`) od wartości `data-tooltip` i klas elementów."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pomin = 0
        self.teksty: list[str] = []
        self.tooltipy: list[str] = []
        self.klasy: set[str] = set()

    def _zbierz_atrybuty(self, attrs) -> None:
        for k, v in attrs:
            if k == "data-tooltip" and v:
                self.tooltipy.append(v)
            elif k == "class" and v:
                self.klasy.update(v.split())

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("style", "script", "title"):
            self._pomin += 1
        self._zbierz_atrybuty(attrs)

    def handle_startendtag(self, tag: str, attrs) -> None:
        self._zbierz_atrybuty(attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script", "title") and self._pomin > 0:
            self._pomin -= 1

    def handle_data(self, data: str) -> None:
        if self._pomin == 0:
            self.teksty.append(data)


def _widoczny_i_tooltipy(html: str) -> tuple[str, list[str], set[str]]:
    p = _ZbieraczTekstuITooltipow()
    p.feed(html)
    p.close()
    return " ".join(" ".join(p.teksty).split()), p.tooltipy, p.klasy


class TestPasekIKartaKreatora(Podstawa):
    def test_pasek_7_krokow_klikalny_na_kazdym_kroku_i_w_kroku_5(self):
        for n in range(1, 8):
            kod, html, _ = self.get(f"start/{n}")
            self.assertEqual(kod, 200, n)
            ol = re.search(r'<ol\b[^>]*aria-label="Kroki kreatora"[^>]*>(.*?)</ol>', html, re.S)
            self.assertIsNotNone(ol, f"brak paska 7 kroków na start/{n}")
            linki = re.findall(r"<a\b[^>]*>.*?</a>", ol.group(1), re.S)
            self.assertEqual(len(linki), 7, f"oczekiwano 7 kroków na start/{n}")
            for i, (nr, nazwa) in enumerate(zip(ss.KOLEJNOSC, NAZWY_KROKOW)):
                self.assertIn(f'href="start/{nr}"', linki[i])
                self.assertIn(nazwa, linki[i])
            aktywne = [l for l in linki if 'aria-current="step"' in l]
            self.assertEqual(len(aktywne), 1, f"dokładnie 1 aktywny krok na start/{n}")
            self.assertIn(f'href="start/{n}"', aktywne[0])
            self.assertIn("active", aktywne[0])

    def test_zrobione_kroki_maja_znak_ptaszka_w_pasku(self):
        from automat.ikony import SCIEZKI

        self.krok1()
        self.krok2()  # „Czego szukasz” (4. w pasku) zapisane przed „Model AI”
        _, html, _ = self.get("start/3")
        ol = re.search(r'<ol\b[^>]*aria-label="Kroki kreatora"[^>]*>(.*?)</ol>', html, re.S)
        self.assertIsNotNone(ol)
        linki = re.findall(r"<a\b[^>]*>.*?</a>", ol.group(1), re.S)
        for zrobiony in (linki[0], linki[3]):
            self.assertIn(SCIEZKI["wizard-check"], zrobiony)
            self.assertNotIn("✓", zrobiony)
            self.assertIn("done", zrobiony)
        self.assertIn('aria-current="step"', linki[1])
        self.assertNotIn(SCIEZKI["wizard-check"], linki[1])
        self.assertNotIn(SCIEZKI["wizard-check"], linki[2])

    def test_bez_menu_bocznego_skupiona_rama_i_elementy_makiety_na_kazdym_kroku(self):
        for adres, n in (("start", 1), *((f"start/{i}", i) for i in range(1, 8))):
            kod, html, nag = self.get(adres)
            self.assertEqual(kod, 200, adres)
            self.assertIn('<link rel="stylesheet" href="wyglad.css">', html, adres)
            self.assertIn("font-src 'self'", nag.get("Content-Security-Policy", ""), adres)
            self.assertIn('id="floatingTooltip"', html, adres)
            self.assertIn('role="tooltip"', html, adres)
            self.assertIn('<script src="panel.js" defer></script>', html, adres)

            # Brak menu bocznego i górnego paska aplikacji (makieta kreator.html)
            self.assertNotRegex(html, r'<aside\b[^>]*class="[^"]*cv-rail', adres)
            self.assertNotIn('aria-label="Główne"', html, adres)
            self.assertNotIn("cv-topbar", html, adres)
            self.assertNotIn("proto-bar", html, adres)

            # Skupiona rama kreatora: nagłówek z marką i wyjściem do ofert, pasek 7 kroków, pytanie z ikoną, stopka
            self.assertIn("onboarding-shell", html, adres)
            self.assertIn("onboarding-header", html, adres)
            self.assertIn('id="cv-main"', html, adres)
            self.assertIn("Pierwsza konfiguracja", html, adres)
            self.assertIn('href="oferty">Pomiń konfigurację</a>', html, adres)
            self.assertIn("stepper-card", html, adres)
            self.assertIn(f"Krok {ss.pozycja(n)} z 7", html, adres)
            self.assertIn("step-header", html, adres)
            self.assertIn("step-icon-badge", html, adres)
            self.assertIn("wizard-footer", html, adres)

            # Brak zewnętrznych zasobów sieciowych
            for tag in re.findall(r"<(?:link|script)\b[^>]*>", html, re.I):
                self.assertNotIn("http://", tag.lower(), tag)
                self.assertNotIn("https://", tag.lower(), tag)

    def test_rama_strona_html_ma_tryb_bez_menu_i_paska_gornego(self):
        html = rama.strona_html("Kreator", "ustawienia", "<p>Treść kroku</p>", "tok123", bez_menu=True)
        self.assertIn('<link rel="stylesheet" href="wyglad.css">', html)
        self.assertIn('id="cv-main"', html)
        self.assertIn('id="floatingTooltip"', html)
        self.assertIn("onboarding-shell", html)
        self.assertIn("onboarding-header", html)
        self.assertIn('href="oferty">Pomiń konfigurację</a>', html)
        self.assertIn("<p>Treść kroku</p>", html)
        self.assertNotIn("cv-rail", html)
        self.assertNotIn("cv-topbar", html)
        self.assertNotIn('aria-label="Główne"', html)
        self.assertNotIn("data-agent-katalog", html)

    def test_tytuly_w_formie_pytania_ikony_przyciski_wstecz_dalej_i_brak_select(self):
        for n, tytul in PYTANIA.items():
            kod, html, _ = self.get(f"start/{n}")
            self.assertEqual(kod, 200, n)
            self.assertNotIn("<select", html.lower(), f"<select> na start/{n}")
            self.assertIn(f"Krok {ss.pozycja(n)} z 7", html)
            h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", html, re.S)
            self.assertIsNotNone(h1, n)
            self.assertIn(tytul, h1.group(1))
            self.assertIn("data-tooltip=", h1.group(0), f"nagłówek kroku {n} bez podpowiedzi data-tooltip")
            self.assertIn("tip-indicator", h1.group(1), f"nagłówek kroku {n} bez wskaźnika podpowiedzi")
            step_head = re.search(r'<div class="step-header"[^>]*>(.*?)</div>\s*(?:<div|<form|<section)', html, re.S)
            self.assertIsNotNone(step_head, f"brak .step-header na start/{n}")
            self.assertIn("<svg", step_head.group(1), f"nagłówek kroku {n} bez ikony")
            self.assertIn("Wstecz", html)
            if n == 1:
                self.assertNotIn('href="start/0"', html)
            else:
                self.assertIn(f'href="start/{ss.poprzedni(n)}"', html)
            if n not in (5, 7):
                btn = re.search(r'<button\b[^>]*kr-btn-dalej[^>]*type="submit"[^>]*>(.*?)</button>', html, re.S)
                self.assertIsNotNone(btn, f"brak przycisku Dalej na start/{n}")
                self.assertIn("Dalej", btn.group(1))
                self.assertIn("<svg", btn.group(1))

    def test_brak_podpisow_pod_opcjami_opisy_siedza_w_data_tooltip(self):
        po_nazwie = uk.po_nazwie()
        # Dla każdego kroku: brak klas podpisów pod opcjami oraz opisy w data-tooltip zamiast w widocznym tekście
        for n in range(1, 8):
            kod, html, _ = self.get(f"start/{n}")
            self.assertEqual(kod, 200, n)
            widoczny, tooltipy, klasy = _widoczny_i_tooltipy(html)
            for zakazana in ("ust-opis", "ust-model-desc", "ust-poziom-desc", "ust-sw-desc", "kr-opis"):
                self.assertNotIn(zakazana, klasy, f"widoczny podpis .{zakazana} na start/{n}")
            self.assertGreater(len(tooltipy), 0, f"brak data-tooltip na start/{n}")
            if n in strona_start.OPISY:
                opis = strona_start.OPISY[n]
                self.assertNotIn(opis, widoczny, f"opis kroku {n} nie powinien stać jako podpis na ekranie")
                self.assertIn(opis, tooltipy, f"opis kroku {n} powinien być w data-tooltip")

        # Krok 1: opisy pól (email, telefon, linkedin) w data-tooltip, nie w widocznym tekście
        wid1, tips1, _ = _widoczny_i_tooltipy(self.get("start/1")[1])
        for nazwa in ("email", "telefon", "linkedin"):
            opis = po_nazwie[nazwa].opis
            self.assertTrue(opis)
            self.assertNotIn(opis, wid1, f"podpis pola {nazwa} widoczny na ekranie")
            self.assertIn(opis, tips1, f"opis pola {nazwa} nie trafił do data-tooltip")

        # Krok 2 („Czego szukasz”) to samo okno rozmowy: bez pól stanowisk, trybów i portali
        self.krok1()
        wid2, _, _ = _widoczny_i_tooltipy(self.get("start/2")[1])
        self.assertNotIn("Szukane stanowiska", wid2)

        # Krok 3: opisy dostawców modelu AI i klucza API w data-tooltip
        wid3, tips3, _ = _widoczny_i_tooltipy(self.get("start/3")[1])
        dostawcy_kreatora = dict(start_zapis.klucze(3)[0].opcje)
        for kod, _, opis, _ in DOSTAWCY_OPIS:
            if kod not in dostawcy_kreatora:
                continue
            self.assertNotIn(opis, wid3, f"podpis dostawcy widoczny na ekranie: {opis}")
            self.assertIn(opis, tips3, f"opis dostawcy brak w data-tooltip: {opis}")
        self.assertNotIn("Wklejasz go raz.", wid3)
        self.assertTrue(any("Wklejasz go raz." in t for t in tips3))

        # Krok 4: opis narzędzi w data-tooltip
        wid4, tips4, _ = _widoczny_i_tooltipy(self.get("start/4")[1])
        opis4 = po_nazwie["narzedzia_bez_odrzutu"].opis
        self.assertNotIn(opis4, wid4)
        self.assertIn(opis4, tips4)

        # Krok 5: opis kroku 5 w data-tooltip (bez długiego podpisu pod nagłówkiem kroku)
        wid5, tips5, _ = _widoczny_i_tooltipy(self.get("start/5")[1])
        self.assertNotIn(start_widok.OPIS_KROKU_5, wid5)
        self.assertIn(start_widok.OPIS_KROKU_5, tips5)

        # Krok 6: opisy poziomów samodzielności i harmonogramu w data-tooltip
        wid6, tips6, _ = _widoczny_i_tooltipy(self.get("start/6")[1])
        for _, _, opis in POZIOMY_OPIS:
            self.assertNotIn(opis, wid6, f"podpis poziomu widoczny na ekranie: {opis}")
            self.assertIn(opis, tips6, f"opis poziomu brak w data-tooltip: {opis}")
        for nazwa in ("harmonogram.tryb", "harmonogram.co", "harmonogram.godziny"):
            opis = po_nazwie[nazwa].opis
            self.assertNotIn(opis, wid6, f"podpis {nazwa} widoczny na ekranie")
            self.assertIn(opis, tips6, f"opis {nazwa} brak w data-tooltip")


class TestKrokiKontrolkiWspolne(Podstawa):
    def test_krok_3_model_ai_kafelkami_i_pole_klucza_tylko_przy_kluczu(self):
        with mock.patch("automat.strona_agent_ai.gotowosc", side_effect=[
            (True, "Gotowy: program claude jest na tym komputerze."),
            (False, "Niegotowy: nie wskazano, skąd wziąć klucz."),
            (False, "Niegotowy: brak programu codex."),
            (False, "Niegotowy: konto ChatGPT nie jest zalogowane w panelu."),
        ]):
            _, html_ok, _ = self.get("start/3")
        self.assertIn("Abonament Claude", html_ok)
        self.assertIn("Wykryty", html_ok)
        self.assertIn("Klucz API", html_ok)
        self.assertIn('name="model.dostawca"', html_ok)
        self.assertIn('name="klucz_api"', html_ok)
        self.assertIn("kr-klucz-wrap", html_ok)
        # Pole klucza ukrywane CSS-em, gdy wybrany inny dostawca niż api
        self.assertIn(':has(input[name="model.dostawca"][value="api"]:checked)', html_ok)

        with mock.patch("automat.strona_agent_ai.gotowosc", side_effect=[
            (False, "Niegotowy: nie znalazłem programu claude na tym komputerze."),
            (False, "Niegotowy: nie wskazano, skąd wziąć klucz."),
            (False, "Niegotowy: brak programu codex."),
            (False, "Niegotowy: konto ChatGPT nie jest zalogowane w panelu."),
        ]):
            _, html_brak, _ = self.get("start/3")
        self.assertIn("Nie wykryto", html_brak)

        # Po błędzie walidacji klucza pole klucza jest jawnie widoczne
        kod, html_bl, _ = self.wyslij(3, model__dostawca="api", klucz_api="")
        self.assertEqual(kod, 400)
        self.assertIn("kr-klucz-widoczny", html_bl)
        self.assertIn("wklej klucz", html_bl)

    def test_krok_4_narzedzia_chipami_z_podpowiedziami(self):
        _, html, _ = self.get("start/4")
        self.assertIn('data-ust-js="chipy"', html)
        self.assertIn('name="narzedzia_bez_odrzutu"', html)
        for nazwa in ("Salesforce", "HubSpot", "Power BI", "Python"):
            self.assertIn(nazwa, html)
        self.assertIn('<script src="panel.js" defer></script>', html)

    def test_krok_5_zachowuje_widok_dodaj_z_cv_z_paskiem_i_nawigacja_kreatora(self):
        _, html, _ = self.get("start/5")
        self.assertIn('aria-label="Kroki kreatora"', html)
        self.assertIn("Dodaj z CV", html)
        self.assertIn("Wyciągnij fakty", html)
        self.assertIn('action="start/5"', html)
        self.assertIn('href="start/4"', html)
        self.assertIn('href="start/6"', html)

    def test_krok_6_samodzielnosc_kafelkami_cv_stepper_rytm_grupa_przyciskow_i_harmonogram(self):
        _, html, _ = self.get("start/6")
        # Samodzielność kafelkami (wspólna z ustawieniami)
        self.assertEqual(html.count('class="ust-tile ust-tile-poziom'), 3)
        self.assertIn("Szukam i pokazuję", html)
        self.assertIn("Piszę CV sam", html)
        self.assertIn("Tylko na piśmie", html)
        # CV dziennie −/+
        self.assertIn('data-ust-js="stepper"', html)
        self.assertIn('data-ust-krok="-1"', html)
        self.assertIn('data-ust-krok="1"', html)
        self.assertIn('name="limit_cv_dziennie"', html)
        # Rytm: dwa tryby + presety + stepper i godziny
        self.assertIn('role="radiogroup"', html)
        self.assertIn('name="harmonogram.tryb"', html)
        self.assertIn('name="harmonogram.co"', html)
        self.assertIn('name="harmonogram.jednostka"', html)
        self.assertIn('name="harmonogram.godziny"', html)
        for etyk in ("30 min", "godzinę", "3 godziny", "dzień"):
            self.assertIn(etyk, html)
        # Zapis rytmu (np. co 3 godziny) oraz trybu „o godzinach”
        kod, _, _ = self.wyslij(
            6, poziom="1", limit_cv_dziennie="4", harmonogram__tryb="co", harmonogram__co="3", harmonogram__jednostka="godzin"
        )
        self.assertEqual(kod, 303)
        kon = konfiguracja.wczytaj(str(self.plik("automat.toml")))
        self.assertEqual((kon["limit_cv_dziennie"], kon["harmonogram.co"], kon["harmonogram.jednostka"]), (4, 3, "godzin"))

        self.wyslij(6, poziom="1", limit_cv_dziennie="4", harmonogram__tryb="godziny", harmonogram__godziny="12:00")
        _, html_g, _ = self.get("start/6")
        self.assertIn('value="godziny" checked', html_g)
        self.assertIn('value="12:00"', html_g)

    def test_krok_7_duzy_przycisk_proby_i_nowe_style_stanow(self):
        ss.oznacz(self.kon, 2)  # próba rusza po zapisanej rozmowie „Czego szukasz”
        _, html, _ = self.get("start/7")
        self.assertIn("cv-btn-primary", html)
        self.assertIn("callout-box amber", html)
        self.assertIn("Uruchom próbę na sucho", html)
        self.assertIn("<svg", html)
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html)

        # Po udanym cyklu link do panelu jest przyciskiem cv-btn-primary z ikoną
        with mock.patch.object(proba, "polecenie", return_value=program(0)):
            self.assertEqual(self.wyslij(7)[0], 303)
            for _ in range(150):
                if not proba.trwa(self.kon):
                    break
                time.sleep(0.05)
        with mock.patch.object(
            cykl, "polecenie", return_value=program(0, WIERSZE_PROBY.replace("na_sucho  ", "ok        "))
        ):
            zn = self.formularz("start/7")["znacznik"][0]
            self.assertEqual(self.zadanie("POST", "start/7/cykl", {"znacznik": [zn]})[0], 303)
            for _ in range(150):
                if not cykl.trwa(self.kon):
                    break
                time.sleep(0.05)
        _, html_po, _ = self.get("start/7")
        self.assertIn("Cykl zakończył się (kod 0)", html_po)
        self.assertRegex(html_po, r'<a[^>]*class="[^"]*cv-btn-primary[^"]*"[^>]*href=""[^>]*>.*Przejdź do panelu')
        # Krok 7 oznaczony jako zrobiony ma is-done / data-zrobiony="tak" na start/7 i ikonę SVG check z innego kroku
        from automat.ikony import SCIEZKI

        ol = re.search(r'<ol\b[^>]*aria-label="Kroki kreatora"[^>]*>(.*?)</ol>', html_po, re.S)
        self.assertIsNotNone(ol)
        linki = re.findall(r"<a\b[^>]*>.*?</a>", ol.group(1), re.S)
        self.assertIn('data-zrobiony="tak"', linki[6])
        self.assertIn('aria-current="step"', linki[6])
        _, html_k6, _ = self.get("start/6")
        ol6 = re.search(r'<ol\b[^>]*aria-label="Kroki kreatora"[^>]*>(.*?)</ol>', html_k6, re.S)
        self.assertIsNotNone(ol6)
        linki6 = re.findall(r"<a\b[^>]*>.*?</a>", ol6.group(1), re.S)
        self.assertIn(SCIEZKI["wizard-check"], linki6[6])

    def test_podpowiedzi_i_uklad_kreatora_playwright(self):
        import pytest

        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                for alt in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
                    if Path(alt).is_file():
                        chromium = Path(alt)
                        break
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")

            self.krok1()
            browser = pw.chromium.launch(
                executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp)
            )
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
                odp = page.goto(f"http://127.0.0.1:{self.port}{self.baza}/start/2")
                self.assertEqual(odp.status, 200)
                self.assertEqual(page.locator(".cv-rail").count(), 0)
                self.assertEqual(page.locator(".stepper-item").count(), 7)

                # Najechanie na tytuł pytania pokazuje dymek podpowiedzi
                tip = page.locator("#floatingTooltip")
                page.locator(".step-title").hover()
                playwright.expect(tip).to_have_class(re.compile(r"\bvisible\b"))
                playwright.expect(tip).to_contain_text(strona_start.OPISY[2])

                # Krok 3: najechanie na kafelek dostawcy AI pokazuje opis w tooltipie
                odp3 = page.goto(f"http://127.0.0.1:{self.port}{self.baza}/start/3")
                self.assertEqual(odp3.status, 200)
                page.locator(".ust-tile-model").first.hover()
                playwright.expect(tip).to_have_class(re.compile(r"\bvisible\b"))
                playwright.expect(tip).to_contain_text(DOSTAWCY_OPIS[0][2])

                # Brak poziomego przewijania na 1280px i 390px
                for szer in (1280, 390):
                    page.set_viewport_size({"width": szer, "height": 844})
                    przewijanie = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                    self.assertFalse(przewijanie, f"poziome przewijanie na szerokości {szer}px")

                # Stopka przylega do treści na krótkich i długich krokach.
                page.set_viewport_size({"width": 1440, "height": 900})
                for sciezka in ("start", *(f"start/{n}" for n in range(1, 8))):
                    odp_k = page.goto(f"http://127.0.0.1:{self.port}{self.baza}/{sciezka}")
                    self.assertEqual(odp_k.status, 200, sciezka)
                    odstep = page.locator(".wizard-footer-anchor").evaluate("""anchor => {
                        window.scrollTo(0, document.body.scrollHeight);
                        return anchor.firstElementChild.getBoundingClientRect().top
                            - anchor.previousElementSibling.getBoundingClientRect().bottom;
                    }""")
                    self.assertAlmostEqual(odstep, 13, delta=0.5, msg=sciezka)

                page.goto(f"http://127.0.0.1:{self.port}{self.baza}/start/2")
                mockup = browser.new_page(viewport={"width": 1440, "height": 900})
                mockup.route("https://**/*", lambda route: route.abort())
                mockup.goto((Path(__file__).resolve().parents[2] / "docs/wyglad-2026-12/kreator.html").as_uri())
                mockup.evaluate("goToStep(2)")
                for selector in (
                    ".brand-mark", ".stepper-save-note", ".stepper-item.is-done .stepper-circle",
                    ".step-icon-badge", ".footer-left", ".footer-right",
                ):
                    with self.subTest(ikona=selector):
                        dane_svg = """svg => [
                            svg.getBoundingClientRect().width, svg.getBoundingClientRect().height,
                            getComputedStyle(svg).strokeWidth, Array.from(svg.children, child => child.outerHTML),
                        ]"""
                        widok = page.locator(f"{selector} svg").first
                        wzor = mockup.locator(f"{selector} svg").first
                        self.assertEqual(widok.evaluate(dane_svg), wzor.evaluate(dane_svg))
                for n in range(1, 8):
                    page.goto(f"http://127.0.0.1:{self.port}{self.baza}/start/{n}")
                    mockup.evaluate("goToStep", n)
                    with self.subTest(naglowek=n):
                        self.assertEqual(
                            page.locator(".step-icon-badge svg").evaluate(dane_svg),
                            mockup.locator(".step-icon-badge svg").evaluate(dane_svg),
                        )
                    if n == 3:
                        with self.subTest(krok3_check=True):
                            self.assertEqual(
                                page.locator(".ust-tile-check svg").first.evaluate(dane_svg),
                                mockup.locator(".choice-check svg").first.evaluate(dane_svg),
                            )
                    if n == 7:
                        with self.subTest(krok7_callout=True):
                            self.assertEqual(
                                page.locator(".callout-box.amber svg").first.evaluate(dane_svg),
                                mockup.locator(".callout-box.amber svg").first.evaluate(dane_svg),
                            )
                        with self.subTest(krok7_play=True):
                            self.assertEqual(
                                page.locator(".kr-btn-proba svg").first.evaluate(dane_svg),
                                mockup.locator(".step-stage .btn-primary svg").first.evaluate(dane_svg),
                            )
                mockup.close()

                # /start/2 przy 1440x900: okno rozmowy w karcie, stopka i linie paska jak w makiecie kreatora
                odp2 = page.goto(f"http://127.0.0.1:{self.port}{self.baza}/start/2")
                self.assertEqual(odp2.status, 200)
                wymiary = page.evaluate("""() => {
                    const stopka = document.querySelector('.wizard-footer');
                    const canvas = document.querySelector('.onboarding-canvas');
                    const dalej = document.querySelector('.kr-btn-dalej');
                    const rStop = stopka.getBoundingClientRect();
                    const rCanv = canvas.getBoundingClientRect();
                    const rDalej = dalej.getBoundingClientRect();
                    const linia1 = getComputedStyle(document.querySelectorAll('.stepper-item')[0], '::after').backgroundColor;
                    const linia2 = getComputedStyle(document.querySelectorAll('.stepper-item')[1], '::after').backgroundColor;
                    const doneSvg = Boolean(document.querySelector('.stepper-item.is-done .stepper-circle svg'));
                    return {
                        odstepDolu: Math.round(rCanv.bottom - rStop.bottom),
                        stopkaH: Math.round(rStop.height),
                        dalejW: Math.round(rDalej.width),
                        dalejH: Math.round(rDalej.height),
                        linia1,
                        linia2,
                        doneSvg,
                    };
                }""")
                self.assertGreaterEqual(wymiary["stopkaH"], 59, f"wysokość stopki: {wymiary}")
                self.assertGreaterEqual(wymiary["dalejW"], 88, f"szerokość przycisku Dalej: {wymiary}")
                self.assertGreaterEqual(wymiary["dalejH"], 36, f"wysokość przycisku Dalej: {wymiary}")
                self.assertEqual(wymiary["linia1"], "rgb(0, 143, 84)")
                self.assertEqual(wymiary["linia2"], "rgb(220, 227, 236)")
                self.assertTrue(wymiary["doneSvg"], f"brak ikony SVG w ukończonym kroku: {wymiary}")

                # Wyższe okno pozostawia dodatkową przestrzeń pod stopką.
                page.set_viewport_size({"width": 1440, "height": 1080})
                odstep_dolu_1080 = page.evaluate("""() => {
                    const canvas = document.querySelector('.onboarding-canvas').getBoundingClientRect();
                    const stopka = document.querySelector('.wizard-footer').getBoundingClientRect();
                    return Math.round(canvas.bottom - stopka.bottom);
                }""")
                self.assertGreaterEqual(odstep_dolu_1080, 30)
                self.assertGreater(odstep_dolu_1080, wymiary["odstepDolu"])
            finally:
                browser.close()


class TestPoprawki1Do1MakietaKreator(Podstawa):
    """Testy 1:1 dla wszystkich 15 pozycji z roznice.md (cv-match-108)."""

    def test_naglowek_pasek_krokow_i_stopka_zgodne_z_makieta(self):
        self.krok1()
        from automat import start_stan as ss

        # Kroki 1, 4 i 5 ukończone; krok 2 („Czego szukasz”, 4. w pasku) aktywny; krok 3 nieukończony
        ss.oznacz(self.kon, 4)
        ss.oznacz(self.kon, 5)
        kod, html, _ = self.get("start/2")
        self.assertEqual(kod, 200)

        # Pkt 1–3: marka cv-match, plakietka autozapisu z zieloną kropką i godziną, przycisk Pomiń konfigurację
        self.assertIn('<span class="brand-name">cv-match</span>', html)
        self.assertNotIn('<span class="brand-name">CV Match</span>', html)
        pill = re.search(r'<div[^>]*id="headerAutosavePill"[^>]*>(.*?)</div>', html, re.S)
        self.assertIsNotNone(pill, "brak #headerAutosavePill w nagłówku")
        self.assertIn("status-dot-sm", pill.group(1))
        self.assertRegex(pill.group(1), r"Zapisano automatycznie\s*·\s*<strong[^>]*>\d{2}:\d{2}</strong>")
        self.assertIn('>Pomiń konfigurację</a>', html)

        # Pkt 4: tylko kroki ukończone (1, 4, 5 — w pasku pozycje 1, 5 i 3) mają .is-done (zielone ::after)
        ol = re.search(r'<ol\b[^>]*aria-label="Kroki kreatora"[^>]*>(.*?)</ol>', html, re.S)
        self.assertIsNotNone(ol)
        pozycje = re.findall(r'<li class="([^"]+)"', ol.group(1))
        self.assertEqual(len(pozycje), 7)
        for idx, klasy in enumerate(pozycje, 1):
            ma_done = "is-done" in klasy.split()
            self.assertEqual(ma_done, idx in (1, 3, 5), f"pozycja {idx}: {klasy}")
        self.assertIn(".stepper-item.is-done:not(:last-child)::after", html)

        # Pkt 5: ikona lupy (search) w nagłówku kroku 2 zamiast teczki (briefcase)
        from automat.ikony import SCIEZKI

        badge = re.search(r'<div class="step-icon-badge"[^>]*>(.*?)</div>', html, re.S)
        self.assertIsNotNone(badge)
        self.assertIn(SCIEZKI["wizard-search"], badge.group(1))
        self.assertNotIn(SCIEZKI["briefcase"], badge.group(1))

        # Pkt 15: środek stopki ma pełny napis z pozycją kroku w pasku
        self.assertIn("Krok 4 z 7 · automatyczny zapis", html)


if __name__ == "__main__":
    unittest.main()
