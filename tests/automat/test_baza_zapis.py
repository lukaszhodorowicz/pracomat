"""Testy zapisu do bazy faktów (automat/baza_zapis.py) na kopii wzoru Anny Wzorcowej."""

import filecmp
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from pomoc import KORZEN

from automat import baza_czytaj as bc
from automat import baza_kontakt as bk
from automat import baza_zapis as bz

WZOR = KORZEN / "dane" / "przyklad"


def roznice(a: Path, b: Path) -> list:
    """Pliki różne albo obecne tylko po jednej stronie (rekurencyjnie)."""
    c = filecmp.dircmp(a, b)
    wynik = c.diff_files + c.left_only + c.right_only
    for nazwa, pod in c.subdirs.items():
        wynik += [f"{nazwa}/{x}" for x in roznice(Path(pod.left), Path(pod.right))]
    return wynik


class TestBazaZapis(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.t = Path(self._t.name)
        self.orig = self.t / "orig"
        self.d = self.t / "dane"
        shutil.copytree(WZOR, self.orig)
        shutil.copytree(WZOR, self.d)

    def tearDown(self):
        self._t.cleanup()

    def wpis(self, nazwa):
        return next(w for w in bc.wpisy(self.d) if w["nazwa"] == nazwa)

    def test_przepisz_bez_zmian_daje_te_same_pliki(self):
        self.assertEqual(bz.przepisz(self.d), 0)
        self.assertEqual(roznice(self.orig, self.d), [])
        w = subprocess.run(
            ["diff", "-r", str(self.orig), str(self.d)], capture_output=True, text=True, check=False
        )
        self.assertEqual(w.stdout, "")

    def test_zastap_zmienia_jedna_linie_z_adnotacja_panelu(self):
        stary = self.wpis("Angielski")
        bz.zastap(
            self.d,
            stary["skrot"],
            "**Angielski** — poziom B2, korespondencja z klientami.",
        )
        plik = "baza-nowa/00-rdzen/jezyki.md"
        w = subprocess.run(
            ["diff", str(self.orig / plik), str(self.d / plik)],
            capture_output=True,
            text=True,
            check=False,
        )
        zmienione = [x for x in w.stdout.splitlines() if x[:1] in "<>"]
        self.assertEqual(len(zmienione), 2)
        self.assertTrue(zmienione[1].endswith(f"_(potw. {bz.dzis()}, panel)_"))
        self.assertEqual(self.wpis("Angielski")["data"], bz.dzis())
        self.assertEqual(
            sorted(roznice(self.orig, self.d)),
            sorted([plik, "_historia", "cv-bazowe.md"]),
        )

    def test_historia_ma_kopie_i_limit(self):
        for i in range(bz.LIMIT_HISTORII + 3):
            bz.zastap(
                self.d,
                self.wpis("Polski")["skrot"],
                f"**Polski** — język ojczysty, wersja {i}.",
            )
        historia = sorted(
            (self.d / bz.HISTORIA).glob("baza-nowa__00-rdzen__jezyki-*.md")
        )
        self.assertEqual(len(historia), bz.LIMIT_HISTORII)
        pierwsza = (self.d / bz.HISTORIA / historia[0].name).read_text(encoding="utf-8")
        self.assertIn("wersja", pierwsza)

    def test_nieaktualny_skrot_to_konflikt(self):
        skrot = self.wpis("Angielski")["skrot"]
        bz.zastap(self.d, skrot, "**Angielski** — B2.")
        with self.assertRaises(bz.KonfliktZapisu):
            bz.zastap(self.d, skrot, "**Angielski** — C1.")
        with self.assertRaises(bz.KonfliktZapisu):
            bz.usun(self.d, skrot)

    def test_usun_i_dodaj(self):
        przed = bc.policz(self.d)
        bz.usun(self.d, self.wpis("Telefon")["skrot"])
        bz.dodaj(
            self.d,
            "00-rdzen/jezyki.md",
            "**Niemiecki** — podstawy.",
            bc.GRANICA,
            sekcja="Polski",
        )
        bz.dodaj(
            self.d,
            "10-umiejetnosci/nowy-temat.md",
            "Canva: grafiki do postów.",
            sekcja="Grafika",
        )
        po = bc.policz(self.d)
        self.assertEqual(po["fakty"], przed["fakty"] + 1)
        self.assertEqual(po["granice"], przed["granice"] + 1)
        linie = (
            (self.d / "baza-nowa/00-rdzen/jezyki.md")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        i = linie.index("## Polski")
        self.assertTrue(
            linie[i + 3].startswith("- ⚠ **Niemiecki** — podstawy. _(potw.")
        )
        nowy = (self.d / "baza-nowa/10-umiejetnosci/nowy-temat.md").read_text(
            encoding="utf-8"
        )
        self.assertTrue(
            nowy.startswith(
                "# nowy-temat\n\n## Grafika\n\n- Canva: grafiki do postów. _(potw."
            )
        )

    def test_odrzuca_zla_tresc_i_sciezke(self):
        for tresc in ("", "fakt _(potw. 2026-01-01, x)_", "⛔ zakaz w treści"):
            with self.assertRaises(bz.BladZapisu):
                bz.dodaj(self.d, "00-rdzen/jezyki.md", tresc)
        for plik in ("../x.md", "00-rdzen/x.txt", "inne/x.md", "00-rdzen/a/b.md"):
            with self.assertRaises(bz.BladZapisu):
                bz.dodaj(self.d, plik, "fakt")
        tresc = "**A** — b,\n c."
        self.assertEqual(
            bz.linia_wpisu(tresc, "", "z CV, strona 2", "2026-11-08"),
            "- **A** — b, c. _(potw. 2026-11-08, z CV; strona 2)_",
        )

    def test_zapis_sklada_bazowe_cv(self):
        bz.zastap(
            self.d, self.wpis("Angielski")["skrot"], "**Angielski** — poziom B2+."
        )
        cv = (self.d / "cv-bazowe.md").read_text(encoding="utf-8")
        self.assertTrue(cv.startswith("<!-- złożone z bazy faktów "))
        self.assertIn("**Angielski** — poziom B2+.", cv)
        self.assertTrue(
            any(
                p.name.startswith("cv-bazowe-")
                for p in (self.d / bz.HISTORIA).iterdir()
            )
        )

    def test_kontakt_z_kandydata(self):
        toml = KORZEN / "config" / "przyklad" / "kandydat.toml"
        self.assertTrue(bk.zloz_kontakt(self.d, toml))
        tekst = (self.d / "baza-nowa" / bk.PLIK_KONTAKT).read_text(encoding="utf-8")
        self.assertIn("- **E-mail** — anna.przykladowa@example.com. _(potw.", tekst)
        self.assertIn("## Lokalizacja", tekst)
        self.assertFalse(bk.zloz_kontakt(self.d, toml))

    def test_nowy_uzytkownik_bez_bazy(self):
        pusty = self.t / "nowy"
        pusty.mkdir()
        toml = KORZEN / "config" / "przyklad" / "kandydat.toml"
        self.assertTrue(bk.zloz_kontakt(pusty, toml))
        bz.dodaj(pusty, "00-rdzen/profil.md", "**Zawód** — specjalistka ds. sprzedaży.", zrodlo="z CV")
        self.assertTrue((pusty / "baza-nowa" / bk.PLIK_KONTAKT).is_file())
        self.assertTrue((pusty / "cv-bazowe.md").is_file())
        self.assertIn("specjalistka ds. sprzedaży", (pusty / "cv-bazowe.md").read_text(encoding="utf-8"))
        self.assertNotIn(str(self.t), str(bc.BladBazy("x")))
        with self.assertRaises(bc.BladBazy) as e:
            bc.wpisy(self.t / "brak")
        self.assertNotIn("/", str(e.exception))

    def test_zapis_zachowuje_prawa_pliku(self):
        plik = self.d / "baza-nowa/00-rdzen/jezyki.md"
        plik.chmod(0o644)
        bz.zastap(self.d, self.wpis("Angielski")["skrot"], "**Angielski** — B2.")
        self.assertEqual(stat.S_IMODE(plik.stat().st_mode), 0o644)
        self.assertNotEqual(stat.S_IMODE((self.d / "cv-bazowe.md").stat().st_mode) & 0o044, 0)


if __name__ == "__main__":
    unittest.main()
