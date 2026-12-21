"""Testy schematu ustawień: pokrycie kluczy z wzorów, unikalność nazw, sprawdzanie wartości, zbieranie zmian, kopie kluczy."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pomoc_ustawienia as pu  # noqa: E402

from automat import ustawienia_klucze as uk  # noqa: E402
from automat import ustawienia_schemat as us  # noqa: E402
from automat.konfiguracja import modele_plik  # noqa: E402
from automat.ustawienia_typy import USUN, BladWartosci, Klucz, fabryka, parsuj  # noqa: E402
from czujka import konfiguracja as ck  # noqa: E402


class TestSchemat(unittest.TestCase):
    def test_pokrycie_wzorow_jest_pelne(self):
        self.assertEqual(us.braki_pokrycia(pu.WZORY), [])

    def test_pokrycie_wykrywa_nowy_klucz_w_pliku(self):
        with tempfile.TemporaryDirectory() as d:
            pu.kopia_wzorow(Path(d))
            plik = Path(d) / "automat.toml"
            plik.write_text(
                plik.read_text(encoding="utf-8").replace(
                    "okno_dni = 7", "okno_dni = 7\nnowy_klucz = 1"
                ),
                encoding="utf-8",
            )
            self.assertEqual(us.braki_pokrycia(d), ["automat.toml: nowy_klucz"])

    def test_nazwy_sa_unikalne_a_typy_znane(self):
        nazwy = [k.nazwa for k in uk.KLUCZE]
        self.assertEqual(len(nazwy), len(set(nazwy)))
        from automat.ustawienia_typy import TYPY

        for k in uk.KLUCZE:
            self.assertIn(k.typ, TYPY, k.nazwa)
            self.assertIn(k.plik, uk.PLIKI_NAZWY, k.nazwa)
            self.assertIn(k.zakladka, [a for a, _, _ in uk.ZAKLADKI], k.nazwa)

    def test_schemat_zgodny_z_czytnikami(self):
        """Etapy modeli i portale czujki w schemacie to dokładnie te, które znają czytniki."""
        etapy = {k.sciezka[1] for k in uk.KLUCZE if k.sciezka[0] == "nadpisania"}
        self.assertEqual(etapy, set(modele_plik.ETAPY))
        portale = {k.sciezka[1] for k in uk.KLUCZE if k.nazwa.endswith(".wlaczony")}
        self.assertEqual(portale, set(ck.DOMYSLNE))
        self.assertEqual(len(portale), 13)

    def test_kazdy_klucz_ma_wartosc_domyslna_albo_wymagany_odczyt(self):
        for k in uk.KLUCZE:
            if k.typ in ("grupy",):
                continue
            self.assertTrue(k.etykieta and k.sekcja, k.nazwa)

    def test_zakres_liczby_i_kolejnosc_progow(self):
        k = uk.po_nazwie()["progi_kolejki"]
        self.assertEqual(parsuj(k, ["85", "75"], None), [85, 75])
        with self.assertRaises(BladWartosci):
            parsuj(k, ["50", "80"], None)
        with self.assertRaises(BladWartosci):
            parsuj(k, ["101", "75"], None)
        with self.assertRaises(BladWartosci):
            parsuj(uk.po_nazwie()["okno_dni"], ["abc"], 7)

    def test_wagi_wymogow_i_wartosc_czesciowo(self):
        klucze = uk.po_nazwie()
        for nazwa, domyslna, dobre, zle in (
            ("ocena.waga_kluczowy", 3, (("1", 1), ("5", 5)), ("0", "-1", "1,5", "abc")),
            ("ocena.waga_mile_widziany", 1, (("1", 1), ("2", 2)), ("0", "abc")),
            ("ocena.wartosc_czesciowo", 0.5, (("0", 0.0), ("0,25", 0.25), ("1", 1.0)), ("-0,1", "1,1", "abc")),
        ):
            k = klucze[nazwa]
            self.assertEqual((k.plik, k.sekcja, k.zakladka, k.domyslna), ("O", "Punktacja dopasowania", "ocena", domyslna))
            self.assertIn("mile widziany", k.opis)
            for tekst, wartosc in dobre:
                self.assertEqual(parsuj(k, [tekst], None), wartosc)
            for tekst in zle:
                with self.assertRaises(BladWartosci, msg=f"{nazwa}={tekst}"):
                    parsuj(k, [tekst], None)

    def test_opis_uzyj_oceny_dubla_mowi_o_identycznej_liscie_wymogow(self):
        k = uk.po_nazwie()["ocena.uzyj_oceny_dubla"]
        self.assertIn("wymogów", k.opis.lower())
        self.assertIn("bliźniaka", k.opis.lower())

    def test_wartosc_niezmieniona_przechodzi_nawet_poza_zakresem(self):
        k = uk.po_nazwie()["okno_dni"]
        self.assertEqual(parsuj(k, ["99"], 99), 99)
        with self.assertRaises(BladWartosci):
            parsuj(k, ["98"], 99)

    def test_wybor_poza_lista_tylko_gdy_niezmieniony(self):
        k = uk.po_nazwie()["poziom"]
        self.assertEqual(parsuj(k, ["3"], 3), 3)
        with self.assertRaises(BladWartosci):
            parsuj(k, ["3"], 1)
        self.assertEqual(parsuj(k, ["2"], 1), 2)

    def test_email_pole_wymagane_i_usuniecie_pustego_opcjonalnego(self):
        self.assertEqual(parsuj(uk.po_nazwie()["email"], ["a@b.pl"], ""), "a@b.pl")
        for zle in ("", "bez-malpy", "a@b"):
            with self.assertRaises(BladWartosci):
                parsuj(uk.po_nazwie()["email"], [zle], "x@y.pl")
        self.assertIs(parsuj(uk.po_nazwie()["stopka.pl"], [""], "<p>x</p>"), USUN)

    def test_sekret_przyjmuje_tylko_wskazanie(self):
        k = uk.po_nazwie()["model.klucz"]
        self.assertEqual(parsuj(k, ["plik:/tmp/x"], ""), "plik:/tmp/x")
        self.assertEqual(parsuj(k, [""], "plik:/tmp/x"), "")
        with self.assertRaises(BladWartosci):
            parsuj(k, ["sk-ant-surowy-klucz"], "")

    def test_godziny_i_minuty_zapisuja_sekundy(self):
        self.assertEqual(
            parsuj(uk.po_nazwie()["portale.linkedin.okno_zasiew_s"], ["3"], 7200), 10800
        )
        self.assertEqual(
            parsuj(uk.po_nazwie()["limity.czekaj_na_potwierdzenie_s"], ["20"], 1800), 1200
        )


class TestZbierzZmiany(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        self.katalog = tempfile.TemporaryDirectory()
        self.addCleanup(self.katalog.cleanup)
        self.dir = Path(self.katalog.name)
        pu.kopia_wzorow(self.dir)
        self.dane = {l: us.wczytaj(self.dir / uk.PLIKI_NAZWY[l])[0] for l in "ACKMOW"}

    def pola_z_pliku(self, zakladka):
        from automat import ustawienia_kontrolki as ctl

        return {
            k.nazwa: ctl.teksty(k, us.obecna(k, self.dane[k.plik]), None)
            for k in uk.dla_zakladki(zakladka)
            if k.typ != "grupy"
        }

    def test_nic_nie_zmienione_to_brak_zmian_na_kazdej_zakladce(self):
        for adres, _, _ in uk.ZAKLADKI:
            zm, bl = us.zbierz_zmiany(
                uk.dla_zakladki(adres), self.pola_z_pliku(adres), self.dane
            )
            self.assertEqual((zm, bl), ({}, {}), adres)

    def test_zmiana_jednej_wartosci_to_jedna_zmiana(self):
        pola = self.pola_z_pliku("ocena")
        pola["okno_dni"] = ["12"]
        zm, bl = us.zbierz_zmiany(uk.dla_zakladki("ocena"), pola, self.dane)
        self.assertEqual((zm, bl), ({"A": {("okno_dni",): 12}}, {}))

    def test_blad_zakresu_nie_daje_zmian(self):
        pola = self.pola_z_pliku("ocena")
        pola["progi_kolejki"] = ["50", "80"]
        zm, bl = us.zbierz_zmiany(uk.dla_zakladki("ocena"), pola, self.dane)
        self.assertEqual(list(bl), ["progi_kolejki"])

    def test_brakujace_pole_formularza_to_blad(self):
        pola = self.pola_z_pliku("ocena")
        del pola["okno_dni"]
        self.assertIn(
            "okno_dni", us.zbierz_zmiany(uk.dla_zakladki("ocena"), pola, self.dane)[1]
        )

    def test_sufit_okna_nie_moze_byc_mniejszy_od_zasiewu(self):
        pola = self.pola_z_pliku("szukanie")
        pola["portale.linkedin.okno_zasiew_s"] = ["48"]
        pola["portale.linkedin.okno_sufit_s"] = ["24"]
        bl = us.zbierz_zmiany(uk.dla_zakladki("szukanie"), pola, self.dane)[1]
        self.assertEqual(list(bl), ["portale.linkedin.okno_sufit_s"])

    def test_chrome_wymaga_programu_i_profilu(self):
        pola = self.pola_z_pliku("konta")
        pola["przegladarka.rodzaj"] = ["chrome"]
        bl = us.zbierz_zmiany(uk.dla_zakladki("konta"), pola, self.dane)[1]
        self.assertEqual(set(bl), {"przegladarka.program", "przegladarka.profil"})

    def test_klucz_nieobecny_w_pliku_i_rowny_domyslnej_nie_jest_dopisywany(self):
        pola = self.pola_z_pliku("konta")
        pola["przegladarka.limit_startu_s"] = [
            "30"
        ]  # domyślna; w kopii wzoru klucz jest tylko w komentarzu
        zm, bl = us.zbierz_zmiany(uk.dla_zakladki("konta"), pola, self.dane)
        self.assertEqual((zm, bl), ({}, {}))
        pola["przegladarka.limit_startu_s"] = ["45"]
        self.assertEqual(
            us.zbierz_zmiany(uk.dla_zakladki("konta"), pola, self.dane)[0],
            {"W": {("przegladarka", "limit_startu_s"): 45}},
        )

    def test_wartosc_trafia_do_wszystkich_kopii(self):
        """Klucz z kopiami w kilku plikach zmienia się wszędzie (mechanizm dubli magazynu z planu)."""
        k = fabryka("ocena")(
            "magazyn_probny",
            "O",
            "tekst",
            "Probne",
            "Plik ofert",
            kopie=(("A", ("sqlite", "plik")), ("C", ("magazyn", "plik"))),
        )
        k = Klucz(**{**k.__dict__, "sciezka": ("sqlite", "plik")})
        dane = {
            "O": {"sqlite": {"plik": "stary.db"}},
            "A": {"sqlite": {"plik": "stary.db"}},
            "C": {"magazyn": {"plik": "stary.db"}},
        }
        zm, bl = us.zbierz_zmiany((k,), {"magazyn_probny": ["nowy.db"]}, dane)
        self.assertEqual(bl, {})
        self.assertEqual(
            zm,
            {
                "O": {("sqlite", "plik"): "nowy.db"},
                "A": {("sqlite", "plik"): "nowy.db"},
                "C": {("magazyn", "plik"): "nowy.db"},
            },
        )

    def test_grupy_linkedin_dodanie_i_usuniecie(self):
        k = uk.po_nazwie()["portale.linkedin.grupy"]
        pola = {
            f"{us.PREFIKS_GRUP}.{g}": ["\n".join(f)]
            for g, f in us.grupy_z_pliku(self.dane["C"])
        }
        pola[us.NOWA_NAZWA], pola[us.NOWE_FRAZY] = ["nowa"], ["AI Lead\nAI Coach"]
        pola[f"{us.PREFIKS_GRUP}.marketing"] = [""]
        zm, bl = us.zbierz_zmiany((k,), pola, self.dane)
        self.assertEqual(bl, {})
        self.assertEqual(
            zm["C"][("portale", "linkedin", "kolejnosc")],
            ["wdrozenia", "szkoleniowe", "nowa"],
        )
        self.assertIs(zm["C"][("portale", "linkedin", "grupy", "marketing")], USUN)
        self.assertEqual(
            zm["C"][("portale", "linkedin", "grupy", "nowa")], ["AI Lead", "AI Coach"]
        )
        pola[us.NOWA_NAZWA] = ["zła nazwa!"]
        self.assertIn(us.NOWA_NAZWA, us.zbierz_zmiany((k,), pola, self.dane)[1])


if __name__ == "__main__":
    unittest.main()


def test_dawny_limit_wysylki_jest_widoczny_przed_zapisem(tmp_path):
    from automat.ustawienia_schemat import wczytaj

    plik = tmp_path / "wysylka-mac.toml"
    dawny = "czekaj_na_lu" + "kasza_s"
    plik.write_text(f"[limity]\n{dawny} = 510\n", encoding="utf-8")
    dane, _ = wczytaj(plik)
    assert dane["limity"] == {"czekaj_na_potwierdzenie_s": 510}
    plik.write_text(f"[limity]\n{dawny} = 510\nczekaj_na_potwierdzenie_s = 600\n", encoding="utf-8")
    dane, _ = wczytaj(plik)
    assert dane["limity"] == {"czekaj_na_potwierdzenie_s": 600}
