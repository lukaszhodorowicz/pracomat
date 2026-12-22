"""Testy wspólnej ramy panelu: moduł ikon Tabler Icons, brak arkusza Tablera, pokrycie klas w CSS, adresy GET i brak sieci."""

import http.client
import json
import os
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import pomoc
import pomoc_oferty
import pomoc_panel
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle
from test_panel_oferty_dzis import warszawa
from test_panel_strony import TOKEN

from automat import baza_czytaj as bc
from automat import serwer_strony as sv

# Nazwa usuniętego arkusza składana z kawałków, żeby grep po repozytorium dawał zero.
ARKUSZ_TABLER = "tabler" + ".min.css"
_RX_KLASA_TABLER = re.compile(
    r"^(?:modal(?:-[a-z0-9-]+)?|d-print-none|d-flex|d-inline|flex-column|flex-wrap|"
    r"align-items-center|justify-content-between|gap-[0-9]+|column-gap-[0-9]+|"
    r"m-0|mb-[0-9]+|mt-[0-9]+|me-auto|p-0|p-[0-9]+|pt-[0-9]+|w-100|"
    r"spinner-border(?:-sm)?|status-dot(?:-animated)?|status-(?:green|yellow)|"
    r"btn(?:-(?:primary|danger|ghost-danger|ghost-secondary|outline-secondary|sm|icon|list|close|group))?|"
    r"card(?:-(?:header|body|title|footer|actions))?|page-pretitle|"
    r"alert(?:-(?:secondary|warning|danger|info|success))?|badge|"
    r"bg-(?:azure|blue|green|purple|red|secondary|yellow)-lt|bg-blue|"
    r"form-(?:label|control|select|check|check-input|check-label|switch|range)|"
    r"input-group|input-icon(?:-addon)?|list-group(?:-(?:flush|item))?|"
    r"table(?:-(?:sm|vcenter|responsive))?|progress(?:-(?:bar|sm))?|"
    r"avatar(?:-xs)?|rounded(?:-circle)?|border(?:-top)?|"
    r"fs-1|fw-(?:bold|semibold)|small|text-(?:secondary|orange|end)|"
    r"user-select-all|visually-hidden|disabled|icon)$"
)


def _klasy_w_css(tekst_css: str) -> set[str]:
    """Wyciąga nazwy klas CSS z selektorów arkusza (z pominięciem komentarzy i wartości deklaracji)."""
    bez_kom = re.sub(r"/\*.*?\*/", "", tekst_css, flags=re.S)
    klasy: set[str] = set()
    stos: list[str] = []
    bufor: list[str] = []
    for zn in bez_kom:
        if zn == "{":
            naglowek = "".join(bufor).strip()
            bufor = []
            if naglowek.startswith("@"):
                stos.append("at")
            else:
                stos.append("regula")
                for m in re.finditer(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)", naglowek):
                    klasy.add(m.group(1))
        elif zn == "}":
            bufor = []
            if stos:
                stos.pop()
        elif zn == ";":
            bufor = []
        else:
            bufor.append(zn)
    return klasy

WYMAGANE_IKONY = (
    "sun",
    "briefcase",
    "send",
    "file-cv",
    "settings",
    "search",
    "star",
    "map-pin",
    "cash",
    "sparkles",
    "message-question",
    "x",
    "check",
    "external-link",
    "pencil",
    "download",
    "upload",
    "plus",
    "eye",
    "building",
    "mail",
    "shield-check",
    "alert-triangle",
    "refresh",
    "calendar",
    "clock",
    "user",
    "adjustments",
    "cpu",
    "world",
    "calendar-time",
    "list-check",
    "chevron-right",
    "player-play",
)

MENU_ETYKIETY = (
    "Do zrobienia",
    "Oferty",
    "Wysłane",
    "Moje CV",
    "Automat",
    "Ustawienia",
)


class TestIkony(unittest.TestCase):
    def test_kazda_wymagana_ikona_zwraca_poprawny_svg(self):
        from automat import ikony

        for nazwa in WYMAGANE_IKONY:
            with self.subTest(nazwa=nazwa):
                svg = ikony.ikona(nazwa)
                self.assertIn("<svg", svg)
                self.assertIn('aria-hidden="true"', svg)
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                self.assertEqual(root.attrib.get("aria-hidden"), "true")
                self.assertEqual(root.attrib.get("viewBox"), "0 0 24 24")
                self.assertEqual(root.attrib.get("fill"), "none")
                self.assertEqual(root.attrib.get("stroke"), "currentColor")
                self.assertEqual(root.attrib.get("width"), "20")
                self.assertEqual(root.attrib.get("height"), "20")
                self.assertGreaterEqual(len(list(root)), 1, "ikona musi mieć ścieżki")

    def test_rozmiar_ikony_zmienia_wymiary(self):
        from automat import ikony

        root = ET.fromstring(ikony.ikona("message-question", 16))
        self.assertEqual(root.attrib.get("width"), "16")
        self.assertEqual(root.attrib.get("height"), "16")

    def test_nieznana_ikona_rzuca_keyerror(self):
        from automat import ikony

        with self.assertRaises(KeyError):
            ikony.ikona("nie-ma-takiej-ikony")


class TestRamaMenuPlakietki(unittest.TestCase):
    def test_menu_pokazuje_niezerowe_liczniki_i_ukrywa_zerowe(self):
        from automat import rama

        html = rama.strona_html("Tytuł", "pulpit", "<p>x</p>", "tok", liczniki={"pulpit": 4, "wyslane": 2, "baza": 3})
        self.assertRegex(html, r'<span class="cv-nav-badge">4</span>.*?<span>Do zrobienia</span>')
        self.assertRegex(html, r'<span class="cv-nav-badge subtle">2</span>.*?<span>Wysłane</span>')
        self.assertRegex(html, r'<span class="cv-nav-badge warn"[^>]*>3</span>.*?<span>Moje CV</span>')
        oferty_link = re.search(r'<a\b[^>]*href="oferty"[^>]*>.*?</a>', html, re.S)
        self.assertIsNotNone(oferty_link)
        self.assertNotIn("cv-nav-badge", oferty_link.group(0))

        pusty = rama.strona_html("Tytuł", "pulpit", "<p>x</p>", "tok", liczniki={"pulpit": 0, "wyslane": 0, "baza": 0})
        nav = re.search(r'<nav\b[^>]*aria-label="Główne"[^>]*>(.*?)</nav>', pusty, re.S)
        self.assertIsNotNone(nav)
        self.assertNotIn("cv-nav-badge", nav.group(1))


class TestTablerZasoby(unittest.TestCase):
    def test_brak_arkusza_tabler_i_zostaje_licencja_ikon(self):
        kat = pomoc.KORZEN / "automat"
        css_plik = kat / ARKUSZ_TABLER
        self.assertFalse(css_plik.exists(), f"plik automat/{ARKUSZ_TABLER} powinien zostać usunięty")

        licencja = kat / "tabler.LICENSE.txt"
        self.assertTrue(licencja.is_file(), "brak pliku licencji MIT dla Tabler Icons w automat/")
        tekst_lic = licencja.read_text(encoding="utf-8")
        self.assertIn("MIT", tekst_lic)
        self.assertIn("Tabler Icons", tekst_lic)
        self.assertNotIn("@tabler/core", tekst_lic)

        # Żaden plik w automat/ ani tests/ nie może zawierać odwołania do usuniętego arkusza
        for katalog in ("automat", "tests"):
            for plik in sorted((pomoc.KORZEN / katalog).rglob("*")):
                if not plik.is_file() or plik.suffix == ".pyc" or "__pycache__" in plik.parts:
                    continue
                self.assertNotIn(
                    ARKUSZ_TABLER,
                    plik.read_text(encoding="utf-8", errors="replace"),
                    f"{plik.relative_to(pomoc.KORZEN)} nadal zawiera nazwę usuniętego arkusza",
                )

    def test_klasy_po_tablerze_uzyte_w_kodzie_maja_reguly_w_arkuszach_projektu(self):
        kat = pomoc.KORZEN / "automat"
        klasy_css: set[str] = set()
        for css_plik in sorted(kat.glob("*.css")):
            tresc = css_plik.read_text(encoding="utf-8")
            self.assertNotIn("--tblr-", tresc, f"{css_plik.name} nadal używa zmiennej --tblr-*")
            klasy_css |= _klasy_w_css(tresc)

        klasy_wyglad = _klasy_w_css((kat / "wyglad.css").read_text(encoding="utf-8"))
        wymagane_wspolne = (
            "modal",
            "modal-dialog",
            "modal-dialog-centered",
            "modal-content",
            "modal-header",
            "modal-title",
            "modal-body",
            "modal-footer",
            "btn-close",
            "d-print-none",
            "spinner-border",
            "spinner-border-sm",
            "status-dot",
            "status-dot-animated",
            "status-green",
            "status-yellow",
            "btn",
            "btn-primary",
            "btn-danger",
            "btn-ghost-danger",
            "btn-sm",
            "btn-group",
            "card",
            "card-header",
            "card-body",
            "card-title",
            "card-footer",
            "card-actions",
            "page-pretitle",
            "icon",
        )
        wyglad_css = (kat / "wyglad.css").read_text(encoding="utf-8")
        for klasa in wymagane_wspolne:
            self.assertIn(klasa, klasy_wyglad, f"brak reguły .{klasa} w automat/wyglad.css")
        self.assertRegex(
            wyglad_css,
            r"\.card-header\s+\.card-title\s*\{[^}]*margin:\s*0\b",
            "tytuł karty w .card-header powinien zerować margines jak w Tablerze",
        )
        self.assertRegex(
            wyglad_css,
            r"\.btn-group\s*>\s*\.btn\s*\{[^}]*flex:\s*1\s+1\s+auto\b",
            "przyciski w .btn-group powinny rozciągać się jak w Tablerze (.btn-group.w-100)",
        )
        self.assertRegex(
            wyglad_css,
            r"\.input-icon\s*>\s*\.form-control:not\(:first-child\)[^{]*\{[^}]*padding-left:",
            "pole w .input-icon po ikonie powinno mieć lewy odstęp na ikonę",
        )
        self.assertRegex(
            wyglad_css,
            r"\.floating-tooltip\.visible\s*\{[^}]*visibility\s+0s\b",
            "pokazanie .floating-tooltip.visible powinno natychmiast odsłaniać visibility (bez opóźnienia przejścia)",
        )

        rx_class = re.compile(r'class\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
        uzyte: dict[str, set[str]] = {}
        for py in sorted(kat.glob("*.py")):
            tekst = py.read_text(encoding="utf-8")
            for m in rx_class.finditer(tekst):
                wartosc = m.group(1) if m.group(1) is not None else m.group(2)
                for tok in re.sub(r"\{[^}]*\}", " ", wartosc).split():
                    if _RX_KLASA_TABLER.match(tok):
                        uzyte.setdefault(tok, set()).add(py.name)

        self.assertTrue(uzyte, "skan klas w automat/*.py nie znalazł żadnej klasy")
        brakujace = {k: sorted(pliki) for k, pliki in sorted(uzyte.items()) if k not in klasy_css}
        self.assertEqual(brakujace, {}, f"klasy użyte w automat/*.py bez reguły w automat/*.css: {brakujace}")


class DanePelnegoPanelu(unittest.TestCase):
    """Dane potrzebne, by każdy adres GET ze spisu 1.1 odpowiedział."""

    API_TOKEN = "api-token-testowy-123456"

    def setUp(self):
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        self.kon, s, _ = pomoc_panel.swiat(self.kat)
        s.zamknij()
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())

        self.dane = self.kat / "dane"
        shutil.copytree(pomoc.KORZEN / "dane" / "przyklad", self.dane)
        self.kon.dane["sciezki"]["dane"] = str(self.dane)
        self.kon.dane.setdefault("wysylka", {})["api_token"] = self.API_TOKEN

        # Konfiguracja dla ustawień i kreatora
        for nazwa in ("automat.toml", "czujka.toml", "kandydat.toml", "systemy.toml", "modele.toml", "odsiew.toml"):
            cel = self.kat / nazwa
            if not cel.exists():
                shutil.copy(pomoc.KORZEN / "config" / "przyklad" / nazwa, cel)
        self.kon.plik = str(self.kat / "automat.toml")

        self.wpisy = bc.wpisy(self.dane)
        self.assertTrue(self.wpisy, "dane/przyklad muszą zawierać fakty do testu /baza/popraw i /baza/usun")
        self.skrot = self.wpisy[0]["skrot"]
        self.temat = Path(self.wpisy[0]["plik"]).stem
        self.katalog_dowodu = next((self.kat / "wyniki").glob("*/_wysylka/*")).name


class SwiatPelny(DanePelnegoPanelu):
    def setUp(self):
        super().setUp()
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def get(self, sciezka: str, naglowki: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", sciezka, headers=naglowki or {})
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read()

    def get_panel(self, sciezka: str, naglowki: dict | None = None):
        return self.get(f"/{TOKEN}/{sciezka}", naglowki)


class TestRamaWszystkieAdresyGet(SwiatPelny):
    def _ekrany_html(self) -> tuple[str, ...]:
        """Wszystkie ekrany HTML z sekcji 1.1 spisu panelu (G02-G21)."""
        return (
            "",  # G02 /
            "oferty",  # G03 /oferty
            "oferty?dzien=dzis",  # G03 /oferty?dzien=dzis
            "wyslane",  # G04 /wyslane
            "oferta/625/101",  # G05 /oferta/<tab>/<wiersz>
            "dziennik",  # G06 /dziennik
            "dziennik?okno=dzis",  # G06
            "dziennik?okno=7",  # G06
            "dziennik?okno=30",  # G06
            "baza",  # G07 /baza
            f"baza/fakty/{self.temat}",  # G08 /baza/fakty/<temat>
            "baza/cv",  # G09 /baza/cv
            "baza/wklej",  # G10 /baza/wklej
            f"baza/popraw?skrot={self.skrot}",  # G11 /baza/popraw
            f"baza/usun?skrot={self.skrot}",  # G12 /baza/usun
            "baza/rozmowa",  # G13 /baza/rozmowa
            "baza/pytania",  # G14 /baza/pytania
            "ustawienia",  # G15 /ustawienia
            "ustawienia/profil",  # G16
            "ustawienia/szukanie",  # G16
            "ustawienia/ocena",  # G16
            "ustawienia/samodzielnosc",  # G16
            "ustawienia/modele",  # G16
            "ustawienia/konta",  # G16
            "ustawienia/harmonogram",  # G16
            "zaawansowane",  # G17 /zaawansowane
            "start",  # G18 /start
            "start/1",  # G19
            "start/2",  # G19
            "start/3",  # G19
            "start/4",  # G19
            "start/6",  # G19
            "start/7",  # G19
            "start/5",  # G20 /start/5
            "start/5/rozmowa/1",  # G21 /start/5/rozmowa/<n>
        )

    def test_kazdy_ekran_get_odpowiada_200_bez_arkusza_tabler_i_ma_menu_bez_sieci(self):
        kod, _, dzis = self.get_panel("")
        self.assertEqual(kod, 200)
        zadania = re.findall(rb'data-zadania="[^"]+" data-liczba="(\d+)"', dzis)
        suma_dzis = sum(map(int, zadania))
        self.assertGreater(suma_dzis, 0)
        for sciezka in self._ekrany_html():
            with self.subTest(sciezka=sciezka or "/"):
                kod, nag, dane = self.get_panel(sciezka)
                self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
                html = dane.decode("utf-8")

                # Brak arkusza Tablera; wczytywany jest lokalny arkusz nowego wyglądu
                self.assertNotIn(ARKUSZ_TABLER, html)
                self.assertIn('<link rel="stylesheet" href="wyglad.css">', html)
                self.assertIn("style-src 'self'", nag.get("Content-Security-Policy", ""))

                # Żadna strona nie wczytuje niczego z sieci w <link> ani <script>
                for tag in re.findall(r"<(?:link|script)\b[^>]*>", html, re.I):
                    self.assertNotIn("http://", tag.lower(), tag)
                    self.assertNotIn("https://", tag.lower(), tag)

                # Kreator (/start*) ma skupioną ramę bez menu bocznego; reszta ekranów ma menu główne
                if sciezka == "start" or sciezka.startswith("start/"):
                    self.assertNotIn('aria-label="Główne"', html)
                    self.assertIn("onboarding-shell", html)
                    self.assertIn("Pracomat", html)
                    continue

                # Menu główne, ikoną przy każdym, aktywnym podświetleniem i licznikiem przy Dziś
                nav = re.search(r'<nav\b[^>]*aria-label="Główne"[^>]*>(.*?)</nav>', html, re.S)
                self.assertIsNotNone(nav, "brak <nav aria-label='Główne'>")
                linki = re.findall(r"<a\b[^>]*>.*?</a>", nav.group(1), re.S)
                self.assertEqual(len(linki), len(MENU_ETYKIETY))
                etykiety = [
                    re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\b\d+\b", " ", a)).strip()
                    for a in linki
                ]
                self.assertEqual(tuple(etykiety), MENU_ETYKIETY)
                for a in linki:
                    self.assertIn("<svg", a, f"pozycja menu bez ikony: {a}")
                aktywne = [a for a in linki if 'aria-current="page"' in a]
                self.assertEqual(len(aktywne), 1, f"dokładnie 1 aktywny punkt menu: {sciezka}")
                self.assertIn("active", aktywne[0])
                self.assertIn(f'<span class="cv-nav-badge">{suma_dzis}</span>', linki[0])
                self.assertIn('<span class="cv-nav-badge subtle">1</span>', linki[2])

                # Wspólna rama (bez napisu „CV Match”) i kropka stanu przy „Automat”
                self.assertNotIn("CV Match", html)
                self.assertIn("nav-status-dot", linki[4])

    def test_serwer_zwraca_404_dla_usunietego_arkusza_tabler(self):
        self.assertEqual(self.get_panel(ARKUSZ_TABLER)[0], 404)
        self.assertEqual(self.get(f"/zly-token/{ARKUSZ_TABLER}")[0], 404)
        self.assertEqual(self.get_panel(f"{ARKUSZ_TABLER}/x")[0], 404)

    def test_pozostale_adresy_get_ze_spisu_1_1_dzialaja(self):
        # G01 przekierowanie bez ukośnika
        kod, nag, _ = self.get(f"/{TOKEN}")
        self.assertEqual(kod, 303)
        self.assertEqual(nag.get("Location"), f"/{TOKEN}/")
        # G22 plik harmonogramu
        self.assertEqual(self.get_panel("start/6/plik/cv-match-cykl.timer")[0], 200)
        # G23 dokument teczki
        self.assertEqual(self.get_panel("teczka/625/101/raport.html")[0], 200)
        # G24 zdjęcie z wysyłki
        self.assertEqual(
            self.get_panel(f"teczka/625/103/_wysylka/{self.katalog_dowodu}/zrzut-po.png")[0],
            200,
        )
        # G25, G26 API
        auth = {"Authorization": f"Bearer {self.API_TOKEN}"}
        self.assertEqual(self.get_panel("api/wysylki", auth)[0], 200)
        self.assertEqual(self.get_panel("api/do-potwierdzenia", auth)[0], 200)

class TestOdswiezaniePaska(DanePelnegoPanelu):
    def test_odswiezanie_paska_stanu_dziala_w_jednej_ramie(self):
        from pomoc_serwer import get_w_pamieci
        cykl_id = "2026-11-08T13:00:00+00:00"
        (self.kat / "cykl.lock").write_text(f"{os.getpid()}\n{cykl_id}\n", encoding="utf-8")
        ekrany_z_paskiem = (
            ("", "fragment/pasek"),
            ("oferty", "fragment/pasek/oferty"),
            ("dziennik", "fragment/pasek/dziennik"),
        )
        for sciezka, trasa in ekrany_z_paskiem:
            kod, _, dane = get_w_pamieci(self.kon, f"/{TOKEN}/{sciezka}")
            self.assertEqual(kod, 200, sciezka)
            html = dane.decode("utf-8")
            self.assertIn(f'data-odswiez="{trasa}" data-co="60"', html, sciezka)
            self.assertIn('<script src="panel.js" defer></script>', html, sciezka)
        for sciezka in ("ustawienia/modele", "oferta/625/101", "wyslane", "baza"):
            kod, _, dane = get_w_pamieci(self.kon, f"/{TOKEN}/{sciezka}")
            self.assertEqual(kod, 200, sciezka)
            html = dane.decode("utf-8")
            self.assertNotIn("fragment/pasek", html, sciezka)
            self.assertNotIn("cv-cykl", html, sciezka)
        kod, nag, dane = get_w_pamieci(self.kon, f"/{TOKEN}/fragment/pasek")
        self.assertEqual(kod, 200)
        self.assertEqual(nag.get("Content-Type"), "application/json; charset=utf-8")
        odp = json.loads(dane)
        self.assertTrue(odp["dalej"])
        self.assertIn("Pobrane 0, sprawdzone 0, z procentem 0", odp["html"])
        self.assertIn("status-dot-animated", odp["html"])
        self.assertNotIn("<header", odp["html"])


if __name__ == "__main__":
    unittest.main()
