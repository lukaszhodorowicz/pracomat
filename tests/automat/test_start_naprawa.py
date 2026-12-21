"""„Napraw” panelu na powitaniu kreatora naprawia też istniejące, uszkodzone pliki ustawień, a ich treść zostaje w kopii.

Wywołania funkcji w procesie testu (bez serwera HTTP), instalacja w katalogu tymczasowym, dane zmyślone.
"""

import tomllib

import pytest
from test_start_kroki import Podstawa

from automat import konfiguracja
from automat import start_naprawa as sn
from automat import start_powitanie as pow0

ZEPSUTY = "[[[ to nie jest TOML\nnarzedzia = ['Arkusz zmyślony'\n"


class TestNaprawaUszkodzonych(Podstawa):
    def zepsuj(self, nazwa: str) -> None:
        (self.config / nazwa).write_text(ZEPSUTY, encoding="utf-8")

    def kopie(self, nazwa: str) -> list:
        return sorted(self.config.glob(f"{nazwa}.uszkodzony-*"))

    def test_kazdy_uszkodzony_plik_panelu_wraca_na_zielono_a_tresc_zostaje_w_kopii(self):
        for nazwa in ("czujka.toml", "odsiew.toml", "modele.toml", "automat.toml"):
            with self.subTest(plik=nazwa):
                self.zepsuj(nazwa)
                przed = pow0._panel(self.kon)
                self.assertEqual((przed.stan, przed.napraw), ("brak", "Napraw"))
                self.assertEqual(pow0.napraw(self.w, "panel"), "")
                self.assertEqual(pow0._panel(self.kon).stan, "ok")
                tomllib.loads((self.config / nazwa).read_text(encoding="utf-8"))
                kopie = self.kopie(nazwa)
                self.assertEqual(len(kopie), 1)
                self.assertEqual(kopie[0].read_text(encoding="utf-8"), ZEPSUTY)

    def test_naprawiony_automat_toml_ma_ten_sam_adres_panelu_i_sciezki(self):
        token, port = self.kon["strona.token"], self.kon["strona.port"]
        sciezki = dict(self.kon.dane["sciezki"])
        self.zepsuj("automat.toml")
        self.assertEqual(pow0.napraw(self.w, "panel"), "")
        nowa = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.assertEqual((nowa["strona.token"], nowa["strona.port"]), (token, port))
        self.assertEqual({k: nowa.dane["sciezki"].get(k) for k in sciezki}, sciezki)

    def test_zdrowe_pliki_zostaja_nietkniete(self):
        tresc = (self.config / "odsiew.toml").read_bytes()
        self.zepsuj("czujka.toml")
        self.assertEqual(pow0.napraw(self.w, "panel"), "")
        self.assertEqual((self.config / "odsiew.toml").read_bytes(), tresc)
        self.assertEqual(self.kopie("odsiew.toml"), [])

    def test_druga_kopia_w_tej_samej_sekundzie_nie_nadpisuje_pierwszej(self):
        for tresc in ("[[[ pierwszy", "[[[ drugi"):
            (self.config / "czujka.toml").write_text(tresc, encoding="utf-8")
            self.assertEqual(sn.napraw(self.kon, zegar=lambda f: "20261218-120000"), "")
        self.assertEqual(sorted(p.read_text(encoding="utf-8") for p in self.kopie("czujka.toml")), ["[[[ drugi", "[[[ pierwszy"])

    def test_naprawa_bez_skutku_mowi_dlaczego_zamiast_pustego_komunikatu(self):
        self.zepsuj("odsiew.toml")
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(sn.instaluj, "zaloz_pliki", lambda katalog, port: (self.config / "odsiew.toml").write_text(ZEPSUTY, encoding="utf-8"))
            blad = pow0.napraw(self.w, "panel")
        self.assertIn("odsiew.toml", blad)
        self.assertEqual(pow0._panel(self.kon).stan, "brak")
