"""Testy blokady poziomu 2 w ustawieniach (automat/ustawienia_poziom.py): prawdziwy serwer na kopii wzorów i kopii bazy Anny.

Zapis „Poziom samodzielności = 2” przy czerwonym Rdzeniu albo Granicach daje 400 z tym samym zdaniem, które widać na pasku
gotowości na pulpicie; przy zielonej bazie zapis przechodzi. Bazy właściciela testy nie dotykają (baza to kopia dane/przyklad).
"""

import shutil
import unittest
from html import escape
from pathlib import Path

import pomoc_ustawienia as pu
from pomoc_serwer import uruchom_w_tle
from test_strona_ustawienia import Podstawa

from automat import baza_gotowosc as bg
from automat import konfiguracja

RDZEN = "baza-nowa/00-rdzen/"
ADRES = "ustawienia/samodzielnosc"
ZDANIE_DAT = "W rdzeniu bazy brakuje: daty przy roli „Agencja Wzorowa”."
ZDANIE_GRANIC = "W granicach: brak granicy o AI albo języku."


class Blokada(Podstawa):
    """Serwer ustawień z bazą w katalogu testu (`[sciezki] dane` wskazuje kopię wzoru Anny)."""

    poziom_w_pliku = 1

    def setUp(self):
        super().setUp()
        self.baza = self.dir / "dane-anny"
        shutil.copytree(pu.KORZEN / "dane" / "przyklad", self.baza)
        a = self.plik("automat.toml")
        t = a.read_text(encoding="utf-8")
        self.assertIn('dane = "dane/przyklad"', t)
        t = t.replace('dane = "dane/przyklad"', f'dane = "{self.baza}"')
        t = t.replace("poziom = 1 ", f"poziom = {self.poziom_w_pliku} ", 1)
        a.write_text(t, encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(a))
        self.serwer.server_close()  # serwer z Podstawa czytał starą konfigurację
        self.serwer.shutdown()
        self.zrestartuj_serwer()

    def zrestartuj_serwer(self):
        from automat import serwer_strony

        self.serwer = serwer_strony.zrob_serwer(self.kon, pu.AtrapaMagazynu(), False)
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def zmien(self, plik: str, szukane: str, nowe: str = "") -> None:
        p = self.baza / plik
        t = p.read_text(encoding="utf-8")
        self.assertIn(szukane, t)
        p.write_text(t.replace(szukane, nowe), encoding="utf-8")

    def rola_bez_dat(self) -> None:
        """Rola bez dat w formacie wyciągu bazy (`automat/prompty/baza-wyciag.md`): nagłówek z samą nazwą firmy, bez
        „ · ”, a pod nim fakt „Stanowisko”. Każdy nagłówek poza „Przekrojowe” to rola, więc bez dat zamyka poziom 2."""
        self.zmien(RDZEN + "doswiadczenie.md", "## Agencja Wzorowa · 2019 – 2021", "## Agencja Wzorowa")
        tekst = (self.baza / RDZEN / "doswiadczenie.md").read_text(encoding="utf-8")
        self.assertIn("## Agencja Wzorowa\n\n- **Stanowisko** — ", tekst, "warunek testu: pod nagłówkiem fakt „Stanowisko”")

    def usun_linie(self, plik: str, fragment: str) -> None:
        p = self.baza / plik
        linie = p.read_text(encoding="utf-8").splitlines(keepends=True)
        zostaja = [x for x in linie if fragment not in x]
        self.assertLess(len(zostaja), len(linie))
        p.write_text("".join(zostaja), encoding="utf-8")

    def poziom_w_toml(self) -> str:
        import re

        return re.search(
            r"^poziom = (\d)",
            self.plik("automat.toml").read_text(encoding="utf-8"),
            re.M,
        ).group(1)

    def wyslij_poziom(self, poziom: str):
        pola = self.formularz("samodzielnosc")
        pola["poziom"] = [poziom]
        return self.post(ADRES, pola)

    def pasek(self) -> str:
        kod, html, _ = self.get("")
        self.assertEqual(kod, 200)
        return html


class TestBazaGotowa(Blokada):
    def test_wzor_anny_pozwala_na_poziom_2(self):
        self.assertEqual(bg.gotowosc(self.baza)["blokada"], "")
        kod, _, nag = self.wyslij_poziom("2")
        self.assertEqual(kod, 303, nag)
        self.assertEqual(self.poziom_w_toml(), "2")


class TestBazaNiegotowa(Blokada):
    def sprawdz_odmowe(self, zdanie: str):
        self.assertEqual(bg.gotowosc(self.baza)["blokada"], zdanie)
        kod, html, _ = self.wyslij_poziom("2")
        self.assertEqual(kod, 400)
        self.assertIn(escape(zdanie), html)
        self.assertIn("Nic nie zapisałem", html)
        self.assertEqual(self.poziom_w_toml(), "1")  # plik bez zmian
        self.assertIn(
            escape(zdanie), self.pasek()
        )  # to samo zdanie co na pasku pulpitu

    def test_czerwony_rdzen_daje_400_z_tym_samym_zdaniem_co_pasek(self):
        self.rola_bez_dat()
        self.sprawdz_odmowe(ZDANIE_DAT)

    def test_rola_bez_dat_i_bez_stanowiska_tez_daje_400(self):
        """Stanowisko trafiło do niepewnych albo zostało odznaczone: zostają same obowiązki, poziom 2 dalej zamknięty."""
        self.rola_bez_dat()
        self.usun_linie(RDZEN + "doswiadczenie.md", "asystentka marketingu")
        tekst = (self.baza / RDZEN / "doswiadczenie.md").read_text(encoding="utf-8")
        self.assertIn("## Agencja Wzorowa\n\n- Przygotowywała", tekst, "warunek testu: rola bez faktu „Stanowisko”")
        self.sprawdz_odmowe(ZDANIE_DAT)

    def test_czerwone_granice_daja_400_z_tym_samym_zdaniem_co_pasek(self):
        self.usun_linie(RDZEN + "jezyki.md", "⛔")
        self.usun_linie(RDZEN + "swiadome-braki.md", "asystentów AI")
        self.sprawdz_odmowe(ZDANIE_GRANIC)

    def test_oba_swiatla_czerwone_to_jedno_zdanie_z_obu_powodow(self):
        self.rola_bez_dat()
        self.usun_linie(RDZEN + "jezyki.md", "⛔")
        self.usun_linie(RDZEN + "swiadome-braki.md", "asystentów AI")
        self.sprawdz_odmowe(f"{ZDANIE_DAT} {ZDANIE_GRANIC}")

    def test_pusta_baza_to_400(self):
        shutil.rmtree(self.baza / "baza-nowa")
        self.sprawdz_odmowe("Baza faktów jest jeszcze pusta.")

    def test_poziom_1_zapisuje_sie_przy_czerwonej_bazie(self):
        self.rola_bez_dat()
        kod, _, _ = self.wyslij_poziom("1")
        self.assertEqual(kod, 303)

    def test_inne_pole_zakladki_zapisuje_sie_przy_poziomie_1_i_czerwonej_bazie(self):
        self.rola_bez_dat()
        pola = self.formularz("samodzielnosc")
        pola["limit_cv_dziennie"] = ["7"]
        kod, _, _ = self.post(ADRES, pola)
        self.assertEqual(kod, 303)
        self.assertIn(
            "limit_cv_dziennie = 7",
            self.plik("automat.toml").read_text(encoding="utf-8"),
        )


class TestPoziomJuzDwa(Blokada):
    poziom_w_pliku = 2

    def test_zapis_innego_pola_przy_niezmienionym_poziomie_2_nie_jest_blokowany(self):
        self.rola_bez_dat()
        self.assertNotEqual(bg.gotowosc(self.baza)["blokada"], "")
        pola = self.formularz("samodzielnosc")
        self.assertEqual(pola["poziom"], ["2"])
        pola["limit_cv_dziennie"] = ["8"]
        kod, _, _ = self.post(ADRES, pola)
        self.assertEqual(kod, 303)
        self.assertEqual(self.poziom_w_toml(), "2")

    def test_zejscie_z_poziomu_2_na_1_przy_czerwonej_bazie_jest_mozliwe(self):
        self.rola_bez_dat()
        kod, _, _ = self.wyslij_poziom("1")
        self.assertEqual(kod, 303)
        self.assertEqual(self.poziom_w_toml(), "1")


if __name__ == "__main__":
    unittest.main()
