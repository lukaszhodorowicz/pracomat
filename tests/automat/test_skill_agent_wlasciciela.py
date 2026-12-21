"""Testy skilla `agent-wlasciciela`, jego dowiązania w `.claude/skills/`, wersji wtyczki i dokumentacji."""

from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
from pathlib import Path

import yaml

from automat.strona import POWODY_ODRZUTU

KORZEN = Path(__file__).resolve().parents[2]
SKILL_PLIK = KORZEN / "skills" / "agent-wlasciciela" / "SKILL.md"
CLAUDE_SKILL_KAT = KORZEN / ".claude" / "skills" / "agent-wlasciciela"
CLAUDE_SKILL_PLIK = CLAUDE_SKILL_KAT / "SKILL.md"
PLUGIN_JSON = KORZEN / ".claude-plugin" / "plugin.json"
MARKETPLACE_JSON = KORZEN / ".claude-plugin" / "marketplace.json"
DOCS_API = KORZEN / "docs" / "api-agenta.md"


def _naglowek_yaml(tresc: str) -> dict:
    m = re.match(r"\A---\n(.*?)\n---\n", tresc, flags=re.DOTALL)
    assert m is not None, "Brak poprawnego nagłówka YAML (--- ... ---) na początku SKILL.md"
    dane = yaml.safe_load(m.group(1))
    assert isinstance(dane, dict), "Nagłówek YAML powinien być słownikiem"
    return dane


class TestSkillAgentWlasciciela(unittest.TestCase):
    def test_skill_istnieje_i_ma_poprawny_naglowek_yaml(self):
        self.assertTrue(SKILL_PLIK.is_file(), f"Brak pliku: {SKILL_PLIK}")
        self.assertFalse(SKILL_PLIK.is_symlink())
        tresc = SKILL_PLIK.read_text(encoding="utf-8")
        naglowek = _naglowek_yaml(tresc)
        self.assertEqual(naglowek.get("name"), "agent-wlasciciela")
        opis = naglowek.get("description")
        self.assertIsInstance(opis, str)
        self.assertTrue(opis.strip(), "Pole description w nagłówku YAML nie może być puste")

        wymagane_fragmenty = (
            "# Agent właściciela w cv-match",
            "## Po co to jest",
            "## Skąd wiesz rzeczy o właścicielu",
            "## Start i zdarzenia",
            "## Oferty: wybór, odrzucenie, wznowienie",
            "## Zanim odpowiesz",
            "## Jak odpowiadać na każdy rodzaj pytania",
            "### `sprzecznosc_bazy`: wpis A kłóci się z wpisem B",
            "### `fakt`: zdanie w CV albo liście nie ma pokrycia w bazie",
            "### `deklaracja`: deklaracja w dokumencie bez potwierdzenia",
            "### `uzupelnij_baze`: pytanie z oceny, nie wstrzymuje pisania",
            "### Pytania z formularza, kanał i link",
            "## Kiedy zostawić właścicielowi",
            "## Uzasadnienie",
            "## Dopisywanie do bazy",
            "## Odpowiedzi serwera",
            "## Ślad w sesji",
        )
        for fragment in wymagane_fragmenty:
            self.assertIn(fragment, tresc, f"Brak sekcji w SKILL.md: {fragment}")

    def test_skill_obejmuje_wybor_odrzucenie_i_wznowienie_ofert(self):
        tresc = SKILL_PLIK.read_text(encoding="utf-8")
        naglowek = _naglowek_yaml(tresc)
        opis = naglowek["description"]
        for narzedzie in ("pokaz_oferte", "napisz_cv", "odrzuc", "wznow"):
            self.assertIn(narzedzie, opis, f"Brak narzędzia {narzedzie} w opisie skilla")
        for fragment in (
            "tryb=napisz",
            "tryb=mimo",
            "tryb=aktualizuj",
            "tryb=popraw_cv",
            "pisz_mimo_to",
            "pisz_z_linkiem",
            "zapisz_link_wysylki",
            "powod_wlasny",
        ):
            self.assertIn(fragment, tresc, f"Brak instrukcji {fragment} w SKILL.md")
        self.assertNotIn("Nie używasz `napisz_cv` ani `odrzuc`", tresc)

    def test_powody_odrzutu_w_skillu_zgadzaja_sie_z_powody_odrzutu(self):
        tresc = SKILL_PLIK.read_text(encoding="utf-8")
        m = re.search(r"`powod` bierzesz z listy panelu:([^\n]+)", tresc)
        self.assertIsNotNone(m, "Brak linii z listą powodów odrzutu w SKILL.md")
        powody_w_skillu = re.findall(r"„([^”]+)”", m.group(1))
        self.assertTrue(powody_w_skillu, "Nie znaleziono powodów odrzutu w SKILL.md")
        for powod in powody_w_skillu:
            self.assertIn(
                powod,
                POWODY_ODRZUTU,
                f"Powód odrzutu ze skilla nie istnieje w automat.strona.POWODY_ODRZUTU: {powod!r}",
            )
        self.assertEqual(powody_w_skillu, POWODY_ODRZUTU)

    def test_katalog_skilla_zawiera_tylko_skill_md(self):
        self.assertTrue(SKILL_PLIK.parent.is_dir())
        wpisy = sorted(p.name for p in SKILL_PLIK.parent.iterdir())
        self.assertEqual(wpisy, ["SKILL.md"], f"W katalogu skilla ma być wyłącznie SKILL.md, jest: {wpisy}")

    def test_claude_skills_czyta_te_sama_tresc_bez_kopii(self):
        self.assertTrue(CLAUDE_SKILL_KAT.is_symlink(), ".claude/skills/agent-wlasciciela powinno być dowiązaniem")
        self.assertEqual(os.readlink(CLAUDE_SKILL_KAT), "../../skills/agent-wlasciciela")
        self.assertTrue(CLAUDE_SKILL_PLIK.is_file(), f"Nie można odczytać: {CLAUDE_SKILL_PLIK}")
        self.assertEqual(CLAUDE_SKILL_PLIK.resolve(), SKILL_PLIK.resolve())
        self.assertEqual(
            CLAUDE_SKILL_PLIK.read_text(encoding="utf-8"),
            SKILL_PLIK.read_text(encoding="utf-8"),
        )

    @unittest.skipUnless((KORZEN / ".git").exists(), "brak repozytorium git")
    def test_gitignore_dopuszcza_claude_skills_i_ignoruje_pliki_lokalne_claude(self):
        r_skill = subprocess.run(
            ["git", "check-ignore", ".claude/skills/agent-wlasciciela"],
            cwd=KORZEN,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(r_skill.returncode, 0, ".claude/skills/agent-wlasciciela nie może być ignorowane przez .gitignore")

        r_lokalne = subprocess.run(
            ["git", "check-ignore", ".claude/settings.local.json"],
            cwd=KORZEN,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_lokalne.returncode, 0, "Pliki lokalne w .claude/ muszą pozostać ignorowane przez .gitignore")

    def test_wersja_wtyczki_0_1_16_w_obu_plikach(self):
        plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
        marketplace = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))
        self.assertEqual(plugin.get("version"), "0.1.16")
        wtyczki = marketplace.get("plugins") or []
        self.assertTrue(wtyczki, "marketplace.json musi zawierać listę plugins")
        self.assertEqual(wtyczki[0].get("version"), "0.1.16")

    def test_dokumentacja_api_agenta_rozdzial_7_wspomina_skill(self):
        tresc = DOCS_API.read_text(encoding="utf-8")
        m = re.search(r"^##\s+7\..*$([\s\S]*?)(?:^##\s+|\Z)", tresc, flags=re.MULTILINE)
        self.assertIsNotNone(m, "Brak rozdziału 7 w docs/api-agenta.md")
        rozdzial_7 = m.group(1)
        self.assertIn("agent-wlasciciela", rozdzial_7)
        self.assertIn("skills/agent-wlasciciela/SKILL.md", rozdzial_7)


if __name__ == "__main__":
    unittest.main()
