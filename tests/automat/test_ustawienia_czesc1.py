"""Testy nowego wyglądu Ustawień część 1 (E18-E21: profil, szukanie, ocena, samodzielność) na Tablerze 1.4.0.

Sprawdzają wymagania z zadania cv-match-22:
- każde pole z sekcji 4.1 (oraz nowe pola dodane po 10.11) ma kontrolkę i zapisuje się do tego samego klucza TOML co dziś,
- na zakładkach profil, szukanie, ocena, samodzielność nie ma `<select>`,
- zakładki jako grupa przycisków z ikonami, ikony w nagłówkach sekcji i przycisku Zapisz,
- brak mylącego napisu „Zmiany zapisują się same” (zapis odbywa się przez przycisk Zapisz),
- tryb pracy jako 3 kafelki wielokrotnego wyboru z mapowaniem do `preferencje.tryb_pracy`,
- stałe odpowiedzi tak/nie jako karty z grupą przycisków Tak / Nie / Nie wybrano (w jednym zapisie można wybrać „nie” przy braku wartości),
- listy jako chipy z × i „Dodaj”, stawka jako suwak, CV dziennie jako przyciski −/+, portale jako kafelki z przełącznikiem,
- pola spoza makiety w zwijanym bloku „Ustawienia dodatkowe” (otwieranym automatycznie przy błędzie).
"""

from __future__ import annotations

import re
import tomllib
import unittest
from unittest import mock

import pomoc_ustawienia as pu
from test_strona_ustawienia import Podstawa

from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat.ustawienia_typy import BladWartosci, parsuj

ZAKLADKI_CZESC_1 = ("profil", "szukanie", "ocena", "samodzielnosc")

# Pełny spis kluczy z sekcji 4.1 (plus pola dodane po 10.11) dla E18-E21: (zakładka, nazwa, plik, ścieżka TOML)
POLA_4_1 = (
    # E18: profil (kandydat.toml)
    ("profil", "imie", "kandydat.toml", ("imie",)),
    ("profil", "nazwisko", "kandydat.toml", ("nazwisko",)),
    ("profil", "email", "kandydat.toml", ("email",)),
    ("profil", "telefon", "kandydat.toml", ("telefon",)),
    ("profil", "linkedin", "kandydat.toml", ("linkedin",)),
    ("profil", "kraj", "kandydat.toml", ("kraj",)),
    ("profil", "stale_odpowiedzi.prawo_do_pracy", "kandydat.toml", ("stale_odpowiedzi", "prawo_do_pracy")),
    ("profil", "stale_odpowiedzi.sponsoring_wizy", "kandydat.toml", ("stale_odpowiedzi", "sponsoring_wizy")),
    ("profil", "stale_odpowiedzi.zrodlo_ogloszenia", "kandydat.toml", ("stale_odpowiedzi", "zrodlo_ogloszenia")),
    ("profil", "stale_odpowiedzi.pensja", "kandydat.toml", ("stale_odpowiedzi", "pensja")),
    ("profil", "preferencje.stanowiska", "kandydat.toml", ("preferencje", "stanowiska")),
    ("profil", "preferencje.tryb_pracy", "kandydat.toml", ("preferencje", "tryb_pracy")),
    ("profil", "preferencje.prog_stawki", "kandydat.toml", ("preferencje", "prog_stawki")),
    ("profil", "stopka.pl", "kandydat.toml", ("stopka", "pl")),
    ("profil", "stopka.en", "kandydat.toml", ("stopka", "en")),
    # E19: szukanie (czujka.toml)
    ("szukanie", "portale.pracuj.frazy", "czujka.toml", ("portale", "pracuj", "frazy")),
    ("szukanie", "agregatory.frazy", "czujka.toml", ("agregatory", "frazy")),
    ("szukanie", "portale.linkedin.wlaczony", "czujka.toml", ("portale", "linkedin", "wlaczony")),
    ("szukanie", "portale.pracuj.wlaczony", "czujka.toml", ("portale", "pracuj", "wlaczony")),
    ("szukanie", "portale.himalayas.wlaczony", "czujka.toml", ("portale", "himalayas", "wlaczony")),
    ("szukanie", "portale.jobicy.wlaczony", "czujka.toml", ("portale", "jobicy", "wlaczony")),
    ("szukanie", "portale.remoteok.wlaczony", "czujka.toml", ("portale", "remoteok", "wlaczony")),
    ("szukanie", "portale.nofluffjobs.wlaczony", "czujka.toml", ("portale", "nofluffjobs", "wlaczony")),
    ("szukanie", "portale.justjoin.wlaczony", "czujka.toml", ("portale", "justjoin", "wlaczony")),
    ("szukanie", "portale.rocketjobs.wlaczony", "czujka.toml", ("portale", "rocketjobs", "wlaczony")),
    ("szukanie", "portale.weworkremotely.wlaczony", "czujka.toml", ("portale", "weworkremotely", "wlaczony")),
    ("szukanie", "portale.workingnomads.wlaczony", "czujka.toml", ("portale", "workingnomads", "wlaczony")),
    ("szukanie", "portale.n8n_zlecenia.wlaczony", "czujka.toml", ("portale", "n8n_zlecenia", "wlaczony")),
    ("szukanie", "portale.euremotejobs.wlaczony", "czujka.toml", ("portale", "euremotejobs", "wlaczony")),
    ("szukanie", "portale.remoterocketship.wlaczony", "czujka.toml", ("portale", "remoterocketship", "wlaczony")),
    ("szukanie", "portale.pracuj.dni", "czujka.toml", ("portale", "pracuj", "dni")),
    ("szukanie", "portale.nofluffjobs.max_stron", "czujka.toml", ("portale", "nofluffjobs", "max_stron")),
    ("szukanie", "portale.justjoin.max_stron", "czujka.toml", ("portale", "justjoin", "max_stron")),
    ("szukanie", "portale.rocketjobs.max_stron", "czujka.toml", ("portale", "rocketjobs", "max_stron")),
    ("szukanie", "portale.remoterocketship.limit", "czujka.toml", ("portale", "remoterocketship", "limit")),
    ("szukanie", "agregatory.okno_h", "czujka.toml", ("agregatory", "okno_h")),
    ("szukanie", "portale.linkedin.wspolne.location", "czujka.toml", ("portale", "linkedin", "wspolne", "location")),
    ("szukanie", "portale.linkedin.wspolne.f_E", "czujka.toml", ("portale", "linkedin", "wspolne", "f_E")),
    ("szukanie", "portale.linkedin.tryb_listingu", "czujka.toml", ("portale", "linkedin", "tryb_listingu")),
    ("szukanie", "portale.linkedin.okno_zasiew_s", "czujka.toml", ("portale", "linkedin", "okno_zasiew_s")),
    ("szukanie", "portale.linkedin.okno_sufit_s", "czujka.toml", ("portale", "linkedin", "okno_sufit_s")),
    # E20: ocena (automat.toml + odsiew.toml)
    ("ocena", "okno_dni", "automat.toml", ("okno_dni",)),
    ("ocena", "progi_kolejki", "automat.toml", ("progi_kolejki",)),
    ("ocena", "prog_masowy", "automat.toml", ("prog_masowy",)),
    ("ocena", "potok.prog_oceny", "automat.toml", ("potok", "prog_oceny")),
    ("ocena", "dni_aktualizacji_cv", "automat.toml", ("dni_aktualizacji_cv",)),
    ("ocena", "przelom_dnia", "automat.toml", ("przelom_dnia",)),
    ("ocena", "powody_odrzutu", "automat.toml", ("powody_odrzutu",)),
    ("ocena", "narzedzia_bez_odrzutu", "odsiew.toml", ("narzedzia_bez_odrzutu",)),
    ("ocena", "progi.okno_nowych_h", "odsiew.toml", ("progi", "okno_nowych_h")),
    ("ocena", "limit_ponowien_triazu", "automat.toml", ("limit_ponowien_triazu",)),
    ("ocena", "progi.dni_wygaszenia", "odsiew.toml", ("progi", "dni_wygaszenia")),
    ("ocena", "progi.prog_opisu_znakow", "odsiew.toml", ("progi", "prog_opisu_znakow")),
    ("ocena", "model.limit_agentow_3b", "odsiew.toml", ("model", "limit_agentow_3b")),
    # E21: samodzielnosc (automat.toml)
    ("samodzielnosc", "poziom", "automat.toml", ("poziom",)),
    ("samodzielnosc", "wysylka.z_panelu", "automat.toml", ("wysylka", "z_panelu")),
    ("samodzielnosc", "limit_cv_dziennie", "automat.toml", ("limit_cv_dziennie",)),
    ("samodzielnosc", "auto_odrzut_powody", "automat.toml", ("auto_odrzut_powody",)),
    ("samodzielnosc", "potok.rundy_poprawek", "automat.toml", ("potok", "rundy_poprawek")),
    ("samodzielnosc", "potok.max_stron_cv", "automat.toml", ("potok", "max_stron_cv")),
)


def _wartosc_toml(plik, sciezka: tuple):
    dane = tomllib.loads(plik.read_text(encoding="utf-8"))
    return us.pobierz(dane, sciezka)


class TestBezSelectIWspolnyWyglad(Podstawa):
    def test_na_zakladkach_czesc_1_nie_ma_select(self):
        for adres in ZAKLADKI_CZESC_1:
            sciezka = f"ustawienia/{adres}"
            kod, html, _ = self.get(sciezka)
            self.assertEqual(kod, 200, sciezka)
            self.assertNotIn("<select", html.lower(), f"znaleziono <select> na {sciezka}")

    def test_plaskie_menu_grup_i_przycisk_zapisu_bez_js(self):
        for adres in ZAKLADKI_CZESC_1:
            kod, html, _ = self.get(f"ustawienia/{adres}")
            self.assertEqual(kod, 200, adres)
            nav = re.search(r'<nav\b[^>]*aria-label="Grupy ustawień"[^>]*>(.*?)</nav>', html, re.S)
            self.assertIsNotNone(nav, f"brak lewego menu grup na {adres}")
            linki = re.findall(r"<a\b[^>]*>.*?</a>", nav.group(1), re.S)
            self.assertEqual(len(linki), 7)
            for link in linki:
                self.assertIn("<svg", link, f"pozycja menu bez ikony: {link}")
            aktywne = [l for l in linki if 'aria-current="page"' in l]
            self.assertEqual(len(aktywne), 1, adres)
            self.assertIn("data-group-id=", aktywne[0])

            self.assertNotIn("Zmiany zapisują się same", html)
            przycisk = re.search(
                r'<button\b[^>]*class="[^"]*cv-btn-primary[^"]*"[^>]*name="zapisz"[^>]*>(.*?)</button>',
                html,
                re.S,
            )
            self.assertIsNotNone(przycisk, f"brak przycisku Zapisz na {adres}")
            self.assertNotIn("<svg", przycisk.group(1))
            self.assertNotIn("disabled", przycisk.group(0))
            self.assertIn("Zapisz", przycisk.group(1))

            h2 = re.search(r'<h2 class="section-h2"[^>]*>(.*?)</h2>', html, re.S)
            self.assertNotIn("<svg", h2[1])

            # Jedyny dozwolony skrypt to zewnętrzny panel.js (bez inline <script>)
            skrypty = re.findall(r"<script[^>]*>", html)
            if skrypty:
                self.assertEqual(skrypty, ['<script src="panel.js" defer>'], adres)
                self.assertNotIn("<script>", html, adres)


class TestPokrycieIZapisWszystkichPol41(Podstawa):
    def test_kazde_pole_z_sekcji_4_1_ma_kontrolke_i_zapisuje_do_tego_samego_klucza(self):
        # 1. Sprawdzenie obecności kontrolki dla każdego pola (w tym grup LinkedIna)
        for adres in ZAKLADKI_CZESC_1:
            pola = self.formularz(adres)
            for zak, nazwa, _, _ in POLA_4_1:
                if zak == adres:
                    self.assertIn(nazwa, pola, f"brak kontrolki {nazwa} na {adres}")
        pola_szuk = self.formularz("szukanie")
        self.assertIn("portale.linkedin.grupy.wdrozenia", pola_szuk)
        self.assertIn("portale.linkedin.grupy._nowa_nazwa", pola_szuk)
        self.assertIn("portale.linkedin.grupy._nowe_frazy", pola_szuk)

        # 2. Zapis zmienionej wartości dla każdego pola E18 (profil)
        p_prof = self.formularz("profil")
        zmiany_profil = {
            "imie": (["Jan"], "Jan"),
            "nazwisko": (["Kowalski"], "Kowalski"),
            "email": (["jan.kowalski@example.com"], "jan.kowalski@example.com"),
            "telefon": (["+48 600 111 222"], "+48 600 111 222"),
            "linkedin": (["https://www.linkedin.com/in/jankowalski"], "https://www.linkedin.com/in/jankowalski"),
            "kraj": (["Niemcy"], "Niemcy"),
            "stale_odpowiedzi.prawo_do_pracy": (["nie"], "nie"),
            "stale_odpowiedzi.sponsoring_wizy": (["tak"], "tak"),
            "stale_odpowiedzi.zrodlo_ogloszenia": (["LinkedIn"], "LinkedIn"),
            "stale_odpowiedzi.pensja": (["15 000 PLN"], "15 000 PLN"),
            "preferencje.stanowiska": (["AI Automation Specialist\nGrowth Lead"], ["AI Automation Specialist", "Growth Lead"]),
            "preferencje.tryb_pracy": (["", "zdalna", "hybrydowa"], ["zdalna", "hybrydowa"]),
            "preferencje.prog_stawki": (["15000"], 15000),
            "stopka.pl": (["<p>Jan</p>"], "<p>Jan</p>"),
            "stopka.en": (["<p>John</p>"], "<p>John</p>"),
        }
        for nazwa, (wyslij, _) in zmiany_profil.items():
            p_prof[nazwa] = wyslij
        kod, tresc, _ = self.post("ustawienia/profil", p_prof)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1:
            if zak == "profil":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_profil[nazwa][1], nazwa)

        # 3. Zapis zmienionej wartości dla każdego pola E19 (szukanie)
        p_szuk = self.formularz("szukanie")
        zmiany_szuk = {
            "portale.pracuj.frazy": (["automatyzacja AI\nszkolenia AI"], ["automatyzacja AI", "szkolenia AI"]),
            "agregatory.frazy": (["AI Engineer\nWorkflow Specialist"], ["AI Engineer", "Workflow Specialist"]),
            "portale.linkedin.wlaczony": (["0"], False),
            "portale.pracuj.wlaczony": (["0"], False),
            "portale.himalayas.wlaczony": (["0"], False),
            "portale.jobicy.wlaczony": (["0"], False),
            "portale.remoteok.wlaczony": (["0"], False),
            "portale.nofluffjobs.wlaczony": (["0"], False),
            "portale.justjoin.wlaczony": (["0"], False),
            "portale.rocketjobs.wlaczony": (["0"], False),
            "portale.weworkremotely.wlaczony": (["0"], False),
            "portale.workingnomads.wlaczony": (["0"], False),
            "portale.n8n_zlecenia.wlaczony": (["0"], False),
            "portale.euremotejobs.wlaczony": (["0"], False),
            "portale.remoterocketship.wlaczony": (["0"], False),
            "portale.pracuj.dni": (["5"], 5),
            "portale.nofluffjobs.max_stron": (["12"], 12),
            "portale.justjoin.max_stron": (["15"], 15),
            "portale.rocketjobs.max_stron": (["8"], 8),
            "portale.remoterocketship.limit": (["60"], 60),
            "agregatory.okno_h": (["72"], 72),
            "portale.linkedin.wspolne.location": (["Warsaw"], "Warsaw"),
            "portale.linkedin.wspolne.f_E": (["5"], "5"),
            "portale.linkedin.tryb_listingu": (["2"], "2"),
            "portale.linkedin.okno_zasiew_s": (["4"], 14400),
            "portale.linkedin.okno_sufit_s": (["48"], 172800),
        }
        for nazwa, (wyslij, _) in zmiany_szuk.items():
            p_szuk[nazwa] = wyslij
        p_szuk["portale.linkedin.grupy.wdrozenia"] = ["AI Specialist\nAutomation Lead"]
        kod, tresc, _ = self.post("ustawienia/szukanie", p_szuk)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1:
            if zak == "szukanie":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_szuk[nazwa][1], nazwa)
        self.assertEqual(
            _wartosc_toml(self.plik("czujka.toml"), ("portale", "linkedin", "grupy", "wdrozenia")),
            ["AI Specialist", "Automation Lead"],
        )

        # 4. Zapis zmienionej wartości dla każdego pola E20 (ocena)
        p_ocena = self.formularz("ocena")
        zmiany_ocena = {
            "okno_dni": (["10"], 10),
            "progi_kolejki": (["90", "70"], [90, 70]),
            "prog_masowy": (["15"], 15),
            "potok.prog_oceny": (["30"], 30),
            "dni_aktualizacji_cv": (["45"], 45),
            "przelom_dnia": (["19:30"], "19:30"),
            "powody_odrzutu": (["za niska stawka\nnie ten profil"], ["za niska stawka", "nie ten profil"]),
            "narzedzia_bez_odrzutu": (["HubSpot\nSalesforce"], ["HubSpot", "Salesforce"]),
            "progi.okno_nowych_h": (["36"], 36),
            "limit_ponowien_triazu": (["5"], 5),
            "progi.dni_wygaszenia": (["14"], 14),
            "progi.prog_opisu_znakow": (["500"], 500),
            "model.limit_agentow_3b": (["8"], 8),
        }
        for nazwa, (wyslij, _) in zmiany_ocena.items():
            p_ocena[nazwa] = wyslij
        kod, tresc, _ = self.post("ustawienia/ocena", p_ocena)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1:
            if zak == "ocena":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_ocena[nazwa][1], nazwa)

        # 5. Zapis zmienionej wartości dla każdego pola E21 (samodzielność)
        p_sam = self.formularz("samodzielnosc")
        zmiany_sam = {
            "poziom": (["2"], 2),
            "wysylka.z_panelu": (["0", "1"], True),
            "limit_cv_dziennie": (["6"], 6),
            "auto_odrzut_powody": ([""], []),
            "potok.rundy_poprawek": (["3"], 3),
            "potok.max_stron_cv": (["2"], 2),
        }
        for nazwa, (wyslij, _) in zmiany_sam.items():
            p_sam[nazwa] = wyslij
        with mock.patch("automat.ustawienia_poziom.bg.blokada_poziomu_2", return_value=""):
            kod, tresc, _ = self.post("ustawienia/samodzielnosc", p_sam)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1:
            if zak == "samodzielnosc":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_sam[nazwa][1], nazwa)


class TestTrybPracyKafelki(Podstawa):
    def test_mapowanie_trzech_kafelkow_do_preferencje_tryb_pracy(self):
        k = uk.po_nazwie()["preferencje.tryb_pracy"]
        self.assertEqual(parsuj(k, ["", "zdalna"], "dowolny"), ["zdalna"])
        self.assertEqual(parsuj(k, ["", "hybrydowa"], "tylko zdalny"), ["hybrydowa"])
        self.assertEqual(parsuj(k, ["", "zdalna", "stacjonarna"], "tylko zdalny"), ["zdalna", "stacjonarna"])
        # Zgodność wsteczna z bezpośrednimi wartościami
        self.assertEqual(parsuj(k, ["tylko zdalny"], "dowolny"), ["zdalna"])
        self.assertEqual(parsuj(k, ["hybryda dopuszczalna"], "tylko zdalny"), ["zdalna", "hybrydowa"])
        self.assertEqual(parsuj(k, ["dowolny"], "tylko zdalny"), ["zdalna", "hybrydowa", "stacjonarna"])
        with self.assertRaises(BladWartosci):
            parsuj(k, [""], "tylko zdalny")

    def test_zapis_i_wyswietlanie_kafelkow_trybu_pracy_przez_http(self):
        for zaznaczone, oczekiwany_toml in (
            (["", "zdalna"], ["zdalna"]),
            (["", "zdalna", "hybrydowa"], ["zdalna", "hybrydowa"]),
            (["", "stacjonarna"], ["stacjonarna"]),
        ):
            pola = self.formularz("profil")
            pola["preferencje.tryb_pracy"] = zaznaczone
            pola['preferencje.miasto_pracy'] = ['Łódź']
            pola['preferencje.maks_dojazd_km'] = ['18']
            kod, tresc, _ = self.post("ustawienia/profil", pola)
            self.assertEqual(kod, 303, tresc[:300])
            self.assertEqual(
                _wartosc_toml(self.plik("kandydat.toml"), ("preferencje", "tryb_pracy")),
                oczekiwany_toml,
            )
            ponowne = self.formularz("profil")["preferencje.tryb_pracy"]
            self.assertEqual(self.formularz('profil')['preferencje.miasto_pracy'], ['Łódź'])
            self.assertEqual(self.formularz('profil')['preferencje.maks_dojazd_km'], ['18'])
            self.assertEqual(
                {x for x in ponowne if x},
                {x for x in zaznaczone if x},
                oczekiwany_toml,
            )

        # Brak żadnego kafelka daje 400 i nie zmienia pliku
        pola = self.formularz("profil")
        pola["preferencje.tryb_pracy"] = [""]
        kod, html, _ = self.post("ustawienia/profil", pola)
        self.assertEqual(kod, 400)
        self.assertIn("wybierz co najmniej jeden tryb pracy", html)
        self.assertEqual(
            _wartosc_toml(self.plik("kandydat.toml"), ("preferencje", "tryb_pracy")),
            ["stacjonarna"],
        )


class TestKontrolkiMakiet(Podstawa):
    def test_profil_ma_karty_wyboru_tak_nie_chipy_i_suwak_stawki(self):
        html = self.get("ustawienia/profil")[1]
        # Karty z grupą przycisków Tak / Nie (/ Nie wybrano) w sekcji „O Tobie”
        for nazwa in (
            "stale_odpowiedzi.prawo_do_pracy",
            "stale_odpowiedzi.sponsoring_wizy",
        ):
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value="tak"',
                f"pole {nazwa} powinno mieć przycisk Tak",
            )
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value="nie"',
                f"pole {nazwa} powinno mieć przycisk Nie",
            )
        # Opcjonalne pola mają też przycisk „Nie wybrano” nawet po wybraniu wartości
        for nazwa in ("stale_odpowiedzi.prawo_do_pracy", "stale_odpowiedzi.sponsoring_wizy"):
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value=""',
                f"opcjonalne pole {nazwa} powinno mieć przycisk Nie wybrano",
            )
        # Chipy stanowisk z × i Dodaj
        self.assertIn("Specjalista ds. marketingu", html)
        self.assertIn('aria-label="Usuń Specjalista ds. marketingu"', html)
        self.assertIn("Dodaj</button>", html)
        # Suwak stawki
        self.assertIn('type="range"', html)
        self.assertIn("form-range", html)
        self.assertIn("bez progu", html)
        # Ustawienia dodatkowe zwinięte domyślnie
        self.assertRegex(html, r'<details\b(?![^>]*\bopen\b)[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*>')
        self.assertIn("Ustawienia dodatkowe", html)

    def test_szukanie_ma_13_kafelkow_portali_i_zwiniete_ustawienia_dodatkowe(self):
        html = self.get("ustawienia/szukanie")[1]
        switches = re.findall(r'role="switch"[^>]*name="portale\.[^"]+\.wlaczony"', html)
        self.assertEqual(len(switches), 13)
        self.assertIn("Ustawienia dodatkowe", html)
        # Błąd w polu z „Ustawienia dodatkowe” automatycznie otwiera blok
        pola = self.formularz("szukanie")
        pola["portale.linkedin.okno_zasiew_s"] = ["48"]
        pola["portale.linkedin.okno_sufit_s"] = ["12"]
        kod, html_bl, _ = self.post("ustawienia/szukanie", pola)
        self.assertEqual(kod, 400)
        self.assertRegex(html_bl, r'<details\b[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*\bopen\b')

    def test_samodzielnosc_ma_kafelki_poziomow_i_przyciski_minus_plus_cv_dziennie(self):
        html = self.get("ustawienia/samodzielnosc")[1]
        for tytul in ("Tylko propozycje ofert", "Szkice CV do akceptacji", "Wysyłka bez udziału człowieka", "Zablokowany"):
            self.assertIn(tytul, html)
        self.assertIn('aria-label="Mniej"', html)
        self.assertIn('aria-label="Więcej"', html)
        self.assertIn('name="limit_cv_dziennie"', html)
        self.assertRegex(html, r'role="switch"[^>]*name="wysylka\.z_panelu"')
        # Poziom 3 nie do ustawienia kliknięciem
        pola = self.formularz("samodzielnosc")
        pola["poziom"] = ["3"]
        self.assertEqual(self.post("ustawienia/samodzielnosc", pola)[0], 400)

    def test_poziom_3_z_pliku_zostaje_zachowany_przy_zapisie_innego_pola(self):
        a = self.plik("automat.toml")
        a.write_text(
            a.read_text(encoding="utf-8").replace("poziom = 1", "poziom = 3", 1),
            encoding="utf-8",
        )
        html = self.get("ustawienia/samodzielnosc")[1]
        self.assertIn("Ustawione poza tym ekranem", html)
        pola = self.formularz("samodzielnosc")
        self.assertEqual(pola["poziom"], ["3"])
        pola["limit_cv_dziennie"] = ["5"]
        self.assertEqual(self.post("ustawienia/samodzielnosc", pola)[0], 303)
        self.assertEqual(_wartosc_toml(a, ("poziom",)), 3)
        self.assertEqual(_wartosc_toml(a, ("limit_cv_dziennie",)), 5)

    def test_stawka_wyswietla_tys_zl_i_bez_progu(self):
        pola = self.formularz("profil")
        pola["preferencje.prog_stawki"] = ["12000"]
        self.assertEqual(self.post("ustawienia/profil", pola)[0], 303)
        self.assertIn("12 tys. zł", self.get("ustawienia/profil")[1])
        pola2 = self.formularz("profil")
        pola2["preferencje.prog_stawki"] = ["0"]
        self.assertEqual(self.post("ustawienia/profil", pola2)[0], 303)
        self.assertIn("bez progu", self.get("ustawienia/profil")[1])

    def test_brak_pliku_kandydata_pokazuje_stan_pusty_a_zepsuty_plik_baner(self):
        self.plik("kandydat.toml").unlink()
        kod, html, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        self.assertIn("Tych ustawień nie ma jeszcze na tym komputerze.", html)
        self.plik("kandydat.toml").write_text("imie = [zepsute", encoding="utf-8")
        kod2, html2, _ = self.get("ustawienia/profil")
        self.assertEqual(kod2, 200)
        self.assertIn("mają błąd i nie mogę ich pokazać", html2)

    def test_pola_tak_nie_z_trzecim_stanem_przy_braku_wartosci_zapisuja_nie_w_jednym_zapisie(self):
        """Przy braku wartości w pliku pola tak/nie pokazują Tak / Nie / Nie wybrano, zapis bez zmian nic nie dopisuje,
        a jeden zapis z wyborem „nie” od razu zapisuje „nie” (bez przechodzenia przez „tak”)."""
        trzystanowe = (
            ("stale_odpowiedzi.prawo_do_pracy", ("stale_odpowiedzi", "prawo_do_pracy")),
            ("stale_odpowiedzi.sponsoring_wizy", ("stale_odpowiedzi", "sponsoring_wizy")),
        )
        k = self.plik("kandydat.toml")
        t = re.sub(
            r"(?m)^(prawo_do_pracy|sponsoring_wizy) = .*\n",
            "",
            k.read_text(encoding="utf-8"),
        )
        k.write_text(t, encoding="utf-8")

        html = self.get("ustawienia/profil")[1]
        self.assertNotIn("<select", html.lower())
        for nazwa, _ in trzystanowe:
            # Wszystkie 3 opcje są w HTML i zaznaczone jest wyłącznie „Nie wybrano” (value="")
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value=""[^>]*\bchecked\b',
                f"pole {nazwa} przy braku wartości powinno mieć zaznaczone Nie wybrano",
            )
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value="nie"(?![^>]*\bchecked\b)[^>]*>',
                f"pole {nazwa} powinno mieć niezaznaczony przycisk Nie",
            )
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value="tak"(?![^>]*\bchecked\b)[^>]*>',
                f"pole {nazwa} powinno mieć niezaznaczony przycisk Tak",
            )

        # 1. Zapis bez zmian nic nie dopisuje
        pola = self.formularz("profil")
        for nazwa, _ in trzystanowe:
            self.assertEqual(pola[nazwa], [""], nazwa)
        kod, _, nag = self.post("ustawienia/profil", pola)
        self.assertEqual(kod, 303)
        self.assertTrue(nag["Location"].endswith("?bez=1"))
        for nazwa, sciezka in trzystanowe:
            self.assertIsNone(_wartosc_toml(k, sciezka), nazwa)

        # 2. Jeden zapis z wyborem „nie” przy braku wartości od razu zapisuje „nie” dla każdego pola
        pola_nie = self.formularz("profil")
        for nazwa, _ in trzystanowe:
            pola_nie[nazwa] = ["nie"]
        kod_nie, tresc_nie, nag_nie = self.post("ustawienia/profil", pola_nie)
        self.assertEqual(kod_nie, 303, tresc_nie[:400])
        self.assertTrue(nag_nie["Location"].endswith("?zapisano=1"))
        for nazwa, sciezka in trzystanowe:
            self.assertEqual(_wartosc_toml(k, sciezka), "nie", nazwa)

        # 3. Opcjonalne pola można wyczyścić z powrotem do „Nie wybrano”
        pola_wyczysc = self.formularz("profil")
        pola_wyczysc["stale_odpowiedzi.prawo_do_pracy"] = [""]
        pola_wyczysc["stale_odpowiedzi.sponsoring_wizy"] = [""]
        kod_w, tresc_w, _ = self.post("ustawienia/profil", pola_wyczysc)
        self.assertEqual(kod_w, 303, tresc_w[:400])
        self.assertIsNone(_wartosc_toml(k, ("stale_odpowiedzi", "prawo_do_pracy")))
        self.assertIsNone(_wartosc_toml(k, ("stale_odpowiedzi", "sponsoring_wizy")))

        # 4. Jeden zapis z wyborem „tak” przy braku wartości od razu zapisuje „tak”
        pola_tak = self.formularz("profil")
        pola_tak["stale_odpowiedzi.prawo_do_pracy"] = ["tak"]
        pola_tak["stale_odpowiedzi.sponsoring_wizy"] = ["tak"]
        self.assertEqual(self.post("ustawienia/profil", pola_tak)[0], 303)
        self.assertEqual(_wartosc_toml(k, ("stale_odpowiedzi", "prawo_do_pracy")), "tak")
        self.assertEqual(_wartosc_toml(k, ("stale_odpowiedzi", "sponsoring_wizy")), "tak")


if __name__ == "__main__":
    unittest.main()
