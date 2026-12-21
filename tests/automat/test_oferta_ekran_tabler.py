"""Testy nowego ekranu oferty `/oferta/<tab>/<wiersz>` (Tabler, makieta Oferta.dc.html, E05):
nagłówek z kanałem i plakietką stanu, 6-krokowy pasek potoku, zakładki dokumentów z teczki ze stanami pustymi,
karta „Kontrola przed wysłaniem” z wynikami 5 filtrów, karta akcji z ikonami bez `<select>`,
widok przed pisaniem CV z oceną i kryteriami ✓/✗/?, „Zapytaj agenta” i odświeżanie postępu bez przeładowania.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

import pomoc
import pomoc_oferty
import pomoc_panel
from pomoc_serwer import AtrapaMagazynu
from pomoc_wysylka import gotowa_wysylka
from test_panel_oferty_dzis import warszawa
from test_panel_strony import Podstawa, doprowadz
from test_postep_pisania import KLUCZE, wpisz

from automat import blokada, oferta_ekran, straznik_krokow, strona, strona_teczki
from automat import serwer_strony as sv
from automat import stan as st
from automat.magazyn_sqlite import MagazynSqlite
from automat.stan_wysylki import Wysylki
from automat.strona_widok import Widok

AKCJA = re.compile(r'name="akcja" value="(\w+)"')


def _weryfikacja_md(wiersze: dict[str, list[str]], werdykt: str = "OK") -> str:
    rundy = max(len(v) for v in wiersze.values())
    glowa = "| Filtr | " + " | ".join(f"R{i}" for i in range(1, rundy + 1)) + " |"
    linie = [
        "# Weryfikacja — Firma, Stanowisko",
        "",
        "## Protokół",
        "",
        glowa,
        "|" + " --- |" * (rundy + 1),
    ]
    for nazwa, wyniki in wiersze.items():
        komorki = wyniki + ["—"] * (rundy - len(wyniki))
        linie.append(f"| `{nazwa}` | " + " | ".join(komorki) + " |")
    linie += ["", "## Werdykt", "", f"- **Całość: {werdykt}**"]
    return "\n".join(linie)


class BazaSerwera(Podstawa):
    def setUp(self):
        self.uruchom()
        self.kon.katalog = self.kat
        self.addCleanup(shutil.rmtree, self.kat, True)
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())

    def teczka_oferty(self, wiersz: int) -> Path:
        from automat import teczka

        kat = teczka.znajdz(self.kat / "wyniki", 625, wiersz)
        self.assertIsNotNone(kat, f"brak teczki dla 625/{wiersz}")
        return kat


class TestNaglowekIKroki(BazaSerwera):
    def test_naglowek_ma_zrodlo_date_kanal_tytul_firme_i_plakietke_stanu(self):
        kat = self.teczka_oferty(101)
        (kat / "do-wysylki.json").write_text(
            json.dumps(
                {
                    "kanal": "formularz pracuj.pl",
                    "kanal_url": "https://www.pracuj.pl/praca/firmaalfa-101",
                    "cv": "CV-Anna.pdf",
                    "list": "Cover-Letter-Anna.pdf",
                }
            ),
            encoding="utf-8",
        )
        html = self.html("oferta/625/101")
        self.assertIn("Wróć do ofert", html)
        self.assertIn("pracuj.pl", html)
        self.assertIn("Współpraca", html)
        self.assertIn("Analityk Biznesowy AI", html)
        self.assertIn("FIRMA ALFA", html)
        self.assertIn("CV gotowe do wysyłki", html)
        self.assertIn("static-badge green", html)
        self.assertNotIn("<select", html, "ekran oferty nie używa list rozwijanych <select>")

    def test_pasek_krokow_pokazuje_szesc_etapow_i_ich_stany(self):
        s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(s.zamknij)
        wpisz(s, 625, 105, st.teraz(), KLUCZE.index("research") + 1)

        for wiersz, oczekiwane_gotowe, wysylka_gotowa in (
            (101, 5, False),  # CV_GOTOWE: 5 gotowe, Wysyłka czeka
            (103, 6, True),  # WYSLANA: wszystkie 6 gotowe
        ):
            with self.subTest(wiersz=wiersz):
                html = self.html(f"oferta/625/{wiersz}")
                m = re.search(r'<ol\b[^>]*aria-label="Kroki"[^>]*>(.*?)</ol>', html, re.S)
                self.assertIsNotNone(m, "brak paska kroków <ol aria-label='Kroki'>")
                pozycje = re.findall(r"<li\b[^>]*>.*?</li>", m.group(1), re.S)
                self.assertEqual(len(pozycje), 6)
                for nazwa in ("Wybór oferty", "Zwiad formularza", "Ocena i firma", "CV i list", "Kontrola", "Wysyłka"):
                    self.assertIn(nazwa, m.group(1))
                gotowe = [p for p in pozycje if "✓" in p]
                self.assertEqual(len(gotowe), oczekiwane_gotowe, pozycje)
                self.assertEqual("✓" in pozycje[-1], wysylka_gotowa)

        self.addCleanup(blokada.zajmij(self.kat / "potok.lock").close)
        straznik_krokow.rozpocznij(s, 625, 105, "cv", st.teraz())
        # W toku: Wybór oferty, Zwiad formularza i Ocena i firma gotowe, CV i list trwa
        html_tok = self.html("oferta/625/105")
        m_tok = re.search(r'<ol\b[^>]*aria-label="Kroki"[^>]*>(.*?)</ol>', html_tok, re.S)
        self.assertIsNotNone(m_tok)
        poz_tok = re.findall(r"<li\b[^>]*>.*?</li>", m_tok.group(1), re.S)
        self.assertEqual(len(poz_tok), 6)
        self.assertIn("✓", poz_tok[0])
        self.assertIn("✓", poz_tok[1])
        self.assertIn("✓", poz_tok[2])
        self.assertIn("▶", poz_tok[3])
        self.assertNotIn("✓", poz_tok[5])

        # Klasy stanów kroków w HTML muszą mieć odpowiadające reguły w rama.css
        css = (Path(oferta_ekran.__file__).parent / "rama.css").read_text(encoding="utf-8")
        for klasa in ("is-gotowe", "is-trwa", "is-blad"):
            self.assertIn(f".cv-step.{klasa}", css)
            self.assertIn(f".cv-step.{klasa} .cv-step-dot", css)


class TestZakladkiDokumentow(BazaSerwera):
    def test_zakladki_pokazuja_prawdziwe_dokumenty_z_teczki_i_escapuja_html(self):
        kat = self.teczka_oferty(101)
        (kat / "cv-dopasowane.md").write_text(
            "# Anna Nowak\n\n## Podsumowanie\n\nEkspertka AI i automatyzacji <script>alert(1)</script>.\n",
            encoding="utf-8",
        )
        (kat / "list-motywacyjny.md").write_text(
            "# List motywacyjny\n\nPiszę w odpowiedzi na ogłoszenie FIRMA ALFA.\n",
            encoding="utf-8",
        )
        (kat / "odpowiedzi-formularza-firmaalfa.md").write_text(
            "# Odpowiedzi do formularza\n\n- Stawka: 18 000 zł netto B2B.\n",
            encoding="utf-8",
        )
        (kat / "research-firmy.md").write_text(
            "# FIRMA ALFA\n\nFirma turystyczna rozwijająca sprzedaż online.\n",
            encoding="utf-8",
        )

        html = self.html("oferta/625/101")
        for etykieta in ("CV (PDF)", "List motywacyjny", "Odpowiedzi", "O firmie"):
            self.assertIn(etykieta, html)
        self.assertIn("Ekspertka AI i automatyzacji", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("Piszę w odpowiedzi na ogłoszenie FIRMA ALFA.", html)
        self.assertIn("Stawka: 18 000 zł netto B2B.", html)
        self.assertIn("Firma turystyczna rozwijająca sprzedaż online.", html)
        self.assertIn('href="teczka/625/101/CV-Anna.pdf"', html)
        self.assertIn('href="teczka/625/101/Cover-Letter-Anna.pdf"', html)

    def test_brak_plikow_w_teczce_daje_komunikat_pustego_stanu_w_zakladkach(self):
        kat = self.teczka_oferty(101)
        # Usuwamy list PDF i nie tworzymy odpowiedzi ani researchu
        (kat / "Cover-Letter-Anna.pdf").unlink()
        (kat / "do-wysylki.json").write_text(
            json.dumps({"cv": "CV-Anna.pdf", "list": None}), encoding="utf-8"
        )
        html = self.html("oferta/625/101")
        self.assertIn("Brak listu motywacyjnego", html)
        self.assertIn("Brak odpowiedzi do formularza", html)
        self.assertIn("Brak informacji o firmie", html)

        # Oferta bez teczki (ZATRZYMANA 625/104)
        bez = self.html("oferta/625/104")
        self.assertIn("Teczki jeszcze nie ma", bez)

    def test_parametr_zakladka_wybiera_aktywna_zakladke(self):
        html = self.html("oferta/625/101?zakladka=firma")
        self.assertRegex(html, r'<input[^>]*id="cv-tab-firma"[^>]*checked')


class TestKontrolaPrzedWyslaniem(BazaSerwera):
    def test_kontrola_pokazuje_wynik_kazdego_filtra_ok_albo_uwagi(self):
        kat = self.teczka_oferty(101)
        (kat / "weryfikacja.md").write_text(
            _weryfikacja_md(
                {
                    "cv-filtr-faktow": ["OK"],
                    "cv-filtr-deklaracji": ["OK"],
                    "cv-filtr-jezyka": ["POPRAW", "OK"],
                    "cv-filtr-jasnosci": ["POPRAW", "POPRAW"],
                    "cv-krytyk-dopasowania": ["OK"],
                },
                werdykt="DO POPRAWY (spór: cv-filtr-jasnosci)",
            ),
            encoding="utf-8",
        )
        html = self.html("oferta/625/101")
        self.assertIn("Kontrola przed wysłaniem", html)
        for nazwa in (
            "Prawdziwość faktów",
            "Zgodność języka",
            "Deklaracje i RODO",
            "Jasność i styl",
            "Dopasowanie do oferty",
        ):
            self.assertIn(nazwa, html)
        self.assertEqual(html.count('aria-label="w porządku"'), 4)
        self.assertEqual(html.count('aria-label="są uwagi"'), 1)

    def test_kontrola_nie_nadpisuje_wynikow_tabela_kosztu_filtrow(self):
        kat = self.teczka_oferty(101)
        protokol = _weryfikacja_md(
            {
                "cv-filtr-faktow": ["OK", "OK"],
                "cv-filtr-deklaracji": ["OK"],
                "cv-filtr-jezyka": ["POPRAW", "OK"],
                "cv-filtr-jasnosci": ["OK"],
                "cv-krytyk-dopasowania": ["OK"],
            },
            werdykt="OK",
        )
        koszt = "\n".join(
            [
                "",
                "## Koszt filtrów",
                "",
                "| Filtr | Runda | Model | USD | Wejście | Z pamięci | Zapis pamięci | Wyjście |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
                "| `cv-filtr-faktow` | 1 | claude-sonnet-4-6 | 0.0120 | 1200 | 0 | 0 | 300 |",
                "| `cv-filtr-deklaracji` | 1 | claude-sonnet-4-6 | 0.0080 | 800 | 0 | 0 | 150 |",
                "| `cv-filtr-jezyka` | 1 | claude-sonnet-4-6 | 0.0090 | 900 | 0 | 0 | 200 |",
                "| `cv-filtr-jasnosci` | 1 | claude-sonnet-4-6 | 0.0070 | 700 | 0 | 0 | 120 |",
                "| `cv-krytyk-dopasowania` | 1 | claude-sonnet-4-6 | 0.0110 | 1100 | 0 | 0 | 250 |",
            ]
        )
        (kat / "weryfikacja.md").write_text(protokol + koszt, encoding="utf-8")
        html = self.html("oferta/625/101")
        self.assertEqual(html.count('aria-label="w porządku"'), 5)
        self.assertEqual(html.count('aria-label="są uwagi"'), 0)
        self.assertIn("Każde zdanie ma pokrycie", html)
        self.assertIn("Poprawione po kontroli — w porządku", html)

    def test_brak_pliku_weryfikacji_daje_stan_pusty_kontroli(self):
        html = self.html("oferta/625/101")
        self.assertIn("Kontrola przed wysłaniem", html)
        self.assertIn("Kontrola jeszcze nie została przeprowadzona", html)


class TestAkcjePerStan(unittest.TestCase):
    """Dla stanów NOWA, CV_GOTOWE, WYSLANA, ZATRZYMANA (i pozostałych) ekran pokazuje te same akcje POST co dziś."""

    OFERTA = {
        "tab": 625,
        "id": 7,
        "firma": "Alfa",
        "tytul": "Specjalista AI",
        "url": "https://www.pracuj.pl/praca/7",
        "opis": "Praca zdalna przy wdrażaniu agentów AI i automatyzacji.",
    }

    def _swiat(self, stan: str | None, poziom: int = 2, z_panelu: bool = False, z_zadaniem: bool = False):
        kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, kat, True)
        kon = pomoc.kon(poziom)
        kon.dane["sciezki"]["wyniki"] = str(kat / "wyniki")
        kon.dane["wysylka"]["z_panelu"] = z_panelu
        kon.dane["magazyn"] = "sqlite"
        kon.dane["sqlite"] = {"plik": str(kat / "oferty.db"), "tabele": [624, 625]}
        mag = MagazynSqlite(kon)
        mag.wstaw(625, [{**self.OFERTA, "zrodlo": "czujka:pracuj", "pobrano": "2026-11-10T08:00:00Z"}], zachowaj_id=True)
        mag.zamknij()
        s = st.Stan(":memory:", poziom)
        self.addCleanup(s.zamknij)
        if stan == st.NOWA:
            s.zapisz_bieg(
                {
                    "data": "2026-11-10",
                    "poziom": poziom,
                    "kolejka": [{**self.OFERTA, "lokalizacja": "Zdalnie", "powod_odsiewu": "Pasuje"}],
                    "pominiete": [],
                    "do_potwierdzenia": [],
                    "masowi": [],
                    "liczby": {"kolejka": 1, "pominiete": 0},
                }
            )
        elif stan is not None:
            doprowadz(s, stan, self.OFERTA)
            if stan == st.ZATRZYMANA and z_zadaniem:
                wy = Wysylki(s)
                z = wy.zlec(625, 7, "proba", "ashby", "wlasciciel:strona", "test", self.OFERTA)
                wy.przyjmij(z, "mac")
                wy.zakoncz(z, st.ZATRZYMANA, "formularz wymagał zalogowania", {}, "agent:mac")
        w = Widok(kon, s, strona.znacznik(kon["strona.token"]))
        return kon, s, w

    def test_stany_nowa_cv_gotowe_wyslana_zatrzymana_maja_te_same_akcje_co_dzis(self):
        # NOWA z kolejki
        _, _, w_nowa = self._swiat(st.NOWA, poziom=2)
        h_nowa = oferta_ekran.strona_oferta(w_nowa, 625, 7)
        self.assertEqual(set(AKCJA.findall(h_nowa)), {"napisz", "odrzuc", "zapytaj"})
        self.assertNotIn("<select", h_nowa)

        # CV_GOTOWE poziom 2
        kon2, s2, w2 = self._swiat(st.CV_GOTOWE, poziom=2)
        kat2 = gotowa_wysylka(kon2, s2, self.OFERTA)
        oczek2 = {a for a, _ in strona_teczki.akcje_oferty(s2, self.OFERTA, 2, w2.milczenie, False, kat=kat2, kon=kon2)} | {"zapytaj"}
        h2 = oferta_ekran.strona_oferta(w2, 625, 7)
        self.assertEqual(set(AKCJA.findall(h2)), oczekiwane := oczek2)
        self.assertEqual(oczekiwane, {"wyslij", "proba", "reczna", "odrzuc", "zapytaj"})

        # CV_GOTOWE poziom 1 bez z_panelu vs z_panelu=True
        for z_panelu, oczekiwane_p1 in (
            (False, {"proba", "odrzuc", "zapytaj"}),
            (True, {"wyslij", "proba", "reczna", "odrzuc", "zapytaj"}),
        ):
            with self.subTest(poziom=1, z_panelu=z_panelu):
                kon1, s1, w1 = self._swiat(st.CV_GOTOWE, poziom=1, z_panelu=z_panelu)
                gotowa_wysylka(kon1, s1, self.OFERTA)
                h1 = oferta_ekran.strona_oferta(w1, 625, 7)
                self.assertEqual(set(AKCJA.findall(h1)), oczekiwane_p1)

        # WYSLANA (system niezaliczony -> zalicz; system zaliczony -> brak akcji, brak „Zapytaj agenta”)
        _, sw, ww = self._swiat(st.WYSLANA, poziom=2)
        hw = oferta_ekran.strona_oferta(ww, 625, 7)
        self.assertEqual(set(AKCJA.findall(hw)), {"zalicz"})
        Wysylki(sw).zalicz("ashby", "wlasciciel:strona")
        hw2 = oferta_ekran.strona_oferta(ww, 625, 7)
        self.assertEqual(set(AKCJA.findall(hw2)), set())

        # ZATRZYMANA bez zadania wysyłki -> odrzuc + zapytaj
        _, sz0, wz0 = self._swiat(st.ZATRZYMANA, poziom=2, z_zadaniem=False)
        hz0 = oferta_ekran.strona_oferta(wz0, 625, 7)
        self.assertEqual(set(AKCJA.findall(hz0)), {"odrzuc", "zapytaj"})

        # ZATRZYMANA z zadaniem wysyłki -> wyslij, proba, reczna, odrzuc, zapytaj
        konz1, sz1, wz1 = self._swiat(st.ZATRZYMANA, poziom=2, z_zadaniem=True)
        gotowa_wysylka(konz1, sz1, self.OFERTA)
        hz1 = oferta_ekran.strona_oferta(wz1, 625, 7)
        self.assertEqual(set(AKCJA.findall(hz1)), {"wyslij", "proba", "reczna", "odrzuc", "zapytaj"})

    def test_karta_akcji_ma_etykiety_ikony_i_message_question_przy_agencie(self):
        kon, s, w = self._swiat(st.CV_GOTOWE, poziom=2)
        pomoc_panel._teczka(kon, self.OFERTA, pomoc.DZIS)
        gotowa_wysylka(kon, s, self.OFERTA)
        html = oferta_ekran.strona_oferta(w, 625, 7)
        for napis in ("Wyślij zgłoszenie", "Popraw CV", "Próba wysyłki", "Pobierz PDF", "Zapytaj agenta", "Wyślę sam", "Odrzuć ofertę"):
            self.assertIn(napis, html)
        self.assertNotIn("Uzupełnij swoje dane", html)
        # Ikona iskierki (spark) przy „Zapytaj agenta” zgodnie z makietą
        self.assertIn("M12 3l1.9 5.1L19 10", html)
        # Powody odrzucenia jako przyciski/chipy, bez <select>
        self.assertNotIn("<select", html)
        for powod in strona.POWODY_ODRZUTU:
            self.assertIn(f'value="{powod}"', html)

    def test_na_sucho_wylacza_wszystkie_przyciski_submit_w_tym_chipy_odrzutu(self):
        kon, s, _ = self._swiat(st.CV_GOTOWE, poziom=2)
        w = Widok(kon, s, strona.znacznik(kon["strona.token"]), aktywna=False)
        html = oferta_ekran.strona_oferta(w, 625, 7)
        przyciski = re.findall(r'<button type="submit"[^>]*>', html)
        self.assertTrue(przyciski)
        for p in przyciski:
            self.assertIn('disabled title="podgląd bez zapisu (--na-sucho)"', p)

    def test_odrzucenie_kliknieciem_chipa_dziala_przez_post_klik(self):
        kon, s, w = self._swiat(st.CV_GOTOWE, poziom=2)
        html = oferta_ekran.strona_oferta(w, 625, 7)
        m = re.search(r'name="powod" value="([^"]+)"', html)
        self.assertIsNotNone(m)
        kod, _ = sv.obsluz_klik(
            kon,
            AtrapaMagazynu(),
            s,
            {
                "znacznik": w.zn,
                "akcja": "odrzuc",
                "tab": "625",
                "wiersz": "7",
                "powod": m.group(1),
            },
        )
        self.assertEqual(kod, 303)
        self.assertEqual(s.stan_wiersza(625, 7), st.ODRZUCONA)


class TestPrzedWyboramPisaniaCV(BazaSerwera):
    def test_przed_wyborem_cv_pokazuje_ocene_i_przycisk_napisz_bez_karty_oceny(self):
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": 950,
                    "tytul": "System Analyst – AI",
                    "firma": "Altavia Systems",
                    "zrodlo": "czujka:pracuj",
                    "pobrano": f"{warszawa().isoformat()}T08:30:00Z",
                    "url": "https://www.pracuj.pl/praca/950",
                    "lokalizacja": "Cała Polska",
                    "work_mode": "W pełni zdalna",
                    "salary": "B2B 110–130 zł/godz.",
                    "triaz": "KANDYDAT",
                    "ocena": "88% (mediana z 3, wstępna)",
                    "powod_odsiewu": "Rola polega na projektowaniu agentów AI i integracji MCP.",
                    "opis": "Projektowanie agentów AI w pełni zdalnie.",
                }
            ],
            zachowaj_id=True,
        )
        m.zamknij()

        html = self.html("oferta/625/950")
        self.assertIn("88%", html)
        self.assertIn("score-card", html)
        self.assertIn('id="wymogi-ogloszenia"', html)
        self.assertNotIn('aria-label="Ocena dopasowania"', html)
        self.assertNotIn('href="ustawienia/profil"', html)
        self.assertIn('name="akcja" value="napisz"', html)
        self.assertNotIn("<select", html)


if __name__ == "__main__":
    unittest.main()
