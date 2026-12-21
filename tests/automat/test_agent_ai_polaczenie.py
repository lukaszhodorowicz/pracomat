"""Testy sprawdzania połączenia z dostawcą AI (`automat/agent_ai_test.py`) bez sieci i bez programu `claude`.

KONTRAKT DLA KODERA (zadanie a00d368c, krok 1). Numery `pN` w nazwach testów to punkty pokrycia ze zlecenia.

Moduł `automat/agent_ai_test.py`:
- `sprawdz_polaczenie(kon, brama_fabryka=None, zegar=None, na_sucho=False) -> Wynik`; `Wynik` ma pola `stan` i `zdanie`.
  `stan` to jedno z: "dziala", "limit", "logowanie", "czas", "blad", "zajete", "na_sucho". `zdanie` to gotowe
  zdanie po polsku. Funkcja nigdy nie rzuca: każda awaria (także SystemExit z ustawiania bramy) wraca jako `Wynik`.
- `kon` to `Konfiguracja` panelu. Ustawienia modeli funkcja czyta z pliku modele.toml PRZY KAŻDYM wywołaniu
  (plik: `ustawienia_schemat.sciezki_plikow(kon)["M"]`, odczyt: `modele_plik.wczytaj`), nie z `kon["modele"]`
  wczytanego przy starcie panelu. Zepsuty albo brakujący plik to stan "blad" bez tworzenia bramy.
- `brama_fabryka(modele)` dostaje JEDEN argument: słownik z kluczami co najmniej `dostawca`, `wysilek`, `klucz`
  (jak `modele` w `automat/baza_model.py:brama_z_pliku`) i oddaje obiekt z metodą `zapytaj` o podpisie
  `automat.brama.Brama.zapytaj` oraz atrybutem `BladModelu` (klasa wyjątku dostawcy). `None` oznacza funkcję
  `agent_ai_test.zrob_brame(modele)` (prawdziwa `Brama`), braną z modułu W CHWILI wywołania: testy strony
  podmieniają ją przez `mock.patch.object(agent_ai_test, "zrob_brame", atrapa)`.
- Jedno sprawdzenie = jedna brama i jedno `zapytaj` z `model` = `[model].model` z pliku (model główny, nie
  nadpisanie etapu), `timeout=60`, `prob=1`. Treść pytania i nazwa kroku są dowolne.
- `zegar` to funkcja bez argumentów oddająca sekundy (domyślnie `time.monotonic`); czas w zdaniu to różnica
  odczytu po odpowiedzi i przed pytaniem, w pełnych sekundach („odpowiedź po 3 s”).
- `na_sucho=True` (panel uruchomiony z `--na-sucho`): bez czytania bramy i bez pytania, stan "na_sucho",
  zdanie zawiera słowa „na sucho”.
- Jedno sprawdzenie naraz na proces: gdy inne trwa, kolejne od razu oddaje stan "zajete" (zdanie zawiera
  „już trwa”) i nie tworzy bramy; blokada puszcza także po błędzie.
- Rozpoznanie błędu po komunikacie `BladModelu` (kształty z `vps/model.py`, `vps/model_api.py`, `vps/model_cli.py`):
  429 albo „usage limit” -> "limit"; 401, 403, brak klucza, brak polecenia `claude` -> "logowanie";
  „przekroczył limit czasu” -> "czas"; reszta -> "blad" z najwyżej 200 pierwszymi znakami komunikatu.
- Zdanie nie zawiera wartości klucza z `[model].klucz` ani ścieżki pliku z tego wskazania (maska przed
  przycięciem), także w stanach "logowanie" i "czas".
- Nazwa dostawcy w zdaniu „działa” pochodzi z `ustawienia_klucze_modele.DOSTAWCY_OPIS`.
"""

import threading
import unittest

import pomoc_agent_ai as pa
from atrapa_bramy import BladModelu


class Podstawa(unittest.TestCase):
    def setUp(self):
        pa.przygotuj(self)

    def sprawdz(self, atrapa, **kw):
        w = pa.modul().sprawdz_polaczenie(self.kon, atrapa, pa.zegar(atrapa), **kw)
        self.assertIn(w.stan, pa.STANY)
        self.assertNotIn("Traceback", w.zdanie)
        return w

    def blad(self, komunikat: str):
        """Wynik sprawdzenia, gdy dostawca odmawia podanym komunikatem."""
        return self.sprawdz(pa.AtrapaFabryki(BladModelu(komunikat)))

    def na_api(self) -> str:
        """Plik modeli przestawiony na klucz API z pliku w katalogu testu; zwraca ścieżkę pliku klucza."""
        sciezka = str(pa.plik_klucza(self.dir))
        pa.ustaw_modele(self.dir, dostawca="api", klucz=f"plik:{sciezka}")
        return sciezka


class TestDziala(Podstawa):
    def test_p1_dziala_zdanie_ma_dostawce_model_i_czas_po_jednym_pytaniu(self):
        pa.ustaw_modele(
            self.dir, model="claude-haiku-5-5"
        )  # po starcie panelu: liczy się plik, nie pamięć
        a = pa.AtrapaFabryki("OK")
        w = self.sprawdz(a)
        self.assertEqual(w.stan, "dziala")
        self.assertIn(pa.opisy()["claude-cli"][0], w.zdanie)
        self.assertIn("claude-haiku-5-5", w.zdanie)
        self.assertRegex(w.zdanie, r"\b3 s\b")
        self.assertEqual((len(a.konfiguracje), len(a.wywolania)), (1, 1))
        pytanie = a.wywolania[0]
        self.assertEqual(
            (pytanie["model"], pytanie["timeout"], pytanie["prob"]),
            ("claude-haiku-5-5", 60, 1),
        )
        self.assertTrue(
            str(pytanie["tresc"]).strip(), "pytanie do modelu nie może być puste"
        )

    def test_p1_pytanie_idzie_modelem_glownym_a_nie_nadpisaniem_etapu(self):
        pa.ustaw_modele(self.dir, model="claude-sonnet-5-5", nadpisz_cv=True)
        a = pa.AtrapaFabryki("OK")
        self.assertEqual(self.sprawdz(a).stan, "dziala")
        self.assertEqual(a.wywolania[0]["model"], "claude-sonnet-5-5")

    def test_p6_ustawienia_bramy_sa_czytane_z_pliku_przy_kazdym_sprawdzeniu(self):
        a = pa.AtrapaFabryki("OK")
        self.sprawdz(a)
        self.assertEqual(a.konfiguracje[-1]["dostawca"], "claude-cli")
        sciezka = self.na_api()
        w = self.sprawdz(a)
        self.assertEqual(a.konfiguracje[-1]["dostawca"], "api")
        self.assertEqual(a.konfiguracje[-1]["klucz"], f"plik:{sciezka}")
        self.assertIn("wysilek", a.konfiguracje[-1])
        self.assertIn(pa.opisy()["api"][0], w.zdanie)

    def test_p7_na_sucho_nie_tworzy_bramy_i_nie_pyta(self):
        a = pa.AtrapaFabryki("OK")
        w = self.sprawdz(a, na_sucho=True)
        self.assertEqual(w.stan, "na_sucho")
        self.assertIn("na sucho", w.zdanie.lower())
        self.assertEqual((a.konfiguracje, a.wywolania), ([], []))


class TestOdmowy(Podstawa):
    def test_p2_limit_w_ksztalcie_prawdziwej_odmowy(self):
        self.na_api()
        a = pa.AtrapaFabryki(BladModelu(pa.LIMIT))
        w = self.sprawdz(a)
        self.assertEqual(w.stan, "limit")
        self.assertIn("skończył się limit", w.zdanie)
        self.assertIn("nie oceni ofert", w.zdanie)
        self.assertEqual(len(a.wywolania), 1)  # jedna próba, bez ponawiania po odmowie

    def test_p2_limit_owiniety_komunikatem_bramy_o_probach(self):
        w = self.blad(f"model nie odpowiedział po 1 próbach — {pa.LIMIT}")
        self.assertEqual(w.stan, "limit")

    def test_p3_zly_klucz_brak_klucza_i_brak_programu_to_logowanie(self):
        sciezka = self.na_api()
        przypadki = (
            ("API 401: authentication_error: invalid x-api-key", "klucz"),
            (
                "API 403: permission_error: your API key does not have permission",
                "klucz",
            ),
            ("dostawca api bez klucza: ustaw [model].klucz w modele.toml", "klucz"),
            (f"klucz plik:{sciezka}: pusty albo nie znaleziono", "klucz"),
            (pa.BRAK_PROGRAMU, "claude"),
        )
        for komunikat, slowo in przypadki:
            with self.subTest(komunikat=komunikat[:30]):
                w = self.blad(komunikat)
                self.assertEqual(w.stan, "logowanie")
                self.assertIn(
                    slowo, w.zdanie.lower()
                )  # zdanie mówi, czego dotyczy naprawa
                self.assertNotEqual(
                    w.zdanie.strip(), komunikat
                )  # zdanie dla człowieka, nie surowy błąd
                self.assertGreater(len(w.zdanie), 30)

    def test_p4_limit_czasu_to_stan_czas(self):
        for komunikat in (
            "claude -p przekroczył limit czasu 60s",
            "model nie odpowiedział po 1 próbach — claude -p przekroczył limit czasu 60s",
        ):
            with self.subTest(komunikat=komunikat[:30]):
                self.assertEqual(self.blad(komunikat).stan, "czas")

    def test_p4_inny_blad_to_stan_blad_z_najwyzej_200_znakami_komunikatu(self):
        komunikat = "API 500: " + " ".join(
            f"slowo{i:03d}" for i in range(80)
        )  # ok. 730 znaków, bez powtórzeń
        w = self.blad(komunikat)
        self.assertEqual(w.stan, "blad")
        self.assertIn(komunikat[:150], w.zdanie)
        self.assertNotIn(komunikat[:201], w.zdanie)
        self.assertNotIn(komunikat[230:260], w.zdanie)

    def test_p5_klucz_i_sciezka_pliku_klucza_nie_trafiaja_do_zdania(self):
        sciezka = self.na_api()
        for komunikat in (
            f"API 500: odrzucono {pa.TAJNY} z pliku {sciezka}",  # stan blad
            f"API 401: invalid x-api-key {pa.TAJNY} ({sciezka})",  # stan logowanie
            f"klucz plik:{sciezka}: błąd odczytu (PermissionError)",
            f"{pa.LIMIT} [{pa.TAJNY}]",
        ):
            with self.subTest(komunikat=komunikat[:20]):
                w = self.blad(komunikat)
                self.assertNotEqual(w.stan, "dziala")
                self.assertNotIn(pa.TAJNY, w.zdanie)
                self.assertNotIn(sciezka, w.zdanie)

    def test_p5_klucz_na_granicy_przyciecia_nie_zostaje_w_kawalku(self):
        self.na_api()
        komunikat = (
            "API 500: " + "x" * 180 + pa.TAJNY
        )  # przycięcie przed maską zostawiłoby początek klucza
        w = self.blad(komunikat)
        self.assertEqual(w.stan, "blad")
        self.assertNotIn(pa.TAJNY[:11], w.zdanie)


class TestStraznikNieMozeZadzialac(Podstawa):
    """Sprawdzenie, które nie mogło się odbyć, nigdy nie kończy się stanem „dziala”."""

    def test_p4_zepsuty_plik_modeli_to_blad_bez_tworzenia_bramy(self):
        (self.dir / "modele.toml").write_text("[model\nzepsute", encoding="utf-8")
        a = pa.AtrapaFabryki("OK")
        w = self.sprawdz(a)
        self.assertEqual(w.stan, "blad")
        self.assertEqual((a.konfiguracje, a.wywolania), ([], []))

    def test_p4_brak_pliku_modeli_to_blad_bez_tworzenia_bramy(self):
        (self.dir / "modele.toml").unlink()
        a = pa.AtrapaFabryki("OK")
        self.assertEqual(self.sprawdz(a).stan, "blad")
        self.assertEqual(a.wywolania, [])

    def test_p4_brama_ktora_nie_daje_sie_ustawic_nie_jest_sukcesem(self):
        for wyjatek in (
            SystemExit(
                "BŁĄD KONFIGURACJI: dostawca api wymaga klucza: ustaw [model].klucz w modele.toml"
            ),
            RuntimeError("brama nie wstała"),
            ImportError("No module named 'model'"),
        ):
            with self.subTest(wyjatek=type(wyjatek).__name__):
                a = pa.AtrapaFabryki("OK", blad_fabryki=wyjatek)
                w = self.sprawdz(a)
                self.assertIn(w.stan, ("blad", "logowanie"))
                self.assertEqual(a.wywolania, [])

    def test_p4_nieznany_wyjatek_z_pytania_to_blad(self):
        w = self.sprawdz(pa.AtrapaFabryki(OSError("zerwane połączenie")))
        self.assertEqual(w.stan, "blad")


class TestJednoNaraz(Podstawa):
    def test_p8_drugie_sprawdzenie_w_trakcie_pierwszego_jest_zajete_a_potem_znowu_dziala(
        self,
    ):
        pa.modul()  # brak modułu ma położyć test od razu, nie po czekaniu na wątek
        pierwsza = pa.AtrapaFabryki("OK", czekaj=True)
        wyniki = []
        watek = threading.Thread(
            target=lambda: wyniki.append(self.sprawdz(pierwsza)), daemon=True
        )
        watek.start()
        self.addCleanup(pierwsza.puszczam.set)
        self.assertTrue(
            pierwsza.wszedl.wait(10), "pierwsze sprawdzenie nie doszło do pytania"
        )
        druga = pa.AtrapaFabryki(
            "OK"
        )  # inna brama: blokada jest na proces, nie na obiekt
        w = self.sprawdz(druga)
        self.assertEqual(w.stan, "zajete")
        self.assertIn("już trwa", w.zdanie)
        self.assertEqual((druga.konfiguracje, druga.wywolania), ([], []))
        pierwsza.puszczam.set()
        watek.join(10)
        self.assertFalse(watek.is_alive())
        self.assertEqual([x.stan for x in wyniki], ["dziala"])
        self.assertEqual(self.sprawdz(druga).stan, "dziala")

    def test_p8_blokada_puszcza_po_bledzie_dostawcy(self):
        self.assertEqual(self.blad(pa.LIMIT).stan, "limit")
        self.assertEqual(self.sprawdz(pa.AtrapaFabryki("OK")).stan, "dziala")


if __name__ == "__main__":
    unittest.main()
