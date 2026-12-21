"""Testy zakładki „Agent AI” przez prawdziwy serwer HTTP panelu na kopii wzorów: kafelki dostawców i „Sprawdź połączenie”.

KONTRAKT DLA KODERA (zadanie a00d368c, krok 1). Numery `pN` to punkty pokrycia ze zlecenia, `sN` to punkty strony.
Kontrakt funkcji `sprawdz_polaczenie` stoi w `test_agent_ai_polaczenie.py`; tu reszta.

Lista dostawców: `automat/ustawienia_klucze_modele.py` wystawia `DOSTAWCY_OPIS`, krotkę pozycji, w których pierwsze
trzy pola to (identyfikator, nazwa, zdanie opisu); dalsze pola dowolne. Identyfikatory pokrywają dokładnie
`DOSTAWCY` z `vps/model_ustawienia.py`. Nazwy: `claude-cli` = „Abonament Claude”, `api` = „Klucz API Anthropic”.

Zakładka: `ustawienia_klucze.ZAKLADKI[0]` ma adres `modele` i tytuł „Agent AI”; starej nazwy „Modele AI” na stronie nie ma.

Kafelek: jeden element HTML na dostawcę z atrybutami w znaczniku otwierającym:
- `data-dostawca="<identyfikator>"`,
- `data-wybrany="tak"` albo `"nie"` (wybrany = dostawca zapisany w modele.toml; dokładnie jeden „tak”),
- `data-gotowy="tak"` albo `"nie"` (bez pytania modelu: `claude-cli` = program znaleziony regułą
  `vps/model_cli.py:_sciezka_cli`, czyli CLAUDE_BIN, potem ścieżka serwera, potem PATH; `api` = wskazanie
  z `[model].klucz` w pliku daje się odczytać przez `automat.sekret.odczytaj`).
W środku elementu stoją nazwa i zdanie opisu z `DOSTAWCY_OPIS` oraz tekst gotowości (inny dla „tak” i „nie”).
Wybór dalej wysyła pole formularza `model.dostawca` (lista albo pola radio; `pomoc_ustawienia.pola_formularza`
czyta oba). Strona nie zawiera `<script`.

Przycisk: `<button type="submit" name="sprawdz_polaczenie" ...>Sprawdź połączenie</button>` w formularzu zakładki
(nie `<input>`, żeby wysłanie formularza bez kliknięcia nie niosło tego pola).
POST z polem `sprawdz_polaczenie` i dobrym znacznikiem: kod 200, strona zakładki z informacją o sprawdzaniu.
Wynik pojawia się w odświeżanym fragmencie. Sprawdzany jest dostawca z formularza. Żaden plik konfiguracji się nie
zmienia i nie powstaje kopia `.bak-ui-*`. Zły znacznik: 403 bez pytania modelu. Strona woła
`agent_ai_test.sprawdz_polaczenie` bez własnej fabryki, więc testy podmieniają `agent_ai_test.zrob_brame`.
GET nigdy nie tworzy bramy.
Tryb na sucho (serwer z `tylko_odczyt=True`): POST nie tworzy bramy; odpowiedź to albo dzisiejsze 403 „tryb
--na-sucho”, albo 200 ze zdaniem stanu "na_sucho"; w obu przypadkach treść zawiera „na sucho” albo „na-sucho”.
"""

import json
import re
import threading
import time
import unittest
from unittest import mock

import pomoc_agent_ai as pa
import test_strona_ustawienia as tsu
from atrapa_bramy import BladModelu

from automat import ustawienia_klucze as uk


class Strona(tsu.Podstawa):
    """Serwer panelu z bramą podmienioną na atrapę (w `self.atrapa`)."""

    odpowiedz = "OK"

    def setUp(self):
        super().setUp()
        from automat import katalog_modeli

        katalog = katalog_modeli.Katalog()
        katalog.zrodla["api"] = mock.Mock(return_value=(("claude-sonnet-5-5", "Sonnet"),))
        p = mock.patch.object(katalog_modeli, "KATALOG", katalog)
        p.start()
        self.addCleanup(p.stop)
        self.atrapa = pa.AtrapaFabryki(self.odpowiedz)
        p = mock.patch.object(pa.modul(), "zrob_brame", self.atrapa)
        p.start()
        self.addCleanup(p.stop)

    def strona(self) -> str:
        kod, html, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        return html

    def kliknij(self, czekaj=True, **zmiany):
        """POST „Sprawdź połączenie” z formularzem takim, jaki pokazała strona (plus ewentualne zmiany pól)."""
        pola = self.formularz("modele")
        pola.update({k.replace("__", "."): [v] for k, v in zmiany.items()})
        pola[pa.PRZYCISK] = ["1"]
        odpowiedz = self.post("ustawienia/modele", pola)
        return pa.czekaj_na_wynik(odpowiedz, self.get) if czekaj else odpowiedz

    def na_api(self) -> str:
        sciezka = str(pa.plik_klucza(self.dir))
        pa.ustaw_modele(self.dir, dostawca="api", klucz=f"plik:{sciezka}")
        return sciezka


class TestListaDostawcow(unittest.TestCase):
    def test_s2_opisy_pokrywaja_dokladnie_dostawcow_bramy(self):
        import model_ustawienia  # noqa: PLC0415 — katalog vps na ścieżce stawia `automat.konfiguracja`

        opisy = pa.opisy()
        from automat import ustawienia_klucze_modele as ukm  # noqa: PLC0415

        self.assertEqual(
            len(ukm.DOSTAWCY_OPIS), len(opisy), "identyfikator dostawcy powtórzony"
        )
        self.assertEqual(set(opisy), set(model_ustawienia.DOSTAWCY))
        for nazwa, zdanie in opisy.values():
            self.assertTrue(nazwa.strip() and zdanie.strip())
        self.assertEqual(opisy["claude-cli"][0], "Abonament Claude")
        self.assertEqual(opisy["api"][0], "Klucz API Anthropic")


class TestZakladka(Strona):
    def test_s1_zakladka_modele_nazywa_sie_agent_ai_i_jest_czwarta(self):
        html = self.strona()
        nav = re.search(
            r'<nav\b[^>]*aria-label="Grupy ustawień"[^>]*>(.*?)</nav>', html, re.S
        )
        self.assertIsNotNone(nav)
        aktywny = re.search(
            r'<a\b[^>]*href="ustawienia/modele"[^>]*aria-current="page"[^>]*>(.*?)</a>',
            nav.group(1),
            re.S,
        )
        self.assertIsNotNone(aktywny)
        self.assertEqual(re.findall(r'data-group-id="([^"]+)"', nav.group(1))[3], "modele")
        self.assertIn("Agent AI", aktywny.group(1))
        self.assertNotIn("Modele AI", html)
        self.assertIn("Dostawca modeli AI", html)

    def test_s2_kafelek_na_kazdego_dostawce_z_nazwa_i_opisem_dokladnie_jeden_wybrany(
        self,
    ):
        opisy = pa.opisy()
        html = self.strona()
        self.assertEqual(sorted(k["id"] for k in pa.kafelki(html)), sorted(opisy))
        for dostawca, (nazwa, zdanie) in opisy.items():
            k = pa.kafelek(html, dostawca)
            self.assertIn("Anthropic (Claude)" if dostawca == "api" else nazwa, k["tekst"])
            self.assertIn(zdanie, k["atrybuty"].get("data-tooltip", ""))
            self.assertIn(k["atrybuty"].get("data-gotowy"), ("tak", "nie"))
        wybrane = [
            k["id"]
            for k in pa.kafelki(html)
            if k["atrybuty"].get("data-wybrany") == "tak"
        ]
        self.assertEqual(wybrane, ["claude-cli"])
        self.assertEqual(self.formularz("modele")["model.dostawca"], ["claude-cli"])
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html)

    def test_s2_wybrany_kafelek_idzie_za_plikiem(self):
        self.na_api()
        html = self.strona()
        wybrane = [
            k["id"]
            for k in pa.kafelki(html)
            if k["atrybuty"].get("data-wybrany") == "tak"
        ]
        self.assertEqual(wybrane, ["api"])
        self.assertEqual(
            pa.kafelek(html, "claude-cli")["atrybuty"].get("data-wybrany"), "nie"
        )
        self.assertEqual(self.formularz("modele")["model.dostawca"], ["api"])

    def test_s3_przycisk_sprawdz_polaczenie_jest_przyciskiem_formularza(self):
        html = self.strona()
        m = re.search(
            r'<button\b[^>]*\bname="sprawdz_polaczenie"[^>]*>(.*?)</button>', html, re.S
        )
        self.assertIsNotNone(m, "brak przycisku name=sprawdz_polaczenie")
        self.assertIn("Sprawdź połączenie", re.sub(r"<[^>]+>", "", m.group(1)))
        self.assertGreater(  # przycisk stoi wewnątrz formularza zakładki
            html.rfind("<form", 0, m.start()), html.rfind("</form>", 0, m.start())
        )
        self.assertNotIn(
            pa.PRZYCISK, self.formularz("modele")
        )  # „Zapisz” bez kliknięcia nie sprawdza połączenia
        self.assertEqual(self.atrapa.konfiguracje, [])

    def test_p9_brak_programu_claude_widac_na_kafelku_abonamentu_bez_pytania_modelu(
        self,
    ):
        pa.bez_programu(self, self.dir)
        brak = pa.kafelek(self.strona(), "claude-cli")
        self.assertEqual(brak["atrybuty"].get("data-gotowy"), "nie")
        pa.z_programem(self.dir)
        jest = pa.kafelek(self.strona(), "claude-cli")
        self.assertEqual(jest["atrybuty"].get("data-gotowy"), "tak")
        self.assertNotEqual(
            brak["tekst"], jest["tekst"]
        )  # człowiek widzi różnicę, nie tylko atrybut
        self.assertEqual((self.atrapa.konfiguracje, self.atrapa.wywolania), ([], []))

    def test_p9_brak_klucza_widac_na_kafelku_klucza_api_bez_pytania_modelu(self):
        teksty = {}
        self.assertEqual(
            pa.kafelek(self.strona(), "api")["atrybuty"].get("data-gotowy"), "nie"
        )  # wskazanie puste
        sciezka = self.na_api()
        html = self.strona()
        teksty["tak"] = pa.kafelek(html, "api")
        self.assertEqual(teksty["tak"]["atrybuty"].get("data-gotowy"), "tak")
        self.assertNotIn(pa.TAJNY, html)
        pa.ustaw_modele(
            self.dir, klucz=f"plik:{sciezka}-nie-ma"
        )  # wskazanie nieczytelne
        teksty["nie"] = pa.kafelek(self.strona(), "api")
        self.assertEqual(teksty["nie"]["atrybuty"].get("data-gotowy"), "nie")
        self.assertNotEqual(teksty["tak"]["tekst"], teksty["nie"]["tekst"])
        self.assertEqual((self.atrapa.konfiguracje, self.atrapa.wywolania), ([], []))


class TestSprawdzPolaczenie(Strona):
    def test_post_wraca_przed_wynikiem_i_fragment_pokazuje_wynik(self):
        zwolnij = threading.Event()

        def powolne(*args, **kwargs):
            zwolnij.wait(3)
            return pa.modul().Wynik("dziala", "Połączenie działa")

        with mock.patch.object(pa.modul(), "sprawdz_polaczenie", side_effect=powolne):
            start = time.monotonic()
            try:
                kod, html, _ = self.kliknij(czekaj=False)
                self.assertLess(time.monotonic() - start, 2)
                self.assertEqual(kod, 200)
                self.assertIn("Sprawdzam połączenie…", html)
                adres = re.search(r'data-odswiez="(fragment/polaczenie/[^"]+)"', html)[1]
                self.assertTrue(json.loads(self.get(adres)[1])["dalej"])
            finally:
                zwolnij.set()
            for _ in range(100):
                dane = json.loads(self.get(adres)[1])
                if not dane["dalej"]:
                    break
                time.sleep(0.01)
            self.assertFalse(dane["dalej"])
            self.assertIn("Połączenie działa", dane["html"])

    def test_po_90_s_fragment_pokazuje_przycisk_ponowienia(self):
        from automat import ustawienia_modele, ustawienia_polaczenie

        zwolnij = threading.Event()
        rozpoczeto = threading.Event()

        def powolne(*args, **kwargs):
            rozpoczeto.set()
            zwolnij.wait(3)
            return pa.modul().Wynik("dziala", "Połączenie działa")

        with (
            mock.patch.object(ustawienia_polaczenie, "monotonic", return_value=100) as zegar,
            mock.patch.object(ustawienia_modele, "sprawdz_polaczenie", side_effect=powolne),
        ):
            try:
                _, html, _ = self.kliknij(czekaj=False)
                adres = re.search(r'data-odswiez="(fragment/polaczenie/[^"]+)"', html)[1]
                self.assertTrue(rozpoczeto.wait(1))
                zegar.return_value = 189
                self.assertTrue(json.loads(self.get(adres)[1])["dalej"])
                zegar.return_value = 190
                dane = json.loads(self.get(adres)[1])
                self.assertFalse(dane["dalej"])
                self.assertIn("Sprawdzenie nie skończyło się w 90 s", dane["html"])
                self.assertIn('name="sprawdz_polaczenie"', dane["html"])
            finally:
                zwolnij.set()

    def test_p1_klikniecie_pokazuje_zdanie_i_nie_zmienia_zadnego_pliku(self):
        pa.ustaw_modele(self.dir, model="claude-sonnet-5-5")
        przed = pa.odcisk(self.dir)
        self.assertNotIn("odpowiedź po", self.strona())
        kod, html, nag = self.kliknij()
        self.assertEqual(kod, 200)
        self.assertIn("default-src 'none'", nag["Content-Security-Policy"])
        for kawalek in (
            "Działa.",
            "Abonament Claude",
            "claude-sonnet-5-5",
            "odpowiedź po",
        ):
            self.assertIn(kawalek, html)
        self.assertEqual(
            len(pa.kafelki(html)), len(pa.opisy())
        )  # wynik stoi na stronie zakładki
        self.assertEqual(len(self.atrapa.wywolania), 1)
        self.assertEqual(pa.odcisk(self.dir), przed)

    def test_p6_sprawdzany_jest_dostawca_zaznaczony_w_formularzu_bez_zapisu(self):
        sciezka = str(pa.plik_klucza(self.dir))
        przed = pa.odcisk(self.dir)
        kod, html, _ = self.kliknij(
            model__dostawca="api",
            model__klucz=f"plik:{sciezka}",
            model__model="claude-opus-5-5",
        )
        self.assertEqual(kod, 200)
        self.assertEqual(
            [k["dostawca"] for k in self.atrapa.konfiguracje], ["api"]
        )
        self.assertEqual(self.atrapa.wywolania[0]["model"], "claude-opus-5-5")
        self.assertIn("Klucz API Anthropic", html)
        self.assertEqual(pa.odcisk(self.dir), przed)

    def test_s3_zly_znacznik_to_403_bez_pytania_modelu(self):
        kod, _, _ = self.kliknij(znacznik="zly")
        self.assertEqual(kod, 403)
        self.assertEqual((self.atrapa.konfiguracje, self.atrapa.wywolania), ([], []))


class TestOdmowaNaStronie(Strona):
    odpowiedz = BladModelu(pa.LIMIT)

    def test_p2_limit_dostawcy_widac_na_stronie_zwyklym_zdaniem(self):
        self.na_api()
        przed = pa.odcisk(self.dir)
        self.assertNotIn("skończył się limit", self.strona())
        kod, html, _ = self.kliknij()
        self.assertEqual(kod, 200)
        self.assertIn("skończył się limit", html)
        self.assertIn("nie oceni ofert", html)
        self.assertNotIn("Traceback", html)
        self.assertNotIn("Działa.", html)
        self.assertEqual(pa.odcisk(self.dir), przed)


class TestSekretNaStronie(Strona):
    def test_p5_klucz_i_sciezka_z_bledu_dostawcy_nie_trafiaja_do_html(self):
        sciezka = self.na_api()
        self.atrapa.odpowiedz = BladModelu(
            f"API 500: znak-bledu, odrzucono {pa.TAJNY} z pliku {sciezka}"
        )
        ile_przed = self.strona().count(
            sciezka
        )  # samo wskazanie stoi w polu „Skąd wziąć klucz API”
        kod, html, _ = self.kliknij()
        self.assertEqual(kod, 200)
        self.assertIn("znak-bledu", html)  # komunikat dostawcy doszedł na stronę
        self.assertNotIn(pa.TAJNY, html)
        # Wskazanie pozostaje wyłącznie w polu wejściowym formularza.
        self.assertEqual(html.count(f'value="plik:{sciezka}"'), ile_przed)
        self.assertEqual(html.count(sciezka), ile_przed)


class TestNaSuchoNaStronie(Strona):
    tylko_odczyt = True

    def test_p7_w_trybie_na_sucho_klikniecie_nie_pyta_modelu_i_mowi_to_wprost(self):
        przed = pa.odcisk(self.dir)
        kod, tresc, _ = self.kliknij()
        self.assertIn(kod, (200, 403))
        self.assertRegex(tresc.lower(), r"na[ -]sucho")
        self.assertNotIn("Działa.", tresc)
        self.assertEqual((self.atrapa.konfiguracje, self.atrapa.wywolania), ([], []))
        self.assertEqual(pa.odcisk(self.dir), przed)


if __name__ == "__main__":
    unittest.main()
