"""Repozytorium bez starej bazy faktów (cv-match-149, D-2026-12-11-04).

Poza `docs/archiwum/`, `wyniki/` i `dane/` żaden plik .py/.md/.toml/.sh/.json nie odwołuje się do
starego pliku bazowego CV, a skrypty, które system nadal woła, czytają bazę faktów (`baza-nowa/`)
tą samą funkcją co pisanie CV (`automat.baza_tekst.wczytaj`). Wzorce są składane z kawałków,
żeby ten plik sam nie wpadał w wyszukiwanie.
"""

from __future__ import annotations

import re
import unittest

import pomoc

KORZEN = pomoc.KORZEN
WZORZEC = re.compile(
    "|".join(
        (
            "cv-bazowe" + "-wlasciciel",
            "cv_" + "bazowe",
            "CV_MATCH_" + "CV_BAZOWE",
            "baza_" + "stara",
            "ROZJAZD" + " BAZ",
        )
    )
)
ROZSZERZENIA = {".py", ".md", ".toml", ".sh", ".json"}
POMIJANE = ("docs/archiwum/", "wyniki/", "dane/", ".git/")
# Skrypty, które system woła (usługi VPS, wdrożenie) i które czytają bazę faktów.
UZYWANE_CZYTAJACE_BAZE = ("bin/baza_faktow.py", "odsiew/ustawienia.py")
# Jednorazowe narzędzia migracji starej bazy, których nic w systemie nie woła.
USUNIETE = (
    "bin/rejestr_wspolne.py",
    "bin/zloz-kompetencje.py",
    "bin/paruj-duplikaty-jev.py",
    "bin/obowiazuje.py",
    "bin/fakt.py",
    "bin/deklaracje-do-teczek.py",
    "bin/rejestr-manifest.py",
    "bin/co-obowiazuje.py",
    "bin/zloz-stos-tematu.py",
    "bin/sortuj-baze-jev.py",
    "bin/etap4-dobor.py",
    "bin/rozbij-baze.py",
)


def _pliki():
    for sciezka in KORZEN.rglob("*"):
        if not sciezka.is_file() or sciezka.suffix not in ROZSZERZENIA:
            continue
        wzgl = sciezka.relative_to(KORZEN).as_posix()
        if wzgl.startswith(POMIJANE):
            continue
        yield wzgl, sciezka


class TestBezStarejBazy(unittest.TestCase):
    def test_brak_odwolan_do_starej_bazy(self):
        trafienia = []
        for wzgl, sciezka in _pliki():
            try:
                tekst = sciezka.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for nr, linia in enumerate(tekst.splitlines(), 1):
                if WZORZEC.search(linia):
                    trafienia.append(f"{wzgl}:{nr}")
        self.assertEqual(trafienia, [])

    def test_narzedzia_migracji_usuniete(self):
        for wzgl in USUNIETE:
            with self.subTest(plik=wzgl):
                self.assertFalse((KORZEN / wzgl).exists())

    def test_uzywane_skrypty_czytaja_baze_faktow(self):
        for wzgl in UZYWANE_CZYTAJACE_BAZE:
            with self.subTest(plik=wzgl):
                tekst = (KORZEN / wzgl).read_text(encoding="utf-8")
                self.assertRegex(tekst, r"from automat import [^\n]*baza_tekst")
                self.assertIn("baza_tekst.wczytaj(", tekst)


if __name__ == "__main__":
    unittest.main()
