"""Mini-cykl kroku 7: wspólna pula do 5 ofert z ostatniej godziny ogranicza każdy krok po odsiewie, pusta pula je pomija.

Podprocesy to atrapa `cykl.podproces` w procesie testu; pytania o tryb sprawdza wywołanie `przelicz` w procesie testu.
"""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pomoc
from automat import cykl, konfiguracja, rozstrzygniecia as roz, rozstrzygniecia_kroki as rk, stan as st
from automat import start_minicykl as mini, teczka, wybor_trybu
from pomoc import KORZEN
from test_cykl import TOML, Pracownik

PO_ODSIEWIE = ("pytania_trybu", "wymogi", "ocena")


class PracownikPuli(Pracownik):
    """Zapamiętuje zawartość pliku `--tylko-id` każdego kroku (pliki giną razem z katalogiem tymczasowym cyklu)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.pule = {}

    def __call__(self, arg):
        if "--tylko-id" in arg:
            self.pule.setdefault(self.nazwa(arg), json.loads(Path(arg[arg.index("--tylko-id") + 1]).read_text(encoding="utf-8")))
        return super().__call__(arg)


class TestPulaKrokow(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        (self.kat / "automat.toml").write_text(TOML.format(kat=self.kat), encoding="utf-8")
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml")
        for nazwa in ("czujka.toml", "odsiew.toml"):
            (self.kat / nazwa).write_text("", encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(self.kat / "automat.toml"))

    def uruchom(self, praca, pula):
        with mock.patch.object(cykl, "podproces", praca), mock.patch.object(mini, "pula_do_triazu", lambda kon, h: pula), \
                mock.patch.object(mini.oferty_magazyn, "oferty", lambda kon: []), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return mini.main(["--config", str(self.kat / "automat.toml")])

    def test_kazdy_krok_po_odsiewie_dostaje_te_sama_pule_co_odsiew(self):
        praca = PracownikPuli(nowych=9)
        self.assertEqual(self.uruchom(praca, {1: set(range(1, 10))}), 0)
        oczekiwana = {"1": [5, 6, 7, 8, 9]}
        self.assertEqual({k: praca.pule.get(k) for k in ("odsiew", *PO_ODSIEWIE)}, dict.fromkeys(("odsiew", *PO_ODSIEWIE), oczekiwana))
        ocena = next(a for a in praca.wywolania if praca.nazwa(a) == "ocena")
        self.assertNotIn("--okno-dni", ocena)  # okna 24 h i 7 dni wciągnęłyby starsze oferty spoza podsumowania
        self.assertNotIn("--okno-godzin", ocena)

    def test_pusta_pula_nie_uruchamia_zadnego_kroku_po_czujce(self):
        praca = PracownikPuli(nowych=3)
        self.assertEqual(self.uruchom(praca, {}), 0)
        self.assertEqual(praca.kroki(), ["czujka"])
        bieg = [json.loads(w) for w in (self.kat / "stan" / "biegi-cyklu.jsonl").read_text(encoding="utf-8").splitlines()]
        statusy = {w.get("krok"): w.get("status") for w in bieg}
        self.assertEqual({k: statusy.get(k) for k in ("odsiew", *PO_ODSIEWIE)}, dict.fromkeys(("odsiew", *PO_ODSIEWIE), "pominiety"))

    def test_powtorny_triaz_po_pytaniach_o_tryb_tez_zostaje_w_puli(self):
        praca = PracownikPuli(nowych=2, do_triazu={"1": [2]})
        self.uruchom(praca, {1: {1, 2}})
        self.assertEqual(praca.pule["pytania_trybu"], {"1": [1, 2]})
        triaze = [a for a in praca.wywolania if praca.nazwa(a) == "odsiew"]
        self.assertEqual(len(triaze), 2)  # odsiew puli i powtórny triaż oferty przywróconej przez pytanie o tryb


class TestPytaniaTylkoZPuli(unittest.TestCase):
    """`przelicz(..., tylko=…)` nie pyta modelu o oferty spoza puli, a bez `tylko` pyta o wszystkie (kontrprzykład)."""

    def test_tylko_zaweza_oferty_do_puli(self):
        from automat import przelicz_pytania_trybu as przelicz

        with tempfile.TemporaryDirectory() as t:
            katalog = Path(t)
            stan = st.Stan(katalog / "stan.db")
            oferty = []
            for i in (1, 2, 3):
                o = pomoc.oferta(id=i, opis="Create reports.")
                oferty.append(o)
                kat = teczka.zaloz(katalog, o, wybor_trybu.BIEG, pomoc.DZIS)
                roz.zapisz(kat, [rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), "", nr=1)])
                stan.przejdz(o["tab"], i, st.DECYZJA, "test", wybor_trybu.PYTANIE, o)
            magazyn = mock.Mock()
            magazyn.wiersze_odsiewu.return_value = [{"id": o["id"], "Job Description": o["opis"]} for o in oferty]
            agent = mock.Mock(side_effect=lambda o, wynik: wynik)
            tab = oferty[0]["tab"]
            self.assertEqual(przelicz.przelicz(magazyn, stan, katalog, {}, agent, na_sucho=True, tylko={(tab, 2)})["przed"], 1)
            self.assertEqual(przelicz.przelicz(magazyn, stan, katalog, {}, agent, na_sucho=True, tylko=set())["przed"], 0)
            self.assertEqual(przelicz.przelicz(magazyn, stan, katalog, {}, agent, na_sucho=True)["przed"], 3)
            stan.zamknij()


if __name__ == "__main__":
    unittest.main()
