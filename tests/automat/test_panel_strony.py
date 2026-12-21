"""Testy nowych stron panelu na prawdziwym serwerze HTTP: zdjęcia z teczki, strona oferty, pulpit z bazy i dziennik.

Kontrakt licznika i kafelka czekających po D-2026-11-18-01 (plakietka `hot` przy „Pulpit”, kafelek `href="#czekaja"`,
sekcja `id="czekaja"` na Pulpicie) opisuje docstring klasy `TestCzekajaceNaPulpicie`.
"""

import http.client
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urldefrag, urljoin

import pomoc

import pomoc_panel
from automat import dziennik, strona, strona_oferta, strona_oferty, strona_teczki
from automat import stan as st
from automat.stan_wysylki import Wysylki
from automat.strona_widok import Widok
from automat import serwer_strony as sv
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle
from pomoc_wysylka import gotowa_wysylka

TOKEN = "tajny-token-strony-testowy-01"


class Podstawa(unittest.TestCase):

    def uruchom(self, **kw):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, s, self.zadanie = pomoc_panel.swiat(self.kat, **kw)
        s.zamknij()
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def get(self, sciezka):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", f"/{TOKEN}/{sciezka}")
        r = c.getresponse()
        return r.status, r.getheader("Content-Type"), r.read()

    def html(self, sciezka):
        kod, _, tresc = self.get(sciezka)
        self.assertEqual(kod, 200, sciezka)
        return tresc.decode()

    def katalog_dowodu(self) -> str:
        return next((self.kat / "wyniki").glob("*/_wysylka/*")).name


class TestZdjecia(Podstawa):
    def setUp(self):
        self.uruchom()

    def test_zdjecie_z_teczki_to_200_png_a_zle_sciezki_to_404(self):
        k = self.katalog_dowodu()
        kod, typ, dane = self.get(f"teczka/625/103/_wysylka/{k}/zrzut-po.png")
        self.assertEqual((kod, typ), (200, "image/png"))
        self.assertTrue(dane.startswith(b"\x89PNG"))
        for zla in (
            f"teczka/625/103/_wysylka/{k}/..%2F..%2F_automat.json",
            f"teczka/625/103/_wysylka/{k}/../../_automat.json",
            f"teczka/625/103/_wysylka/{k}/wynik.json",  # tylko obrazy, nie dowód w JSON
            f"teczka/625/103/_wysylka/{k}/brak.png",
            "teczka/625/103/_wysylka/zly-katalog/zrzut-po.png",
            "teczka/625/103/_automat.json",  # plik wewnętrzny z podkreślnikiem
            "teczka/625/103/_wysylka/zrzut-po.png",
            f"teczka/625/104/_wysylka/{k}/zrzut-po.png",  # inna oferta, bez teczki
        ):
            self.assertEqual(self.get(zla)[0], 404, zla)

    def test_dowiazanie_wychodzace_z_teczki_to_404(self):
        k = self.katalog_dowodu()
        poza = self.kat / "poza.png"
        poza.write_bytes(b"\x89PNG tajne")
        cel = next((self.kat / "wyniki").glob(f"*/_wysylka/{k}")) / "dowiazanie.png"
        cel.symlink_to(poza)
        self.assertEqual(
            self.get(f"teczka/625/103/_wysylka/{k}/dowiazanie.png")[0], 404
        )


class TestOferta(Podstawa):
    def test_oferta_z_zakonczona_wysylka_ma_dokladnie_dwa_obrazki_i_kazdy_to_png(self):
        self.uruchom()
        h = self.html("oferta/625/103")
        self.assertEqual(
            sum(1 for linia in h.splitlines() if "<img" in linia), 2
        )  # to samo robi `grep -c "<img"`
        adresy = re.findall(r'<img src="([^"]+)"', h)
        self.assertEqual(len(adresy), 2)
        for a in adresy:
            kod, typ, dane = self.get(a)
            self.assertEqual((kod, typ), (200, "image/png"), a)
            self.assertGreater(len(dane), 0)
        self.assertIn("Ocena dopasowania", h)
        self.assertIn('value="zalicz"', h)  # te same przyciski co na liście

    def test_stary_pojedynczy_zrzut_daje_jeden_obrazek(self):
        self.uruchom(zdjecia=(("zrzut.png", (90, 90, 90)),))
        self.assertEqual(len(re.findall(r"<img ", self.html("oferta/625/103"))), 1)

    def test_oferta_bez_teczki_to_200_z_napisem_a_nieznana_to_404(self):
        self.uruchom()
        h = self.html("oferta/625/104")
        self.assertIn("Teczki jeszcze nie ma", h)
        self.assertNotIn("<img", h)
        self.assertEqual(self.get("oferta/625/99999")[0], 404)
        self.assertEqual(self.get("oferta/abc/1")[0], 404)

    def test_nowa_oferta_z_kolejki_ma_strone_z_przyciskami_napisz_i_odrzuc(self):
        self.uruchom()
        h = self.html("oferta/625/1")
        self.assertIn('value="napisz"', h)
        self.assertIn('value="odrzuc"', h)


class TestWyslane(Podstawa):
    def setUp(self):
        self.uruchom()
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            for numer, tytul, stan, data in (
                (106, "Starsze zgłoszenie", st.WYSLANA, "2024-06-11"),
                (107, "Wysyłka bez potwierdzenia", st.WYSLANA_NIEPOTW, "2024-06-12"),
            ):
                doprowadz(s, stan, {"tab": 625, "id": numer, "firma": "Alfa", "tytul": tytul})
                s.w_zamku(lambda db: db.execute(
                    "UPDATE aplikacje SET zmieniono=? WHERE tab=625 AND wiersz=?",
                    (data, numer),
                ))
            s.w_zamku(lambda db: db.execute(
                "DELETE FROM wysylki WHERE tab=625 AND wiersz IN (106, 107)"
            ))
            s.w_zamku(lambda db: db.commit())
            wysylki = Wysylki(s)
            self.data_wyslania = wysylki.ostatnie(625, 103)["zakonczono"]
            wysylki.potwierdz(625, 103, "Potwierdzenie <odbioru>")
        finally:
            s.zamknij()

    def test_lista_wyslanych_z_datami_i_dostepnymi_materialami(self):
        from automat.strona_cykl import skrot_czasu

        h = self.html("wyslane")
        for tytul, data, napis in (
            ("Lead CRM Consultant", self.data_wyslania, skrot_czasu(self.data_wyslania)),
            ("Starsze zgłoszenie", "2024-06-11", "11 cze"),
            ("Wysyłka bez potwierdzenia", "2024-06-12", "12 cze"),
        ):
            wiersz = next(w for w in h.split('<tr class="wyslane-wiersz') if tytul in w)
            self.assertIn(f'<time class="wyslane-sent-date" datetime="{data}">{napis}</time>', wiersz)
        self.assertNotIn("Senior FP&A Manager", h)
        self.assertIn("Firma potwierdziła odbiór.", h)
        self.assertIn("Potwierdzenie &lt;odbioru&gt;", h)
        self.assertIn('href="teczka/625/103/CV-Anna.pdf"', h)
        self.assertIn("ale nie mam potwierdzenia.", h)
        self.assertEqual(h.count('aria-label="Pokaż wysłane CV"'), 1)
        self.assertEqual(h.count('aria-label="Potwierdzenie wysyłki"'), 1)
        self.assertEqual(self.get("teczka/625/103/CV-Anna.pdf")[:2], (200, "application/pdf"))

    def test_filtr_stanu_zaweza_liste(self):
        for filtr in ("rozmowa", "odmowa", "zamkniete"):
            with self.subTest(filtr=filtr):
                h = self.html(f"wyslane?stan={filtr}")
                self.assertIn(f'href="wyslane?stan={filtr}" class="wyslane-stage-tab active" aria-current="true"', h)
                self.assertIn("Brak zgłoszeń w tym stanie.", h)
                self.assertNotIn("Lead CRM Consultant", h)
        h = self.html("wyslane?stan=czeka")
        self.assertIn("Lead CRM Consultant", h)
        self.assertIn("Starsze zgłoszenie", h)
        self.assertIn("Wysyłka bez potwierdzenia", h)


class TestPulpitIDziennik(Podstawa):
    def setUp(self):
        self.uruchom()

    def zapytanie(self, sql):
        db = dziennik.otworz(self.kat / "stan.db")
        self.addCleanup(db.close)
        return db.execute(sql).fetchall()

    def test_pulpit_linkuje_do_dzisiejszych_przejrzanych_ofert_i_dziennika(self):
        h = self.html("")
        self.assertRegex(h, r"Od wczoraj automat przejrzał \d+ ogłosze\w+")
        self.assertIn("odrzucił ", h)
        self.assertEqual(re.findall(r"<script[^>]*>", h), ['<script src="panel.js" defer>'])
        self.assertRegex(h, r"Ostatnie: [^<]*09:52 • Kolejne:")
        self.assertIn('href="dziennik"', h)

    def test_menu_ma_licznik_ofert_czekajacych_i_wyslanych(self):
        h = self.html("")
        liczba = re.search(r'data-dzis-razem="(\d+)"', h).group(1)
        self.assertRegex(h, rf'<span class="cv-nav-badge">{liczba}</span>.*?<span>Do zrobienia</span>')
        self.assertRegex(h, r'<span class="cv-nav-badge subtle">1</span>.*?<span>Wysłane</span>')

    def test_dziennik_pokazuje_cykle_i_portale_w_oknach(self):
        for okno in ("dzis", "7", "30"):
            h = self.html(f"dziennik?okno={okno}")
            self.assertIn("No Fluff Jobs", h)
            self.assertIn("503 NoFluffJobs", h)
            self.assertIn("Himalayas", h)
        h = self.html("dziennik?okno=dzis")
        lin = self.zapytanie(
            "select sum(nowe) n, sum(pobrane) p from portale_biegi where portal='linkedin'"
        )[0]
        m = re.search(
            r'<tr\b[^>]*>.*?LinkedIn.*?</tr>',
            h,
            re.S,
        )
        self.assertIsNotNone(m)
        self.assertIn(f">{lin['p']}<", m.group(0))
        self.assertIn(f'<span class="bar-num-val">{lin["n"]}</span>', m.group(0))
        self.assertIn("42 nowe ·", h)
        self.assertEqual(self.get("dziennik?okno=cokolwiek")[0], 200)

    def test_wyslane_i_oferty_i_ustawienia_odpowiadaja(self):
        for s in ("wyslane", "oferty", "ustawienia"):
            self.assertIn("cv-topbar", self.html(s))  # wszystkie ekrany korzystają z jednej ramy
        self.assertEqual(self.get("nie-ma")[0], 404)


class TestCzekajaceNaPulpicie(Podstawa):
    """Licznik i kafelek czekających prowadzą do kart z „Wyślij” na ekranie Dziś (`/`), bo ekran /oferty ich nie ma (D-2026-11-18-01).

    Kontrakt: kafelek „Czekają na Twoją akceptację” to `<a class="stat hot" href="#czekaja">`; ekran `/` ma dokładnie jeden
    element `id="czekaja"` (sekcja z `strona_oferty.sekcja_czekaja`) z kartami ofert czekających. Plakietka z liczbą
    czekających (`badge bg-blue text-blue-fg`) stoi przy pozycji menu „Dziś” na wszystkich ekranach; przy „Wszystkie oferty”
    plakietki nie ma.
    """

    MENU = re.compile(r'<nav class="cv-nav"[^>]*aria-label="Główne"[^>]*>(.*?)</nav>', re.S)

    def setUp(self):
        self.uruchom()

    def zapytanie(self, sql, *arg):
        db = dziennik.otworz(self.kat / "stan.db")
        self.addCleanup(db.close)
        return db.execute(sql, arg).fetchall()

    def pozycje_menu(self, h: str) -> dict:
        """{nazwa pozycji menu: HTML jej linku}; nazwa bez liczby z plakietki."""
        nav = self.MENU.search(h)
        self.assertIsNotNone(nav, "strona ma menu")
        return {
            re.sub(r"<[^>]+>|\d+", "", a).strip(): a
            for a in re.findall(r"<a\b.*?</a>", nav.group(1), re.S)
        }

    def test_plakietka_hot_przy_pulpicie_a_nie_przy_ofertach_w_obu_ramach(self):
        oczek_dzis = re.search(r'data-dzis-razem="(\d+)"', self.html("")).group(1)
        for sciezka in ("", "oferty", "oferta/625/101"):
            with self.subTest(strona=sciezka or "Dziś"):
                menu = self.pozycje_menu(self.html(sciezka))
                self.assertRegex(
                    menu["Do zrobienia"],
                    rf'<span class="cv-nav-badge">{oczek_dzis}</span>.*?<span>Do zrobienia</span></a>$',
                )
                self.assertNotIn("cv-nav-badge", menu["Oferty"])

    def test_sekcja_cv_gotowe_ma_przycisk_wysylki(
        self,
    ):
        s = st.Stan(self.kat / "stan.db", 2)
        gotowa_wysylka(self.kon, s, {"tab": 625, "id": 101, "firma": "FIRMA ALFA", "tytul": "Product Owner"})
        s.zamknij()
        self.assertEqual(
            self.zapytanie("select stan from aplikacje where tab=625 and wiersz=101")[
                0
            ]["stan"],
            st.CV_GOTOWE,
        )
        h = self.html("")
        self.assertEqual(h.count('id="czekaja"'), 1)
        self.assertNotIn('href="./?oferta=625-101"', h)
        sekcja = h.split('data-zadania="gotowe"', 1)[1].split("</section>", 1)[0]
        self.assertIn('name="akcja" value="wyslij"', sekcja)
        self.assertIn('href="oferta/625/101?wroc=oferty%3Fzakladka%3Dgotowe"', self.html("oferty?zakladka=gotowe"))
        # Bezpośredni adres szczegółów nadal pozwala wysłać gotowe CV.
        h_101 = self.html("?oferta=625-101")
        karty = [
            k
            for k in re.findall(r"<article\b.*?</article>", h_101, re.S)
            if 'id="cv-dzis-podglad"' in k and 'name="wiersz" value="101"' in k
        ]
        self.assertEqual(len(karty), 1, "szczegóły oferty 101 (CV_GOTOWE) na ekranie Dziś")
        self.assertIn("FIRMA ALFA", karty[0])
        self.assertIn('name="akcja" value="wyslij"', karty[0])

    def test_p6663_czekaja_ma_scroll_margin_top_pod_przyklejony_pasek(self):
        """P-6663: #czekaja ma scroll-margin-top w panel.css, z większym odstępem w @media (max-width:900px) po regule bazowej."""
        from automat import strona_szablon as sz

        css = sz.CSS
        baza = re.search(
            r"(?:#czekaja|\.section\[id\])[^{]*\{[^}]*scroll-margin-top:\s*(\d+)px",
            css,
        )
        self.assertIsNotNone(baza, "brak reguły scroll-margin-top dla #czekaja w panel.css")
        self.assertGreaterEqual(int(baza.group(1)), 70)
        mobilne = re.search(
            r"@media\s*\(\s*max-width:\s*900px\s*\)\s*\{[^}]*(?:#czekaja|\.section\[id\])[^{]*\{[^}]*scroll-margin-top:\s*(\d+)px",
            css,
        )
        self.assertIsNotNone(
            mobilne, "brak mobilnej reguły scroll-margin-top dla #czekaja w @media (max-width:900px)"
        )
        self.assertLess(baza.start(), mobilne.start(), "reguła mobilna musi być po bazowej")
        self.assertGreater(int(mobilne.group(1)), int(baza.group(1)))
        self.assertIn("scroll-margin-top", self.html(""))


def doprowadz(s: st.Stan, stan: str, o: dict) -> None:
    """Prowadzi ofertę 625/7 dozwolonymi przejściami do podanego stanu (wysyłka przez prawdziwe zadania)."""
    t, w = o["tab"], o["id"]
    if stan in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE, st.ZATRZYMANA, st.CZEKA):
        sciezki = {st.WYBRANA: [st.WYBRANA], st.ZWIAD: [st.WYBRANA, st.ZWIAD], st.CV_W_TOKU: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU],
                   st.CV_GOTOWE: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE], st.ZATRZYMANA: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.ZATRZYMANA],
                   st.CZEKA: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA]}[stan]
        for do in sciezki:
            s.przejdz(t, w, do, "automat", "x", o)
        return
    for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
        s.przejdz(t, w, do, "automat", "x", o)
    wy = Wysylki(s)
    z = wy.zlec(t, w, "wyslij", "ashby", "wlasciciel:strona", "x", o)
    if stan == st.DO_WYSYLKI:
        return
    wy.przyjmij(z, "mac")
    if stan != st.W_WYSYLCE:
        wy.zakoncz(z, stan, "x", {}, "agent:mac")


STANY_PRZYCISKOW = (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE, st.ZATRZYMANA, st.CZEKA, st.DO_WYSYLKI, st.W_WYSYLCE,
                    st.PROBA, st.WYSLANA, st.WYSLANA_NIEPOTW)
AKCJA = re.compile(r'name="akcja" value="(\w+)"')


class TestPrzyciskiILinkiPerStan(unittest.TestCase):
    """Akcje i link ogłoszenia pozostają dostępne w teczce, także po wysłaniu."""

    OFERTA = {"tab": 625, "id": 7, "firma": "Alfa", "tytul": "Rola", "url": "https://x.test/7"}

    def swiat(self, stan: str, poziom: int):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        kon = pomoc.kon(poziom)
        kon.dane["sciezki"]["wyniki"] = str(kat)
        s = st.Stan(":memory:", poziom)
        self.addCleanup(s.zamknij)
        doprowadz(s, stan, self.OFERTA)
        return kon, s, Widok(kon, s, strona.znacznik(kon["strona.token"]))

    def stara(self, kon, s, zn) -> str:
        fazy2 = strona_teczki.zloz(s, kon["sciezki.wyniki"], zn, True, strona.POWODY_ODRZUTU, kon.poziom)
        return strona.zloz(None, s.stany(), s.aplikacje(st.WYBRANA), zn, True, None, fazy2)

    def test_te_same_przyciski_na_liscie_i_na_stronie_oferty_w_kazdym_stanie(self):
        for poziom in (1, 2):
            for stan in STANY_PRZYCISKOW:
                with self.subTest(stan=stan, poziom=poziom):
                    kon, s, w = self.swiat(stan, poziom)
                    stare = sorted(AKCJA.findall(self.stara(kon, s, w.zn)))
                    lista = strona_oferty.strona_oferty(w) + strona_oferty.strona_wyslane(w)  # wysłane mają osobną stronę
                    wyslana = stan in (st.WYSLANA, st.WYSLANA_NIEPOTW)
                    self.assertEqual(sorted(AKCJA.findall(lista)), [] if wyslana else stare, "listy /oferty i /wyslane")
                    self.assertEqual(sorted(AKCJA.findall(strona_oferta.strona_oferta(w, 625, 7))), stare, "strona oferty")

    def test_z_panelu_na_poziomie_1_dodaje_przyciski_wysylki_na_liscie_i_stronie_oferty(self):
        for z_panelu, ma in ((True, True), (False, False)):
            with self.subTest(z_panelu=z_panelu):
                kon, s, w = self.swiat(st.CV_GOTOWE, 1)
                kon.dane["wysylka"]["z_panelu"] = z_panelu
                for html in (strona_oferty.strona_oferty(w), strona_oferta.strona_oferta(w, 625, 7)):
                    akcje = set(AKCJA.findall(html))
                    self.assertEqual({"wyslij", "reczna"} <= akcje, ma)
                    self.assertIn("proba", akcje)

    def test_oferta_wybrana_nie_ma_zadnego_formularza(self):
        kon, s, w = self.swiat(st.WYBRANA, 2)
        for html in (strona_oferty.strona_oferty(w), strona_oferta.strona_oferta(w, 625, 7)):
            self.assertNotIn('name="wiersz" value="7"', html)

    def test_link_do_ogloszenia_z_noopener_w_kazdym_stanie_na_liscie_i_na_stronie_oferty(self):
        for stan in STANY_PRZYCISKOW:
            with self.subTest(stan=stan):
                kon, s, w = self.swiat(stan, 2)
                lista = strona_oferty.strona_oferty(w) + strona_oferty.strona_wyslane(w)
                link = r'<a href="https://x\.test/7"[^>]*rel="noopener noreferrer"'
                self.assertRegex(strona_oferta.strona_oferta(w, 625, 7), link)
                if stan in (st.WYSLANA, st.WYSLANA_NIEPOTW):
                    self.assertNotRegex(lista, link)
                else:
                    self.assertRegex(lista, link)


class TestLinkiWKolejce(Podstawa):
    def test_kolejka_i_pominiete_maja_link_do_ogloszenia(self):
        self.uruchom()
        for sciezka in ("?oferta=625-1", "oferta/625/1"):
            self.assertRegex(self.html(sciezka), r'<a href="https://www\.pracuj\.pl/praca/1"[^>]*rel="noopener noreferrer"', sciezka)
        self.assertRegex(self.html("oferta/625/2"), r'<a href="https://nofluffjobs\.com/job/2"[^>]*rel="noopener noreferrer"')


if __name__ == "__main__":
    unittest.main()


class TestPodpisPasowaly(unittest.TestCase):
    """Podpis kafelka „Pasowały do Ciebie”: poprawna odmiana liczby pominiętych ofert."""

    def test_odmiana(self):
        from automat.strona_pulpit import _podpis_pasowaly

        self.assertNotIn("pominąłem", _podpis_pasowaly(0))
        self.assertIn("1 ofertę pominąłem", _podpis_pasowaly(1))
        self.assertIn("2 oferty pominąłem", _podpis_pasowaly(2))
        self.assertIn("5 ofert pominąłem", _podpis_pasowaly(5))
        self.assertIn("22 oferty pominąłem", _podpis_pasowaly(22))
        self.assertNotIn("Pozostałe", _podpis_pasowaly(1))
