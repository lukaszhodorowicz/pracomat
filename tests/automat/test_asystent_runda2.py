"""Testy drugiej rundy poprawek 1:1 panelu Asystenta (cv-match-115)."""

from __future__ import annotations

import os
import re
import unittest
import urllib.parse
from pathlib import Path

import pomoc
import test_agent_oferty as tao

from automat import strona, ustawienia_schemat as us

PYTANIA_WLASCICIELA = [
    "Streść mi to ogłoszenie",
    "Czy to praca w pełni zdalna i skąd można pracować?",
    "Ile płacą i na jakiej umowie?",
    "Czy to jest oferta związana ze sztuczną inteligencją?",
]


def _dialog_html(html: str, id_: str = "agent") -> str:
    m = re.search(rf'<dialog\b[^>]*id="{re.escape(id_)}"[^>]*>(.*?)</dialog>', html, re.S)
    assert m is not None, f'brak <dialog id="{id_}"> w HTML'
    return m.group(1)


class TestAsystentRunda2(tao.Serwer):
    def _post_agent(self, adres: str, akcja: str, **pola) -> tuple[int, str]:
        dane = {"akcja": akcja, "znacznik": strona.znacznik(self.token), **pola}
        kod, _, html = self.zadanie("POST", adres, urllib.parse.urlencode(dane))
        return kod, html

    def test_pozycja_8_krotki_numer_oferty_w_panelu_i_pelny_w_formularzu(self):
        # Strona Teczki oferty: panel Asystenta używa krótkiego numeru (#WIERSZ), a formularz zachowuje tab i wiersz
        kod, _, html = self.zadanie("GET", f"oferta/{tao.TAB}/{tao.WIERSZ}")
        self.assertEqual(kod, 200)
        self.assertIn(f'<input type="hidden" name="tab" value="{tao.TAB}">', html)
        self.assertIn(f'<input type="hidden" name="wiersz" value="{tao.WIERSZ}">', html)

        panel = _dialog_html(html, "agent")
        self.assertIn(f"Ta oferta (#{tao.WIERSZ})", panel)
        self.assertIn(f"Zadaj pytanie o ofertę #{tao.WIERSZ}", panel)
        self.assertIn(f'placeholder="Zapytaj o ofertę #{tao.WIERSZ}…"', panel)
        self.assertIn(f"Ryzyka w ofercie #{tao.WIERSZ}", panel)
        self.assertNotIn(f"#{tao.TAB}/{tao.WIERSZ}", panel)

        # POST agent-oferty (otworz): ten sam krótki format w zakładce, pustym wątku, chipie i placeholderze
        kod_o, panel_o = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_o, 200)
        self.assertIn(f"Ta oferta (#{tao.WIERSZ})", panel_o)
        self.assertIn(f"Zadaj pytanie o ofertę #{tao.WIERSZ}", panel_o)
        self.assertIn(f'placeholder="Zapytaj o ofertę #{tao.WIERSZ}…"', panel_o)
        self.assertIn(f"Ryzyka w ofercie #{tao.WIERSZ}", panel_o)
        self.assertNotIn(f"#{tao.TAB}/{tao.WIERSZ}", panel_o)

        # POST agent-katalogu z kontekstem oferty: zakładka „Ta oferta (#WIERSZ)” zachowuje krótki numer
        kod_k, panel_k = self._post_agent("agent-katalogu", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod_k, 200)
        self.assertIn(f"Ta oferta (#{tao.WIERSZ})", panel_k)
        self.assertNotIn(f"Ta oferta (#{tao.TAB}/{tao.WIERSZ})", panel_k)

    def test_pozycja_7_tresci_pytan_wlasciciela_bez_zmian_i_pelna_tresc_w_tooltipie(self):
        linie = ", ".join(f'"{p}"' for p in PYTANIA_WLASCICIELA)
        us.sciezki_plikow(self.kon)["A"].write_text(f"[agent_oferty]\nprompt = [{linie}]\n", encoding="utf-8")

        kod, panel = self._post_agent("agent-oferty", "otworz", tab=tao.TAB, wiersz=tao.WIERSZ)
        self.assertEqual(kod, 200)
        chipy = re.findall(r'<button\b[^>]*data-agent-propozycja[^>]*>(.*?)</button>', panel, re.S)
        self.assertEqual(chipy, PYTANIA_WLASCICIELA)
        # Długie pytania właściciela niosą pełną treść w data-tooltip, żeby po skróceniu chipu była czytelna
        self.assertIn(f'data-tooltip="{PYTANIA_WLASCICIELA[1]}"', panel)
        self.assertIn(f'data-tooltip="{PYTANIA_WLASCICIELA[3]}"', panel)

    def test_przyciemnienie_zaslona_przezroczysta_w_css(self):
        css = (Path(__file__).resolve().parents[2] / "automat" / "agent_oferty.css").read_text(encoding="utf-8")
        m = re.search(r"\.cv-agent::backdrop\s*\{([^}]*)\}", css, re.S)
        self.assertIsNotNone(m, "brak reguły .cv-agent::backdrop w agent_oferty.css")
        self.assertIn("transparent", m.group(1))
        self.assertNotIn("rgba(", m.group(1))

    def test_przegladarka_1440_chipy_obok_siebie_krotki_numer_i_brak_przyciemnienia(self):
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
                page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                page.route("https://**/*", lambda route: route.abort())
                page.set_default_timeout(5000)

                # 1. Domyślne 3 pytania + krótki numer oferty + przezroczysta zasłona + zamykanie kliknięciem w tło / Esc / Zamknij
                page.goto(f"http://127.0.0.1:{self.port}/{self.token}/oferta/{tao.TAB}/{tao.WIERSZ}")
                page.locator(".cv-topbar [data-agent-katalog]").click()
                drawer = page.get_by_role("dialog", name="Asystent")
                playwright.expect(drawer).to_be_visible()

                # Krótki numer oferty
                playwright.expect(drawer.locator('[data-agent-zakres="oferta"]')).to_contain_text(f"Ta oferta (#{tao.WIERSZ})")
                self.assertNotIn(f"{tao.TAB}/{tao.WIERSZ}", drawer.inner_text())

                # Brak przyciemnienia zasłony pod otwartym panelem
                backdrop_bg = drawer.evaluate("el => getComputedStyle(el, '::backdrop').backgroundColor")
                self.assertEqual(backdrop_bg, "rgba(0, 0, 0, 0)")

                # 3 domyślne chipy: 2 obok siebie w pierwszym wierszu, 3. w kolejnym
                chipy_dom = drawer.locator("[data-agent-propozycja]")
                playwright.expect(chipy_dom).to_have_count(3)
                kontener = drawer.locator(".cv-agent-propozycje").bounding_box()
                b0 = chipy_dom.nth(0).bounding_box()
                b1 = chipy_dom.nth(1).bounding_box()
                b2 = chipy_dom.nth(2).bounding_box()
                self.assertAlmostEqual(b0["y"], b1["y"], delta=2)
                self.assertGreater(b1["x"], b0["x"] + b0["width"] - 1)
                self.assertGreater(b2["y"], b0["y"] + b0["height"] - 1)
                for b in (b0, b1, b2):
                    self.assertLess(b["width"], kontener["width"] * 0.6)

                # Kliknięcie w przezroczyste tło obok panelu nadal zamyka panel
                page.mouse.click(200, 300)
                playwright.expect(drawer).to_be_hidden()

                # Ponowne otwarcie i zamknięcie przez przycisk Zamknij
                page.locator(".cv-topbar [data-agent-katalog]").click()
                playwright.expect(drawer).to_be_visible()
                drawer.locator("[data-agent-zamknij]").click()
                playwright.expect(drawer).to_be_hidden()

                # 2. Cztery dłuższe pytania z ustawień właściciela: zwarte chipy obok siebie (2 wiersze po 2 chipy)
                linie = ", ".join(f'"{p}"' for p in PYTANIA_WLASCICIELA)
                us.sciezki_plikow(self.kon)["A"].write_text(f"[agent_oferty]\nprompt = [{linie}]\n", encoding="utf-8")
                page.goto(f"http://127.0.0.1:{self.port}/{self.token}/oferta/{tao.TAB}/{tao.WIERSZ}")
                page.locator(".cv-topbar [data-agent-katalog]").click()
                playwright.expect(drawer).to_be_visible()

                chipy = drawer.locator("[data-agent-propozycja]")
                playwright.expect(chipy).to_have_count(4)
                kontener = drawer.locator(".cv-agent-propozycje").bounding_box()
                boxy = [chipy.nth(i).bounding_box() for i in range(4)]
                # Wiersz 1: chip 0 i chip 1 obok siebie; wiersz 2: chip 2 i chip 3 obok siebie
                self.assertAlmostEqual(boxy[0]["y"], boxy[1]["y"], delta=2)
                self.assertGreater(boxy[1]["x"], boxy[0]["x"] + boxy[0]["width"] - 1)
                self.assertAlmostEqual(boxy[2]["y"], boxy[3]["y"], delta=2)
                self.assertGreater(boxy[3]["x"], boxy[2]["x"] + boxy[2]["width"] - 1)
                self.assertGreater(boxy[2]["y"], boxy[0]["y"] + boxy[0]["height"] - 1)
                for b in boxy:
                    self.assertLess(b["width"], kontener["width"] * 0.55)
                    self.assertLess(b["height"], 38)

                # Kliknięcie długiego chipu wysyła pełną (nieobciętą) treść pytania właściciela
                chipy.nth(1).click()
                playwright.expect(drawer.locator(".cv-agent-ty")).to_contain_text(PYTANIA_WLASCICIELA[1])
                self.assertEqual(self.atrapa.wywolania[-1]["tresc"].splitlines()[-1].strip(), PYTANIA_WLASCICIELA[1])

                # Escape zamyka panel
                page.keyboard.press("Escape")
                playwright.expect(drawer).to_be_hidden()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
