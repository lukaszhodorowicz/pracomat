"""Testy nowego wyglądu panelu Asystenta (cv-match-93, makieta docs/wyglad-2026-12/asystent.html)."""

from __future__ import annotations

import os
import re
import unittest
import urllib.parse
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pomoc
import test_agent_oferty as tao

from automat import agent_katalogu, agent_oferty as ao, ikony, strona


def _bez_atrybutow(html: str) -> str:
    """Zwraca sam widoczny tekst po wycięciu znaczników HTML (bez wartości data-tooltip)."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def _dialog_html(html: str, id_: str = "agent") -> str:
    m = re.search(rf'<dialog\b[^>]*id="{re.escape(id_)}"[^>]*>(.*?)</dialog>', html, re.S)
    assert m is not None, f'brak <dialog id="{id_}"> w HTML'
    return m.group(1)


class TestAsystentNowyWygladHTTP(tao.Serwer):
    def _post_agent(self, adres: str, akcja: str, **pola) -> tuple[int, str]:
        dane = {"akcja": akcja, "znacznik": strona.znacznik(self.token), **pola}
        kod, _, html = self.zadanie("POST", adres, urllib.parse.urlencode(dane))
        return kod, html

    def test_ekrany_odpowiadaja_200_i_maja_elementy_makiety_asystenta(self):
        # Strona oferty (Teczka oferty) zawiera osadzony panel Asystenta z kontekstem oferty
        kod, _, html = self.zadanie("GET", f"oferta/{tao.TAB}/{tao.WIERSZ}")
        self.assertEqual(kod, 200)
        self.assertNotIn("Podgląd stanów", html)
        self.assertNotIn("proto-bar", html)

        # Guzik „Asystent” w ramie z ikoną dymka i data-tooltip
        topbar = re.search(r'<header\b[^>]*class="[^"]*cv-topbar[^"]*"[^>]*>(.*?)</header>', html, re.S)
        self.assertIsNotNone(topbar)
        btn = re.search(r'<button\b[^>]*data-agent-katalog[^>]*>.*?</button>', topbar.group(1), re.S)
        self.assertIsNotNone(btn)
        self.assertIn("Asystent", btn.group(0))
        self.assertIn("<svg", btn.group(0))
        self.assertIn("data-tooltip=", btn.group(0))

        # Wnętrze panelu Asystenta dla oferty
        panel = _dialog_html(html, "agent")
        self.assertIn(">Asystent<", panel)
        self.assertIn("Tylko do odczytu", panel)
        self.assertIn("Zamknij", panel)
        self.assertIn('role="tablist"', panel)
        self.assertIn("Ta oferta", panel)
        self.assertIn(f"#{tao.WIERSZ}", panel)
        self.assertNotIn(f"#{tao.TAB}/{tao.WIERSZ}", panel)
        self.assertIn("Wszystkie oferty i automat", panel)
        self.assertIn("Nowa rozmowa", panel)
        self.assertIn("Szybkie pytania", panel)
        self.assertIn("data-agent-propozycja", panel)
        self.assertIn('name="pytanie"', panel)
        self.assertIn("Wyślij", panel)

        # Zakładka „Ta oferta” jest aktywna, a „Wszystkie oferty i automat” nieaktywna
        tab_oferta = re.search(r'<button\b[^>]*data-agent-zakres="oferta"[^>]*>', panel)
        tab_katalog = re.search(r'<button\b[^>]*data-agent-zakres="katalog"[^>]*>', panel)
        self.assertIsNotNone(tab_oferta)
        self.assertIsNotNone(tab_katalog)
        self.assertIn('aria-selected="true"', tab_oferta.group(0))
        self.assertIn('aria-selected="false"', tab_katalog.group(0))

        # Pozostałe ekrany odpowiadają 200 i mają przycisk Asystent oraz okno dialogowe
        for adres in ("", "oferty", "wyslane", "baza", "dziennik", "ustawienia"):
            with self.subTest(adres=adres or "/"):
                k_e, _, h_e = self.zadanie("GET", adres)
                self.assertEqual(k_e, 200)
                self.assertIn("data-agent-katalog", h_e)
                self.assertIn('<dialog id="agent-katalog"', h_e)

    def test_brak_podpisow_pod_opcjami_opisy_siedza_w_data_tooltip(self):
        kod_o, panel_oferta = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_o, 200)
        kod_k, panel_katalog = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod_k, 200)

        for nazwa, panel in (("oferta", panel_oferta), ("katalog", panel_katalog)):
            with self.subTest(zakres=nazwa):
                # Brak starego podpisu <p> w nagłówku pod tytułem
                head = re.search(r'<header\b[^>]*class="[^"]*cv-agent-head[^"]*"[^>]*>(.*?)</header>', panel, re.S)
                self.assertIsNotNone(head)
                self.assertNotIn("<p>", head.group(1))

                # Wyjaśnienie trybu „Tylko do odczytu” i skróty klawiszowe siedzą w data-tooltip, nie w widocznym tekście
                widoczny = _bez_atrybutow(panel)
                self.assertNotIn("Asystent odpowiada na pytania, ale nie zmienia stanów", widoczny)
                self.assertNotIn("Shift+Enter", widoczny)
                self.assertIn('data-tooltip="', panel)
                self.assertIn("nie zmienia stanów", panel)
                self.assertIn("Shift+Enter", panel)

                # Kluczowe opcje mają data-tooltip: plakietka tylko do odczytu, zamknij, zakładki zakresu,
                # nowa rozmowa, szybkie pytania i przycisk Wyślij
                wzory = [
                    r'<span\b[^>]*class="[^"]*cv-agent-readonly[^"]*"[^>]*data-tooltip="[^"]+"',
                    r'<button\b[^>]*data-agent-zamknij[^>]*data-tooltip="[^"]+"',
                    r'<button\b[^>]*data-agent-zakres="katalog"[^>]*data-tooltip="[^"]+"',
                    r'<button\b[^>]*data-agent-reset[^>]*data-tooltip="[^"]+"',
                    r'<button\b[^>]*data-agent-propozycja[^>]*data-tooltip="[^"]+"',
                    r'<button\b[^>]*type="submit"[^>]*data-tooltip="[^"]+"',
                ]
                if nazwa == "oferta":
                    wzory.append(r'<button\b[^>]*data-agent-zakres="oferta"[^>]*data-tooltip="[^"]+"')
                for wzor in wzory:
                    self.assertRegex(panel, wzor)

    def test_dymki_maja_ikone_ai_przy_asystencie_i_ikone_czlowieka_przy_uzytkowniku(self):
        self.atrapa.tekst = "Oto streszczenie ogłoszenia.\n\n- Praca zdalna\n- Umowa B2B"
        kod, panel = self._post_agent(
            "agent-oferty", "pytanie", tab=tao.TAB, wiersz=tao.WIERSZ, pytanie="Streść tę ofertę"
        )
        self.assertEqual(kod, 200)
        self.assertIn("Wątek: 2 wiadomości", panel)

        # Wiersz użytkownika z ikoną człowieka i dymkiem
        wiersz_ty = re.search(r'<div class="cv-agent-row is-user">(.*?)</div>\s*(?=<div class="cv-agent-row|$)', panel, re.S)
        self.assertIsNotNone(wiersz_ty, "brak wiersza wiadomości użytkownika")
        self.assertIn("cv-agent-avatar is-user", wiersz_ty.group(1))
        self.assertIn("<svg", wiersz_ty.group(1))
        self.assertIn("cv-agent-dymek cv-agent-ty", wiersz_ty.group(1))
        self.assertIn("Streść tę ofertę", wiersz_ty.group(1))

        # Wiersz asystenta z ikoną sympatycznego AI i dymkiem
        wiersz_ai = re.search(r'<div class="cv-agent-row is-assistant">(.*?)</div>\s*$', panel.split('<div class="cv-agent-log"', 1)[1].split('</div><div class="cv-agent-footer"', 1)[0], re.S)
        self.assertIsNotNone(wiersz_ai, "brak wiersza wiadomości asystenta")
        self.assertIn("cv-agent-avatar is-assistant", wiersz_ai.group(1))
        self.assertIn("<svg", wiersz_ai.group(1))
        self.assertIn("cv-agent-dymek", wiersz_ai.group(1))
        self.assertIn("Oto streszczenie ogłoszenia.", wiersz_ai.group(1))
        self.assertIn("<li>Praca zdalna</li>", wiersz_ai.group(1))

    def test_ikony_pochodza_z_modulu_ikony_bez_powtorzen_svg(self):
        import xml.etree.ElementTree as ET

        for nazwa in ("assistant-ai", "assistant-bubble", "assistant-user", "message-question", "info-circle", "x", "refresh", "rotate-ccw", "send"):
            with self.subTest(ikona=nazwa):
                svg = ikony.ikona(nazwa, 18)
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                self.assertEqual(root.attrib.get("aria-hidden"), "true")

        kat = Path(__file__).resolve().parents[2] / "automat"
        for plik in ("agent_panel_widok.py", "agent_oferty_wiadomosci.py", "panel_agent_oferty.js"):
            tekst = (kat / plik).read_text(encoding="utf-8")
            self.assertNotIn("<svg", tekst, f"{plik} nie powinien mieć wpisanego na sztywno <svg>")

    def test_katalog_przelacznik_zakresu_trzy_pytania_i_karty_ofert_w_odpowiedzi(self):
        # Bez kontekstu oferty panel ma dwukolumnowy przełącznik z nieaktywną zakładką „Ta oferta” i 3 szybkie pytania
        kod0, html0 = self._post_agent("agent-katalogu", "otworz")
        self.assertEqual(kod0, 200)
        tab_of0 = re.search(r'<button\b[^>]*data-agent-zakres="oferta"[^>]*>', html0)
        self.assertIsNotNone(tab_of0)
        self.assertIn('aria-disabled="true"', tab_of0.group(0))
        self.assertIn('aria-selected="false"', tab_of0.group(0))
        tab_kat0 = re.search(r'<button\b[^>]*data-agent-zakres="katalog"[^>]*>', html0)
        self.assertIsNotNone(tab_kat0)
        self.assertIn('aria-selected="true"', tab_kat0.group(0))
        self.assertIn('id="cv-agent-katalog-tytul"', html0)
        self.assertEqual(html0.count("data-agent-propozycja"), 3)
        self.assertIn("Status automatu i kolejki", html0)

        # Z kontekstem oferty (przełączenie w oknie #agent) zakładka „Ta oferta (#wiersz)” jest aktywna do kliknięcia,
        # a nagłówek zachowuje id „cv-agent-tytul” (bez kolizji z #agent-katalog)
        kod1, html1 = self._post_agent("agent-katalogu", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod1, 200)
        tab_of1 = re.search(r'<button\b[^>]*data-agent-zakres="oferta"[^>]*>', html1)
        self.assertIsNotNone(tab_of1)
        self.assertNotIn('aria-disabled="true"', tab_of1.group(0))
        self.assertIn(f"Ta oferta (#{tao.WIERSZ})", html1)
        self.assertIn('id="cv-agent-tytul"', html1)
        self.assertNotIn('id="cv-agent-katalog-tytul"', html1)
        self.assertEqual(html1.count("data-agent-propozycja"), 3)
        self.assertIn("Status automatu i kolejki", html1)

        # Odpowiedź katalogu ze znalezioną ofertą renderuje klikalną kartę oferty oraz ikony AI i człowieka
        def model_kat(krok, system, wiadomosci, nazwa, czas, wykonaj, **kwargs):
            wykonaj("pokaz_oferte", {"id": f"{tao.TAB}/{tao.WIERSZ}"})
            return "Znalazłem pasującą ofertę.", {"usd": 0.01}

        brama = SimpleNamespace(z_narzedziami=model_kat, BladModelu=RuntimeError)
        with mock.patch.object(ao.bra, "brama_etapu", return_value=(brama, "atrapa", "")):
            kod2, html2 = self._post_agent(
                "agent-katalogu", "pytanie", pytanie=f"Pokaż ofertę {tao.TAB}/{tao.WIERSZ}", tab=tao.TAB, wiersz=tao.WIERSZ
            )
        self.assertEqual(kod2, 200)
        self.assertIn("cv-agent-avatar is-user", html2)
        self.assertIn("cv-agent-avatar is-assistant", html2)
        self.assertIn(f'href="oferta/{tao.TAB}/{tao.WIERSZ}"', html2)
        self.assertIn("cv-agent-offer-card", html2)
        self.assertIn("Otwórz", html2)

    def test_przegladarka_przelaczanie_zakresu_tooltip_i_esc(self):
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

                # 1. Na Teczce oferty guzik „Asystent” z ramy otwiera panel wysuwany z prawej w zakresie „Ta oferta”
                page.goto(f"http://127.0.0.1:{self.port}/{self.token}/oferta/{tao.TAB}/{tao.WIERSZ}")
                trigger = page.locator(".cv-topbar [data-agent-katalog]")
                trigger.click()

                drawer = page.get_by_role("dialog", name="Asystent")
                playwright.expect(drawer).to_be_visible()
                box = drawer.bounding_box()
                self.assertEqual(box["y"], 0)
                self.assertEqual(box["height"], 900)
                self.assertEqual(box["x"] + box["width"], 1280)
                self.assertGreater(box["x"], 0)

                # Plakietka „Tylko do odczytu” i aktywna zakładka „Ta oferta”
                readonly = drawer.locator(".cv-agent-readonly")
                playwright.expect(readonly).to_contain_text("Tylko do odczytu")
                tab_oferta = drawer.locator('[data-agent-zakres="oferta"]')
                tab_katalog = drawer.locator('[data-agent-zakres="katalog"]')
                playwright.expect(tab_oferta).to_have_attribute("aria-selected", "true")
                playwright.expect(tab_katalog).to_have_attribute("aria-selected", "false")

                # Tooltip na „Tylko do odczytu” działa nad otwartym oknem dialogowym
                readonly.hover()
                tip = page.locator("#floatingTooltip")
                playwright.expect(tip).to_have_class(re.compile(r"\bvisible\b"))
                self.assertIn("nie zmienia stanów", tip.inner_text())

                # Po nieudanym przełączeniu pytanie nadal trafia do widocznego wątku oferty.
                adres_katalogu = "**/agent-katalogu"
                page.route(adres_katalogu, lambda route: route.fulfill(status=503, body="Katalog niedostępny"))
                tab_katalog.click()
                playwright.expect(drawer.get_by_text("Katalog niedostępny")).to_be_visible()
                playwright.expect(tab_oferta).to_have_attribute("aria-selected", "true")
                with page.expect_response("**/agent-oferty", timeout=2500) as odpowiedz:
                    drawer.locator("[data-agent-propozycja]").first.click()
                self.assertEqual(odpowiedz.value.status, 200)
                drawer.get_by_role("button", name="Nowa rozmowa").click()
                playwright.expect(drawer.locator(".cv-agent-thread-status")).to_have_text("Nowy wątek")
                page.unroute(adres_katalogu)

                # Przełączenie na „Wszystkie oferty i automat” w tym samym panelu (#agent zachowuje własne id tytułu)
                tab_katalog.click()
                playwright.expect(drawer.locator('[data-agent-zakres="katalog"]')).to_have_attribute("aria-selected", "true")
                playwright.expect(drawer.locator('[data-agent-zakres="oferta"]')).to_have_attribute("aria-selected", "false")
                playwright.expect(drawer).to_have_attribute("aria-labelledby", "cv-agent-tytul")
                playwright.expect(drawer.locator(".cv-agent-title")).to_have_attribute("id", "cv-agent-tytul")
                playwright.expect(drawer.locator("[data-agent-propozycja]")).to_have_count(3)

                # Powrót do „Ta oferta” i wysłanie szybkiego pytania
                drawer.locator('[data-agent-zakres="oferta"]').click()
                playwright.expect(drawer.locator('[data-agent-zakres="oferta"]')).to_have_attribute("aria-selected", "true")
                drawer.locator("[data-agent-propozycja]").first.click()
                playwright.expect(drawer.locator(".cv-agent-avatar.is-user")).to_have_count(1)
                playwright.expect(drawer.locator(".cv-agent-avatar.is-assistant")).to_have_count(1)

                # „Nowa rozmowa” po pojawieniu się wiadomości czyści wątek i zostawia aktywne pole
                nowa = drawer.get_by_role("button", name="Nowa rozmowa")
                playwright.expect(nowa).to_have_attribute("aria-disabled", "false")
                nowa.click()
                playwright.expect(drawer.locator(".cv-agent-thread-status")).to_have_text("Nowy wątek")
                playwright.expect(drawer.get_by_role("button", name="Nowa rozmowa")).to_have_attribute("aria-disabled", "true")
                playwright.expect(drawer.get_by_role("textbox")).to_be_enabled()

                # Esc zamyka panel
                page.keyboard.press("Escape")
                playwright.expect(drawer).to_be_hidden()
                playwright.expect(trigger).to_have_attribute("aria-expanded", "false")

                # 2. Na ekranie bez oferty (Ustawienia) oraz na Dziś z podglądem oferty guzik „Asystent”
                # otwiera tryb „Wszystkie oferty i automat” z nieaktywną zakładką „Ta oferta” i 3 szybkimi pytaniami
                for adres_inny in ("ustawienia", "?oferta=625-1#cv-dzis-podglad"):
                    page.goto(f"http://127.0.0.1:{self.port}/{self.token}/{adres_inny}")
                    page.locator(".cv-topbar [data-agent-katalog]").click()
                    drawer_u = page.get_by_role("dialog", name="Asystent")
                    playwright.expect(drawer_u).to_be_visible()
                    playwright.expect(drawer_u).to_have_attribute("id", "agent-katalog")
                    playwright.expect(drawer_u.locator('[data-agent-zakres="katalog"]')).to_have_attribute("aria-selected", "true")
                    playwright.expect(drawer_u.locator('[data-agent-zakres="oferta"]')).to_have_attribute("aria-disabled", "true")
                    playwright.expect(drawer_u.locator("[data-agent-propozycja]")).to_have_count(3)
                    page.keyboard.press("Escape")
                    playwright.expect(drawer_u).to_be_hidden()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
