"""Testy nowego wyglądu ekranu `/oferty` (makieta `docs/wyglad-2026-12/oferty.html`, zadanie cv-match-88):
- adres `/oferty` odpowiada 200 i zawiera zakładki stanów z licznikami i ikonami, wyszukiwarkę,
  filtry oceny, daty, źródła i oceny automatu, 7-kolumnową tabelę z makiety (mini-karta oceny `.score-card`,
  stanowisko z firmą i źródłem, miejsce i tryb, stawka, wskaźnik stanu `.status-indicator`, data, akcje w wierszu),
  oraz stopkę ze stronicowaniem;
- na ekranie nie ma podpisów pod opcjami — opisy siedzą w `data-tooltip`;
- brak ciemnego paska „Podgląd stanów” z makiety i brak zasobów z sieci.
"""

from __future__ import annotations

import datetime
import os
import re
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_oferty_ekran import Baza, wiersz_oferty, wiersze
from test_panel_oferty_dzis import warszawa
from test_panel_strony import TOKEN

from automat import stan as st
from automat import teczka
from automat.magazyn_sqlite import MagazynSqlite


class TestNowyWygladOferty(Baza):
    def setUp(self):
        self.uruchom()
        dzis = warszawa()
        d0 = dzis.isoformat()
        d5 = (dzis - datetime.timedelta(days=5)).isoformat()
        d20 = (dzis - datetime.timedelta(days=20)).isoformat()

        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": 990,
                    "tytul": "Lead Product Designer",
                    "firma": "Novapay",
                    "zrodlo": "czujka:rocketjobs",
                    "pobrano": f"{d0}T12:00:00Z",
                    "url": "https://rocketjobs.example.test/990",
                    "lokalizacja": "Polska",
                    "work_mode": "Zdalnie",
                    "salary": "22000–27000 PLN (netto · B2B)",
                    "triaz": "KANDYDAT",
                    "ocena": "94% (mediana z 3, wstępna)",
                },
                {
                    "id": 991,
                    "tytul": "Senior UX Designer",
                    "firma": "Flowmatic",
                    "zrodlo": "czujka:justjoin",
                    "pobrano": f"{d5}T10:00:00Z",
                    "url": "https://justjoin.example.test/991",
                    "lokalizacja": "Wrocław",
                    "work_mode": "Hybrydowo",
                    "salary": "18 000 PLN",
                    "triaz": "DO_POTWIERDZENIA_TRYB",
                    "powod_odsiewu": "Brak jasnej informacji o trybie zdalnym",
                    "ocena": "78% (mediana z 3, wstępna)",
                },
                {
                    "id": 992,
                    "tytul": "Staff AI Architect",
                    "firma": "Palmira",
                    "zrodlo": "czujka:pracuj",
                    "pobrano": f"{d20}T09:00:00Z",
                    "url": "https://pracuj.example.test/992",
                    "lokalizacja": "Warszawa",
                    "work_mode": "Zdalnie",
                    "salary": "26 000 PLN",
                    "triaz": "KANDYDAT",
                    "ocena": "88% (mediana z 3, wstępna)",
                },
                {
                    "id": 993,
                    "tytul": "Junior Office Coordinator",
                    "firma": "BiuroPlus",
                    "zrodlo": "czujka:linkedin",
                    "pobrano": f"{d0}T08:00:00Z",
                    "url": "https://linkedin.example.test/993",
                    "lokalizacja": "Kraków",
                    "work_mode": "Stacjonarnie",
                    "salary": "",
                    "triaz": "ODRZUC",
                    "powod_odsiewu": "Praca wyłącznie stacjonarna",
                    "ocena": "42% (mediana z 3, wstępna)",
                },
            ],
            zachowaj_id=True,
        )
        m.zamknij()

        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            o_cv = {"tab": 625, "id": 992, "tytul": "Staff AI Architect", "firma": "Palmira", "url": ""}
            for krok in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
                s.przejdz(625, 992, krok, "test", "krok", o_cv)

            o_pyt = {"tab": 625, "id": 991, "tytul": "Senior UX Designer", "firma": "Flowmatic", "url": ""}
            for krok in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA):
                s.przejdz(625, 991, krok, "test", "Wymaga potwierdzenia trybu pracy", o_pyt)
            kat = teczka.zaloz(self.kat / "wyniki", o_pyt, "test", dzis)
            pyt = teczka.Pytania(kat)
            pyt.dodaj("cv", "Czy akceptujesz tryb hybrydowy?", "ogłoszenie", "blokuje")
            pyt.zapisz("Flowmatic")
        finally:
            s.zamknij()

    def test_makietowe_filtry_zmieniaja_wyniki_i_zachowuja_rozmiar_strony(self):
        html = self.html("oferty?tryb=Hybrydowo&na_stronie=25")
        self.assertIn("Więcej filtrów", html)
        self.assertIn('id="o-wiecej-filtrow"', html)
        self.assertIn("Werdykt automatu:", html)
        self.assertIn("Tryb pracy:", html)
        self.assertIn("Senior UX Designer", wiersze(html)[0])
        self.assertEqual(len(wiersze(html)), 1)
        self.assertIn("Na stronie:", html)
        self.assertIn("na_stronie=25", html)
        self.assertEqual(len(wiersze(self.html("oferty?na_stronie=25"))), 25)
        self.assertEqual(len(wiersze(self.html("oferty?na_stronie=100"))), 77)
        self.assertEqual(wiersze(self.html("oferty?ocena_od=ponizej-70")), ["Junior Office Coordinator", "Doradczyni klienta"])

    def test_karty_i_akcje_z_makiety(self):
        html = self.html("oferty")
        pasuje = wiersz_oferty(html, "Lead Product Designer")
        self.assertIn("score-card fit", pasuje)
        self.assertIn("Pisz CV", pasuje)
        self.assertIn("22 000 – 27 000 zł", pasuje)
        self.assertRegex(pasuje, r"\d{1,2} [a-ząćęłńóśźż]{3}, \d\d:\d\d")
        pytanie = wiersz_oferty(html, "Senior UX Designer")
        self.assertIn("Do potw.", pytanie)
        self.assertIn(">Pytanie do Ciebie</span>", pytanie)
        self.assertIn("Odpowiedz", pytanie)
        pominieta = wiersz_oferty(html, "Junior Office Coordinator")
        self.assertIn("Pisz mimo to", pominieta)
        self.assertIn("Nie podano", pominieta)
        self.assertIn(">Pominięta</span>", pominieta)
        for tytul, status in (
            ("Senior FP&amp;A Manager – Marketing", "Zatrzymana"),
            ("Specjalistka automatyzacji marketingu", "W trakcie"),
        ):
            self.assertIn(f'<span class="status-text">{status}</span>', wiersz_oferty(html, tytul))
        zatrzymana = wiersz_oferty(html, "Senior FP&amp;A Manager – Marketing")
        self.assertIn(">Odpowiedz</a>", zatrzymana)
        odrzucona = wiersz_oferty(self.html("oferty?zakladka=odrzucona"), "Brand Marketer")
        self.assertIn('<span class="status-text">Odrzucona</span>', odrzucona)

    def test_procent_bez_werdyktu_ma_karte_bez_oceny_z_kreska(self):
        from automat.oferty_tabela import znacznik_oceny

        for procent in (82, 45):
            with self.subTest(procent=procent):
                karta = znacznik_oceny({"ocena": f"{procent}%"}, self.kon)
                self.assertIn('class="score-card unrated" aria-label="Bez oceny"', karta)
                self.assertIn('<span class="score-card-val">—</span>', karta)
                self.assertNotIn(f"{procent}%", karta)

    def test_pisz_mimo_to_cofa_odrzucenie_i_zleca_cv(self):
        from unittest.mock import patch
        from automat import serwer_strony, strona

        oferta = wiersz_oferty(self.html("oferty?zakladka=odrzucona"), "Brand Marketer")
        self.assertIn("Pisz mimo to", oferta)
        self.assertIn('name="akcja" value="pisz_po_odrzuceniu"', oferta)
        pola = {"akcja": "pisz_po_odrzuceniu", "tab": "625", "wiersz": "904", "znacznik": strona.znacznik(TOKEN)}
        magazyn = MagazynSqlite(self.kon)
        stan = st.Stan(self.kon["sciezki.stan_db"])
        try:
            with patch("automat.potok_w_tle.uruchom") as uruchom:
                self.assertEqual(serwer_strony.obsluz_klik(self.kon, magazyn, stan, pola)[0], 303)
                self.assertEqual(serwer_strony.obsluz_klik(self.kon, magazyn, stan, pola)[0], 409)
            self.assertEqual(stan.stan_wiersza(625, 904), st.WYBRANA)
            self.assertEqual(magazyn.status(625, 904), "")
            uruchom.assert_called_once_with(self.kon, 625, 904)
        finally:
            magazyn.zamknij()
            stan.zamknij()

    def test_oferty_200_ma_wszystkie_elementy_z_makiety_bez_paska_podgladu(self):
        kod, _, dane = self.get("oferty")
        self.assertEqual(kod, 200)
        html = dane.decode("utf-8")

        # Brak paska „Podgląd stanów” z makiety
        self.assertNotIn("Podgląd stanów", html)
        self.assertNotIn("proto-bar", html)

        # Nagłówek ekranu z metadanymi katalogu w górnym pasku (.cv-topbar, bez ikony teczki)
        head = re.search(r'<div[^>]*id="cv-oferty-head"[^>]*>(.*?)</div>', html, re.S)
        self.assertIsNotNone(head, "brak nagłówka #cv-oferty-head")
        self.assertIn("<h1", head.group(1))
        self.assertIn("Oferty", head.group(1))
        self.assertIn("cv-oferty-meta", head.group(1))
        self.assertNotIn("<svg", head.group(1))

        # 1. Zakładki stanów z ikonami i licznikami
        nav = re.search(r'<nav\b[^>]*id="cv-oferty-tabs"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav, "brak paska zakładek #cv-oferty-tabs")
        zakladki = re.findall(r'<a\b[^>]*class="[^"]*status-tab[^"]*"[^>]*>.*?</a>', nav.group(1), re.S)
        self.assertEqual(len(zakladki), 8)
        nazwy = ("Wszystkie", "Do decyzji", "Pytania i blokady", "CV gotowe", "W trakcie", "Wysłane", "Pominięte", "Odrzucone")
        for a, nazwa in zip(zakladki, nazwy, strict=True):
            self.assertIn(nazwa, a)
            self.assertIn("tab-icon", a)
            self.assertIn("tab-count", a)
            self.assertIn("data-tooltip=", a)

        # 2. Karta wyszukiwania i filtrów (ocena, data, źródło, ocena automatu; bez <select>)
        filtry = re.search(r'<section\b[^>]*id="cv-oferty-filters"[^>]*>(.*?)</section>', html, re.S)
        self.assertIsNotNone(filtry, "brak karty filtrów #cv-oferty-filters")
        f_html = filtry.group(1)
        self.assertNotIn("<select", f_html)
        self.assertNotIn('type="date"', f_html)
        self.assertIn('role="search"', f_html)
        self.assertIn('id="o-szukaj"', f_html)
        self.assertIn('aria-label="Ocena od"', f_html)
        self.assertIn('aria-label="Kiedy znaleziona"', f_html)
        self.assertIn('aria-label="Źródło"', f_html)
        self.assertIn('aria-label="Werdykt automatu"', f_html)
        self.assertIn("seg-group", f_html)
        self.assertIn("seg-btn", f_html)
        self.assertIn("facet-chip", f_html)
        self.assertIn("portal-dot", f_html)

        # 3. Tabela z 7 kolumnami z makiety
        tabela = re.search(r'<table\b[^>]*class="[^"]*offers-table[^"]*"[^>]*>(.*?)</table>', html, re.S)
        self.assertIsNotNone(tabela, "brak tabeli .offers-table")
        glowa = re.search(r"<thead>(.*?)</thead>", tabela.group(1), re.S)
        self.assertIsNotNone(glowa)
        ths = re.findall(r"<th\b[^>]*>(.*?)</th>", glowa.group(1), re.S)
        self.assertEqual(len(ths), 7, f"tabela powinna mieć 7 kolumn z makiety, ma {len(ths)}")
        naglowki_tekst = [" ".join(re.sub(r"<[^>]+>", " ", th).split()) for th in ths]
        self.assertEqual(sum('d="M8 9l4-4 4 4"' in th for th in ths), 5)
        self.assertEqual(naglowki_tekst[0], "Ocena")
        self.assertEqual(naglowki_tekst[1], "Stanowisko i firma")
        self.assertEqual(naglowki_tekst[2], "Miejsce i tryb")
        self.assertEqual(naglowki_tekst[3], "Stawka")
        self.assertEqual(naglowki_tekst[4], "Stan")
        self.assertTrue(naglowki_tekst[5].startswith("Znaleziona"))
        self.assertEqual(naglowki_tekst[6], "Akcje")

        # 4. Wiersze: mini-karta oceny (.score-card), stanowisko + firma + źródło + numer, tryb, stawka, stan, akcje
        w_fit = wiersz_oferty(html, "Lead Product Designer")
        self.assertIn("score-card fit", w_fit)
        self.assertIn("94%", w_fit)
        self.assertIn("Pasuje", w_fit)
        self.assertIn("score-card-bar-fill", w_fit)
        self.assertIn("Novapay", w_fit)
        self.assertIn("RocketJobs", w_fit)
        self.assertIn('<span class="offer-id-tag">#990</span>', w_fit)
        self.assertNotIn("#625/990", w_fit)
        self.assertIn("mode-cell", w_fit)
        self.assertIn("salary-main", w_fit)
        self.assertIn("22 000 – 27 000 zł", w_fit)
        self.assertIn('<div class="salary-sub">netto · B2B</div>', w_fit)
        self.assertIn("status-indicator blue", w_fit)
        self.assertIn("Do decyzji", w_fit)
        self.assertIn("actions-cell", w_fit)
        self.assertIn("row-action-btn", w_fit)
        self.assertIn('aria-label="Pisz CV"', w_fit)
        self.assertIn('aria-label="Zapytaj agenta"', w_fit)
        for etykieta in ("Pisz CV", "Zapytaj agenta"):
            przycisk = re.search(rf'<button\b[^>]*aria-label="{etykieta}"[^>]*>', w_fit)
            self.assertIsNotNone(przycisk)
            self.assertIn(' data-tooltip="', przycisk.group())
            self.assertNotIn(' title="', przycisk.group())

        # Wiersz z CV gotowym: zielony status-indicator + prostokątny przycisk akcji do teczki
        w_cv = wiersz_oferty(html, "Staff AI Architect")
        self.assertIn("status-indicator green", w_cv)
        self.assertIn("CV gotowe", w_cv)
        self.assertIn("row-action-btn primary", w_cv)
        self.assertNotIn("Zobacz CV i list", w_cv)

        # Wiersz z pytaniami: bursztynowy status-indicator + przycisk Odpowiedz + powód w tooltipie
        w_pyt = wiersz_oferty(html, "Senior UX Designer")
        self.assertIn("status-indicator amber", w_pyt)
        self.assertIn("row-action-btn attention", w_pyt)
        self.assertIn("data-tooltip=", w_pyt)

        # Wiersz pominiętej oferty: szary status-indicator + powód w tooltipie + Napisz CV
        w_pom = wiersz_oferty(html, "Junior Office Coordinator")
        self.assertIn("score-card mismatch", w_pom)
        self.assertIn("status-indicator gray", w_pom)
        self.assertIn("Praca wyłącznie stacjonarna", w_pom)
        self.assertIn("data-tooltip=", w_pom)

        # 5. Stopka z licznikiem i stronicowaniem, po zamknięciu tabeli.
        stopka = html[tabela.end():]
        self.assertIn('class="table-footer cv-table-foot"', stopka)
        self.assertIn('<strong>1–50</strong> z <strong>77</strong> ofert', stopka)
        self.assertIn('aria-label="Stronicowanie katalogu"', stopka)
        self.assertIn('<a class="page-btn" href="oferty?strona=2">Następna ›</a>', stopka)

    def test_brak_podpisow_pod_opcjami_opisy_siedza_w_data_tooltip(self):
        for adres in ("oferty", "oferty?q=Novapay&ocena_od=80&zakladka=decyzja"):
            with self.subTest(adres=adres):
                html = self.html(adres)
                main_m = re.search(r'<main\b[^>]*id="cv-main"[^>]*>(.*?)</main>', html, re.S)
                self.assertIsNotNone(main_m)
                main_html = main_m.group(1)

                # Brak podpisów pod opcjami i pod nagłówkiem
                self.assertNotIn("<small", main_html)
                self.assertNotIn("form-hint", main_html)
                self.assertNotIn("form-text", main_html)
                self.assertNotIn("r-sec-sub", main_html)
                self.assertNotIn("cv-ocena-slowo", main_html)
                # Brak zduplikowanego nagłówka wewnątrz <main>; nagłówek jest w .cv-topbar bez podtytułu
                self.assertNotIn('id="cv-oferty-head"', main_html)
                head = re.search(r'<div[^>]*id="cv-oferty-head"[^>]*>(.*?)</div>', html, re.S)
                self.assertIsNotNone(head)
                self.assertNotRegex(head.group(1), r"<p[\s>]")
                self.assertNotIn("text-secondary mt-1", head.group(1))

                # Wszystkie zakładki mają opis w data-tooltip
                nav = re.search(r'<nav\b[^>]*id="cv-oferty-tabs"[^>]*>(.*?)</nav>', main_html, re.S)
                self.assertIsNotNone(nav)
                zakladki = re.findall(r'<a\b[^>]*class="[^"]*status-tab[^"]*"[^>]*>', nav.group(1))
                self.assertEqual(len(zakladki), 8)
                for tag in zakladki:
                    self.assertRegex(tag, r'data-tooltip="[^"]{8,}"', tag)

                # Etykiety filtrów i opcje oceny automatu mają opisy w data-tooltip
                filtry = re.search(r'<section\b[^>]*id="cv-oferty-filters"[^>]*>(.*?)</section>', main_html, re.S)
                self.assertIsNotNone(filtry)
                tips_f = re.findall(r'data-tooltip="([^"]+)"', filtry.group(1))
                self.assertGreaterEqual(len(tips_f), 8, f"za mało podpowiedzi data-tooltip w filtrach: {tips_f}")

                # Karta oceny i wskaźnik stanu w tabeli niosą opis w data-tooltip
                tabela = re.search(r'<table\b[^>]*class="[^"]*offers-table[^"]*"[^>]*>(.*?)</table>', main_html, re.S)
                self.assertIsNotNone(tabela)
                self.assertRegex(tabela.group(1), r'class="score-card [^"]*"[^>]*data-tooltip="[^"]+"')
                self.assertRegex(tabela.group(1), r'class="status-indicator [^"]*"[^>]*data-tooltip="[^"]+"')

    def test_pasek_aktywnych_filtrow_pojawia_sie_tylko_gdy_sa_filtry(self):
        czysty = self.html("oferty")
        self.assertNotIn('class="active-filters-bar"', czysty)

        z_filtrem = self.html("oferty?q=Novapay&ocena_od=80")
        self.assertIn('class="active-filters-bar"', z_filtrem)
        self.assertIn("active-chip", z_filtrem)
        self.assertIn("Wyczyść", z_filtrem)

    def test_przegladarka_dymek_tooltip_i_brak_przewijania_poziomego(self):
        import pytest

        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                odp = page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/oferty")
                self.assertEqual(odp.status, 200)

                # Brak przewijania poziomego na ekranie desktop
                szer, okno = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                self.assertLessEqual(szer, okno)

                page.set_viewport_size({"width": 1440, "height": 900})
                self.assertGreaterEqual(page.locator(".cv-topbar").bounding_box()["height"], 68)
                self.assertEqual(
                    page.locator("#cv-oferty-head h1").evaluate("(el) => getComputedStyle(el).fontWeight"),
                    "800",
                )
                self.assertEqual(
                    page.locator(".score-card.fit .score-card-val").first.evaluate(
                        "(el) => getComputedStyle(el).fontWeight"
                    ),
                    "800",
                )
                self.assertEqual(
                    page.locator(".score-card.fit .score-card-icon svg").first.get_attribute("stroke-width"),
                    "2.8",
                )
                pom_stan = page.locator(".status-indicator.has-reason").first
                self.assertEqual(
                    pom_stan.evaluate("(el) => getComputedStyle(el).borderBottomStyle"),
                    "dashed",
                )
                self.assertEqual(
                    pom_stan.locator(".status-text").evaluate("(el) => getComputedStyle(el).textDecorationLine"),
                    "none",
                )
                wiersz = page.locator("tr.wiersz-oferty").filter(has_text="Staff AI Architect")
                miejsce = wiersz.locator(".mode-text")
                playwright.expect(miejsce).to_have_text("Zdalnie · Warszawa")
                self.assertTrue(miejsce.evaluate("(el) => el.scrollWidth <= el.clientWidth"))
                przycisk = wiersz.locator(".btn-assistant-icon")
                ramka = przycisk.bounding_box()
                self.assertEqual((ramka["width"], ramka["height"]), (34, 34))
                self.assertLessEqual(ramka["x"] + ramka["width"], 1440)
                self.assertLessEqual(
                    page.locator(".offers-table").bounding_box()["width"],
                    page.locator(".table-scroll").bounding_box()["width"],
                )
                self.assertEqual(przycisk.locator('path[d^="M21 11.5a8.38"]').count(), 1)

                zrodla = page.locator("#o-wiecej-zrodel")
                playwright.expect(zrodla).to_be_hidden()
                page.get_by_role("button", name="+ 1 innych").click()
                playwright.expect(zrodla).to_be_visible()
                page.get_by_role("button", name="Zwiń pozostałe").click()
                playwright.expect(zrodla).to_be_hidden()

                dodatkowe = page.locator("#o-wiecej-filtrow")
                playwright.expect(dodatkowe).to_be_hidden()
                page.get_by_role("button", name="Więcej filtrów").click()
                playwright.expect(dodatkowe).to_be_visible()
                page.get_by_role("link", name="Hybrydowo", exact=True).click()
                playwright.expect(page.locator("tr.wiersz-oferty")).to_have_count(1)
                playwright.expect(dodatkowe).to_be_visible()

                page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/oferty")
                page.keyboard.press("/")
                szukaj = page.locator("#o-szukaj")
                playwright.expect(szukaj).to_be_focused()
                szukaj.fill("Novapay")
                playwright.expect(page.locator("tr.wiersz-oferty")).to_have_count(1)
                playwright.expect(szukaj).to_be_focused()
                playwright.expect(page.locator("tr.wiersz-oferty a.tytul")).to_have_text("Lead Product Designer")

                tip = page.locator("#floatingTooltip")
                for selektor in ("#cv-oferty-tabs .status-tab", ".score-card"):
                    cel = page.locator(selektor).first
                    opis = cel.get_attribute("data-tooltip")
                    self.assertTrue(opis)
                    cel.hover()
                    playwright.expect(tip).to_be_visible()
                    playwright.expect(tip).to_have_text(opis)

                page.set_viewport_size({"width": 390, "height": 844})
                pasek = page.locator(".cv-topbar")
                skan = pasek.locator(".cv-oferty-skan > span:last-child")
                self.assertLessEqual(pasek.bounding_box()["height"], 65)
                self.assertTrue(skan.evaluate("(el) => el.scrollWidth <= el.clientWidth"))
                playwright.expect(pasek.get_by_role("button", name="Asystent")).to_be_visible()
            finally:
                browser.close()


class TestOfertyRunda2Jednostkowe(unittest.TestCase):
    def test_pozycja_3_5_6_7_8_11_style_i_ikona_oceny(self):
        from automat import oferty_ekran, oferty_tabela

        css = oferty_ekran.OFERTY_CSS
        # 3: górny pasek min-height: 68px i waga 800
        self.assertRegex(css, r"\.cv-topbar:has\(#cv-oferty-head\)\s*\{[^}]*min-height:\s*68px")
        # 5: znacznik ✓ w wariancie fit ma stroke-width="2.8"
        karta_fit = oferty_tabela.znacznik_oceny({"triaz": "KANDYDAT", "ocena": "96%"}, None)
        self.assertIn('stroke-width="2.8"', karta_fit)
        # 6: ikona (i) płynie w linii za końcem tytułu i nie spada samotnie do nowego wiersza
        self.assertRegex(css, r"\.role-title-row\s*\{[^}]*display:\s*block")
        self.assertRegex(css, r"\.reason-cue-glue\s*\{[^}]*white-space:\s*nowrap")
        self.assertRegex(css, r"\.reason-cue\s*\{[^}]*display:\s*inline-flex")
        # 7: nazwa firmy bez sztucznego contain i bez ucinania wielokropkiem
        self.assertNotIn("contain: inline-size", css)
        self.assertNotRegex(css, r"\.company-name\s*\{[^}]*text-overflow:\s*ellipsis")
        # 8: stały układ kolumn tabeli na desktopie
        self.assertRegex(css, r"table\.offers-table\s*\{[^}]*table-layout:\s*fixed")
        # 11: przerywane podkreślenie pod całym .status-indicator.has-reason, nie na .status-text
        self.assertRegex(
            css,
            r"\.status-indicator\.has-reason\s*\{[^}]*border-bottom:\s*1px dashed currentColor",
        )
        self.assertNotIn("text-decoration: underline dashed", css)

    def test_pozycja_9_tryb_pracy_ikona_i_lokalizacja_bez_ucinania(self):
        from automat.oferty_komorki import komorka_trybu
        from automat.oferty_tryb import tryby_oferty

        # Portale stricte zdalne bez work_mode dostają pogrubione Zdalnie i ikonę globusa, bez dopisku +6
        for portal, lok, ocz in (
            ("remoterocketship", "United States, Canada, United Kingdom, Germany, France, Netherlands, Spain", "United States"),
            ("weworkremotely", "Anywhere in the World", "Anywhere in the World"),
            ("workingnomads", "Europe", "Europe"),
            ("euremotejobs", "Europe, Hungary, Ireland, Poland, Portugal, United Kingdom", "Europe"),
        ):
            with self.subTest(portal=portal):
                o = {"portal": portal, "work_mode": "", "lokalizacja": lok}
                self.assertEqual(tryby_oferty(o), ("Zdalnie",))
                html = komorka_trybu(o)
                self.assertIn('<strong class="mode-strong">Zdalnie</strong>', html)
                self.assertIn(f"</strong> · {ocz}</span>", html)
                self.assertNotIn("+", html)
                self.assertIn('stroke-width="2"', html)

        # Wiele trybów w work_mode: jeden główny pogrubiony tryb w tabeli, wszystkie dostępne dla filtrów
        o_wiele = {
            "portal": "pracuj",
            "work_mode": "Praca stacjonarna, Praca zdalna, Praca hybrydowa",
            "lokalizacja": "Warszawa, Wola",
        }
        self.assertEqual(tryby_oferty(o_wiele), ("Zdalnie", "Hybrydowo", "Stacjonarnie"))
        html_wiele = komorka_trybu(o_wiele)
        self.assertIn('<span class="mode-text"><strong class="mode-strong">Zdalnie</strong> · Warszawa</span>', html_wiele)
        self.assertIn('data-tooltip="Zdalnie / Hybrydowo / Stacjonarnie · Warszawa, Wola"', html_wiele)

        # Hybrydowo i usunięcie nadmiarowego (remote) / Remote
        html_hyb = komorka_trybu({"portal": "pracuj", "work_mode": "Praca hybrydowa", "lokalizacja": "Kraków"})
        self.assertIn('<strong class="mode-strong">Hybrydowo</strong> · Kraków', html_hyb)
        html_jj = komorka_trybu({"portal": "justjoin", "work_mode": "", "lokalizacja": "Poland (remote)"})
        self.assertIn('<strong class="mode-strong">Zdalnie</strong> · Poland</span>', html_jj)
        self.assertNotIn("(remote)</span>", html_jj)
        html_n8n = komorka_trybu({"portal": "n8n_zlecenia", "work_mode": "", "lokalizacja": "Remote"})
        self.assertIn('<strong class="mode-strong">Zdalnie</strong></span>', html_n8n)
        self.assertNotIn("· Remote", html_n8n)

        # Brak trybu w danych (LinkedIn): bez atrapy trybu, bez +2
        html_li = komorka_trybu({"portal": "linkedin", "work_mode": "", "lokalizacja": "Katowice, Śląskie, Poland"})
        self.assertNotIn("mode-strong", html_li)
        self.assertIn('<span class="mode-text">Katowice</span>', html_li)
        self.assertNotIn("+2", html_li)

    def test_pozycja_10_jednolite_polskie_jednostki_stawki_bez_atrapy_netto_brutto(self):
        from automat.oferty_komorki import komorka_stawki

        przypadki = (
            ("50000-65000 EUR/annual", "50 000 – 65 000 EUR", "rocznie"),
            ("120-160 PLN/hour", "120 – 160 zł", "/godz."),
            ("€13-€16 per hour", "13 – 16 EUR", "/godz."),
            ("$96 per hour", "96 USD", "/godz."),
            ("€82k-€150k per year", "82 000 – 150 000 EUR", "rocznie"),
            ("£12-£14 per hour", "12 – 14 GBP", "/godz."),
            ("20160-26880 PLN/month (b2b)", "20 160 – 26 880 zł", "B2B · /mies."),
            ("15000-22000 PLN/month (permanent)", "15 000 – 22 000 zł", "UoP · /mies."),
            ("22000–27000 PLN (netto · B2B)", "22 000 – 27 000 zł", "netto · B2B"),
            ("2 000–8 000 zł netto (+ VAT) / mies.", "2 000 – 8 000 zł", "netto · /mies."),
            ("35–40 zł brutto / godz.", "35 – 40 zł", "brutto · /godz."),
            ("327660 PLN gross per year", "327 660 zł", "brutto · rocznie"),
            ("1600 PLN netto/dzień", "1 600 zł", "netto · /dzień"),
            ("53–80 zł / godz. (zal. od umowy)", "53 – 80 zł", "/godz."),
            ("od 15.000 do 18.000 PLN brutto", "15 000 – 18 000 zł", "brutto"),
            ("2250€ - 3370 € (gross)", "2 250 – 3 370 EUR", "brutto"),
            ("240,000.00 PLN - 300,000.00 PLN", "240 000 – 300 000 zł", ""),
            ("18,141.67 PLN Monthly", "18 141,67 zł", "/mies."),
            ("145,00 PLN/h", "145 zł", "/godz."),
            ("14.000zł - 19.500zł", "14 000 – 19 500 zł", ""),
            ("6,000zł gross monthly", "6 000 zł", "brutto · /mies."),
            ("25 000 - 30 000PLN", "25 000 – 30 000 zł", ""),
            ("2,000USD per year", "2 000 USD", "rocznie"),
            ("176zł net/h", "176 zł", "netto · /godz."),
            ("40PLN/h", "40 zł", "/godz."),
            ("80-100zł", "80 – 100 zł", ""),
            ("380 000,00PLN-522 500,00PLN", "380 000 – 522 500 zł", ""),
        )
        for surowa, kwota, podtytul in przypadki:
            with self.subTest(surowa=surowa):
                html = komorka_stawki(surowa)
                self.assertIn(f">{kwota}</div>", html)
                if podtytul:
                    self.assertIn(f'<div class="salary-sub">{podtytul}</div>', html)
                else:
                    self.assertNotIn("salary-sub", html)
                if not any(s in surowa.casefold() for s in ("netto", "net", "brutto", "gross")):
                    self.assertNotIn("netto", html)
                    self.assertNotIn("brutto", html)


if __name__ == "__main__":
    unittest.main()
