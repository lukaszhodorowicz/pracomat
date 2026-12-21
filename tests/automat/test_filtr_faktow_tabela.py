"""Testy cv-match-215: parser tabeli i układu mieszanego filtra faktów, podwójne werdykty, ponowienie i migracja."""

from __future__ import annotations

import datetime
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import atrapa_bramy as ab
import pomoc  # noqa: F401 — ścieżka repozytorium
from pomoc_serwer import AtrapaMagazynu

from automat import (
    filtry_ustawienia as fu,
    kroki_bramki as kb,
    oferta_ekran,
    oferta_rozstrzygniecia as oroz,
    rozstrzygniecia as roz,
    rozstrzygniecia_kroki as rk,
    rozstrzygniecia_migracja as rm,
    stan as st,
    strona,
    teczka,
    weryfikacja as wr,
    weryfikacja_uwagi as wu,
)
from automat.strona_widok import Widok

DZIS = datetime.date(2026, 12, 15)
TEKST_NIEPODZIELONE = "Kontrola faktów zgłosiła uwagi, których automat nie umiał rozdzielić"

RAPORT_LISTA = """## TWIERDZENIA (CV):
1. „Zbudowałem panel raportowy dla trzech oddziałów” → POTWIERDZONE (analityka.md:10)
2. „Prowadziłem wdrożenie w ośmiu spółkach” → PRZEKŁAMANE w liczbie spółek. Baza podaje trzy spółki (`doswiadczenie.md:14`).
   - Propozycja: „Prowadziłem wdrożenie w trzech spółkach”

## TWIERDZENIA (LIST):
1. „Zarządzałem zespołem dwudziestu analityków” → BRAK POKRYCIA — brak wpisu o wielkości zespołu. Wpisać „Współpracowałem z zespołem analityków”.

## TWIERDZENIA (`jak-aplikowac.md`):
1. „Po zakończeniu wdrożenia przeszkoliłem cały dział sprzedaży” → **POTWIERDZONE** dla szkolenia działu. **BRAK POKRYCIA** dla kolejności zdarzeń względem wdrożenia. Usunąć powiązanie czasowe.

WERDYKT: POPRAW
"""

RAPORT_TABELA = """## TWIERDZENIA (CV)

| Cytat z CV | Werdykt i dowód |
|---|---|
| „Jan Kowalski”, „jan@example.com” | **POTWIERDZONE.** Dane kontaktowe zgodne z bazą. |
| „Konsultant ds. wdrożeń \\| Firma Alfa” oraz „2025” | **PRZEKŁAMANE** w roku rozpoczęcia. Baza podaje rok **2024**. Wpisać „Konsultant ds. wdrożeń — Firma Alfa (2024)”. `doswiadczenie.md:12` |
| „Skonfigurowałem tabele rozliczeń i raporty”; „Przygotowałem widoki tygodniowe dla działu kadr” | **PRZEKŁAMANE** w liczbie tabel. Baza podaje **jedną tabelę** rozliczeń. W obu miejscach wpisać „skonfigurowałem tabelę rozliczeń i raporty”. `procesy.md:44`, `analityka.md` |
| „Po akceptacji makiety wdrożyłem pełny moduł” | **BRAK POKRYCIA** dla kolejności między akceptacją makiety a wdrożeniem. Obie czynności są w bazie osobno. Usunąć „Po akceptacji makiety”. Zapytanie A poniżej. |
| „Wysyłałem notatki ze spotkań”; „Po każdej sesji wysyłałem podsumowanie z listą zadań i terminami” | **POTWIERDZONE** dla wysyłania podsumowań po sesjach. **BRAK POKRYCIA** dla słowa „każdej”. Baza opisuje praktykę bez potwierdzenia po każdej sesji. Wpisać „Po sesjach wysyłałem podsumowania z listą zadań i terminami”. `szkolenia.md:31`, zapytanie B poniżej. |
| „Zebrałem zrzuty ekranu i przekazałem je zespołowi produktu” | **POTWIERDZONE** dla zebrania zrzutów ekranu. **BRAK POKRYCIA** dla przekazania materiałów zespołowi produktu. Wpisać „Zebrałem zrzuty ekranu i opisałem przebieg błędu do dalszej analizy”. `technologie.md` |

## ZAPYTANIA WYKONANE

- **A — kolejność zdarzeń.** Brak potwierdzenia kolejności.

WERDYKT: POPRAW
"""

RAPORT_MIESZANY = """## TWIERDZENIA (CV)

| Cytat z CV | Werdykt i dowód |
|---|---|
| „Prowadziłem cztery warsztaty dla zespołu wdrożeniowego” | **POTWIERDZONE.** `szkolenia.md:8` |
| „Zautomatyzowałem cztery niezależne rejestry magazynowe z pełnym audytem i powiadomieniami dla kierowników każdego oddziału regionalnego w kraju” | **PRZEKŁAMANE** w liczbie rejestrów. Baza podaje dwa rejestry. Wpisać „Zautomatyzowałem dwa niezależne rejestry magazynowe z pełnym audytem, raportowaniem tygodniowym i powiadomieniami dla kierowników oddziałów regionalnych w całym kraju”. `automatyzacje.md:19` |
| „Zbudowałem integrację API”; „Przeszkoliłem 40 osób w dwóch turach” | **POTWIERDZONE** dla integracji API. **PRZEKŁAMANE** w liczbie uczestników. **BRAK POKRYCIA** dla dwóch tur. Wpisać „Przeszkoliłem 15 osób z obsługi integracji”. `szkolenia.md:22–24` |

## TWIERDZENIA (LIST)

1. „Przygotowałem dwa warianty i wdrożyłem wybrany wariant u klienta” → **POTWIERDZONE** dla dwóch wariantów. **BRAK POKRYCIA** dla „wybrany wariant”. Wpisać „Przygotowałem dwa warianty oraz przeprowadziłem konfigurację u klienta”. `procesy.md:51`
2. „Wspierałem klientów z branży logistycznej” → **POTWIERDZONE.**

## TWIERDZENIA (`jak-aplikowac.md`)

1. „Zrealizowałem audyt trzech systemów przed uruchomieniem produkcji” → **BRAK POKRYCIA** dla kolejności „przed uruchomieniem produkcji”. Usunąć „przed uruchomieniem produkcji”.

WERDYKT: POPRAW
"""


def _tekst_widoczny(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html)


class TestParserTabeliIMieszany(unittest.TestCase):
    def test_trzy_uklady_lista_tabela_mieszany(self):
        # 1) Lista
        lista = wu.parsuj_filtr_faktow(RAPORT_LISTA)
        self.assertEqual(len(lista), 3)
        self.assertEqual([r["dokument"] for r in lista], ["CV", "list", "odpowiedzi"])
        self.assertEqual([r["plik"] for r in lista], ["cv-dopasowane.md", "list-motywacyjny.md", "jak-aplikowac.md"])
        self.assertEqual(lista[0]["propozycja"], "Prowadziłem wdrożenie w trzech spółkach")
        self.assertEqual(lista[0]["z_czym_sie_kloci"]["linia_bazy"], 14)
        self.assertEqual(lista[1]["propozycja"], "Współpracowałem z zespołem analityków")
        self.assertNotIn("POTWIERDZONE", lista[2]["z_czym_sie_kloci"]["cytat_bazy"].upper())
        self.assertIn("BRAK POKRYCIA", lista[2]["z_czym_sie_kloci"]["cytat_bazy"])

        # 2) Tabela (w tym komórka z \|, dwa cytaty „w obu miejscach” i dwa werdykty w wierszu)
        tabela = wu.parsuj_filtr_faktow(RAPORT_TABELA)
        self.assertEqual(len(tabela), 6)
        self.assertTrue(all(r["dokument"] == "CV" for r in tabela))

        # Komórka z \| nie podzieliła kolumny
        r_pipe = tabela[0]
        self.assertIn("Firma Alfa", r_pipe["sporna_rzecz"])
        self.assertEqual(r_pipe["z_czym_sie_kloci"]["plik_bazy"], "doswiadczenie.md")
        self.assertEqual(r_pipe["z_czym_sie_kloci"]["linia_bazy"], 12)
        self.assertEqual(r_pipe["propozycja"], "Konsultant ds. wdrożeń — Firma Alfa (2024)")

        # W obu miejscach wpisać „...”: oba miejsca są osobnymi pozycjami; pierwsze dostaje poprawne pełne zdanie,
        # drugie nie dostaje błędnego przycisku „Zmień na”
        r_tabele_1, r_tabele_2 = tabela[1], tabela[2]
        self.assertEqual(r_tabele_1["sporna_rzecz"], "Skonfigurowałem tabele rozliczeń i raporty")
        self.assertEqual(r_tabele_1["propozycja"], "Skonfigurowałem tabelę rozliczeń i raporty")
        self.assertEqual(r_tabele_1["z_czym_sie_kloci"]["plik_bazy"], "procesy.md")
        self.assertEqual(r_tabele_1["z_czym_sie_kloci"]["linia_bazy"], 44)
        self.assertEqual(r_tabele_2["sporna_rzecz"], "Przygotowałem widoki tygodniowe dla działu kadr")
        self.assertEqual(r_tabele_2["propozycja"], "")
        self.assertFalse(any(o["dzialanie"] == "zmien" for o in r_tabele_2["odpowiedzi"]))

        # Brak dosłownej propozycji przy „Usunąć …”
        r_kolejnosc = tabela[3]
        self.assertEqual(r_kolejnosc["propozycja"], "")
        self.assertIn("BRAK POKRYCIA", r_kolejnosc["z_czym_sie_kloci"]["cytat_bazy"])

        # Podwójny werdykt + dwa cytaty w kolumnie 1: wybiera cytat z błędem i ucina część POTWIERDZONE
        r_dwa = tabela[4]
        self.assertIn("każdej sesji", r_dwa["sporna_rzecz"])
        self.assertNotIn("POTWIERDZONE", r_dwa["z_czym_sie_kloci"]["cytat_bazy"].upper())
        self.assertNotIn("POTWIERDZONE", r_dwa["z_czym_sie_kloci"]["uwaga_filtra"].upper())
        self.assertEqual(r_dwa["propozycja"], "Po sesjach wysyłałem podsumowania z listą zadań i terminami")
        self.assertEqual(r_dwa["z_czym_sie_kloci"]["plik_bazy"], "szkolenia.md")
        self.assertEqual(r_dwa["z_czym_sie_kloci"]["linia_bazy"], 31)

        # Sam plik bazy bez numeru linii
        r_bez_linii = tabela[5]
        self.assertEqual(r_bez_linii["z_czym_sie_kloci"]["plik_bazy"], "technologie.md")
        self.assertIsNone(r_bez_linii["z_czym_sie_kloci"]["linia_bazy"])

        # 3) Układ mieszany (tabela dla CV, lista dla listu i jak-aplikowac.md)
        mieszany = wu.parsuj_filtr_faktow(RAPORT_MIESZANY)
        self.assertEqual(len(mieszany), 4)
        self.assertEqual([r["dokument"] for r in mieszany], ["CV", "CV", "list", "odpowiedzi"])
        self.assertEqual(
            [r["plik"] for r in mieszany],
            ["cv-dopasowane.md", "cv-dopasowane.md", "list-motywacyjny.md", "jak-aplikowac.md"],
        )
        # Wiersz z POTWIERDZONE + PRZEKŁAMANE + BRAK POKRYCIA -> 1 pozycja bez części POTWIERDZONE
        self.assertIn("40 osób", mieszany[1]["sporna_rzecz"])
        self.assertNotIn("POTWIERDZONE", mieszany[1]["z_czym_sie_kloci"]["cytat_bazy"].upper())
        self.assertIn("PRZEKŁAMANE", mieszany[1]["z_czym_sie_kloci"]["cytat_bazy"])
        self.assertIn("BRAK POKRYCIA", mieszany[1]["z_czym_sie_kloci"]["cytat_bazy"])

    def test_wiersz_z_odwrocona_kolejnoscia_dwoch_werdyktow(self):
        raport = (
            "## TWIERDZENIA (CV)\n\n"
            "| Cytat z CV | Werdykt i dowód |\n"
            "|---|---|\n"
            "| „Prowadziłem pięć szkoleń dla zespołu” | **BRAK POKRYCIA** dla liczby pięć. **POTWIERDZONE** dla prowadzenia szkoleń. `szkolenia.md:9` |\n"
            "WERDYKT: POPRAW\n"
        )
        (r,) = wu.parsuj_filtr_faktow(raport)
        self.assertNotIn("POTWIERDZONE", r["z_czym_sie_kloci"]["cytat_bazy"].upper())
        self.assertIn("BRAK POKRYCIA", r["z_czym_sie_kloci"]["cytat_bazy"])
        self.assertEqual(r["z_czym_sie_kloci"]["plik_bazy"], "szkolenia.md")
        self.assertEqual(r["z_czym_sie_kloci"]["linia_bazy"], 9)

    def test_zero_markdown_na_ekranie_i_brak_ucinania_w_srodku_slowa(self):
        lista = wu.parsuj_filtr_faktow(RAPORT_TABELA) + wu.parsuj_filtr_faktow(RAPORT_MIESZANY)
        html = oroz.karta_rozstrzygniec(None, 625, 14265, "zn", True, lista=lista)
        widoczny = _tekst_widoczny(html)
        for zakazany in ("**", "`", "|"):
            self.assertNotIn(zakazany, widoczny, f"Znak Markdown {zakazany!r} widoczny na ekranie")
        self.assertNotIn("POTWIERDZONE", widoczny.upper())

        # Długa propozycja (> 140 znaków) w RAPORT_MIESZANY[0] nie może uciąć słowa w połowie
        dluga = wu.parsuj_filtr_faktow(RAPORT_MIESZANY)[0]
        odp_zmien = next(o for o in dluga["odpowiedzi"] if o["dzialanie"] == "zmien")
        etykieta = odp_zmien["etykieta"].removeprefix("Zmień na: ")
        self.assertTrue(etykieta.endswith("…"))
        self.assertLessEqual(len(etykieta), 140)
        bez_kropek = etykieta[:-1]
        self.assertTrue(
            dluga["propozycja"] == bez_kropek or dluga["propozycja"][len(bez_kropek) : len(bez_kropek) + 1] in ("", " ", ",", ".", ";"),
            f"Ucięto w środku słowa: {etykieta!r}",
        )


class TestPonowienieNiepodzielonejOdpowiedzi(unittest.TestCase):
    def _kontekst(self, odpowiedzi: list[str]):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        dane = tmp / "dane"
        shutil.copytree(pomoc.KORZEN / "dane" / "przyklad", dane)
        kat = tmp / "teczka"
        kat.mkdir()
        teczka.zapisz(kat, "cv-dopasowane.md", "# CV\n\nProwadziłem zespół dziesięciu osób.\n")
        teczka.zapisz(kat, "oferta.md", "# Oferta\n\nAnalityk\n")
        kon = pomoc.kon(2)
        kon.dane["sciezki"]["dane"] = str(dane)
        idx = {"n": 0}

        def odp(krok, kw):
            i = min(idx["n"], len(odpowiedzi) - 1)
            idx["n"] += 1
            return odpowiedzi[i]

        brama = ab.AtrapaBramy({"filtr-cv-filtr-faktow": odp})
        narz = ab.AtrapaNarzedzi()
        k = kb.Kontekst(kon, AtrapaMagazynu(), narz, kat, teczka.Pytania(kat), {"tab": 625, "id": 99, "firma": "Alfa", "tytul": "Analityk"}, brama=brama)
        return k, brama, dane

    def test_jedno_ponowienie_ratuje_niepodzielona_odpowiedz(self):
        nieparsowalne = "Znalazłem nieścisłość dotyczącą wielkości zespołu w CV.\nWERDYKT: POPRAW\n"
        naprawione = (
            "TWIERDZENIA (CV):\n"
            "1. „Prowadziłem zespół dziesięciu osób.” → PRZEKŁAMANE — baza podaje współpracę z trzema osobami (`doswiadczenie.md:5`).\n"
            "   - Propozycja: „Współpracowałem z trzema osobami.”\n"
            "WERDYKT: POPRAW\n"
        )
        k, brama, dane = self._kontekst([nieparsowalne, naprawione])
        wyniki = wr.runda(k, 1, [fu.FAKTY], [])
        self.assertEqual(brama.wywolania.count("filtr-cv-filtr-faktow"), 2)
        self.assertEqual(wyniki[fu.FAKTY][0], "POPRAW")
        nowe, _, _ = wu.zbierz_rozstrzygniecia(wyniki, dane, [], fakty_nazwa=fu.FAKTY, sedno_fn=wr.sedno_uwag)
        self.assertEqual(len(nowe), 1)
        self.assertEqual(nowe[0]["rodzaj"], "fakt")
        self.assertEqual(nowe[0]["sporna_rzecz"], "Prowadziłem zespół dziesięciu osób.")

    def test_nieudane_ponowienie_daje_ogolna_uwage_z_linkiem_do_protokolu(self):
        nieparsowalne = "Dokument zawiera rozbieżności z bazą faktów bez wskazania cytatów.\nWERDYKT: POPRAW\n"
        k, brama, dane = self._kontekst([nieparsowalne, nieparsowalne, nieparsowalne])
        wyniki = wr.runda(k, 1, [fu.FAKTY], [])
        # Dokładnie jedno ponowienie (pierwsze wywołanie + 1 ponowienie = 2)
        self.assertEqual(brama.wywolania.count("filtr-cv-filtr-faktow"), 2)
        nowe, _, _ = wu.zbierz_rozstrzygniecia(wyniki, dane, [], fakty_nazwa=fu.FAKTY, sedno_fn=wr.sedno_uwag)
        self.assertEqual(len(nowe), 1)
        r = nowe[0]
        self.assertEqual(r["rodzaj"], "ponowna_kontrola")
        self.assertEqual(r["sporna_rzecz"], TEKST_NIEPODZIELONE)

        html = oroz.karta_rozstrzygniec(None, 625, 99, "zn", True, lista=nowe)
        self.assertIn(TEKST_NIEPODZIELONE, html)
        self.assertIn('href="teczka/625/99/weryfikacja.md"', html)

    def test_parsowalna_odpowiedz_nie_wywoluje_ponowienia(self):
        k, brama, _ = self._kontekst([RAPORT_TABELA])
        wr.runda(k, 1, [fu.FAKTY], [])
        self.assertEqual(brama.wywolania.count("filtr-cv-filtr-faktow"), 1)


class TestMigracjaOtwartejOgolnejUwagi(unittest.TestCase):
    def _zbuduj_teczke_ze_stara_uwaga(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        dane = tmp / "dane"
        shutil.copytree(pomoc.KORZEN / "dane" / "przyklad", dane)
        wyniki = tmp / "wyniki"
        wyniki.mkdir()
        oferta = {"tab": 625, "id": 14265, "firma": "Alfa Systems", "tytul": "Konsultant", "url": "https://example.com/1"}
        kat = teczka.zaloz(wyniki, oferta, "2026-12-15T10:00:00+00:00", DZIS)
        teczka.zapisz(kat, "_filtry/r3-cv-filtr-faktow.md", RAPORT_MIESZANY)
        teczka.zapisz(kat, "weryfikacja.md", "# Weryfikacja\n\n- **Całość: DO POPRAWY (spór: cv-filtr-faktow)**\n")
        teczka.zapisz(kat, "oferta.md", "# Konsultant\n\nAlfa Systems\n")

        odpowiedziana = roz.utworz(
            id="weryfikacja-1", krok="weryfikacja", zrodlo="cv-filtr-faktow", rodzaj="fakt", dokument="CV",
            sporna_rzecz="Wcześniej rozstrzygnięte zdanie",
            z_czym_sie_kloci={"cytat_bazy": "opis"}, odpowiedzi=roz.odpowiedzi_dla_faktu(),
        )
        odpowiedziana["odpowiedz"] = "zostaw"
        odpowiedziana["kto"] = "tester"
        odpowiedziana["kiedy"] = "2026-12-15T09:00:00+00:00"

        otwarta_stara = rk.rozstrzygniecie_ponownej_kontroli(
            fu.FAKTY,
            "| „Prowadziłem cztery warsztaty” | **POTWIERDZONE.** `szkolenia.md:8` | | „Zautomatyzowałem cztery nie",
            2,
        )
        roz.zapisz(kat, [odpowiedziana, otwarta_stara])

        kon = pomoc.kon(2)
        kon.dane["sciezki"]["wyniki"] = str(wyniki)
        kon.dane["sciezki"]["dane"] = str(dane)
        kon.dane["sciezki"]["stan_db"] = str(tmp / "stan.db")
        s = st.Stan(kon["sciezki.stan_db"], 2)
        self.addCleanup(s.zamknij)
        s.przejdz(625, 14265, st.DECYZJA, "automat", "czeka na decyzję: 1 (weryfikacja)", oferta)
        return kon, s, kat, dane

    def test_otwarcie_oferty_w_decyzja_przelicza_otwarta_ogolna_uwage_bez_ruszania_odpowiedzianych(self):
        kon, s, kat, _ = self._zbuduj_teczke_ze_stara_uwaga()
        w = Widok(kon, s, strona.znacznik("tajny-token-0123456789"), aktywna=True)
        html = oferta_ekran.strona_oferta(w, 625, 14265)
        self.assertIsNotNone(html)
        self.assertNotIn("POTWIERDZONE", html)
        self.assertNotIn("| „Prowadziłem", html)
        self.assertNotIn("cztery nie”", html)
        self.assertIn("Czeka na Twoją decyzję: 4", html)

        # W pliku: odpowiedziana nietknięta, stara ogólna zastąpiona 4 pozycjami
        zapisane = roz.wczytaj(kat)
        self.assertEqual(len(zapisane), 5)
        self.assertEqual(zapisane[0]["id"], "weryfikacja-1")
        self.assertEqual(zapisane[0]["odpowiedz"], "zostaw")
        otw = roz.otwarte(zapisane, "weryfikacja")
        self.assertEqual(len(otw), 4)
        self.assertTrue(all(r["rodzaj"] == "fakt" for r in otw))

        # Ponowne otwarcie nie dubluje pozycji
        oferta_ekran.strona_oferta(w, 625, 14265)
        self.assertEqual(len(roz.wczytaj(kat)), 5)

    def test_przenies_teczke_na_sucho_nie_nadpisuje_pliku_ale_zwraca_przeliczone(self):
        kon, s, kat, dane = self._zbuduj_teczke_ze_stara_uwaga()
        przed = (kat / roz.PLIK).read_text(encoding="utf-8")
        przeliczone = rm.przenies_teczke(kat, stan_oferty=st.DECYZJA, dane=dane, zapisz=False)
        self.assertEqual(len(roz.otwarte(przeliczone, "weryfikacja")), 4)
        self.assertEqual((kat / roz.PLIK).read_text(encoding="utf-8"), przed)

        w = Widok(kon, s, strona.znacznik("tajny-token-0123456789"), aktywna=False)
        html = oferta_ekran.strona_oferta(w, 625, 14265)
        self.assertIn("Czeka na Twoją decyzję: 4", html)
        self.assertNotIn("POTWIERDZONE", html)
        self.assertEqual((kat / roz.PLIK).read_text(encoding="utf-8"), przed)


class TestKontraktPoleceniaFiltra(unittest.TestCase):
    def test_polecenie_filtra_ma_jeden_uklad_zgodny_z_parserem(self):
        tresc = (pomoc.KORZEN / "automat" / "agenci" / "cv-filtr-faktow.md").read_text(encoding="utf-8")
        self.assertIn("TWIERDZENIA (CV):", tresc)
        self.assertIn("TWIERDZENIA (LIST):", tresc)
        self.assertIn("TWIERDZENIA (jak-aplikowac.md):", tresc)
        self.assertIn("tabel", tresc.lower())
        bloki = re.findall(r"```[^\n]*\n(.*?)```", tresc, re.S)
        kontrakt = next((b for b in bloki if "TWIERDZENIA (CV):" in b), "")
        self.assertTrue(kontrakt, "Brak bloku kontraktu w cv-filtr-faktow.md")
        pozycje = wu.parsuj_filtr_faktow(kontrakt)
        self.assertGreaterEqual(len(pozycje), 2)
        self.assertTrue(all(p["propozycja"] for p in pozycje))


if __name__ == "__main__":
    unittest.main()
