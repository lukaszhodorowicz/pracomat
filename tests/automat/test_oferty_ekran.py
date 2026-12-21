"""Ekran „Oferty” i strona oferty na prawdziwym serwerze HTTP: filtry, jedna lista wszystkich ofert z magazynu, treść ogłoszenia.

KONTRAKT DLA KODERA: ekran `/oferty` jako jedna lista (wymagania właściciela z 18.11.2026, W1-W6)

W1  `/oferty` to tylko: nagłówek `<h1>Oferty</h1><p>Wszystkie znalezione oferty. Najlepiej ocenione są na górze.</p>`
    (`rama.naglowek`), pasek filtrów `<div class="r-filters">` bez zmian i jedna sekcja `<section class="r-sec" id="wszystkie">`.
    Na stronie jest dokładnie jeden `<section` i jeden `<h2>`: „Wszystkie oferty (N)”. Nie ma sekcji stanów ani grup
    zwijanych, więc w HTML nie ma: `<details`, „Kliknij, aby rozwinąć”, `name="powod"`, „Praca nie jest w pełni zdalna”,
    „Nie interesuje mnie”, „Niepewne: sprawdź sam”, „Nieocenione:” (oba tytuły, także przy `limit_ponowien_triazu` > 0).
    Katalog zawiera również aplikacje i oferty z ostatniego wyszukiwania, których brakuje w magazynie.
W2  Kolejność całej listy po filtrach dla `?sort=ocena`, PRZED podziałem na strony po 50 (od cv-match-48 domyślnie
    najnowsze pierwsze, a kolejność wybiera klik w nagłówek kolumny: `tests/automat/test_oferty_sort_powrot.py`):
    1) werdykt `oferty_magazyn.ocena_slowem(triaz, powod_odsiewu)`: Pasuje, Do potwierdzenia, Bez oceny, Odrzucona;
    2) w obrębie werdyktu `oferty_filtry.ocena_procent(o)` malejąco, oferta bez liczby (-1) za tymi z liczbą;
    3) przy remisie najnowsze `pobrano` pierwsze.
W3  Pierwsza kolumna: `<thead>` zaczyna się od `<th>Ocena</th>`, nie ma `<th>Ocena automatu</th>`. Pierwsza `<td>` wiersza
    `<tr class="wiersz-oferty">` zaczyna się od `<span class="r-ocena KLASA">` (KLASA: Pasuje → ok, Do potwierdzenia → mid,
    Bez oceny i Odrzucona → no). W tej komórce: przy liczbie `<b>N%</b>` (N = liczba zaokrąglona do całości, 91,7 → 92)
    i słowo werdyktu; bez liczby samo słowo, bez `<b>` i bez znaku `%`.
W4  W wierszu listy wolno tylko dwa formularze: `name="akcja" value="napisz"` (warunki jak dotąd) i
    `name="akcja" value="zapytaj"` („Zapytaj agenta”, właściciel 18.11, w KAŻDYM wierszu, także bez „Napisz CV”).
    Nie ma `value="aktualizuj"`. Gdy oferta ma bliźniaka z CV i „Napisz CV” jest zablokowany, w wierszu zostaje napis
    „CV do tej oferty: D.M.RRRR, ponad 30 dni temu” (tekst z `dubel_teksty.etykieta`), bez przycisku „Napisz CV”.
W5  Podpis listy: `<p class="r-sec-sub">Każda oferta znaleziona przez automat, także odrzucona. Najlepiej ocenione na górze.</p>`
W6  Bez zmian: filtry, licznik `<b>N</b> z M ofert`, 50 ofert na stronę, `/oferta/<tab>/<wiersz>`, Pulpit i inne ekrany.

Wiersze listy test czyta z `<tr class="wiersz-oferty">…</tr>`, tytuł z `<a class="tytul" href="…">Tytuł</a>`.
"""

import datetime
import http.client
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

import pomoc
import pomoc_oferty
import pomoc_panel
import pytest
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle
from test_dubel import bliznik
from test_panel_oferty_dzis import warszawa
from test_panel_strony import TOKEN, Podstawa

from automat import serwer_strony as sv
from automat import stan as st
from automat.magazyn_sqlite import MagazynSqlite

AKCJA = re.compile(r'name="akcja" value="(\w+)"')


def wiersze(html: str) -> list:
    """Tytuły z wierszy sekcji „Wszystkie oferty” (w kolejności na stronie)."""
    return re.findall(
        r'<tr class="wiersz-oferty">.*?<a class="tytul" href="[^"]+">([^<]+)</a>',
        html,
        re.S,
    )


def wiersze_html(html: str) -> list:
    """Cały HTML każdego wiersza listy `<tr class="wiersz-oferty">…</tr>`."""
    return re.findall(r'<tr class="wiersz-oferty">(.*?)</tr>', html, re.S)


def wiersz_oferty(html: str, tytul: str) -> str:
    """HTML jedynego wiersza listy z tytułem `tytul` (tytuł jak w HTML, np. „Data&amp;AI Lead”)."""
    pasujace = [w for w in wiersze_html(html) if f">{tytul}</a>" in w]
    assert len(pasujace) == 1, (tytul, len(pasujace))
    return pasujace[0]


def komorka_oceny(wiersz: str) -> tuple:
    """(klasa mini-karty oceny `.score-card`, HTML pierwszej komórki) albo (None, HTML pierwszej komórki)."""
    td = re.match(r"\s*<td[^>]*>(.*?)</td>", wiersz, re.S)
    tresc = td.group(1) if td else ""
    m = re.match(
        r'\s*<div class="(score-card (?:fit|confirm|below|mismatch|unrated))"',
        tresc,
    )
    return (m.group(1) if m else None), tresc


def tekst(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


class Baza(Podstawa):
    def uruchom(self, tylko_odczyt=False, **kw):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        dzis = kw.setdefault("dzis", warszawa())
        # Stały czas założenia aplikacji utrzymuje kolejność ofert o tej samej ocenie.
        with mock.patch.object(st, "teraz", return_value=f"{dzis.isoformat()}T12:00:00+01:00"):
            self.kon, s, self.zadanie = pomoc_panel.swiat(self.kat, **kw)
        s.zamknij()
        pomoc_oferty.zasiej(self.kon, self.kat, dzis)
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu(), tylko_odczyt)
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def setUp(self):
        self.uruchom()


class TestFiltry(Baza):
    def test_szukaj_po_numerze_i_adresie_przekierowuje(self):
        url = "https://linkedin.example.test/6297"
        m = MagazynSqlite(self.kon)
        try:
            m.wstaw(625, [{"id": 6297, "tytul": "Szukana oferta", "url": url}], zachowaj_id=True)
        finally:
            m.zamknij()
        for q in ("625/6297", "6297", url):
            with self.subTest(q=q):
                c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                try:
                    c.request("GET", f"/{TOKEN}/oferty?{urlencode({'q': q})}")
                    r = c.getresponse()
                    self.assertEqual(r.status, 303)
                    self.assertEqual(r.getheader("Location"), f"/{TOKEN}/oferta/625/6297")
                finally:
                    c.close()

    def test_niejednoznaczny_numer_pokazuje_wszystkie_trafienia(self):
        m = MagazynSqlite(self.kon)
        try:
            m.wstaw(624, [{"id": 902, "tytul": "Druga oferta"}], zachowaj_id=True)
        finally:
            m.zamknij()
        self.assertCountEqual(wiersze(self.html("oferty?q=902")), ["AI Specialist", "Druga oferta"])

    def test_formularz_szukania_otwiera_oferte_w_przegladarce(self):
        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            try:
                strona = browser.new_page()
                adres = f"http://127.0.0.1:{self.port}/{TOKEN}"
                strona.goto(f"{adres}/oferty")
                strona.locator("#o-szukaj").fill("625/902")
                strona.locator("#o-szukaj").press("Enter")
                playwright.expect(strona).to_have_url(f"{adres}/oferta/625/902", timeout=5000)
                playwright.expect(strona.get_by_role("heading", name="AI Specialist")).to_be_visible()
            finally:
                browser.close()

    def test_szukaj_po_firmie_zwraca_liste(self):
        html = self.html("oferty?" + urlencode({"q": "delta lodz"}))
        self.assertEqual(wiersze(html), ["AI Specialist"])

    def test_strona_oferty_pokazuje_numer(self):
        self.assertIn("Oferta #902", self.html("oferta/625/902"))

    def test_pytania_i_blokady_obejmuja_zatrzymane(self):
        html = self.html("oferty?zakladka=zatrzymane")
        self.assertNotIn('data-tab="zatrzymane"', html)
        self.assertIn("Senior FP&amp;A Manager – Marketing", wiersze(self.html("oferty?zakladka=pytania-blokady")))
        self.assertEqual(wiersze(html), ["Senior FP&amp;A Manager – Marketing"])

    def test_szukaj_ai_tylko_cale_slowo(self):
        html = self.html("oferty?q=AI")
        tytuly = wiersze(html)
        self.assertIn("AI Specialist", tytuly)
        self.assertIn("Data&amp;AI Lead", tytuly)
        self.assertIn("Specjalista ds. Automatyzacji AI", tytuly)
        self.assertIn("Analityk Biznesowy AI", tytuly)  # ze stan.db!
        self.assertNotIn("Retail Manager", tytuly)
        self.assertEqual(len(tytuly), 4)
        self.assertIn("<strong>1–4</strong> z <strong>4</strong> ofert", html)
        self.assertIn('value="AI"', html)

    def test_portal_i_dzien(self):
        html = self.html("oferty?portal=pracuj&od=2026-11-09&do=2026-11-09")
        self.assertEqual(
            wiersze(html), ["Specjalista ds. Automatyzacji AI"]
        )
        self.assertRegex(
            html,
            r'<a [^>]*aria-pressed="true"[^>]*><span[^>]*></span>Pracuj\.pl</a>',
        )
        self.assertRegex(
            html,
            r'<a [^>]*aria-pressed="false"[^>]*><span[^>]*></span>LinkedIn</a>',
        )

    def test_stary_adres_dzis_dziala(self):
        html = self.html("oferty?dzien=dzis")
        dzis = warszawa().isoformat()
        self.assertIn(f'name="od" value="{dzis}"', html)
        self.assertEqual(
            sorted(wiersze(html)),
            sorted([
                "Kierowniczka marketingu",
                "Doradczyni klienta",
                "AI Specialist",
                "Data&amp;AI Lead",
                "Analityk Biznesowy AI",
                "Specjalistka e-mail marketingu i automatyzacji",
                "Lead CRM Consultant",
                "Senior FP&amp;A Manager – Marketing",
                "Specjalistka automatyzacji marketingu",
                "Retail Manager",
            ]),
        )

    def test_szybkie_odnosniki_i_wyczysc(self):
        html = self.html("oferty?q=AI")
        for napis in ("Dziś", "7 dni", "30 dni", "Kiedykolwiek", "Wyczyść wszystkie filtry"):
            self.assertIn(f"{napis}</a>", html)
        self.assertIn('href="oferty?q=AI&amp;od=', html)


class TestLista(Baza):
    def test_stronicowanie_po_50_najnowsze_pierwsze(self):
        html = self.html("oferty")
        tytuly = wiersze(html)
        self.assertEqual(len(tytuly), 50)
        # domyślnie najnowsze na górze: to samo co jawne sortowanie po dacie znalezienia malejąco
        self.assertEqual(tytuly, wiersze(self.html("oferty?sort=data&kierunek=malejaco")))
        self.assertIn('href="oferty?strona=2"', html)
        druga = wiersze(self.html("oferty?strona=2"))
        self.assertEqual(len(druga), 23)
        self.assertFalse(set(tytuly) & set(druga))

    def test_wiersz_ma_dane_i_akcje_pominietej_oferty(self):
        html = self.html("oferty?q=Retail")
        self.assertIn("Bez oceny", html)
        self.assertIn("LinkedIn", html)
        self.assertIn("Nie podano", html)
        self.assertIn(">Zdalnie</strong>", html)
        self.assertRegex(
            html,
            r'name="akcja" value="mimo">.*?<input type="hidden" name="tab" value="625">'
            r'<input type="hidden" name="wiersz" value="900">',
        )
        gamma = self.html("oferty?q=Gamma")
        self.assertIn("Do potwierdzenia", gamma)
        self.assertIn("20 000 zł", gamma)
        self.assertIn("Pisz CV", self.html("oferty?q=Delta"))

    def test_w5_podpis_listy_wszystkich_ofert(self):
        html = self.html("oferty")
        self.assertIn("73 ogłoszenia", html)
        self.assertIn("Najnowsze na górze.", html)
        self.assertNotIn("na sekcje wyżej", html)
        for stary in ("Czekają na Twoją decyzję", "Nowe oferty do oceny", "Wymaga Twojej akcji"):
            self.assertNotIn(stary, html, stary)

    def test_bez_pierwszej_osoby(self):
        html = self.html("oferty")
        for zdanie in (
            "pominąłem",
            "Wybrałem",
            "Piszę CV",
            "Szukam dla Ciebie",
            "Napiszę",
        ):
            self.assertNotIn(zdanie, html)


class TestJednaLista(Baza):
    """W1: świat panelu ma aplikacje w kilku stanach i bieg z nowymi i pominiętymi ofertami, a ekran i tak ma jedną listę."""

    def test_w1_naglowek_filtry_i_jedna_sekcja(self):
        html = self.html("oferty")
        self.assertIn("Oferty</h1>", html)
        self.assertIn("73 ogłoszenia", html)
        self.assertIn("Najnowsze na górze.", html)
        self.assertIn('aria-label="Stan oferty"', html)
        self.assertEqual(len(re.findall(r"<table\b", html)), 1)
        self.assertNotIn("<select", html)

    def test_w1_bez_sekcji_stanow_i_grup_zwijanych(self):
        html = self.html("oferty")
        for napis in (
            "CV gotowe: wyślij albo odrzuć",
            "Pasujące oferty bez CV",
            "CV w pisaniu",
            "Pominięte przez automat",
            "Niepewne: sprawdź sam",
            "Nieocenione:",
            "<details",
            "Kliknij, aby rozwinąć",
        ):
            self.assertNotIn(napis, html, napis)

    def test_w1_bez_odrzucania_z_lista_powodow(self):
        html = self.html("oferty")
        for napis in (
            'name="powod"',
            "Praca nie jest w pełni zdalna",
            "Nie interesuje mnie",
            'name="akcja" value="odrzuc"',
        ):
            self.assertNotIn(napis, html, napis)


class TestKolejnoscIOcena(Baza):
    """W2 i W3 na magazynie z `pomoc_oferty` (66 ofert bez liczby) i siedmiu ofertach z oceną wstępną w procentach."""

    def setUp(self):
        self.uruchom()
        d = warszawa().isoformat()
        nowe = (  # (numer, tytuł, triaż, powód odsiewu, ocena wstępna, pobrano)
            (
                970,
                "Stary Faworyt",
                "KANDYDAT",
                "",
                "91,7% (mediana z 3, wstępna)",
                "2026-09-01T10:00:00Z",
            ),
            (
                971,
                "Mocny Kandydat",
                "KANDYDAT",
                "",
                "86% (mediana z 3, wstępna)",
                f"{d}T07:00:00Z",
            ),
            (
                972,
                "Remis Starszy",
                "KANDYDAT",
                "",
                "80% (mediana z 3, wstępna)",
                "2026-11-10T08:00:00Z",
            ),
            (
                973,
                "Remis Nowszy",
                "KANDYDAT",
                "",
                "80% (mediana z 3, wstępna)",
                "2026-11-12T08:00:00Z",
            ),
            (
                975,
                "Niepewna Wysoka",
                "DO_POTWIERDZENIA_TRYB",
                "ogłoszenie milczy o trybie pracy",
                "95% (mediana z 3, wstępna)",
                f"{d}T07:01:00Z",
            ),
            (
                976,
                "Odrzucona Wysoka",
                "ODRZUC",
                "inna rola",
                "99% (mediana z 3, wstępna)",
                f"{d}T07:02:00Z",
            ),
            (
                977,
                "Bez Werdyktu",
                "",
                "",
                "97% (mediana z 3, wstępna)",
                f"{d}T07:03:00Z",
            ),
        )
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": n,
                    "tytul": t,
                    "firma": f"Firma {n}",
                    "zrodlo": "czujka:linkedin",
                    "pobrano": p,
                    "url": f"https://x.example.test/{n}",
                    "triaz": tr,
                    "powod_odsiewu": pw,
                    "ocena": oc,
                }
                for n, t, tr, pw, oc, p in nowe
            ],
            zachowaj_id=True,
        )
        m.zamknij()

    def obie_strony(self) -> tuple:
        return wiersze(self.html("oferty?sort=ocena")), wiersze(self.html("oferty?sort=ocena&strona=2"))

    def test_w2_strona_1_zaczyna_sie_od_najwyzszej_oceny_sortowanie_przed_stronicowaniem(
        self,
    ):
        """„Stary Faworyt” jest najstarszy w magazynie: przy sortowaniu po dacie albo po stronicowaniu byłby na końcu strony 2."""
        pierwsza, druga = self.obie_strony()
        self.assertEqual((len(pierwsza), len(druga)), (50, 30))
        self.assertEqual(
            pierwsza[:6],
            [
                "Stary Faworyt",
                "Kierowniczka marketingu",  # 90% z kolejki dnia
                "Mocny Kandydat",
                "Remis Nowszy",
                "Remis Starszy",
                "Doradczyni klienta",  # 30% z biegu
            ],
        )
        self.assertNotIn("Stary Faworyt", druga)

    def test_w2_werdykt_przed_liczba_odrzucone_na_koncu(self):
        """Do potwierdzenia 95%, Bez oceny 97% i Nie pasuje 99% stoją za wszystkimi pasującymi, w kolejności werdyktu;
        oferty bez żadnej oceny (bez werdyktu i bez procentu) są na samym końcu (cv-match-48)."""
        druga = self.obie_strony()[1]
        self.assertEqual(
            druga[-10:],
            [
                "Niepewna Wysoka",
                "Data&amp;AI Lead",
                "Bez Werdyktu",
                "Analityk Biznesowy AI",
                "Specjalistka e-mail marketingu i automatyzacji",
                "Odrzucona Wysoka",
                "Retail Manager",
                "Lead CRM Consultant",
                "Senior FP&amp;A Manager – Marketing",
                "Specjalistka automatyzacji marketingu",
            ],
        )

    def test_w2_remis_nowsze_wyzej(self):
        pierwsza, druga = self.obie_strony()
        lista = pierwsza + druga
        self.assertLess(lista.index("Remis Nowszy"), lista.index("Remis Starszy"))
        self.assertEqual(
            pierwsza[6:10],
            [
                "AI Specialist",
                "Specjalista ds. Automatyzacji AI",
                "Brand Marketer",
                "Growth Marketer",
            ],
        )

    def test_w2_cala_kolejnosc(self):
        pierwsza, druga = self.obie_strony()
        kierownicy = [
            o["tytul"]
            for o in sorted(
                pomoc_oferty.oferty(warszawa())[625],
                key=lambda o: o["pobrano"],
                reverse=True,
            )
            if o["tytul"].startswith("Kierownik projektu")
        ]
        self.assertEqual(
            pierwsza + druga,
            [
                "Stary Faworyt",
                "Kierowniczka marketingu",
                "Mocny Kandydat",
                "Remis Nowszy",
                "Remis Starszy",
                "Doradczyni klienta",
                "AI Specialist",
                "Specjalista ds. Automatyzacji AI",
                "Brand Marketer",
                "Growth Marketer",
                *kierownicy,
                "Niepewna Wysoka",
                "Data&amp;AI Lead",
                "Bez Werdyktu",
                "Analityk Biznesowy AI",
                "Specjalistka e-mail marketingu i automatyzacji",
                "Odrzucona Wysoka",
                "Retail Manager",
                "Lead CRM Consultant",
                "Senior FP&amp;A Manager – Marketing",
                "Specjalistka automatyzacji marketingu",
            ],
        )

    def test_w2_kolejnosc_po_filtrze_dnia(self):
        d = warszawa().isoformat()
        self.assertEqual(
            wiersze(self.html(f"oferty?od={d}&do={d}&sort=ocena")),
            [
                "Kierowniczka marketingu",
                "Mocny Kandydat",
                "Doradczyni klienta",
                "AI Specialist",
                "Niepewna Wysoka",
                "Data&amp;AI Lead",
                "Bez Werdyktu",
                "Analityk Biznesowy AI",
                "Specjalistka e-mail marketingu i automatyzacji",
                "Odrzucona Wysoka",
                "Retail Manager",
                "Lead CRM Consultant",
                "Senior FP&amp;A Manager – Marketing",
                "Specjalistka automatyzacji marketingu",
            ],
        )

    def test_w3_pierwsza_kolumna_to_ocena(self):
        html = self.html("oferty")
        glowa = re.search(r"<thead>(.*?)</thead>", html, re.S).group(1)
        self.assertEqual(re.sub(r"<[^>]+>", "", re.findall(r"<th[^>]*>(.*?)</th>", glowa, re.S)[0]).strip(), "Ocena")
        self.assertNotIn("<th>Ocena automatu</th>", html)
        for w in wiersze_html(html):
            self.assertIsNotNone(komorka_oceny(w)[0], w[:300])

    def test_w3_znacznik_z_liczba_i_klasa(self):
        html = self.html("oferty") + self.html("oferty?strona=2")
        for tytul, klasa, liczba, slowo in (
            ("Stary Faworyt", "score-card fit", "92%", "Pasuje"),  # 91,7% zaokrąglone do całości
            ("Mocny Kandydat", "score-card fit", "86%", "Pasuje"),
            ("Remis Nowszy", "score-card fit", "80%", "Pasuje"),
            ("Niepewna Wysoka", "score-card confirm", "95%", "Do potw."),
            ("Bez Werdyktu", "score-card unrated", "—", "Bez oceny"),
            ("Odrzucona Wysoka", "score-card mismatch", "99%", "Nie pasuje"),
        ):
            with self.subTest(tytul=tytul):
                k, td = komorka_oceny(wiersz_oferty(html, tytul))
                self.assertEqual(k, klasa, td)
                self.assertIn(f">{liczba}</span>", td)
                self.assertIn(slowo, tekst(td))

    def test_w3_znacznik_bez_liczby_ma_wariant_bez_oceny(self):
        html = self.html("oferty") + self.html("oferty?strona=2")
        for tytul, klasa, slowo in (
            ("AI Specialist", "score-card unrated", "Bez oceny"),
            ("Data&amp;AI Lead", "score-card unrated", "Bez oceny"),
            ("Retail Manager", "score-card unrated", "Bez oceny"),
        ):
            with self.subTest(tytul=tytul):
                k, td = komorka_oceny(wiersz_oferty(html, tytul))
                self.assertEqual(k, klasa, td)
                self.assertNotIn("%", td)
                self.assertEqual(tekst(td), f"— {slowo}")


class TestDubelWLiscie(Baza):
    """W4: oferta magazynu 625/961 ma bliźniaka 624/70 z CV sprzed 60 dni (ponad próg 30 dni), więc „Napisz CV” jest zablokowany."""

    def setUp(self):
        self.uruchom()
        self.data_cv = warszawa() - datetime.timedelta(days=60)
        wspolne = {"firma": "Omikron Dubel", "tytul": "Specjalista od dubli"}
        url = "https://x.example.test/dubel-961"
        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            bliznik(
                s,
                624,
                70,
                st.CV_GOTOWE,
                data=self.data_cv.isoformat(),
                url=url,
                **wspolne,
            )
        finally:
            s.zamknij()
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": 961,
                    **wspolne,
                    "zrodlo": "czujka:linkedin",
                    "url": url,
                    "triaz": "KANDYDAT",
                    "pobrano": f"{warszawa().isoformat()}T07:00:00Z",
                }
            ],
            zachowaj_id=True,
        )
        m.zamknij()

    def test_w4_napis_o_dublu_zostaje_bez_zaktualizuj_cv(self):
        # Szukamy wiersza 625/961 (w katalogu jest też jego bliźniak 624/70 ze stan.db)
        html = self.html("oferty?q=Omikron")
        w = next(x for x in wiersze_html(html) if 'href="oferta/625/961?' in x)
        d = self.data_cv
        self.assertIn(
            f"CV do tej oferty: {d.day}.{d.month}.{d.year}, ponad 30 dni temu", w
        )
        self.assertNotIn('value="aktualizuj"', w)
        self.assertNotIn('value="napisz"', w)

    def test_strona_oferty_pokazuje_zaktualizuj_cv_przy_starym_blizniaku(self):
        """P-6662: strona /oferta/<tab>/<wiersz> używa domyślnego z_aktualizacja=True w dubel_blok."""
        html = self.html("oferta/625/961")
        d = self.data_cv
        self.assertIn(
            f"CV do tej oferty: {d.day}.{d.month}.{d.year}, ponad 30 dni temu", html
        )
        self.assertIn('name="akcja" value="aktualizuj"', html)
        self.assertIn("Zaktualizuj CV", html)
        self.assertNotIn('name="akcja" value="napisz"', html)

    def test_w4_akcje_pisania_i_asystent_w_kazdym_wierszu(self):
        """Lista rozróżnia zapis zwykły, mimo pominięcia i mimo odrzucenia."""
        for adres in ("oferty", "oferty?strona=2"):
            lista = wiersze_html(self.html(adres))
            self.assertTrue(lista, adres)
            akcje = {a for w in lista for a in AKCJA.findall(w)}
            self.assertIn("zapytaj", akcje)
            self.assertLessEqual(akcje, {"napisz", "mimo", "pisz_po_odrzuceniu", "zapytaj"}, adres)
            for w in lista:
                self.assertEqual(AKCJA.findall(w).count("zapytaj"), 1, w[:200])


class TestZajetaWMagazynie(Baza):
    """Status z magazynu (np. z czasów Baserow): wysłana albo odrzucona przez Ciebie nie dostaje „Napisz CV”."""

    def test_lista_bez_przycisku_z_etykieta_stanu(self):
        for q, klasa, etykieta, wiersz in (
            ("Wyslana", "status-indicator purple", "Wysłane", 903),
            ("Odrzucona", "status-indicator gray", "Odrzucona", 904),
        ):
            html = self.html(f"oferty?q={q}")
            self.assertEqual(len(wiersze(html)), 1, q)
            self.assertRegex(html, rf'<span class="{klasa}[^"]*"[^>]*>.*?{re.escape(etykieta)}</span>')
            self.assertNotRegex(html, rf'value="napisz">.*?name="wiersz" value="{wiersz}"')

    def test_strona_oferty_bez_przycisku(self):
        for wiersz, etykieta in ((903, "Wysłane"), (904, "Odrzucona przez Ciebie")):
            html = self.html(f"oferta/625/{wiersz}")
            self.assertIn(etykieta, html)
            self.assertNotIn('name="akcja" value="napisz"', html)

    def test_odrzucona_przez_automat_ma_przycisk(self):
        html = self.html("oferta/625/900")
        self.assertIn('name="akcja" value="napisz"', html)


class TestZepsutyMagazyn(Baza):
    def setUp(self):
        self.uruchom()
        (self.kat / "oferty.db").write_bytes(b"to nie jest baza SQLite" * 100)

    def test_blad_odczytu_nie_udaje_pustego_magazynu(self):
        html = self.html("oferty")
        self.assertIn("Nie udało się odczytać magazynu ofert", html)
        self.assertNotIn("Magazyn ofert jest pusty", html)


class TestStronaOferty(Baza):
    def test_oferta_spoza_biegu_z_trescia(self):
        html = self.html("oferta/624/77")
        self.assertIn("Treść ogłoszenia", html)
        self.assertIn(
            "Specjalista ds. Automatyzacji AI Pracodawca: Firma Gamma", html
        )
        self.assertIn("<h3>Twój zakres obowiązków</h3><ul><li>tworzenie aplikacji</li><li>pisanie", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("DOCIĄGNIĘTE", html)
        self.assertIn("Oryginalne ogłoszenie", html)
        self.assertIn(
            "Powstanie CV i list do tej oferty. Nic nie zostanie wysłane.", html
        )
        self.assertIn('name="akcja" value="napisz"', html)

    def test_pusta_tresc_i_brak_oferty(self):
        self.assertIn(
            "Treść tego ogłoszenia nie została pobrana.", self.html("oferta/625/902")
        )
        kod, _, _ = self.get("oferta/625/999999")
        self.assertEqual(kod, 404)

    def test_oferta_z_potoku_dalej_dziala(self):
        html = self.html("oferta/625/101")
        self.assertIn("Dokumenty do aplikacji", html)
        self.assertIn("Ogłoszenie", html)
        self.assertNotIn('name="akcja" value="napisz"', html)
        self.assertEqual(self.get("teczka/625/101/CV-Anna.pdf")[0], 200)

    def test_inne_ekrany_dzialaja(self):
        for adres in ("", "wyslane", "dziennik", "baza", "ustawienia"):
            kod, _, _ = self.get(adres)
            self.assertEqual(kod, 200, adres)


class TestNaSucho(Baza):
    def setUp(self):
        self.uruchom(tylko_odczyt=True)

    def test_przyciski_wylaczone(self):
        html = self.html("oferta/624/77")
        self.assertIn('disabled title="podgląd bez zapisu (--na-sucho)"', html)


class TestStylListyOfert(unittest.TestCase):
    """P-6664: na wąskim ekranie (390 px, @media max-width: 600px) ocena jest pozioma i na górze karty."""

    @staticmethod
    def _blok_media(css: str, prog: str) -> tuple[int, str]:
        m = re.search(rf"@media\s*\(\s*max-width:\s*{prog}\s*\)\s*\{{", css)
        assert m is not None, f"brak @media (max-width: {prog})"
        gl, i = 1, m.end()
        while i < len(css) and gl:
            gl += (css[i] == "{") - (css[i] == "}")
            i += 1
        return m.start(), css[m.end() : i - 1]

    def test_p6664_media_600_nadpisuje_baze_r_ocena_i_resetuje_grid_row_tytulu(self):
        from automat import rama

        css = rama.CSS
        poz_1320, blok_1320 = self._blok_media(css, "1320px")
        poz_600, blok_600 = self._blok_media(css, "600px")
        self.assertLess(poz_1320, poz_600, "@media 600px musi być po @media 1320px")

        # reguła bazowa .r-ocena (kolumna, min-width: 92px) musi stać PRZED @media 600px, inaczej nadpisuje media query
        baza_oceny = re.search(r"(?m)^\.r-ocena\s*\{[^}]*flex-direction:\s*column", css)
        self.assertIsNotNone(baza_oceny, "brak bazowej reguły .r-ocena")
        self.assertLess(
            baza_oceny.start(),
            poz_600,
            "bazowe .r-ocena musi być przed @media (max-width: 600px)",
        )
        self.assertRegex(
            blok_600,
            r"\.r-ocena\s*\{[^}]*flex-direction:\s*row[^}]*min-width:\s*0",
            "w @media 600px .r-ocena przechodzi w wiersz bez min-width: 92px",
        )

        # w @media 1320px tytuł ma jawne grid-row: 1; @media 600px musi je zresetować o tej samej specyficzności
        self.assertRegex(
            blok_1320, r"\.r-table\s+tr\.wiersz-oferty\s+td\.r-c-tytul\s*\{[^}]*grid-row:\s*1"
        )
        self.assertRegex(
            blok_600,
            r"\.r-table\s+tr\.wiersz-oferty\s+td\.r-c-tytul[^{]*\{[^}]*grid-row:\s*auto",
            "w @media 600px td.r-c-tytul musi resetować grid-row: auto, żeby ocena weszła na górę",
        )
        m_ocena = re.search(
            r"\.r-table\s+tr\.wiersz-oferty\s+td\.r-c-ocena\s*\{[^}]*order:\s*(-?\d+)",
            blok_600,
        )
        self.assertIsNotNone(m_ocena, "td.r-c-ocena potrzebuje order < 0 w @media 600px")
        m_tytul = re.search(
            r"\.r-table\s+tr\.wiersz-oferty\s+td\.r-c-tytul\s*\{[^}]*order:\s*(-?\d+)",
            blok_600,
        )
        rzad_tytulu = int(m_tytul.group(1)) if m_tytul else 0
        self.assertLess(int(m_ocena.group(1)), rzad_tytulu)


if __name__ == "__main__":
    unittest.main()
