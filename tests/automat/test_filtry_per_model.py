"""Model i włącznik każdego z pięciu filtrów CV ([filtry] w modele.toml) oraz tabela kosztu per filtr w weryfikacja.md."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import atrapa_bramy as ab
import pomoc
from automat import konfiguracja as kf
from automat import stan as st

import modele_plik as mp

PODSTAWA = '[model]\nmodel = "m-jeden"\n'


class BramaZModelami(ab.AtrapaBramy):
    """Atrapa zapisująca model każdego wywołania agenta."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.modele = {}

    def filtry(self):
        return {k: v for k, v in self.modele.items() if k.startswith("filtr-")}

    def agent(self, krok, zadanie, narzedzia, model, katalog, timeout, dozwolone=None, env=None):
        self.modele[krok] = model
        return super().agent(krok, zadanie, narzedzia, model, katalog, timeout, dozwolone=dozwolone, env=env)


def uruchom(test, filtry=None):
    brama = BramaZModelami()
    p, stan, wyniki = ab.zbuduj(brama=brama, test=test)
    if filtry is not None:
        p.kon.dane["modele"]["filtry_osobno"] = filtry
    with (
        mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
        mock.patch("automat.teczka.strony_pdf", return_value=2),
    ):
        wynik = p.przetworz(625, 7)
    kat = next(wyniki.glob("alfa-studio-*"))
    return wynik, stan, brama, kat


class TestPlik(unittest.TestCase):
    def wczytaj(self, tekst):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "modele.toml").write_text(tekst, encoding="utf-8")
            return mp.wczytaj(d / "modele.toml")

    def test_filtry_model_i_false(self):
        r = self.wczytaj(PODSTAWA + '[filtry]\nfakty = "m-opus"\njezyk = false\n')
        self.assertEqual(r["filtry_osobno"], {"fakty": "m-opus", "jezyk": False})

    def test_brak_sekcji_to_pusty_slownik(self):
        self.assertEqual(self.wczytaj(PODSTAWA)["filtry_osobno"], {})

    def test_zla_nazwa_i_zly_typ(self):
        for tekst, fraza in {
            PODSTAWA + "[filtry]\nzly = 'x'\n": "dozwolone: fakty",
            PODSTAWA + "[filtry]\nfakty = true\n": "false",
            PODSTAWA + "[filtry]\nfakty = 5\n": "false",
            PODSTAWA + "[filtry]\nfakty = ''\n": "false",
        }.items():
            with self.subTest(tekst), self.assertRaises(mp.BladPlikuModeli) as c:
                self.wczytaj(tekst)
            self.assertIn(fraza, str(c.exception))

    def test_konfiguracja_przenosi_filtry(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "modele.toml").write_text(PODSTAWA + '[filtry]\nfakty = "m-opus"\n', encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(mp.ZMIENNA, None)
                r = kf.modele_z_pliku(d, ("cv", "filtry"))
        self.assertEqual(r["filtry_osobno"], {"fakty": "m-opus"})
        self.assertEqual(r["filtry"], "m-jeden")


class TestWeryfikacja(unittest.TestCase):
    def test_brak_sekcji_jak_dzis(self):
        wynik, stan, brama, kat = uruchom(self)
        self.assertEqual(wynik, st.CV_GOTOWE)
        self.assertEqual(len(set(brama.filtry().values())), 1)
        self.assertEqual(len(brama.filtry()), 5)
        self.assertNotIn("wyłączony", (kat / "weryfikacja.md").read_text())

    def test_model_per_filtr_trafia_do_bramy(self):
        _, _, brama, _ = uruchom(self, {"fakty": "m-opus", "jezyk": "m-sonnet"})
        self.assertEqual(brama.modele["filtr-cv-filtr-faktow"], "m-opus")
        self.assertEqual(brama.modele["filtr-cv-filtr-jezyka"], "m-sonnet")
        self.assertEqual(brama.modele["filtr-cv-filtr-jasnosci"], pomoc.kon().dane["modele"]["filtry"])

    def test_wylaczony_filtr_nie_jest_wolany_i_jest_w_protokole(self):
        _, _, brama, kat = uruchom(self, {"jasnosc": False})
        self.assertNotIn("filtr-cv-filtr-jasnosci", brama.modele)
        self.assertEqual(len(brama.filtry()), 4)
        tekst = (kat / "weryfikacja.md").read_text()
        self.assertIn("`cv-filtr-jasnosci` | wyłączony w konfiguracji", tekst)
        self.assertNotIn("CV bez kontroli faktów", tekst)

    def test_wylaczony_filtr_faktow_ostrzega(self):
        _, _, brama, kat = uruchom(self, {"fakty": False})
        self.assertNotIn("filtr-cv-filtr-faktow", brama.modele)
        self.assertIn("CV bez kontroli faktów", (kat / "weryfikacja.md").read_text())
        self.assertIn("CV bez kontroli faktów", (kat / "pytania.md").read_text())

    def test_koszt_per_filtr_i_suma_rowna_wierszowi_weryfikacja(self):
        _, stan, _, kat = uruchom(self, {"fakty": "m-opus"})
        tekst = (kat / "weryfikacja.md").read_text()
        self.assertIn("## Koszt filtrów", tekst)
        self.assertEqual(tekst.count("| `cv-"), 10)  # 5 w protokole + 5 w tabeli kosztu
        self.assertIn("| `cv-filtr-faktow` | 1 | m-opus | 0.2500 | 100 | 0 | 0 | 50 |", tekst)
        krok = {k["krok"]: k for k in stan.kroki_oferty(625, 7)}["weryfikacja"]
        suma = next(x for x in tekst.splitlines() if x.startswith("| **Suma**"))
        self.assertIn(f"{krok['usd']:.4f}", suma)
        self.assertIn(f"| {krok['we']} |", suma)
        self.assertIn(f"| {krok['wy']} |", suma)
        self.assertEqual(krok["usd"], 1.25)


    def test_suma_kosztu_obejmuje_poprawke(self):
        wywolania = []

        def filtr(krok, kw):
            wywolania.append(krok)
            if krok == "filtr-cv-filtr-jezyka" and wywolania.count(krok) == 1:
                return "Uwaga.\nWERDYKT: POPRAW"
            return "WERDYKT: OK BEZ ZMIAN"

        p, stan, wyniki = ab.zbuduj(brama=ab.AtrapaBramy({"filtr": filtr}), test=self)
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            p.przetworz(625, 7)
        tekst = (next(wyniki.glob("alfa-studio-*")) / "weryfikacja.md").read_text()
        self.assertIn("| `poprawka r1` | 1 |", tekst)
        krok = {k["krok"]: k for k in stan.kroki_oferty(625, 7)}["weryfikacja"]
        suma = next(x for x in tekst.splitlines() if x.startswith("| **Suma**"))
        self.assertIn(f"| {krok['usd']:.4f} | {krok['we']} |", suma)
        self.assertTrue(suma.rstrip(" |").endswith(f"| {krok['wy']}"))


if __name__ == "__main__":
    unittest.main()
