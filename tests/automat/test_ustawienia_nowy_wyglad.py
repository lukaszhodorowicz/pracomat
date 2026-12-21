"""Testy nowego wyglądu ekranu Ustawienia (cv-match-95, makieta docs/wyglad-2026-12/ustawienia.html).

Sprawdzają:
- wszystkie adresy ekranu (/ustawienia, /ustawienia/<zakładka>, /zaawansowane oraz widok „Wszystkie”) odpowiadają 200;
- menu 7 grup po lewej (6 edytowalnych w sekcji Konfiguracja + Bezpieczniki tylko do odczytu w Strefie technicznej),
  obejmujące wszystkie 9 zakładek kodu;
- elementy z makiety: karty wyboru, grupy przycisków, przełączniki, chipy, zwijane „Ustawienia dodatkowe”,
  pasek zapisu przypięty do dołu, przełącznik „Jedna grupa / Wszystkie”;
- na ekranie nie ma podpisów pod opcjami (opisy ze schematu i sekcji siedzą w `data-tooltip`);
- na ekranie nie pojawiają się pola z makiety spoza schematu (np. waluta, układ PDF, Telegram, Ollama).
"""

from __future__ import annotations

import os
import re
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pomoc
from test_strona_ustawienia import BAZA, Podstawa

from automat import ikony
from automat import ustawienia_klucze as uk
from automat import ustawienia_widok as uw

GRUPY_MAKIETY = (
    "Profil i preferencje",
    "Szukanie i filtry",
    "Ocena i samodzielność",
    "Agent AI",
    "Wysyłka i konta",
    "Harmonogram i powiadomienia",
    "Bezpieczniki",
)


class _ZbieraczTooltipow(HTMLParser):
    """Zbiera wszystkie wartości atrybutów `data-tooltip` oraz widoczny tekst poza tagami i `<style>`."""

    def __init__(self):
        super().__init__()
        self.tooltips: list[str] = []
        self.widoczne: list[str] = []
        self._w_style = False
        self._w_script = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "style":
            self._w_style = True
        elif tag == "script":
            self._w_script = True
        if tip := a.get("data-tooltip"):
            self.tooltips.append(tip)

    def handle_endtag(self, tag):
        if tag == "style":
            self._w_style = False
        elif tag == "script":
            self._w_script = False

    def handle_data(self, data):
        if not self._w_style and not self._w_script:
            self.widoczne.append(data)


def _analizuj(html: str) -> tuple[list[str], str]:
    p = _ZbieraczTooltipow()
    p.feed(html)
    return p.tooltips, " ".join(" ".join(p.widoczne).split())


class TestNowyWygladUstawienia(Podstawa):
    def test_adresy_odpowiadaja_200_i_maja_menu_7_grup_z_9_zakladkami_i_bezpiecznikami(self):
        sciezki = ["ustawienia", *(f"ustawienia/{a}" for a, _, _ in uk.ZAKLADKI), "zaawansowane"]
        for sciezka in sciezki:
            with self.subTest(sciezka=sciezka):
                kod, html, _ = self.get(sciezka)
                self.assertEqual(kod, 200, sciezka)
                self.assertIn("settings-layout", html)
                nav = re.search(
                    r'<nav\b[^>]*id="settingsNav"[^>]*aria-label="Grupy ustawień"[^>]*>(.*?)</nav>',
                    html,
                    re.S,
                )
                self.assertIsNotNone(nav, f"brak lewego menu grup na {sciezka}")
                nav_html = nav.group(1)
                self.assertIn("Konfiguracja", nav_html)
                self.assertIn("Strefa techniczna", nav_html)
                self.assertIn("settings-nav-divider", nav_html)
                self.assertIn("Tylko odczyt", nav_html)
                for grupa in GRUPY_MAKIETY:
                    self.assertIn(grupa, nav_html, f"brak grupy {grupa} w menu na {sciezka}")
                self.assertNotIn("settings-nav-sub", nav_html)
                self.assertEqual(re.findall(r'data-group-id="([^"]+)"', nav_html), [
                    "profil", "szukanie", "ocena", "modele", "konta", "harmonogram", "bezpieczniki",
                ])

    def test_agent_ai_ma_karty_i_pasek_w_kolejnosci_makiety(self):
        kod, html, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        elementy = (
            "Dostawca modeli AI", 'class="conditional-block"', "Sprawdź połączenie",
            "Modele przypisane do etapów", "Odsiew i wybór ofert", "Pisanie i kontrola jakości CV",
            "Asystent i baza faktów", "Ustawienia dodatkowe", 'class="save-bar-anchor"', "Ostatni zapis:",
        )
        start = html.index('id="settingsContent"')
        for element in elementy:
            start = html.index(element, start)
        self.assertNotIn("Teraz używany", html)
        self.assertNotIn("Propozycje pytań", html)
        self.assertNotRegex(html, r'class="cv-btn-primary ust-zapisz"[^>]+ disabled')

    def test_cache_promptow_z_panelu_zmienia_zadanie_do_anthropic(self):
        from unittest.mock import patch
        from automat.konfiguracja import modele_z_pliku
        import model

        pola = self.formularz("modele")
        self.assertIn("model.cache_promptow", pola)
        pola["model.cache_promptow"] = ["0"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, html[:200])
        zapisane = modele_z_pliku(self.dir, ())
        odpowiedz = {"content": [{"type": "text", "text": "OK"}], "stop_reason": "end_turn"}
        with (
            patch.dict(model.USTAWIENIA),
            patch.object(model.model_api, "odczytaj_klucz", return_value="klucz-atrapa"),
            patch.object(model.model_api, "_wyslij", return_value=odpowiedz) as wyslij,
        ):
            model.skonfiguruj({**zapisane, "dostawca": "api", "klucz": "env:TEST_KLUCZ"})
            self.assertEqual(model.zapytaj_model("System", "Prompt", model="model-atrapa"), "OK")
        self.assertEqual(wyslij.call_args.args[1]["system"], [{"type": "text", "text": "System" + model.SUFIKS_JSON}])

    def test_zmiana_modelu_grupy_wplywa_na_wszystkie_jej_etapy(self):
        from automat.konfiguracja import modele_z_pliku
        pola = self.formularz("modele")
        pola["nadpisania.cv"] = ["claude-haiku-5-5"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, html)
        self.assertEqual(modele_z_pliku(self.dir, ("cv", "filtry"))["filtry"], "claude-haiku-5-5")

    def test_zapis_ukladu_z_panelu_zmienia_format_pdf(self):
        import runpy
        from types import SimpleNamespace
        from unittest.mock import patch

        from automat import konfiguracja, kroki_wyjscie
        pola = self.formularz("samodzielnosc")
        pola["potok.uklad_pdf"] = ["zwiezly"]
        kod, html, _ = self.post("ustawienia/samodzielnosc", pola)
        self.assertEqual(kod, 303, html[:200])
        kon = konfiguracja.wczytaj(str(self.plik("automat.toml")))
        kontekst = SimpleNamespace(kon=kon, kat=self.dir, dane={})
        self.plik("cv-dopasowane.pdf").touch()
        with (
            patch.object(kroki_wyjscie, "_pdf") as drukuj,
            patch.object(kroki_wyjscie.teczka, "strony_pdf", return_value=2),
            patch.object(kroki_wyjscie, "nazwy_wysylki", return_value={"cv": "cv.pdf", "list": ""}),
        ):
            kroki_wyjscie.krok_pdf(kontekst)
        drukuj.assert_called_once_with(kontekst, "cv-dopasowane.html", "cv-dopasowane.pdf", "--uklad", "zwiezly")
        renderuj = runpy.run_path("bin/zrob-pdf.py")["do_druku_html"]
        self.assertIn("font-size: 9.5pt", renderuj("<p>Treść CV</p>", "zwiezly"))
        self.assertNotIn("font-size: 9.5pt", renderuj("<p>Treść CV</p>", "ats"))

    def test_openai_wczytuje_z_panelu_wylacznie_wlasny_klucz(self):
        from unittest.mock import patch
        from automat.konfiguracja import modele_z_pliku
        from automat import katalog_modeli

        self.plik("openai.key").write_text("openai-proba")
        self.plik("anthropic.key").write_text("anthropic-proba")
        pola = self.formularz("modele")
        pola.update({
            "model.dostawca": ["openai"],
            "model.klucz": [f"plik:{self.plik('anthropic.key')}"],
            "model.klucz_openai": [f"plik:{self.plik('openai.key')}"],
        })
        katalog = katalog_modeli.Katalog()
        with patch.object(katalog_modeli, "KATALOG", katalog), patch.dict(
            katalog.zrodla, {"openai": lambda klucz: (("gpt-4.1", "GPT 4.1"),) if klucz == "openai-proba" else ()},
        ):
            kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, html[:200])
        zapisane = modele_z_pliku(self.dir, ())
        self.assertEqual(zapisane["dostawca"], "openai")
        self.assertEqual(zapisane["klucz"], f"plik:{self.plik('openai.key')}")

    def test_ollama_uzywa_adresu_z_panelu_i_odrzuca_zdalne(self):
        from unittest.mock import patch
        from automat import katalog_modeli
        from automat.konfiguracja import modele_z_pliku
        import model

        adres = "http://127.0.0.1:23456"
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["ollama"]
        pola["model.ollama_url"] = ["http://192.0.2.1:11434"]
        self.assertEqual(self.post("ustawienia/modele", pola)[0], 400)
        pola["model.ollama_url"] = [adres]
        katalog = katalog_modeli.Katalog()
        with patch.object(katalog_modeli, "KATALOG", katalog), patch.dict(
            katalog.zrodla, {"ollama": lambda url: (("qwen3:8b", "Qwen"),) if url == adres else ()},
        ):
            kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, html[:200])
        zapisane = modele_z_pliku(self.dir, ("cv",))
        with patch.dict(model.USTAWIENIA), patch.object(model.model_zgodny, "pytanie", return_value="OK") as pytaj:
            model.skonfiguruj(zapisane)
            self.assertEqual(model.zapytaj_model("System", "Prompt", model=zapisane["cv"]), "OK")
        self.assertEqual(pytaj.call_args.kwargs["ollama_url"], adres)

    def test_model_odczytu_pol_zapisuje_adres_i_limit_i_odrzuca_zdalne(self):
        import tomllib
        from odsiew.model_pol import klient

        pola = self.formularz("modele")
        self.assertIn("model_pol.adres", pola)
        pola["model_pol.adres"] = ["http://192.0.2.1:8904"]
        self.assertEqual(self.post("ustawienia/modele", pola)[0], 400)
        pola["model_pol.adres"] = ["http://127.0.0.1:9123"]
        pola["model_pol.limit_czasu_s"] = ["600"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, html[:200])
        plik = self.plik("modele.toml")
        self.assertEqual(tomllib.loads(plik.read_text(encoding="utf-8"))["model_pol"], {"adres": "http://127.0.0.1:9123", "limit_czasu_s": 600})
        self.assertEqual(klient.ustawienia(plik), {"adres": "http://127.0.0.1:9123", "limit_czasu_s": 600})

    def test_prog_z_karty_jakosci_trafia_do_konfiguracji_potoku(self):
        from automat import konfiguracja
        pola = self.formularz("samodzielnosc")
        pola["potok.prog_oceny"] = ["50"]
        kod, html, _ = self.post("ustawienia/samodzielnosc", pola)
        self.assertEqual(kod, 303, html[:200])
        self.assertEqual(konfiguracja.wczytaj(str(self.plik("automat.toml")))["potok"]["prog_oceny"], 50)

    def test_domyslna_grupa_to_ocena(self):
        kod, html, _ = self.get("ustawienia")
        self.assertEqual(kod, 200)
        self.assertRegex(html, r'class="settings-nav-btn active"[^>]+data-group-id="ocena"')
        start = html.index('id="settingsContent"')
        for tekst in (
            "Poziom samodzielności", "Limity i jakość CV", "Dzienny limit CV",
            "Próg oceny dopasowania", "Liczba stron CV", "Rundy poprawek po kontroli",
            "Układ graficzny PDF", "Ustawienia dodatkowe",
        ):
            start = html.index(tekst, start)

    def test_przelacznik_jedna_grupa_wszystkie_i_widok_wszystkich_7_grup(self):
        kod, html, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        self.assertIn("segmented-control", html)
        self.assertIn("Jedna grupa", html)
        self.assertIn("Wszystkie (7)", html)
        self.assertIn("widok=wszystkie", html)

        kod_all, html_all, _ = self.get("ustawienia/profil?widok=wszystkie")
        self.assertEqual(kod_all, 200)
        self.assertIn("all-mode-banner", html_all)
        self.assertIn("Wróć do jednej grupy", html_all)
        bloki = re.findall(r'class="settings-group-block" id="section-([^"]+)"', html_all)
        self.assertEqual(len(bloki), 7, f"widok Wszystkie powinien pokazywać 7 grup: {bloki}")
        # Zawiera pola z różnych grup i Bezpieczniki
        self.assertIn('name="imie"', html_all)
        self.assertIn('name="portale.linkedin.wlaczony"', html_all)
        self.assertIn('name="poziom"', html_all)
        self.assertIn('name="model.dostawca"', html_all)
        self.assertIn('name="poczta.wlaczona"', html_all)
        self.assertIn('name="harmonogram.tryb"', html_all)
        self.assertIn("Tylko do odczytu", html_all)

        # /zaawansowane?widok=wszystkie też działa
        kod_zaaw_all, html_zaaw_all, _ = self.get("zaawansowane?widok=wszystkie")
        self.assertEqual(kod_zaaw_all, 200)
        self.assertIn("all-mode-banner", html_zaaw_all)

    def test_jedna_grupa_pokazuje_wszystkie_swoje_formularze(self):
        for zakladki in (("szukanie", "filtry", "odsiew"), ("ocena",), ("samodzielnosc",)):
            for adres in zakladki:
                with self.subTest(adres=adres):
                    kod, html, _ = self.get(f"ustawienia/{adres}")
                    self.assertEqual(kod, 200)
                    for zakladka in zakladki:
                        wzor = rf'<form\b[^>]*action="ustawienia/{zakladka}"[^>]*class="ust-form"[^>]*>(.*?)</form>'
                        formularze = re.findall(wzor, html, re.S)
                        self.assertEqual(len(formularze), 1, zakladka)
                        self.assertIn('name="zapisz"', formularze[0])
                    self.assertIn('class="save-bar-anchor', html)
                    ids = re.findall(r'(?<![\w-])id="([^"]+)"', html)
                    self.assertEqual(len(ids), len(set(ids)))

    def test_elementy_makiety_karty_wyboru_przyciski_przelaczniki_chipy_zwijane_i_pasek_zapisu(self):
        # Samodzielność: karty wyboru poziomów, przełącznik, zwijane Ustawienia dodatkowe, przypięty pasek zapisu
        kod, html_sam, _ = self.get("ustawienia/samodzielnosc")
        self.assertEqual(kod, 200)
        self.assertIn("choice-grid-3", html_sam)
        self.assertIn("choice-card", html_sam)
        self.assertIn("choice-card locked", html_sam)
        self.assertIn("switch-card", html_sam)
        self.assertIn("collapsible-card", html_sam)
        self.assertIn("Ustawienia dodatkowe", html_sam)
        self.assertIn("save-bar-anchor", html_sam)
        self.assertIn("save-bar", html_sam)
        self.assertIn("Zapisz ustawienia", html_sam)
        self.assertIn("Odrzuć zmiany", html_sam)

        # Profil: karty wyboru trybu pracy, grupy przycisków, chipy, zwijane Ustawienia dodatkowe, pasek zapisu
        kod, html_prof, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        self.assertIn("choice-grid-3", html_prof)
        self.assertIn("opt-btn", html_prof)
        self.assertIn("tag-chip", html_prof)
        self.assertIn("chip-add-trigger", html_prof)
        self.assertIn("collapsible-card", html_prof)
        self.assertIn("save-bar-anchor", html_prof)

        # Agent AI: karty wyboru dostawcy z plakietkami
        kod, html_ai, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        self.assertIn("choice-grid-3", html_ai)
        self.assertIn("choice-card", html_ai)
        self.assertIn("static-badge", html_ai)
        self.assertIn("save-bar-anchor", html_ai)

        # Bezpieczniki: tylko do odczytu, bez formularza zapisu
        kod, html_bezp, _ = self.get("zaawansowane")
        self.assertEqual(kod, 200)
        self.assertIn("Bezpieczniki", html_bezp)
        self.assertIn("Tylko do odczytu", html_bezp)
        self.assertIn("fuse-list", html_bezp)
        self.assertIn("fuse-row", html_bezp)
        self.assertNotIn('name="zapisz"', html_bezp)

    def test_na_ekranie_nie_ma_podpisow_pod_opcjami_a_opisy_siedza_w_data_tooltip(self):
        sciezki = [*(f"ustawienia/{a}" for a, _, _ in uk.ZAKLADKI), "zaawansowane"]
        zakazane_klasy_opisow = (
            "ust-opis",
            "ust-sw-desc",
            "ust-poziom-desc",
            "ust-model-opis",
            "ust-model-wymaga",
            "form-hint",
        )
        for sciezka in sciezki:
            with self.subTest(sciezka=sciezka):
                kod, html, _ = self.get(sciezka)
                self.assertEqual(kod, 200)
                main_m = re.search(r'<main\b[^>]*id="cv-main"[^>]*>(.*?)</main>', html, re.S)
                self.assertIsNotNone(main_m)
                main_html = main_m.group(1)

                for kl in zakazane_klasy_opisow:
                    self.assertNotRegex(
                        main_html,
                        rf'class="[^"]*\b{re.escape(kl)}\b[^"]*"',
                        f"widoczny podpis klasy .{kl} na {sciezka}",
                    )

                tooltips, widoczne = _analizuj(main_html)
                self.assertTrue(tooltips, f"brak podpowiedzi data-tooltip na {sciezka}")
                self.assertIn("tip-indicator", main_html, f"brak ikony podpowiedzi .tip-indicator na {sciezka}")

                # Sprawdź, że opisy kluczy ze schematu (k.opis) siedzą w data-tooltip, a nie w widocznym tekście
                if sciezka.startswith("ustawienia/"):
                    adres = sciezka.split("/", 1)[1]
                    for k in uk.dla_zakladki(adres):
                        if not k.opis or k.nazwa in ("model.wysilek", "agent_oferty.prompt"):
                            continue
                        # W filtrach portali niektóre klucze mają opis z POMOC_SLOWA
                        w_tooltipach = any(k.opis in tip for tip in tooltips)
                        self.assertTrue(
                            w_tooltipach,
                            f"opis klucza {k.nazwa} nie trafił do data-tooltip na {sciezka}",
                        )
                        self.assertNotIn(
                            k.opis,
                            widoczne,
                            f"opis klucza {k.nazwa} stoi jako widoczny podpis na {sciezka}",
                        )

        # Na /zaawansowane powody bezpieczników też siedzą w data-tooltip, a nie jako widoczny tekst
        _, html_z, _ = self.get("zaawansowane")
        main_z = re.search(r'<main\b[^>]*id="cv-main"[^>]*>(.*?)</main>', html_z, re.S).group(1)
        tooltips_z, widoczne_z = _analizuj(main_z)
        self.assertTrue(any("Ścieżki ustala instalacja" in t for t in tooltips_z))
        self.assertNotIn("Ścieżki ustala instalacja", widoczne_z)

    def test_brak_pol_makiety_spoza_schematu_i_paska_podgladu(self):
        for adres, _, _ in uk.ZAKLADKI:
            _, html, _ = self.get(f"ustawienia/{adres}")
            self.assertNotIn("proto-bar", html)
            self.assertNotIn("Podgląd:", html)
            self.assertNotIn("Waluta i rozliczenie", html)
            self.assertNotIn("Powiadomienia przez Telegram", html)
            self.assertNotIn("Dołączaj klauzulę RODO", html)

    def test_widok_wszystkie_bez_duplikatow_id(self):
        kod, html, _ = self.get("ustawienia/modele?widok=wszystkie")
        self.assertEqual(kod, 200)
        ids = re.findall(r'\bid="([^"]+)"', html)
        duplikaty = {k: v for k, v in Counter(ids).items() if v > 1}
        self.assertEqual(duplikaty, {}, f"powtórzone atrybuty id w widoku Wszystkie: {duplikaty}")

    def test_bezpieczniki_nie_prowadza_do_edycji_kluczy_spoza_ekranu(self):
        kod, html, _ = self.get("zaawansowane")
        self.assertEqual(kod, 200)
        self.assertNotIn("Edytuj limity", html)

    def test_css_kontrast_kodu_mcp_i_zawijanie_plakietek_w_kartach(self):
        css = uw.USTAWIENIA_CSS
        # Reguła .ust-code-pre oraz .ust-code-pre code wymusza ciemny kolor tekstu na jasnym tle
        m_pre = re.search(r"\.ust-code-pre\s*\{([^}]*)\}", css)
        self.assertIsNotNone(m_pre, "brak reguły .ust-code-pre w ustawienia.css")
        self.assertRegex(m_pre.group(1), r"color\s*:\s*var\(--ink-1\)")
        m_code = re.search(r"\.ust-code-pre\s+code\s*\{([^}]*)\}", css)
        self.assertIsNotNone(m_code, "brak reguły .ust-code-pre code w ustawienia.css")
        self.assertRegex(m_code.group(1), r"color\s*:\s*var\(--ink-1\)")
        # Reguła plakietek w kartach wyboru wymusza zawijanie i ogranicza szerokość
        m_badge = re.search(r"\.choice-card\s+\.static-badge[^{]*\{([^}]*)\}", css)
        self.assertIsNotNone(m_badge, "brak reguły .choice-card .static-badge w ustawienia.css")
        self.assertIn("white-space: normal", m_badge.group(1))
        self.assertIn("max-width: 100%", m_badge.group(1))
        self.assertIn("min-width: 0", m_badge.group(1))

    def test_przegladarka_kontrast_kodu_mcp_i_brak_wylewania_plakietek_playwright(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            self.skipTest("Brak Playwright")
        with pomoc.katalog_tmp_chrome() as kat_tmp, sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                for alt in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
                    if Path(alt).is_file():
                        chromium = Path(alt)
                        break
            if not chromium.is_file():
                self.skipTest("Brak Chromium dla Playwright")
            try:
                browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            except Error as e:
                self.skipTest(str(e))
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                # 1. /ustawienia/samodzielnosc: polecenia w <pre class="ust-code-pre"> mają ciemny tekst na jasnym tle
                page.goto(f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/samodzielnosc", wait_until="networkidle")
                page.locator("#tab-samodzielnosc .collapsible-trigger").click()
                kody = page.evaluate("""() => Array.from(document.querySelectorAll('.ust-code-pre code')).map(el => {
                    const cs = getComputedStyle(el);
                    const bg = getComputedStyle(el.parentElement).backgroundColor;
                    const rgb = s => (s.match(/\\d+/g) || []).slice(0, 3).map(Number);
                    const lum = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
                    return { id: el.id, color: cs.color, bg, diff: Math.abs(lum(rgb(bg)) - lum(rgb(cs.color))) };
                })""")
                self.assertGreaterEqual(len(kody), 2, "oczekiwano poleceń MCP w .ust-code-pre")
                for k in kody:
                    self.assertGreater(k["diff"], 150, f"zbyt niski kontrast polecenia MCP: {k}")

                # 2. /ustawienia/modele: plakietki stanu mieszczą się w .choice-card, zero poziomego przewijania
                for szer in (1280, 1440, 1920):
                    page.set_viewport_size({"width": szer, "height": 900})
                    page.goto(f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/modele", wait_until="networkidle")
                    wynik = page.evaluate("""() => {
                        const hOverflow = document.documentElement.scrollWidth - window.innerWidth;
                        const wylewy = [];
                        document.querySelectorAll('.choice-card').forEach(card => {
                            const cr = card.getBoundingClientRect();
                            card.querySelectorAll('.static-badge').forEach(b => {
                                const br = b.getBoundingClientRect();
                                if (br.right > cr.right + 1) {
                                    wylewy.push({ text: b.textContent.trim(), over: Math.round(br.right - cr.right) });
                                }
                            });
                        });
                        return { hOverflow, wylewy };
                    }""")
                    self.assertLessEqual(wynik["hOverflow"], 0, f"poziome przewijanie na /ustawienia/modele przy {szer}px: {wynik}")
                    self.assertEqual(wynik["wylewy"], [], f"plakietki wychodzą poza .choice-card przy {szer}px: {wynik}")

                abonamenty = page.locator(".ust-ai-abonamenty")
                self.assertTrue(abonamenty.locator("summary").is_visible())
                self.assertTrue(abonamenty.locator('[value="claude-cli"]').is_checked())
                self.assertTrue(abonamenty.locator('[data-dostawca="claude-cli"]').is_visible())
                self.assertTrue(page.locator(".ust-zapisz").is_disabled())

                bez_js = browser.new_page(java_script_enabled=False)
                adres_ai = f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/modele"
                bez_js.goto(adres_ai)
                for dostawca in ("openai", "claude-cli"):
                    kafel = bez_js.locator(f'[data-dostawca="{dostawca}"]')
                    if not kafel.is_visible():
                        bez_js.locator(".ust-ai-abonamenty summary").click()
                    kafel.locator(".choice-title").click()
                    if dostawca == "openai":
                        bez_js.locator('input[name="model.klucz_openai"]').fill("env:CV107_TEST_KEY")
                    with bez_js.expect_response(lambda r: r.request.method == "POST" and r.url == adres_ai) as zapis:
                        bez_js.locator(".ust-zapisz").click()
                    self.assertEqual(zapis.value.status, 303)
                    bez_js.goto(adres_ai)
                    self.assertTrue(kafel.locator("input").is_checked())
                bez_js.close()

                page.set_viewport_size({"width": 1440, "height": 1100})
                page.goto(f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/samodzielnosc", wait_until="networkidle")
                wiersz = page.locator('.control-row[data-pole="limit_cv_dziennie"]')
                etykieta = wiersz.locator("label")
                self.assertIn("Dzienny limit CV", etykieta.inner_text())
                self.assertTrue(etykieta.locator(".tip-indicator").is_visible())
                self.assertTrue(wiersz.get_attribute("data-tooltip"))
                self.assertEqual(wiersz.locator(".stepper-unit").inner_text(), "CV / dzień")
                lewa = etykieta.bounding_box()
                prawa = wiersz.locator(".ust-stepper").bounding_box()
                self.assertLess(lewa["x"] + lewa["width"], prawa["x"])
                self.assertAlmostEqual(lewa["y"] + lewa["height"] / 2, prawa["y"] + prawa["height"] / 2, delta=2)
                self.assertTrue(page.locator('.control-row').filter(has_text="Liczba stron CV")
                                .locator(".tip-indicator").is_visible())
                canvas = page.locator(".cv-canvas").bounding_box()
                siatka = page.locator(".settings-layout").bounding_box()
                pasek = page.locator(".save-bar").bounding_box()
                self.assertAlmostEqual(pasek["x"], siatka["x"], delta=1)
                self.assertAlmostEqual(pasek["width"], siatka["width"], delta=1)
                self.assertAlmostEqual(canvas["y"] + canvas["height"] - pasek["y"] - pasek["height"], 24, delta=1)

                # Akcje w bloku połączenia działają na masce i na roboczej wartości pola.
                self.plik("modele.toml").write_text(
                    '[model]\ndostawca = "api"\nmodel = "default"\nklucz = "env:CV107_TEST_KEY"\n',
                )
                page.goto(f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/modele", wait_until="networkidle")
                klucz = page.locator('input[name="model.klucz"]')
                self.assertEqual(klucz.get_attribute("type"), "password")
                page.locator('[data-ust-ai-klucz="api"] [data-ust-klucz-pokaz]').click()
                self.assertEqual(klucz.get_attribute("type"), "text")
                page.locator('[data-ust-ai-klucz="api"] [data-ust-klucz-wyczysc]').click()
                self.assertEqual(klucz.input_value(), "")
                self.assertTrue(page.locator(".ust-zapisz").is_enabled())
                page.locator("[data-ust-odrzuc]").click()
                self.assertEqual(klucz.input_value(), "env:CV107_TEST_KEY")
                self.assertTrue(page.locator(".ust-zapisz").is_disabled())

                # 3. /ustawienia/profil: Odrzuć zmiany jest wyłączone bez zmian i cofa niezapisany tekst bez autozapisu
                page.set_viewport_size({"width": 1280, "height": 900})
                page.goto(f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/profil", wait_until="networkidle")
                odrzuc = page.locator("[data-ust-odrzuc]")
                self.assertTrue(odrzuc.is_disabled(), "Odrzuć zmiany powinno być nieaktywne, gdy nie ma zmian")
                pole_imie = page.locator('input[name="imie"]')
                przed_imie = pole_imie.input_value()
                pole_imie.click()
                page.keyboard.type("Tymczasowe")
                self.assertFalse(odrzuc.is_disabled(), "Odrzuć zmiany powinno uaktywnić się po edycji pola")
                odrzuc.click()
                self.assertEqual(pole_imie.input_value(), przed_imie)
                self.assertTrue(odrzuc.is_disabled())
                page.reload(wait_until="networkidle")
                self.assertEqual(page.locator('input[name="imie"]').input_value(), przed_imie)

                adres_wszystkich = f"http://127.0.0.1:{self.port}{BAZA}/ustawienia/modele?widok=wszystkie"
                page.goto(adres_wszystkich, wait_until="networkidle")
                page.locator('[data-ust-filtr-zrodlo="linkedin"]').click()
                self.assertTrue(page.locator('[data-ust-filtr-panel="linkedin"]').is_visible())
                self.assertEqual(page.url, adres_wszystkich)
                page.close()
            finally:
                browser.close()

    def test_wspolne_kontrolki_niezmienione_dla_kreatora(self):
        import inspect

        from automat import ustawienia_kontrolki as ctl
        from automat import ustawienia_kontrolki_wybor as ctl_w

        # Zgodność z kreatorem (cv-match-96): 3-elementowe krotki POZIOMY_OPIS i TRYBY_OPIS oraz oryginalne podpisy
        for pozycja in ctl_w.POZIOMY_OPIS:
            self.assertEqual(len(pozycja), 3, f"POZIOMY_OPIS musi mieć 3 pola dla kreatora: {pozycja}")
        for pozycja in ctl_w.TRYBY_OPIS:
            self.assertEqual(len(pozycja), 3, f"TRYBY_OPIS musi mieć 3 pola dla kreatora: {pozycja}")
        self.assertNotIn("ton", inspect.signature(ctl.chipy_lista).parameters)
        self.assertNotIn("ton", inspect.signature(ctl._chipy_html).parameters)

        # Oryginalny HTML wspólnych kontrolek (bez przerabiania wspólnego modułu)
        k_poz = uk.po_nazwie()["poziom"]
        html_poz = ctl.poziom_kafle(k_poz, 1)
        self.assertIn("ust-poziom-desc", html_poz)
        k_imie = uk.po_nazwie()["imie"]
        html_imie = ctl.pole(k_imie, "Jan")
        if k_imie.opis:
            self.assertIn("ust-opis", html_imie)

    @staticmethod
    def _karty_poziomow(html: str) -> list[str]:
        m = re.search(
            r'<div class="ust-poziom-wrap"[^>]*>\s*<div class="ust-grid-3 choice-grid-3">(.*?)</div>\s*<div class="ust-btn-row"',
            html,
            re.S,
        )
        assert m is not None, "brak kontenera kart poziomu samodzielności"
        return [cz for cz in re.split(r'(?=<(?:label|div) class="ust-tile ust-tile-poziom\b)', m.group(1)) if cz.strip()]

    def test_plakietki_poziomow_samodzielnosci_zgodne_z_makieta(self):
        kod, html, _ = self.get("ustawienia/samodzielnosc")
        self.assertEqual(kod, 200)
        karty = self._karty_poziomow(html)
        self.assertEqual(len(karty), 3, "oczekiwano 3 kart poziomu samodzielności")

        # Poziom 1: szara plakietka „Pełna kontrola” bez nieprawdziwego napisu o braku kosztów
        self.assertIn("Poziom 1", karty[0])
        self.assertIn('<span class="static-badge gray">Pełna kontrola</span>', karty[0])
        self.assertNotIn("Bez kosztów", karty[0])
        self.assertNotIn("badge-dot", karty[0])

        # Poziom 2: zielona plakietka „Zalecany” z kropką (zgodna z makietą)
        self.assertIn("Poziom 2", karty[1])
        self.assertIn('<span class="static-badge green"><span class="badge-dot" aria-hidden="true"></span>Zalecany</span>', karty[1])
        self.assertNotIn("Płatny model", karty[1])

        # Poziom 3 (domyślnie zablokowany): szara plakietka „Zablokowany” z ikoną kłódki
        self.assertIn("Poziom 3", karty[2])
        self.assertIn("choice-card locked", karty[2])
        self.assertIn('aria-disabled="true"', karty[2])
        self.assertIn("static-badge gray", karty[2])
        self.assertIn("Zablokowany", karty[2])
        self.assertIn(ikony.SCIEZKI["lock"], karty[2])
        self.assertNotIn("Wymaga zgody na piśmie", karty[2])

        # Gdy poziom 3 ustawiono poza ekranem w pliku konfiguracyjnym, karta pokazuje stan z pliku
        sciezka_a = self.plik("automat.toml")
        tresc = sciezka_a.read_text(encoding="utf-8")
        sciezka_a.write_text(re.sub(r"(?m)^poziom\s*=\s*\d+", "poziom = 3", tresc), encoding="utf-8")
        kod3, html3, _ = self.get("ustawienia/samodzielnosc")
        self.assertEqual(kod3, 200)
        karty3 = self._karty_poziomow(html3)
        self.assertEqual(len(karty3), 3)
        self.assertNotIn("choice-card locked", karty3[2])
        self.assertIn("static-badge amber", karty3[2])
        self.assertIn("Ustawione poza tym ekranem", karty3[2])

    def test_karty_trybu_pracy_bez_wymyslonych_opisow(self):
        kod, html, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        kafle = re.findall(r'<label class="ust-tile ust-tile-tryb[^"]*"[^>]*>.*?</label>', html, re.S)
        self.assertEqual(len(kafle), 3, "oczekiwano 3 kart trybu pracy")
        for kafel in kafle:
            self.assertNotIn("data-tooltip=", kafel)
            self.assertNotIn("tip-indicator", kafel)
        self.assertNotIn("Praca w 100% zdalna.", html)
        self.assertNotIn("Praca mieszana: częściowo zdalna", html)
        self.assertNotIn("Praca stacjonarna w siedzibie firmy.", html)


if __name__ == "__main__":
    unittest.main()
