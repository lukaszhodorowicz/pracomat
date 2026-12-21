"""Pliki teczki w panelu: jeden nagłówek długości, pliki .md jako strona panelu, zdjęcia ekranu w nowej karcie.

Źródło: nocny test panelu 2–3.12.2026 (P7: podwójny `Content-Length`; surowe `pytania.md` i `weryfikacja.md`
z tabelą kosztów; zrzut z wysyłki w tej samej karcie z błędami zabezpieczeń w konsoli).
"""

import http.client
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import pomoc_panel
from automat import podglad_md
from automat import serwer_strony as sv
from automat import teczka as tk
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle

TOKEN = "tajny-token-strony-testowy-01"

WERYFIKACJA = "\n".join([
    "# Weryfikacja — Alfa, Rola",
    "",
    "Pięć niezależnych filtrów (osobne uruchomienia agentów), automat poziomu 2.",
    "",
    "## Protokół",
    "",
    "| Filtr | R1 |",
    "| --- | --- |",
    "| `cv-filtr-faktow` | OK |",
    "| `cv-filtr-jezyka` | POPRAW |",
    "",
    "## Koszt filtrów",
    "",
    "| Filtr | Runda | Model | USD | Wejście | Z pamięci | Zapis pamięci | Wyjście |",
    "| --- | --- | --- | --- | --- | --- | --- | --- |",
    "| `cv-filtr-faktow` | 1 | sonnet | 0.0123 | 100 | 0 | 0 | 50 |",
    "| **Suma** | | | 0.0123 | 100 | 0 | 0 | 50 |",
    "",
    "## Poprawione",
    "",
    "- po rundzie 1: zdanie o *Excelu* <script>alert(1)</script>",
    "",
    "## Werdykt",
    "",
    "- **Całość: OK**",
    "- Surowe odpowiedzi filtrów: `_filtry/`.",
])


class Podstawa(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, s, _ = pomoc_panel.swiat(self.kat)
        s.zamknij()
        self.dowod = next((self.kat / "wyniki").glob("*/_wysylka/*"))
        self.teczka = self.dowod.parent.parent
        p = tk.Pytania(self.teczka)
        p.dodaj("0.7 formularz", "Pole wymagane „Telefon”: brak wartości w kandydat.toml.", "formularz.json", "blokuje")
        p.dodaj("5 weryfikacja", "Czy masz certyfikat AWS?", "oferta.md", "uzupełnij bazę", ("tak", "nie"))
        p.zapisz("Alfa, Rola")
        (self.teczka / "weryfikacja.md").write_text(WERYFIKACJA, encoding="utf-8")
        (self.teczka / "CV-Anna-Alfa.pdf").write_bytes(b"%PDF-1.4 atrapa pdf")
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        uruchom_w_tle(self, self.serwer)

    def get(self, sciezka):
        c = http.client.HTTPConnection("127.0.0.1", self.serwer.server_address[1], timeout=5)
        c.request("GET", f"/{TOKEN}/{sciezka}")
        r = c.getresponse()
        tresc = r.read()
        c.close()
        return r.status, r.msg, tresc


class TestJedenContentLength(Podstawa):
    def sprawdz(self, sciezka):
        kod, nagl, tresc = self.get(sciezka)
        self.assertEqual(kod, 200, sciezka)
        dl = nagl.get_all("Content-Length")
        self.assertEqual(dl, [str(len(tresc))], sciezka)
        return nagl, tresc

    def test_pdf_ma_jeden_naglowek_rowny_dlugosci(self):
        nagl, tresc = self.sprawdz("teczka/625/103/CV-Anna-Alfa.pdf")
        self.assertEqual(tresc, b"%PDF-1.4 atrapa pdf")
        self.assertEqual(nagl["Content-Type"], "application/pdf")

    def test_serwer_wylicza_dlugosc_nawet_gdy_odpowiedz_pliku_ma_wlasny_naglowek(self):
        wynik = (200, "application/pdf", b"%PDF-1.4", {"content-length": "123"})
        with patch("automat.serwer_pliki.plik_teczki", return_value=wynik):
            _, tresc = self.sprawdz("teczka/625/103/CV-Anna-Alfa.pdf")
        self.assertEqual(tresc, wynik[2])

    def test_md_podglad_i_pobranie_maja_jeden_naglowek(self):
        self.sprawdz("teczka/625/103/pytania.md")
        nagl, tresc = self.sprawdz("teczka/625/103/pytania.md?pobierz=1")
        self.assertEqual(tresc, (self.teczka / "pytania.md").read_bytes())
        self.assertIn("attachment", nagl["Content-Disposition"])

    def test_zdjecie_i_strona_panelu_maja_jeden_naglowek(self):
        self.sprawdz(f"teczka/625/103/_wysylka/{self.dowod.name}/zrzut-po.png")
        self.sprawdz("oferta/625/103")


class TestPodgladMd(Podstawa):
    def test_pytania_to_strona_panelu_bez_nazw_technicznych(self):
        pytania = self.teczka / "pytania.md"
        pytania.write_text(
            pytania.read_text(encoding="utf-8")
            + "\n## Koszt\n\n| Model | USD |\n| --- | --- |\n| test | 0.0123 |\n",
            encoding="utf-8",
        )
        kod, nagl, tresc = self.get("teczka/625/103/pytania.md")
        h = tresc.decode()
        self.assertEqual(kod, 200)
        self.assertTrue(nagl["Content-Type"].startswith("text/html"))
        self.assertIn("cv-topbar", h)  # ta sama rama co reszta panelu
        self.assertIn("Pytania do Ciebie", h)
        self.assertIn("Czy masz certyfikat AWS?", h)
        self.assertIn('href="teczka/625/103/pytania.md?pobierz=1"', h)
        self.assertIn(">Pobierz", h)
        main = h.split('id="cv-main"', 1)[1]
        for slowo in ("USD", "Koszt", "kandydat.toml", "formularz.json", "oferta.md", "pytania.md<", "0.7 formularz", "<table"):
            self.assertNotIn(slowo, re.sub(r'href="[^"]*"', "", main), slowo)

    def test_weryfikacja_bez_tabeli_kosztow_i_bez_skryptu_z_tresci(self):
        kod, _, tresc = self.get("teczka/625/103/weryfikacja.md")
        h = tresc.decode()
        main = re.sub(r'href="[^"]*"', "", h.split('id="cv-main"', 1)[1])
        self.assertEqual(kod, 200)
        self.assertIn("<table", main)  # protokół zostaje
        self.assertIn("Prawdziwość faktów", main)
        self.assertIn("Runda 1", main)
        for slowo in ("USD", "Koszt filtrów", "Wejście", "sonnet", "cv-filtr-", "_filtry", "<script>alert"):
            self.assertNotIn(slowo, main, slowo)
        self.assertIn("&lt;script&gt;", main)

    def test_odmowy_jak_dla_plikow(self):
        for zla in ("teczka/625/103/..%2Fsekret.md", "teczka/625/103/brak.md", "teczka/625/104/pytania.md",
                    "teczka/625/103/_ukryty.md"):
            self.assertEqual(self.get(zla)[0], 404, zla)

    def test_pobierz_dokument_ze_znakami_specjalnymi_w_nazwie(self):
        nazwa = "Pytania dla właściciela #1?.md"
        dane = "# Pytania\n\nTreść dokumentu".encode()
        (self.teczka / nazwa).write_bytes(dane)
        adres = f"teczka/625/103/{quote(nazwa)}"
        kod, _, tresc = self.get(adres)
        self.assertEqual(kod, 200)
        self.assertIn(f'href="{adres}?pobierz=1"', tresc.decode())
        kod, nagl, tresc = self.get(f"{adres}?pobierz=1")
        self.assertEqual(kod, 200)
        self.assertIn("attachment", nagl["Content-Disposition"])
        self.assertEqual(tresc, dane)

    def test_linki_do_plikow_md_bez_nowej_karty_i_pdf_w_nowej(self):
        h = self.get("oferta/625/103")[2].decode()
        self.assertRegex(h, r'<a [^>]*href="teczka/625/103/weryfikacja\.md"(?![^>]*target)[^>]*>')
        self.assertRegex(h, r'<a [^>]*href="teczka/625/103/CV-Anna\.pdf"[^>]*download=')
        self.assertRegex(h, r'<a [^>]*href="teczka/625/103/Cover-Letter-Anna\.pdf"[^>]*target="_blank"')
        self.assertEqual(self.get("teczka/625/103/pytania.md")[0], 200)


class TestZdjecieWNowejKarcie(Podstawa):
    def test_link_zdjecia_otwiera_nowa_karte(self):
        kod, _, tresc = self.get("oferta/625/103")
        self.assertEqual(kod, 200)
        linki = re.findall(r'<a [^>]*href="teczka/625/103/_wysylka/[^"]+"[^>]*>', tresc.decode())
        self.assertTrue(linki)
        for link in linki:
            self.assertIn('target="_blank"', link)
            self.assertIn('rel="noopener"', link)

    def test_polityka_zdjecia_nie_blokuje_podgladu_obrazu(self):
        _, nagl, _ = self.get(f"teczka/625/103/_wysylka/{self.dowod.name}/zrzut-po.png")
        csp = nagl["Content-Security-Policy"]
        self.assertIn("img-src 'self'", csp)
        self.assertIn("style-src 'unsafe-inline'", csp)
        self.assertNotIn("script-src", csp)


class TestCzyszczenie(unittest.TestCase):
    def test_tabela_kosztow_znika_takze_poza_sekcja(self):
        md = "# X\n\n| Model | USD |\n| --- | --- |\n| a | 1 |\n\nTekst"
        h = podglad_md.na_html(md)
        self.assertNotIn("USD", h)
        self.assertIn("Tekst", h)

    def test_hash_bez_spacji_i_puste_znaczniki_nie_wywalaja_podgladu(self):
        md = "#remote #12345\n#   \n-   \n####### siedem\n\n## Prawdziwy nagłówek"
        h = podglad_md.na_html(md)
        self.assertIn("#remote #12345", h)
        self.assertIn("####### siedem", h)
        self.assertIn("<h3>Prawdziwy nagłówek</h3>", h)

    def test_adresy_http_z_rozszerzeniem_nie_sa_podmieniane_na_plik(self):
        md = "- **Źródło:** https://firma.example/jobs/123.html (zamiast `config/kandydat.toml`)"
        h = podglad_md.na_html(md)
        self.assertIn("https://firma.example/jobs/123.html", h)
        self.assertNotIn("kandydat.toml", h)
        self.assertIn("Twoich danych kontaktowych", h)


if __name__ == "__main__":
    unittest.main()
