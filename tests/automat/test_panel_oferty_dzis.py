"""Trzy poprawki panelu ofert: PDF z teczki otwiera się w przeglądarce, widok „Dziś” na /oferty, ekran oferty bez „Szczegółów”."""

import datetime
import http.client
import re
import tempfile
import unittest
from pathlib import Path

import pomoc_oferty
import pomoc_panel
from automat import serwer_pliki, strona_oferta, strona_oferty_dzis
from automat import serwer_strony as sv
from automat.strona_cykl import STREFA
from automat.strona_widok import Widok
from test_panel_strony import Podstawa, TOKEN


def warszawa() -> datetime.date:
    """Dzisiejsza data w Europe/Warsaw (tak samo jak `Widok.dzis_warszawa`), niezależnie od strefy komputera."""
    return datetime.datetime.now(STREFA).date() if STREFA is not None else datetime.date.today()


class TestPdfZTeczki(Podstawa):
    def setUp(self):
        self.uruchom()

    def naglowki(self, sciezka):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", f"/{TOKEN}/{sciezka}")
        r = c.getresponse()
        r.read()
        return (
            r.status,
            r.getheader("Content-Type"),
            r.getheader("Content-Security-Policy"),
            r.getheader("Content-Disposition"),
        )

    def test_pdf_ma_polityke_bez_sandbox_i_otwiera_sie_w_karcie(self):
        for plik in ("CV-Anna.pdf", "Cover-Letter-Anna.pdf"):
            kod, typ, csp, dyspozycja = self.naglowki(f"teczka/625/101/{plik}")
            self.assertEqual((kod, typ), (200, "application/pdf"), plik)
            self.assertNotIn("sandbox", csp, plik)
            self.assertTrue(dyspozycja.startswith("inline"), plik)
            self.assertNotIn("attachment", dyspozycja, plik)

    def test_html_i_md_z_teczki_dalej_ida_z_sandbox(self):
        kod, t, csp, dyspozycja = self.naglowki("teczka/625/101/raport.html")
        self.assertEqual((kod, t), (200, "text/html; charset=utf-8"))
        self.assertIn("sandbox", csp)
        self.assertIsNone(dyspozycja)
        # surowy .md tylko jako plik do zapisania; bez `pobierz` to podgląd w ramie panelu
        kod, t, csp, dyspozycja = self.naglowki("teczka/625/101/ocena.md?pobierz=1")
        self.assertEqual((kod, t), (200, "text/plain; charset=utf-8"))
        self.assertIn("sandbox", csp)
        self.assertTrue(dyspozycja.startswith("attachment"))
        kod, t, csp, _ = self.naglowki("teczka/625/101/ocena.md")
        self.assertEqual((kod, t), (200, "text/html; charset=utf-8"))
        self.assertEqual(csp, sv.CSP_STRONY)

    def test_nazwa_pdf_z_polskimi_literami_w_naglowku_ma_kodowanie(self):
        with tempfile.TemporaryDirectory() as t:
            kat = Path(t)
            (kat / "CV-Żółć.pdf").write_bytes(b"%PDF-1.4")
            _, _, _, naglowki = serwer_pliki._odpowiedz(
                kat / "CV-Żółć.pdf", "application/pdf", serwer_pliki.CSP_PDF
            )
            self.assertEqual(
                naglowki["Content-Disposition"],
                "inline; filename*=UTF-8''CV-%C5%BB%C3%B3%C5%82%C4%87.pdf",
            )


class TestDzienZnalezienia(unittest.TestCase):
    def test_czas_z_z_i_z_przesunieciem_liczony_w_warszawie(self):
        f = strona_oferty_dzis.dzien_znalezienia
        self.assertEqual(f("2026-11-08T08:00:00Z"), "2026-11-08")
        self.assertEqual(
            f("2026-11-08T23:30:00Z"), "2026-11-09"
        )  # w listopadzie Warszawa to UTC+1
        self.assertEqual(
            f("2026-07-08T22:30:00.123456Z"), "2026-07-09"
        )  # w lipcu UTC+2
        self.assertEqual(f("2026-11-08T00:30:00+01:00"), "2026-11-08")
        self.assertEqual(f("2026-11-08T23:30:00-05:00"), "2026-11-09")
        self.assertEqual(f("2026-11-08"), "2026-11-08")

    def test_zepsuty_albo_pusty_zapis_nie_jest_dzisiejszy(self):
        for zly in ("", None, "wczoraj", "2026-13-45"):
            self.assertEqual(strona_oferty_dzis.dzien_znalezienia(zly), "", zly)


class TestWidokDzis(Podstawa):
    def setUp(self):
        self.uruchom(dzis=warszawa())
        pomoc_oferty.zasiej_swiat(self.kon, self.kat, warszawa())  # nowy ekran: wysłane leżą na liście wszystkich ofert

    def test_widok_dzis_to_200_z_ofertami_ze_wszystkich_grup(self):
        h = self.html("oferty?dzien=dzis")
        for firma in (
            "HOTEL BURSZTYN",
            "FIRMA ALFA",
            "FIRMA BETA",
            "MASSIVE ROCKET",
            "N8N",
            "NORDLYS TRAVEL",
        ):
            self.assertIn(firma, h, firma)
        self.assertIn('id="wszystkie"', h)  # W1: jedna lista zamiast sekcji stanów
        for tytul in (
            "CV gotowe: wyślij albo odrzuć",
            "Pasujące oferty bez CV",
            "CV w pisaniu",
            "Pominięte przez automat",
        ):
            self.assertNotIn(tytul, h, tytul)
        # sekcji „Wysłane” nowy ekran nie ma: wysłana oferta leży na liście wszystkich ofert ze stanem „Wysłane”
        self.assertRegex(h, r'MASSIVE ROCKET</span>.*?<span class="status-indicator purple[^"]*"[^>]*>.*?Wysłane</span>')

    def test_odrzucona_przez_automat_ma_powod_w_jednym_zdaniu(self):
        """Pominięta oferta z oceną 30% jest w zestawieniu i lejku, poza zadaniami."""
        h = self.html("oferty?dzien=dzis")
        self.assertIn("TELEKONSULT", h)
        self.assertNotIn('name="akcja" value="mimo"', h)
        pulpit = self.html("")
        self.assertNotIn("TELEKONSULT", pulpit)
        self.assertIn("Poniżej progu (30%)", h)
        self.assertIn("Od wczoraj automat przejrzał 2 ogłoszenia", pulpit)

    def test_przelacznik_ma_liczbe_i_prowadzi_do_osobnego_adresu_na_obu_widokach(self):
        """Przełącznik „Wszystkie | Dziś N” zastąpiły filtry: odnośnik „Dziś” i licznik „N z M ofert”."""
        oczekiwane = (
            7  # 2 z kolejki dnia (jedna pominięta) + 5 aplikacji założonych dziś
        )
        d = warszawa().isoformat()
        for adres in ("oferty", "oferty?dzien=dzis"):
            h = self.html(adres)
            self.assertIn(f'href="oferty?od={d}&amp;do={d}"', h, adres)
            self.assertIn('href="oferty"', h, adres)
        h = self.html("oferty?dzien=dzis")
        self.assertIn(f'<a href="oferty?od={d}&amp;do={d}" class="seg-btn active" aria-current="true">Dziś</a>', h)
        self.assertIn(f'<strong>1–{oczekiwane}</strong> z <strong>{oczekiwane}</strong> ofert', h)
        self.assertEqual(re.findall(r"<script[^>]*>", h), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", h)

    def test_zwykla_lista_ofert_zostaje_bez_zmian_poza_przelacznikiem(self):
        for adres in ("oferty", "oferty?dzien=cokolwiek"):
            h = self.html(adres)
            self.assertIn('id="wszystkie"', h, adres)  # W1: pełna lista zamiast sekcji stanów
            self.assertIn('<a href="oferty" class="seg-btn active" aria-current="true">Kiedykolwiek</a>', h, adres)


class TestOfertyStarsze(unittest.TestCase):
    def widok(self, dzis_warszawa, dzien_zasiewu=None):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        kon, s, _ = pomoc_panel.swiat(kat, dzien_zasiewu or dzis_warszawa)
        self.addCleanup(s.zamknij)
        return Widok(kon, s, "z", True, dzis_warszawa=dzis_warszawa)

    def test_oferta_z_kolejki_znaleziona_wczoraj_nie_jest_dzisiejsza(self):
        dzis = warszawa()
        w = self.widok(dzis, dzis - datetime.timedelta(days=1))
        d = strona_oferty_dzis.dzisiejsze(w)
        self.assertEqual((d["nowe"], d["pominiete"]), ([], []))
        self.assertEqual(len(d["czekaja"]), 3)  # CV_GOTOWE x2 i ZATRZYMANA założone dziś zostają

    def test_dzien_widoku_decyduje_o_dzisiejszych(self):
        dzis = warszawa()
        w = self.widok(dzis)
        self.assertEqual(strona_oferty_dzis.ile_dzisiaj(strona_oferty_dzis.dzisiejsze(w)), 7)
        w.dzis_warszawa = dzis + datetime.timedelta(days=3)
        self.assertEqual(strona_oferty_dzis.ile_dzisiaj(strona_oferty_dzis.dzisiejsze(w)), 0)
        self.assertIn("Dziś nie znalazłem jeszcze żadnej oferty.", strona_oferty_dzis.strona_dzis(w))

    def test_oferta_bez_daty_pobrania_i_z_zepsutym_zapisem_nie_wchodzi_do_dzis(self):
        w = self.widok(warszawa())
        bieg = w.s.ostatni_bieg()["wynik"]
        for o in bieg["kolejka"] + bieg["pominiete"]:
            o["pobrano"] = "" if o["id"] % 2 else "wczoraj"
        w.s.zapisz_bieg(bieg)
        d = strona_oferty_dzis.dzisiejsze(w)
        self.assertEqual((d["nowe"], d["pominiete"]), ([], []))

    def test_aplikacja_zalozona_po_polnocy_w_warszawie_jest_dzisiejsza_przy_zapisie_w_utc(self):
        """Serwer w UTC zapisuje 23:30 UTC (po północy w Warszawie); „dziś” to dzień warszawski, nie systemowy."""
        w = self.widok(datetime.date(2026, 11, 9))
        for utworzono, ile in (("2026-11-08T23:30:00+00:00", 5), ("2026-11-08T22:30:00+00:00", 0)):
            w.s.db.execute("UPDATE aplikacje SET utworzono=?", (utworzono,))
            d = strona_oferty_dzis.dzisiejsze(w)
            aplikacje = sum(len(d[k]) for k in ("czekaja", "w_pracy", "w_wysylce", "wyslane"))
            self.assertEqual(aplikacje, ile, utworzono)


class TestEkranOfertyBezSzczegolow(unittest.TestCase):
    def test_zadna_oferta_nie_ma_sekcji_dla_dociekliwych(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        kon, s, _ = pomoc_panel.swiat(kat)
        self.addCleanup(s.zamknij)
        w = Widok(kon, s, "z", True, datetime.date.today())
        sprawdzone = 0
        for tab, wiersz in (
            (625, 101),
            (625, 103),
            (625, 104),
            (625, 105),
            (625, 1),
            (625, 2),
        ):
            h = strona_oferta.strona_oferta(w, tab, wiersz)
            self.assertIsNotNone(h, (tab, wiersz))
            for slowo in (
                "dociekliwych",
                "Co zrobiłem",
                "Historia decyzji",
                "Ostatnia wysyłka",
            ):
                self.assertNotIn(slowo, h, (tab, wiersz, slowo))
            self.assertIn("Pliki tej oferty", h)
            sprawdzone += 1
        self.assertEqual(sprawdzone, 6)

    def test_ekran_oferty_nie_zawiera_nazw_technicznych_z_historii(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        kon, s, _ = pomoc_panel.swiat(kat)
        self.addCleanup(s.zamknij)
        w = Widok(kon, s, "z", True, datetime.date.today())
        h = strona_oferta.strona_oferta(w, 625, 103)
        self.assertIsNone(
            re.search(r"<th>(krok|wynik|czas|koszt|uwagi|kiedy|stan|powód)</th>", h)
        )


if __name__ == "__main__":
    unittest.main()
