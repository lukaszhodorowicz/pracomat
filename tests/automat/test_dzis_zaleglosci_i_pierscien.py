"""Testy zmian na stronie głównej `/` (cv-match-213): górne zaległości, pierścień w szybkich pytaniach, plakietka CV i klasy linków."""

from __future__ import annotations

import datetime
import os
import re
import shutil
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import pomoc
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle

from automat import (
    dzis_ekran,
    dzis_karta,
    dzis_ocena,
    dzis_zaleglosci,
    ponow_triaz_panel,
    rozstrzygniecia as roz,
    serwer_strony as sv,
    stan as st,
    strona,
    teczka,
)
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew.nieocenione import NIEOCENIONA, POWOD as POWOD_NIEOC

TOKEN = "tajny-token-dzis-213-testowy"
DZIS = datetime.date(2026, 12, 15)


class _LinkiBezKlasy(HTMLParser):
    """Zbiera wszystkie znaczniki `<a>` bez niepustego atrybutu `class`."""

    def __init__(self) -> None:
        super().__init__()
        self.bez_klasy: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        a = dict(attrs)
        if not (a.get("class") or "").strip():
            self.bez_klasy.append(a)


def _linki_bez_klasy(html: str) -> list[dict[str, str | None]]:
    p = _LinkiBezKlasy()
    p.feed(html)
    p.close()
    return p.bez_klasy


def _oferta(
    id_: int,
    tytul: str,
    firma: str,
    *,
    pobrano: str = "2026-12-15T08:00:00+01:00",
    ocena: str = "88%",
    triaz: str = "KANDYDAT",
    lokalizacja: str = "Zdalnie",
    powod_odsiewu: str = "Dobre dopasowanie do profilu.",
) -> dict:
    return {
        "id": id_,
        "tytul": tytul,
        "firma": firma,
        "industry": "SaaS",
        "employment_type": "B2B",
        "seniority": "Senior",
        "lokalizacja": lokalizacja,
        "work_mode": "Zdalnie",
        "salary": "18 000 – 22 000 zł",
        "zrodlo": "czujka:nofluffjobs",
        "pobrano": pobrano,
        "posted": pobrano[:10],
        "url": f"https://example.test/oferta/{id_}",
        "kanal_url": f"https://example.test/aplikuj/{id_}",
        "triaz": triaz,
        "ocena": ocena,
        "powod_odsiewu": powod_odsiewu,
        "opis": "Pełny opis zmyślonej oferty testowej.",
    }


def _rozstrzygniecie(rid: str) -> dict:
    return {
        "id": rid,
        "krok": "weryfikacja",
        "rodzaj": "fakt",
        "wstrzymuje": True,
        "dokument": "CV",
        "sporna_rzecz": f"Pytanie o fakt {rid}.",
        "odpowiedzi": [{"etykieta": "Usuń", "dzialanie": "usun", "skutek": "Usunie zdanie"}],
        "stan": "otwarte",
    }


def _zbuduj_swiat(
    kat: Path,
    *,
    ile_starszych: int = 2,
    ile_nieocenionych: int = 3,
    limit_ponowien: int = 0,
    okno_dni: int = 7,
    z_cv_dla_decyzji: bool = False,
):
    kon = pomoc.kon(2)
    kon.dane["strona"]["token"] = TOKEN
    kon.dane["sciezki"]["stan_db"] = str(kat / "stan.db")
    kon.dane["sciezki"]["wyniki"] = str(kat / "wyniki")
    kon.dane["magazyn"] = "sqlite"
    kon.dane["sqlite"] = {"plik": str(kat / "oferty.db"), "tabele": [625, 624]}
    kon.dane["limit_ponowien_triazu"] = limit_ponowien
    kon.dane["okno_dni"] = okno_dni
    kon.dane["sciezki"]["dane"] = str(pomoc.KORZEN / "dane" / "przyklad")
    wyniki = Path(kon["sciezki.wyniki"])
    wyniki.mkdir(parents=True, exist_ok=True)

    stara = (DZIS - datetime.timedelta(days=4)).isoformat()
    oferty = [
        _oferta(101, "Projektant Produktu", "Alfa Studio", ocena="92%"),
        _oferta(102, "Lider Produktu", "Beta Tech", ocena="89%"),
        _oferta(103, "Architekt UX", "Gamma Labs", ocena="86%"),
        _oferta(104, "Projektant Systemów", "Delta Cloud", ocena="94%"),
        _oferta(105, "Projektant UI", "Epsilon Soft", ocena="76%", triaz="DO_POTWIERDZENIA_TRYB", lokalizacja="Kraków"),
        _oferta(106, "Badacz UX", "Zeta Systems", ocena="", triaz="DO_POTWIERDZENIA_WYMOG", lokalizacja="Zdalnie"),
        _oferta(107, "Projektant Procesów", "Omega Data", ocena="81%", triaz="DO_POTWIERDZENIA", lokalizacja="Warszawa"),
        _oferta(108, "Kierownik Projektu", "Sigma Core", ocena="90%"),
    ]
    for i in range(ile_starszych):
        oferty.append(_oferta(200 + i, f"Starsza Rola {i + 1}", f"Archiwum {i + 1}", pobrano=f"{stara}T09:00:00+01:00", ocena="83%"))
    for i in range(ile_nieocenionych):
        oferty.append(_oferta(300 + i, f"Nieoceniona Rola {i + 1}", f"Kolejka {i + 1}", ocena="", triaz=NIEOCENIONA, powod_odsiewu=POWOD_NIEOC))

    mag = MagazynSqlite(kon)
    mag.wstaw(625, oferty, zachowaj_id=True)
    mag.zamknij()

    s = st.Stan(kon["sciezki.stan_db"], 2)
    try:
        def _doprowadz(wiersz: int, stany: tuple[str, ...], powod: str, o: dict) -> None:
            for stan_do in stany:
                s.przejdz(625, wiersz, stan_do, "automat", powod, {**o, "tab": 625})

        _doprowadz(101, (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE), "teczka: gotowa", oferty[0])
        _doprowadz(102, (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.DECYZJA), "rozstrzygnięcia: 2", oferty[1])
        kat102 = teczka.zaloz(wyniki, {**oferty[1], "tab": 625}, "b102", DZIS)
        roz.zapisz(kat102, [_rozstrzygniecie("r1"), _rozstrzygniecie("r2")])
        if z_cv_dla_decyzji:
            (kat102 / "cv-dopasowane.md").write_text("# CV\nTreść.", encoding="utf-8")

        _doprowadz(103, (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.DECYZJA), "decyzja bez otwartych", oferty[2])
        kat103 = teczka.zaloz(wyniki, {**oferty[2], "tab": 625}, "b103", DZIS)
        if z_cv_dla_decyzji:
            (kat103 / "cv-dopasowane.md").write_text("# CV\nTreść.", encoding="utf-8")

        _doprowadz(108, (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU), "piszę CV", oferty[7])
    finally:
        s.zamknij()
    return kon, kat102, kat103


class TestDzisZaleglosciIPierscien(unittest.TestCase):
    """Szybkie testy logiki punktów 1–6 w procesie testu (bez serwera i przeglądarki)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.kat = Path(tempfile.mkdtemp())
        cls.kon, cls.kat102, cls.kat103 = _zbuduj_swiat(cls.kat, ile_starszych=2, ile_nieocenionych=3)
        cls.stan = st.Stan(cls.kon["sciezki.stan_db"], 2)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.stan.zamknij()
        shutil.rmtree(cls.kat, True)

    def _widok(self) -> Widok:
        return Widok(self.kon, self.stan, strona.znacznik(TOKEN), dzis=DZIS, dzis_warszawa=DZIS)

    def test_pkt1_i_4_zaleglosci_na_gorze_nad_hero_bez_stopki_i_golego_linku(self):
        self.assertFalse(hasattr(ponow_triaz_panel, "licznik"))
        h = dzis_ekran.strona(self._widok(), {})

        sek_m = re.search(r'<section class="backlog-bar backlog-split"[^>]*>(.*?)</section>', h, re.S)
        self.assertIsNotNone(sek_m, "Brak górnej sekcji zaległości .backlog-bar.backlog-split")
        self.assertLess(sek_m.start(), h.index('class="hero-strip'), "Sekcja zaległości musi stać nad kartą Hero")

        polowy = re.findall(r'<div class="backlog-half"[^>]*>(.*?)</div>\s*(?=<div class="backlog-half"|</section>)', sek_m.group(0), re.S)
        self.assertEqual(len(polowy), 2, sek_m.group(0))
        lewa, prawa = polowy
        self.assertIn("<strong>Starsze niż wczoraj:</strong> 2 oferty", lewa)
        self.assertIn('name="akcja" value="odloz_starsze"', lewa)
        self.assertIn(">Odłóż wszystkie</button>", lewa)
        self.assertIn('href="oferty?zalegle=1">Przejrzyj</a>', lewa)
        self.assertLess(lewa.index("Odłóż wszystkie"), lewa.index("Przejrzyj"))

        self.assertIn("<strong>Nieocenione:</strong> 3 oferty", prawa)
        self.assertIn('href="oferty?stan=nieoceniona">Przejrzyj</a>', prawa)

        self.assertNotIn("<footer", h)
        self.assertNotIn("Nieocenione (", h)
        self.assertEqual(_linki_bez_klasy(h), [])

    def test_pkt2_warianty_zerowe_zaleglosci(self):
        w = self._widok()
        s_tylko_starsze = dzis_zaleglosci.sekcja(w, 1, 0)
        self.assertIn('class="backlog-bar backlog-split backlog-single"', s_tylko_starsze)
        self.assertEqual(s_tylko_starsze.count('class="backlog-half"'), 1)
        self.assertIn("<strong>Starsze niż wczoraj:</strong> 1 oferta", s_tylko_starsze)
        self.assertNotIn("Nieocenione:", s_tylko_starsze)

        s_tylko_nieoc = dzis_zaleglosci.sekcja(w, 0, 5)
        self.assertIn('class="backlog-bar backlog-split backlog-single"', s_tylko_nieoc)
        self.assertEqual(s_tylko_nieoc.count('class="backlog-half"'), 1)
        self.assertIn("<strong>Nieocenione:</strong> 5 ofert", s_tylko_nieoc)
        self.assertNotIn("Starsze niż wczoraj:", s_tylko_nieoc)

        self.assertEqual(dzis_zaleglosci.sekcja(w, 0, 0), "")

    def test_pkt3_podpowiedz_nieocenionych_zalezy_od_ustawien(self):
        stary_limit = self.kon.dane["limit_ponowien_triazu"]
        stare_okno = self.kon.dane["okno_dni"]
        try:
            self.kon.dane["limit_ponowien_triazu"] = 0
            self.kon.dane["okno_dni"] = 7
            h_wyl = dzis_zaleglosci.sekcja(self._widok(), 0, 2)
            self.assertIn('data-tooltip="Automat nie ocenia ich ponownie sam"', h_wyl)
            self.assertIn('data-tooltip-pos="top"', h_wyl)
            self.assertNotIn("Automat wróci do nich", h_wyl)

            self.kon.dane["limit_ponowien_triazu"] = 5
            self.kon.dane["okno_dni"] = 12
            h_wl = dzis_zaleglosci.sekcja(self._widok(), 0, 2)
            self.assertIn('data-tooltip="Automat wróci do nich w następnym cyklu (oferty z ostatnich 12 dni)"', h_wl)
            self.assertNotIn("Automat nie ocenia ich ponownie sam", h_wl)
        finally:
            self.kon.dane["limit_ponowien_triazu"] = stary_limit
            self.kon.dane["okno_dni"] = stare_okno

    def test_pkt5_szybkie_pytania_pierscien_z_dzis_ocena_bez_procentu_w_opisie(self):
        zrodlo_karty = Path(dzis_karta.__file__).read_text(encoding="utf-8")
        self.assertNotIn("<svg", zrodlo_karty)
        self.assertNotIn("<circle", zrodlo_karty)

        h = dzis_ekran.strona(self._widok(), {})
        sek = h.split('data-zadania="potwierdzenia"', 1)[1].split("</section>", 1)[0]
        wiersze = re.findall(r'<div class="quick-row"[^>]*>.*?(?=<div class="quick-row"|</div>\s*$)', sek, re.S)
        self.assertEqual(len(wiersze), 3)

        for w_html in wiersze:
            meta = re.search(r'<span class="quick-meta">(.*?)</span>', w_html, re.S)
            self.assertIsNotNone(meta)
            self.assertNotRegex(meta.group(1), r"\d+%")
            self.assertIn('class="quick-score', w_html)
            self.assertLess(w_html.index('class="quick-actions'), w_html.index('class="quick-score'))

        w_76 = next(w for w in wiersze if "Epsilon Soft" in w)
        self.assertIn("#f59e0b", w_76)
        self.assertIn("#e5e7eb", w_76)
        self.assertIn('<span class="score-value">76%</span>', w_76)
        self.assertIn('stroke-dashoffset="48"', w_76)

        w_brak = next(w for w in wiersze if "Zeta Systems" in w)
        self.assertIn("#e5e7eb", w_brak)
        self.assertNotIn("#f59e0b", w_brak)
        self.assertIn('<span class="score-value">—</span>', w_brak)
        self.assertIn('aria-label="Bez oceny"', w_brak)

        ring_ok, pct_ok = dzis_ocena.pierscien_oceny(76.0, rozmiar=60, grubosc=6, tor="#e5e7eb", kolor="#f59e0b")
        self.assertEqual(pct_ok, "76%")
        self.assertIn('stroke="#f59e0b"', ring_ok)
        ring_no, pct_no = dzis_ocena.pierscien_oceny(-1.0, rozmiar=60, grubosc=6, tor="#e5e7eb", kolor="#f59e0b")
        self.assertEqual(pct_no, "—")
        self.assertNotIn("#f59e0b", ring_no)

    def test_pkt6_plakietka_cv_napisane_zalezy_od_pliku_cv_dopasowane_md(self):
        p102 = self.kat102 / "cv-dopasowane.md"
        p103 = self.kat103 / "cv-dopasowane.md"
        try:
            for p in (p102, p103):
                p.unlink(missing_ok=True)
            h_bez = dzis_ekran.strona(self._widok(), {})
            decyzje_bez = h_bez.split('data-zadania="blokady"', 1)[1].split("</section>", 1)[0]
            self.assertEqual(decyzje_bez.count("Wstrzymane przed pisaniem CV"), 2)
            self.assertNotIn("CV napisane", decyzje_bez)

            for p in (p102, p103):
                p.write_text("# CV\nTreść.", encoding="utf-8")
            h_z = dzis_ekran.strona(self._widok(), {})
            decyzje_z = h_z.split('data-zadania="blokady"', 1)[1].split("</section>", 1)[0]
            self.assertEqual(decyzje_z.count("CV napisane"), 2)
            self.assertNotIn("Wstrzymane przed pisaniem CV", decyzje_z)
        finally:
            for p in (p102, p103):
                p.unlink(missing_ok=True)


class TestDzisUkladPlaywright(unittest.TestCase):
    """Sprawdza położenie elementów (`bounding_box`) na 1440 i 390 px w jednym uruchomieniu przeglądarki."""

    def test_bounding_box_1440_i_390_oraz_brak_linkow_bez_klasy(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            self.skipTest("Brak Playwright")

        kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, kat, True)
        kon, _, _ = _zbuduj_swiat(kat, ile_starszych=19, ile_nieocenionych=488, limit_ponowien=10, okno_dni=7)
        mag = AtrapaMagazynu()
        patch = mock.patch.object(sv, "Widok", side_effect=lambda *a, **k: Widok(*a, **k, dzis=DZIS, dzis_warszawa=DZIS))
        patch.start()
        self.addCleanup(patch.stop)
        serwer = sv.zrob_serwer(kon, mag)
        port = serwer.server_address[1]
        uruchom_w_tle(self, serwer)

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
                pg = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                pg.goto(f"http://127.0.0.1:{port}/{TOKEN}/")
                pg.evaluate("document.fonts.ready")

                bez_klasy = pg.evaluate("""() => [...document.querySelectorAll('a')]
                    .filter(a => !(a.getAttribute('class') || '').trim())
                    .map(a => a.outerHTML)""")
                self.assertEqual(bez_klasy, [])

                backlog = pg.locator(".backlog-split").bounding_box()
                hero = pg.locator(".hero-strip").bounding_box()
                self.assertLessEqual(backlog["y"] + backlog["height"], hero["y"] + 1)

                polowy = pg.locator(".backlog-split .backlog-half")
                self.assertEqual(polowy.count(), 2)
                lewa = polowy.nth(0).bounding_box()
                prawa = polowy.nth(1).bounding_box()
                self.assertAlmostEqual(lewa["y"], prawa["y"], delta=1)
                self.assertAlmostEqual(lewa["height"], prawa["height"], delta=1)
                self.assertLessEqual(lewa["x"] + lewa["width"], prawa["x"] + 1)
                self.assertLessEqual(lewa["height"], 62)

                for idx in (0, 1):
                    txt = polowy.nth(idx).locator(".backlog-text").bounding_box()
                    act = polowy.nth(idx).locator(".backlog-actions").bounding_box()
                    self.assertLess(txt["x"] + txt["width"], act["x"] + 1)
                    self.assertAlmostEqual(txt["y"] + txt["height"] / 2, act["y"] + act["height"] / 2, delta=3)

                wiersze = pg.locator(".quick-row")
                self.assertEqual(wiersze.count(), 3)
                for i in range(3):
                    akc = wiersze.nth(i).locator(".quick-actions").bounding_box()
                    sc = wiersze.nth(i).locator(".quick-score").bounding_box()
                    self.assertGreaterEqual(sc["x"], akc["x"] + akc["width"] - 1)
                    self.assertAlmostEqual(akc["y"] + akc["height"] / 2, sc["y"] + sc["height"] / 2, delta=4)

                self.assertLessEqual(pg.evaluate("document.documentElement.scrollWidth"), 1440)

                # Wariant pojedynczej połowy zajmuje całą szerokość kontenera
                pg.evaluate("""() => {
                    const sec = document.querySelector('.backlog-split');
                    sec.classList.add('backlog-single');
                    sec.querySelectorAll('.backlog-half')[1].remove();
                }""")
                split_1 = pg.locator(".backlog-split").bounding_box()
                half_1 = pg.locator(".backlog-split .backlog-half").first.bounding_box()
                self.assertAlmostEqual(half_1["width"], split_1["width"] - 2, delta=2)

                # 390 px: połowy jedna pod drugą i nic nie wystaje poza ekran
                pg_m = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
                pg_m.goto(f"http://127.0.0.1:{port}/{TOKEN}/")
                pg_m.evaluate("document.fonts.ready")
                polowy_m = pg_m.locator(".backlog-split .backlog-half")
                lewa_m = polowy_m.nth(0).bounding_box()
                prawa_m = polowy_m.nth(1).bounding_box()
                self.assertGreaterEqual(prawa_m["y"], lewa_m["y"] + lewa_m["height"] - 1)
                self.assertLessEqual(pg_m.evaluate("document.documentElement.scrollWidth"), 390)
                wystajace = pg_m.evaluate("""() => [...document.querySelectorAll('#cv-dzis *')]
                    .filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && r.right > innerWidth + 0.5;
                    })
                    .slice(0, 10)
                    .map(el => [el.tagName, el.getAttribute('class'), Math.round(el.getBoundingClientRect().right)])""")
                self.assertEqual(wystajace, [])
                pg.close()
                pg_m.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
