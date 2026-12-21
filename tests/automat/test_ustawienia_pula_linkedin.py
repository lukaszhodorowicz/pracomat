"""Trzy ustawienia puli LinkedIna w panelu (Szukanie i filtry → LinkedIn): opis, granice, zapis do czujka.toml i działanie.

D-2026-12-17-02: `zapytan_naraz`, `przerwa_po_odmowie_s`, `odmow_pod_rzad` zapisuje panel tą samą drogą co inne klucze
LinkedIna (`ustawienia_zapis`, litera C), a następny bieg czujki, dociągania opisów i równoległego cyklu czyta nowe liczby.
Wszystko w procesie testu, bez serwera i portu HTTP.
"""

import os
import tempfile
import tomllib
import unittest
from pathlib import Path

import pomoc_ustawienia as pu

from automat import cykl_kolejka, ustawienia_klucze as uk, ustawienia_widok as uw, ustawienia_zapis as uz
from automat.ustawienia_rama import GRUPY_USTAWIEN
from automat.ustawienia_typy import BladWartosci, parsuj
from czujka import konfiguracja as ck
from czujka.http import Http
from czujka.kontekst import Kontekst
from czujka.zrodla import linkedin
from odsiew import opisy_linkedin

NOWE = {
    "portale.linkedin.zapytan_naraz": (1, 20, 5),
    "portale.linkedin.przerwa_po_odmowie_s": (0, 600, 3),
    "portale.linkedin.odmow_pod_rzad": (1, 1000, 20),
}


class TestPulaLinkedinWPanelu(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        pu.kopia_wzorow(self.dir)
        self.czujka = self.dir / "czujka.toml"

    def test_trzy_klucze_w_zakladce_szukanie_w_sekcji_linkedin_z_opisem_i_granicami(self):
        klucze = uk.po_nazwie()
        nazwa_zakladki = next(g[1] for g in GRUPY_USTAWIEN if "szukanie" in g[4])
        self.assertEqual(nazwa_zakladki, "Szukanie i filtry")
        for nazwa, (od, do, domyslna) in NOWE.items():
            with self.subTest(nazwa):
                k = klucze[nazwa]
                self.assertEqual((k.plik, k.zakladka, k.sekcja, k.typ), ("C", "szukanie", "LinkedIn", "liczba"))
                self.assertEqual((k.min, k.max, k.domyslna), (od, do, domyslna))
                self.assertTrue(k.opis.strip() and k.etykieta.strip())
                self.assertFalse(k.zwiniete)
                with self.assertRaises(BladWartosci):
                    parsuj(k, [str(do + 1)], None)
                with self.assertRaises(BladWartosci):
                    parsuj(k, [str(od - 1)], None)
                self.assertEqual(parsuj(k, [str(do)], None), do)

    def test_zakladka_szukanie_pokazuje_trzy_pola_pod_naglowkiem_linkedin(self):
        """Renderowanie wywołane w procesie testu (bez serwera): nagłówek „LinkedIn”, za nim trzy pola z wartościami pliku."""
        dane = {"C": tomllib.loads(self.czujka.read_text(encoding="utf-8"))}
        html = uw._szukanie(uk.dla_zakladki("szukanie"), dane, None, {}, {})
        naglowek = html.find('<h3 class="ust-sub-h3">LinkedIn</h3>')
        self.assertGreater(naglowek, 0)
        pozycje = [html.find(f'name="{n}"') for n in NOWE]
        self.assertTrue(all(p > naglowek for p in pozycje), pozycje)
        self.assertEqual(pozycje, sorted(pozycje))
        for nazwa in NOWE:
            self.assertIn(uk.po_nazwie()[nazwa].etykieta, html)

    def test_wzor_czujki_ma_nowe_klucze_a_nie_wycofane(self):
        li = tomllib.loads(self.czujka.read_text(encoding="utf-8"))["portale"]["linkedin"]
        self.assertEqual({k: li[k] for k in ("zapytan_naraz", "przerwa_po_odmowie_s", "odmow_pod_rzad")},
                         {"zapytan_naraz": 5, "przerwa_po_odmowie_s": 3, "odmow_pod_rzad": 20})
        self.assertNotIn("tempo_s", li)
        self.assertNotIn("backoff_s", li)

    def test_zapis_z_panelu_zmienia_pule_nastepnego_biegu_czujki_dociagania_i_cyklu(self):
        uz.zapisz(self.czujka, {
            ("portale", "linkedin", "zapytan_naraz"): 2,
            ("portale", "linkedin", "przerwa_po_odmowie_s"): 11,
            ("portale", "linkedin", "odmow_pod_rzad"): 4,
        }, litera="C")
        ust = ck.wczytaj(str(self.czujka)).portale["linkedin"]
        self.assertEqual((ust["zapytan_naraz"], ust["przerwa_po_odmowie_s"], ust["odmow_pod_rzad"]), (2, 11, 4))

        # czujka: pula biegu z ustawień portalu
        k = Kontekst(http=Http(odstep_s=0, otworz=lambda *a, **kw: None), ust=ust)
        pula = linkedin.pula_biegu(k)
        self.assertEqual((pula.naraz, pula.przerwa_po_odmowie_s, pula.odmow_pod_rzad), (2, 11.0, 4))

        # dociąganie opisów poza cyklem: czujka.toml przez CV_CZUJKA_CONFIG
        os.environ[ck.ZMIENNA] = str(self.czujka)
        doc = opisy_linkedin.Dociagacz(http=Http(odstep_s=0, otworz=lambda *a, **kw: None), spij=lambda s: None)
        self.assertEqual((doc.pula.naraz, doc.pula.przerwa_po_odmowie_s, doc.pula.odmow_pod_rzad), (2, 11.0, 4))

        # równoległy cykl: wspólna pula koordynatora z pliku czujki
        koord = cykl_kolejka.KoordynatorCyklu("c1", na_sucho=True)
        koord.zamek_linkedin.ustaw_z_pliku(self.czujka)
        p = koord.zamek_linkedin
        self.assertEqual((p.naraz, p.przerwa_po_odmowie_s, p.odmow_pod_rzad), (2, 11.0, 4))

    def test_bez_pliku_albo_z_wartoscia_spoza_granic_pula_ma_domyslne(self):
        koord = cykl_kolejka.KoordynatorCyklu("c1", na_sucho=True)
        koord.zamek_linkedin.ustaw_z_pliku(self.dir / "brak.toml")
        p = koord.zamek_linkedin
        self.assertEqual((p.naraz, p.przerwa_po_odmowie_s, p.odmow_pod_rzad), (5, 3.0, 20))
        self.czujka.write_text(self.czujka.read_text(encoding="utf-8").replace("zapytan_naraz = 5", "zapytan_naraz = 99"),
                               encoding="utf-8")
        p.ustaw_z_pliku(self.czujka)
        self.assertEqual(p.naraz, 5)


if __name__ == "__main__":
    unittest.main()
