"""Testy zadania cv-match-47: ręczna zmiana stanu odpowiedzi w Wysłane, potwierdzenie wysyłki z linkiem i Esc, podpisy ikon w tabelach."""

from __future__ import annotations

import http.client
import re
import unittest
import urllib.parse

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_oferty_ekran import Baza as BazaOferty, wiersz_oferty
from test_panel_strony import TOKEN, Podstawa, doprowadz

from automat import stan as st
from automat import stan_odpowiedzi as so
from automat import strona
from automat.stan_wysylki import Wysylki


class TestStanOdpowiedziModel(unittest.TestCase):
    """Zapis stanu odpowiedzi w stan.db z datą oraz pierwszeństwo wyboru ręcznego nad automatycznym."""

    def setUp(self):
        self.s = st.Stan(":memory:", 2)
        self.addCleanup(self.s.zamknij)
        doprowadz(
            self.s,
            st.WYSLANA,
            {"tab": 625, "id": 50, "firma": "Alfa", "tytul": "Lead AI", "url": "https://x.test/50"},
        )
        self.odp = so.Odpowiedzi(self.s)

    def test_zapis_reczny_zapisuje_stan_date_i_zrodlo(self):
        zmieniono = self.odp.ustaw(625, 50, "rozmowa", so.ZRODLO_RECZNE, data="2026-12-03T10:15:00+01:00")
        self.assertTrue(zmieniono)
        w = self.odp.odczyt(625, 50)
        self.assertIsNotNone(w)
        self.assertEqual(w["stan"], "rozmowa")
        self.assertEqual(w["zrodlo"], so.ZRODLO_RECZNE)
        self.assertEqual(w["zmieniono"], "2026-12-03T10:15:00+01:00")

    def test_reczny_wybor_ma_pierwszenstwo_nad_automatem_i_poczta(self):
        # Najpierw automat (poczta) ustawia „odmowa”
        self.assertTrue(self.odp.ustaw(625, 50, "odmowa", so.ZRODLO_POCZTA, data="2026-12-02T08:00:00+01:00"))
        self.assertEqual(self.odp.odczyt(625, 50)["stan"], "odmowa")
        self.assertEqual(self.odp.odczyt(625, 50)["zrodlo"], so.ZRODLO_POCZTA)

        # Człowiek ręcznie zmienia na „rozmowa” — nadpisuje automat
        self.assertTrue(self.odp.ustaw(625, 50, "rozmowa", so.ZRODLO_RECZNE, data="2026-12-03T09:00:00+01:00"))
        w = self.odp.odczyt(625, 50)
        self.assertEqual((w["stan"], w["zrodlo"]), ("rozmowa", so.ZRODLO_RECZNE))

        # Kolejny przebieg poczty / automatu NIE nadpisuje ręcznego wyboru
        self.assertFalse(self.odp.ustaw(625, 50, "odmowa", so.ZRODLO_POCZTA, data="2026-12-04T08:00:00+01:00"))
        self.assertFalse(self.odp.ustaw(625, 50, "zamkniete", so.ZRODLO_AUTOMAT, data="2026-12-04T09:00:00+01:00"))
        w_po = self.odp.odczyt(625, 50)
        self.assertEqual((w_po["stan"], w_po["zrodlo"]), ("rozmowa", so.ZRODLO_RECZNE))
        self.assertEqual(w_po["zmieniono"], "2026-12-03T09:00:00+01:00")

    def test_nieznany_stan_lub_zrodlo_rzuca_blad(self):
        with self.assertRaises(ValueError):
            self.odp.ustaw(625, 50, "nieznany", so.ZRODLO_RECZNE)
        with self.assertRaises(ValueError):
            self.odp.ustaw(625, 50, "rozmowa", "kosmos")


class TestWyslaneRecznyStanIKorespondencja(Podstawa):
    """Serwer HTTP `/wyslane`: zmiana stanu na Rozmowa, filtr, źródło stanu, potwierdzenie z linkiem i Esc."""

    URL_POTW = "https://dziekujemy.pracuj.pl/aplikacja/98765"

    def setUp(self):
        self.uruchom()
        self.zn = strona.znacznik(TOKEN)
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            doprowadz(
                s,
                st.WYSLANA,
                {"tab": 625, "id": 201, "firma": "Pracuj Firma", "tytul": "Product Owner AI", "url": "https://pracuj.pl/201"},
            )
            # Zapisz dowód ze stroną podziękowania (jak w zgłoszeniu P8)
            w = Wysylki(s)
            z = w.ostatnie(625, 201)
            s.w_zamku(
                lambda db: (
                    db.execute(
                        "UPDATE wysylki SET dowod=? WHERE id=?",
                        (f'{{"potwierdzenie": {{"znalezione": true, "cytat": "adres: {self.URL_POTW}"}}}}', z["id"]),
                    ),
                    db.commit(),
                )
            )
        finally:
            s.zamknij()

    def _post(self, sciezka: str, pola: dict, naglowki: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        nag = {"Content-Type": "application/x-www-form-urlencoded", **(naglowki or {})}
        c.request("POST", f"/{TOKEN}/{sciezka}", urllib.parse.urlencode(pola), nag)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")

    def test_zmiana_stanu_na_rozmowa_zapisuje_wiersz_i_oferta_trafia_do_filtra_rozmowa(self):
        # Przed zmianą: brak zgłoszeń w filtrze Rozmowa
        self.assertNotIn("Product Owner AI", self.html("wyslane?stan=rozmowa"))

        kod, nag, _ = self._post(
            "wyslane/stan",
            {"znacznik": self.zn, "tab": "625", "wiersz": "201", "stan": "rozmowa"},
        )
        self.assertEqual(kod, 303)
        self.assertIn("wyslane", nag.get("Location", ""))

        # Wiersz zapisany w stan.db z datą i źródłem „recznie”
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            wpis = so.Odpowiedzi(s).odczyt(625, 201)
        finally:
            s.zamknij()
        self.assertIsNotNone(wpis)
        self.assertEqual(wpis["stan"], "rozmowa")
        self.assertEqual(wpis["zrodlo"], so.ZRODLO_RECZNE)
        self.assertRegex(wpis["zmieniono"], r"^\d{4}-\d{2}-\d{2}T")

        # Oferta trafia do filtra „Rozmowa” i znika z „Czeka na odpowiedź”
        h_rozmowa = self.html("wyslane?stan=rozmowa")
        self.assertIn("Product Owner AI", h_rozmowa)
        self.assertIn("Wybrane ręcznie", h_rozmowa)
        self.assertIn(wpis["zmieniono"][:10], h_rozmowa)
        self.assertNotIn("Product Owner AI", self.html("wyslane?stan=czeka"))

    def test_zmiana_stanu_z_x_fragment_zwraca_odswiezony_fragment_bez_przeladowania(self):
        kod, nag, html = self._post(
            "wyslane/stan",
            {"znacznik": self.zn, "tab": "625", "wiersz": "201", "stan": "zamkniete"},
            {"X-Fragment": "1", "X-Adres": "wyslane"},
        )
        self.assertEqual(kod, 200)
        self.assertIn("text/html", nag.get("Content-Type", ""))
        self.assertIn('data-podmien="cv-wyslane"', html)
        self.assertIn('value="zamkniete"', html)
        self.assertIn("Wybrane ręcznie", html)

    def test_zrodlo_automatyczne_z_poczty_widoczne_i_nadpisywane_recznie(self):
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            so.Odpowiedzi(s).ustaw(625, 201, "odmowa", so.ZRODLO_POCZTA, data="2026-12-02T11:00:00+01:00")
        finally:
            s.zamknij()
        h = self.html("wyslane?stan=odmowa")
        self.assertIn("Product Owner AI", h)
        self.assertIn("z poczty", h.lower())
        self.assertIn("2026-12-02", h)

        # Ręczna zmiana nadpisuje stan z poczty
        kod, _, _ = self._post(
            "wyslane/stan",
            {"znacznik": self.zn, "tab": "625", "wiersz": "201", "stan": "rozmowa"},
        )
        self.assertEqual(kod, 303)
        self.assertIn("Product Owner AI", self.html("wyslane?stan=rozmowa"))
        self.assertNotIn("Product Owner AI", self.html("wyslane?stan=odmowa"))

    def test_wyjasnienie_wszystkich_czterech_stanow_w_tym_odmowa_a_zamkniete(self):
        h = self.html("wyslane")
        for _, etykieta, _, _, opis in so.STANY:
            self.assertIn(etykieta, h)
            self.assertIn(opis, h)
        # Brak nazw technicznych widocznych dla użytkownika
        for tech in ("stan.db", "wysylki", "odpowiedzi_wyslanych", "dowod"):
            self.assertNotIn(tech, h)

    def test_potwierdzenie_wysylki_ma_klikalny_link_i_obsluge_esc_oraz_klikniecia_obok(self):
        h = self.html("wyslane")
        # Przycisk potwierdzenia (nie „Pokaż korespondencję”) ma widoczny napis, aria-label i podpowiedź data-tooltip
        self.assertNotIn("Pokaż korespondencję", h)
        self.assertIn('aria-label="Potwierdzenie wysyłki"', h)
        self.assertRegex(h, r'aria-label="Potwierdzenie wysyłki"[^>]*data-tooltip="[^"]+"')
        self.assertIn(">Potwierdzenie<", h)
        # Widoczny podpis także przy przycisku CV z podpowiedzią data-tooltip
        self.assertIn('aria-label="Pokaż wysłane CV"', h)
        self.assertRegex(h, r'aria-label="Pokaż wysłane CV"[^>]*data-tooltip="[^"]+"')
        self.assertIn(">Wysłane CV<", h)

        # Adres strony podziękowania to klikalny link <a href="..."> w okienku modalnym
        self.assertRegex(
            h,
            rf'<a\b[^>]*href="{re.escape(self.URL_POTW)}"[^>]*rel="noopener noreferrer"[^>]*>',
        )
        # Okienko korzysta z modala panelu (`data-modal-otworz`, `data-modal-zamknij`), a `panel.js` obsługuje Esc i klik obok
        self.assertIn('data-modal-otworz="cv-modal-potw-625-201"', h)
        self.assertIn('id="cv-modal-potw-625-201"', h)
        self.assertIn("data-modal-zamknij", h)

        kod, _, js_bytes = self.get("panel.js")
        self.assertEqual(kod, 200)
        js = js_bytes.decode("utf-8")
        self.assertIn("Escape", js)
        self.assertIn("zamknijModal", js)
        self.assertIn(".modal-content", js)

    def test_walidacja_blednych_zadan_wyslane_stan(self):
        # Zły znacznik CSRF -> 403
        kod, _, _ = self._post(
            "wyslane/stan",
            {"znacznik": "zly", "tab": "625", "wiersz": "201", "stan": "rozmowa"},
        )
        self.assertEqual(kod, 403)
        # Nieznany stan -> 400
        kod, _, _ = self._post(
            "wyslane/stan",
            {"znacznik": self.zn, "tab": "625", "wiersz": "201", "stan": "nieznany"},
        )
        self.assertEqual(kod, 400)
        # Oferta niewysłana (CV_GOTOWE: 625/101) -> 409
        kod, _, _ = self._post(
            "wyslane/stan",
            {"znacznik": self.zn, "tab": "625", "wiersz": "101", "stan": "rozmowa"},
        )
        self.assertEqual(kod, 409)

    def test_potwierdzenie_z_poczty_w_formacie_data_nadawca_temat_pokazuje_pola(self):
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            Wysylki(s).potwierdz(
                625,
                201,
                "Wed, 03 Dec 2026 08:10:00 +0100 | rekrutacja@pracuj.pl | Potwierdzenie aplikacji",
            )
        finally:
            s.zamknij()
        h = self.html("wyslane")
        self.assertIn("Potwierdzenie z poczty", h)
        self.assertIn("rekrutacja@pracuj.pl", h)
        self.assertIn("Potwierdzenie aplikacji", h)
        self.assertIn("Wed, 03 Dec 2026 08:10:00 +0100", h)
        # Jednocześnie zostaje klikalny link ze strony potwierdzenia
        self.assertIn(f'href="{self.URL_POTW}"', h)


class TestWyslaneNaSucho(Podstawa):
    """W trybie --na-sucho przyciski zmiany stanu są wyłączone, a POST /wyslane/stan zwraca 403."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        import pomoc_panel
        from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle
        from automat import serwer_strony as sv

        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, s, self.zadanie = pomoc_panel.swiat(self.kat)
        s.zamknij()
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu(), tylko_odczyt=True)
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def test_na_sucho_blokuje_zapis_stanu(self):
        h = self.html("wyslane")
        przyciski = re.findall(r'<button type="submit" name="stan"[^>]*>', h)
        self.assertEqual(len(przyciski), 4)
        for p in przyciski:
            self.assertIn(" disabled", p)
            self.assertIn('title="W podglądzie nie można zmienić stanu"', p)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(
            "POST",
            f"/{TOKEN}/wyslane/stan",
            urllib.parse.urlencode(
                {"znacznik": strona.znacznik(TOKEN), "tab": "625", "wiersz": "103", "stan": "rozmowa"}
            ),
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        r = c.getresponse()
        r.read()
        self.assertEqual(r.status, 403)


class TestPodpisyIkonWTabeliOfert(BazaOferty):
    """Asystent w katalogu ma przycisk ikonowy z dostępną nazwą i podpowiedzią."""

    def test_pisz_cv_ma_podpis_a_asystent_ikone_i_dostepna_nazwe(self):
        html = self.html("oferty?q=Delta")
        w = wiersz_oferty(html, "AI Specialist")
        self.assertIn("data-agent-otworz", w)
        self.assertIn('<dialog id="agent" class="cv-agent"', html)
        self.assertRegex(w, r'<button\b[^>]*aria-label="Pisz CV"[^>]*data-tooltip="[^"]+"')
        self.assertIn(">Pisz CV<", w)
        self.assertRegex(w, r'<button\b[^>]*aria-label="Zapytaj agenta"[^>]*data-tooltip="[^"]+"[^>]*><svg[^>]*>.*?</svg></button>')


if __name__ == "__main__":
    unittest.main()
