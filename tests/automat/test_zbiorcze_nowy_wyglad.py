"""Testy nowego wyglądu zbiorczego uzupełniania pytań i faktów (cv-match-92: `/baza/pytania`, `/baza/rozmowa`, `/start/5/rozmowa/<n>`).

Sprawdzają wymagania makiety `docs/wyglad-2026-12/zbiorcze-uzupelnianie.html` i zasady właściciela:
- oba adresy odpowiadają 200 na prawdziwym serwerze HTTP;
- jedno pytanie na ekran, pasek postępu, filtry kolejki, plakietki wpływu na oferty, „Tak to zapiszę”,
  „Nie mam takiego doświadczenia” (zapisuje granicę w bazie);
- brak podpisów pod opcjami — opisy siedzą w `data-tooltip`;
- brak paska „Podgląd stanów” z makiety i brak `<select>`.
"""

from __future__ import annotations

import datetime
import http.client
import json
import os
import re
import shutil
import tempfile
import unittest
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import pomoc
from pomoc import KORZEN
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle
from test_baza_rozmowa import Atrapa as AtrapaRozmowy

from automat import baza_czytaj as bc
from automat import baza_pytania as bq
from automat import baza_rozmowa as br
from automat import baza_rozmowa_akcje as bra
from automat import ocena_pytania as op
from automat import rozstrzygniecia as roz
from automat import serwer_strony as sv
from automat import stan as st
from automat import strona, teczka

TOKEN = "tajny-token-cv-match-92-01"
DZIS = datetime.date(2026, 12, 7)


class _ParserOpcji(HTMLParser):
    """Zbiera wszystkie `<label class="radio-option ...">` oraz `<div class="zb-krok ...">` z ich dziećmi i atrybutami."""

    def __init__(self) -> None:
        super().__init__()
        self.opcje: list[dict] = []
        self.kroki: list[dict] = []
        self.podpowiedzi: list[tuple[str, str]] = []
        self._stos: list[tuple[str, dict]] = []
        self._biezaca_opcja: dict | None = None
        self._glebokosc_opcji = 0
        self._biezacy_krok: dict | None = None
        self._glebokosc_kroku = 0
        self._w_label_span = False
        self._w_tip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        d = {k: (v or "") for k, v in attrs}
        klasy = set(d.get("class", "").split())
        if d.get("data-tooltip"):
            self.podpowiedzi.append((tag, d["data-tooltip"]))

        if tag == "label" and "radio-option" in klasy and self._biezaca_opcja is None:
            self._biezaca_opcja = {
                "tooltip": d.get("data-tooltip", ""),
                "klasy": klasy,
                "etykiety": [],
                "inne_teksty": [],
                "tagi_dzieci": [],
                "ma_ikone_tip": False,
            }
            self._glebokosc_opcji = 1
            return

        if self._biezaca_opcja is not None:
            self._glebokosc_opcji += 1
            self._biezaca_opcja["tagi_dzieci"].append((tag, klasy))
            if "radio-option-label" in klasy:
                self._w_label_span = True
            if "tip-indicator" in klasy:
                self._w_tip = True
                self._biezaca_opcja["ma_ikone_tip"] = True

        if tag == "div" and "zb-krok" in klasy and self._biezacy_krok is None:
            self._biezacy_krok = {
                "tooltip": d.get("data-tooltip", ""),
                "teksty": [],
            }
            self._glebokosc_kroku = 1
            return

        if self._biezacy_krok is not None:
            self._glebokosc_kroku += 1

    def handle_endtag(self, tag: str) -> None:
        if self._biezaca_opcja is not None:
            if tag == "span":
                self._w_label_span = False
                self._w_tip = False
            self._glebokosc_opcji -= 1
            if self._glebokosc_opcji == 0:
                self.opcje.append(self._biezaca_opcja)
                self._biezaca_opcja = None

        if self._biezacy_krok is not None:
            self._glebokosc_kroku -= 1
            if self._glebokosc_kroku == 0:
                self.kroki.append(self._biezacy_krok)
                self._biezacy_krok = None

    def handle_data(self, data: str) -> None:
        tekst = data.strip()
        if not tekst:
            return
        if self._biezaca_opcja is not None:
            if self._w_label_span:
                self._biezaca_opcja["etykiety"].append(tekst)
            elif not self._w_tip:
                self._biezaca_opcja["inne_teksty"].append(tekst)
        if self._biezacy_krok is not None:
            self._biezacy_krok["teksty"].append(tekst)


def _sparsuj_opcje(html: str) -> _ParserOpcji:
    p = _ParserOpcji()
    p.feed(html)
    p.close()
    return p


class _SerwerZbiorcze(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dane = self.tmp / "dane"
        shutil.copytree(KORZEN / "dane" / "przyklad", self.dane)
        self.wyniki = self.tmp / "wyniki"
        self.wyniki.mkdir()
        self.stan_plik = self.tmp / "stan.db"
        self.kon = pomoc.kon(
            sciezki={
                "wyniki": str(self.wyniki),
                "stan_db": str(self.stan_plik),
                "dane": str(self.dane),
            }
        )
        self.kon.dane["strona"]["token"] = TOKEN
        self.zn = strona.znacznik(TOKEN)
        st.Stan(self.stan_plik).zamknij()
        self.atrapa_rozmowy = AtrapaRozmowy()
        patch = mock.patch.object(
            bra, "brama_etapu", lambda k, etap: (self.atrapa_rozmowy, "model-test", "medium")
        )
        patch.start()
        self.addCleanup(patch.stop)
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def zadanie(self, metoda: str, sciezka: str, cialo: dict | None = None) -> tuple[int, str, dict]:
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        nag = {"Content-Type": "application/x-www-form-urlencoded"} if cialo is not None else {}
        c.request(
            metoda,
            f"/{TOKEN}/{sciezka}",
            urllib.parse.urlencode(cialo) if cialo is not None else None,
            nag,
        )
        r = c.getresponse()
        return r.status, r.read().decode("utf-8"), dict(r.getheaders())

    def post(self, sciezka: str, **pola) -> tuple[int, str, dict]:
        return self.zadanie("POST", sciezka, {"znacznik": self.zn, **pola})


class TestBazaPytaniaNowyWyglad(_SerwerZbiorcze):
    """Sprawdza `/baza/pytania`: układ z makiety, filtry, plakietki wpływu, „Tak to zapiszę”, „Nie mam doświadczenia”, tooltips."""

    def _zaloz_pytania(self) -> tuple[Path, Path, str, str, str]:
        s = st.Stan(self.stan_plik)
        try:
            o1 = {"firma": "mBank", "tytul": "Senior Product Designer", "url": "https://x.example/1"}
            o2 = {"firma": "Autopay", "tytul": "Lead Product Designer", "url": "https://x.example/2"}
            for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA):
                s.przejdz(625, 101, do, "automat", "x", o1)
            for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
                s.przejdz(625, 102, do, "automat", "x", o2)
        finally:
            s.zamknij()

        kat1 = teczka.zaloz(self.wyniki, {"tab": 625, "id": 101, **o1}, "bieg1", DZIS)
        kat2 = teczka.zaloz(self.wyniki, {"tab": 625, "id": 102, **o2}, "bieg1", DZIS)

        p1 = teczka.Pytania(kat1)
        p1.dodaj(
            "0.7 formularz",
            "Jaki jest Twój termin rozpoczęcia pracy?",
            "formularz.json",
            "blokuje",
            opcje=("Od zaraz", "1 miesiąc", "3 miesiące"),
        )
        p1.dodaj(
            "ocena",
            "Czy projektowałeś procesy KYC w bankowości?",
            "ogłoszenie",
            "uzupełnij bazę",
        )
        p1.zapisz("mBank")

        # Zbiorcze pytanie z oceny wspólne dla obu ofert (wpływ na 2 oferty)
        luka = "Czy prowadziłeś warsztaty Product Discovery?"
        roz.zapisz(kat1, [op.utworz_luke(1, luka)])
        roz.zapisz(kat2, [op.utworz_luke(1, luka)])

        pytania1 = bq.czytaj_pytania(kat1)
        id_blok = pytania1[0]["id"]
        id_baza = pytania1[1]["id"]
        id_ocena = f"g.{op.id_grupy(luka)}"
        return kat1, kat2, id_blok, id_baza, id_ocena

    def test_ekran_ma_elementy_z_makiety_jedno_pytanie_pasek_filtry_plakietki_i_podglad(self):
        _, _, id_blok, id_baza, id_ocena = self._zaloz_pytania()

        kod, html, _ = self.zadanie("GET", "baza/pytania")
        self.assertEqual(kod, 200)
        # Brak paska stanów z makiety i brak <select>
        self.assertNotIn("Podgląd stanów", html)
        self.assertNotIn("proto-bar", html)
        self.assertNotIn("<select", html)

        # Nagłówek i bezpieczne wyjście
        self.assertIn("Tryb zbiorczego uzupełniania pytań i faktów", html)
        self.assertIn("Wróć do:", html)
        self.assertIn("Moje CV", html)
        self.assertIn("Skończ na dziś", html)
        self.assertIn('href="baza?przerwano=1"', html)

        # Pasek postępu i filtry kolejki z prawdziwymi liczbami (1 blokujące + 2 dla bazy = 3)
        self.assertIn("Ukończono 0 z 3 pytań", html)
        self.assertIn('role="progressbar"', html)
        self.assertIn("Odpowiedzi zapisują się na bieżąco", html)
        self.assertIn("Wszystkie do odpowiedzi", html)
        self.assertIn("Wstrzymujące CV", html)
        self.assertIn("Dla bazy faktów", html)
        self.assertIn('href="baza/pytania?filtr=blokuje"', html)
        self.assertIn('href="baza/pytania?filtr=baza"', html)

        # Jedno pytanie na ekran (pierwsze: wstrzymujące CV z opcjami) + 2 następne w kolejce
        self.assertEqual(html.count("active-question-card"), 1)
        self.assertIn("Pytanie 1 z 3 w kolejce", html)
        self.assertIn("Dotyczy 1 oferty", html)
        self.assertIn("mBank", html)
        self.assertIn("Senior Product Designer", html)
        self.assertIn("Tak to zapiszę", html)
        self.assertIn("Następne w kolejce", html)
        self.assertEqual(html.count('class="upcoming-row"'), 2)

        # Filtr „Wstrzymujące CV” zostawia tylko 1 pytanie
        kod_f, html_f, _ = self.zadanie("GET", "baza/pytania?filtr=blokuje")
        self.assertEqual(kod_f, 200)
        self.assertIn("Pytanie 1 z 1 w kolejce", html_f)
        self.assertNotIn("Następne w kolejce", html_f)

        # Zbiorcze pytanie z ocen: plakietka wpływu na 2 oferty + kafelki Tak/Nie z opisem w data-tooltip
        kod_g, html_g, _ = self.zadanie("GET", f"baza/pytania?pytanie={urllib.parse.quote(id_ocena)}")
        self.assertEqual(kod_g, 200)
        self.assertIn("Dotyczy 2 ofert", html_g)
        self.assertIn("mBank", html_g)
        self.assertIn("Autopay", html_g)
        self.assertIn("Tak to zapiszę", html_g)

        # Pytanie o doświadczenie z oferty ma przycisk „Nie mam takiego doświadczenia” i zapisuje granicę
        kod_b, html_b, _ = self.zadanie("GET", f"baza/pytania?pytanie=o.625.101.{id_baza}")
        self.assertEqual(kod_b, 200)
        self.assertIn("Nie mam takiego doświadczenia", html_b)
        self.assertIn("Tak to zapiszę", html_b)
        kod_p, _, _ = self.post(
            "baza/pytania",
            tab="625",
            wiersz="101",
            id=id_baza,
            akcja="brak",
        )
        self.assertEqual(kod_p, 303)
        zakazy = [w for w in bc.wpisy(self.dane) if w["znacznik"] == bc.ZAKAZ and "KYC" in w["tresc"]]
        self.assertEqual(len(zakazy), 1)
        # Postęp wzrósł, pytanie jest w zwijanych ukończonych jako zakaz
        _, html_po, _ = self.zadanie("GET", "baza/pytania")
        self.assertIn("Ukończono 1 z 3 pytań", html_po)
        self.assertIn("Zapisano jako zakaz", html_po)

    def test_tekstowy_bloker_zapisuje_brak_przy_ofercie(self):
        for adres in ("baza", "baza/pytania"):
            _, html, _ = self.zadanie("GET", adres)
            self.assertNotIn('cv-nav-badge warn', html)

        kat, _, _, _, _ = self._zaloz_pytania()
        pytania = teczka.Pytania(kat)
        pytania.lista = bq.czytaj_pytania(kat)
        pytania.dodaj("0.7 formularz", "Share a music-related video or tutorial.", "formularz.json", "blokuje")
        pytania.zapisz("mBank")
        id_ = bq.czytaj_pytania(kat)[-1]["id"]
        _, html, _ = self.zadanie("GET", f"baza/pytania?filtr=blokuje&pytanie=o.625.101.{id_}")
        self.assertRegex(html, r'class="cv-nav-badge warn"[^>]*>4</span>')
        self.assertIn('Przykład: „', html)
        self.assertIn("link", html.split('class="answer-hint">', 1)[1].split("</p>", 1)[0].lower())
        self.assertIn('<span>Zapisz i przejdź dalej</span><span aria-hidden="true">→</span>', html)
        self.assertRegex(html, r'class="q-actions-exclude-group"><button[^>]*value="brak"')

        kod, _, naglowki = self.post(
            "baza/pytania", tab="625", wiersz="101", id=id_, akcja="brak", filtr="blokuje",
        )
        self.assertEqual(kod, 303)
        self.assertIn("filtr=blokuje", naglowki["Location"])
        zapis = bq.stan_odpowiedzi(kat)[id_]
        self.assertEqual((zapis["stan"], zapis["odpowiedz"], zapis["gdzie"]), ("zapisane", "Nie mam.", "oferta"))
        self.assertIn("Nie mam.", (kat / bq.PLIK_DEKLARACJI).read_text(encoding="utf-8"))
        _, html, _ = self.zadanie("GET", "baza")
        self.assertRegex(html, r'class="cv-nav-badge warn"[^>]*>3</span>')

    def test_makieta_pytania_tekstowego_i_zwijana_kolejka(self):
        kat, _, _, id_baza, _ = self._zaloz_pytania()
        pytania = teczka.Pytania(kat)
        pytania.lista = bq.czytaj_pytania(kat)
        for nr in range(7):
            pytania.dodaj("ocena", f"Czy prowadziłeś warsztaty nr {nr}?", "ogłoszenie", "uzupełnij bazę")
        pytania.zapisz("mBank")
        _, html, _ = self.zadanie("GET", f"baza/pytania?pytanie=o.625.101.{id_baza}")
        elementy = (
            'class="cv-topbar ', 'class="page-h1">Tryb zbiorczego', 'Podwidok roboczy',
            'Skończ na dziś', '<span>Asystent</span></button>', 'class="cv-canvas"', 'class="q-title"',
            'class="q-why"', 'class="offers-context"', 'Opisz krótko swoją praktykę w tym obszarze',
            'rows="4"', 'class="answer-hint"', 'Przykład:', 'class="save-preview-box is-empty"',
            'Trafi do działu:', 'Gdy wpiszesz odpowiedź powyżej', 'Zapisz i przejdź dalej',
            'Pomiń na później', 'class="btn-exclude"', 'Następne w kolejce',
            'class="upcoming-more"', 'Ukończone w tej sesji (0)',
        )
        pozycje = [html.index(element) for element in elementy]
        self.assertEqual(pozycje, sorted(pozycje))
        widoczne, reszta = html.split('<details class="upcoming-more">', 1)
        self.assertEqual(widoczne.count('class="upcoming-row"'), 5)
        self.assertIn("Wybór z listy (2 opcje)", html)
        self.assertIn("Pokaż więcej (+ 4 innych)", reszta)
        self.assertIn('<span aria-hidden="true">▼</span>', reszta)
        self.assertNotIn("placeholder=", html)
        self.assertNotIn('aria-label="Odpowiedzi do ofert"', html)
        self.assertNotIn('aria-label="Do wiadomości"', html)

    def test_przegladarka_podglad_tekstu_i_pasek_ukonczonych(self):
        import pytest

        pw = pytest.importorskip("playwright.sync_api")
        _, _, _, id_baza, _ = self._zaloz_pytania()
        with pomoc.katalog_tmp_chrome() as kat_tmp, pw.sync_playwright() as playwright:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", playwright.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = playwright.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1024})
                page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/baza/pytania")
                pw.expect(page.locator(".cv-topbar .page-scope-tag")).to_have_css("cursor", "default")
                self.assertTrue(
                    page.locator(".cv-topbar").evaluate("(el) => getComputedStyle(el).fontFamily.startsWith('Inter,')")
                )
                opcja_box = page.locator(".radio-option").first.bounding_box()
                podglad_radio = page.locator(".save-preview-box").bounding_box()
                self.assertAlmostEqual(opcja_box["x"], podglad_radio["x"], delta=1)
                self.assertAlmostEqual(opcja_box["width"], podglad_radio["width"], delta=1)
                page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/baza/pytania?pytanie=o.625.101.{id_baza}")
                pole = page.locator(".answer-textarea")
                podglad = page.locator(".save-preview-box")
                pw.expect(podglad.locator("[data-zb-pusty]")).to_be_visible()
                self.assertAlmostEqual(pole.bounding_box()["height"], 113, delta=1)
                pole.fill("Prowadziłem warsztaty <KYC>.")
                pw.expect(podglad.locator("[data-zb-szkic]")).to_have_text("Prowadziłem warsztaty <KYC>.")
                pw.expect(podglad.locator("[data-zb-stopka]")).to_be_visible()
                pw.expect(podglad).not_to_have_class("save-preview-box is-empty")
                pole.fill("   ")
                pw.expect(podglad).to_have_class("save-preview-box is-empty")
                pw.expect(podglad.locator("[data-zb-stopka]")).to_be_hidden()
                self.assertEqual(self.post(
                    "baza/pytania", tab="625", wiersz="101", id=id_baza, akcja="brak",
                )[0], 303)
                page.reload()
                pasek = page.locator(".completed-card")
                pw.expect(pasek.locator(".completed-list")).to_be_hidden()
                pw.expect(pasek.locator(".completed-list")).to_have_css("display", "none")
                self.assertTrue(
                    pasek.evaluate("(element) => getComputedStyle(element).fontFamily.startsWith('Inter,')")
                )
                self.assertEqual(pasek.bounding_box()["height"], pasek.locator("summary").bounding_box()["height"] + 24)
                pasek.get_by_text("Pokaż ▼").click()
                pw.expect(pasek.locator(".completed-list")).to_be_visible()
                pasek.get_by_text("Zwiń ▲").click()
                pw.expect(pasek.locator(".completed-list")).to_be_hidden()
            finally:
                browser.close()

    def test_ukonczone_zbiorcze_pytanie_z_ocen_jest_liczone_raz(self):
        _, _, _, _, id_ocena = self._zaloz_pytania()
        self.assertEqual(self.post(
            "baza/pytania", akcja="rozstrzygnij_ocena", klucz=id_ocena[2:], odpowiedz="nie",
        )[0], 303)
        _, html, _ = self.zadanie("GET", "baza/pytania")
        self.assertIn("Ukończono 1 z 3 pytań", html)
        self.assertIn("Ukończone w tej sesji (1)", html)
        self.assertIn("Zapisano jako zakaz", html)

    def test_brak_podpisow_pod_opcjami_opisy_w_data_tooltip(self):
        _, _, id_blok, id_baza, id_ocena = self._zaloz_pytania()

        # 1. Pytanie formularzowe z opcjami radio
        _, html_radio, _ = self.zadanie("GET", f"baza/pytania?pytanie=o.625.101.{id_blok}")
        spars = _sparsuj_opcje(html_radio)
        self.assertEqual(len(spars.opcje), 3)
        for o in spars.opcje:
            self.assertEqual(len(o["etykiety"]), 1)
            self.assertEqual(o["inne_teksty"], [], f"nieoczekiwany podpis pod opcją: {o}")
        self.assertNotIn("option-tooltip", html_radio)

        # 2. Zbiorcze pytanie z ocen (Tak/Nie): opisy w data-tooltip, zero podpisów pod etykietami
        _, html_ocena, _ = self.zadanie("GET", f"baza/pytania?pytanie={urllib.parse.quote(id_ocena)}")
        spars_o = _sparsuj_opcje(html_ocena)
        self.assertEqual(len(spars_o.opcje), 2)
        for o in spars_o.opcje:
            self.assertEqual(len(o["etykiety"]), 1)
            self.assertEqual(o["inne_teksty"], [], f"opis powinien być w data-tooltip, nie pod opcją: {o}")
            self.assertTrue(o["tooltip"], f"brak data-tooltip na opcji: {o}")
            self.assertTrue(o["ma_ikone_tip"], f"brak ikony podpowiedzi przy opcji z opisem: {o}")

        # 3. Pytanie tekstowe z przyciskiem wykluczenia: opis przycisku w data-tooltip
        _, html_baza, _ = self.zadanie("GET", f"baza/pytania?pytanie=o.625.101.{id_baza}")
        spars_b = _sparsuj_opcje(html_baza)
        self.assertTrue(
            any("granicę" in t for _, t in spars_b.podpowiedzi),
            "przycisk „Nie mam takiego doświadczenia” powinien mieć opis w data-tooltip",
        )

    def test_koniec_filtru_koniec_kolejki_oraz_arkusz_zbiorcze_css_bez_sieci(self):
        _, _, id_blok, id_baza, id_ocena = self._zaloz_pytania()

        # Arkusz zbiorcze.css serwowany lokalnie tylko z tokenem, bez zasobów z sieci
        kod_css, css, nag_css = self.zadanie("GET", "zbiorcze.css")
        self.assertEqual(kod_css, 200)
        self.assertEqual(nag_css.get("Content-Type"), "text/css; charset=utf-8")
        self.assertNotIn("http://", css.lower())
        self.assertNotIn("https://", css.lower())
        self.assertNotIn("@import", css.lower())
        self.assertRegex(css, r"\.zb\s+\.radio-fieldset\s*\{[^}]*padding:\s*0;")
        self.assertRegex(css, r"\.cv-topbar:has\(\.zb-title-stack\)\s+\.page-scope-tag\s*\{[^}]*cursor:\s*default;")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/zly-token/zbiorcze.css")
        self.assertEqual(c.getresponse().status, 404)

        # Zamknięcie jedynego pytania wstrzymującego CV daje ekran końca filtra z przejściem do bazy faktów
        self.assertEqual(
            self.post("baza/pytania", tab="625", wiersz="101", id=id_blok, akcja="odpowiedz", odpowiedz="1 miesiąc")[0],
            303,
        )
        kod_f, html_f, _ = self.zadanie("GET", "baza/pytania?filtr=blokuje")
        self.assertEqual(kod_f, 200)
        self.assertIn("Wszystkie pytania wstrzymujące CV zostały odblokowane", html_f)
        self.assertIn("Zostały jeszcze 2 pytania dla bazy faktów.", html_f)
        self.assertIn('href="baza/pytania?filtr=baza"', html_f)

        # Zamknięcie pozostałych pytań daje ekran ukończenia ze statystykami
        self.assertEqual(
            self.post("baza/pytania", tab="625", wiersz="101", id=id_baza, akcja="brak")[0],
            303,
        )
        klucz_oceny = id_ocena.removeprefix("g.")
        self.assertEqual(
            self.post("baza/pytania", akcja="rozstrzygnij_ocena", klucz=klucz_oceny, odpowiedz="nie", szczegoly="")[0],
            303,
        )
        kod_k, html_k, _ = self.zadanie("GET", "baza/pytania")
        self.assertEqual(kod_k, 200)
        self.assertIn("Wszystkie pytania zostały uzupełnione", html_k)
        self.assertIn("Zapisane odpowiedzi", html_k)
        self.assertIn("Zapisane zakazy", html_k)

    def test_odrzucenie_propozycji_wraca_na_to_samo_pytanie_a_blad_oznacza_pole(self):
        _, _, _, id_baza, _ = self._zaloz_pytania()

        # Pusta odpowiedź oznacza pole tekstowe klasą has-error i pokazuje validation-alert
        kod_b, html_b, _ = self.post("baza/pytania", tab="625", wiersz="101", id=id_baza, akcja="odpowiedz", odpowiedz="   ")
        self.assertEqual(kod_b, 200)
        self.assertIn("answer-textarea has-error", html_b)
        self.assertIn("validation-alert visible", html_b)

        # Zapis propozycji i odrzucenie: „Poprawię odpowiedź” kieruje z powrotem na to samo pytanie (?pytanie=...)
        kat1 = teczka.znajdz(self.wyniki, 625, 101)
        bq._zapisz_stan(
            kat1,
            id_baza,
            stan="propozycja",
            odpowiedz="Projektowałem KYC.",
            propozycja={"rodzaj": "dodaj", "plik": bq.PLIK_FAKTOW, "sekcja": "", "znacznik": "", "tresc": "Projektował procesy KYC.", "uwaga": ""},
        )
        kod_o, _, nag_o = self.post("baza/pytania", tab="625", wiersz="101", id=id_baza, akcja="odrzuc")
        self.assertEqual(kod_o, 303)
        self.assertIn(f"pytanie=o.625.101.{id_baza}", nag_o.get("Location", ""))

    def test_same_pominiete_i_informacje_bez_paska_0_z_0(self):
        s = st.Stan(self.stan_plik)
        try:
            o = {"firma": "InfoCorp", "tytul": "Designer", "url": "https://x.example/info"}
            for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA):
                s.przejdz(625, 201, do, "automat", "x", o)
        finally:
            s.zamknij()
        kat = teczka.zaloz(self.wyniki, {"tab": 625, "id": 201, **o}, "bieg1", DZIS)
        p = teczka.Pytania(kat)
        p.dodaj("zwiad", "Czy znasz procesy bankowe?", "ogłoszenie", "uzupełnij bazę")
        p.dodaj("zwiad", "Oferta wymaga formularza zewnętrznego.", "ogłoszenie", "flaga")
        p.zapisz("InfoCorp")
        id_p = bq.czytaj_pytania(kat)[0]["id"]
        self.assertEqual(self.post("baza/pytania", tab="625", wiersz="201", id=id_p, akcja="pomin")[0], 303)

        kod, html, _ = self.zadanie("GET", "baza/pytania")
        self.assertEqual(kod, 200)
        self.assertNotIn('aria-label="Do wiadomości"', html)
        self.assertNotIn("Ukończono 0 z 0", html)


class TestBazaRozmowaNowyWyglad(_SerwerZbiorcze):
    """Sprawdza `/baza/rozmowa` i `/start/5/rozmowa/<n>`: nowy wygląd, pasek postępu, „Tak to zapiszę”, opisy w `data-tooltip`."""

    def _zaloz_rozmowe_mieszana(self) -> None:
        pytania = [
            {
                "paczka": 3,
                "rodzaj": "granica",
                "typ": "wybor",
                "tresc": "Jak wygląda Twoja praca z kodem?",
                "opcje": ["Nie programuję", "Piszę proste skrypty", "Programuję produkcyjnie"],
                "kontekst": {"kategoria": "kod"},
            },
            {
                "paczka": 3,
                "rodzaj": "granica",
                "typ": "jezyk",
                "tresc": "Angielski: jaki masz poziom?",
                "opcje": ["B1", "B2", "C1"],
                "kontekst": {"kategoria": "jezyk", "jezyk": "Angielski"},
            },
            {
                "paczka": 1,
                "rodzaj": "zakres",
                "typ": "tekst",
                "tresc": "Jakie projekty prowadziłeś samodzielnie?",
                "opcje": [],
                "kontekst": {},
            },
        ]
        br.zapisz_stan(
            self.dane,
            {
                "wersja": 1,
                "utworzona": "2026-12-07",
                "stanowiska": [],
                "pytania": br.uloz(pytania),
            },
        )

    def test_rozmowa_odpowiada_200_i_ma_elementy_z_makiety(self):
        self._zaloz_rozmowe_mieszana()

        for adres in ("baza/rozmowa", "start/5/rozmowa/1"):
            kod, html, _ = self.zadanie("GET", adres)
            self.assertEqual(kod, 200, adres)
            self.assertNotIn("Podgląd stanów", html)
            self.assertNotIn("proto-bar", html)
            self.assertNotIn("<select", html)
            # Jedno pytanie, pasek postępu, „Tak to zapiszę”, bezpieczne wyjście
            self.assertEqual(html.count("active-question-card"), 1, adres)
            self.assertIn('role="progressbar"', html, adres)
            self.assertIn("Ukończono 0 z 3 pytań", html, adres)
            self.assertIn("Pytanie 1 z 3", html, adres)
            self.assertIn("Dla bazy faktów", html, adres)
            self.assertIn("Tak to zapiszę", html, adres)
            self.assertIn("Skończ na dziś", html, adres)
            self.assertIn('href="baza?przerwano=1"', html, adres)

        # W widoku poza kreatorem jest powrót do „Moje CV”, a w kreatorze pasek kroków bez podpisów pod nazwami
        _, html_baza, _ = self.zadanie("GET", "baza/rozmowa")
        self.assertIn("Wróć do:", html_baza)
        self.assertIn("Moje CV", html_baza)

        _, html_kr, _ = self.zadanie("GET", "start/5/rozmowa/1")
        spars_kr = _sparsuj_opcje(html_kr)
        self.assertEqual(len(spars_kr.kroki), 3)
        for krok in spars_kr.kroki:
            self.assertTrue(krok["tooltip"], f"krok kreatora powinien mieć opis w data-tooltip: {krok}")

    def test_rozmowa_tekstowa_ma_kolejke_wskazowke_i_podglad(self):
        self._zaloz_rozmowe_mieszana()
        _, html, _ = self.zadanie("GET", "baza/rozmowa?pytanie=p03")
        self.assertIn("Jakie projekty prowadziłeś samodzielnie?", html)
        self.assertIn('class="q-why"', html)
        self.assertIn('data-zb-odpowiedz', html)
        self.assertIn('class="answer-hint"', html)
        self.assertIn("Trafi do działu: Baza faktów", html)
        self.assertIn("Zapisz i przejdź dalej →", html)
        self.assertIn("Pomiń na później", html)
        self.assertIn('href="baza/rozmowa?pytanie=p01"', html)
        self.assertIn("Ukończone w tej sesji (0)", html)

    def test_rozmowa_proponuje_zakaz_po_wykluczeniu_doswiadczenia(self):
        self._zaloz_rozmowe_mieszana()
        _, html, _ = self.zadanie("GET", "baza/rozmowa?pytanie=p03")
        self.assertIn("Nie mam takiego doświadczenia", html)
        kod, podglad, _ = self.post("baza/rozmowa/odpowiedz", ekran="3", pytanie="p03", brak="1")
        self.assertEqual(kod, 200)
        self.assertIn("Nie sugeruj tego w CV", podglad)
        self.assertFalse(any("Jakie projekty" in w["tresc"] for w in bc.wpisy(self.dane)))

    def test_rozmowa_brak_podpisow_pod_opcjami_i_propozycje_z_data_tooltip(self):
        self._zaloz_rozmowe_mieszana()

        # 1. Pytanie wyborowe i językowe: brak podpisów pod opcjami
        for adres in ("start/5/rozmowa/1", "start/5/rozmowa/2"):
            _, html, _ = self.zadanie("GET", adres)
            spars = _sparsuj_opcje(html)
            self.assertEqual(len(spars.opcje), 3, adres)
            for o in spars.opcje:
                self.assertEqual(len(o["etykiety"]), 1, adres)
                self.assertEqual(o["inne_teksty"], [], f"podpis pod opcją na {adres}: {o}")

        # Przełącznik języka ma opis w data-tooltip
        _, html_jez, _ = self.zadanie("GET", "start/5/rozmowa/2")
        self.assertIn('role="switch"', html_jez)
        self.assertIn("data-tooltip=", html_jez)

        # 2. Ekran wielu propozycji: kafelki decyzji (radio-option) mają opisy w data-tooltip, bez podpisów pod etykietą
        prop = [
            {
                "pytanie": "p01",
                "rodzaj": "dodaj",
                "plik": "00-rdzen/swiadome-braki.md",
                "sekcja": "",
                "znacznik": bc.ZAKAZ,
                "tresc": "Nie programuje komercyjnie.",
                "uwaga": "",
            },
            {
                "pytanie": "p01",
                "rodzaj": "dodaj",
                "plik": "00-rdzen/swiadome-braki.md",
                "sekcja": "",
                "znacznik": bc.GRANICA,
                "tresc": "Pisze proste skrypty pomocnicze.",
                "uwaga": "",
            },
        ]
        with mock.patch.object(bra, "odpowiedzi", return_value=("0123456789abcdef", prop)):
            kod, html_p, _ = self.post("baza/rozmowa/odpowiedz", ekran="1", pytanie="p01", o_p01="0")
        self.assertEqual(kod, 200)
        self.assertIn("Tak to zapiszę", html_p)
        spars_p = _sparsuj_opcje(html_p)
        self.assertGreaterEqual(len(spars_p.opcje), 4)
        for o in spars_p.opcje:
            self.assertEqual(len(o["etykiety"]), 1)
            self.assertEqual(o["inne_teksty"], [], f"podpis pod opcją decyzji: {o}")
            self.assertTrue(o["tooltip"], f"brak data-tooltip na opcji decyzji: {o}")


if __name__ == "__main__":
    unittest.main()
