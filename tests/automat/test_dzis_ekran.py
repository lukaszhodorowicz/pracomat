"""Testy zadań na ekranie Dziś, szczegółów ofert i akcji panelu."""

from __future__ import annotations

import datetime
import http.client
import os
import re
import shutil
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import pomoc
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle
from pomoc_wysylka import gotowa_wysylka

from automat import ikony, kryteria, serwer_strony as sv, stan as st, strona, wybor
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok

TOKEN = "tajny-token-dzis-testowy-01"
DZIS = datetime.date(2026, 12, 1)


def _oferta_mag(
    id_: int,
    tytul: str,
    firma: str,
    zrodlo: str,
    pobrano: str,
    ocena: str,
    powod_odsiewu: str,
    lokalizacja: str = "Polska",
    work_mode: str = "W pełni zdalnie",
    salary: str = "",
    kryt: list[dict] | None = None,
    triaz: str = "KANDYDAT",
    url: str = "",
    ocena_trybu: str = '',
) -> dict:
    portal = zrodlo.split(":", 1)[1] if ":" in zrodlo else zrodlo
    return {
        "id": id_,
        "tytul": tytul,
        "firma": firma,
        "zrodlo": zrodlo,
        "pobrano": pobrano,
        "posted": pobrano[:10],
        "url": url or f"https://{portal}.example.test/job/{id_}",
        "kanal_url": f"https://jobs.lever.co/firma/{id_}",
        "lokalizacja": lokalizacja,
        "work_mode": work_mode,
        "salary": salary,
        "triaz": triaz,
        "ocena": ocena,
        "powod_odsiewu": powod_odsiewu,
        "kryteria": kryteria.zapisz_json(kryt) if kryt else "",
        'ocena_trybu': ocena_trybu,
        "opis": "Pełny opis ogłoszenia zdalnego.",
    }


class SwiatDzis(unittest.TestCase):
    """Prawdziwy serwer HTTP z kilkoma ofertami do decyzji, różnymi źródłami, ocenami, datami i kryteriami."""

    def setUp(self):
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        self.kon = pomoc.kon(2)
        self.kon.dane["strona"]["token"] = TOKEN
        self.kon.dane["sciezki"]["stan_db"] = str(self.kat / "stan.db")
        self.kon.dane["sciezki"]["wyniki"] = str(self.kat / "wyniki")
        self.kon.dane["magazyn"] = "sqlite"
        self.kon.dane["sqlite"] = {"plik": str(self.kat / "oferty.db"), "tabele": [625, 624]}

        self.dane_bazy = self.kat / "dane"
        shutil.copytree(pomoc.KORZEN / "dane" / "przyklad", self.dane_bazy)
        self.kon.dane["sciezki"]["dane"] = str(self.dane_bazy)
        profil = self.kat / "kandydat.toml"
        profil.write_text(
            '[preferencje]\nstanowiska = ["Analityk"]\ntryb_pracy = "tylko zdalna"\nprog_stawki = 12000\n'
            '[stale_odpowiedzi]\nangielski = true\nsponsoring_wizy = false\n',
            encoding="utf-8",
        )
        self.kon.dane["sciezki"]["kandydat"] = str(profil)

        wczoraj = (DZIS - datetime.timedelta(days=1)).isoformat()
        piec_dni = (DZIS - datetime.timedelta(days=5)).isoformat()
        stare = (DZIS - datetime.timedelta(days=12)).isoformat()
        dzis_iso = DZIS.isoformat()

        self.kryteria_a = [
            {"klucz": "stanowisko", "nazwa": "Stanowisko z Twojej listy", "werdykt": "tak", "uzasadnienie": "Analityk systemów AI"},
            {"klucz": "stawka", "nazwa": "Stawka od Twojego progu", "werdykt": "brak", "uzasadnienie": "Ogłoszenie nie mówi"},
            {"klucz": "angielski", "nazwa": "Angielski roboczy", "werdykt": "brak", "uzasadnienie": "Ogłoszenie nie mówi"},
        ]
        self.oferty = [
            _oferta_mag(
                10,
                "PPC Marketing Specialist",
                "Adsfera",
                "czujka:nofluffjobs",
                f"{piec_dni}T09:00:00Z",
                "78% (mediana z 3, wstępna)",
                "Meta Ads i Google Ads w pełni zdalnie.\nCYTAT: PPC Marketing Specialist – 100% zdalnie",
                salary="B2B 8 000–11 000 zł/mies.",
                url="https://nofluffjobs.com/job/10",
            ),
            _oferta_mag(
                11,
                "System Analyst – AI",
                "Altavia Systems",
                "czujka:pracuj",
                f"{dzis_iso}T08:30:00Z",
                "88% (mediana z 3, wstępna)",
                "Projektowanie agentów AI i integracji MCP.\nCYTAT: Praca w pełni zdalna: tak",
                lokalizacja="Cała Polska",
                work_mode="w pełni zdalnie",
                salary="B2B 110–130 zł netto/godz.",
                kryt=self.kryteria_a,
                ocena_trybu='{"werdykt":"nie_pasuje","cytat":"Wymagane 2 dni w biurze"}',
                url="https://www.pracuj.pl/praca/11",
            ),
            _oferta_mag(
                12,
                "AI Growth Operator",
                "Nodewave",
                "czujka:linkedin",
                f"{wczoraj}T14:00:00Z",
                "84% (mediana z 3, wstępna)",
                "Praktyczny growth oparty na agentach AI.\nCYTAT: Fully remote work on European hours.",
                lokalizacja="Europa",
                work_mode="zdalnie",
                salary="",
                url="https://www.linkedin.com/jobs/view/12",
            ),
            _oferta_mag(
                13,
                "Starsza Rola SEO",
                "Searchly",
                "czujka:linkedin",
                f"{stare}T10:00:00Z",
                "72% (mediana z 3, wstępna)",
                "SEO i GEO z testami A/B.",
                url="https://www.linkedin.com/jobs/view/13",
            ),
        ]

        m = MagazynSqlite(self.kon)
        m.wstaw(625, self.oferty, zachowaj_id=True)
        m.zamknij()

        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        bieg = wybor.wybierz(
            [
                {
                    "tab": 625,
                    "id": o["id"],
                    "firma": o["firma"],
                    "tytul": o["tytul"],
                    "url": o["url"],
                    "job_id": f"j-{o['id']}",
                    "kanal": "lever",
                    "kanal_url": o["kanal_url"],
                    "triaz": "KANDYDAT",
                    "ocena": o["ocena"],
                    "posted": o["posted"],
                    "pobrano": o["pobrano"],
                    "lokalizacja": o["lokalizacja"],
                    "salary": o["salary"],
                    "powod_odsiewu": o["powod_odsiewu"],
                    "kryteria": o["kryteria"],
                    "status": "",
                }
                for o in self.oferty[:3]
            ],
            [],
            [],
            self.kon,
            None,
            DZIS,
            0,
        )
        # Gotowe CV dla starszej oferty #13 ma pierwszeństwo przed oceną zapisaną w magazynie.
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            s.przejdz(
                625,
                13,
                do,
                "automat",
                "teczka: gotowa",
                {"tab": 625, "id": 13, "firma": "Searchly", "tytul": "Starsza Rola SEO", "url": "https://www.linkedin.com/jobs/view/13"},
            )
        s.zapisz_bieg(bieg)
        s.zamknij()

        self.mag = AtrapaMagazynu()
        self.zn = strona.znacznik(TOKEN)
        patch = mock.patch.object(
            sv, "Widok", side_effect=lambda *a, **k: Widok(*a, **k, dzis=DZIS, dzis_warszawa=DZIS)
        )
        patch.start()
        self.addCleanup(patch.stop)
        self.serwer = sv.zrob_serwer(self.kon, self.mag)
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def zadanie(self, metoda: str, sciezka: str, cialo: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        nag = {"Content-Type": "application/x-www-form-urlencoded"} if cialo is not None else {}
        c.request(metoda, f"/{TOKEN}/{sciezka}", urllib.parse.urlencode(cialo) if cialo is not None else None, nag)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")

    def html(self, sciezka: str = "") -> str:
        kod, _, tresc = self.zadanie("GET", sciezka)
        self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
        return tresc

    def widok(self, aktywna: bool = True) -> Widok:
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        self.addCleanup(s.zamknij)
        return Widok(self.kon, s, self.zn, aktywna=aktywna, dzis=DZIS, dzis_warszawa=DZIS)


class TestEkranDzisListaISzczegoly(SwiatDzis):
    def test_nowe_oferty_sa_posortowane_i_maja_uzasadnienie(self):
        h = self.html("")
        nowe = h.split('data-zadania="nowe"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Projektowanie agentów AI i integracji MCP.", nowe)
        self.assertIn("Pisz CV", nowe)
        self.assertIn("Odrzuć ofertę", nowe)
        self.assertIn('href="oferta/625/11?wroc=.%2F">System Analyst – AI</a>', nowe)
        self.assertNotIn("Podgląd oferty", nowe)
        self.assertLess(nowe.index("System Analyst – AI"), nowe.index("AI Growth Operator"))
        self.assertNotIn("PPC Marketing Specialist", nowe)
        self.assertIn('href="oferty?zalegle=1"', h)

    def test_szczegoly_maja_kryteria_i_akcje(self):
        h = self.html("?oferta=625-11")
        art_m = re.search(r"<article\b[^>]*>(.*?)</article>", h, re.S)
        self.assertIsNotNone(art_m, "brak karty szczegółów wybranej oferty po prawej")
        art = art_m.group(1)
        self.assertEqual(art.count('aria-label="Zapytaj agenta"'), 1)
        self.assertIn("System Analyst – AI", art)
        self.assertIn("Altavia Systems", art)
        self.assertIn("88%", art)
        self.assertIn("pracuj.pl", art)
        self.assertIn("B2B 110–130 zł netto/godz.", art)
        self.assertIn("Cała Polska", art)
        self.assertIn("Dlaczego pasuje", art)
        self.assertIn("Projektowanie agentów AI i integracji MCP.", art)
        self.assertIn("<blockquote", art)
        self.assertIn("Praca w pełni zdalna: tak", art)
        # Kryteria z zadania cv-match-11: tak / nie / brak + link do ustawień
        self.assertIn("Twoje kryteria", art)
        self.assertIn('href="ustawienia/profil"', art)
        self.assertIn("Stanowisko z Twojej listy", art)
        self.assertIn('aria-label="spełnia"', art)
        self.assertIn("Tryb pracy", art)
        self.assertIn('aria-label="nie spełnia"', art)
        # Kryteria usunięte z mapy nie wracają ani ze starego profilu, ani ze starego zapisu oferty
        self.assertNotIn("Angielski roboczy", art)
        self.assertNotIn("Bez sponsorowania wizy", art)
        self.assertIn('aria-label="ogłoszenie nie mówi"', art)
        # Przyciski i link do ogłoszenia
        self.assertIn("Napisz CV", art)
        self.assertIn("Zapytaj agenta", art)
        self.assertIn(ikony.SCIEZKI["message-question"], art)
        self.assertIn("Odrzuć ofertę", art)
        self.assertIn("Otwórz ogłoszenie", art)
        self.assertRegex(art, r'href="https://www\.pracuj\.pl/praca/11"[^>]*rel="noopener noreferrer"')
        # Brak list rozwijanych <select> na całym ekranie Dziś
        self.assertNotIn("<select", h)

    def test_wybor_innej_oferty_przez_parametr_adresu_pokazuje_jej_szczegoly(self):
        h = self.html("?oferta=625-12")
        art = re.search(r"<article\b[^>]*>(.*?)</article>", h, re.S).group(1)
        self.assertIn("AI Growth Operator", art)
        self.assertIn("Nodewave", art)
        self.assertIn("84%", art)
        self.assertIn("Firma nie podała", art)
        self.assertIn("Fully remote work on European hours.", art)
        self.assertRegex(art, r'href="https://www\.linkedin\.com/jobs/view/12"')


class TestEkranDzisRegresje(SwiatDzis):
    def test_link_z_zadania_otwiera_oferte_i_wraca_do_dzis(self):
        h = self.html("")
        self.assertIn('href="oferta/625/12?wroc=.%2F"', h)
        karta = self.html("oferta/625/12?wroc=.%2F")
        self.assertIn("AI Growth Operator", karta)
        self.assertRegex(karta, r'href="./"[^>]*>[^<]*(?:<svg.*?</svg>)?[^<]*Wróć do ofert')

    def test_podglad_ma_sticky_i_mobilny_powrot_do_listy(self):
        h = self.html("?kiedy=wszystkie&oferta=625-12")
        self.assertIn('id="cv-dzis-podglad"', h)
        self.assertRegex(h, r"position:\s*sticky")
        self.assertRegex(h, r"#cv-dzis-podglad:target[^}]*position:\s*fixed")
        self.assertIn("Wróć do listy", h)
        js = self.html("panel.js")
        self.assertIn('href="./"', h)
        self.assertIn('".cv-dzis-item"', js)
        self.assertIn('toggleAttribute("data-dzis-otwarty"', js)
        self.assertIn("window.history.back()", js)

    def test_potwierdzenia_maja_jedna_oferte_i_trzy_akcje(self):
        w = self.widok()
        bieg = w.s.ostatni_bieg()["wynik"]
        bieg["do_potwierdzenia"] = [{
            **self.oferty[0], "tab": 625, "id": 99, "tytul": "Oferta do sprawdzenia",
            "pobrano": DZIS.isoformat(), "triaz": "DO_POTWIERDZENIA_TRYB", "work_mode": "Remote",
        }]
        w.s.zapisz_bieg(bieg)
        h = self.html("")
        przed, sekcja = h.split('id="cv-dzis-potwierdzenia"', 1)
        self.assertNotIn("Oferta do sprawdzenia", przed)
        for napis in ("Oferta do sprawdzenia", ">Tak, pisz CV<", ">Nie, odrzuć<", "tryb pracy pasuje do Twojego Profilu"):
            self.assertIn(napis, sekcja)
        self.assertNotIn("Pomiń", sekcja)

    def test_zapisana_martwa_oferta_nie_proponuje_cv(self):
        from automat import teczka

        w = self.widok()
        o = self.oferty[1]
        for stan in (st.WYBRANA, st.ZWIAD, st.ZATRZYMANA):
            w.s.przejdz(625, 11, stan, "automat", "kanał: brak darmowej ścieżki aplikowania", o)
        kat = w.wyniki / "wygasla"
        teczka.zapisz(kat, teczka.ZNACZNIK, {"tab": 625, "wiersz": 11})
        # Późniejsze sprawdzenie przed wysłaniem ma pierwszeństwo przed wcześniejszym wynikiem z potoku.
        teczka.zapisz(kat, "_surowe/zywotnosc.json", {"werdykt": "ZYWA"})
        teczka.zapisz(kat, "zywotnosc.json", {"werdykt": "MARTWA", "cytat": "HTTP 404"})
        h = self.html("?kiedy=wszystkie&oferta=625-11")
        art = re.search(r"<article\b.*?</article>", h, re.S).group(0)
        self.assertIn('data-zadania="blokady"', h)
        self.assertIn("Ogłoszenie wygasło", art)
        self.assertNotIn("Pisz mimo to", art)
        self.assertNotIn('name="akcja" value="pisz_mimo_to"', art)
        self.assertNotIn('name="akcja" value="napisz"', art)

    def test_wygasla_oferta_do_decyzji_nie_proponuje_cv(self):
        from automat import teczka

        w = self.widok()
        kat = w.wyniki / "wygasla_decyzja"
        teczka.zapisz(kat, teczka.ZNACZNIK, {"tab": 625, "wiersz": 11})
        teczka.zapisz(kat, "zywotnosc.json", {"werdykt": "MARTWA", "cytat": "HTTP 404"})
        h = self.html("?oferta=625-11")
        art = re.search(r"<article.*?</article>", h, re.S).group(0)
        self.assertIn("Ogłoszenie wygasło", art)
        self.assertNotIn('name="akcja" value="napisz"', art)

    def test_wygasla_oferta_do_potwierdzenia_nie_proponuje_cv(self):
        from automat import teczka

        w = self.widok()
        bieg = w.s.ostatni_bieg()["wynik"]
        bieg["do_potwierdzenia"] = [{
            **self.oferty[0], "tab": 625, "id": 99, "tytul": "Wygasła oferta do sprawdzenia",
            "triaz": "DO_POTWIERDZENIA_TRYB", "pobrano": DZIS.isoformat(),
        }]
        w.s.zapisz_bieg(bieg)
        kat = w.wyniki / "wygasla_do_potwierdzenia"
        teczka.zapisz(kat, teczka.ZNACZNIK, {"tab": 625, "wiersz": 99})
        teczka.zapisz(kat, "_surowe/zywotnosc.json", {"werdykt": "MARTWA", "cytat": "Ogłoszenie wygasło"})

        sekcja = self.html("?kiedy=wszystkie").split('id="cv-dzis-potwierdzenia"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Wygasła oferta do sprawdzenia", sekcja)
        self.assertIn("oferta wygasła", sekcja)
        self.assertIn(">Nie, odrzuć<", sekcja)
        self.assertIn(">Zobacz ofertę<", sekcja)
        self.assertNotIn("Tak, pisz CV", sekcja)
        self.assertNotIn('name="akcja" value="napisz"', sekcja)


    def test_pusty_profil_pokazuje_link_zamiast_dawnych_kryteriow(self):
        Path(self.kon.dane["sciezki"]["kandydat"]).write_text("", encoding="utf-8")
        h = self.html("?kiedy=wszystkie&oferta=625-11")
        self.assertIn('Nie ustawiłeś jeszcze żadnych kryteriów.', h)
        self.assertIn('<a href="ustawienia/profil">Ustaw je w profilu</a>', h)
        self.assertNotIn("Stanowisko z Twojej listy", h)


    def test_zadania_w_390px_i_na_desktopie_playwright(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            self.skipTest("Brak Playwright")
        with pomoc.katalog_tmp_chrome() as kat_tmp, sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                self.skipTest("Brak Chromium dla Playwright")
            try:
                browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            except Error as e:
                self.skipTest(str(e))
            try:
                for width in (390, 1280):
                    page = browser.new_page(viewport={"width": width, "height": 900})
                    page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/")
                    nowe = page.locator('[data-zadania="nowe"]')
                    self.assertTrue(nowe.get_by_role("button", name="Pisz CV").first.is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                    nowe.get_by_role("link", name="AI Growth Operator").click()
                    self.assertIn("/oferta/625/12", page.url)
                    page.close()
            finally:
                browser.close()



class TestEkranDzisFiltry(SwiatDzis):
    def test_filtry_listy_ofert_nie_zmieniaja_zadan_dzisiaj(self):
        h = self.html("")
        h_parametry = self.html("?portal=linkedin&ocena_od=85")
        self.assertEqual(re.findall(r'data-zadania="\w+" data-liczba="\d+"', h),
                         re.findall(r'data-zadania="\w+" data-liczba="\d+"', h_parametry))
        self.assertIn("AI Growth Operator", h_parametry)
        self.assertIn("System Analyst – AI", h_parametry)

    def test_link_do_zaleglosci_pokazuje_wlasciwe_oferty(self):
        h = self.html("oferty?zalegle=1")
        self.assertIn("PPC Marketing Specialist", h)
        self.assertNotIn("System Analyst – AI", h)
        self.assertNotIn("Starsza Rola SEO", h)

    def test_pusty_ekran_gdy_nie_ma_zadnych_ofert_do_decyzji(self):
        from automat import strona_pulpit

        kon = pomoc.kon(2)
        kon.dane["sciezki"]["wyniki"] = str(self.kat / "puste-wyniki")
        s = st.Stan(":memory:", 2)
        self.addCleanup(s.zamknij)
        w = Widok(kon, s, self.zn, dzis=DZIS, dzis_warszawa=DZIS)
        h = strona_pulpit.strona_pulpit(w, {})
        self.assertIn("Masz dziś 0 spraw do załatwienia", h)
        self.assertNotIn("data-zadania=", h)
        self.assertNotIn("<article", h)


class TestEkranDzisAkcje(SwiatDzis):
    def _formularze_klik(self, html: str) -> list[dict]:
        """Wyciąga wszystkie formularze POST action='klik' jako słowniki pól."""
        wynik = []
        for form in re.findall(r'<form\b[^>]*action="klik"[^>]*>(.*?)</form>', html, re.S):
            pola = dict(re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', form))
            if pola:
                wynik.append(pola)
        return wynik

    def test_formularze_napisz_zapytaj_pomin_wysylaja_te_same_zadania_co_dzis(self):
        h = self.html("?oferta=625-11")
        art = re.search(r"<article\b[^>]*>(.*?)</article>", h, re.S).group(1)
        formularze = self._formularze_klik(art)
        # Pierwszy formularz każdej akcji (główny pasek akcji: Napisz CV, Zapytaj agenta oraz modal Odrzuć ofertę)
        wg_akcji: dict[str, dict] = {}
        for f in formularze:
            if "akcja" in f and f["akcja"] not in wg_akcji:
                wg_akcji[f["akcja"]] = f

        self.assertIn("napisz", wg_akcji)
        self.assertIn("zapytaj", wg_akcji)
        self.assertIn("odrzuc", wg_akcji)
        for akcja in ("napisz", "zapytaj", "odrzuc"):
            f = wg_akcji[akcja]
            self.assertEqual(f["tab"], "625")
            self.assertEqual(f["wiersz"], "11")
            self.assertEqual(f["znacznik"], self.zn)
        # Modal „Odrzuć ofertę” ma klikane kafelki powodów z listy konfiguracji bez <select>
        self.assertNotIn("<select", art)
        for powod in strona.POWODY_ODRZUTU:
            self.assertIn(f'name="powod" value="{powod}"', art)

        # Wysłanie formularza odrzucenia z kafelka na /klik daje 303 i przenosi ofertę #11 do ODRZUCONA
        dane_odrzuc = {**wg_akcji["odrzuc"], "powod": strona.POWODY_ODRZUTU[0]}
        kod, nag, tresc = self.zadanie("POST", "klik", dane_odrzuc)
        self.assertEqual(kod, 303, tresc)
        self.assertEqual(nag["Location"], f"/{TOKEN}/")
        s = st.Stan(self.kon["sciezki.stan_db"], 2, tylko_odczyt=True)
        try:
            self.assertEqual(s.stan_wiersza(625, 11), st.ODRZUCONA)
        finally:
            s.zamknij()

        # Kolejna oferta (#12) dostaje kliknięcie „Napisz CV” -> 303 na stronę oferty i stan WYBRANA
        h2 = self.html("?oferta=625-12")
        art2 = re.search(r"<article\b[^>]*>(.*?)</article>", h2, re.S).group(1)
        f_napisz = next(f for f in self._formularze_klik(art2) if f.get("akcja") == "napisz")
        self.assertEqual(f_napisz["wiersz"], "12")
        with mock.patch("automat.potok_w_tle.uruchom"):
            kod2, nag2, tresc2 = self.zadanie("POST", "klik", f_napisz)
        self.assertEqual(kod2, 303, tresc2)
        self.assertEqual(nag2["Location"], f"/{TOKEN}/oferta/625/12")

        # Akcja „Zapytaj agenta” wysyła akcja=zapytaj na /klik
        h3 = self.html("?oferta=625-10")
        art3 = re.search(r"<article\b[^>]*>(.*?)</article>", h3, re.S).group(1)
        f_zap = next(f for f in self._formularze_klik(art3) if f.get("akcja") == "zapytaj")
        with mock.patch("automat.agent_oferty.klik", return_value=(303, "")) as m_zap:
            kod3, nag3, _ = self.zadanie("POST", "klik", f_zap)
        self.assertEqual(kod3, 303)
        self.assertTrue(nag3["Location"].endswith("/oferta/625/10#agent"))
        m_zap.assert_called_once()

    def test_chipy_zrodel_przelaczaja_sie_i_na_sucho_blokuje_przyciski_bez_skryptow(self):
        from automat import dzis_filtry as df, strona_pulpit

        # Przełączanie chipów źródeł: wyłączenie jednego zostawia pozostałe, wyłączenie ostatniego daje _brak
        f0 = df.FiltryDzis.z_zapytania({})
        wszystkie = ["linkedin", "nofluffjobs", "pracuj"]
        adres1 = f0.adres_przelacz_zrodlo("pracuj", wszystkie)
        self.assertIn("zrodlo=linkedin", adres1)
        self.assertIn("zrodlo=nofluffjobs", adres1)
        self.assertNotIn("pracuj", adres1)

        f1 = df.FiltryDzis.z_zapytania({"zrodlo": ["pracuj"]})
        self.assertEqual(f1.adres_przelacz_zrodlo("pracuj", wszystkie), "./?zrodlo=_brak")
        f_brak = df.FiltryDzis.z_zapytania({"zrodlo": ["_brak"]})
        self.assertEqual(f_brak.adres_przelacz_zrodlo("pracuj", wszystkie), "./?zrodlo=pracuj")

        # Tryb --na-sucho: wszystkie przyciski submit są wyłączone, jedyny skrypt to lokalny panel.js
        h_sucho = strona_pulpit.strona_pulpit(self.widok(aktywna=False), {"kiedy": ["wszystkie"]})
        self.assertEqual(re.findall(r"<script[^>]*>", h_sucho), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", h_sucho)
        przyciski = re.findall(r'<button type="submit"[^>]*>', h_sucho)
        self.assertTrue(przyciski)
        self.assertTrue(all(" disabled" in p for p in przyciski))
        agent = re.search(r'<button\b[^>]*\bdata-agent-katalog\b[^>]*>', h_sucho)
        self.assertIsNotNone(agent)
        self.assertIn(" disabled", agent.group())

    def test_oferta_cv_gotowe_ma_przyciski_wysylki_ze_spisu_2_2_i_zachowuje_baze_i_dziennik(self):
        s = st.Stan(self.kat / "stan.db", 2)
        gotowa_wysylka(self.kon, s, {"tab": 625, "id": 13, "firma": "Firma", "tytul": "Rola"})
        s.zamknij()
        h = self.html("?oferta=625-13")
        art = re.search(r"<article\b[^>]*>(.*?)</article>", h, re.S).group(1)
        akcje = {f["akcja"] for f in self._formularze_klik(art)}
        self.assertTrue({"wyslij", "proba", "reczna", "odrzuc", "zapytaj"} <= akcje, akcje)
        # Informacje z dawnego pulpitu nie znikają: baza faktów / gotowość i Dziennik pracy
        self.assertIn('href="baza"', h)
        self.assertIn('href="dziennik"', h)


if __name__ == "__main__":
    unittest.main()
