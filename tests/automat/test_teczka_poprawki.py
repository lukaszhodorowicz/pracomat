"""Testy poprawek 1:1 do makiety ekranu „Teczka oferty” (`/oferta/<tab>/<wiersz>`, cv-match-101, `roznice.md` poz. 1–23).

Sprawdzają wszystkie stałe napisy, kolejność i obecność elementów, ikony oraz kluczowe reguły CSS
zgodne z `docs/wyglad-2026-12/teczka-oferty.html`.
"""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc
import pomoc_oferty
import pomoc_panel
from pomoc_wysylka import LEVER, gotowa_wysylka
from test_oferta_ekran_tabler import _weryfikacja_md
from test_panel_oferty_dzis import warszawa
from test_panel_strony import Podstawa, doprowadz

from automat import ikony, kroki_bramki as kb, kroki_formularz as kf, kryteria, oferta_ekran, stan as st, teczka
from automat.magazyn_sqlite import MagazynSqlite
from automat.narzedzia import czytaj_strone
from automat.stan_wysylki import Wysylki
from automat.strona_widok import Widok


def _pdf_dwie_strony() -> bytes:
    obiekty = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 2 /Kids [3 0 R 4 0 R] /MediaBox [0 0 595 842] >>",
        b"<< /Type /Page /Parent 2 0 R >>",
        b"<< /Type /Page /Parent 2 0 R >>",
    )
    pdf = bytearray(b"%PDF-1.4\n")
    xref = ["0000000000 65535 f \n"]
    for nr, obiekt in enumerate(obiekty, 1):
        xref.append(f"{len(pdf):010d} 00000 n \n")
        pdf.extend(f"{nr} 0 obj\n".encode() + obiekt + b"\nendobj\n")
    start = len(pdf)
    pdf.extend(
        f"xref\n0 {len(xref)}\n{''.join(xref)}trailer\n"
        f"<< /Size {len(xref)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def _bez_stylow(html: str) -> str:
    h = re.sub(r"<style\b[^>]*>.*?</style>", "", html, flags=re.S | re.I)
    return re.sub(r"<script\b[^>]*>.*?</script>", "", h, flags=re.S | re.I)


def _sekcja(html: str, aria: str) -> str:
    m = re.search(rf'<section\b[^>]*aria-label="{re.escape(aria)}"[^>]*>(.*?)</section>', html, re.S)
    assert m is not None, f"brak sekcji aria-label={aria!r}"
    return m.group(1)


class _DaneTeczki:
    """Przygotowanie oferty z teczką w `self.kon` i `self.kat`; wspólne dla testów z serwerem i bez niego."""

    def _wstaw_oferte(self, tab: int, id_: int, **pola) -> dict:
        m = MagazynSqlite(self.kon)
        baz = {
            "id": id_,
            "tytul": "Senior Product Designer",
            "firma": "Allegro",
            "zrodlo": "czujka:pracuj",
            "pobrano": "2026-12-06T04:30:00Z",
            "url": f"https://www.pracuj.pl/praca/{id_}",
            "lokalizacja": "Warszawa",
            "work_mode": "Zdalnie",
            "employment_type": "B2B · netto",
            "salary": "18 000 – 24 000 zł",
            "triaz": "KANDYDAT",
            "ocena": "94% (mediana z 3, wstępna)",
            "powod_odsiewu": "E-commerce i płatności: 5 lat w aplikacjach transakcyjnych.",
            "kryteria": kryteria.zapisz_json(
                [
                    {
                        "klucz": "stanowisko",
                        "nazwa": "E-commerce i płatności",
                        "werdykt": "tak",
                        "uzasadnienie": "5 lat w aplikacjach transakcyjnych",
                    },
                ]
            ),
            "opis": "Zakres obowiązków:\n- Projektowanie ścieżki zakupowej.\n- Współpraca z zespołem Design Systems.",
        }
        baz.update(pola)
        m.wstaw(tab, [baz], zachowaj_id=True)
        m.zamknij()
        return {"tab": tab, "id": id_, "firma": baz["firma"], "tytul": baz["tytul"], "url": baz["url"]}

    def _przygotuj_oferte(self, id_: int = 1247, *, bez_oceny_w_db: bool = False, z_proba: bool = False, z_pdf: bool = True) -> tuple[dict, Path]:
        pola = {"ocena": ""} if bez_oceny_w_db else {}
        o = self._wstaw_oferte(625, id_, **pola)
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        doprowadz(s, st.CV_GOTOWE, o)
        s.zapisz_krok(
            625,
            id_,
            {
                "bieg": "b1",
                "krok": "ocena",
                "model": "claude-haiku-4-5",
                "poczatek": "2026-12-06T05:31:00+01:00",
                "czas_s": 14.0,
                "wynik": "ok",
                "uzycie": {"we": 1800, "wy": 610, "usd": 0.012},
            },
        )
        s.zapisz_krok(
            625,
            id_,
            {
                "bieg": "b1",
                "krok": "cv",
                "model": "claude-sonnet-4-6",
                "poczatek": "2026-12-06T05:34:00+01:00",
                "czas_s": 38.0,
                "wynik": "ok",
                "uzycie": {"we": 4500, "wy": 2340, "usd": 0.036},
            },
        )
        kat = pomoc_panel._teczka(self.kon, o, warszawa())
        (kat / "ocena.md").write_text(
            "# Ocena\n\n**Score: 94%**\n\n## Uzasadnienie\n"
            "- E-commerce i płatności: 5 lat w aplikacjach transakcyjnych\n"
            "- Design Systems: Figma Variables, iOS i Android\n\n"
            "## Wymagania\n"
            "~ Stałe obserwowanie trendów w e-mail marketingu i topowych marek DTC z Polski i ze świata (newslettery, Milled, Really Good Emails itp.) — brak wzmianki w bazie\n",
            encoding="utf-8",
        )
        (kat / "cv-dopasowane.md").write_text(
            "# Jan Kowalski\n\n"
            "## KONTAKT\n"
            "- Email: jan@example.com\n"
            "- Telefon: +48 501 234 567\n"
            "- Lokalizacja: Warszawa / Zdalnie\n"
            "- Strona: https://jankowalski.design\n\n"
            "## STANOWISKO\n"
            "Senior Product Designer\n\n"
            "## PROFIL ZAWODOWY\n"
            "Projektant produktu z 7-letnim doświadczeniem w aplikacjach mobilnych i webowych.\n\n"
            "## KOMPETENCJE\n"
            "- **Product Design (Web & Mobile):** ścieżki zakupowe i płatności\n"
            "- **Design Systems:** Figma Variables\n"
            "- **Badania użyteczności:** wywiady i testy\n"
            "- **Angielski C1:** płynna komunikacja\n\n"
            "## DOŚWIADCZENIE ZAWODOWE\n"
            "### Lead Product Designer | PayFlow\n"
            "2023 – obecnie\n"
            "- Przeprojektowałem koszyk i płatności (+11% konwersji).\n"
            "- Wdrożyłem wspólny Design System w Figma Variables.\n\n"
            "### Senior Product Designer | Marketly\n"
            "2020 – 2023\n"
            "- Projektowałem wyszukiwarkę i filtry dla 800 tys. wizyt.\n\n"
            "## WYKSZTAŁCENIE\n"
            "- Informatyka, Politechnika Warszawska\n\n"
            "## OSIĄGNIĘCIA\n"
            "- Prelegent na konferencji UX\n\n"
            "*Wyrażam zgodę na przetwarzanie moich danych osobowych przez Allegro w celu prowadzenia rekrutacji na wskazane stanowisko (zgodnie z RODO).*\n",
            encoding="utf-8",
        )
        (kat / "list-motywacyjny.md").write_text("# List\n\nDzień dobry, zgłaszam się na stanowisko.\n", encoding="utf-8")
        (kat / "odpowiedzi-formularza-allegro.md").write_text(
            "# Odpowiedzi\n\n"
            "## 1. Oczekiwane wynagrodzenie\n21 500 zł netto B2B.\n\n"
            "## 2. Dostępność\n1 miesiąc.\n\n"
            "## 3. Link do portfolio\nhttps://jankowalski.design\n\n"
            "## 4. Motywacja\nPięć lat doświadczenia w e-commerce.\n",
            encoding="utf-8",
        )
        (kat / "research-firmy.md").write_text("# Allegro\n\nLider e-commerce w Polsce.\n", encoding="utf-8")
        (kat / "formularz.json").write_text(
            json.dumps(
                {
                    "system": "pracuj",
                    "adres": "https://pracuj.pl/aplikuj/1247",
                    "werdykt_kanalu": "CV+LIST",
                    "pola": [
                        {"etykieta": "Imię i nazwisko", "typ": "tekst", "wymagane": True, "kategoria": "kontakt"},
                        {"etykieta": "E-mail", "typ": "email", "wymagane": True, "kategoria": "kontakt"},
                        {"etykieta": "CV", "typ": "plik", "wymagane": True, "kategoria": "plik"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        if z_pdf:
            (kat / "CV_Jan_Kowalski_Allegro.pdf").write_bytes(_pdf_dwie_strony())
            (kat / "do-wysylki.json").write_text(
                json.dumps(
                    {
                        "kanal": "formularz pracuj.pl",
                        "kanal_url": "https://pracuj.pl/aplikuj/1247",
                        "cv": "CV_Jan_Kowalski_Allegro.pdf",
                        "list": "Cover-Letter-Anna.pdf",
                    }
                ),
                encoding="utf-8",
            )
        else:
            (kat / "CV-Anna.pdf").unlink(missing_ok=True)
            (kat / "do-wysylki.json").write_text(
                json.dumps({"kanal": "formularz pracuj.pl", "kanal_url": "https://pracuj.pl/aplikuj/1247"}),
                encoding="utf-8",
            )
        (kat / "weryfikacja.md").write_text(
            _weryfikacja_md(
                {
                    "cv-filtr-faktow": ["OK"],
                    "cv-filtr-jezyka": ["OK"],
                    "cv-filtr-deklaracji": ["OK"],
                    "cv-filtr-jasnosci": ["OK"],
                    "cv-krytyk-dopasowania": ["POPRAW"],
                },
                werdykt="OK",
            ),
            encoding="utf-8",
        )
        if z_proba:
            wy = Wysylki(s)
            zid = wy.zlec(625, id_, "proba", "pracuj", "wlasciciel:strona", "próba", o)
            wy.przyjmij(zid, "mac")
            wy.zakoncz(zid, st.PROBA, "ok", {"pola": [{"etykieta": "Imię", "wartosc": "Jan"}]}, "agent:mac")
            dowod = kat / "_wysylka" / "20261206-053800-proba"
            dowod.mkdir(parents=True, exist_ok=True)
            (dowod / "wynik.json").write_text(json.dumps({"zadanie": {"id": zid}}), encoding="utf-8")
            (dowod / "zrzut-przed.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
            (dowod / "zrzut-po.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        return o, kat

class TestNaglowekBezSerwera(_DaneTeczki, unittest.TestCase):
    """Nagłówek Teczki oferty renderowany w procesie testu: `strona_oferta` bez serwera i portu HTTP."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, self.s, _ = pomoc_panel.swiat(self.kat)
        self.addCleanup(self.s.zamknij)
        self.kon.katalog = self.kat
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())

    def test_poz_6_7_8_9_10_11_12_naglowek_metadane_i_stepper(self):
        # Poz. 6: karta score-card widoczna także gdy ocena jest tylko w ocena.md (bez ocena_wstepna w DB)
        self._przygotuj_oferte(1247, bez_oceny_w_db=True)
        html = oferta_ekran.strona_oferta(Widok(self.kon, self.s, "zn", True), 625, 1247)
        cialo = _bez_stylow(html)
        nag = _sekcja(cialo, "Nagłówek oferty")

        # Poz. 6: score-card fit z 94% i Pasuje
        self.assertIn("score-card fit", nag)
        self.assertIn("94%", nag)
        self.assertIn("Pasuje", nag)

        # Poz. 7: plakietka „CV gotowe do wysyłki” bez ikony ptaszka i format „Oferta #1247”
        m_badge = re.search(r'<span class="static-badge green[^"]*">(.*?)</span>', nag, re.S)
        self.assertIsNotNone(m_badge)
        self.assertEqual(m_badge.group(1).strip(), "CV gotowe do wysyłki")
        self.assertNotIn("<svg", m_badge.group(1))
        self.assertIn("Oferta #1247", nag)
        self.assertNotIn("Oferta nr 625/1247", nag)

        # Poz. 8: napis „Oryginalne ogłoszenie”
        self.assertIn("Oryginalne ogłoszenie", nag)
        self.assertNotIn("Otwórz ogłoszenie", nag)

        # Poz. 9: kolumny metadanych w dokładnej kolejności bez „Kanał” i data z godziną „6 gru, 05:30”;
        # „Opublikowana” obok „Znaleziona” (cv-match-249)
        m_meta = re.search(r'<div class="meta-grid">(.*?)</div>\s*(?:<div|<section)', nag, re.S)
        self.assertIsNotNone(m_meta)
        etykiety_meta = re.findall(r'<span class="meta-label">([^<]+)</span>', nag)
        self.assertEqual(etykiety_meta, ["Firma", "Portal", "Tryb i miejsce", "Współpraca", "Widełki", "Znaleziona", "Opublikowana"])
        self.assertNotIn(">Kanał<", nag)
        self.assertIn("B2B · netto", nag)
        self.assertIn("6 gru, 05:30", nag)

        # Poz. 10: brak nadmiarowego wiersza „CV i list gotowe” między metadanymi a stepperem
        self.assertNotIn("CV i list gotowe", nag)
        self.assertNotIn("cv-state-extra", nag)

        # Poz. 11: dokładne nazwy i kolejność 6 etapów steppera
        m_kroki = re.search(r'<ol\b[^>]*aria-label="Kroki"[^>]*>(.*?)</ol>', nag, re.S)
        self.assertIsNotNone(m_kroki)
        etapy = re.findall(r'<span class="step-name">([^<]+)</span>', m_kroki.group(1))
        self.assertEqual(
            etapy,
            ["Wybór oferty", "Zwiad formularza", "Ocena i firma", "CV i list", "Kontrola", "Wysyłka"],
        )

        # Poz. 12: CSS plakietek .static-badge ma border-radius: 8px i font-weight: 700
        css = (pomoc.KORZEN / "automat" / "oferta.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.cv-offer-page\s+\.static-badge\s*\{[^}]*border-radius:\s*8px")
        self.assertRegex(css, r"\.cv-offer-page\s+\.static-badge\s*\{[^}]*font-weight:\s*700")


class TestTeczkaPoprawki1do1(_DaneTeczki, Podstawa):
    def setUp(self):
        self.uruchom()
        self.kon.katalog = self.kat
        self.addCleanup(shutil.rmtree, self.kat, True)
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())

    def test_poz_14_decyzja_siatka_2x2_kolejnosc_napisy_i_iskierka(self):
        o, _ = self._przygotuj_oferte(1249)
        s = st.Stan(self.kat / "stan.db", 2)
        gotowa_wysylka(self.kon, s, o, LEVER)
        s.zamknij()
        cialo = _bez_stylow(self.html("oferta/625/1249"))
        dec = _sekcja(cialo, "Decyzja i wysyłka")

        self.assertIn("secondary-actions-grid", dec)
        # Kolejność 4 przycisków drugorzędnych: Wyślę sam, Próba wysyłki, Popraw CV, Zapytaj agenta
        pozycje = [dec.index(n) for n in ("Wyślę sam", "Próba wysyłki", "Popraw CV", "Zapytaj agenta")]
        self.assertEqual(pozycje, sorted(pozycje), "zła kolejność przycisków w siatce 2×2")
        self.assertNotIn("Spróbuj bez wysyłania", dec)
        self.assertNotIn("Uzupełnij swoje dane", dec)
        # Ikona iskierki przy „Zapytaj agenta”
        self.assertIn(ikony.SCIEZKI["spark"], dec)

        # CSS wymusza 2 kolumny mimo reguły .cv-act-grid z rama.css
        css = (pomoc.KORZEN / "automat" / "oferta.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.cv-offer-page\s+\.secondary-actions-grid[^{]*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)")

    def test_poz_15_kontrola_kolejnosc_etykiety_i_ikona_tarczy(self):
        self._przygotuj_oferte(1250)
        cialo = _bez_stylow(self.html("oferta/625/1250"))
        kontrola = _sekcja(cialo, "Kontrola przed wysłaniem")

        etykiety = re.findall(r'<span class="check-title">([^<]+)</span>', kontrola)
        self.assertEqual(
            etykiety,
            [
                "Prawdziwość faktów",
                "Zgodność języka",
                "Deklaracje i RODO",
                "Jasność i styl",
                "Dopasowanie do oferty",
            ],
        )
        # Tarcza z ptaszkiem w środku
        self.assertIn(ikony.SCIEZKI["shield-check"], kontrola)
        self.assertIn("polyline", ikony.SCIEZKI["shield-check"])

    def test_poz_16_17_18_formularz_rodo_miniatury_i_brak_karty_plikow(self):
        # 1) Zwiad zakończony, bez żadnego PNG -> 4 wiersze (w tym RODO), ikona check-square, Pracuj.pl,
        # uczciwe puste ramki 16:9 bez rysowanych atrap SVG i bez fałszywego „Powiększ”
        self._przygotuj_oferte(1251, z_proba=False)
        cialo = _bez_stylow(self.html("oferta/625/1251"))

        # Poz. 18: brak karty „Pliki tej oferty” w widoku (ale trasa /teczka/... nadal działa!)
        self.assertNotIn('aria-label="Pliki tej oferty"', cialo)
        self.assertNotIn("Pliki tej oferty", cialo)
        kod_plik, _, _ = self.get("teczka/625/1251/weryfikacja.md")
        self.assertEqual(kod_plik, 200)

        form = _sekcja(cialo, "Formularz i próba")
        # Poz. 16: wielka litera w plakietce systemu + 4 wiersze specyfikacji z RODO i checkboxem przy Pola
        self.assertIn(">Pracuj.pl<", form)
        self.assertNotIn(">pracuj<", form)
        etykiety_spec = re.findall(r'<span class="form-spec-label">.*?</span>', form, re.S)
        teksty_spec = [re.sub(r"<[^>]+>", "", e).strip() for e in etykiety_spec]
        self.assertEqual(teksty_spec, ["Obsługa", "Pliki", "Pola", "RODO"])
        self.assertIn(ikony.SCIEZKI["check-square"], form)
        self.assertIn(ikony.SCIEZKI["lock"], form)

        # Poz. 17 bez PNG: brak udawanych SVG i brak pigułki „Powiększ” bez obrazu
        self.assertNotIn("thumb-zoom-pill", form)
        self.assertNotIn("Dane kandydata", form)
        self.assertNotIn("Gotowe do próby", form)
        self.assertEqual(form.count('class="thumb-empty"'), 2)
        self.assertIn("Przed wysłaniem", form)
        self.assertIn("Podsumowanie pól", form)

        # 2) Zwiad zakończony z prawdziwym PNG ze zwiadu -> prawdziwa miniaturka z działającym „Powiększ” (200 image/png)
        _, kat_zw = self._przygotuj_oferte(1256, z_proba=False)
        png_bajty = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        (kat_zw / "_zwiad").mkdir(exist_ok=True)
        (kat_zw / "_zwiad" / "zrzut-formularz.png").write_bytes(png_bajty)
        form_zw = _sekcja(_bez_stylow(self.html("oferta/625/1256")), "Formularz i próba")
        url_zw = "teczka/625/1256/_zwiad/zrzut-formularz.png"
        self.assertIn(f'href="{url_zw}"', form_zw)
        self.assertIn(f'src="{url_zw}"', form_zw)
        self.assertEqual(form_zw.count('<span class="thumb-zoom-pill">Powiększ</span>'), 1)
        self.assertEqual(sum(1 for l in form_zw.splitlines() if "<img" in l), 1)
        self.assertNotIn('class="thumb-empty"', form_zw)
        self.assertIn("Przed wysłaniem", form_zw)
        self.assertNotIn("Podsumowanie pól", form_zw)
        kod_png, typ_png, tresc_png = self.get(url_zw)
        self.assertEqual(kod_png, 200)
        self.assertEqual(typ_png, "image/png")
        self.assertEqual(tresc_png, png_bajty)
        # Niedozwolony plik w _zwiad zwraca 404
        kod_zly, _, _ = self.get("teczka/625/1256/_zwiad/sekret.txt")
        self.assertEqual(kod_zly, 404)

        # 3) Po próbie z prawdziwymi PNG oba zrzuty mają działające „Powiększ” i podpisy „Przed wysłaniem” oraz „Podsumowanie pól”
        self._przygotuj_oferte(1252, z_proba=True)
        form_proba = _sekcja(_bez_stylow(self.html("oferta/625/1252")), "Formularz i próba")
        self.assertIn("Przed wysłaniem", form_proba)
        self.assertIn("Podsumowanie pól", form_proba)
        self.assertEqual(form_proba.count('<span class="thumb-zoom-pill">Powiększ</span>'), 2)
        self.assertEqual(sum(1 for l in form_proba.splitlines() if "<img" in l), 2)
        self.assertNotIn("thumb-empty", form_proba)

    def test_poz_17_zwiad_zapisuje_prawdziwy_zrzut_png(self):
        png_bajty = b"\x89PNG\r\n\x1a\n" + b"test-png-zwiad"
        ladunek = json.dumps(
            {"results": [{"success": True, "screenshot": base64.b64encode(png_bajty).decode("ascii")}]}
        ).encode("utf-8")
        wywolania = []

        class _Odp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def atrapa_urlopen(req, timeout=0):
            wywolania.append((req.full_url, json.loads(req.data.decode("utf-8"))))
            return _Odp(ladunek)

        with mock.patch.object(czytaj_strone.urllib.request, "urlopen", atrapa_urlopen):
            wynik = czytaj_strone.zrzut("https://jobs.example.test/apply", "http://127.0.0.1:11235/crawl", "tok")
        self.assertEqual(wynik, png_bajty)
        self.assertTrue(wywolania[0][1]["crawler_config"].get("screenshot"))

        # Nie-PNG oraz niedozwolony schemat nie są przyjmowane
        with self.assertRaises(ValueError):
            czytaj_strone.zrzut_crawl4ai("file:///etc/passwd", "http://127.0.0.1:11235/crawl", "")
        self.assertIsNone(czytaj_strone.zrzut("https://jobs.example.test/apply", ""))

        # krok_formularz zapisuje prawdziwy zrzut do _zwiad/zrzut-formularz.png i wpisuje nazwę w formularz.json
        class _Narz:
            repo = pomoc.KORZEN

            def __init__(self, dane):
                self._dane = dane

            def zrzut_strony(self, url):
                if isinstance(self._dane, Exception):
                    raise self._dane
                return self._dane

        with tempfile.TemporaryDirectory() as tmp:
            kat_t = Path(tmp)
            kon_p = pomoc.kon(2)
            k = kb.Kontekst(
                kon_p,
                None,
                _Narz(png_bajty),
                kat_t,
                teczka.Pytania(kat_t),
                {"tab": 624, "id": 1, "firma": "Allegro", "tytul": "Designer"},
                dane={
                    "kanal_url": "https://www.pracuj.pl/praca/1",
                    "system_kanalu": "pracuj",
                    "kandydat": {"imie": "Jan", "nazwisko": "Kowalski"},
                },
            )
            kf.krok_formularz(k)
            plik_png = kat_t / "_zwiad" / "zrzut-formularz.png"
            self.assertTrue(plik_png.is_file())
            self.assertEqual(plik_png.read_bytes(), png_bajty)
            form_json = json.loads((kat_t / "formularz.json").read_text(encoding="utf-8"))
            self.assertEqual(form_json.get("zrzut"), "zrzut-formularz.png")

            # Błąd pobierania zrzutu nie przerywa kroku formularza
            kat_err = Path(tmp) / "err"
            kat_err.mkdir()
            k_err = kb.Kontekst(
                kon_p,
                None,
                _Narz(OSError("brak połączenia")),
                kat_err,
                teczka.Pytania(kat_err),
                {"tab": 625, "id": 2, "firma": "Beta", "tytul": "Designer"},
                dane={
                    "kanal_url": "https://boards.greenhouse.io/beta/jobs/2",
                    "kandydat": {"imie": "Jan", "nazwisko": "Kowalski"},
                },
            )
            kf.krok_formularz(k_err)
            self.assertFalse((kat_err / "_zwiad" / "zrzut-formularz.png").exists())
            self.assertTrue((kat_err / "formularz.json").is_file())

    def test_poz_19_20_21_22_dokumenty_zakladki_toolbar_i_szablon_cv(self):
        self._przygotuj_oferte(1253, z_pdf=True)
        cialo = _bez_stylow(self.html("oferta/625/1253"))
        dok = _sekcja(cialo, "Dokumenty do aplikacji")

        # Poz. 19: przycisk „Pobierz PDF” w nagłówku karty
        self.assertRegex(dok, r'<a\b[^>]*\bdownload\b[^>]*>.*?Pobierz PDF</a>')

        # Poz. 20: dokładne nazwy zakładek, ikony i licznik przy „Odpowiedzi”
        m_tabs = re.search(r'<div class="doc-tabs[^"]*"[^>]*>(.*?)</div>', dok, re.S)
        self.assertIsNotNone(m_tabs)
        tabs_html = m_tabs.group(1)
        for nazwa in ("CV (PDF)", "List motywacyjny", "Odpowiedzi", "O firmie", "Ogłoszenie"):
            self.assertIn(nazwa, tabs_html)
        self.assertNotIn("Odpowiedzi do formularza", tabs_html)
        self.assertNotIn("Wiadomości o firmie", tabs_html)
        self.assertIn('<span class="doc-tab-count">4</span>', tabs_html)
        self.assertIn(ikony.SCIEZKI["message-square"], tabs_html)
        self.assertIn(ikony.SCIEZKI["list-check"], tabs_html)

        # Poz. 21: pasek .cv-toolbar NAD białym arkuszem .cv-sheet
        self.assertIn("cv-toolbar", dok)
        self.assertIn("CV_Jan_Kowalski_Allegro.pdf", dok)
        self.assertIn("2 strony A4", dok)
        self.assertIn("Podgląd gotowy do druku (A4)", dok)
        self.assertLess(dok.index('class="cv-toolbar"'), dok.index('class="cv-sheet"'))

        # Poz. 22: szablon .cv-sheet: 2-kolumnowy .cv-head, .cv-role, .cv-contact, .cv-skill-tag, .cv-rodo
        self.assertIn("cv-head", dok)
        self.assertIn('<div class="cv-name">Jan Kowalski</div>', dok)
        self.assertIn('<div class="cv-role">Senior Product Designer</div>', dok)
        self.assertIn("cv-contact", dok)
        self.assertIn("jan@example.com", dok)
        self.assertIn("cv-skills-row", dok)
        self.assertIn("cv-skill-tag", dok)
        self.assertIn("cv-rodo", dok)
        self.assertIn("Wyrażam zgodę na przetwarzanie moich danych osobowych", dok)
        # Poz. 19 także bez wygenerowanego PDF — przycisk nadal widoczny (nieaktywny)
        self._przygotuj_oferte(1254, z_pdf=False)
        dok_bez_pdf = _sekcja(_bez_stylow(self.html("oferta/625/1254")), "Dokumenty do aplikacji")
        self.assertRegex(dok_bez_pdf, r'<button[^>]+disabled[^>]*>.*?Pobierz PDF</button>')
        self.assertIn("<strong>cv-dopasowane.md</strong>", dok_bez_pdf)
        self.assertNotIn("strony A4", dok_bez_pdf)

    def test_wpis_markdown_w_metadanych_nie_zastepuje_istniejacego_pdf(self):
        _, kat = self._przygotuj_oferte(1258)
        (kat / "do-wysylki.json").write_text(json.dumps({"cv": "cv-dopasowane.md"}), encoding="utf-8")
        adres = "teczka/625/1258/CV_Jan_Kowalski_Allegro.pdf"
        dok = _sekcja(_bez_stylow(self.html("oferta/625/1258")), "Dokumenty do aplikacji")
        self.assertIn(f'href="{adres}" download="CV_Jan_Kowalski_Allegro.pdf"', dok)
        self.assertEqual(self.get(adres)[:2], (200, "application/pdf"))

    def test_liczba_stron_pdf_dziala_bez_pdfinfo_i_nie_zgaduje_dla_uszkodzonego_pliku(self):
        self._przygotuj_oferte(1259, z_pdf=True)
        with mock.patch("automat.teczka.subprocess.run", side_effect=FileNotFoundError("pdfinfo")):
            dok = _sekcja(_bez_stylow(self.html("oferta/625/1259")), "Dokumenty do aplikacji")
        self.assertIn("CV_Jan_Kowalski_Allegro.pdf", dok)
        self.assertIn("2 strony A4", dok)

        _, kat_zly = self._przygotuj_oferte(1260, z_pdf=True)
        (kat_zly / "CV_Jan_Kowalski_Allegro.pdf").write_bytes(b"to nie jest pdf")
        with mock.patch("automat.teczka.subprocess.run", side_effect=FileNotFoundError("pdfinfo")):
            dok_zly = _sekcja(_bez_stylow(self.html("oferta/625/1260")), "Dokumenty do aplikacji")
        self.assertIn("CV_Jan_Kowalski_Allegro.pdf", dok_zly)
        self.assertNotIn("strony A4", dok_zly)
        self.assertNotIn("strona A4", dok_zly)

    def test_poz_23_koszt_ai_w_zlotowkach_z_przecinkiem(self):
        self._przygotuj_oferte(1255)
        cialo = _bez_stylow(self.html("oferta/625/1255"))
        hist = _sekcja(cialo, "Historia decyzji i koszty przygotowania")

        # 0.048 USD * 4.00 (kurs awaryjny, bez koszty.jsonl) = 0,19 zł
        self.assertIn("0,19 zł", hist)
        self.assertNotIn("USD", hist)
        self.assertIn("Koszt AI:", hist)
        self.assertIn("kurs awaryjny: 4,00 zł", hist)
        self.assertNotIn("kurs NBP: 4,00 zł", hist)

        # Gdy istnieje koszty.jsonl z kursem NBP, przelicza po kursie NBP i opisuje jako kurs NBP
        kat_ods = self.kat / "odsiew"
        kat_ods.mkdir(exist_ok=True)
        (kat_ods / "koszty.jsonl").write_text(
            json.dumps({"czas": "2026-12-06T05:00:00", "usd": 0.1, "kurs_nbp": 5.0}) + "\n",
            encoding="utf-8",
        )
        ods_toml = self.kat / "odsiew.toml"
        ods_toml.write_text(f'[sciezki]\nkatalog = "{kat_ods}"\n', encoding="utf-8")
        self.kon.dane.setdefault("sciezki", {})["odsiew_toml"] = str(ods_toml)
        hist_nbp = _sekcja(_bez_stylow(self.html("oferta/625/1255")), "Historia decyzji i koszty przygotowania")
        self.assertIn("0,24 zł", hist_nbp)
        self.assertIn("kurs NBP: 5,00 zł", hist_nbp)


if __name__ == "__main__":
    unittest.main()
