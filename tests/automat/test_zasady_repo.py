"""Testy obecności, spójności i kompletności plików zasad projektu (CLAUDE.md, AGENTS.md, README.md)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[2]
PLIKI_ZASAD = (KORZEN / "CLAUDE.md", KORZEN / "AGENTS.md")
README = KORZEN / "README.pl.md"  # wersja publiczna: README.md jest po angielsku

_RX_SEKCJA_ZASADY = re.compile(r"^##\s+[123]\.\s+.+$", re.MULTILINE)
_RX_SCIEZKA = re.compile(r"`((?:automat|czujka|odsiew|tests|\.github)/[^`\s]+)`")


class TestZasadyRepo(unittest.TestCase):
    def test_claude_i_agents_istnieja_i_maja_te_sama_tresc(self):
        for plik in PLIKI_ZASAD:
            self.assertTrue(plik.is_file(), f"Brak pliku zasad: {plik.name}")
        claude = PLIKI_ZASAD[0].read_text(encoding="utf-8")
        agents = PLIKI_ZASAD[1].read_text(encoding="utf-8")
        self.assertTrue(claude.strip(), "CLAUDE.md jest pusty")
        self.assertEqual(claude, agents, "CLAUDE.md i AGENTS.md muszą mieć tę samą treść")

    def test_kazdy_plik_ma_trzy_zasady_i_sposob_sprawdzenia(self):
        for plik in PLIKI_ZASAD:
            tresc = plik.read_text(encoding="utf-8")
            naglowki = _RX_SEKCJA_ZASADY.findall(tresc)
            self.assertEqual(
                len(naglowki),
                3,
                f"{plik.name} musi zawierać dokładnie 3 numerowane zasady (znaleziono: {naglowki})",
            )
            sekcje = re.split(r"^##\s+[123]\.\s+", tresc, flags=re.MULTILINE)[1:]
            self.assertEqual(len(sekcje), 3)

            # 1. Każde ustawienie w panelu działa
            self.assertIn("ustawienia_klucze*.py", sekcje[0], plik.name)
            self.assertIn("**Jak sprawdzić:**", sekcje[0], plik.name)

            # 2. Żadne słowo, filtr ani próg decydujący o ofercie nie jest wpisany w kod
            self.assertIn("test_architektura_wzorcow.py", sekcje[1], plik.name)
            self.assertIn("**Jak sprawdzić:**", sekcje[1], plik.name)

            # 3. Sprzeczność rozstrzyga człowiek
            self.assertIn("automat/rozstrzygniecia.py", sekcje[2], plik.name)
            self.assertIn("**Jak sprawdzić:**", sekcje[2], plik.name)

    def test_wskazane_sciezki_i_testy_istnieja_w_repozytorium(self):
        tresc = PLIKI_ZASAD[0].read_text(encoding="utf-8")
        sciezki = sorted(set(_RX_SCIEZKA.findall(tresc)))
        self.assertTrue(sciezki, "Plik zasad powinien wskazywać konkretne pliki i testy")
        for wzorzec in sciezki:
            if "*" in wzorzec:
                dopasowane = list(KORZEN.glob(wzorzec))
                self.assertTrue(dopasowane, f"Wzorzec ścieżki nie pasuje do żadnego pliku: {wzorzec}")
            else:
                self.assertTrue((KORZEN / wzorzec).exists(), f"Wskazana ścieżka nie istnieje: {wzorzec}")

    def test_zasada_filtr_na_prawdziwych_danych_wskazuje_swoj_test(self):
        for plik in PLIKI_ZASAD:
            tresc = plik.read_text(encoding="utf-8")
            m = re.search(r"^- Filtr tekstu pokazywanego użytkownikowi .+\n((?:  .+\n?)*)", tresc, re.MULTILINE)
            self.assertIsNotNone(m, f"{plik.name}: brak punktu zasady o filtrach tekstu")
            testy = re.findall(r"^  Test: (\S+)$", m.group(1), re.MULTILINE)
            self.assertEqual(testy, ["tests/automat/test_filtry_na_produkcji.py"], plik.name)
            self.assertTrue((KORZEN / testy[0]).is_file(), testy[0])

    def test_readme_odsyla_do_zasad_w_sekcji_dla_rozwijajacych(self):
        tresc = README.read_text(encoding="utf-8")
        m = re.search(r"^##\s+Dla rozwijających projekt\s*$([\s\S]*?)(?:^##\s+|\Z)", tresc, re.MULTILINE)
        self.assertIsNotNone(m, "Brak sekcji '## Dla rozwijających projekt' w README.md")
        sekcja = m.group(1)
        self.assertIn("[CLAUDE.md](CLAUDE.md)", sekcja)
        self.assertIn("[AGENTS.md](AGENTS.md)", sekcja)

    def test_gitignore_dopuszcza_pliki_zasad(self):
        linie = {linia.strip() for linia in (KORZEN / ".gitignore").read_text(encoding="utf-8").splitlines()}
        self.assertIn("!/CLAUDE.md", linie)
        self.assertIn("!/AGENTS.md", linie)


if __name__ == "__main__":
    unittest.main()
