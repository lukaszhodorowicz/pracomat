"""Testy ekranu faktów tematu (E08, E12, E13): lista tematów, rodzaje z kropką i plakietką, poprawianie i usuwanie w miejscu, brak <select>."""

import os
import re
import unittest
from pathlib import Path

import pytest

import pomoc
from test_strona_baza import TOKEN, Podstawa

from automat import baza_czytaj as bc
from automat.strona_widok import Widok


class TestEkranFaktowTematu(Podstawa):
    def test_moje_cv_otwiera_doswiadczenie_z_kartami_i_dodawaniem(self):
        kod, html, _ = self.zadanie("GET", "baza")
        self.assertEqual(kod, 200)
        self.assertRegex(html, r'class="kb-section-btn active" href="baza/fakty/doswiadczenie"')
        self.assertIn('class="role-group-header"', html)
        self.assertIn('class="role-group-meta">Firma Przykładowa', html)
        self.assertNotIn('class="entry-section-pill"', html)
        self.assertEqual(html.count('class="tip-icon"'), 3)
        self.assertRegex(html, r'href="baza/fakty/doswiadczenie\?dodaj=1#dodaj-fakt"[^>]*>\+ Dodaj wpis tutaj</a>')
        _, dodawanie, _ = self.zadanie("GET", "baza/fakty/doswiadczenie?dodaj=1")
        self.assertIn('id="dodaj-fakt" class="cv-fact-form-card">', dodawanie)
        self.assertIn('name="temat" value="doswiadczenie"', dodawanie)

    def test_wszystkie_dzialy_sa_dostepne_osobno_i_maja_plakietki(self):
        for adres in ("baza?dzial=wszystkie", "baza?filtr=numeric"):
            with self.subTest(adres=adres):
                kod, html, _ = self.zadanie("GET", adres)
                self.assertEqual(kod, 200)
                self.assertIn('class="kb-section-btn active" href="baza?dzial=wszystkie"', html)
                self.assertIn('class="entry-section-pill">Doświadczenie</span>', html)

    def test_stronicowanie_przeszukuje_caly_dzial_i_obsluguje_kotwice(self):
        playwright = pytest.importorskip("playwright.sync_api")
        plik = self.dane / "baza-nowa" / "00-rdzen" / "doswiadczenie.md"
        with plik.open("a", encoding="utf-8") as f:
            f.write("\n## Dodatkowe stanowisko\n\n")
            f.writelines(f"- Dodatkowy fakt {i:02}.\n" for i in range(25))
        ostatni = next(x for x in bc.wpisy(self.dane) if x["tresc"] == "Dodatkowy fakt 24.")
        adres = f"http://127.0.0.1:{self.port}/{TOKEN}/baza"

        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(
                executable_path=str(chromium),
                env=pomoc.env_chrome(kat_tmp),
            )
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.route("https://**/*", lambda route: route.abort())
                page.goto(adres)
                for selektor in (".page-scope-tag", ".level-pill", ".kb-section-h2"):
                    opis = page.locator(selektor)
                    opis.focus()
                    playwright.expect(page.locator("#floatingTooltip")).to_have_class(re.compile(r"\bvisible\b"))
                    playwright.expect(opis.locator("svg[width='13'][height='13']")).to_be_visible()
                wiersze = page.locator(".fact-row:visible")
                licznik_dodatkowego = page.locator(
                    ".role-group", has_text="Dodatkowe stanowisko"
                ).locator(".role-group-count")
                playwright.expect(wiersze).to_have_count(10)
                playwright.expect(page.locator("[data-fact-page-number]")).to_contain_text("Strona 1")
                playwright.expect(licznik_dodatkowego).to_have_text("25 wpisów")
                for numer in (2, 3, 4):
                    page.get_by_role("button", name="Następna").click()
                    playwright.expect(page.locator("[data-fact-page-number]")).to_contain_text(f"Strona {numer}")
                    playwright.expect(licznik_dodatkowego).to_have_text("25 wpisów")
                page.get_by_role("button", name="Poprzednia").click()
                playwright.expect(page.locator("[data-fact-page-number]")).to_contain_text("Strona 3")
                playwright.expect(licznik_dodatkowego).to_have_text("25 wpisów")
                page.get_by_role("button", name=re.compile(r"^Z liczbą")).click()
                playwright.expect(wiersze).to_have_count(10)
                playwright.expect(page.locator("[data-fact-page-number]")).to_contain_text("Strona 1")
                playwright.expect(licznik_dodatkowego).to_have_text("25 wpisów")
                page.get_by_role("searchbox").fill("Dodatkowy fakt 24")
                playwright.expect(wiersze).to_have_count(1)
                playwright.expect(wiersze).to_contain_text("Dodatkowy fakt 24.")
                playwright.expect(licznik_dodatkowego).to_have_text("1 wpis")
                playwright.expect(page.locator("[data-fact-pagination]")).to_be_hidden()
                wiersze.get_by_role("link", name="Popraw fakt").click()
                playwright.expect(page.locator(".fact-row.is-editing")).to_be_visible()
                page.get_by_role("link", name="Anuluj").click()
                playwright.expect(page.locator(f"#fakt-{ostatni['skrot']}")).to_be_visible()
            finally:
                browser.close()

    def test_uklad_z_lista_tematow_licznikami_i_aktywnym_tematem(self):
        kod, html, _ = self.zadanie("GET", "baza/fakty/doswiadczenie")
        self.assertEqual(kod, 200)
        self.assertNotIn("<select", html.lower())
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html.lower())
        self.assertNotIn(".md", html)

        # Panel boczny działów bazy z liczbą wpisów i podświetleniem aktywnego działu
        nav = re.search(r'<nav\b[^>]*aria-label="Działy bazy"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav, "brak listy działów bazy po lewej")
        boczna = nav.group(1)
        self.assertIn('<span class="kb-sidebar-title">Działy bazy</span>', boczna)
        self.assertIn('href="baza/fakty/doswiadczenie"', boczna)
        self.assertIn('href="baza/fakty/jezyki"', boczna)
        self.assertIn('href="baza/fakty/granice-zakresu"', boczna)
        self.assertIn('aria-current="page"', boczna)
        self.assertIn('class="kb-section-count"', boczna)
        self.assertIn('href="baza?dzial=wszystkie"', boczna)

        # Aktywny temat ma klasę active oraz liczbę faktów zgodną z bazą
        wpisy_dosw = [
            w for w in bc.wpisy(self.dane) if w["plik"].endswith("/doswiadczenie.md")
        ]
        aktywny = re.search(
            r'<a\b[^>]*href="baza/fakty/doswiadczenie"[^>]*>(.*?)</a>', boczna, re.S
        )
        self.assertIsNotNone(aktywny)
        self.assertIn("active", aktywny.group(0))
        self.assertIn(f">{len(wpisy_dosw)}<", aktywny.group(1))

    def test_fakty_maja_kropke_rodzaju_plakietke_zrodlo_date_i_tekstowe_akcje(self):
        # Dodajemy fakt z datą, żeby sprawdzić format daty po polsku obok źródła
        kod, _, _ = self.post(
            "baza/dodaj",
            temat="swiadome-braki",
            tresc="Zwykły fakt kontrolny.",
            rodzaj="fakt",
        )
        self.assertEqual(kod, 303)

        kod, html, _ = self.zadanie("GET", "baza/fakty/swiadome-braki")
        self.assertEqual(kod, 200)
        self.assertEqual(html.count("⛔"), 0)
        self.assertEqual(html.count("⚠"), 0)
        self.assertNotIn("<select", html.lower())

        # Plakietki rodzaju tylko dla granicy i zakazu; zwykły fakt bez plakietki rodzaju
        self.assertRegex(html, r'<span class="entry-badge boundary"[^>]*>Granica</span>')
        self.assertRegex(html, r'<span class="entry-badge ban"[^>]*>Zakaz</span>')

        # Źródło i data po polsku (np. "Źródło: panel · potwierdzono 1 gru 2026")
        self.assertRegex(html, r"panel</span>.*?·.*?potwierdzono \d{1,2} [a-zź]{3} \d{4}")

        # Przyciski Popraw i Usuń bez ikon dla każdego faktu
        w = next(x for x in bc.wpisy(self.dane) if "Zwykły fakt kontrolny" in x["tresc"])
        wiersz_zwykly = re.search(
            rf'<div class="fact-row" id="fakt-{w["skrot"]}"[^>]*>(.*?)</div>\s*</div>',
            html,
            re.S,
        )
        self.assertIsNotNone(wiersz_zwykly)
        self.assertNotIn("entry-badge", wiersz_zwykly.group(1))
        popraw_link = re.search(
            rf'<a\b[^>]*href="baza/popraw\?skrot={w["skrot"]}[^"]*"[^>]*>(.*?)</a>',
            html,
            re.S,
        )
        usun_link = re.search(
            rf'<a\b[^>]*href="baza/usun\?skrot={w["skrot"]}[^"]*"[^>]*>(.*?)</a>',
            html,
            re.S,
        )
        self.assertIsNotNone(popraw_link, "brak przycisku Popraw przy fakcie")
        self.assertIsNotNone(usun_link, "brak przycisku Usuń przy fakcie")
        self.assertIn("btn-fact-edit", popraw_link.group(0))
        self.assertIn('aria-label="Popraw fakt"', popraw_link.group(0))
        self.assertIn("Popraw", popraw_link.group(1))
        self.assertNotIn("<svg", popraw_link.group(1))
        self.assertIn("btn-fact-delete", usun_link.group(0))
        self.assertIn('aria-label="Usuń fakt"', usun_link.group(0))
        self.assertIn("Usuń", usun_link.group(1))
        self.assertNotIn("<svg", usun_link.group(1))

    def test_poprawianie_otwiera_sie_w_miejscu_faktu_i_zapisuje_zmiane(self):
        w = next(x for x in bc.wpisy(self.dane) if "Raportuje wyniki" in x["tresc"])
        inny = next(x for x in bc.wpisy(self.dane) if "Wysyła newsletter" in x["tresc"])

        kod, html, _ = self.zadanie("GET", f"baza/popraw?skrot={w['skrot']}")
        self.assertEqual(kod, 200)
        self.assertNotIn("<select", html.lower())
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html.lower())

        # Wciąż jesteśmy w ekranie działu z listą działów i pozostałymi faktami obok
        self.assertIn('aria-label="Działy bazy"', html)
        self.assertIn("Wysyła newsletter", html)
        self.assertIn(f'href="baza/popraw?skrot={inny["skrot"]}', html)

        # W miejscu wybranego faktu otwiera się formularz poprawy: textarea, 3 przyciski rodzaju, Anuluj, Zapisz
        form = re.search(
            rf'<div\b[^>]*id="fakt-{w["skrot"]}"[^>]*>\s*<form\b[^>]*action="baza/popraw"[^>]*>(.*?)</form>\s*</div>',
            html,
            re.S,
        )
        self.assertIsNotNone(form, "brak formularza POST baza/popraw w miejscu faktu")
        fhtml = form.group(1)
        self.assertIn(f'name="skrot" value="{w["skrot"]}"', fhtml)
        self.assertIn('name="tresc"', fhtml)
        self.assertIn("Raportuje wyniki w arkuszu", fhtml)
        self.assertEqual(
            re.findall(r'type="radio" name="rodzaj" value="([^"]+)"', fhtml),
            ["fakt", "granica", "zakaz"],
        )
        self.assertIn('value="fakt" checked', fhtml)
        self.assertIn("Zwykły", fhtml)
        self.assertIn("Granica", fhtml)
        self.assertIn("Zakaz", fhtml)
        self.assertIn(f'href="baza/fakty/doswiadczenie#fakt-{w["skrot"]}"', fhtml)
        self.assertIn("Anuluj", fhtml)
        self.assertIn("Zapisz", fhtml)
        self.assertIn('type="submit"', fhtml)

        # Zapis przez POST baza/popraw zmienia treść i rodzaj tak jak dziś
        kod, _, nag = self.post(
            "baza/popraw",
            skrot=w["skrot"],
            tresc="Raportuje wyniki tygodniowo w arkuszu.",
            rodzaj="granica",
        )
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/doswiadczenie"))
        zmieniony = next(
            x for x in bc.wpisy(self.dane) if "tygodniowo w arkuszu" in x["tresc"]
        )
        self.assertEqual((zmieniony["znacznik"], zmieniony["zrodlo"]), (bc.GRANICA, "panel"))

        # Otwarcie edycji faktu typu granica zaznacza przycisk „Granica”, a zakazu — „Zakaz”
        kod, html_g, _ = self.zadanie(
            "GET", f"baza/fakty/doswiadczenie?popraw={zmieniony['skrot']}"
        )
        self.assertEqual(kod, 200)
        self.assertIn('value="granica" checked', html_g)

        zakaz = next(x for x in bc.wpisy(self.dane) if x["znacznik"] == bc.ZAKAZ)
        kod, html_z, _ = self.zadanie("GET", f"baza/popraw?skrot={zakaz['skrot']}")
        self.assertEqual(kod, 200)
        self.assertIn('value="zakaz" checked', html_z)

    def test_usuwanie_otwiera_potwierdzenie_w_miejscu_faktu_i_usuwa(self):
        w = next(x for x in bc.wpisy(self.dane) if "Raportuje wyniki" in x["tresc"])
        przed = self.linie()

        kod, html, _ = self.zadanie("GET", f"baza/usun?skrot={w['skrot']}")
        self.assertEqual(kod, 200)
        self.assertNotIn("<select", html.lower())
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html.lower())

        # Ekran działu z listą działów + potwierdzenie w miejscu faktu
        self.assertIn('aria-label="Działy bazy"', html)
        self.assertIn("Usunąć ten fakt?", html)
        self.assertIn("Nigdy nie użyję go w CV.", html)
        form = re.search(
            rf'<div\b[^>]*id="fakt-{w["skrot"]}"[^>]*>\s*<form\b[^>]*action="baza/usun"[^>]*>(.*?)</form>\s*</div>',
            html,
            re.S,
        )
        self.assertIsNotNone(form, "brak formularza potwierdzenia POST baza/usun")
        fhtml = form.group(1)
        self.assertIn(f'name="skrot" value="{w["skrot"]}"', fhtml)
        self.assertIn("Raportuje wyniki w arkuszu", fhtml)
        self.assertIn(f'href="baza/fakty/doswiadczenie#fakt-{w["skrot"]}"', fhtml)
        self.assertIn("Anuluj", fhtml)
        self.assertIn("Usuń fakt", fhtml)

        # Również /baza/fakty/<temat>?usun=<skrot> otwiera potwierdzenie w miejscu faktu
        kod_q, html_q, _ = self.zadanie(
            "GET", f"baza/fakty/doswiadczenie?usun={w['skrot']}"
        )
        self.assertEqual(kod_q, 200)
        self.assertIn('action="baza/usun"', html_q)

        # Zatwierdzenie przez POST baza/usun usuwa fakt tak jak dziś
        kod, _, nag = self.post("baza/usun", skrot=w["skrot"])
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/doswiadczenie"))
        self.assertEqual(self.linie(), przed - 1)
        self.assertEqual(self.zadanie("GET", f"baza/usun?skrot={w['skrot']}")[0], 404)

    def test_dodaj_fakt_wybiera_sekcje_i_rodzaj_kliknieciem_bez_select(self):
        kod, html, _ = self.zadanie("GET", "baza/fakty/doswiadczenie")
        self.assertEqual(kod, 200)
        self.assertNotIn("<select", html.lower())

        form = re.search(r'<form\b[^>]*action="baza/dodaj"[^>]*>(.*?)</form>', html, re.S)
        self.assertIsNotNone(form)
        fhtml = form.group(1)
        self.assertIn('name="temat" value="doswiadczenie"', fhtml)
        # Sekcje jako klikalne przyciski radio zamiast <select>
        sekcje = re.findall(r'type="radio" name="sekcja" value="([^"]*)"', fhtml)
        self.assertIn("", sekcje)
        self.assertTrue(any("Firma Przykładowa" in s for s in sekcje))
        # Rodzaj jako trzy klikalne przyciski
        self.assertEqual(
            re.findall(r'type="radio" name="rodzaj" value="([^"]+)"', fhtml),
            ["fakt", "granica", "zakaz"],
        )

        # Dodanie faktu do wybranej sekcji działa przez POST baza/dodaj
        wybrana = next(s for s in sekcje if "Firma Przykładowa" in s)
        kod, _, nag = self.post(
            "baza/dodaj",
            temat="doswiadczenie",
            sekcja=wybrana,
            tresc="Prowadzi testy A/B stron docelowych.",
            rodzaj="fakt",
        )
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/doswiadczenie"))
        nowy = next(x for x in bc.wpisy(self.dane) if "testy A/B" in x["tresc"])
        self.assertEqual(nowy["sekcja"], wybrana)

    def test_temat_zachowuje_polska_nazwe_i_mozna_usunac_go_po_oproznieniu(self):
        kod, _, nag = self.post("baza/dodaj", nowy_temat="Treści SEO", tresc="Piszę artykuły.")
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/tresci-seo"))
        self.assertIn("Treści SEO", self.zadanie("GET", "baza/fakty/tresci-seo")[1])
        self.assertEqual(self.post("baza/usun-temat", temat="tresci-seo")[0], 409)
        wpis = next(w for w in bc.wpisy(self.dane) if w["tresc"] == "Piszę artykuły.")
        self.assertEqual(self.post("baza/usun", skrot=wpis["skrot"])[0], 303)
        self.assertEqual(self.post("baza/usun-temat", temat="tresci-seo")[0], 303)
        self.assertEqual(self.zadanie("GET", "baza/fakty/tresci-seo")[0], 404)

    def test_starsze_tematy_maja_czytelne_nazwy(self):
        for skrot, nazwa in (
            ("marketing-automation-crm", "Automatyzacja marketingu i CRM"),
            ("wideo-grafika", "Wideo i grafika"),
            ("szkolenia-dydaktyka", "Szkolenia i dydaktyka"),
            ("seo-analityka", "SEO analityka"),
        ):
            plik = self.dane / "baza-nowa" / "10-umiejetnosci" / f"{skrot}.md"
            plik.write_text(f"# {skrot}\n- Przykładowy fakt.\n", encoding="utf-8")
            self.assertIn(nazwa, self.zadanie("GET", f"baza/fakty/{skrot}")[1])

    def test_odmiana_faktow(self):
        from automat.strona_szablon import odmiana

        self.assertEqual(odmiana(584, "fakt"), "584 fakty")
        self.assertEqual(odmiana(5, "fakt"), "5 faktów")

    def test_pusty_temat_pokazuje_komunikat_pustego_stanu(self):
        (self.dane / "baza-nowa" / "10-umiejetnosci" / "pusty-temat.md").write_text(
            "# Pusty temat\n", encoding="utf-8"
        )
        kod, html, _ = self.zadanie("GET", "baza/fakty/pusty-temat")
        self.assertEqual(kod, 200)
        self.assertIn("Ten temat nie ma jeszcze faktów.", html)
        self.assertNotIn("<select", html.lower())

    def test_na_sucho_blokuje_przyciski_zapisu_i_usuwania(self):
        from automat import stan as st
        from automat import strona_baza as sb
        from automat import strona_baza_edycja as ed

        w = next(x for x in bc.wpisy(self.dane) if "Raportuje wyniki" in x["tresc"])
        s = st.Stan(self.tmp / "stan.db")
        try:
            widok = Widok(self.kon, s, self.zn, aktywna=False)
            for html in (
                sb.strona_temat(widok, "doswiadczenie"),
                ed.strona_popraw(widok, w["skrot"]),
                ed.strona_usun(widok, w["skrot"]),
            ):
                self.assertIsNotNone(html)
                przyciski = re.findall(r'<button\b[^>]*type="submit"[^>]*>', html)
                self.assertTrue(przyciski)
                for p in przyciski:
                    self.assertIn("disabled", p)
        finally:
            s.zamknij()


if __name__ == "__main__":
    unittest.main()
