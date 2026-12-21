"""Testy nowego wyglądu ekranu Wysłane (`/wyslane`, makieta `docs/wyglad-2026-12/wyslane.html`).

Sprawdzają:
- status 200 oraz elementy z makiety (zakładki etapów z licznikami, wyszukiwanie i szybkie filtry,
  tabela 5 kolumn, zmiana etapu plakietką z rozwijanym menu, stany puste);
- brak podpisów i opisów pod opcjami na ekranie — wszystkie opisy siedzą w `data-tooltip`;
- działanie szybkich filtrów (`bez_potw`, `dni=30`, `q`) i zachowanie parametrów w sortowaniu i powrocie;
- baner i filtr ciszy oraz położenie nagłówka i pigułki poczty.
"""

from __future__ import annotations

import datetime
import re
import unittest
from html.parser import HTMLParser
from urllib.parse import quote

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_panel_strony import TOKEN, Podstawa, doprowadz

from automat.harmonogram import STREFA
from automat import stan as st
from automat import stan_odpowiedzi as so
from automat.stan_wysylki import Wysylki


class _ParserWyslane(HTMLParser):
    """Wyciąga widoczny tekst sekcji `#cv-wyslane` oraz zbiór atrybutów `data-tooltip`."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._w_wyslane = False
        self._glebokosc = 0
        self._tag_start = ""
        self._w_modale = 0
        self._w_menu = 0
        self.tooltips: list[str] = []
        self.widoczne_teksty: list[str] = []
        self.naglowki_th: list[str] = []
        self._w_th = False
        self._th_buf: list[str] = []
        self.ma_small_w_wierszach = False
        self._w_tbody = False

    def handle_starttag(self, tag: str, attrs) -> None:
        mapa = dict(attrs)
        if not self._w_wyslane:
            if mapa.get("id") == "cv-wyslane":
                self._w_wyslane = True
                self._tag_start = tag
                self._glebokosc = 1
            return
        if tag == self._tag_start:
            self._glebokosc += 1
        if "data-cv-modal" in mapa:
            self._w_modale += 1
        if tag == "div" and "wyslane-stage-popover" in (mapa.get("class") or ""):
            self._w_menu += 1
        if tip := mapa.get("data-tooltip"):
            self.tooltips.append(tip)
        if tag == "tbody":
            self._w_tbody = True
        if self._w_tbody and tag == "small":
            self.ma_small_w_wierszach = True
        if tag == "th":
            self._w_th = True
            self._th_buf = []

    def handle_endtag(self, tag: str) -> None:
        if not self._w_wyslane:
            return
        if tag == "th" and self._w_th:
            self._w_th = False
            self.naglowki_th.append(" ".join("".join(self._th_buf).split()))
        if tag == "tbody":
            self._w_tbody = False
        if self._w_modale > 0 and tag == "div":
            # Zakończenie tylko przy odpowiednim poziomie nie jest nam potrzebne dokładnie poza głównym ekranem;
            # modale stoją na samym końcu `#cv-wyslane`.
            pass
        if tag == self._tag_start:
            self._glebokosc -= 1
            if self._glebokosc == 0:
                self._w_wyslane = False

    def handle_data(self, data: str) -> None:
        if not self._w_wyslane:
            return
        if self._w_th:
            self._th_buf.append(data)
        if self._w_modale == 0:
            t = data.strip()
            if t:
                self.widoczne_teksty.append(t)


def _parsuj(html: str) -> _ParserWyslane:
    p = _ParserWyslane()
    p.feed(html)
    p.close()
    return p


class TestWyslaneNowyWyglad(Podstawa):
    """Nowy wygląd `/wyslane`: układ makiety, brak podpisów na ekranie, szybkie filtry i tabela 5 kolumn."""

    def setUp(self):
        self.uruchom()
        dzis = datetime.datetime.now(STREFA).date()
        wczoraj = (dzis - datetime.timedelta(days=1)).isoformat() + "T10:30:00+01:00"
        przedwczoraj = (dzis - datetime.timedelta(days=2)).isoformat() + "T09:15:00+01:00"
        stare = (dzis - datetime.timedelta(days=45)).isoformat() + "T14:00:00+01:00"

        s = st.Stan(self.kat / "stan.db", 2)
        try:
            # 103 już istnieje z pomoc_panel.swiat — ustawmy mu świeżą datę i potwierdzenie z poczty
            w = Wysylki(s)
            z103 = w.ostatnie(625, 103)
            s.w_zamku(
                lambda db: (
                    db.execute(
                        "UPDATE wysylki SET kliknieto=?, zakonczono=?, tryb='wyslij', system='greenhouse' WHERE id=?",
                        (wczoraj, wczoraj, z103["id"]),
                    ),
                    db.commit(),
                )
            )
            w.potwierdz(625, 103, "Mon, 07 Dec 2026 10:31:00 +0100 | jobs@acme.test | Potwierdzenie aplikacji")

            # 202: wysłane ręcznie bez potwierdzenia (WYSLANA_NIEPOTW), świeże, etap: rozmowa
            doprowadz(
                s,
                st.WYSLANA_NIEPOTW,
                {"tab": 625, "id": 202, "firma": "BetaCloud", "tytul": "Senior Data Architect", "url": "https://beta.test/202"},
            )
            z202 = w.ostatnie(625, 202)
            s.w_zamku(
                lambda db: (
                    db.execute(
                        "UPDATE wysylki SET kliknieto=?, zakonczono=?, tryb='reczna', system='workday' WHERE id=?",
                        (przedwczoraj, przedwczoraj, z202["id"]),
                    ),
                    db.commit(),
                )
            )
            so.Odpowiedzi(s).ustaw(625, 202, "rozmowa", so.ZRODLO_RECZNE, data=przedwczoraj)

            # 203: wysłane 45 dni temu e-mailem (SMTP), etap: zamkniete
            doprowadz(
                s,
                st.WYSLANA,
                {"tab": 625, "id": 203, "firma": "StaraFirma", "tytul": "Head of Analytics", "url": "https://stara.test/203"},
            )
            z203 = w.ostatnie(625, 203)
            s.w_zamku(
                lambda db: (
                    db.execute(
                        "UPDATE wysylki SET kliknieto=?, zakonczono=?, tryb='wyslij', system='mail', dowod=? WHERE id=?",
                        (stare, stare, '{"potwierdzenie": {"znalezione": true, "cytat": "SMTP przyjął wiadomość <id@stara.test>"}}', z203["id"]),
                    ),
                    db.commit(),
                )
            )
            so.Odpowiedzi(s).ustaw(625, 203, "zamkniete", so.ZRODLO_RECZNE, data=stare)
        finally:
            s.zamknij()

    def test_ekran_wyslane_odpowiada_200_i_ma_elementy_z_makiety(self):
        kod, _, body = self.get("wyslane")
        self.assertEqual(kod, 200)
        h = body.decode("utf-8")

        # Nagłówek z tytułem i znacznikiem zakresu z tooltipem w .cv-topbar (bez ikony samolocika i bez proto-bar)
        self.assertIn('id="cv-wyslane"', h)
        self.assertIn('<h1 class="page-h1">Wysłane</h1>', h)
        self.assertIn("Śledzenie rekrutacji", h)
        self.assertNotIn("proto-bar", h)
        self.assertNotIn("Podgląd stanów", h)

        self.assertLess(h.index('<h1 class="page-h1">Wysłane</h1>'), h.index('class="cv-canvas"'))
        self.assertLess(h.index('class="mail-status-pill"'), h.index('class="cv-canvas"'))
        self.assertIn('href="wyslane.css"', h)
        self.assertRegex(h, r'Bez potwierdzenia</span>.*Cisza ≥ 7 dni</span>.*Ostatnie 30 dni</span>')
        self.assertRegex(h, r'Cisza ≥ 7 dni</span><span class="wyslane-chip-count">0</span>')
        self.assertNotIn('class="followup-banner"', h)
        self.assertNotIn('>Otwórz ogłoszenie<', h)
        for etykieta in ("Automat", "Ręcznie", "E-mail"):
            self.assertRegex(h, rf'class="wyslane-sent-method sent-method"[^>]*>.*?<span>{etykieta}</span>')
        self.assertRegex(h, r'class="wyslane-sent-date" datetime="[^"]+T10:30:00\+01:00">\d+ \w+, \d\d:\d\d</time>')
        self.assertIn('class="th-tip"', h)
        self.assertNotIn("wyslane-th-sep", h)
        self.assertIn('class="wyslane-actions-cell actions-cell"', h)

        # Zakładki etapów odpowiedzi (Wszystkie + 4 stany z automat/stan_odpowiedzi.py) z licznikami
        for etykieta in ("Wszystkie", *(s[1] for s in so.STANY)):
            self.assertIn(etykieta, h)
        self.assertRegex(h, r'class="wyslane-stage-tab active"[^>]*aria-current="true"[^>]*>.*?Wszystkie.*?<span class="wyslane-tab-count">3</span>')
        self.assertRegex(h, r'href="wyslane\?stan=czeka"[^>]*>.*?Czekam.*?<span class="wyslane-tab-count">1</span>')
        self.assertRegex(h, r'href="wyslane\?stan=rozmowa"[^>]*>.*?Rozmowa.*?<span class="wyslane-tab-count">1</span>')
        self.assertRegex(h, r'href="wyslane\?stan=odmowa"[^>]*>.*?Odmowa.*?<span class="wyslane-tab-count">0</span>')
        self.assertRegex(h, r'href="wyslane\?stan=zamkniete"[^>]*>.*?Zamknięte.*?<span class="wyslane-tab-count">1</span>')

        # Wyszukiwanie i szybkie filtry z licznikami
        self.assertIn('name="q"', h)
        self.assertIn("Szybkie filtry:", h)
        self.assertIn("Bez potwierdzenia", h)
        self.assertIn("Ostatnie 30 dni", h)
        self.assertRegex(h, r"Pokazuję\s*<strong>3</strong>\s*z\s*<strong>3</strong>")

        # Tabela 5 kolumn
        p = _parsuj(h)
        self.assertEqual(len(p.naglowki_th), 5, f"Oczekiwano 5 kolumn, jest: {p.naglowki_th}")
        self.assertIn("Stanowisko I firma", p.naglowki_th[0])
        self.assertIn("Wysłane", p.naglowki_th[1])
        self.assertIn("Potwierdzenie", p.naglowki_th[2])
        self.assertIn("Etap rekrutacji", p.naglowki_th[3])
        self.assertIn("Akcje", p.naglowki_th[4])

        # Statusy potwierdzenia z prawdziwych danych
        self.assertIn("Potwierdzone (poczta)", h)
        self.assertIn("Potwierdzone (SMTP)", h)
        self.assertIn("Brak potwierdzenia", h)

        # Zmiana etapu plakietką z rozwijanym menu (3 wiersze -> 3 menu z formularzem wyslane/stan)
        self.assertEqual(h.count("data-wyslane-menu"), 3)
        self.assertEqual(h.count('action="wyslane/stan"'), 3)
        self.assertIn("Zmień etap rekrutacji", h)

        # Akcje w wierszu: Teczka (link do oferty), Wysłane CV, Potwierdzenie (tylko przy dowodzie)
        self.assertEqual(h.count(">Teczka<"), 3)
        self.assertIn('href="oferta/625/103?wroc=wyslane"', h)
        self.assertEqual(h.count('aria-label="Potwierdzenie wysyłki"'), 1)

    def test_na_ekranie_nie_ma_podpisow_pod_opcjami_opisy_siedza_w_data_tooltip(self):
        h = self.html("wyslane")
        p = _parsuj(h)

        # Brak starej legendy stanów, brak akapitu-podpisu pod nagłówkiem, brak <small> przy przyciskach akcji
        self.assertNotIn("wyslane-legenda", h)
        self.assertNotIn("wyslane-zrodlo", h)
        self.assertFalse(p.ma_small_w_wierszach, "Przyciski akcji w tabeli nie mogą mieć widocznych podpisów <small>")

        widoczny = " ".join(p.widoczne_teksty)
        wszystkie_tipy = "\n".join(p.tooltips)

        # Opisy wszystkich 4 etapów z stan_odpowiedzi.STANY nie stoją na ekranie jako widoczny tekst — siedzą w data-tooltip
        for _, etykieta, _, _, opis in so.STANY:
            self.assertNotIn(opis, widoczny, f"Opis etapu „{etykieta}” nie powinien stać na ekranie jako podpis")
            self.assertIn(opis, wszystkie_tipy, f"Opis etapu „{etykieta}” musi być w data-tooltip")

        # Informacja o ręcznym nadpisywaniu i źródle stanu siedzi w data-tooltip, nie pod opcjami
        self.assertNotIn("Wybrane ręcznie", widoczny)
        self.assertIn("Wybrane ręcznie", wszystkie_tipy)
        self.assertNotIn("Stan odpowiedzi zmieniasz ręcznie", widoczny)
        self.assertIn("pierwszeństwo przed automatem", h)

        # Akcja „zalicz system” jest poza tabelą Wysłane.
        self.assertNotIn("Zapamiętam, że wysyłka przez ten system działa.", widoczny)
        self.assertNotIn("Zapamiętam, że wysyłka przez ten system działa.", wszystkie_tipy)

    def test_szybkie_filtry_i_wyszukiwanie_zawezaja_liste_i_zachowuja_parametry(self):
        # Bez potwierdzenia -> tylko 202 (BetaCloud)
        h_bp = self.html("wyslane?bez_potw=1")
        self.assertIn("Senior Data Architect", h_bp)
        self.assertNotIn("Lead CRM Consultant", h_bp)
        self.assertNotIn("Head of Analytics", h_bp)
        self.assertRegex(h_bp, r"Pokazuję\s*<strong>1</strong>\s*z\s*<strong>3</strong>")
        self.assertIn("Wyczyść filtry", h_bp)
        # Powrót z oferty niesie aktywny filtr
        self.assertIn(f"?wroc={quote('wyslane?bez_potw=1', safe='')}", h_bp)

        # Ostatnie 30 dni -> 103 i 202 (bez 203 sprzed 45 dni)
        h_30 = self.html("wyslane?dni=30")
        self.assertIn("Lead CRM Consultant", h_30)
        self.assertIn("Senior Data Architect", h_30)
        self.assertNotIn("Head of Analytics", h_30)
        self.assertRegex(h_30, r"Pokazuję\s*<strong>2</strong>\s*z\s*<strong>3</strong>")

        # Szukanie po systemie / firmie / numerze oferty
        h_q_sys = self.html("wyslane?q=workday")
        self.assertIn("Senior Data Architect", h_q_sys)
        self.assertNotIn("Lead CRM Consultant", h_q_sys)

        h_q_id = self.html("wyslane?q=%23203")
        self.assertIn("Head of Analytics", h_q_id)
        self.assertNotIn("Senior Data Architect", h_q_id)

        # Puste wyniki dla połączenia filtrów -> komunikat pustego filtra i przycisk czyszczenia
        h_pusto = self.html("wyslane?stan=rozmowa&q=NieIstniejeTakaFirma")
        self.assertIn("Brak zgłoszeń dla wybranych filtrów", h_pusto)
        self.assertIn("Wyczyść wszystkie filtry", h_pusto)

    def test_cisza_od_siedmiu_dni_tylko_dla_etapu_czekam(self):
        dzis = datetime.datetime.now(STREFA).date()
        data = (dzis - datetime.timedelta(days=7)).isoformat() + "T10:30:00+01:00"
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            s.db.execute("UPDATE wysylki SET kliknieto=? WHERE tab=625 AND wiersz=103", (data,))
            s.db.commit()
        finally:
            s.zamknij()

        h = self.html("wyslane")
        self.assertLess(h.index('class="followup-banner"'), h.index('class="wyslane-card"'))
        self.assertIn("1 zgłoszenie czeka na odpowiedź co najmniej 7 dni", h)
        self.assertIn("Pokaż czekające ≥ 7 dni", h)
        cisza = self.html("wyslane?cisza=1")
        self.assertIn("Lead CRM Consultant", cisza)
        self.assertNotIn("Head of Analytics", cisza)
        self.assertNotIn("Senior Data Architect", cisza)
        self.assertIn('name="cisza" value="1"', cisza)
        self.assertIn('wroc=wyslane%3Fcisza%3D1', cisza)
        self.assertIn("Filtr aktywny · Pokaż wszystkie", cisza)

    def test_pusty_ekran_gdy_brak_wyslanych_aplikacji(self):
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            s.db.execute("DELETE FROM wysylki")
            s.db.execute("DELETE FROM aplikacje")
            s.db.commit()
        finally:
            s.zamknij()

        kod, _, body = self.get("wyslane")
        self.assertEqual(kod, 200)
        h = body.decode("utf-8")
        self.assertIn("Jeszcze nic nie wysłałem.", h)
        self.assertIn('href="./"', h)
        self.assertIn("Do zrobienia", h)

    def test_przegladarka_menu_etapu_tooltip_i_zmiana_bez_przeladowania(self):
        import os
        from pathlib import Path
        import pytest

        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                self.skipTest("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(
                executable_path=str(chromium),
                env=pomoc.env_chrome(kat_tmp),
            )
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                page.set_default_timeout(5000)
                resp = page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/wyslane")
                self.assertEqual(resp.status, 200)

                # Brak poziomego przepełnienia na desktopie
                sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                self.assertLessEqual(sw, cw)

                # Nagłówek „STANOWISKO I FIRMA” ma jednolity styl bez osobnego separatora,
                # wiersz nagłówków ma 44,5 px (jak w makiecie), a wiersz tabeli trzyma ~68 px
                self.assertEqual(page.locator(".wyslane-th-sep").count(), 0)
                glowa_h = page.locator(".wyslane-table thead tr").evaluate("el => el.getBoundingClientRect().height")
                sort_btn = page.locator('.wyslane-glowa th:nth-child(2) a.cv-sort')
                sort_style = sort_btn.evaluate("el => ({padding: getComputedStyle(el).padding, margin: getComputedStyle(el).margin})")
                self.assertAlmostEqual(glowa_h, 44.5, delta=0.5)
                self.assertEqual(sort_style["padding"], "2px 6px")
                self.assertEqual(sort_style["margin"], "0px 0px 0px -6px")

                wiersz_h = page.locator(".wyslane-table tbody tr").first.evaluate("el => el.getBoundingClientRect().height")
                sent_h = page.locator(".wyslane-sent-cell").first.evaluate("el => el.getBoundingClientRect().height")
                self.assertLessEqual(wiersz_h, 68.5)
                self.assertLessEqual(sent_h, 37.0)

                akcje = page.locator(".wyslane-actions-cell").first
                self.assertEqual(akcje.evaluate("el => getComputedStyle(el).flexWrap"), "nowrap")
                self.assertEqual(akcje.get_by_text("Teczka").locator("svg").count(), 0)
                self.assertEqual(akcje.locator(".wyslane-action-btn").first.evaluate("el => getComputedStyle(el).gap"), "4px")
                pozycje = akcje.locator(":scope > *").evaluate_all(
                    "els => els.map(el => [el.textContent.trim(), el.getBoundingClientRect().top])"
                )
                self.assertEqual([napis for napis, _ in pozycje], ["Potwierdzenie", "Wysłane CV", "Teczka"])
                self.assertEqual(len({gora for _, gora in pozycje}), 1)

                # Najazd na zakładkę etapu pokazuje pływającą podpowiedź z data-tooltip
                page.locator('a[href="wyslane?stan=rozmowa"]').hover()
                tip = page.locator("#floatingTooltip")
                self.assertTrue(tip.evaluate("el => el.classList.contains('visible')"))
                self.assertIn("zaprosiła na rozmowę", tip.text_content() or "")

                # Kliknięcie plakietki etapu otwiera menu, Escape je zamyka
                pierwsze_menu = page.locator("details[data-wyslane-menu]").first
                pierwsze_menu.locator("summary").click()
                self.assertTrue(pierwsze_menu.evaluate("el => el.open"))
                page.keyboard.press("Escape")
                self.assertFalse(pierwsze_menu.evaluate("el => el.open"))

                # Ponowne otwarcie i zmiana etapu na Odmowa bez przeładowania strony
                pierwsze_menu.locator("summary").click()
                pierwsze_menu.locator('button[name="stan"][value="odmowa"]').click()
                page.locator('a[href="wyslane?stan=odmowa"] .wyslane-tab-count', has_text="1").wait_for()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
