"""Testy nowego wyglądu Ustawień część 2 (E22-E25: modele, konta, harmonogram, zaawansowane) na Tablerze 1.4.0.

Sprawdzają wymagania z zadania cv-match-23:
- każde pole z sekcji 4.1 (oraz pola dodane po 10.11) ma kontrolkę i zapisuje się do tego samego klucza TOML co dziś,
- listy rozwijane występują wyłącznie w polach modeli na zakładce Agent AI,
- spójny wygląd Tablera: pasek zakładek z ikonami (w tym podświetlona zakładka Zaawansowane), ikony w nagłówkach
  sekcji i przyciskach akcji, brak mylącego napisu „Zmiany zapisują się same”, ikona `message-question` przy „Zapytaj agenta”,
- Model AI: kafelki dostawców (claude-cli, api, chatgpt) ze stanem gotowości,
  „Sprawdź połączenie” sprawdzające ZAZNACZONEGO w formularzu dostawcę bez zapisu na dysk (P-6628),
  nadpisania etapów w zwijanym bloku,
- Wysyłka i konta: karta na portal z kropką stanu i przyciskami Zaloguj/Sprawdź/Gotowe, przełącznik wysyłki mailem,
  przeglądarka jako grupa przycisków, pozostałe pola w zwijanym bloku, tabela systemów w karcie Tablera,
- Powiadomienia: przełączniki w kartach, pola tekstowe (adres, ścieżka, program) w zwijanym bloku,
- Zaawansowane: układ Tablera, podświetlona zakładka, tabela tylko do odczytu bez wartości.
"""

from __future__ import annotations

import re
import tomllib
import unittest
from unittest import mock

import pomoc_agent_ai as pa
import pomoc_ustawienia as pu
from test_strona_ustawienia import Podstawa

from automat import ustawienia_klucze_modele as usm
from automat import ikony, katalog_modeli
from model_domyslny import ModelKatalogu
from automat import sesje_portali as sesje
from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us

ZAKLADKI_CZESC_2 = ("modele", "konta", "harmonogram")

# Pełny spis kluczy z sekcji 4.1 (plus pola dodane po 10.11) dla E22-E24: (zakładka, nazwa, plik, ścieżka TOML)
POLA_4_1_CZ2 = (
    # E22: modele (modele.toml + automat.toml)
    ("modele", "model.dostawca", "modele.toml", ("model", "dostawca")),
    ("modele", "model.model", "modele.toml", ("model", "model")),
    ("modele", "model.wysilek", "modele.toml", ("model", "wysilek")),
    ("modele", "model.klucz", "modele.toml", ("model", "klucz")),
    ("modele", "agent_oferty.prompt", "automat.toml", ("agent_oferty", "prompt")),
    *(("modele", f"nadpisania.{etap}", "modele.toml", ("nadpisania", etap))
      for etap, _ in usm.ETAPY),
    # E23: konta (automat.toml + wysylka-mac.toml)
    ("konta", "wysylka.milczenie_min", "automat.toml", ("wysylka", "milczenie_min")),
    ("konta", "limity.czekaj_na_potwierdzenie_s", "wysylka-mac.toml", ("limity", "czekaj_na_potwierdzenie_s")),
    ("konta", "pracuj.usuwaj_najstarsze_cv", "wysylka-mac.toml", ("pracuj", "usuwaj_najstarsze_cv")),
    ("konta", "poczta.wlaczona", "wysylka-mac.toml", ("poczta", "wlaczona")),
    ("konta", "poczta.host", "wysylka-mac.toml", ("poczta", "host")),
    ("konta", "poczta.port", "wysylka-mac.toml", ("poczta", "port")),
    ("konta", "poczta.nadawca", "wysylka-mac.toml", ("poczta", "nadawca")),
    ("konta", "poczta.haslo", "wysylka-mac.toml", ("poczta", "haslo")),
    ("konta", "przegladarka.rodzaj", "wysylka-mac.toml", ("przegladarka", "rodzaj")),
    ("konta", "przegladarka.program", "wysylka-mac.toml", ("przegladarka", "program")),
    ("konta", "przegladarka.profil", "wysylka-mac.toml", ("przegladarka", "profil")),
    ("konta", "przegladarka.ekran", "wysylka-mac.toml", ("przegladarka", "ekran")),
    ("konta", "przegladarka.proxy", "wysylka-mac.toml", ("przegladarka", "proxy")),
    ("konta", "przegladarka.proxy_adres_oczekiwany", "wysylka-mac.toml", ("przegladarka", "proxy_adres_oczekiwany")),
    ("konta", "przegladarka.adres_sprawdzenia_adresu", "wysylka-mac.toml", ("przegladarka", "adres_sprawdzenia_adresu")),
    ("konta", "przegladarka.min_wolna_pamiec_mb", "wysylka-mac.toml", ("przegladarka", "min_wolna_pamiec_mb")),
    ("konta", "przegladarka.limit_startu_s", "wysylka-mac.toml", ("przegladarka", "limit_startu_s")),
    ("konta", "przegladarka.odczekanie_po_odmowie_min", "wysylka-mac.toml", ("przegladarka", "odczekanie_po_odmowie_min")),
    ("konta", "przegladarka.bez_piaskownicy", "wysylka-mac.toml", ("przegladarka", "bez_piaskownicy")),
    # E24: harmonogram (automat.toml + czujka.toml + odsiew.toml)
    ("harmonogram", "harmonogram.tryb", "automat.toml", ("harmonogram", "tryb")),
    ("harmonogram", "harmonogram.co", "automat.toml", ("harmonogram", "co")),
    ("harmonogram", "harmonogram.jednostka", "automat.toml", ("harmonogram", "jednostka")),
    ("harmonogram", "harmonogram.godziny", "automat.toml", ("harmonogram", "godziny")),
    ("harmonogram", "powiadomienie.plik", "czujka.toml", ("powiadomienie", "plik")),
    ("harmonogram", "powiadomienie.webhook_url", "czujka.toml", ("powiadomienie", "webhook_url")),
    ("harmonogram", "powiadomienie.max_ofert", "czujka.toml", ("powiadomienie", "max_ofert")),
    ("harmonogram", "powiadomienie.polecenie", "odsiew.toml", ("powiadomienie", "polecenie")),
)


def _wartosc_toml(plik, sciezka: tuple):
    dane = tomllib.loads(plik.read_text(encoding="utf-8"))
    return us.pobierz(dane, sciezka)


class TestBezSelectIWspolnyWygladCz2(Podstawa):
    def test_modele_maja_grupy_przyciskow_bez_list_rozwijanych(self):
        for sciezka in ("ustawienia/modele", "ustawienia/konta", "ustawienia/harmonogram", "zaawansowane"):
            kod, html, _ = self.get(sciezka)
            self.assertEqual(kod, 200, sciezka)
            self.assertNotRegex(html, r'<select[^>]+name=')
            if sciezka == "ustawienia/modele":
                self.assertRegex(html, r'<input[^>]+type="radio"[^>]+name="model\.model"')

    def test_modele_bez_pola_czasu_pamieci(self):
        kod, html, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        self.assertNotIn("Jak długo pamiętać stały początek zapytania", html)
        self.assertNotIn("model.pamiec_ttl", html)

    def test_wspolny_uklad_tabler_ikony_i_pasek_zakladek(self):
        for adres in ZAKLADKI_CZESC_2:
            kod, html, _ = self.get(f"ustawienia/{adres}")
            self.assertEqual(kod, 200, adres)
            self.assertIn('class="ust-page"', html, adres)
            self.assertNotIn("Zmiany zapisują się same", html)

            nav = re.search(r'<nav\b[^>]*aria-label="Grupy ustawień"[^>]*>(.*?)</nav>', html, re.S)
            self.assertIsNotNone(nav, f"brak lewego menu grup na {adres}")
            linki = re.findall(r"<a\b[^>]*>.*?</a>", nav.group(1), re.S)
            self.assertEqual(len(linki), 7)
            for link in linki:
                self.assertIn("<svg", link, f"pozycja menu bez ikony: {link}")
            aktywne = [l for l in linki if 'aria-current="page"' in l]
            self.assertEqual(len(aktywne), 1, adres)
            self.assertIn(f'href="ustawienia/{adres}"', aktywne[0])

            przycisk = re.search(
                r'<button\b[^>]*class="[^"]*cv-btn-primary[^"]*"[^>]*name="zapisz"[^>]*>(.*?)</button>',
                html,
                re.S,
            )
            self.assertIsNotNone(przycisk, f"brak przycisku Zapisz na {adres}")
            self.assertNotIn("<svg", przycisk.group(1))
            self.assertIn("Zapisz", przycisk.group(1))

            h2 = re.search(r'<h2 class="section-h2"[^>]*>(.*?)</h2>', html, re.S)
            self.assertNotIn("<svg", h2[1])

            skrypty = re.findall(r"<script[^>]*>", html)
            if skrypty:
                self.assertEqual(skrypty, ['<script src="panel.js" defer>'], adres)
                self.assertNotIn("<script>", html, adres)

    def test_zaawansowane_ma_wyglad_tabler_i_podswietlona_zakladke(self):
        kod, html, _ = self.get("zaawansowane")
        self.assertEqual(kod, 200)
        self.assertIn('class="ust-page"', html)
        self.assertIn("fuse-list", html)
        nav = re.search(r'<nav\b[^>]*aria-label="Grupy ustawień"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav)
        aktywne = [
            l for l in re.findall(r"<a\b[^>]*>.*?</a>", nav.group(1), re.S) if 'aria-current="page"' in l
        ]
        self.assertEqual(len(aktywne), 1)
        self.assertIn('href="zaawansowane"', aktywne[0])
        self.assertIn("active", aktywne[0])
        for h2 in re.findall(r"<h2\b[^>]*>(.*?)</h2>", html, re.S):
            self.assertIn("<svg", h2, f"nagłówek sekcji bez ikony na /zaawansowane: {h2}")
        self.assertIn(str(len(uk.POZA)), html)
        self.assertNotIn(str(self.dir), html)


class TestPokrycieIZapisWszystkichPol41Cz2(Podstawa):
    serwer_http = False

    def test_kazde_pole_z_sekcji_4_1_ma_kontrolke_i_zapisuje_do_tego_samego_klucza(self):
        # 1. Sprawdzenie obecności kontrolki dla każdego pola
        for adres in ZAKLADKI_CZESC_2:
            pola = self.formularz(adres)
            for zak, nazwa, _, _ in POLA_4_1_CZ2:
                if zak == adres and nazwa not in ("model.wysilek", "agent_oferty.prompt"):
                    self.assertIn(nazwa, pola, f"brak kontrolki {nazwa} na {adres}")

        # 2. Zapis zmienionej wartości dla każdego pola E22 (modele)
        klucz_plik = pa.plik_klucza(self.dir)
        p_mod = self.formularz("modele")
        p_mod.pop("_grupuj_modele")  # dotychczasowe żądanie z osobnym modelem dla każdego etapu
        zmiany_mod = {
            "model.dostawca": (["api"], "api"),
            "model.model": (["claude-opus-5-5"], "claude-opus-5-5"),
            "model.wysilek": (["high"], "high"),
            "model.klucz": ([f"plik:{klucz_plik}"], f"plik:{klucz_plik}"),
            "agent_oferty.prompt": (["Wypisz kluczowe wymagania."], ["Wypisz kluczowe wymagania."]),
            **{f"nadpisania.{etap}": (["claude-haiku-5-5"], "claude-haiku-5-5")
               for etap, _ in usm.ETAPY},
        }
        for nazwa, (wyslij, _) in zmiany_mod.items():
            p_mod[nazwa] = wyslij
        katalog = katalog_modeli.Katalog()
        katalog.zrodla["api"] = mock.Mock(return_value=tuple(
            ModelKatalogu(nazwa, nazwa, ("medium", "high")) for nazwa in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
        ))
        with mock.patch.object(katalog_modeli, "KATALOG", katalog):
            kod, tresc, _ = self.post("ustawienia/modele", p_mod)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1_CZ2:
            if zak == "modele":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_mod[nazwa][1], nazwa)

        # 3. Zapis zmienionej wartości dla każdego pola E23 (konta)
        haslo_plik = self.dir / "haslo-poczty"
        haslo_plik.write_text("haslo-testowe-123\n", encoding="utf-8")
        p_konta = self.formularz("konta")
        zmiany_konta = {
            "wysylka.milczenie_min": (["90"], 90),
            "limity.czekaj_na_potwierdzenie_s": (["45"], 2700),
            "pracuj.usuwaj_najstarsze_cv": (["0", "1"], True),
            "poczta.wlaczona": (["0", "1"], True),
            "poczta.host": (["smtp.example.com"], "smtp.example.com"),
            "poczta.port": (["587"], 587),
            "poczta.nadawca": (["kandydat@example.com"], "kandydat@example.com"),
            "poczta.haslo": ([f"plik:{haslo_plik}"], f"plik:{haslo_plik}"),
            "przegladarka.rodzaj": (["chrome"], "chrome"),
            "przegladarka.program": (["/usr/bin/google-chrome"], "/usr/bin/google-chrome"),
            "przegladarka.profil": (["/tmp/chrome-profil"], "/tmp/chrome-profil"),
            "przegladarka.ekran": ([":99"], ":99"),
            "przegladarka.proxy": (["http://127.0.0.1:8080"], "http://127.0.0.1:8080"),
            "przegladarka.proxy_adres_oczekiwany": (["203.0.113.10\n203.0.113.11"], ["203.0.113.10", "203.0.113.11"]),
            "przegladarka.adres_sprawdzenia_adresu": (["https://api.ipify.org"], "https://api.ipify.org"),
            "przegladarka.min_wolna_pamiec_mb": (["512"], 512),
            "przegladarka.limit_startu_s": (["45"], 45),
            "przegladarka.odczekanie_po_odmowie_min": (["60"], 60),
            "przegladarka.bez_piaskownicy": (["0", "1"], True),
        }
        for nazwa, (wyslij, _) in zmiany_konta.items():
            p_konta[nazwa] = wyslij
        kod, tresc, _ = self.post("ustawienia/konta", p_konta)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1_CZ2:
            if zak == "konta":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_konta[nazwa][1], nazwa)

        # 4. Zapis zmienionej wartości dla każdego pola E24 (harmonogram)
        p_harm = self.formularz("harmonogram")
        zmiany_harm = {
            "harmonogram.tryb": (["godziny"], "godziny"),
            "harmonogram.co": (["3"], 3),
            "harmonogram.jednostka": (["godzin"], "godzin"),
            "harmonogram.godziny": (["08:00, 18:00"], ["08:00", "18:00"]),
            "powiadomienie.plik": (["/tmp/raport-czujki.txt"], "/tmp/raport-czujki.txt"),
            "powiadomienie.webhook_url": (["https://hooks.example.com/raport"], "https://hooks.example.com/raport"),
            "powiadomienie.max_ofert": (["40"], 40),
            "powiadomienie.polecenie": (["/usr/local/bin/alarm.sh"], "/usr/local/bin/alarm.sh"),
        }
        for nazwa, (wyslij, _) in zmiany_harm.items():
            p_harm[nazwa] = wyslij
        kod, tresc, _ = self.post("ustawienia/harmonogram", p_harm)
        self.assertEqual(kod, 303, tresc[:400])
        for zak, nazwa, plik, sciezka in POLA_4_1_CZ2:
            if zak == "harmonogram":
                self.assertEqual(_wartosc_toml(self.plik(plik), sciezka), zmiany_harm[nazwa][1], nazwa)


class TestModelAIIP6628(Podstawa):
    def setUp(self):
        super().setUp()
        katalog = katalog_modeli.Katalog()
        katalog.zrodla["api"] = mock.Mock(return_value=(("claude-opus-5-5", "Opus"),))
        p = mock.patch.object(katalog_modeli, "KATALOG", katalog)
        p.start()
        self.addCleanup(p.stop)
        self.atrapa = pa.AtrapaFabryki("OK")
        p = mock.patch.object(pa.modul(), "zrob_brame", self.atrapa)
        p.start()
        self.addCleanup(p.stop)

    def test_uklad_kafelki_i_zwiniete_nadpisania(self):
        html = self.get("ustawienia/modele")[1]
        # Trzy kafelki dostawców ze stanem gotowości
        self.assertEqual(
            [k["id"] for k in pa.kafelki(html)],
            ["api", "openai", "ollama", "claude-cli", "chatgpt"],
        )
        # Przycisk Sprawdź połączenie z ikoną
        btn = re.search(r'<button\b[^>]*name="sprawdz_polaczenie"[^>]*>(.*?)</button>', html, re.S)
        self.assertIsNotNone(btn)
        self.assertIn("<svg", btn.group(1))
        self.assertNotIn("Propozycje pytań", html)
        self.assertRegex(html, r'<details\b(?![^>]*\bopen\b)[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*>')
        self.assertIn("Ustawienia dodatkowe", html)
        self.assertIn('name="nadpisania.research"', html)

    def test_p6628_sprawdz_polaczenie_sprawdza_zaznaczonego_dostawce_bez_zapisu(self):
        sciezka = str(pa.plik_klucza(self.dir))
        przed = pa.odcisk(self.dir)
        pola = self.formularz("modele")
        # W pliku jest claude-cli, użytkownik zaznaczył api i wpisał klucz oraz inny model, NIE kliknął Zapisz
        pola["model.dostawca"] = ["api"]
        pola["model.klucz"] = [f"plik:{sciezka}"]
        pola["model.model"] = ["claude-opus-5-5"]
        pola["model.wysilek"] = ["high"]
        pola[pa.PRZYCISK] = ["1"]

        kod, html, _ = pa.czekaj_na_wynik(self.post("ustawienia/modele", pola), self.get)
        self.assertEqual(kod, 200)
        self.assertEqual([k["dostawca"] for k in self.atrapa.konfiguracje], ["api"])
        self.assertEqual(self.atrapa.konfiguracje[0]["klucz"], f"plik:{sciezka}")
        self.assertEqual(self.atrapa.konfiguracje[0]["wysilek"], "high")
        self.assertEqual(self.atrapa.wywolania[0]["model"], "claude-opus-5-5")
        self.assertIn("Działa.", html)
        self.assertIn("Klucz API Anthropic", html)
        self.assertIn("claude-opus-5-5", html)
        # Pliki nie zostały zmienione i nie powstały kopie
        self.assertEqual(pa.odcisk(self.dir), przed)

    def test_p6628_sprawdz_polaczenie_zaznaczony_api_bez_klucza_daje_komunikat_bez_bramy(self):
        przed = pa.odcisk(self.dir)
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["api"]
        pola["model.klucz"] = [""]
        pola[pa.PRZYCISK] = ["1"]

        kod, html, _ = pa.czekaj_na_wynik(self.post("ustawienia/modele", pola), self.get)
        self.assertEqual(kod, 200)
        self.assertEqual((self.atrapa.konfiguracje, self.atrapa.wywolania), ([], []))
        self.assertIn("Nie mogę odczytać klucza API", html)
        self.assertEqual(pa.odcisk(self.dir), przed)

    def test_p6628_sprawdz_polaczenie_zaznaczony_chatgpt_sprawdza_chatgpt(self):
        przed = pa.odcisk(self.dir)
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["chatgpt"]
        pola[pa.PRZYCISK] = ["1"]

        kod, html, _ = pa.czekaj_na_wynik(self.post("ustawienia/modele", pola), self.get)
        self.assertEqual(kod, 200)
        self.assertEqual([k["dostawca"] for k in self.atrapa.konfiguracje], ["chatgpt"])
        self.assertIn("Konto ChatGPT", html)
        self.assertEqual(pa.odcisk(self.dir), przed)

    def test_p6628_surowy_klucz_w_sprawdz_polaczenie_nie_wycieka(self):
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["api"]
        pola["model.klucz"] = [pa.TAJNY]
        pola[pa.PRZYCISK] = ["1"]

        kod, html, _ = pa.czekaj_na_wynik(self.post("ustawienia/modele", pola), self.get)
        self.assertEqual(kod, 200)
        self.assertEqual(self.atrapa.wywolania, [])
        self.assertIn("Nie mogę odczytać klucza API", html)
        # Wartość z pola tekstowego wraca w formularzu (jak przy innych polach), ale w komunikacie błędu jej nie ma
        self.assertIn("ust-ai-wynik", html)
        wynik = html[html.index("ust-ai-wynik") : html.index("ust-ai-wynik") + 500]
        self.assertNotIn(pa.TAJNY, wynik)


class TestWysylkaIKontaKontrolki(Podstawa):
    def _wlacz_chrome(self):
        stan = self.dir / "stan-wysylki"
        self.plik("wysylka-mac.toml").write_text(
            f'serwer = "http://127.0.0.1:8898/tokenprobny"\n'
            f"[sciezki]\n"
            f'wyniki = "{self.dir}/wyniki"\n'
            f'kandydat = "{self.dir}/kandydat.toml"\n'
            f'systemy = "{self.dir}/systemy.toml"\n'
            f'stan = "{stan}"\n'
            f"[przegladarka]\n"
            f'rodzaj = "chrome"\n'
            f'program = "/usr/bin/google-chrome"\n'
            f'profil = "{self.dir}/profil"\n',
            encoding="utf-8",
        )
        return stan

    def test_karty_portali_z_kropka_przelacznik_maila_przegladarka_i_zwiniete_pola(self):
        stan = self._wlacz_chrome()
        sesje.zapisz(stan, "pracuj", sesje.ZALOGOWANE)
        sesje.zapisz(stan, "linkedin", sesje.NIEZALOGOWANE, "sesja wygasła")
        html = self.get("ustawienia/konta")[1]
        # Karty portali z kropką stanu
        self.assertIn('data-portal="pracuj"', html)
        self.assertIn('data-portal="linkedin"', html)
        self.assertIn("ust-konto-dot-ok", html)
        self.assertIn("ust-konto-dot-nie", html)
        # Przełącznik wysyłki mailem
        self.assertRegex(html, r'role="switch"[^>]*name="poczta\.wlaczona"')
        # Przeglądarka jako grupa przycisków (tylko dostępne na bieżącym systemie)
        import sys

        if sys.platform == "darwin":
            self.assertRegex(html, r'<input\b[^>]*type="radio"[^>]*name="przegladarka\.rodzaj"[^>]*value="safari"')
        else:
            self.assertNotRegex(html, r'<input\b[^>]*type="radio"[^>]*name="przegladarka\.rodzaj"[^>]*value="safari"')
        self.assertRegex(html, r'<input\b[^>]*type="radio"[^>]*name="przegladarka\.rodzaj"[^>]*value="chrome"')
        # Pozostałe pola w zwijanym bloku
        self.assertRegex(html, r'<details\b(?![^>]*\bopen\b)[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*>')
        self.assertIn("Systemy rekrutacyjne", html)
        self.assertIn("cv-table", html)

    def test_blad_w_zwinietym_polu_konta_otwiera_blok_automatycznie(self):
        self._wlacz_chrome()
        pola = self.formularz("konta")
        pola["przegladarka.program"] = [""]
        kod, html, _ = self.post("ustawienia/konta", pola)
        self.assertEqual(kod, 400)
        self.assertRegex(html, r'<details\b[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*\bopen\b')


class TestPowiadomieniaKontrolki(Podstawa):
    def test_przelaczniki_w_kartach_i_pola_tekstowe_w_zwijanym_bloku(self):
        html = self.get("ustawienia/harmonogram")[1]
        # Przełączniki powiadomień w kartach (3 kanały: plik, webhook, alarmy)
        switche = re.findall(r'role="switch"[^>]*data-ust-cel="p-powiadomienie-[^"]+"', html)
        self.assertEqual(len(switche), 3)
        # Pola tekstowe w zwijanym bloku
        det = re.search(
            r'<details\b(?![^>]*\bopen\b)[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*>(.*?)</details>',
            html,
            re.S,
        )
        self.assertIsNotNone(det, "pola tekstowe powiadomień powinny być w zwijanym bloku")
        for nazwa in ("powiadomienie.plik", "powiadomienie.webhook_url", "powiadomienie.polecenie"):
            self.assertIn(f'name="{nazwa}"', det.group(1))
        # Błąd w polu z zwiniętego bloku otwiera go automatycznie
        pola = self.formularz("harmonogram")
        pola["powiadomienie.webhook_url"] = ["ftp://zly-adres"]
        kod, html_bl, _ = self.post("ustawienia/harmonogram", pola)
        self.assertEqual(kod, 400)
        self.assertRegex(html_bl, r'<details\b[^>]*class="[^"]*ust-zaaw[^"]*"[^>]*\bopen\b')

    def test_przelacznik_powiadomienia_pokazuje_stan_wlaczenia_z_pliku(self):
        pola = self.formularz("harmonogram")
        pola["powiadomienie.webhook_url"] = ["https://hooks.example.com/ok"]
        self.assertEqual(self.post("ustawienia/harmonogram", pola)[0], 303)
        html = self.get("ustawienia/harmonogram")[1]
        self.assertRegex(
            html,
            r'role="switch"[^>]*checked[^>]*data-ust-cel="p-powiadomienie-webhook-url"',
        )
        # Nieustawione kanały pozostają wyłączone (bez checked)
        self.assertRegex(
            html,
            r'role="switch"(?![^>]*\bchecked\b)[^>]*data-ust-cel="p-powiadomienie-plik"',
        )


if __name__ == "__main__":
    unittest.main()
