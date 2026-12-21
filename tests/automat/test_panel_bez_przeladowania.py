"""Panel nie przeładowuje się w całości w trakcie cyklu: pasek stanu i postęp pisania CV odświeżają się same, osobnymi zapytaniami.

Przeładowanie (`<meta http-equiv="refresh">`) kasowało niezapisane zmiany w formularzach (ustawienia, kreator, baza faktów).
Sprawdzane na prawdziwym serwerze: żadna strona nie ma `http-equiv`, trasy `fragment/...` zwracają aktualny stan,
`panel.js` jest jedynym skryptem, a odświeżanie w trakcie cyklu nie przeładowuje strony.
"""

import http.client
import json
import os
import re
import unittest

import pomoc_panel
from pomoc_serwer import fragment_w_pamieci

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from test_panel_strony import TOKEN, Podstawa
from test_postep_pisania import CYKL, KLUCZE, wpisz

from automat import odswiez
from automat import stan as st

STRONY = (
    "",
    "oferty",
    "wyslane",
    "ustawienia",
    "ustawienia/modele",
    "ustawienia/szukanie",
    "zaawansowane",
    "dziennik",
    "baza",
    "baza/pytania",
    "start",
    "oferta/625/105",  # pisanie CV w toku
    "oferta/625/101",  # CV gotowe
    "oferta/625/1",  # nowa
)


class Swiat(Podstawa):
    def setUp(self):
        self.uruchom()
        self.s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(self.s.zamknij)
        wpisz(
            self.s, 625, 105, st.teraz(), 5
        )  # 625/105 w CV_W_TOKU, jak w potoku po kliknięciu

    def cykl_trwa(self, trwa: bool = True):
        plik = self.kat / "cykl.lock"
        if trwa:
            plik.write_text(f"{os.getpid()}\n{CYKL}\n", encoding="utf-8")
        elif plik.exists():
            plik.unlink()

    def json(self, sciezka: str) -> dict:
        kod, typ, tresc = self.get(sciezka)
        self.assertEqual(kod, 200, sciezka)
        self.assertEqual(typ, "application/json; charset=utf-8")
        return json.loads(tresc)


class TestZadnaStronaNieMaPrzeladowania(Swiat):
    def test_w_trakcie_cyklu_zadna_strona_nie_ma_http_equiv(self):
        self.cykl_trwa()
        sprawdzone = 0
        for sciezka in STRONY:
            kod, _, tresc = self.get(sciezka)
            h = tresc.decode()
            self.assertNotIn("http-equiv", h, sciezka)
            if kod == 200:
                sprawdzone += 1
                if (
                    "<script" in h
                ):  # jedyny dozwolony skrypt: panel.js z tego serwera, nic wpisanego w stronę
                    self.assertEqual(
                        re.findall(r"<script[^>]*>", h),
                        ['<script src="panel.js" defer>'],
                        sciezka,
                    )
                    self.assertNotIn("<script>", h, sciezka)
        self.assertGreaterEqual(
            sprawdzone, 10, "za mało stron odpowiedziało 200, test nic by nie dowodził"
        )

    def test_poza_cyklem_tez_bez_http_equiv_i_bez_skryptu_gdy_nic_sie_nie_odswieza(
        self,
    ):
        self.cykl_trwa(False)
        wpisz(self.s, 625, 105, st.teraz(), 5, od=5)
        for sciezka in ("", "oferty", "ustawienia/modele", "oferta/625/101"):
            h = self.html(sciezka)
            self.assertNotIn("http-equiv", h, sciezka)
            if sciezka == "":
                # Na / oferta 625/105 jest w CV_W_TOKU -> odświeża się tylko „Teraz w pracy” (fragment/w-pracy), nie pasek cyklu
                self.assertNotIn("fragment/pasek", h, sciezka)
                self.assertIn('data-odswiez="fragment/w-pracy"', h, sciezka)
            else:
                self.assertNotIn("data-odswiez", h, sciezka)

    def test_strony_z_formularzami_maja_pasek_ale_nie_traca_danych(self):
        """Wskaźnik cyklu jest osobnym elementem poza formularzami (na /oferty), a na /ustawienia nie ma paska cyklu."""
        self.cykl_trwa()
        h_of = self.html("oferty")
        self.assertIn('data-odswiez="fragment/pasek/oferty" data-co="60"', h_of)
        self.assertEqual(h_of.count("data-odswiez="), 1, "odświeżany jest tylko wskaźnik cyklu")
        pasek = re.search(
            r'<a class="[^"]*cv-cykl[^"]*"[^>]*>(.*?)</a>', h_of, re.S
        ).group(1)
        self.assertNotIn("<form", pasek)
        self.assertNotIn("<input", pasek)
        self.assertNotIn("<select", pasek)
        h_ust = self.html("ustawienia/modele")
        self.assertNotIn("http-equiv", h_ust)
        self.assertNotIn("fragment/pasek", h_ust)
        self.assertNotIn("cv-cykl", h_ust)

    def test_csp_pozwala_tylko_na_skrypt_i_zapytania_do_tego_serwera(self):
        self.cykl_trwa()
        c = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=5
        )
        c.request("GET", f"/{TOKEN}/ustawienia/modele")
        csp = c.getresponse().getheader("Content-Security-Policy")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertIn("connect-src 'self'", csp)
        self.assertNotIn("script-src 'unsafe-inline'", csp)


class TestFragmentPaska(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        katalog = tempfile.TemporaryDirectory()
        self.addCleanup(katalog.cleanup)
        self.kat = Path(katalog.name)
        self.kon, stan, _ = pomoc_panel.swiat(self.kat)
        stan.zamknij()

    cykl_trwa = Swiat.cykl_trwa

    def json(self, sciezka):
        kod, tresc, typ = fragment_w_pamieci(self.kon, sciezka)
        self.assertEqual(kod, 200, sciezka)
        self.assertEqual(typ, "application/json; charset=utf-8")
        return json.loads(tresc)

    def test_pasek_stary_trwa_zwraca_aktualny_krok_cyklu_i_dalej(self):
        self.cykl_trwa()
        d = self.json("fragment/pasek/stara")
        self.assertTrue(d["dalej"])
        self.assertIn("Pobrane 0, sprawdzone 0, z procentem 0", d["html"])
        self.assertNotIn(
            "<header", d["html"], "odpowiedź to zawartość paska, nie cały element"
        )

    def test_pasek_nowy_trwa_zwraca_aktualny_krok_cyklu_i_dalej(self):
        self.cykl_trwa()
        for sciezka in ("fragment/pasek", "fragment/pasek/nowa"):
            d = self.json(sciezka)
            self.assertTrue(d["dalej"], sciezka)
            self.assertIn("Pobrane 0, sprawdzone 0, z procentem 0", d["html"], sciezka)
            self.assertNotIn("<header", d["html"], sciezka)

    def test_po_koncu_cyklu_pasek_mowi_dalej_falsz_i_pokazuje_koniec(self):
        self.cykl_trwa(False)
        for sciezka in ("fragment/pasek", "fragment/pasek/stara", "fragment/pasek/nowa"):
            d = self.json(sciezka)
            self.assertFalse(d["dalej"], sciezka)
            self.assertNotIn("krok", d["html"], sciezka)

class TestAdresyFragmentow(Swiat):
    def test_zle_adresy_fragmentow_to_404_a_zly_token_tez(self):
        for sciezka in (
            "fragment",
            "fragment/",
            "fragment/pasek/inna",
            "fragment/postep/625",
            "fragment/postep/x/y",
            "fragment/postep/625/1",  # oferta bez wpisu w stanie automatu
            "fragment/nie-ma",
            "fragment/pasek/nowa/dalej",
            "panel.js/x",
        ):
            self.assertEqual(self.get(sciezka)[0], 404, sciezka)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        for adres in ("fragment/pasek", "fragment/pasek/nowa", "panel.js"):
            c.request("GET", f"/zly-token/{adres}")
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 404, adres)


class TestFragmentPostepu(Swiat):
    def test_pisanie_w_toku_zwraca_kroki_i_dalej(self):
        d = self.json("fragment/postep/625/105")
        self.assertTrue(d["dalej"])
        self.assertIn("<h2>Piszę CV</h2>", d["html"])
        self.assertEqual(len(re.findall(r"<li\b", d["html"])), len(KLUCZE))
        self.assertIn(f"Dodatkowe odświeżanie karty co {odswiez.CO_POSTEP} sekundy.", d["html"])
        self.assertNotIn("pokaż wynik", d["html"])

    def test_postep_idzie_za_stanem_oferty(self):
        przed = self.json("fragment/postep/625/105")["html"]
        wpisz(self.s, 625, 105, st.teraz(), 8, od=5)
        po = self.json("fragment/postep/625/105")["html"]
        self.assertNotEqual(przed, po, "kolejne kroki muszą zmienić zawartość bloku")

    def test_po_koncu_pisania_dalej_falsz_i_odnosnik_do_wyniku_zamiast_przeladowania(
        self,
    ):
        d = self.json("fragment/postep/625/101")  # CV_GOTOWE
        self.assertFalse(d["dalej"])
        self.assertIn('href="oferta/625/101"', d["html"])
        self.assertIn("CV i list gotowe", d["html"])
        self.assertNotIn("Pisanie zakończone", d["html"])

    def test_strona_oferty_ma_blok_postepu_tylko_w_trakcie_pisania(self):
        self.assertIn(
            f'id="postep" data-odswiez="fragment/postep/625/105" data-co="{odswiez.CO_POSTEP}"',
            self.html("oferta/625/105"),
        )
        self.assertNotIn("data-odswiez", self.html("oferta/625/101"))
        self.assertNotIn("data-odswiez", self.html("oferta/625/1"))


class TestSkrypt(Swiat):
    def test_panel_js_zawiera_obsluge_mojego_cv_i_zbiorczego_uzupelniania(self):
        kod, _, tresc = self.get("panel.js")
        self.assertEqual(kod, 200)
        js = tresc.decode()
        self.assertIn("[data-fact-search]", js)
        self.assertIn("textarea[data-zb-odpowiedz]", js)

    def test_panel_js_jest_serwowany_i_nie_przeladowuje_strony(self):
        kod, typ, tresc = self.get("panel.js")
        self.assertEqual((kod, typ), (200, "text/javascript; charset=utf-8"))
        js = tresc.decode()
        self.assertEqual(js, odswiez.SKRYPT)
        for zakazane in (
            "location.reload",
            "location.href",
            "location.replace",
            "eval(",
            "document.write",
        ):
            self.assertNotIn(zakazane, js)
        self.assertIn("data-odswiez", js)
        self.assertIn("clearInterval", js, "po końcu cyklu skrypt przestaje pytać")
        self.assertIn("catch", js, "błąd sieci nie zatrzymuje odświeżania")
        self.assertIn("404", js, "fragment, którego nie ma, kończy odpytywanie")


if __name__ == "__main__":
    unittest.main()
