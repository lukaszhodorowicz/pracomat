"""Testy zadania cv-match-32: klik „Napisz CV” bez przeładowania strony i postęp pisania na żywo.

Sprawdzają:
- klik „Napisz CV” (na ekranie oferty, Dziś i Wszystkie oferty) z `X-Fragment: 1` nie przeładowuje strony,
  przycisk ma stan „Zaczynam…”, a karta postępu `#postep` z odświeżaniem pojawia się od razu w miejscu;
- krótszy, konfigurowalny odstęp odświeżania postępu (`strona.co_postep_s`, domyślnie 2 s, zmiana w Ustawieniach
  działa od razu bez restartu);
- krok w toku ma widoczny wskaźnik pracy (`spinner-border`, `aria-current="step"`), a kolejne kroki
  aktualizują się na żywo przez `fragment/postep/<tab>/<wiersz>`;
- przypadek z produkcji 625/11501 (ZATRZYMANA, `kanal`/`stop`), `CV_GOTOWE`, `CZEKA` i `CV_W_TOKU`
  pobierają komunikaty końcowe z modułu `stan_oferty_opis` (bez napisu „Pisanie zakończone”).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import tempfile
import threading
import unittest
import urllib.parse
from html import escape
from pathlib import Path
from unittest import mock

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
import pomoc_oferty
import pomoc_ustawienia as pu
from test_panel_oferty_dzis import warszawa
from test_panel_strony import Podstawa as PodstawaPanelu
from test_postep_pisania import KLUCZE, wpisz
from test_stan_oferty_opis import DZIS, POWOD_11501, TOKEN, URL_STRONY, URL_WIERSZA, SwiatSerwera35, swiat_11501

from automat import (
    blokada,
    straznik_krokow as sk,
    konfiguracja,
    odswiez,
    oferta_ekran,
    oferta_stan_zywy,
    potok_w_tle,
    rozstrzygniecia as roz,
    serwer_strony,
    stan as st,
    stan_oferty_opis as opis_stanu,
    strona,
    strona_pulpit,
    teczka,
    ustawienia_klucze as uk,
)
from automat.strona_widok import Widok


class _KlientHttp:
    def _zadanie(self, metoda: str, sciezka: str, pola=None, naglowki=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        nag = dict(naglowki or {})
        cialo = None
        if pola is not None:
            cialo = urllib.parse.urlencode(pola, doseq=True)
            nag.setdefault("Content-Type", "application/x-www-form-urlencoded")
        c.request(metoda, f"/{self._token}/{sciezka}", cialo, nag)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8", "replace"), dict(r.getheaders())


def _podmien_stan(html: str, oferta: str, stan: dict) -> str:
    """Odpowiednik `podmienStan` z `panel_odswiez.js`: wnętrze elementów `data-stan-oferty` = `stan[rodzaj]`."""
    wzor = re.compile(r'<(\w+)\b[^>]*data-stan-oferty="' + re.escape(oferta) + r'" data-stan-rodzaj="([^"]+)"[^>]*>')
    poz = 0
    while True:
        m = wzor.search(html, poz)
        if not m:
            return html
        tag, rodzaj = m.group(1), m.group(2)
        glebokosc, i = 1, m.end()
        for t in re.finditer(rf"<(/?){tag}\b[^>]*>", html[m.end():]):
            glebokosc += -1 if t.group(1) else 1
            if glebokosc == 0:
                i = m.end() + t.start()
                break
        if rodzaj in stan:
            html = html[: m.end()] + stan[rodzaj] + html[i:]
        poz = m.end()


class TestKlikNapiszBezPrzeladowania(PodstawaPanelu, _KlientHttp):
    """Klik „Napisz CV” na ekranie oferty, Dziś i Wszystkie oferty: „Zaczynam…” + karta postępu w miejscu."""

    def setUp(self):
        self.uruchom()
        self._token = self.kon["strona.token"]
        self.zn = strona.znacznik(self._token)
        self.s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(self.s.zamknij)
        p = mock.patch.object(potok_w_tle, "uruchom", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def test_przyciski_napisz_cv_maja_stan_zaczynam_i_panel_js_go_obsluguje(self):
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())
        for sciezka in ("", "oferta/625/1", "oferty"):
            kod, html, _ = self._zadanie("GET", sciezka)
            self.assertEqual(kod, 200, sciezka)
            self.assertIn('data-zaczynam="Zaczynam…"', html, sciezka)

        kod, js, _ = self._zadanie("GET", "panel.js")
        self.assertEqual(kod, 200)
        self.assertIn("Zaczynam…", js)
        self.assertIn("data-zaczynam", js)
        self.assertIn("aria-busy", js)
        for zakazane in ("location.reload", "location.href", "location.replace"):
            self.assertNotIn(zakazane, js)

    def test_klik_na_ekranie_oferty_zwraca_fragment_z_karta_postepu_i_wskaznikiem_pracy(self):
        kod, html, nag = self._zadanie(
            "POST",
            "klik",
            {"akcja": "napisz", "tab": "625", "wiersz": "1", "znacznik": self.zn},
            {"X-Fragment": "1", "X-Adres": "oferta/625/1"},
        )
        self.assertEqual(kod, 200)
        self.assertIn("text/html", nag.get("Content-Type", ""))
        self.assertNotIn("<!doctype", html.lower())
        self.assertIn('data-podmien="cv-oferta"', html)
        self.assertIn('id="postep"', html)
        self.assertIn(f'data-odswiez="fragment/postep/625/1" data-co="{odswiez.CO_POSTEP}"', html)
        self.assertIn("<h2>Piszę CV</h2>", html)
        self.assertIn("Oczekuję na rozpoczęcie kroku", html)

    def test_klik_na_ekranie_dzis_pokazuje_karte_postepu_od_razu_w_miejscu(self):
        kod, html, nag = self._zadanie(
            "POST",
            "klik",
            {"akcja": "napisz", "tab": "625", "wiersz": "1", "znacznik": self.zn},
            {"X-Fragment": "1", "X-Adres": "?oferta=625-1"},
        )
        self.assertEqual(kod, 200)
        self.assertIn("text/html", nag.get("Content-Type", ""))
        self.assertNotIn("<!doctype", html.lower())
        self.assertIn('data-podmien="cv-dzis"', html)
        self.assertIn('id="postep"', html)
        self.assertIn(f'data-odswiez="fragment/postep/625/1" data-co="{odswiez.CO_POSTEP}"', html)
        self.assertIn("<h2>Piszę CV</h2>", html)
        self.assertIn("Oczekuję na rozpoczęcie kroku", html)

    def test_klik_na_liscie_wszystkich_ofert_pokazuje_karte_postepu_w_miejscu(self):
        kod, html, nag = self._zadanie(
            "POST",
            "klik",
            {"akcja": "napisz", "tab": "625", "wiersz": "1", "znacznik": self.zn},
            {"X-Fragment": "1", "X-Adres": "oferty"},
        )
        self.assertEqual(kod, 200)
        self.assertNotIn("<!doctype", html.lower())
        self.assertIn('data-podmien="wszystkie"', html)
        self.assertIn('data-podmien="cv-oferty-postep"', html)
        self.assertIn('id="postep"', html)
        self.assertIn(f'data-odswiez="fragment/postep/625/1" data-co="{odswiez.CO_POSTEP}"', html)


class TestPostepNaZywoIUstawienieOdstepu(unittest.TestCase, _KlientHttp):
    """Krótszy odstęp w ustawieniach (domyślnie 2–3 s), zmiana bez restartu i aktualizacja kroków na żywo."""

    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.plik_kon = pu.kopia_wzorow(self.dir)
        self.kon = konfiguracja.wczytaj(str(self.plik_kon))
        self.kon.dane["sciezki"]["stan_db"] = str(self.dir / "stan.db")
        self.kon.dane["sciezki"]["wyniki"] = str(self.dir / "wyniki")
        (self.dir / "wyniki").mkdir(exist_ok=True)
        self._token = self.kon["strona.token"]
        self.zn = strona.znacznik(self._token)
        self.s = st.Stan(self.kon["sciezki.stan_db"], 2)
        self.addCleanup(self.s.zamknij)
        self.serwer = serwer_strony.zrob_serwer(self.kon, pu.AtrapaMagazynu(), False)
        self.port = self.serwer.server_address[1]
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)

    def test_decyzja_przelacza_oferte_i_podglad_dzis_bez_nawigacji(self):
        playwright = pytest.importorskip("playwright.sync_api")
        oferta = {"tab": 625, "id": 79, "firma": "Epsilon", "tytul": "PM", "url": "https://example.test/79"}
        for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            self.s.przejdz(625, 79, stan_doc, "automat", "test", oferta)
        bieg = st.teraz()
        i = KLUCZE.index("weryfikacja")
        self.addCleanup(blokada.zajmij(self.dir / "potok.lock").close)
        znacznik = sk.rozpocznij(self.s, 625, 79, KLUCZE[i], bieg)
        wpisz(self.s, 625, 79, bieg, i)
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            strony = {}
            baza = f"http://127.0.0.1:{self.port}/{self._token}/"
            for adres, selektor in (("oferta/625/79", "#cv-oferta"), ("?oferta=625-79", "#cv-dzis-podglad")):
                strona = browser.new_page()
                strona.goto(baza + adres, wait_until="domcontentloaded")
                strona.locator("#postep .is-trwa").wait_for()
                strona.evaluate("s => { window.podgladPrzedWynikiem = document.querySelector(s); }", selektor)
                strony[adres] = strona, selektor

            kat = teczka.zaloz(self.dir / "wyniki", oferta, "b79", DZIS)
            roz.zapisz(kat, [roz.utworz(
                id=f"test-{n}", krok="weryfikacja", dokument="CV", sporna_rzecz=f"Zapis {n}",
                z_czym_sie_kloci={}, odpowiedzi=roz.odpowiedzi_dla_faktu(),
            ) for n in range(5)])
            wpisz(self.s, 625, 79, bieg, i + 1, od=i, ostatni="decyzja", czasy={i: 234})
            sk.zakoncz(self.s, znacznik, wynik="decyzja")
            self.s.przejdz(625, 79, st.DECYZJA, "automat", "czeka na decyzję: 5 (weryfikacja)")

            for adres, (strona, selektor) in strony.items():
                with self.subTest(adres=adres):
                    strona.wait_for_function(
                        "s => window.podgladPrzedWynikiem && document.querySelector(s) !== window.podgladPrzedWynikiem",
                        arg=selektor, timeout=6000,
                    )
                    self.assertEqual(strona.url, baza + adres)
                    if adres.startswith("oferta/"):
                        self.assertEqual(strona.locator("#postep").count(), 0)
                        self.assertTrue(strona.locator("#cv-rozstrzygniecia [data-roz-form]").is_visible())
                    else:
                        krok = strona.locator("#postep .is-decyzja")
                        self.assertIn("234 s", krok.inner_text())
                        self.assertEqual(krok.locator(".spinner-border").count(), 0)
                        link = krok.get_by_role("link", name="Czeka na Twoją decyzję (5)")
                        self.assertTrue(link.get_attribute("href").endswith("#cv-rozstrzygniecia"))
            browser.close()

    def test_domyslny_odstep_ma_2_lub_3_sekundy_i_jest_w_ustawieniach_oraz_wzorze(self):
        self.assertIn(odswiez.CO_POSTEP, (2, 3))
        self.assertEqual(konfiguracja.STRONA_DOMYSLNE["co_postep_s"], odswiez.CO_POSTEP)
        klucz = uk.po_nazwie()["strona.co_postep_s"]
        self.assertEqual((klucz.typ, klucz.plik, klucz.domyslna), ("liczba", "A", odswiez.CO_POSTEP))
        wzor = (pomoc.KORZEN / "config" / "przyklad" / "automat.toml").read_text(encoding="utf-8")
        self.assertIn(f"co_postep_s = {odswiez.CO_POSTEP}", wzor)

    def test_zmiana_odstepu_w_ustawieniach_dziala_od_razu_bez_restartu(self):
        oferta = {"tab": 625, "id": 77, "firma": "Delta", "tytul": "Lead PM", "url": "https://example.test/77"}
        for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            self.s.przejdz(625, 77, stan_doc, "automat", "test", oferta)

        kod, html, _ = self._zadanie("GET", "oferta/625/77")
        self.assertEqual(kod, 200)
        self.assertIn(f'data-odswiez="fragment/postep/625/77" data-co="{odswiez.CO_POSTEP}"', html)
        self.assertIn(f"co {odswiez.CO_POSTEP} sekundy.", html)

        # Zmiana w zakładce ustawień `samodzielnosc` bez restartu serwera
        kod_u, html_u, _ = self._zadanie("GET", "ustawienia/samodzielnosc")
        self.assertEqual(kod_u, 200)
        pola = pu.pola_formularza(html_u, "ustawienia/samodzielnosc")
        self.assertIn("strona.co_postep_s", pola)
        pola["strona.co_postep_s"] = ["5"]
        kod_p, _, _ = self._zadanie(
            "POST",
            "ustawienia/samodzielnosc",
            pola,
            {"X-Fragment": "1", "X-Pole": "strona.co_postep_s"},
        )
        self.assertEqual(kod_p, 200)

        kod2, html2, _ = self._zadanie("GET", "oferta/625/77")
        self.assertEqual(kod2, 200)
        self.assertIn('data-odswiez="fragment/postep/625/77" data-co="5"', html2)
        self.assertIn("Dodatkowe odświeżanie karty co 5 sekund.", html2)

        kod_f, tresc_f, _ = self._zadanie("GET", "fragment/postep/625/77")
        self.assertEqual(kod_f, 200)
        d = json.loads(tresc_f)
        self.assertTrue(d["dalej"])
        self.assertIn("Dodatkowe odświeżanie karty co 5 sekund.", d["html"])

    def test_krok_w_toku_ma_wskaznik_pracy_i_przesuwa_sie_na_zywo(self):
        oferta = {"tab": 625, "id": 78, "firma": "Epsilon", "tytul": "PM", "url": "https://example.test/78"}
        for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            self.s.przejdz(625, 78, stan_doc, "automat", "test", oferta)
        bieg = st.teraz()
        self.addCleanup(blokada.zajmij(self.dir / "potok.lock").close)
        wpisz(self.s, 625, 78, bieg, 2, czasy={0: 3.0, 1: 4.0})

        sk.rozpocznij(self.s, 625, 78, KLUCZE[2], st.teraz())
        _, tresc1, _ = self._zadanie("GET", "fragment/postep/625/78")
        d1 = json.loads(tresc1)
        self.assertTrue(d1["dalej"])
        li1 = re.findall(r"<li\b[^>]*>.*?</li>", d1["html"], re.S)
        self.assertEqual(len(li1), len(KLUCZE))
        self.assertIn("✓", li1[0])
        self.assertIn("spinner-border", li1[2])
        self.assertIn('aria-current="step"', li1[2])
        self.assertNotIn("spinner-border", li1[0])
        self.assertNotIn("spinner-border", li1[3])

        # Kolejne kroki kończą się — wskaźnik pracy przesuwa się na krok 5
        wpisz(self.s, 625, 78, bieg, 5, od=2, czasy={2: 2.0, 3: 5.0, 4: 6.0})
        sk.rozpocznij(self.s, 625, 78, KLUCZE[5], st.teraz())
        _, tresc2, _ = self._zadanie("GET", "fragment/postep/625/78")
        d2 = json.loads(tresc2)
        self.assertTrue(d2["dalej"])
        li2 = re.findall(r"<li\b[^>]*>.*?</li>", d2["html"], re.S)
        self.assertIn("✓", li2[2])
        self.assertNotIn("spinner-border", li2[2])
        self.assertIn("spinner-border", li2[5])
        self.assertIn('aria-current="step"', li2[5])


class TestPrzypadek62511501IStanyKoncowe(SwiatSerwera35, _KlientHttp):
    """Sprawdzenie na ofercie 625/11501 (ZATRZYMANA, kanal/stop), CV_GOTOWE, CZEKA i CV_W_TOKU."""

    def setUp(self):
        super().setUp()
        self._token = TOKEN

    def test_625_11501_zatrzymana_kanal_stop_pokazuje_powod_bez_pisanie_zakonczone(self):
        # Zapisz bieżący bieg kroków (po przejściu do WYBRANA, jak w produkcji), z `kanal` = `stop`
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        self.addCleanup(s.zamknij)
        bieg = st.teraz()
        for krok, wynik in (("wiersz", "ok"), ("tryb", "ok"), ("kanal", "stop")):
            s.zapisz_krok(
                625,
                11501,
                {
                    "bieg": bieg,
                    "krok": krok,
                    "poczatek": bieg,
                    "czas_s": 0.4,
                    "wynik": wynik,
                    "powod": POWOD_11501 if wynik == "stop" else "",
                },
            )

        # Karta postępu po zakończeniu (fragment/postep/625/11501)
        kod, tresc, _ = self._zadanie("GET", "fragment/postep/625/11501")
        self.assertEqual(kod, 200)
        d = json.loads(tresc)
        self.assertFalse(d["dalej"])
        self.assertNotIn("Pisanie zakończone", d["html"])
        self.assertIn("is-warn", d["html"])
        self.assertIn("Link do innej oferty", d["html"])
        self.assertIn("Link do aplikowania prowadzi do innej oferty, więc nie zacząłem pisać CV", d["html"])
        self.assertIn(URL_WIERSZA, d["html"])
        self.assertIn(URL_STRONY, d["html"])
        self.assertIn("Pisz mimo to", d["html"])
        self.assertIn("Odrzuć ofertę", d["html"])
        self.assertIn("✗", d["html"])

        # Ekran oferty /oferta/625/11501 pokazuje powód zatrzymania i brak „Pisanie zakończone”
        kod_o, html_o, _ = self._zadanie("GET", "oferta/625/11501")
        self.assertEqual(kod_o, 200)
        self.assertNotIn("Pisanie zakończone", html_o)
        self.assertIn("Link do innej oferty", html_o)
        self.assertIn("Link do aplikowania prowadzi do innej oferty, więc nie zacząłem pisać CV", html_o)

    def test_link_pod_nieudanym_krokiem_na_obu_ekranach(self):
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        self.addCleanup(s.zamknij)
        for powod in ("kanał: brak darmowej ścieżki aplikowania: zwiad bez wyniku", "kanał płatny"):
            s.db.execute("UPDATE aplikacje SET powod=? WHERE tab=625 AND wiersz=11501", (powod,))
            s.db.commit()
            for adres in ("fragment/postep/625/11501", "oferta/625/11501", "?oferta=625-11501"):
                with self.subTest(powod=powod, adres=adres):
                    kod, tresc, _ = self._zadanie("GET", adres)
                    self.assertEqual(kod, 200)
                    html = json.loads(tresc)["html"] if adres.startswith("fragment/") else tresc
                    if adres.startswith("oferta/"):
                        self.assertNotIn('id="postep"', html)
                        self.assertIn('id="wybierz-link"', html)
                        self.assertIn("Brak linku formularza", html)
                        self.assertIn("Dodaj link do formularza", html)
                        self.assertIn('value="pisz_z_linkiem"', html)
                        self.assertIn('name="kanal_url"', html)
                    else:
                        krok = re.search(r'<li[^>]*is-blad[^>]*>.*?</li>\s*<li class="cv-postep-pod-li">.*?</li>', html, re.S)  # krok ✗ i wiersz pod nim
                        self.assertIsNotNone(krok)
                        self.assertIn("Sprawdzam, gdzie się aplikuje", krok[0])
                        self.assertIn('value="pisz_z_linkiem"', krok[0])
                        self.assertIn('name="kanal_url"', krok[0])
                        self.assertIn("Nie znalazłem formularza zgłoszeniowego. Jeśli masz link, wklej go:", krok[0])
                    self.assertNotIn("pisanie CV zacznie się wkrótce", html)

    def test_niepewny_adres_zwiadu_jest_w_polu_pod_krokiem(self):
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        self.addCleanup(s.zamknij)
        s.db.execute(
            "UPDATE aplikacje SET powod=? WHERE tab=625 AND wiersz=11501",
            ("kanał: brak darmowej ścieżki aplikowania: zwiad bez wyniku",),
        )
        s.db.commit()
        teczka.zapisz(self.kat_11501, "_surowe/zwiad-kanalu.json", {
            "kanal_url": "https://firma.pl/kariera/x", "zyje": "NIEPEWNE",
        })
        _, tresc, _ = self._zadanie("GET", "fragment/postep/625/11501")
        html = json.loads(tresc)["html"]
        krok = re.search(r'<li[^>]*is-blad[^>]*>.*?</li>\s*<li class="cv-postep-pod-li">.*?</li>', html, re.S)  # krok ✗ i wiersz pod nim
        self.assertIsNotNone(krok)
        self.assertIn('value="https://firma.pl/kariera/x"', krok[0])
        self.assertIn("Nie znalazłem formularza zgłoszeniowego. Jeśli masz link, wklej go:", krok[0])
        self.assertIn("Znalazłem tę stronę, sprawdź ją", krok[0])

    def test_cv_gotowe_daje_przycisk_do_wyniku_a_cv_w_toku_karte_postepu_z_odswiezaniem(self):
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        self.addCleanup(s.zamknij)

        # Oferta CV_GOTOWE
        o_got = {"tab": 625, "id": 11510, "firma": "Beta", "tytul": "AI Manager", "url": "https://example.test/11510"}
        for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            s.przejdz(625, 11510, stan_doc, "automat", "teczka: ok", o_got)
        kat_cv = teczka.zaloz(Path(self.kon["sciezki.wyniki"]), o_got, "b10", DZIS)
        (kat_cv / "CV-Test.pdf").write_bytes(b"%PDF-1.4")
        (kat_cv / "do-wysylki.json").write_text(json.dumps({"cv": "CV-Test.pdf", "list": None}), encoding="utf-8")

        kod_g, tresc_g, _ = self._zadanie("GET", "fragment/postep/625/11510")
        self.assertEqual(kod_g, 200)
        dg = json.loads(tresc_g)
        self.assertFalse(dg["dalej"])
        self.assertIn("is-ok", dg["html"])
        self.assertIn("CV i list gotowe", dg["html"])
        self.assertIn('href="oferta/625/11510"', dg["html"])
        self.assertIn("Pokaż wynik", dg["html"])
        self.assertNotIn("Pisanie zakończone", dg["html"])

        # Oferta CV_W_TOKU
        o_tok = {"tab": 625, "id": 11511, "firma": "Gamma", "tytul": "Product Lead", "url": "https://example.test/11511"}
        for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            s.przejdz(625, 11511, stan_doc, "automat", "pisanie", o_tok)

        kod_t, html_t, _ = self._zadanie("GET", "oferta/625/11511")
        self.assertEqual(kod_t, 200)
        self.assertIn(f'id="postep" data-odswiez="fragment/postep/625/11511" data-co="{odswiez.CO_POSTEP}"', html_t)
        self.assertIn("<h2>Piszę CV</h2>", html_t)
        self.assertIn("Oczekuję na rozpoczęcie kroku", html_t)

        kod_tf, tresc_tf, _ = self._zadanie("GET", "fragment/postep/625/11511")
        self.assertEqual(kod_tf, 200)
        self.assertTrue(json.loads(tresc_tf)["dalej"])

        # Oferta CZEKA
        o_cz = {"tab": 625, "id": 11512, "firma": "Omega", "tytul": "Head of AI", "url": "https://example.test/11512"}
        for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA):
            s.przejdz(625, 11512, stan_doc, "automat", "czeka na odpowiedzi: 2 (pytania.md)", o_cz)
        kod_c, tresc_c, _ = self._zadanie("GET", "fragment/postep/625/11512")
        self.assertEqual(kod_c, 200)
        dc = json.loads(tresc_c)
        self.assertFalse(dc["dalej"])
        self.assertIn("is-warn", dc["html"])
        self.assertIn("Czeka na Twoje odpowiedzi", dc["html"])
        self.assertIn('href="baza/pytania"', dc["html"])
        self.assertNotIn("Pisanie zakończone", dc["html"])


POWOD_BEZ_LINKU = "kanał: brak darmowej ścieżki aplikowania: zwiad bez wyniku"


def strony_i_fragment_po_zatrzymaniu(kat: Path) -> tuple[dict[str, str], dict]:
    """Oba ekrany oferty 625/11501 złożone w stanie WYBRANA i odpowiedź `fragment/postep` po zatrzymaniu, bez serwera."""
    kon, _ = swiat_11501(kat)
    s = st.Stan(kon["sciezki.stan_db"], 2)

    def ustaw(stan: str, powod: str) -> Widok:
        s.db.execute("UPDATE aplikacje SET stan=?, powod=? WHERE tab=625 AND wiersz=11501", (stan, powod))
        s.db.commit()
        return Widok(kon, s, strona.znacznik(TOKEN), True)

    try:
        w = ustaw(st.WYBRANA, "wybrana z panelu")
        strony = {
            "oferta": oferta_ekran.strona_oferta(w, 625, 11501),
            "dzis": strona_pulpit.strona_pulpit(w, {"oferta": ["625-11501"]}),
        }
        return strony, oferta_stan_zywy.fragment_postepu(ustaw(st.ZATRZYMANA, POWOD_BEZ_LINKU), 625, 11501)
    finally:
        s.zamknij()


def test_naglowek_strony_wczytanej_jako_wybrana_po_zatrzymaniu_pokazuje_stan_zatrzymania(tmp_path):
    """Strona otwarta w czasie biegu (WYBRANA) po zatrzymaniu na kroku kanał nie zostaje z „Wybrana…” w nagłówku.

    Tę samą podmianę wykonaną przez `panel_odswiez.js` sprawdza `test_oferta_wymogi_uzup_zywe.py` we wspólnej przeglądarce.
    """
    strony, d = strony_i_fragment_po_zatrzymaniu(tmp_path)
    for nazwa, h in strony.items():
        assert "pisanie CV zacznie się wkrótce" in h, nazwa
        assert 'data-stan-oferty="625/11501"' in h, nazwa
    assert 'data-odswiez="fragment/postep/625/11501"' in strony["oferta"]

    assert d["dalej"] is False
    assert d["oferta"] == "625/11501"
    assert set(d["stan"]) == {
        "oferta-plakietka", "oferta-linia", "oferta-kroki", "oferta-wymogi", "oferta-tryb", "dzis-plakietka",
    }
    assert 'value="pisz_z_linkiem"' in d["html"]
    znaczek = escape(opis_stanu.opisz(st.ZATRZYMANA, POWOD_BEZ_LINKU).znaczek)
    obce = (
        '<b data-stan-oferty="625/9" data-stan-rodzaj="dzis-plakietka">Inna</b>'
        '<b data-stan-oferty="625/11501" data-stan-rodzaj="nieznany">Bez zmian</b>'
    )
    for nazwa, h in strony.items():
        po = _podmien_stan(h + obce, d["oferta"], d["stan"])
        assert po.endswith(obce), nazwa
        rodzaje = set(re.findall(r'data-stan-oferty="625/11501" data-stan-rodzaj="([^"]+)"', h))
        assert rodzaje and rodzaje <= set(d["stan"]), nazwa
        for rodzaj in rodzaje:
            assert f'data-stan-rodzaj="{rodzaj}"' in po and d["stan"][rodzaj] in po, (nazwa, rodzaj)
        po = re.sub(r'(<div id="postep"[^>]*>).*?(<div class="cv-offer-grid">|$)', lambda m: m.group(1) + d["html"] + "</div>" + m.group(2), po, count=1, flags=re.S)
        assert "pisanie CV zacznie się wkrótce" not in po, nazwa
        assert znaczek in po, nazwa


if __name__ == "__main__":
    unittest.main()
