"""Testy widoku „Filtry” w Ustawieniach (cv-match-27): chipy źródeł, karty słów, Jak wspólne/Własne, Przywróć domyślne."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
import unittest
import urllib.parse

from pomoc_serwer import zadanie_w_pamieci
from test_strona_ustawienia import Podstawa

from automat import ikony
from automat.ustawienia_klucze_szukanie import PORTALE
from czujka import konfiguracja as ck
from odsiew.wzorce import DOMYSLNE_ALARM_AI, DOMYSLNE_PROGI, DOMYSLNE_WZORCE


class TestWidokFiltry(Podstawa):
    serwer_http = False

    def _post_fragment(self, sciezka: str, pola: dict, pole_auto: str = ""):
        cialo = urllib.parse.urlencode(pola, doseq=True)
        nag = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Fragment": "1",
        }
        if pole_auto:
            nag["X-Pole"] = pole_auto
        return zadanie_w_pamieci(
            self.kon, "POST", f"/{self.kon['strona.token']}/{sciezka}", cialo.encode(), nag
        )

    def test_sekcja_filtry_ma_ikone_filter_chipy_zrodel_karty_i_brak_select(self):
        kod, html, _ = self.get("ustawienia/filtry")
        self.assertEqual(kod, 200)
        self.assertNotIn("<select", html.lower())

        # Nagłówek sekcji „Filtry” ma ikonę Tabler `filter`
        self.assertIn("filter", ikony.SCIEZKI)
        h2_filtry = re.search(r'id="ust-filtry-sekcja"[^>]*><h2\b[^>]*class="[^"]*ust-sec-h2[^"]*"[^>]*>(.*?)</h2>', html, re.S)
        self.assertIsNotNone(h2_filtry)
        self.assertIn("Filtry", h2_filtry.group(1))
        self.assertIn(ikony.SCIEZKI["filter"], h2_filtry.group(1))

        # U góry chipy źródeł: Wspólne + 13 portali (Wzorce odsiewu mają własną zakładkę, bez duplikatu tutaj)
        pasek = re.search(r'<div\b[^>]*class="[^"]*ust-filtr-zrodla[^"]*"[^>]*>(.*?)</div>', html, re.S)
        self.assertIsNotNone(pasek, "brak paska chipów źródeł")
        self.assertIn("Wspólne", pasek.group(1))
        self.assertNotIn("Odsiew", pasek.group(1))
        for kod_portalu, etykieta in PORTALE:
            self.assertIn(etykieta, pasek.group(1), kod_portalu)
            self.assertIn(f'data-ust-filtr-zrodlo="{kod_portalu}"', pasek.group(1))

        # Wymagane tytuły kart dla wybranego źródła (Wspólne)
        for tytul in (
            "Odrzucam, gdy tytuł zawiera",
            "Chyba że zawiera",
            "Szum",
            "Pomijane systemy",
            "Firmy pomijane",
        ):
            self.assertIn(tytul, html)

        # Progi stawki i wieku oferty z przyciskami −/+
        self.assertIn("Progi stawki i wieku oferty", html)
        self.assertIn('data-ust-krok="-', html)
        self.assertIn('data-ust-krok="', html)
        self.assertIn('name="filtry.min_roczne"', html)
        self.assertIn('name="filtry.min_mies"', html)
        self.assertIn('name="filtry.max_wiek_dni"', html)

        # Słowa jako chipy z × i polem „dodaj słowo”
        self.assertIn("data-ust-chip", html)
        self.assertIn("data-ust-usun", html)
        self.assertIn('placeholder="dodaj słowo"', html)

        # Przycisk „Przywróć domyślne” z ikoną dla karty
        przycisk_dom = re.search(r'<button\b[^>]*name="przywroc_domyslne"[^>]*>(.*?)</button>', html, re.S)
        self.assertIsNotNone(przycisk_dom)
        self.assertIn("<svg", przycisk_dom.group(1))
        self.assertIn("Przywróć domyślne", przycisk_dom.group(1))

    def test_wybor_zrodla_pokazuje_przelacznik_jak_wspolne_wlasne_i_wyszarzone_slowa(self):
        kod, html, _ = self.get("ustawienia/filtry?zrodlo=jobicy")
        self.assertEqual(kod, 200)
        self.assertNotIn("<select", html.lower())

        # Panel Jobicy jest widoczny (bez hidden), a Wspólne jest ukryty (hidden)
        panel_jobicy = re.search(r'<div\b[^>]*data-ust-filtr-panel="jobicy"[^>]*>', html)
        panel_wspolne = re.search(r'<div\b[^>]*data-ust-filtr-panel="wspolne"[^>]*>', html)
        self.assertIsNotNone(panel_jobicy)
        self.assertIsNotNone(panel_wspolne)
        self.assertNotIn(" hidden", panel_jobicy.group(0))
        self.assertIn(" hidden", panel_wspolne.group(0))

        # Przełącznik Jak wspólne / Własne dla Jobicy (domyślnie Jak wspólne)
        self.assertIn('name="filtr_wspolne" value="jobicy"', html)
        self.assertIn('name="filtr_wlasne" value="jobicy"', html)
        self.assertIn("Jak wspólne", html)
        self.assertIn("Własne", html)
        self.assertIn('data-ust-filtr-tryb="jobicy" data-tryb="wspolne"', html)

        # W trybie Jak wspólne wspólne słowa są wyszarzone
        self.assertIn("ust-chip-wsp", html)
        self.assertIn("*developer*", html)

    def test_dodanie_i_usuniecie_slowa_w_jednym_zrodle_zapisuje_sie_tylko_w_nim(self):
        # 1. Przełączenie Jobicy na „Własne” kopiuje wspólne słowa do edycji
        pola = self.formularz("filtry")
        pola["filtr_wlasne"] = ["jobicy"]
        kod, _, nag = self.post("ustawienia/filtry", pola)
        self.assertEqual(kod, 303)
        self.assertIn("zapisano=1", nag["Location"])

        dane_po_kopii = tomllib.loads(self.plik("czujka.toml").read_text(encoding="utf-8"))
        self.assertEqual(
            dane_po_kopii["portale"]["jobicy"]["filtry"]["tytul_zakazane"],
            ck.FILTRY_WSPOLNE["tytul_zakazane"],
        )
        self.assertNotIn("filtry", dane_po_kopii["portale"].get("himalayas", {}))

        # 2. Dodanie słowa „rust*” i usunięcie „*fitness*” tylko w Jobicy (przez X-Pole jak autozapis chipów)
        pola2 = self.formularz("filtry")
        lista_jobicy = [s for s in pola2["portale.jobicy.filtry.tytul_zakazane"][0].splitlines() if s.strip()]
        self.assertIn("*fitness*", lista_jobicy)
        lista_jobicy = [s for s in lista_jobicy if s != "*fitness*"] + ["rust*"]
        kod2, frag2, _ = self._post_fragment(
            "ustawienia/filtry",
            {
                "znacznik": pola2["znacznik"][0],
                "mt.C": pola2["mt.C"][0],
                "portale.jobicy.filtry.tytul_zakazane": ["\n".join(lista_jobicy)],
            },
            pole_auto="portale.jobicy.filtry.tytul_zakazane",
        )
        self.assertEqual(kod2, 200, frag2[:300])
        self.assertIn("zapisane", frag2.lower())

        ust = ck.wczytaj(self.plik("czujka.toml"))
        self.assertIn("rust*", ust.portale["jobicy"]["filtry"]["tytul_zakazane"])
        self.assertNotIn("*fitness*", ust.portale["jobicy"]["filtry"]["tytul_zakazane"])
        # Wspólne i inne źródła pozostają nietknięte
        self.assertNotIn("rust*", ust.filtry["tytul_zakazane"])
        self.assertIn("*fitness*", ust.filtry["tytul_zakazane"])
        self.assertNotIn("rust*", ust.portale["himalayas"]["filtry"]["tytul_zakazane"])
        self.assertIn("*fitness*", ust.portale["himalayas"]["filtry"]["tytul_zakazane"])
        self.assertNotIn("rust*", ust.portale["remoteok"]["filtry"]["tytul_zakazane"])

    def test_przelacznik_jak_wspolne_czysci_wlasne_wartosci_zrodla(self):
        # Najpierw zapisujemy własne wartości dla Jobicy
        pola = self.formularz("filtry")
        pola["portale.jobicy.filtry.tytul_zakazane"] = ["java\nrust*"]
        pola["portale.jobicy.filtry.firmy_blokowane"] = ["zla sp zoo"]
        pola["portale.jobicy.filtry.min_roczne"] = ["55000"]
        self.assertEqual(self.post("ustawienia/filtry", pola)[0], 303)

        dane_przed = tomllib.loads(self.plik("czujka.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane_przed["portale"]["jobicy"]["filtry"]["tytul_zakazane"], ["java", "rust*"])
        self.assertEqual(dane_przed["portale"]["jobicy"]["filtry"]["min_roczne"], 55000)

        # Klik „Jak wspólne” czyści własne wartości Jobicy
        pola2 = self.formularz("filtry")
        pola2["filtr_wspolne"] = ["jobicy"]
        kod, _, nag = self.post("ustawienia/filtry", pola2)
        self.assertEqual(kod, 303)
        self.assertIn("zapisano=1", nag["Location"])

        dane_po = tomllib.loads(self.plik("czujka.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane_po["portale"]["jobicy"].get("filtry") or {}, {})

        # Czujka dla Jobicy wraca do wspólnych wartości, a widok pokazuje tryb „Jak wspólne”
        ust = ck.wczytaj(self.plik("czujka.toml"))
        self.assertEqual(ust.portale["jobicy"]["filtry"]["tytul_zakazane"], ust.filtry["tytul_zakazane"])
        self.assertEqual(ust.portale["jobicy"]["filtry"]["min_roczne"], ust.filtry["min_roczne"])
        html = self.get("ustawienia/filtry?zrodlo=jobicy")[1]
        self.assertIn('data-ust-filtr-tryb="jobicy" data-tryb="wspolne"', html)

    def test_zapis_innego_pola_zachowuje_pusta_liste_wlasna(self):
        plik = self.plik("czujka.toml")
        with plik.open("a", encoding="utf-8") as f:
            f.write('\n[portale.jobicy.filtry]\ntytul_zakazane = []\n')
        pola = self.formularz("filtry")
        pola["filtry.tytul_zakazane"] = ["testowa fraza"]
        self.assertEqual(self.post("ustawienia/filtry", pola)[0], 303)
        ust = ck.wczytaj(plik)
        self.assertEqual(ust.filtry["tytul_zakazane"], ["testowa fraza"])
        self.assertEqual(ust.portale["jobicy"]["filtry"]["tytul_zakazane"], [])

    def test_przywroc_domyslne_wraca_do_domyslnych_tylko_dla_jednej_karty(self):
        # 1. Zmieniamy dwie karty w Wspólnych: tytul_zakazane i firmy_blokowane
        pola = self.formularz("filtry")
        pola["filtry.tytul_zakazane"] = ["moje_slowo"]
        pola["filtry.firmy_blokowane"] = ["zostaw_te_firme"]
        self.assertEqual(self.post("ustawienia/filtry", pola)[0], 303)

        # Klik „Przywróć domyślne” tylko na karcie „Odrzucam, gdy tytuł zawiera”
        pola2 = self.formularz("filtry")
        pola2["przywroc_domyslne"] = ["filtry.tytul_zakazane"]
        kod, _, nag = self.post("ustawienia/filtry", pola2)
        self.assertEqual(kod, 303)
        self.assertIn("zapisano=1", nag["Location"])

        ust = ck.wczytaj(self.plik("czujka.toml"))
        self.assertEqual(ust.filtry["tytul_zakazane"], ck.FILTRY_WSPOLNE["tytul_zakazane"])
        # Druga karta bez zmian
        self.assertEqual(ust.filtry["firmy_blokowane"], ["zostaw_te_firme"])

        # 2. Przywróć domyślne dla karty z progami (min_roczne, min_mies, max_wiek_dni)
        pola3 = self.formularz("filtry")
        pola3["filtry.min_roczne"] = ["90000"]
        pola3["filtry.max_wiek_dni"] = ["30"]
        self.assertEqual(self.post("ustawienia/filtry", pola3)[0], 303)

        pola4 = self.formularz("filtry")
        pola4["przywroc_domyslne"] = ["filtry.min_roczne,filtry.min_mies,filtry.max_wiek_dni"]
        self.assertEqual(self.post("ustawienia/filtry", pola4)[0], 303)

        ust2 = ck.wczytaj(self.plik("czujka.toml"))
        self.assertEqual(ust2.filtry["min_roczne"], ck.FILTRY_WSPOLNE["min_roczne"])
        self.assertEqual(ust2.filtry["min_mies"], ck.FILTRY_WSPOLNE["min_mies"])
        self.assertEqual(ust2.filtry["max_wiek_dni"], ck.FILTRY_WSPOLNE["max_wiek_dni"])

        # 3. Przywróć domyślne dla źródła LinkedIn: usuwa własne nadpisanie, więc wraca do listy wspólnej
        pola5 = self.formularz("filtry")
        pola5["portale.linkedin.filtry.firmy_blokowane"] = ["inna firma"]
        self.assertEqual(self.post("ustawienia/filtry", pola5)[0], 303)

        pola6 = self.formularz("filtry")
        pola6["przywroc_domyslne"] = ["portale.linkedin.filtry.firmy_blokowane"]
        self.assertEqual(self.post("ustawienia/filtry", pola6)[0], 303)

        ust3 = ck.wczytaj(self.plik("czujka.toml"))
        self.assertEqual(
            ust3.portale["linkedin"]["filtry"]["firmy_blokowane"],
            ust3.filtry["firmy_blokowane"],
        )

    def test_odsiew_ma_widok_kart_z_chipami_i_przywroc_domyslne_bez_select(self):
        for sciezka in ("ustawienia/odsiew", "ustawienia/odsiew?sekcja=wzorce"):
            kod, html, _ = self.get(sciezka)
            self.assertEqual(kod, 200, sciezka)
            self.assertNotIn("<select", html.lower(), sciezka)
            self.assertIn(ikony.SCIEZKI["filter"], html, sciezka)
            self.assertIn("data-ust-chip", html, sciezka)
            self.assertIn('placeholder="dodaj słowo"', html, sciezka)
            self.assertIn('name="przywroc_domyslne"', html, sciezka)
            self.assertIn('name="wzorce.zdalna_nie"', html, sciezka)
            self.assertIn('name="alarm_ai.tytul"', html, sciezka)

        # Zmiana i „Przywróć domyślne” dla karty odsiewu
        pola = self.formularz("odsiew")
        pola["wzorce.zdalna_nie"] = ["tylko biuro test"]
        pola["alarm_ai.prog_tresc"] = ["9"]
        self.assertEqual(self.post("ustawienia/odsiew", pola)[0], 303)

        pola2 = self.formularz("odsiew")
        pola2["_sekcja"] = ["wzorce"]
        pola2["przywroc_domyslne"] = ["wzorce.zdalna_nie"]
        kod, frag, _ = self._post_fragment("ustawienia/odsiew", pola2)
        self.assertEqual(kod, 200, frag[:300])
        self.assertIn('data-podmien="ust-filtry-sekcja"', frag)
        self.assertIn('data-podmien="ust-mt"', frag)
        self.assertIn('data-ust-odsiew-grupa="wzorce">', frag)
        self.assertIn('data-ust-odsiew-grupa="alarm_ai" hidden>', frag)

        dane = tomllib.loads(self.plik("odsiew.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane["wzorce"]["zdalna_nie"], DOMYSLNE_WZORCE["zdalna_nie"])
        # Druga karta (alarm_ai.prog_tresc) pozostaje bez zmian
        self.assertEqual(dane["alarm_ai"]["prog_tresc"], 9)

        # Przywróć domyślne dla alarm_ai.tytul i progi
        pola3 = self.formularz("odsiew")
        pola3["alarm_ai.tytul"] = ["tylko ai"]
        self.assertEqual(self.post("ustawienia/odsiew", pola3)[0], 303)
        pola4 = self.formularz("odsiew")
        pola4["_sekcja"] = ["alarm_ai"]
        pola4["przywroc_domyslne"] = ["alarm_ai.tytul"]
        kod, _, naglowki = self.post("ustawienia/odsiew", pola4)
        self.assertEqual(kod, 303)
        self.assertIn("sekcja=alarm_ai", naglowki["Location"])
        dane2 = tomllib.loads(self.plik("odsiew.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane2["alarm_ai"]["tytul"], DOMYSLNE_ALARM_AI["tytul"])

        pola5 = self.formularz("odsiew")
        pola5["przywroc_domyslne"] = ["alarm_ai.prog_tresc"]
        self.assertEqual(self.post("ustawienia/odsiew", pola5)[0], 303)
        dane3 = tomllib.loads(self.plik("odsiew.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane3["alarm_ai"]["prog_tresc"], DOMYSLNE_ALARM_AI["prog_tresc"])

    def test_fragment_post_dla_jak_wspolne_i_wlasne_zwraca_podmiane_sekcji_i_nowe_mt(self):
        pola = self.formularz("filtry")
        kod, frag, _ = self._post_fragment(
            "ustawienia/filtry",
            {"znacznik": pola["znacznik"][0], "mt.C": pola["mt.C"][0], "filtr_wlasne": "jobicy"},
        )
        self.assertEqual(kod, 200, frag[:300])
        self.assertIn('data-podmien="ust-mt"', frag)
        self.assertIn('data-podmien="ust-filtry-sekcja"', frag)
        self.assertIn('data-ust-filtr-tryb="jobicy" data-tryb="wlasne"', frag)

        m = re.search(r'name="mt\.C" value="(\d+)"', frag)
        self.assertIsNotNone(m)
        kod2, frag2, _ = self._post_fragment(
            "ustawienia/filtry",
            {"znacznik": pola["znacznik"][0], "mt.C": m.group(1), "filtr_wspolne": "jobicy"},
        )
        self.assertEqual(kod2, 200, frag2[:300])
        self.assertIn('data-podmien="ust-mt"', frag2)
        self.assertIn('data-podmien="ust-filtry-sekcja"', frag2)
        self.assertIn('data-ust-filtr-tryb="jobicy" data-tryb="wspolne"', frag2)

    def test_panel_js_ma_poprawna_skladnie_i_obsluge_filtrow(self):
        kod, js, _ = self.get("panel.js")
        self.assertEqual(kod, 200)
        self.assertIn("filtry-zrodla", js)
        self.assertIn("data-ust-stale-pole", js)
        node = shutil.which("node")
        if node:
            wynik = subprocess.run([node, "--check"], input=js, text=True, capture_output=True, timeout=10)
            self.assertEqual(wynik.returncode, 0, wynik.stderr)

    def test_akcje_filtrow_respektuja_walidacje_i_konflikt_czasu_jak_reszta_ustawien(self):
        import time

        pola = self.formularz("filtry")
        # Nieznane źródło / pole -> 400
        kod_zly, _, _ = self._post_fragment(
            "ustawienia/filtry",
            {"znacznik": pola["znacznik"][0], "mt.C": pola["mt.C"][0], "filtr_wspolne": "nieistniejace"},
        )
        self.assertEqual(kod_zly, 400)
        kod_zly2, _, _ = self._post_fragment(
            "ustawienia/filtry",
            {"znacznik": pola["znacznik"][0], "mt.C": pola["mt.C"][0], "przywroc_domyslne": "nieistniejace.pole"},
        )
        self.assertEqual(kod_zly2, 400)

        # Nieaktualny czas pliku przy akcji -> 409 (ten sam mechanizm zapisu)
        time.sleep(0.01)
        self.plik("czujka.toml").touch()
        kod_409, _, _ = self._post_fragment(
            "ustawienia/filtry",
            {"znacznik": pola["znacznik"][0], "mt.C": pola["mt.C"][0], "filtr_wlasne": "jobicy"},
        )
        self.assertEqual(kod_409, 409)

        # LinkedIn ma wpis w czujka.toml -> najpierw tryb „Własne”, potem „Jak wspólne” go czyści
        html_li_przed = self.get("ustawienia/filtry?zrodlo=linkedin")[1]
        self.assertIn('data-ust-filtr-tryb="linkedin" data-tryb="wlasne"', html_li_przed)
        pola_li = self.formularz("filtry")
        kod_li, _, _ = self._post_fragment(
            "ustawienia/filtry",
            {"znacznik": pola_li["znacznik"][0], "mt.C": pola_li["mt.C"][0], "filtr_wspolne": "linkedin"},
        )
        self.assertEqual(kod_li, 200)
        dane_li = tomllib.loads(self.plik("czujka.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane_li["portale"]["linkedin"].get("filtry") or {}, {})
        # Po przełączeniu na „Jak wspólne” LinkedIn, Pracuj.pl i n8n_zlecenia pokazują dokładnie listy wspólne (puste szum i firmy)
        for zr in ("linkedin", "pracuj", "n8n_zlecenia"):
            html_zr = self.get(f"ustawienia/filtry?zrodlo={zr}")[1]
            self.assertIn(f'data-ust-filtr-tryb="{zr}" data-tryb="wspolne"', html_zr, zr)
            panel = re.search(rf'<div\b[^>]*data-ust-filtr-panel="{zr}"[^>]*>(.*?)</div>\s*(?=<div\b[^>]*data-ust-filtr-panel=|</section>)', html_zr, re.S)
            self.assertIsNotNone(panel, zr)
            self.assertNotIn("*personaln*", panel.group(1), zr)
            self.assertNotIn("mglarnik", panel.group(1), zr)
            self.assertNotIn("zefiryn", panel.group(1), zr)


if __name__ == "__main__":
    unittest.main()
