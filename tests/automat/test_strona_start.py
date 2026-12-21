"""Testy kreatora `/start` przez prawdziwy serwer HTTP na świeżej instalacji (`automat.instaluj`) w katalogu tymczasowym.

POST-y odtwarzają to, co wyśle przeglądarka (pola formularza z HTML-a strony plus zmiany). Po przejściu kroków 1-4 i 6
sześć plików TOML ma przejść przez czytniki programu, a w żadnym nie może być surowego klucza API.
"""

import contextlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu
import tomllib
from atrapa_procesu import proces

from automat import instaluj, konfiguracja, serwer_strony, stan, start_harmonogram, start_zapis, strona, strona_start
from automat import start_polaczenie as sp
from automat import start_proba as proba
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import start_stan as ss
from automat.konfiguracja import modele_plik
from automat.strona_widok import Widok
from czujka import konfiguracja as czujka_konfiguracja
from pomoc_serwer import uruchom_w_tle, zadanie_w_pamieci

KLUCZ_API = "sk-ant-test-0123456789abcdefghijklmnopqrstuvwxyz"
DANE_KROKU_1 = {
    "imie": "Maria",
    "nazwisko": "Żółć",
    "email": "maria@example.com",
    "telefon": "",
    "linkedin": "",
    "kraj": "Polska",
}
STANOWISKA = "Specjalistka ds. marketingu\nSpecjalistka ds. e-mail marketingu"


class Podstawa(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dom = Path(t.name).resolve()
        p = mock.patch.dict(os.environ, {"HOME": str(self.dom)})
        p.start()
        self.addCleanup(p.stop)
        self.config = self.dom / "config"
        with contextlib.redirect_stdout(io.StringIO()):
            instaluj.main(
                ["--katalog-config", str(self.config), "--bez-serwera", "--port", "0"]
            )
        self.kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        ss.oznacz(self.kon, ss.POWITANIE)  # sprawdzenia instalacji (krok powitalny) ma test_start_kroki.py
        self.baza = f"/{self.kon['strona.token']}"
        self._serwer = None

    @property
    def port(self) -> int:
        """Port prawdziwego serwera tylko dla testów w przeglądarce; pozostałe żądania idą przez obsługę w pamięci."""
        if self._serwer is None:
            self._serwer = serwer_strony.zrob_serwer(self.kon, pu.AtrapaMagazynu(), False)
            uruchom_w_tle(self, self._serwer)
        return self._serwer.server_address[1]

    def zadanie(self, metoda, adres, pola=None):
        """Żądanie przez prawdziwą obsługę tras panelu w procesie testu, bez otwierania portu HTTP."""
        cialo = urllib.parse.urlencode(pola, doseq=True).encode() if pola is not None else b""
        naglowki = {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
        return zadanie_w_pamieci(self.kon, metoda, f"{self.baza}/{adres}", cialo, naglowki, pu.AtrapaMagazynu())

    def get(self, adres):
        return self.zadanie("GET", adres)

    def formularz(self, adres):
        """Pola formularza kroku tak, jak wysłałaby je przeglądarka bez zmian."""
        kod, html, _ = self.get(adres)
        self.assertEqual(kod, 200, adres)
        return pu.pola_formularza(html)

    def wyslij(self, n, **zmiany):
        """POST kroku; przy kroku 3 wybrana droga ma już udaną próbną odpowiedź (warunek „Dalej” sprawdza test_start_kroki.py)."""
        if n == 3 and "model__dostawca" in zmiany:  # przy kluczu API próba dotyczy klucza z formularza albo zapisanego
            klucz = sp.odcisk(zmiany.get("klucz_api", "")) or sp.odcisk_zapisanego(self.kon)
            ss.zapisz_polaczenie(self.kon, zmiany["model__dostawca"], "Działa.", klucz if zmiany["model__dostawca"] == "api" else "")
        pola = self.formularz(f"start/{n}")
        for nazwa, wartosc in zmiany.items():
            pola[nazwa.replace("__", ".")] = [wartosc]
        return self.zadanie("POST", f"start/{n}", pola)

    def plik(self, nazwa):
        return self.config / nazwa

    def toml(self, nazwa):
        return tomllib.loads(self.plik(nazwa).read_text(encoding="utf-8"))

    def krok1(self):
        return self.wyslij(1, **DANE_KROKU_1)

    def krok2(self):
        """Skutek zapisanej rozmowy „Czego szukasz”: listy w plikach i zaliczony krok (rozmowę sprawdza test_kreator_rozmowa.py)."""
        self.assertEqual(rz.zapisz(self.kon, {**rs.nowa(), **ROZMOWA}), "")
        ss.oznacz(self.kon, 2)
        return 303, "", {"Location": f"{self.baza}/start/{ss.nastepny(2)}"}


class TestStart(Podstawa):
    def test_start_na_swiezej_instalacji_pokazuje_krok_1(self):
        kod, html, naglowki = self.get("start")
        self.assertEqual(kod, 200)
        self.assertIn("Krok 1 z 7", html)
        self.assertIn('action="start/1"', html)
        self.assertIn("default-src 'none'", naglowki["Content-Security-Policy"])
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html)

    def test_pasek_ma_siedem_krokow_z_odnosnikami(self):
        _, html, _ = self.get("start/1")
        for n in range(1, 8):
            self.assertIn(f'href="start/{n}"', html)

    def test_kazdy_krok_odpowiada_200(self):
        for n in (1, 2, 3, 4, 5, 6, 7):
            self.assertEqual(self.get(f"start/{n}")[0], 200, n)

    def test_nieznany_krok_to_404(self):
        self.assertEqual(self.get("start/9")[0], 404)
        self.assertEqual(self.get("start/8")[0], 404)

    def test_krok_5_to_istniejacy_ekran_wklejenia_cv(self):
        _, html, _ = self.get("start/5")
        self.assertIn("Twoje CV", html)
        self.assertIn('action="start/5"', html)

    def test_puste_cv_w_kreatorze_pokazuje_blad_przy_polu(self):
        _, html, _ = self.get("start/5")
        self.assertIn("novalidate", html)
        self.assertNotIn(">Sprawdź fakty</", html)
        kod, html, _ = self.zadanie("POST", "start/5", {
            "znacznik": re.search(r'name="znacznik" value="([^"]+)"', html)[1],
            "tekst": "  ",
        })
        self.assertEqual(kod, 400)
        self.assertIn('role="alert">Wklej tekst swojego CV.', html)

    def test_krok_7_mozna_pominac(self):
        self.assertIn('href="oferty">Pomiń i przejdź do ofert</a>', self.get("start/7")[1])

    def test_kroki_3_i_6_wykrywaja_claude_z_tego_samego_miejsca(self):
        program = self.dom / "claude"
        program.touch()
        with mock.patch.dict(os.environ, {"CLAUDE_BIN": str(program)}):
            self.assertIn(">Wykryty</span>", self.get("start/3")[1])
            self.assertIn(f"PATH={self.dom}:", start_harmonogram.plik(self.kon, "cv-match-cykl.service"))

    def test_zly_znacznik_formularza_to_403(self):
        pola = self.formularz("start/1")
        pola["znacznik"] = ["zly"]
        self.assertEqual(self.zadanie("POST", "start/1", pola)[0], 403)
        self.assertFalse(self.plik("kandydat.toml").exists())

    def test_post_nieznanego_kroku_to_404(self):
        pola = self.formularz("start/1")
        self.assertEqual(self.zadanie("POST", "start/9", pola)[0], 404)


class TestKrok1(Podstawa):
    def test_poprawny_zapis_zaklada_karte_i_odsyla_do_kroku_modelu(self):
        kod, _, nag = self.krok1()
        self.assertEqual(kod, 303)
        self.assertEqual(nag["Location"], f"{self.baza}/start/3")  # kolejność: dane, model, CV, czego szukasz
        k = self.toml("kandydat.toml")
        self.assertEqual(
            (k["imie"], k["nazwisko"], k["email"], k["kraj"]),
            ("Maria", "Żółć", "maria@example.com", "Polska"),
        )
        self.assertEqual((k["telefon"], k["linkedin"]), ("", ""))

    def test_dane_przykladowej_osoby_nie_zostaja_w_wartosciach(self):
        self.krok1()
        k = self.toml("kandydat.toml")
        self.assertNotIn("stanowiska", k["preferencje"])
        tekst = " ".join(str(v) for v in (k["imie"], k["nazwisko"], k["email"], k["telefon"], k["linkedin"], k["kraj"]))
        for cudze in ("Anna", "Przykładowa", "example.com/in", "000 000 000"):
            self.assertNotIn(cudze, tekst)

    def test_zly_email_to_400_i_nic_nie_powstaje(self):
        kod, html, _ = self.wyslij(1, **{**DANE_KROKU_1, "email": "to-nie-adres"})
        self.assertEqual(kod, 400)
        self.assertIn("adres e-mail", html)
        self.assertIn("to-nie-adres", html)
        self.assertFalse(self.plik("kandydat.toml").exists())

    def test_brak_imienia_to_400(self):
        kod, html, _ = self.wyslij(1, **{**DANE_KROKU_1, "imie": ""})
        self.assertEqual(kod, 400)
        self.assertIn("pole jest wymagane", html)

    def test_po_zapisie_start_prowadzi_do_kroku_modelu(self):
        self.krok1()
        self.assertIn("Krok 2 z 7", self.get("start")[1])
        self.assertIn('action="start/3"', self.get("start")[1])

    def test_krok_zapisany_pokazuje_wpisane_dane(self):
        self.krok1()
        self.assertIn("Maria", self.get("start/1")[1])

    def test_ponowny_zapis_zmienia_wartosc_i_zostawia_komentarze(self):
        self.krok1()
        self.wyslij(1, **{**DANE_KROKU_1, "imie": "Marta"})
        self.assertEqual(self.toml("kandydat.toml")["imie"], "Marta")
        self.assertIn(
            "# Wzór danych kandydata",
            self.plik("kandydat.toml").read_text(encoding="utf-8"),
        )


ROZMOWA = {  # skutek rozmowy „Czego szukasz” (samą rozmowę z atrapą modelu sprawdza test_kreator_rozmowa.py)
    "odpowiedzi": {"tryb": ["zdalna"], "poziom": ["specjalista"], "umowa": ["UoP"], "zagranica": "nie"},
    "propozycja": {
        "linkedin": [{"grupa": "marketing", "stanowiska": STANOWISKA.splitlines()}],
        "pracuj": ["specjalistka ds. marketingu"],
        "zagraniczne": ["marketing specialist"],
        "rdzen": ["marketing*"],
        "pomijam": [{"portal": "justjoin", "powod": "to portal tylko z ofertami IT"}],
    },
}


class TestKrok2(Podstawa):
    def test_krok_2_to_rozmowa_a_nie_formularz_stanowisk(self):
        self.krok1()
        _, html, _ = self.get("start/2")
        self.assertIn('href="start/3"', html)  # bez połączonego modelu rozmowa odsyła do kroku „Model AI”
        self.assertNotIn('name="stanowiska"', html)
        self.assertNotIn('name="portale.', html)

    def test_dalej_bez_zapisanej_rozmowy_odmawia(self):
        self.krok1()
        kod, html, _ = self.wyslij(2)
        self.assertEqual(kod, 409)
        self.assertIn("kliknij „Zapisz” pod podsumowaniem", html)
        self.assertNotIn(2, ss.zrobione(self.kon))


class TestKrok2BezSerwera(unittest.TestCase):
    """Zapis kroków kreatora wywołaniem `strona_start.strona` i zapisu rozmowy, bez serwera HTTP."""

    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dom = Path(t.name).resolve()
        p = mock.patch.dict(os.environ, {"HOME": str(self.dom)})
        p.start()
        self.addCleanup(p.stop)
        self.config = self.dom / "config"
        with contextlib.redirect_stdout(io.StringIO()):
            instaluj.main(["--katalog-config", str(self.config), "--bez-serwera", "--port", "0"])
        self.kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.stan = stan.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.kon["sciezki.wyniki"])
        self.addCleanup(self.stan.zamknij)

    def zapisz(self, n, **zmiany):
        """Pola formularza kroku tak, jak wysłałaby je przeglądarka, ze zmianami; zapis kroku bez błędów."""
        w = Widok(self.kon, self.stan, strona.znacznik(self.kon["strona.token"]), True)
        pola = pu.pola_formularza(strona_start.strona(w, n))
        for nazwa, wartosc in zmiany.items():
            pola[nazwa] = [wartosc]
        self.assertEqual(start_zapis.zapisz(self.kon, n, pola), {})

    def czujka_toml(self):
        return tomllib.loads((self.config / "czujka.toml").read_text(encoding="utf-8"))

    def test_zapis_zmienia_tylko_zlecone_klucze_czujki(self):
        self.zapisz(1, **DANE_KROKU_1)
        przed = self.czujka_toml()
        self.assertEqual(rz.zapisz(self.kon, {**rs.nowa(), **ROZMOWA}), "")
        po = self.czujka_toml()
        self.assertEqual(po["portale"]["pracuj"]["frazy"], ["specjalistka ds. marketingu"])
        self.assertEqual(po["portale"]["linkedin"]["grupy"], {"marketing": STANOWISKA.splitlines()})
        self.assertFalse(po["portale"]["justjoin"]["wlaczony"])
        for klucz in ("http", "magazyn", "powiadomienie", "stan"):
            self.assertEqual(przed[klucz], po[klucz], klucz)
        czujka_konfiguracja.wczytaj(str(self.config / "czujka.toml"))  # czujka czyta zapisane ustawienia


class TestKrok3(Podstawa):
    def test_abonament_claude_zapisuje_dostawce(self):
        kod, _, nag = self.wyslij(3, model__dostawca="claude-cli")
        self.assertEqual((kod, nag["Location"]), (303, f"{self.baza}/start/5"))  # po modelu: Twoje CV
        self.assertEqual(self.toml("modele.toml")["model"]["dostawca"], "claude-cli")

    def test_api_bez_klucza_to_400(self):
        kod, html, _ = self.wyslij(3, model__dostawca="api")
        self.assertEqual(kod, 400)
        self.assertIn("wklej klucz", html)
        self.assertEqual(self.toml("modele.toml")["model"]["dostawca"], "claude-cli")

    def test_zly_klucz_to_400(self):
        kod, _, _ = self.wyslij(
            3, model__dostawca="api", klucz_api="krótki klucz"
        )
        self.assertEqual(kod, 400)

    def test_klucz_laduje_w_pliku_0600_a_w_toml_tylko_wskazanie(self):
        kod, _, _ = self.wyslij(3, model__dostawca="api", klucz_api=KLUCZ_API)
        self.assertEqual(kod, 303)
        plik_klucza = self.dom / ".config" / "cv-match" / "anthropic-key"
        self.assertEqual(plik_klucza.read_text(encoding="utf-8").strip(), KLUCZ_API)
        self.assertEqual(stat.S_IMODE(plik_klucza.stat().st_mode), 0o600)
        modele = self.toml("modele.toml")["model"]
        self.assertEqual(modele["dostawca"], "api")
        self.assertTrue(modele["klucz"].startswith("plik:"))
        self.assertNotIn(
            KLUCZ_API, self.plik("modele.toml").read_text(encoding="utf-8")
        )
        modele_plik.wczytaj(self.plik("modele.toml"))

    def test_klucz_nie_wraca_w_html_ani_po_zapisie_ani_po_bledzie(self):
        _, html_bledu, _ = self.wyslij(
            3, model__dostawca="api", klucz_api="krótki klucz"
        )
        self.assertNotIn("krótki klucz", html_bledu)
        self.wyslij(3, model__dostawca="api", klucz_api=KLUCZ_API)
        self.assertNotIn(KLUCZ_API, self.get("start/3")[1])

    def test_przy_istniejacym_kluczu_nie_trzeba_wklejac_go_drugi_raz(self):
        self.wyslij(3, model__dostawca="api", klucz_api=KLUCZ_API)
        kod, _, _ = self.wyslij(3, model__dostawca="api")
        self.assertEqual(kod, 303)

    def test_powrot_do_abonamentu_zostawia_wskazanie_klucza(self):
        self.wyslij(3, model__dostawca="api", klucz_api=KLUCZ_API)
        self.wyslij(3, model__dostawca="claude-cli")
        modele = self.toml("modele.toml")["model"]
        self.assertEqual(modele["dostawca"], "claude-cli")
        self.assertTrue(modele["klucz"].startswith("plik:"))


class TestKrok4i6(Podstawa):
    def test_pusta_lista_narzedzi_jest_dozwolona(self):
        """Krok 4 jest opcjonalny: „Dalej” z pustą listą zapisuje [] i prowadzi do kroku 6 (Samodzielność)."""
        kod, _, nag = self.wyslij(4, narzedzia_bez_odrzutu="")
        self.assertEqual((kod, nag["Location"]), (303, f"{self.baza}/start/6"))
        self.assertEqual(self.toml("odsiew.toml")["narzedzia_bez_odrzutu"], [])

    def test_lista_narzedzi_zapisuje_sie_i_odblokowuje_odsiew(self):
        kod, _, nag = self.wyslij(4, narzedzia_bez_odrzutu="HubSpot\nKlaviyo")
        self.assertEqual((kod, nag["Location"]), (303, f"{self.baza}/start/6"))
        self.assertEqual(
            self.toml("odsiew.toml")["narzedzia_bez_odrzutu"], ["HubSpot", "Klaviyo"]
        )
        self.assertIn(4, ss.zrobione(self.kon))

    def test_formularz_narzedzi_jest_pusty_dopoki_nic_nie_zapisano(self):
        self.assertEqual(
            self.formularz("start/4")["narzedzia_bez_odrzutu"][0].strip(), ""
        )

    def test_krok_6_zmienia_limit_i_rytm(self):
        kod, _, nag = self.wyslij(6, poziom="1", limit_cv_dziennie="5", harmonogram__co="120")
        self.assertEqual((kod, nag["Location"]), (303, f"{self.baza}/start/7"))
        kon = konfiguracja.wczytaj(str(self.plik("automat.toml")))
        self.assertEqual((kon.poziom, kon["limit_cv_dziennie"], kon["harmonogram.co"]), (1, 5, 120))

    def test_poziom_2_przy_niegotowej_bazie_jest_odrzucony_jak_na_ekranie_ustawien(self):
        przed = self.plik("automat.toml").read_bytes()
        kod, html, _ = self.wyslij(6, poziom="2")
        self.assertEqual(kod, 400)
        self.assertIn("alert", html)
        self.assertEqual(self.plik("automat.toml").read_bytes(), przed)

    def test_poziom_2_przy_gotowej_bazie_zapisuje_sie(self):
        with mock.patch("automat.ustawienia_poziom.bg.blokada_poziomu_2", return_value=""):
            kod, _, _ = self.wyslij(6, poziom="2")
        self.assertEqual(kod, 303)
        self.assertEqual(konfiguracja.wczytaj(str(self.plik("automat.toml"))).poziom, 2)

    def test_krok_6_poza_zakresem_to_400_i_plik_bez_zmian(self):
        przed = self.plik("automat.toml").read_bytes()
        kod, _, _ = self.wyslij(6, limit_cv_dziennie="0")
        self.assertEqual(kod, 400)
        self.assertEqual(self.plik("automat.toml").read_bytes(), przed)

    def test_poziom_3_nie_do_ustawienia_klikiem(self):
        przed = self.plik("automat.toml").read_bytes()
        kod, _, _ = self.wyslij(6, poziom="3")
        self.assertEqual(kod, 400)
        self.assertEqual(self.plik("automat.toml").read_bytes(), przed)


class TestKrok7(Podstawa):
    def poczekaj_na_koniec(self):
        for _ in range(100):
            if not proba.trwa(self.kon):
                return
            time.sleep(0.05)
        self.fail("próba nie skończyła się w 5 s")

    def uruchom(self, kod_wyjscia: int, tresc: str = "wszystko gra"):
        program = f"import sys; print({tresc!r}); sys.exit({kod_wyjscia})"
        with mock.patch.object(
            proba, "polecenie", return_value=[sys.executable, "-c", program]
        ):
            wynik = self.wyslij(7)
            self.poczekaj_na_koniec()
        return wynik

    def setUp(self):
        super().setUp()
        ss.oznacz(self.kon, 2)  # próba rusza dopiero po zapisanej rozmowie „Czego szukasz” (test_kreator_rozmowa.py)

    def test_udana_proba_oznacza_krok_i_pokazuje_sukces(self):
        kod, _, nag = self.uruchom(0)
        self.assertEqual((kod, nag["Location"]), (303, f"{self.baza}/start/7"))
        self.assertEqual(proba.stan(self.kon)["kod"], 0)
        self.assertIn(7, ss.zrobione(self.kon))
        self.assertIn("Próba udała się", self.get("start/7")[1])

    def test_nieudana_proba_pokazuje_kod_i_wydruk(self):
        powod = "strona wymaga logowania, potok formularza 3b"
        self.uruchom(3, f"[19:11:00] strona blad kod=3\n{powod}\n[3b] limit agentów 3b na bieg")
        html = self.get("start/7")[1]
        self.assertIn("Próba nie udała się (kod 3)", html)
        self.assertIn("Aktualizacja panelu: błąd, kod=3", html)
        self.assertIn(powod, html)
        self.assertIn("Ponowne sprawdzenie opisu: limit uruchomień modelu na jedno szukanie", html)
        self.assertNotIn(7, ss.zrobione(self.kon))

    def test_trwajaca_proba_blokuje_druga(self):
        pola = self.formularz("start/7")  # formularz z chwili przed startem próby
        with proces(proba, self.kon):
            self.assertTrue(proba.uruchom(self.kon))
            kod, _, _ = self.zadanie("POST", "start/7", pola)
            html = self.get("start/7")[1]
        self.assertEqual(kod, 409)
        self.assertIn("Próba trwa", html)
        self.assertNotIn('type="submit"', html)

    def test_przerwana_proba_sprzed_godzin_nie_blokuje(self):
        proba._zapisz(self.kon, {"start": "2020-01-01T00:00:00", "koniec": "", "kod": None, "pid": os.getpid()})
        self.assertFalse(proba.trwa(self.kon))

    def test_proba_z_poprzedniego_uruchomienia_strony_nie_blokuje(self):
        proba._zapisz(self.kon, {"start": proba._teraz(), "koniec": "", "kod": None, "pid": os.getpid() + 100000})
        self.assertFalse(proba.trwa(self.kon))

    def test_dwa_naraz_uruchamiaja_dokladnie_jedna_probe(self):
        wyniki, start = [], threading.Barrier(2)

        def klik():
            start.wait()
            wyniki.append(proba.uruchom(self.kon))

        with mock.patch.object(proba, "polecenie", return_value=[sys.executable, "-c", "import time; time.sleep(0.5)"]):
            watki = [threading.Thread(target=klik) for _ in range(2)]
            for w in watki:
                w.start()
            for w in watki:
                w.join()
            self.assertEqual(sorted(wyniki), [False, True])
            self.poczekaj_na_koniec()

    def test_polecenie_proby_jest_na_sucho_i_na_jednym_portalu(self):
        arg = proba.polecenie(self.kon)
        self.assertIn("--na-sucho", arg)
        self.assertEqual(arg[arg.index("--portal") + 1], "himalayas")
        self.assertEqual(arg[arg.index("--config") + 1], str(self.plik("automat.toml")))


class TestCalaDroga(Podstawa):
    """Kroki 1-4 i 6 formularzami: pliki przechodzą przez czytniki programu, a w plikach nie ma surowego klucza API."""

    def test_kroki_zostawiaja_szesc_plikow_przechodzacych_przez_czytniki(self):
        for kod, _, _ in (
            self.krok1(),
            self.krok2(),
            self.wyslij(3, model__dostawca="api", klucz_api=KLUCZ_API),
            self.wyslij(4, narzedzia_bez_odrzutu="HubSpot"),
            self.wyslij(6, poziom="1"),
        ):
            self.assertEqual(kod, 303)
        kon = konfiguracja.wczytaj(str(self.plik("automat.toml")))
        czujka_konfiguracja.wczytaj(str(self.plik("czujka.toml")))
        modele_plik.wczytaj(self.plik("modele.toml"))
        self.assertEqual(
            sorted(p.name for p in self.config.glob("*.toml")),
            [
                "automat.toml",
                "czujka.toml",
                "kandydat.toml",
                "modele.toml",
                "odsiew.toml",
                "systemy.toml",
            ],
        )
        self.assertEqual(self.toml("odsiew.toml")["narzedzia_bez_odrzutu"], ["HubSpot"])
        self.assertTrue(Path(kon["sciezki.kandydat"]).is_file())
        for p in self.config.glob("*.toml"):
            self.assertNotIn(KLUCZ_API, p.read_text(encoding="utf-8"), p.name)
        self.assertTrue(
            re.fullmatch(r"plik:.+", self.toml("modele.toml")["model"]["klucz"])
        )

    def test_start_prowadzi_kolejno_przez_niezrobione_kroki(self):
        kolejnosc = []
        for _ in range(3):
            html = self.get("start")[1]
            kolejnosc.append((re.search(r"Krok (\d) z 7", html).group(1), re.search(r'action="(start/\d)', html).group(1)))
            {"1": self.krok1, "2": lambda: self.wyslij(3, model__dostawca="claude-cli")}.get(kolejnosc[-1][0], lambda: None)()
        self.assertEqual(kolejnosc, [("1", "start/1"), ("2", "start/3"), ("3", "start/5")])

    def test_po_kroku_modelu_start_pokazuje_ekran_cv(self):
        self.krok1()
        self.wyslij(3, model__dostawca="claude-cli")
        self.assertIn("Twoje CV", self.get("start")[1])


class TestPoprawkiPrzegladu(Podstawa):
    """Uwagi krytyka kodu: zepsute pliki, wpis kandydata w automat.toml, wyścigi i zmiana pliku między GET a POST."""

    def test_zepsuty_odsiew_toml_daje_strone_z_komunikatem_a_nie_zerwane_polaczenie(self):
        self.plik("odsiew.toml").write_text("to nie [ toml", encoding="utf-8")
        kod, html, _ = self.get("start/4")
        self.assertEqual(kod, 200)
        self.assertIn("ma błąd", html)

    def test_zepsuta_czujka_toml_daje_strone_z_komunikatem(self):
        self.krok1()
        self.plik("czujka.toml").write_text("to nie [ toml", encoding="utf-8")
        kod, html, _ = self.get("start/2")
        self.assertEqual(kod, 200)
        self.assertIn("ma błąd", html)

    def test_zepsuty_plik_przy_zapisie_to_400_z_komunikatem(self):
        pola = self.formularz("start/4")
        self.plik("odsiew.toml").write_text("to nie [ toml", encoding="utf-8")
        pola["narzedzia_bez_odrzutu"] = ["HubSpot"]
        kod, html, _ = self.zadanie("POST", "start/4", pola)
        self.assertEqual(kod, 400)
        self.assertIn("ma błąd", html)

    def test_krok_1_dopisuje_wskazanie_kandydata_gdy_go_nie_ma_w_automat_toml(self):
        a = self.plik("automat.toml")
        a.write_text(re.sub(r"(?m)^kandydat = .*\n", "", a.read_text(encoding="utf-8")), encoding="utf-8")
        self.assertNotIn("kandydat", konfiguracja.wczytaj(str(a))["sciezki"])
        self.assertEqual(self.krok1()[0], 303)
        wskazany = konfiguracja.wczytaj(str(a))["sciezki"]["kandydat"]
        self.assertEqual(Path(wskazany), self.plik("kandydat.toml"))
        self.assertTrue(Path(wskazany).is_file())

    def test_konflikt_nie_kasuje_karty_zalozonej_przez_inne_zadanie(self):
        def inne_zadanie(plik, wzor):
            plik.write_text(wzor.read_text(encoding="utf-8"), encoding="utf-8")
            return False  # plik założyło już inne żądanie

        with mock.patch("automat.start_zapis.uz.utworz_brakujacy", side_effect=inne_zadanie), mock.patch(
            "automat.start_zapis.uz.zapisz_wiele", side_effect=start_zapis.uz.KonfliktCzasu("x")
        ):
            kod, _, _ = self.krok1()
        self.assertEqual(kod, 400)
        self.assertTrue(self.plik("kandydat.toml").exists())

    def test_nieudany_zapis_po_zalozeniu_karty_usuwa_ja(self):
        with mock.patch("automat.start_zapis.uz.zapisz_wiele", side_effect=start_zapis.uz.BladZapisu("x")):
            kod, _, _ = self.krok1()
        self.assertEqual(kod, 400)
        self.assertFalse(self.plik("kandydat.toml").exists())

    def test_zmiana_pliku_miedzy_pokazaniem_a_zapisem_to_odmowa(self):
        pola = self.formularz("start/6")
        pola["limit_cv_dziennie"] = ["5"]
        a = self.plik("automat.toml")
        przed = a.read_text(encoding="utf-8") + "\n# zmiana z innej karty\n"
        a.write_text(przed, encoding="utf-8")
        kod, html, _ = self.zadanie("POST", "start/6", pola)
        self.assertEqual(kod, 400)
        self.assertIn("zmieniły się", html)
        self.assertEqual(a.read_text(encoding="utf-8"), przed)


class TestStan(Podstawa):
    def test_stan_jest_zapisany_od_razu_i_bez_plikow_tymczasowych(self):
        self.krok1()
        self.assertEqual(json.loads((self.config / ss.NAZWA_PLIKU).read_text(encoding="utf-8"))["zrobione"], [ss.POWITANIE, 1])  # 0 = zaliczone powitanie (setUp)
        self.krok2()
        self.assertEqual(json.loads((self.config / ss.NAZWA_PLIKU).read_text(encoding="utf-8"))["zrobione"], [ss.POWITANIE, 1, 2])
        self.assertEqual(sorted(p.name for p in self.config.glob(".*.tmp")), [])

    def test_uszkodzony_plik_stanu_nie_zrywa_strony(self):
        self.krok1()
        self.krok2()
        (self.config / ss.NAZWA_PLIKU).write_text("{nie json", encoding="utf-8")
        self.assertEqual(self.get("start")[0], 200)


if __name__ == "__main__":
    unittest.main()
