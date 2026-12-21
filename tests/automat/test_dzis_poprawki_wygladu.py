"""Testy poprawek panelu (cv-match-30):
1) Lista „Do decyzji”: brak podkreślenia linków w wierszach, także na :hover i .active:hover;
2) Kolor oceny wszędzie (Dziś, Wszystkie oferty, ekran oferty) na podstawie ustawienia `progi_kolejki`;
3) Czytelne formatowanie „Dlaczego pasuje” (punkty/akapity, pogrubienie „X: Y”, pełne `escape`);
4) Etykieta powodu dubla „Duplikat ogłoszenia” zamiast „to samo ogłoszenie już mam”.
"""

from __future__ import annotations

import datetime
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import pomoc

from automat import (
    dubel,
    dubel_teksty,
    dzis_ekran,
    oferta_czesci,
    oferta_ekran,
    oferty_ekran,
    oferty_filtry as of,
    oferty_karta as ok,
    oferty_wszystkie as ow,
    stan as st,
    strona,
    strona_karty as sk,
    wybor,
)
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok

DZIS = datetime.date(2026, 12, 2)


def _oferta(id_: int, tytul: str, ocena: str, powod: str = "Pasuje do profilu.") -> dict:
    return {
        "id": id_,
        "tytul": tytul,
        "firma": f"Firma {id_}",
        "zrodlo": "czujka:pracuj",
        "pobrano": f"{DZIS.isoformat()}T08:00:00Z",
        "posted": DZIS.isoformat(),
        "url": f"https://www.pracuj.pl/praca/{id_}",
        "kanal_url": f"https://jobs.lever.co/firma/{id_}",
        "lokalizacja": "Polska",
        "work_mode": "W pełni zdalnie",
        "salary": "15 000 PLN",
        "triaz": "KANDYDAT",
        "ocena": ocena,
        "powod_odsiewu": powod,
        "opis": "Pełny opis ogłoszenia zdalnego.",
    }


def _swiat(
    test: unittest.TestCase,
    progi: list[int] | None = None,
    oferty: list[dict] | None = None,
    pominiete: list[dict] | None = None,
):
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    kat = Path(t.name)
    kon = pomoc.kon(2)
    kon.dane["sciezki"]["stan_db"] = str(kat / "stan.db")
    kon.dane["sciezki"]["wyniki"] = str(kat / "wyniki")
    kon.dane["magazyn"] = "sqlite"
    kon.dane["sqlite"] = {"plik": str(kat / "oferty.db"), "tabele": [625, 624]}
    dane_bazy = kat / "dane"
    shutil.copytree(pomoc.KORZEN / "dane" / "przyklad", dane_bazy)
    kon.dane["sciezki"]["dane"] = str(dane_bazy)
    if progi is not None:
        kon.dane["progi_kolejki"] = list(progi)

    lista = oferty if oferty is not None else [
        _oferta(1, "Rola Wysoka 90", "90% (mediana z 3, wstępna)"),
        _oferta(2, "Rola Srednia 80", "80% (mediana z 3, wstępna)"),
        _oferta(3, "Rola Niska 60", "60% (mediana z 3, wstępna)"),
    ]
    m = MagazynSqlite(kon)
    m.wstaw(625, lista, zachowaj_id=True)
    m.zamknij()

    s = st.Stan(kon["sciezki.stan_db"], 2)
    kolejka = [
        {
            "tab": 625,
            "id": o["id"],
            "firma": o["firma"],
            "tytul": o["tytul"],
            "url": o["url"],
            "job_id": f"j-{o['id']}",
            "kanal": "lever",
            "kanal_url": o["kanal_url"],
            "triaz": o["triaz"],
            "ocena": o["ocena"],
            "posted": o["posted"],
            "pobrano": o["pobrano"],
            "lokalizacja": o["lokalizacja"],
            "salary": o["salary"],
            "powod_odsiewu": o["powod_odsiewu"],
            "status": "",
        }
        for o in lista
    ]
    s.zapisz_bieg(
        {
            "data": DZIS.isoformat(),
            "poziom": 2,
            "kolejka": kolejka,
            "do_potwierdzenia": [],
            "pominiete": pominiete or [],
            "masowi": [],
            "liczby": {"kolejka": len(kolejka), "pominiete": len(pominiete or [])},
        }
    )
    w = Widok(kon, s, strona.znacznik(kon["strona.token"]), dzis=DZIS, dzis_warszawa=DZIS)
    return kat, kon, s, w


class TestCssListyDoDecyzji(unittest.TestCase):
    def test_dzis_css_wylacza_podkreslenie_takze_na_hover_i_active_hover(self):
        css = (Path(dzis_ekran.__file__).parent / "dzis.css").read_text(encoding="utf-8")
        # Reguła dla .cv-dzis-item na :hover z text-decoration: none
        self.assertRegex(
            css,
            r"\.cv-dzis-item[^\{]*:hover[^\{]*\{[^}]*text-decoration:\s*none",
            "CSS listy Do decyzji musi wyłączać podkreślenie na :hover",
        )
        self.assertRegex(
            css,
            r"\.cv-dzis-item\.active:hover[^\{]*\{[^}]*text-decoration:\s*none",
            "CSS listy Do decyzji musi wyłączać podkreślenie także dla aktywnego wiersza na :hover",
        )

    def test_ekran_dzis_zawiera_regule_bez_podkreslenia_hover(self):
        _, _, s, w = _swiat(self)
        self.addCleanup(s.zamknij)
        html = dzis_ekran.strona(w, {})
        self.assertRegex(html, r"\.cv-dzis-item[^\{]*:hover[^\{]*\{[^}]*text-decoration:\s*none")


class TestKolorOcenyZProgow(unittest.TestCase):
    def test_klasa_oceny_dla_90_80_60_przy_progach_domyslnych_85_75(self):
        self.assertEqual(of.klasa_oceny(90), "badge bg-green-lt")
        self.assertEqual(of.klasa_oceny(85), "badge bg-green-lt")
        self.assertEqual(of.klasa_oceny(80), "badge bg-yellow-lt")
        self.assertEqual(of.klasa_oceny(75), "badge bg-yellow-lt")
        self.assertEqual(of.klasa_oceny(60), "badge bg-red-lt")
        self.assertEqual(of.klasa_oceny(-1), "badge bg-secondary-lt")

    def test_klasa_oceny_reaguje_na_zmienione_progi_kolejki(self):
        kon_wys = pomoc.kon(2)
        kon_wys.dane["progi_kolejki"] = [92, 82]
        self.assertEqual(of.klasa_oceny(95, kon_wys), "badge bg-green-lt")
        self.assertEqual(of.klasa_oceny(90, kon_wys), "badge bg-yellow-lt")
        self.assertEqual(of.klasa_oceny(80, kon_wys), "badge bg-red-lt")
        self.assertEqual(of.klasa_oceny(60, kon_wys), "badge bg-red-lt")

        kon_nis = pomoc.kon(2)
        kon_nis.dane["progi_kolejki"] = [70, 50]
        self.assertEqual(of.klasa_oceny(90, kon_nis), "badge bg-green-lt")
        self.assertEqual(of.klasa_oceny(80, kon_nis), "badge bg-green-lt")
        self.assertEqual(of.klasa_oceny(60, kon_nis), "badge bg-yellow-lt")
        self.assertEqual(of.klasa_oceny(40, kon_nis), "badge bg-red-lt")

    def test_kolory_na_dzis_wszystkie_oferty_i_ekranie_oferty_przy_85_75(self):
        _, _, s, w = _swiat(self, progi=[85, 75])
        self.addCleanup(s.zamknij)

        # 2) Dziś: szczegóły wybranej oferty (90%, 80%, 60%)
        for oid, klasa, proc in (
            ("625-1", "badge bg-green-lt", "90%"),
            ("625-2", "badge bg-yellow-lt", "80%"),
            ("625-3", "badge bg-red-lt", "Poniżej progu (60%)"),
        ):
            h_det = dzis_ekran.strona(w, {"oferta": [oid]})
            self.assertIn(f'class="{klasa} cv-dzis-score-big">{proc}<', h_det)

        # 3) Katalog używa werdyktu: Pasuje ma zieloną kartę, a poniżej dolnego progu ma osobny wariant.
        h_of = oferty_ekran.strona(w, {})
        self.assertRegex(h_of, r'<div class="score-card fit"[^>]*>.*?<span class="score-card-val">90%</span>')
        self.assertRegex(h_of, r'<div class="score-card fit"[^>]*>.*?<span class="score-card-val">80%</span>')
        self.assertRegex(
            h_of,
            r'<div class="score-card below"[^>]*>.*?<span class="score-card-val">60%</span>.*?<div class="score-card-label">Poniżej progu</div>',
        )

        # 4) Ekran oferty (karta oceny .score-card z tonem fit/confirm/below wg progów)
        for wid, ton, proc in (
            (1, "fit", "90%"),
            (2, "confirm", "80%"),
            (3, "below", "60%"),
        ):
            h_one = oferta_ekran.strona_oferta(w, 625, wid)
            self.assertRegex(
                h_one,
                rf'<div class="score-card {ton}"[^>]*>.*?<span class="score-card-val">{proc}</span>',
            )

    def test_kolory_wszedzie_zmieniaja_sie_przy_innych_progach_kolejki(self):
        _, _, s, w = _swiat(self, progi=[92, 70])
        self.addCleanup(s.zamknij)

        # Przy progach 92/70: 90% -> żółta, 80% -> żółta, 60% -> czerwona
        h_dzis = dzis_ekran.strona(w, {"oferta": ["625-1"]})
        self.assertIn('class="badge bg-yellow-lt cv-dzis-score-big">90%<', h_dzis)

        h_of = oferty_ekran.strona(w, {})
        self.assertRegex(h_of, r'<div class="score-card fit"[^>]*>.*?<span class="score-card-val">90%</span>')
        self.assertRegex(h_of, r'<div class="score-card fit"[^>]*>.*?<span class="score-card-val">80%</span>')
        self.assertRegex(
            h_of,
            r'<div class="score-card below"[^>]*>.*?<span class="score-card-val">60%</span>.*?<div class="score-card-label">Poniżej progu</div>',
        )

        h_one = oferta_ekran.strona_oferta(w, 625, 1)
        self.assertRegex(
            h_one,
            r'<div class="score-card confirm"[^>]*>.*?<span class="score-card-val">90%</span>',
        )


class TestFormatowanieDlaczegoPasuje(unittest.TestCase):
    def test_kilka_zdan_daje_liste_z_pogrubieniem_x_dwukropek_y(self):
        tekst = (
            "Zakres roli: projektowanie agentów AI i MCP. "
            "Tryb pracy: w pełni zdalna z Polski. "
            "Stawka mieści się w Twoich widełkach."
        )
        html = sk.formatuj_dlaczego(tekst)
        self.assertIn("<ul", html)
        elementy = re.findall(r"<li>(.*?)</li>", html, re.S)
        self.assertEqual(len(elementy), 3, html)
        self.assertIn("<strong>Zakres roli:</strong> projektowanie agentów AI i MCP.", elementy[0])
        self.assertIn("<strong>Tryb pracy:</strong> w pełni zdalna z Polski.", elementy[1])
        self.assertEqual(elementy[2], "Stawka mieści się w Twoich widełkach.")

    def test_znaki_html_sa_zabezpieczone_przez_escape(self):
        tekst = (
            "<b>Rola</b>: <script>alert(1)</script> & praca zdalna. "
            'Drugi punkt z "cudzysłowem" i <img src=x onerror=alert(2)>.'
        )
        html = sk.formatuj_dlaczego(tekst)
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<b>Rola</b>", html)
        self.assertIn("<strong>&lt;b&gt;Rola&lt;/b&gt;:</strong> &lt;script&gt;alert(1)&lt;/script&gt; &amp; praca zdalna.", html)
        self.assertIn("&lt;img src=x onerror=alert(2)&gt;", html)

    def test_skroty_nie_dziela_zdania_w_polowie_a_url_nie_pogrubia(self):
        tekst = "Wymagania obejmują np. Pythona oraz m.in. MCP pod https://example.test/docs. Praca jest w pełni zdalna."
        html = sk.formatuj_dlaczego(tekst)
        elementy = re.findall(r"<li>(.*?)</li>", html, re.S)
        self.assertEqual(len(elementy), 2, html)
        self.assertNotIn("<strong>", elementy[0])
        self.assertIn("https://example.test/docs.", elementy[0])

    def test_dlaczego_pasuje_formatuje_sie_na_dzis_ekranie_oferty_i_kartach(self):
        tekst = (
            "Dopasowanie: 5 lat z AI & <automatyzacją>. "
            "Tryb: 100% zdalna z Polski."
        )
        _, _, s, w = _swiat(self, oferty=[_oferta(1, "Analityk AI", "90%", powod=tekst)])
        self.addCleanup(s.zamknij)

        # Dziś (szczegóły)
        h_dzis = dzis_ekran.strona(w, {"oferta": ["625-1"]})
        art = re.search(r"<article\b[^>]*>(.*?)</article>", h_dzis, re.S).group(1)
        self.assertIn("<strong>Dopasowanie:</strong>", art)
        self.assertIn("<strong>Tryb:</strong>", art)
        self.assertIn("&lt;automatyzacją&gt;", art)
        self.assertNotIn("<automatyzacją>", art)
        self.assertIn("<li", art)

        # Ekran oferty nie pokazuje już karty „Ocena dopasowania”
        h_one = oferta_ekran.strona_oferta(w, 625, 1)
        self.assertNotIn('aria-label="Ocena dopasowania"', h_one)
        self.assertNotIn("<automatyzacją>", h_one)

        # Karty pomocnicze (strona_karty.ocena i oferty_karta.ocena)
        for html_karty in (sk.ocena(tekst, ""), ok.ocena(tekst, "")):
            self.assertIn("<strong>Dopasowanie:</strong>", html_karty)
            self.assertIn("<strong>Tryb:</strong>", html_karty)
            self.assertIn("&lt;automatyzacją&gt;", html_karty)
            self.assertIn("<li", html_karty)


class TestNapisDuplikatOgloszenia(unittest.TestCase):
    def test_etykiety_powodu_dubla_to_duplikat_ogloszenia(self):
        self.assertEqual(
            sk.powod_po_ludzku("duplikat: ta sama oferta jest już w kolejce dnia"),
            "Duplikat ogłoszenia",
        )
        self.assertEqual(
            ok.powod("duplikat: ta sama oferta jest już w kolejce dnia"),
            "Duplikat ogłoszenia",
        )
        t = dubel.Trafienie("w_toku", 624, 63, "t", DZIS, 0, False, "duplikat")
        et = dubel_teksty.etykieta(t)
        self.assertIn("Duplikat ogłoszenia", et)
        self.assertNotIn("To samo ogłoszenie", et)

    def test_oferta_pominieta_pokazuje_duplikat_ogloszenia(self):
        pom = [
            {
                "tab": 625,
                "id": 99,
                "firma": "Beta",
                "tytul": "Rola Dubel",
                "url": "https://www.pracuj.pl/praca/99",
                "kanal_url": "",
                "lokalizacja": "Zdalnie",
                "powod": "duplikat: ta sama oferta jest już w kolejce dnia",
            }
        ]
        _, _, s, w = _swiat(self, pominiete=pom)
        self.addCleanup(s.zamknij)

        html = oferta_ekran.strona_oferta(w, 625, 99)
        self.assertIn("Duplikat ogłoszenia", html)
        self.assertNotIn("to samo ogłoszenie już mam", html.lower())


if __name__ == "__main__":
    unittest.main()
