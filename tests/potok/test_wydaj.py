"""Testy pobierania wydania na serwerze (`potok/wydaj.py`) na prawdziwych tymczasowych repozytoriach git, bez sieci.

UMOWA DLA KODERA:
- `main(argv, stdout=...) -> int`; `argv` = `["--wydanie", KATALOG, "--dziennik", PLIK]` oraz opcjonalnie
  `["--galaz", NAZWA]` (domyślnie `produkcja`), `["--blokada", PLIK_BLOKADY_CYKLU]`, `["--po-wydaniu", POLECENIE, ARG, ...]`.
- `--po-wydaniu` stoi na końcu: wszystko po nim to JEDNO polecenie jako lista argumentów (argparse.REMAINDER),
  uruchamiane bez powłoki, więc znaki `;`, `$`, spacje trafiają do polecenia dosłownie. Kod ≠ 0 polecenia = porażka.
- Kolejność: `git fetch origin` w KATALOGU (nieudany fetch → kod ≠ 0, nic nie zmienione); cel = `origin/<galaz>`.
  HEAD = cel → kod 0, bez wpisu w dzienniku i bez polecenia po wydaniu. Cel nie jest potomkiem HEAD → kod ≠ 0.
  Blokada cyklu zajęta → kod 0, nic nie zmienione. Zmieniony śledzony plik → kod ≠ 0, nic nie zmienione (plik zostaje,
  jak był). Dopiero potem przewinięcie wyłącznie do przodu (fast-forward) do celu.
- Blokada cyklu to ten sam mechanizm co `automat/blokada.py` (`blokada.zajmij(plik)`, czyli `flock` bez czekania);
  wolna albo nieistniejąca blokada nie przeszkadza. Testy zajmują ją prawdziwą funkcją `automat.blokada.zajmij`.
- Dziennik: po udanym przewinięciu i udanym poleceniu po wydaniu DOPISANA (nie nadpisana) jedna linia
  `wdrozono <pełny 40-znakowy commit> <czas ISO 8601>`; czas bez spacji, do odczytania przez `datetime.fromisoformat`.
  Gdy polecenie po wydaniu padnie: linia zaczynająca się od `blad <pełny commit>` (dalej dowolny opis), kod ≠ 0,
  żadnej linii `wdrozono` dla tego commita. Odmowy (niepotomek, brudne drzewo, nieudany fetch) nie dopisują `wdrozono`.

Numery skutków: W01 bez pracy gdy aktualne, W02 cel nie jest potomkiem, W03 zajęta blokada cyklu, W04 brudne drzewo,
W05 przewinięcie i linia `wdrozono`, W06 padające polecenie po wydaniu, W07 nieudane pobranie z origin.
"""

import datetime
import importlib
import re
import shutil
import sys
import unittest

from pomoc_potok import KORZEN, Repozytoria, TestZGitem, commit, git, glowa, uruchom

# Ten sam wzór, którym wspólny konfigurator szuka wydanej wersji w dzienniku (gotowosc.py, `_wydanie`).
RX_KONFIGURATORA = re.compile(r"\bwdrozono\s+([a-f0-9]{7,40})\b")
RX_LINII = re.compile(r"^wdrozono ([a-f0-9]{40}) (\S+)$")
ZAPISZ_ARGUMENT = "import sys, pathlib; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')"


class TestWydaj(TestZGitem):
    def setUp(self):
        super().setUp()
        self.assertTrue((KORZEN / "automat" / "blokada.py").exists())
        self.r = Repozytoria(self)
        self.dziennik = self.r.baza / "dziennik" / "wydania.log"
        self.dziennik.parent.mkdir()
        self.slad = self.r.baza / "slad.txt"

    def wydaj(self, *dodatkowe) -> int:
        return uruchom(
            "wydaj",
            ["--wydanie", self.r.wydanie, "--dziennik", self.dziennik, *dodatkowe],
        )[0]

    def po_wydaniu(self, tekst="uruchomione"):
        return ["--po-wydaniu", sys.executable, "-c", ZAPISZ_ARGUMENT, self.slad, tekst]

    def linie(self) -> list[str]:
        return (
            self.dziennik.read_text(encoding="utf-8").splitlines()
            if self.dziennik.exists()
            else []
        )

    def wdrozone(self) -> list[str]:
        return RX_KONFIGURATORA.findall("\n".join(self.linie()))

    def test_w01_head_rowny_celowi_konczy_bez_pracy(self):
        przed = glowa(self.r.wydanie)
        self.assertEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertEqual(glowa(self.r.wydanie), przed)
        self.assertEqual(self.linie(), [])
        self.assertFalse(
            self.slad.exists(), "bez nowej wersji polecenie po wydaniu nie startuje"
        )

    def test_w05_nowa_wersja_przewiniecie_polecenie_i_linia_wdrozono(self):
        nowy = self.r.wydaj_nowa_wersje()
        self.assertEqual(self.wydaj(*self.po_wydaniu("a; b $HOME")), 0)
        self.assertEqual(glowa(self.r.wydanie), nowy)
        self.assertEqual(
            (self.r.wydanie / "plik.txt").read_text(encoding="utf-8"), "wersja 2\n"
        )
        self.assertEqual(
            self.slad.read_text(encoding="utf-8"),
            "a; b $HOME",
            "polecenie bez powłoki, argumenty dosłownie",
        )
        (linia,) = self.linie()
        dopasowanie = RX_LINII.match(linia)
        self.assertIsNotNone(dopasowanie, f"zła linia dziennika: {linia!r}")
        self.assertEqual(dopasowanie[1], nowy)
        datetime.datetime.fromisoformat(dopasowanie[2].replace("Z", "+00:00"))
        self.assertEqual(
            self.wdrozone(), [nowy], "konfigurator potoku ma znaleźć wydaną wersję"
        )

    def test_w05_dziennik_jest_dopisywany_a_drugie_uruchomienie_nie_dubluje_wpisu(self):
        self.dziennik.write_text("wcześniejszy wpis\n", encoding="utf-8")
        nowy = self.r.wydaj_nowa_wersje()
        self.assertEqual(self.wydaj(), 0)
        self.assertEqual(self.wydaj(), 0)
        linie = self.linie()
        self.assertEqual(linie[0], "wcześniejszy wpis")
        self.assertEqual(self.wdrozone(), [nowy])
        self.assertEqual(len(linie), 2)

    def test_w05_galaz_inna_niz_domyslna(self):
        nowy = self.r.wydaj_nowa_wersje(galaz="wydania")
        self.assertEqual(self.wydaj(), 0)  # domyślna `produkcja` stoi w miejscu
        self.assertEqual(self.wdrozone(), [])
        self.assertEqual(self.wydaj("--galaz", "wydania"), 0)
        self.assertEqual(glowa(self.r.wydanie), nowy)
        self.assertEqual(self.wdrozone(), [nowy])

    def test_w02_rozjechana_historia_cel_nie_jest_potomkiem_odmowa(self):
        self.r.wydaj_nowa_wersje()
        lokalny = commit(self.r.wydanie, "lokalny.txt", "commit zrobiony na serwerze\n")
        self.assertNotEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertEqual(glowa(self.r.wydanie), lokalny)
        self.assertEqual(self.wdrozone(), [])
        self.assertFalse(self.slad.exists())

    def test_w02_galaz_cofnieta_w_origin_odmowa(self):
        stary = glowa(self.r.wydanie)
        nowy = self.r.wydaj_nowa_wersje()
        self.assertEqual(self.wydaj(), 0)
        git(
            self.r.robocze,
            "push",
            "-q",
            "--force",
            "origin",
            f"{stary}:refs/heads/produkcja",
        )
        self.assertNotEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertEqual(
            glowa(self.r.wydanie), nowy, "wydanie nie cofa się do starszej wersji"
        )
        self.assertEqual(self.wdrozone(), [nowy])
        self.assertFalse(self.slad.exists())

    def test_w03_zajeta_blokada_cyklu_bez_pracy_a_po_zwolnieniu_wydanie(self):
        przed = glowa(self.r.wydanie)
        nowy = self.r.wydaj_nowa_wersje()
        plik = self.r.baza / "stan" / "cykl.lock"
        zamek = importlib.import_module("automat.blokada").zajmij(plik)
        self.assertIsNotNone(zamek)
        try:
            self.assertEqual(self.wydaj("--blokada", plik, *self.po_wydaniu()), 0)
            self.assertEqual(
                glowa(self.r.wydanie),
                przed,
                "w trakcie cyklu automatu kod się nie zmienia",
            )
            self.assertEqual(self.linie(), [])
            self.assertFalse(self.slad.exists())
        finally:
            zamek.close()
        self.assertEqual(self.wydaj("--blokada", plik, *self.po_wydaniu()), 0)
        self.assertEqual(glowa(self.r.wydanie), nowy)
        self.assertEqual(self.wdrozone(), [nowy])

    def test_w03_blokada_ktorej_nikt_nie_trzyma_nie_wstrzymuje_wydania(self):
        nowy = self.r.wydaj_nowa_wersje()
        self.assertEqual(
            self.wydaj("--blokada", self.r.baza / "nie-ma" / "cykl.lock"), 0
        )
        self.assertEqual(glowa(self.r.wydanie), nowy)

    def test_w04_recznie_zmieniony_sledzony_plik_odmowa_bez_zmian(self):
        przed = glowa(self.r.wydanie)
        self.r.wydaj_nowa_wersje()
        (self.r.wydanie / "plik.txt").write_text("poprawka z ręki\n", encoding="utf-8")
        self.assertNotEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertEqual(glowa(self.r.wydanie), przed)
        self.assertEqual(
            (self.r.wydanie / "plik.txt").read_text(encoding="utf-8"),
            "poprawka z ręki\n",
        )
        self.assertEqual(self.wdrozone(), [])
        self.assertFalse(self.slad.exists())

    def test_w06_padajace_polecenie_po_wydaniu_daje_blad_bez_wdrozono(self):
        nowy = self.r.wydaj_nowa_wersje()
        kod = self.wydaj(
            "--po-wydaniu", sys.executable, "-c", "import sys; sys.exit(3)"
        )
        self.assertNotEqual(kod, 0)
        self.assertEqual(self.wdrozone(), [])
        self.assertTrue(
            any(linia.startswith(f"blad {nowy}") for linia in self.linie()),
            f"brak linii blad <commit> w {self.linie()}",
        )

    def test_w06_polecenie_ktorego_nie_ma_tez_jest_bledem(self):
        nowy = self.r.wydaj_nowa_wersje()
        self.assertNotEqual(
            self.wydaj("--po-wydaniu", str(self.r.baza / "nie-ma-takiego-programu")), 0
        )
        self.assertEqual(self.wdrozone(), [])
        self.assertTrue(any(linia.startswith(f"blad {nowy}") for linia in self.linie()))

    def test_w07_nieudane_pobranie_z_origin_to_blad_a_nie_ciche_nic_do_zrobienia(self):
        przed = glowa(self.r.wydanie)
        self.r.wydaj_nowa_wersje()
        shutil.rmtree(self.r.origin)
        self.assertNotEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertEqual(glowa(self.r.wydanie), przed)
        self.assertEqual(self.wdrozone(), [])
        self.assertFalse(self.slad.exists())

    def test_w07_katalog_wydania_bez_repozytorium_to_blad(self):
        pusty = self.r.baza / "pusty"
        pusty.mkdir()
        kod, _ = uruchom("wydaj", ["--wydanie", pusty, "--dziennik", self.dziennik])
        self.assertNotEqual(kod, 0)
        self.assertEqual(self.wdrozone(), [])


if __name__ == "__main__":
    unittest.main()
