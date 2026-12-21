"""Testy nowego ekranu „Wszystkie oferty” (Tabler 1.4.0, makieta Oferty.dc.html):
zakładki stanów z liczbami, chipy źródeł (włącz/wyłącz kliknięciem), grupy przycisków
„Ocena od”, „Kiedy znaleziona” (Dziś, 7 dni, 30 dni, Wszystko) i „Ocena automatu”,
tabela z akcjami (przycisk „Pisz CV” z napisem, okrągły dymek Asystenta), brak <select> i pól dat.
"""

import datetime
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pomoc  # noqa: F401 — ścieżka repozytorium
from pomoc_panel import swiat
from test_oferty_ekran import Baza, wiersz_oferty, wiersze
from test_panel_oferty_dzis import warszawa

from automat import ikony, oferty_ekran, strona, teczka
from automat import oferty_filtry as f
from automat import stan as st
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok

ZAKLADKI_NAZWY = (
    "Wszystkie", "Do decyzji", "Pytania i blokady", "CV gotowe",
    "W trakcie", "Wysłane", "Pominięte", "Odrzucone",
)


def oferty_z_okien(dzis: datetime.date) -> list[dict]:
    """Cztery zmyślone oferty znalezione dziś, 5, 20 i 45 dni temu."""
    d0 = dzis.isoformat()
    d5 = (dzis - datetime.timedelta(days=5)).isoformat()
    d20 = (dzis - datetime.timedelta(days=20)).isoformat()
    d45 = (dzis - datetime.timedelta(days=45)).isoformat()
    return [
        {
            "id": 980,
            "tytul": "Oferta Decyzja 92",
            "firma": "Brightloop",
            "zrodlo": "czujka:rocketjobs",
            "pobrano": f"{d0}T12:00:00Z",
            "url": "https://rocketjobs.example.test/980",
            "lokalizacja": "Polska",
            "work_mode": "Zdalnie",
            "salary": "18 000 PLN",
            "triaz": "KANDYDAT",
            "ocena": "92% (mediana z 3, wstępna)",
        },
        {
            "id": 981,
            "tytul": "Oferta Pytanie 82",
            "firma": "Flowmatic",
            "zrodlo": "czujka:justjoin",
            "pobrano": f"{d5}T10:00:00Z",
            "url": "https://justjoin.example.test/981",
            "lokalizacja": "Wrocław",
            "work_mode": "Zdalnie",
            "salary": "15 000 PLN",
            "triaz": "KANDYDAT",
            "ocena": "82% (mediana z 3, wstępna)",
        },
        {
            "id": 982,
            "tytul": "Oferta CV Gotowe 74",
            "firma": "Palmira",
            "zrodlo": "czujka:pracuj",
            "pobrano": f"{d20}T09:00:00Z",
            "url": "https://pracuj.example.test/982",
            "lokalizacja": "Warszawa",
            "work_mode": "Hybrydowo",
            "salary": "14 000 PLN",
            "triaz": "KANDYDAT",
            "ocena": "74% (mediana z 3, wstępna)",
        },
        {
            "id": 983,
            "tytul": "Oferta Wyslana Stara 65",
            "firma": "Polar Foods",
            "zrodlo": "czujka:nofluffjobs",
            "pobrano": f"{d45}T08:00:00Z",
            "url": "https://nofluffjobs.example.test/983",
            "lokalizacja": "Kraków",
            "work_mode": "Zdalnie",
            "salary": "12 000 PLN",
            "triaz": "KANDYDAT",
            "ocena": "65% (mediana z 3, wstępna)",
        },
    ]


class TestNowyEkranOferty(Baza):
    """Pełny zestaw ofert pokrywający każdą z 6 zakładek, portale, progi ocen i okna czasu."""

    def setUp(self):
        self.uruchom()
        dzis = warszawa()
        m = MagazynSqlite(self.kon)
        m.wstaw(625, oferty_z_okien(dzis), zachowaj_id=True)
        m.zamknij()

        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            for wid, stan_doc, tytul, firma in (
                (981, st.CZEKA, "Oferta Pytanie 82", "Flowmatic"),
                (982, st.CV_GOTOWE, "Oferta CV Gotowe 74", "Palmira"),
                (983, st.WYSLANA, "Oferta Wyslana Stara 65", "Polar Foods"),
            ):
                o = {"tab": 625, "id": wid, "tytul": tytul, "firma": firma, "url": ""}
                s.przejdz(625, wid, st.WYBRANA, "test", "start", o)
                s.przejdz(625, wid, st.ZWIAD, "test", "zwiad", o)
                s.przejdz(625, wid, st.CV_W_TOKU, "test", "pisze", o)
                if stan_doc == st.WYSLANA:
                    s.przejdz(625, wid, st.CV_GOTOWE, "test", "gotowe", o)
                    s.przejdz(625, wid, st.DO_WYSYLKI, "test", "kolejka", o)
                    s.przejdz(625, wid, st.W_WYSYLCE, "test", "wysylka", o)
                s.przejdz(625, wid, stan_doc, "test", "cel", o)
                if stan_doc == st.CZEKA:
                    kat = teczka.zaloz(self.kat / "wyniki", o, "test", dzis)
                    pytania = teczka.Pytania(kat)
                    pytania.dodaj("cv", "Czy możesz pracować zdalnie?", "ogłoszenie", "blokuje")
                    pytania.zapisz(firma)
        finally:
            s.zamknij()

    def test_brak_select_i_pol_dat_na_stronie(self):
        for adres in ("oferty", "oferty?zakladka=decyzja", "oferty?q=AI&ocena_od=70"):
            html = self.html(adres)
            self.assertNotIn("<select", html, adres)
            self.assertNotIn('type="date"', html, adres)

    def test_zakladki_stanow_z_liczbami_i_kazda_zaweza_wyniki(self):
        html = self.html("oferty")
        nav = re.search(r'<nav\b[^>]*aria-label="Stan oferty"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav, "brak nawigacji zakładek stanów")
        for nazwa in ZAKLADKI_NAZWY:
            self.assertIn(nazwa, nav.group(1), nazwa)
        # Każda zakładka ma licznik w plakietce .tab-count
        badges = re.findall(r'<span class="tab-count[^"]*">(\d[\d\s]*)</span>', nav.group(1))
        self.assertEqual(len(badges), len(ZAKLADKI_NAZWY))

        # Każda z konkretnych zakładek zawęża wyniki do właściwych ofert
        oczekiwane = {
            "decyzja": ("Oferta Decyzja 92", "Oferta CV Gotowe 74"),
            "pytania-blokady": ("Oferta Pytanie 82", "Oferta Decyzja 92"),
            "gotowe": ("Oferta CV Gotowe 74", "Oferta Decyzja 92"),
            "wyslana": ("Oferta Wyslana Stara 65", "Oferta Decyzja 92"),
            "pominieta": ("Retail Manager", "Oferta Decyzja 92"),
            "odrzucona": ("Brand Marketer", "Oferta Decyzja 92"),
        }
        wszystkich = int(badges[0].replace(" ", ""))
        for kl, (ma_byc, nie_ma_byc) in oczekiwane.items():
            strona = self.html(f"oferty?zakladka={kl}")
            tytuly = wiersze(strona)
            self.assertIn(ma_byc, tytuly, kl)
            self.assertNotIn(nie_ma_byc, tytuly, kl)
            self.assertLess(len(tytuly), wszystkich, kl)
        # Wysłane obejmuje też ofertę ze statusem WYSŁANE w magazynie
        self.assertIn("Growth Marketer", wiersze(self.html("oferty?zakladka=wyslana")))
        # Odrzucona przez Ciebie obejmuje ofertę odrzuconą przez użytkownika w magazynie (osobno od Pominięta przez automat)
        self.assertIn("Brand Marketer", wiersze(self.html("oferty?zakladka=odrzucona")))
        self.assertNotIn("Brand Marketer", wiersze(self.html("oferty?zakladka=pominieta")))

    def test_chipy_zrodel_wybieraja_portale(self):
        html = self.html("oferty")
        for nazwa in ("LinkedIn", "Pracuj.pl", "RocketJobs", "Just Join IT"):
            self.assertRegex(html, rf'<a [^>]*aria-pressed="false"[^>]*><span[^>]*></span>{re.escape(nazwa)}</a>')
        chip = r'<a href="([^"]+)"[^>]*aria-pressed="{}"[^>]*><span[^>]*></span>RocketJobs</a>'
        m = re.search(chip.format("false"), html)
        po_wlaczeniu = self.html(m.group(1).replace("&amp;", "&"))
        self.assertEqual(wiersze(po_wlaczeniu), ["Oferta Decyzja 92"])
        self.assertEqual(re.search(chip.format("true"), po_wlaczeniu).group(1), "oferty")

    def test_grupa_przyciskow_ocena_od_zaweza_wyniki(self):
        html = self.html("oferty")
        grupa = re.search(r'aria-label="Ocena od"[^>]*>(.*?)</div>', html, re.S)
        self.assertIsNotNone(grupa)
        self.assertEqual(
            re.findall(r'>([^<]+)</a>', grupa.group(1)),
            ["Wszystkie", "90%+", "80%+", "70%+", "&lt; 70%"],
        )

        co_najmniej_90 = ["Oferta Decyzja 92", "Kierowniczka marketingu"]
        ze_stanu = ["Analityk Biznesowy AI", "Specjalistka e-mail marketingu i automatyzacji"]
        self.assertEqual(wiersze(self.html("oferty?ocena_od=90&sort=ocena&kierunek=malejaco")), co_najmniej_90)
        self.assertEqual(
            wiersze(self.html("oferty?ocena_od=80&sort=ocena&kierunek=malejaco")),
            [*co_najmniej_90, "Oferta Pytanie 82", *ze_stanu],
        )
        self.assertEqual(
            wiersze(self.html("oferty?ocena_od=70&sort=ocena&kierunek=malejaco")),
            [*co_najmniej_90, "Oferta Pytanie 82", "Oferta CV Gotowe 74", *ze_stanu],
        )

    def test_tabela_kolumny_i_akcje_z_ikonami(self):
        html = self.html("oferty?q=Brightloop")
        glowa = re.search(r"<thead>(.*?)</thead>", html, re.S).group(1)
        kolumny = [
            re.sub(r"<[^>]+>", "", th).strip()
            for th in re.findall(r"<th[^>]*>(.*?)</th>", glowa, re.S)
        ]
        self.assertEqual(
            kolumny,
            [
                "Ocena",
                "Stanowisko i firma",
                "Miejsce i tryb",
                "Stawka",
                "Stan",
                "Znaleziona",
                "Akcje",
            ],
        )

        w = wiersz_oferty(html, "Oferta Decyzja 92")
        # Kolumna stanu jako wskaźnik .status-indicator
        self.assertRegex(w, r'<span class="status-indicator blue[^"]*"[^>]*>.*?Do decyzji</span>')
        # Akcje wiersza: ołówek i dymek ze znakiem zapytania. Ofertę otwiera tytuł.
        self.assertIn('href="oferta/625/980?wroc=oferty%3Fq%3DBrightloop"', w)
        self.assertNotIn("Otwórz ofertę", w)
        self.assertNotIn(ikony.SCIEZKI["eye"], w)
        self.assertIn('aria-label="Pisz CV"', w)
        self.assertIn(ikony.SCIEZKI["pencil"], w)
        self.assertIn('aria-label="Zapytaj agenta"', w)
        self.assertIn(ikony.SCIEZKI["message-circle-question"], w)

    def test_filtry_multi_portal_w_adresie(self):
        dzis = datetime.date(2026, 11, 10)
        fl = f.Filtry.z_zapytania({"portal": ["linkedin", "pracuj"]}, dzis)
        self.assertEqual(fl.portale, ("linkedin", "pracuj"))
        self.assertTrue(fl.pasuje({"portal": "linkedin", "tytul": "X", "firma": "Y"}))
        self.assertTrue(fl.pasuje({"portal": "pracuj", "tytul": "X", "firma": "Y"}))
        self.assertFalse(fl.pasuje({"portal": "justjoin", "tytul": "X", "firma": "Y"}))
        self.assertEqual(fl.adres(), "oferty?portal=linkedin&portal=pracuj")

    def test_formularz_szukania_zachowuje_aktywne_filtry(self):
        html = self.html("oferty?zakladka=decyzja&portal=rocketjobs&ocena_od=80")
        form = re.search(r'<form[^>]*role="search"[^>]*>(.*?)</form>', html, re.S)
        self.assertIsNotNone(form)
        self.assertIn('name="zakladka" value="decyzja"', form.group(1))
        self.assertIn('name="portal" value="rocketjobs"', form.group(1))
        self.assertIn('name="ocena_od" value="80"', form.group(1))


class TestKiedyZnaleziona(unittest.TestCase):
    """Przyciski „Kiedy znaleziona” na ekranie wyrenderowanym w procesie testu, bez serwera."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat, dzis = Path(t.name), datetime.date(2031, 12, 17)
        kon, s, _ = swiat(kat, dzis=dzis)
        self.addCleanup(s.zamknij)
        kon.dane.update(magazyn="sqlite", sqlite={"plik": str(kat / "oferty.db"), "tabele": [625]})
        m = MagazynSqlite(kon)
        m.wstaw(625, oferty_z_okien(dzis), zachowaj_id=True)
        m.zamknij()
        self.widok = lambda: Widok(kon, s, strona.znacznik(kon["strona.token"]), dzis=dzis, dzis_warszawa=dzis)

    def ekran(self, adres: str) -> str:
        return oferty_ekran.strona(self.widok(), parse_qs(urlsplit(adres).query))

    def test_grupa_przyciskow_kiedy_znaleziona_dzis_7_30_wszystko(self):
        html = self.ekran("oferty")
        grupa = re.search(r'aria-label="Kiedy znaleziona"[^>]*>(.*?)</div>', html, re.S)
        self.assertIsNotNone(grupa)
        self.assertEqual(
            re.findall(r">([^<]+)</a>", grupa.group(1)),
            ["Kiedykolwiek", "Ostatnia godzina", "Ostatnie 3 godziny", "Dziś", "7 dni", "30 dni"],
        )
        self.assertIn(">Własny zakres</button>", grupa.group(1))

        # Pobierz linki z grupy i sprawdź, że każdy krok rozszerza/zawęża wyniki
        linki = dict(
            re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', grupa.group(1))
        )
        # odwróć {etykieta: adres}
        adresy = {et: adr.replace("&amp;", "&") for adr, et in linki.items()}
        dzis_tytuly = wiersze(self.ekran(adresy["Dziś"]))
        dni7_tytuly = wiersze(self.ekran(adresy["7 dni"]))
        dni30_tytuly = wiersze(self.ekran(adresy["30 dni"]))

        self.assertIn("Oferta Decyzja 92", dzis_tytuly)
        self.assertNotIn("Oferta Pytanie 82", dzis_tytuly)

        self.assertIn("Oferta Decyzja 92", dni7_tytuly)
        self.assertIn("Oferta Pytanie 82", dni7_tytuly)
        self.assertNotIn("Oferta CV Gotowe 74", dni7_tytuly)

        self.assertIn("Oferta CV Gotowe 74", dni30_tytuly)
        self.assertNotIn("Oferta Wyslana Stara 65", dni30_tytuly)

        # Wszystko zawiera też 45-dniową ofertę
        self.assertIn("Oferta Wyslana Stara 65", wiersze(self.ekran("oferty?q=Polar")))


class TestNaSuchoOfertyTabler(Baza):
    def setUp(self):
        self.uruchom(tylko_odczyt=True)

    def test_przyciski_z_ikonami_wylaczone_na_sucho(self):
        html = self.html("oferty?q=Delta")
        w = wiersz_oferty(html, "AI Specialist")
        self.assertIn('aria-label="Pisz CV" disabled title="podgląd bez zapisu (--na-sucho)"', w)
        self.assertIn('aria-label="Zapytaj agenta" disabled title="podgląd bez zapisu (--na-sucho)"', w)


if __name__ == "__main__":
    unittest.main()
