"""Testy nowego wyglądu ekranu „Teczka oferty” (`/oferta/<tab>/<wiersz>`, cv-match-89, makieta teczka-oferty.html):
- adres odpowiada 200 i ma wszystkie elementy z makiety: nagłówek z ikonami pól i kartą oceny, pasek 6 etapów,
  ocenę dopasowania w punktach (bez fragmentu ogłoszenia), decyzję i wysyłkę, dokumenty w zakładkach
  (w tym zakładkę ogłoszenia i szkielet podczas generowania), kontrolę przed wysłaniem, formularz i próbę
  (specyfikacja + miniatury 16:9), historię decyzji i zwijaną tabelę kosztów,
- brak podpisów pod opcjami na ekranie: opisy siedzą w `data-tooltip` (w akcjach, sprawdzeniach, kryteriach, etapach),
- wszystkie funkcje ekranu (akcje POST, stany, puste stany, brak `<select>`, live refresh) działają jak dotąd.
"""

from __future__ import annotations

import http.client
import json
import re
import shutil
import unittest
from pathlib import Path

import pomoc
import pomoc_oferty
import pomoc_panel
from pomoc_wysylka import LEVER, gotowa_wysylka
from test_oferta_ekran_tabler import _weryfikacja_md
from test_panel_oferty_dzis import warszawa
from test_panel_strony import Podstawa, doprowadz

from automat import kryteria, odlozone, oferta_ekran, stan as st, strona, teczka
from automat.magazyn_sqlite import MagazynSqlite
from automat.stan_wysylki import Wysylki


def _usun_skrypty_i_style(html: str) -> str:
    h = re.sub(r"<style\b[^>]*>.*?</style>", "", html, flags=re.S | re.I)
    return re.sub(r"<script\b[^>]*>.*?</script>", "", h, flags=re.S | re.I)


class BazaTeczki(Podstawa):
    def setUp(self):
        self.uruchom()
        self.kon.katalog = self.kat
        self.addCleanup(shutil.rmtree, self.kat, True)
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())

    def teczka_oferty(self, wiersz: int) -> Path:
        kat = teczka.znajdz(self.kat / "wyniki", 625, wiersz)
        self.assertIsNotNone(kat, f"brak teczki dla 625/{wiersz}")
        return kat

    def _wstaw_oferte(self, tab: int, id_: int, **pola) -> dict:
        m = MagazynSqlite(self.kon)
        baz = {
            "id": id_,
            "tytul": "Senior Product Designer",
            "firma": "Allegro",
            "zrodlo": "czujka:pracuj",
            "pobrano": f"{warszawa().isoformat()}T08:00:00Z",
            "url": f"https://www.pracuj.pl/praca/{id_}",
            "lokalizacja": "Warszawa",
            "work_mode": "Zdalnie",
            "salary": "18 000 – 24 000 zł",
            "triaz": "KANDYDAT",
            "ocena": "94% (mediana z 3, wstępna)",
            "powod_odsiewu": (
                "E-commerce i płatności: 5 lat w aplikacjach transakcyjnych.\n"
                "Design Systems: Figma Variables na mobile i web.\n"
                "Cytat: „Projektowanie koszyka dla 1 mln użytkowników.”"
            ),
            "kryteria": kryteria.zapisz_json(
                [
                    {
                        "klucz": "stanowisko",
                        "nazwa": "Stanowisko z Twojej listy",
                        "werdykt": "tak",
                        "uzasadnienie": "Product Designer w e-commerce",
                    },
                    {
                        "klucz": "stawka",
                        "nazwa": "Stawka od Twojego progu",
                        "werdykt": "brak",
                        "uzasadnienie": "Ogłoszenie nie podaje widełek",
                    },
                ]
            ),
            'ocena_trybu': '{"werdykt":"nie_pasuje","cytat":"Wymagane 2 dni w biurze"}',
            "opis": "Zakres obowiązków:\n- Projektowanie ścieżki zakupowej.\n- Współpraca z zespołem Design Systems.",
        }
        baz.update(pola)
        m.wstaw(tab, [baz], zachowaj_id=True)
        m.zamknij()
        return {"tab": tab, "id": id_, "firma": baz["firma"], "tytul": baz["tytul"], "url": baz["url"]}


class TestTeczkaOfertyElementyMakiety(BazaTeczki):
    def _przygotuj_pelna_oferte(self, id_: int = 801) -> tuple[dict, Path]:
        o = self._wstaw_oferte(625, id_)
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
                "czas_s": 14.2,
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
                "uzycie": {"we": 4500, "wy": 2340, "usd": 0.048},
            },
        )
        wy = Wysylki(s)
        zid = wy.zlec(625, id_, "proba", "workday", "wlasciciel:strona", "próba", o)
        wy.przyjmij(zid, "mac")
        wy.zakoncz(
            zid,
            st.PROBA,
            "ok",
            {
                "pola": [
                    {"etykieta": "Imię i nazwisko", "wartosc": "Jan Kowalski", "wymagane": True},
                    {"etykieta": "E-mail", "wartosc": "jan@example.com", "wymagane": True},
                ],
                "pliki": [{"nazwa": "CV-Jan.pdf", "w_probie": "wybrany"}],
            },
            "agent:mac",
        )
        kat = pomoc_panel._teczka(self.kon, o, warszawa())
        (kat / "ocena.md").write_text(
            "# Ocena\n\n## Uzasadnienie\n"
            "- E-commerce i płatności: 5 lat w aplikacjach transakcyjnych\n"
            "- Design Systems: Figma Variables, iOS i Android\n\n"
            "## Wymagania\n"
            "~ Testy A/B w e-commerce — w CV opisane tylko testy w płatnościach\n"
            "✗ Certyfikat Scrum — brak w bazie\n",
            encoding="utf-8",
        )
        (kat / "cv-dopasowane.md").write_text("# Jan Kowalski\n\n## Podsumowanie\n\nProjektant produktu.\n", encoding="utf-8")
        (kat / "list-motywacyjny.md").write_text("# List\n\nDzień dobry, zgłaszam się na stanowisko.\n", encoding="utf-8")
        (kat / "odpowiedzi-formularza-allegro.md").write_text(
            "# Odpowiedzi\n\n- Oczekiwania finansowe: 21 500 zł netto.\n", encoding="utf-8"
        )
        (kat / "research-firmy.md").write_text("# Allegro\n\nLider e-commerce w Polsce.\n", encoding="utf-8")
        (kat / "formularz.json").write_text(
            json.dumps(
                {
                    "system": "Workday",
                    "adres": "https://allegro.wd3.myworkdayjobs.com/pl-PL/Careers/job/801",
                    "werdykt_kanalu": "CV+LIST",
                    "pola": [
                        {"etykieta": "Imię i nazwisko", "typ": "tekst", "wymagane": True, "kategoria": "kontakt"},
                        {"etykieta": "Zgoda RODO", "typ": "tak/nie", "wymagane": True, "kategoria": "zgoda"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        (kat / "do-wysylki.json").write_text(
            json.dumps(
                {
                    "kanal": "formularz Workday",
                    "kanal_url": "https://allegro.wd3.myworkdayjobs.com/pl-PL/Careers/job/801",
                    "cv": "CV-Anna.pdf",
                    "list": "Cover-Letter-Anna.pdf",
                }
            ),
            encoding="utf-8",
        )
        (kat / "weryfikacja.md").write_text(
            _weryfikacja_md(
                {
                    "cv-filtr-faktow": ["OK"],
                    "cv-filtr-deklaracji": ["OK"],
                    "cv-filtr-jezyka": ["OK"],
                    "cv-filtr-jasnosci": ["OK"],
                    "cv-krytyk-dopasowania": ["POPRAW"],
                },
                werdykt="OK",
            ),
            encoding="utf-8",
        )
        dowod = kat / "_wysylka" / "20261206-053800-proba"
        dowod.mkdir(parents=True, exist_ok=True)
        (dowod / "wynik.json").write_text(json.dumps({"zadanie": {"id": zid}}), encoding="utf-8")
        (dowod / "zrzut-przed.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        (dowod / "zrzut-po.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        return o, kat

    def test_ekran_odpowiada_200_i_ma_wszystkie_elementy_z_makiety(self):
        o, _ = self._przygotuj_pelna_oferte(801)
        s = st.Stan(self.kat / "stan.db", 2)
        gotowa_wysylka(self.kon, s, o, LEVER)
        s.zamknij()
        kod, _, dane = self.get("oferta/625/801")
        self.assertEqual(kod, 200)
        html = dane.decode("utf-8")

        # 1. Nagłówek z kartą oceny, plakietką statyczną, linkami zewnętrznymi i paskiem metadanych z ikonami
        self.assertIn("offer-header-card", html)
        self.assertIn("score-card", html)
        self.assertIn("94%", html)
        self.assertIn("static-badge", html)
        self.assertIn("Senior Product Designer", html)
        self.assertIn("Allegro", html)
        self.assertIn("Oryginalne ogłoszenie", html)
        self.assertIn("Formularz pracodawcy", html)
        self.assertIn("meta-grid", html)
        for etykieta_pola in ("Firma", "Portal", "Tryb i miejsce", "Współpraca", "Widełki", "Znaleziona"):
            self.assertIn(etykieta_pola, html)
        self.assertIn("18 000 – 24 000 zł", html)

        # 2. Pasek 6 etapów
        self.assertIn("Postęp przygotowania", html)
        m_kroki = re.search(r'<ol\b[^>]*aria-label="Kroki"[^>]*>(.*?)</ol>', html, re.S)
        self.assertIsNotNone(m_kroki)
        self.assertEqual(len(re.findall(r"<li\b", m_kroki.group(1))), 6)

        # 3. Karta „Wymogi ogłoszenia” zamiast starej karty „Ocena dopasowania”
        self.assertIn('id="wymogi-ogloszenia"', html)
        self.assertNotIn('aria-label="Ocena dopasowania"', html)
        cialo = _usun_skrypty_i_style(html)
        self.assertNotIn("cv-eval-quote", cialo)
        self.assertNotIn("Projektowanie koszyka dla 1 mln użytkowników", cialo)

        # 4. Decyzja i wysyłka
        self.assertIn("Decyzja i wysyłka", html)
        self.assertIn("Wyślij zgłoszenie", html)
        self.assertIn("Wyślę sam", html)
        self.assertIn("Próba wysyłki", html)
        self.assertIn("Popraw CV", html)
        self.assertIn("Zapytaj agenta", html)
        self.assertIn("Odrzuć ofertę", html)
        self.assertNotIn("<select", html)

        # 5. Dokumenty w zakładkach (w tym zakładka Ogłoszenie i Pobierz PDF)
        self.assertIn("Dokumenty do aplikacji", html)
        self.assertIn('role="tablist"', html)
        for zak in ("CV (PDF)", "List motywacyjny", "Odpowiedzi", "O firmie", "Ogłoszenie"):
            self.assertIn(zak, html)
        self.assertIn("Projektowanie ścieżki zakupowej.", html)
        self.assertRegex(html, r'<a\b[^>]*\bdownload\b[^>]*>.*?Pobierz PDF</a>')

        # 6. Kontrola przed wysłaniem (pasek 5 segmentów + 5 sprawdzeń + link protokołu)
        self.assertIn("Kontrola przed wysłaniem", html)
        self.assertIn("checks-meter", html)
        self.assertEqual(html.count("checks-meter-seg"), 5)
        self.assertIn("Pełny protokół kontroli", html)
        self.assertIn("teczka/625/801/weryfikacja.md", html)

        # 7. Formularz i próba (specyfikacja + miniatury 16:9)
        self.assertIn("Formularz i próba", html)
        self.assertIn("Workday", html)
        self.assertIn("form-spec-list", html)
        self.assertIn("thumbs-grid", html)
        self.assertEqual(sum(1 for linia in html.splitlines() if "<img" in linia), 2)
        self.assertIn("Przed wysłaniem", html)
        self.assertIn("Podsumowanie pól", html)

        # 8. Historia decyzji i koszty przygotowania (oś czasu + zwijana tabela kosztów w PLN)
        self.assertIn("Historia decyzji i koszty przygotowania", html)
        self.assertIn("timeline", html)
        self.assertIn("cost-disclosure", html)
        self.assertIn("cost-table", html)
        self.assertIn("0,24 zł", html)
        self.assertIn("claude-sonnet-4-6", html)

        # 9. Brak ciemnego paska „Podgląd stanów” z makiety
        self.assertNotIn("Podgląd stanów", html)
        self.assertNotIn("proto-bar", html)

    def test_na_ekranie_nie_ma_podpisow_pod_opcjami_opisy_siedza_w_data_tooltip(self):
        o, _ = self._przygotuj_pelna_oferte(802)
        s = st.Stan(self.kat / "stan.db", 2)
        gotowa_wysylka(self.kon, s, o, LEVER)
        s.zamknij()
        html = self.html("oferta/625/802")
        cialo = _usun_skrypty_i_style(html)

        # Brak klas starych widocznych podpisów pod przyciskami, kontrolami i kryteriami
        self.assertNotIn("cv-act-hint", cialo)
        self.assertNotIn("cv-chk-desc", cialo)
        self.assertNotIn("cv-kr-desc", cialo)
        self.assertNotIn("card-sub", cialo)

        # Brak <small> w karcie „Decyzja i wysyłka”
        m_dec = re.search(r'<section[^>]*aria-label="Decyzja i wysyłka"[^>]*>(.*?)</section>', cialo, re.S)
        self.assertIsNotNone(m_dec)
        self.assertNotIn("<small", m_dec.group(1), "w karcie akcji nie może być podpisów <small>")
        # Opisy przycisków siedzą w data-tooltip
        self.assertIn('data-tooltip="', m_dec.group(1))
        self.assertIn("Wysyła CV i list przez formularz firmy", m_dec.group(1))

        # Kontrola przed wysłaniem: opisy siedzą wyłącznie w data-tooltip, nie w widocznym tekście <li>
        m_chk = re.search(r'<section[^>]*aria-label="Kontrola przed wysłaniem"[^>]*>(.*?)</section>', cialo, re.S)
        self.assertIsNotNone(m_chk)
        wiersze_chk = re.findall(r'<li\b[^>]*class="[^"]*check-row[^"]*"[^>]*>(.*?)</li>', m_chk.group(1), re.S)
        self.assertEqual(len(wiersze_chk), 5)
        self.assertIn('data-tooltip="Każde zdanie ma pokrycie"', m_chk.group(1))
        for w in wiersze_chk:
            tekst_widoczny = re.sub(r"<[^>]+>", " ", w)
            self.assertNotIn("Każde zdanie ma pokrycie", tekst_widoczny)
            self.assertNotIn("Są uwagi do dopasowania wymagań", tekst_widoczny)

        # Etapy paska postępu mają data-tooltip
        m_kroki = re.search(r'<ol\b[^>]*aria-label="Kroki"[^>]*>(.*?)</ol>', cialo, re.S)
        self.assertIsNotNone(m_kroki)
        self.assertEqual(len(re.findall(r'data-tooltip="[^"]+"', m_kroki.group(1))), 6)

    def test_w_trakcie_generowania_pokazuje_szkielet_dokumentu_bez_skoku_ukladu(self):
        o = self._wstaw_oferte(625, 803)
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        doprowadz(s, st.CV_W_TOKU, o)
        html = self.html("oferta/625/803")
        self.assertIn("skeleton-sheet", html)
        self.assertIn('aria-busy="true"', html)

    def test_przed_wyborem_bez_cytatu_i_bez_podpisow_pod_przyciskiem_napisz(self):
        self._wstaw_oferte(625, 804)
        html = self.html("oferta/625/804")
        cialo = _usun_skrypty_i_style(html)
        self.assertNotIn("cv-eval-quote", cialo)
        self.assertNotIn("Projektowanie koszyka dla 1 mln użytkowników", cialo)
        self.assertNotIn("cv-act-hint", cialo)
        self.assertIn('data-tooltip="Powstanie CV i list do tej oferty. Nic nie zostanie wysłane."', cialo)

    def test_odlozona_oferta_z_trescia_ma_przycisk_zapytaj_agenta_i_cofnij_odlozenie(self):
        o = self._wstaw_oferte(625, 805)
        o_bez = self._wstaw_oferte(625, 806, opis="")
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        self.assertTrue(odlozone.Rejestr(s).zmien(625, 805, True, "strona", "na później", o))
        self.assertTrue(odlozone.Rejestr(s).zmien(625, 806, True, "strona", "na później", o_bez))

        kod, _, dane = self.get("oferta/625/805")
        self.assertEqual(kod, 200)
        html = dane.decode("utf-8")
        m_odl = re.search(r'<section[^>]*aria-label="Odłożona"[^>]*>(.*?)</section>', html, re.S)
        self.assertIsNotNone(m_odl, "brak karty Odłożona")
        karta = m_odl.group(1)
        self.assertIn('name="akcja" value="przywroc_odlozona"', karta)
        self.assertIn("Cofnij odłożenie", karta)
        self.assertIn('name="akcja" value="zapytaj"', karta)
        self.assertIn("Zapytaj agenta", karta)
        self.assertIn('data-tooltip="', karta)
        self.assertNotIn("<small", karta)
        self.assertIn('<dialog id="agent"', html)

        # Oferta odłożona bez pobranej treści nie pokazuje przycisku ani modala agenta
        html_bez = self.html("oferta/625/806")
        self.assertIn('name="akcja" value="przywroc_odlozona"', html_bez)
        self.assertNotIn('name="akcja" value="zapytaj"', html_bez)
        self.assertNotIn('<dialog id="agent"', html_bez)

    def test_formularz_bez_pol_zgody_nie_pokazuje_rodo_potwierdzone_po_wyslaniu(self):
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        wy = Wysylki(s)

        # 1. Wysłana bez pól zgody w formularz.json -> wiersz RODO istnieje, ale nie pokazuje „Potwierdzone”
        o_bez = self._wstaw_oferte(625, 807)
        doprowadz(s, st.CV_GOTOWE, o_bez)
        zid1 = wy.zlec(625, 807, "wyslij", "workday", "wlasciciel:strona", "wyślij", o_bez)
        wy.przyjmij(zid1, "mac")
        wy.zakoncz(zid1, st.WYSLANA, "ok", {"pola": [{"etykieta": "Imię", "wartosc": "Jan"}]}, "agent:mac")
        kat1 = pomoc_panel._teczka(self.kon, o_bez, warszawa())
        (kat1 / "formularz.json").write_text(
            json.dumps({"system": "Workday", "pola": [{"etykieta": "Imię", "typ": "tekst", "kategoria": "kontakt"}]}),
            encoding="utf-8",
        )
        html_bez = self.html("oferta/625/807")
        m_form1 = re.search(r'<section[^>]*aria-label="Formularz i próba"[^>]*>(.*?)</section>', html_bez, re.S)
        self.assertIsNotNone(m_form1)
        self.assertIn("RODO", m_form1.group(1))
        self.assertNotIn("Potwierdzone", m_form1.group(1))

        # 2. Wysłana z polem kategoria=zgoda w formularz.json -> RODO: Potwierdzone
        o_z = self._wstaw_oferte(625, 808)
        doprowadz(s, st.CV_GOTOWE, o_z)
        zid2 = wy.zlec(625, 808, "wyslij", "workday", "wlasciciel:strona", "wyślij", o_z)
        wy.przyjmij(zid2, "mac")
        wy.zakoncz(zid2, st.WYSLANA, "ok", {"pola": [{"etykieta": "Zgoda", "wartosc": "tak"}]}, "agent:mac")
        kat2 = pomoc_panel._teczka(self.kon, o_z, warszawa())
        (kat2 / "formularz.json").write_text(
            json.dumps({"system": "Workday", "pola": [{"etykieta": "Zgoda RODO", "typ": "tak/nie", "kategoria": "zgoda"}]}),
            encoding="utf-8",
        )
        html_z = self.html("oferta/625/808")
        m_form2 = re.search(r'<section[^>]*aria-label="Formularz i próba"[^>]*>(.*?)</section>', html_z, re.S)
        self.assertIsNotNone(m_form2)
        self.assertIn("RODO", m_form2.group(1))
        self.assertIn("Potwierdzone", m_form2.group(1))

    def test_odswiezanie_paska_krokow_aktualizuje_rowniez_plakietke_podsumowania(self):
        from test_postep_pisania import KLUCZE, wpisz

        from automat import blokada, straznik_krokow

        o = self._wstaw_oferte(625, 809)
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        doprowadz(s, st.CV_W_TOKU, o)
        wpisz(s, 625, 809, st.teraz(), KLUCZE.index("research") + 1)
        self.addCleanup(blokada.zajmij(self.kat / "potok.lock").close)
        ident = straznik_krokow.rozpocznij(s, 625, 809, "cv", st.teraz())

        html = self.html("oferta/625/809")
        # Element odświeżany przez `oferta-kroki` obejmuje zarówno nagłówek z plakietką jak i listę <ol>
        m_wrap = re.search(
            r'<div\b[^>]*data-stan-oferty="625/809"[^>]*data-stan-rodzaj="oferta-kroki"[^>]*>(.*?)</div>\s*</section>',
            html,
            re.S,
        )
        self.assertIsNotNone(m_wrap, "kontener data-stan-rodzaj='oferta-kroki' powinien obejmować nagłówek i pasek etapów")
        self.assertIn("Postęp przygotowania", m_wrap.group(1))
        self.assertIn('aria-label="Kroki"', m_wrap.group(1))
        self.assertIn("3 / 6 · W trakcie", m_wrap.group(1))

        # Po przejściu do CV_GOTOWE fragment postępu zwraca zaktualizowaną plakietkę „5 / 6 · Gotowe”
        straznik_krokow.zakoncz(s, ident)
        s.przejdz(625, 809, st.CV_GOTOWE, "automat", "teczka: ok", o)
        kod, _, dane = self.get("fragment/postep/625/809")
        self.assertEqual(kod, 200)
        frag = json.loads(dane.decode("utf-8"))
        kroki_html = frag["stan"]["oferta-kroki"]
        self.assertIn("5 / 6 · Gotowe", kroki_html)
        self.assertIn('<ol class="stepper-list cv-steps" aria-label="Kroki">', kroki_html)

    def test_zakonczona_oferta_z_pdf_ma_tylko_jeden_przycisk_pobierz_pdf(self):
        o = self._wstaw_oferte(625, 810)
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        doprowadz(s, st.WYSLANA, o)
        kat = pomoc_panel._teczka(self.kon, o, warszawa())
        (kat / "cv-dopasowane.md").write_text("# CV", encoding="utf-8")
        (kat / "CV-Anna.pdf").write_bytes(b"%PDF-1.4\n")
        (kat / "do-wysylki.json").write_text(json.dumps({"cv": "CV-Anna.pdf"}), encoding="utf-8")

        html = self.html("oferta/625/810")
        self.assertEqual(html.count("Pobierz PDF"), 1, "przycisk Pobierz PDF nie powinien się dublować")
        self.assertRegex(html, r'<a\b[^>]*\bdownload\b[^>]*>.*?Pobierz PDF</a>')

    def test_style_teczki_sa_w_osobnym_arkuszu_oferta_css_bez_sieci_i_tylko_z_tokenem(self):
        self._wstaw_oferte(625, 811)
        html = self.html("oferta/625/811")
        self.assertIn('<link rel="stylesheet" href="oferta.css">', html)

        kod, typ, dane = self.get("oferta.css")
        self.assertEqual(kod, 200)
        self.assertEqual(typ, "text/css; charset=utf-8")
        css = dane.decode("utf-8")
        self.assertNotIn("@import", css.lower())
        self.assertNotIn("http://", css.lower())
        self.assertNotIn("https://", css.lower())
        for selektor in (".offer-subbar", ".offer-header-card", ".checks-meter"):
            self.assertIn(selektor, css)

        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/zly-token/oferta.css")
        self.assertEqual(c.getresponse().status, 404)
        c.close()

        wyglad = (pomoc.KORZEN / "automat" / "wyglad.css").read_text(encoding="utf-8")
        self.assertNotIn(".offer-subbar", wyglad)
        self.assertNotIn(".offer-header-card", wyglad)


if __name__ == "__main__":
    unittest.main()
