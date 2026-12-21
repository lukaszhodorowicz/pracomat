"""Testy wskaźnika cyklu w pasku panelu: trwa (blokada z PID i numerem cyklu), gotowe, martwa blokada, brak danych."""

import contextlib
import datetime
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
import pomoc_panel
from pomoc_serwer import get_w_pamieci
from automat import blokada, cykl, dziennik, harmonogram, strona_cykl

TOKEN = "tajny-token-strony-testowy-01"
START = "2026-11-08T13:00:03+00:00"  # w Warszawie (zimą +1) 14:00
KONIEC = "2026-11-08T13:12:40+00:00"  # 14:12


class Podstawa(unittest.TestCase):
    def uruchom(self, wiersze=(), blokada_pid=None):
        """Panel na atrapie stan.db; `wiersze` to (cykl, czas, krok, uwagi) wpisane do tabeli `cykle`."""
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, s, _ = pomoc_panel.swiat(self.kat)
        s.db.execute(
            "DELETE FROM cykle"
        )  # swiat() zasiewa własne cykle; tu chcemy czystą tabelę
        s.db.commit()
        for c, czas, krok, uwagi in wiersze:
            dziennik.zapisz_krok(
                s.db,
                {"cykl": c, "czas": czas, "krok": krok, "status": "ok", "uwagi": uwagi},
            )
        s.zamknij()
        if blokada_pid is not None:
            (self.kat / "cykl.lock").write_text(
                f"{blokada_pid}\n{START}\n", encoding="utf-8"
            )

    def strona(self):
        kod, naglowki, tresc = get_w_pamieci(self.kon, f"/{TOKEN}/")
        self.assertEqual(kod, 200)
        return tresc.decode(), naglowki["Content-Security-Policy"]


class TestWskaznikCyklu(Podstawa):
    def test_cykl_trwa_pokazuje_krok_i_godzine_startu_oraz_odswieza_pasek_bez_przeladowania(self):
        self.uruchom(
            [(START, START, "czujka", "nowych ofert: 7"), (START, START, "odsiew", "")],
            blokada_pid=os.getpid(),
        )
        h, csp = self.strona()
        self.assertIn("Pobrane 7, sprawdzone 0, z procentem 0, od 14:00", h)
        self.assertNotIn("krok 3 z", h)
        self.assertEqual(len(cykl.KROKI), 10)
        self.assertEqual(cykl.KROKI[2], "pytania_trybu")
        self.assertEqual(cykl.KROKI[3], "kanal")
        self.assertNotIn("http-equiv", h)  # strona nie przeładowuje się w całości (kasowało wpisane dane)
        self.assertIn('data-odswiez="fragment/pasek" data-co="60"', h)
        self.assertIn('<script src="panel.js" defer></script>', h)
        self.assertEqual(h.count("<script"), 1, "jedyny skrypt to panel.js, nic wpisanego w stronę")
        self.assertNotIn("następne", h)
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'self'", csp)  # tylko skrypt z tego serwera
        self.assertIn("connect-src 'self'", csp)  # zapytania tylko do tego serwera

    def test_cykl_zakonczony_pokazuje_godzine_i_liczbe_ofert_bez_odswiezania(self):
        self.uruchom(
            [(START, START, "czujka", "nowych ofert: 3"), (START, KONIEC, "koniec", "")]
        )
        h, _ = self.strona()
        self.assertRegex(h, r"Ostatnie: [^<]*14:12 • Kolejne:")
        self.assertNotIn('http-equiv="refresh"', h)
        self.assertNotIn("Szukam teraz", h)

    def test_martwa_blokada_to_cykl_nie_trwa(self):
        martwy = subprocess.run(
            [sys.executable, "-c", "import os;print(os.getpid())"],
            capture_output=True,
            text=True,
        )
        self.uruchom(
            [
                (START, START, "czujka", "nowych ofert: 1"),
                (START, KONIEC, "koniec", ""),
            ],
            blokada_pid=int(martwy.stdout),
        )
        h, _ = self.strona()
        self.assertNotIn("Szukam teraz", h)
        self.assertRegex(h, r"Ostatnie: [^<]*14:12 • Kolejne:")

    def test_brak_danych_nie_dopisuje_wskaznika(self):
        self.uruchom()
        h, _ = self.strona()
        self.assertNotIn("Szukam teraz", h)
        self.assertNotIn("Gotowe o", h)
        self.assertIn("Ostatnie: brak • Kolejne:", h)


class TestWskaznikKrawedzie(Podstawa):
    def test_pasek_ma_godziny_w_jednej_strefie_gotowe_przed_nastepnym(self):
        self.uruchom(
            [(START, START, "czujka", "nowych ofert: 2"), (START, KONIEC, "koniec", "")]
        )
        teraz = datetime.datetime.fromisoformat(KONIEC)
        with mock.patch.object(harmonogram, "teraz", return_value=teraz):
            h, _ = self.strona()
        self.assertRegex(h, r"Ostatnie: [^<]*14:12 • Kolejne: 15:00")  # 13:00:03 UTC + 60 min = 15:00 w Warszawie

    def test_pid_zywego_procesu_przy_zakonczonym_cyklu_to_cykl_nie_trwa(self):
        self.uruchom(
            [(START, START, "czujka", "nowych ofert: 4"), (START, KONIEC, "koniec", "")],
            blokada_pid=os.getppid(),  # żywy proces, który cyklem nie jest (PID po zabitym cyklu wzięty przez inny)
        )
        h, _ = self.strona()
        self.assertNotIn("Szukam teraz", h)
        self.assertNotIn('http-equiv="refresh"', h)
        self.assertRegex(h, r"Ostatnie: [^<]*14:12 • Kolejne:")


class TestOpisBlokady(unittest.TestCase):
    def test_nieczytelny_plik_blokady_to_brak_opisu_a_nie_wyjatek(self):
        from unittest import mock

        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "odmowa")):
            self.assertIsNone(blokada.opis("/gdziekolwiek/cykl.lock"))
        with tempfile.TemporaryDirectory() as k:
            db = dziennik.otworz(Path(k) / "stan.db")
            with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "odmowa")):
                self.assertIsNone(strona_cykl.wskaznik(db, k))
            db.close()

    def test_opisz_i_odczyt_a_po_wyczyszczeniu_nic(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "cykl.lock"
            z = blokada.zajmij(plik)
            blokada.opisz(z, "cykl-1")
            import os

            self.assertEqual(blokada.opis(plik), (os.getpid(), "cykl-1"))
            blokada.opisz(z, "")
            self.assertIsNone(blokada.opis(plik))
            z.close()

    def test_godzina_w_strefie_warszawskiej_i_zepsuty_zapis(self):
        self.assertEqual(
            strona_cykl.godzina("2026-07-01T10:30:00+00:00"), "12:30"
        )  # lato +2
        self.assertEqual(strona_cykl.godzina("śmieci"), "")


class TestWpisCykluDoBlokady(unittest.TestCase):
    """`cykl.main` wpisuje do `cykl.lock` PID i numer cyklu na czas biegu, czyści po nim i nie wpisuje na sucho."""

    def setUp(self):
        from test_cykl import TOML, Pracownik
        from pomoc import KORZEN

        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        (self.kat / "automat.toml").write_text(TOML.format(kat=self.kat), encoding="utf-8")
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml")
        (self.kat / "czujka.toml").write_text("", encoding="utf-8")
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")
        self.zamek = self.kat / "stan" / "cykl.lock"
        test = self

        class Podglad(Pracownik):
            def __call__(self, arg):
                test.w_biegu.append(blokada.opis(test.zamek))
                return super().__call__(arg)

        self.w_biegu = []
        self.praca = Podglad()

    def main(self, *flagi):
        with mock.patch.object(cykl, "podproces", self.praca), mock.patch.object(
            cykl, "pula_do_triazu", lambda kon, dni: {}
        ), contextlib.redirect_stdout(io.StringIO()):
            return cykl.main(["--config", str(self.kat / "automat.toml"), *flagi])

    def test_w_biegu_pid_i_numer_cyklu_a_po_biegu_pusto(self):
        self.assertEqual(self.main(), 0)
        pid, numer = self.w_biegu[0]
        self.assertEqual(pid, os.getpid())
        self.assertRegex(numer, r"^\d{4}-\d\d-\d\dT")
        self.assertTrue(all(w == (pid, numer) for w in self.w_biegu))
        self.assertIsNone(blokada.opis(self.zamek))

    def test_na_sucho_niczego_nie_wpisuje(self):
        self.assertEqual(self.main("--na-sucho"), 0)
        self.assertTrue(self.w_biegu)
        self.assertEqual(set(self.w_biegu), {None})


if __name__ == "__main__":
    unittest.main()
