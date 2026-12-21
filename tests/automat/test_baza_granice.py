"""Testy granic i deklaracji z wyborów (automat/baza_granice.py, baza_granice_pytania.py) na kopii bazy Anny."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pomoc import KORZEN

from automat import baza_czytaj as bc
from automat import baza_granice as bg
from automat import baza_granice_pytania as bgp
from automat import baza_propozycja as bp

WZOR = KORZEN / "dane" / "przyklad"


def kopia_anny(test: unittest.TestCase) -> Path:
    d = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, d, ignore_errors=True)
    shutil.copytree(WZOR, d / "dane")
    return d / "dane"


def pyt(kategoria, typ, opcje, **kontekst):
    return {
        "id": "p07",
        "typ": typ,
        "opcje": list(opcje),
        "kontekst": {"kategoria": kategoria, **kontekst},
    }


class TestStanowisko(unittest.TestCase):
    def test_nie_pelnilam_kierownik_marketingu_zapisuje_zakaz_po_zatwierdzeniu(self):
        dane = kopia_anny(self)
        braki = dane / "baza-nowa" / bg.BRAKI
        przed = braki.read_text(encoding="utf-8")
        props = bg.propozycje(
            dane,
            pyt(
                "stanowisko",
                "wybor_wiele",
                ["kierownik marketingu", "dyrektor marketingu"],
            ),
            ["kierownik marketingu"],
        )
        self.assertEqual(len(props), 1)
        self.assertEqual(
            braki.read_text(encoding="utf-8"), przed, "propozycja nie może nic zapisać"
        )
        bp.zapisz(dane, props[0])
        linie = [
            x[2:]
            for x in braki.read_text(encoding="utf-8").splitlines()
            if x.startswith("- ")
        ]
        trafione = [
            x for x in linie if x.startswith("⛔ **Stanowisko „kierownik marketingu”**")
        ]
        self.assertEqual(len(trafione), 1)
        self.assertIn("_(potw. ", trafione[0])
        self.assertIn(", rozmowa)_", trafione[0])
        self.assertIn(
            "## Stanowiska bez doświadczenia", braki.read_text(encoding="utf-8")
        )

    def test_opcja_spoza_pytania_jest_pomijana(self):
        dane = kopia_anny(self)
        props = bg.propozycje(
            dane,
            pyt("stanowisko", "wybor_wiele", ["kierownik marketingu"]),
            ["prezes zarządu"],
        )
        self.assertEqual(props, [])

    def test_pokrewne_stanowiska_bez_pelnionych(self):
        w = bgp.stanowiska_pokrewne(
            ["specjalista ds. marketingu"], ["asystent ds. marketingu"]
        )
        self.assertIn("kierownik ds. marketingu", w)
        self.assertIn("specjalista ds. marketingu", w)
        self.assertNotIn("asystent ds. marketingu", w)


class TestPokrycie(unittest.TestCase):
    def test_anna_ma_granice_poza_stanowiskiem_i_wszystkie_deklaracje(self):
        wpisy = bc.wpisy(WZOR)
        self.assertEqual(
            bgp.pokryte(wpisy), {"branza", "ai", "kod", "forma", "godziny", "relokacja"}
        )
        self.assertEqual(bgp.jezyki_bez_granicy(wpisy), [])
        p3, p4 = bgp.pytania(wpisy, ["specjalista ds. marketingu"])
        self.assertEqual([p["kontekst"]["kategoria"] for p in p3], ["stanowisko"])
        self.assertEqual(p4, [])

    def test_bez_stanowisk_nie_ma_pytania_o_stanowiska(self):
        p3, _ = bgp.pytania(bc.wpisy(WZOR), [])
        self.assertEqual(p3, [])

    def test_pusta_baza_pyta_o_wszystkie_kategorie(self):
        p3, p4 = bgp.pytania([], ["specjalista ds. marketingu"])
        self.assertEqual(
            [p["kontekst"]["kategoria"] for p in p3],
            ["stanowisko", "branza", "ai", "kod"],
        )
        self.assertEqual(
            [p["kontekst"]["kategoria"] for p in p4], ["forma", "godziny", "relokacja"]
        )
        for p in p3 + p4:
            self.assertNotIn(".md", p["tresc"])
            self.assertNotIn("⛔", p["tresc"])

    def test_jezyk_bez_granicy_dostaje_pytanie(self):
        dane = kopia_anny(self)
        j = dane / "baza-nowa" / bg.JEZYKI
        j.write_text(
            j.read_text(encoding="utf-8")
            + "\n## Niemiecki\n\n- **Niemiecki** — poziom B1. _(potw. wzór, bez daty)_\n",
            encoding="utf-8",
        )
        self.assertEqual(bgp.jezyki_bez_granicy(bc.wpisy(dane)), ["Niemiecki"])


class TestSzablony(unittest.TestCase):
    def test_ai_zaznaczone_i_reszta_jako_zakaz_deklaracji(self):
        ((plik, sekcja, znak, tresc),) = bg.linie(
            "ai", ["Używam asystentów AI do tekstów", "Buduję automatyzacje z AI"]
        )
        self.assertEqual((plik, znak), (bg.BRAKI, "⚠"))
        self.assertTrue(
            tresc.startswith(
                "**AI** — używa asystentów AI do tekstów, buduje automatyzacje z AI; nie pisz, że"
            )
        )
        self.assertIn("trenuje albo dostraja modele", tresc)

    def test_ai_nic_nie_zaznaczone_to_zakaz(self):
        ((_, _, znak, tresc),) = bg.linie("ai", [])
        self.assertEqual(znak, "⛔")
        self.assertIn("nie pisz o AI", tresc)

    def test_jezyk_poziom_i_codzienna_praca(self):
        ((plik, sekcja, znak, tresc),) = bg.linie(
            "jezyk", {"poziom": "B1", "codziennie": False}, {"jezyk": "Niemiecki"}
        )
        self.assertEqual(
            (plik, sekcja, znak), (bg.JEZYKI, "Niemiecki — luki i zakazy", "⚠")
        )
        self.assertEqual(
            tresc,
            "**Niemiecki** — poziom B1, nie w codziennej pracy; nie podawaj wyższego poziomu.",
        )
        self.assertEqual(
            bg.linie("jezyk", {"poziom": "ojczysty"}, {"jezyk": "Polski"}), []
        )

    def test_kod_i_relokacja(self):
        self.assertEqual(bg.linie("kod", ["Programuję zawodowo"]), [])
        self.assertEqual(bg.linie("kod", "Nie programuję")[0][2], "⛔")
        self.assertEqual(
            bg.linie("relokacja", ["Tylko w Polsce i po rozmowie"])[0][2], "⚠"
        )
        self.assertEqual(
            bg.linie("forma", ["B2B", "pełny etat"])[0][3], "B2B, pełny etat."
        )

    def test_wybor_pojedynczy_bierze_pierwsza_opcje(self):
        dane = kopia_anny(self)
        props = bg.propozycje(
            dane,
            pyt("kod", "wybor", list(bg.KOD)),
            ["Nie programuję", "Piszę proste skrypty"],
        )
        self.assertEqual(len(props), 1)
        self.assertIn("nie programuje", props[0]["tresc"])


class TestJezykBezGranicy(unittest.TestCase):
    def test_granica_jezyka_nie_zastepuje_faktu_o_jezyku(self):
        dane = kopia_anny(self)
        j = dane / "baza-nowa" / bg.JEZYKI
        tekst = j.read_text(encoding="utf-8")
        j.write_text(tekst[: tekst.index("## Angielski — luki i zakazy")], encoding="utf-8")
        p3, _ = bgp.pytania(bc.wpisy(dane), [])
        pyt_j = next(p for p in p3 if p["kontekst"]["kategoria"] == "jezyk")
        props = bg.propozycje(dane, {**pyt_j, "id": "p05"}, {"poziom": "B2", "codziennie": True})
        self.assertEqual([p["rodzaj"] for p in props], ["nowy"])
        self.assertEqual(len(props[0]["kandydaci"]), 1)
        bp.zapisz(dane, props[0])
        self.assertIn("- **Angielski** — poziom B2, korespondencja", j.read_text(encoding="utf-8"))
        self.assertGreaterEqual((dane / "cv-bazowe.md").read_text(encoding="utf-8").count("ngielski"), 1)


if __name__ == "__main__":
    unittest.main()
