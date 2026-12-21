"""Rozmowa „Czego szukasz”: frazy bez odrzuconych szczebli i wzorce pokazywane zwykłymi słowami (karta cv-match-270).

Zmyślona księgowa z Poznania i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera.

1. Stanowiska LinkedIna, frazy Pracuj.pl i frazy zagraniczne pasujące do słów odrzuconych szczebli (albo słów odrzucenia
   z pytań CV) nie trafiają do `czujka.toml` ani do podsumowania; podsumowanie mówi o pominięciu jednym zdaniem, a grupa
   LinkedIna pusta po odsiewie znika z grup i z kolejności. Przy wybranych szczeblach te same pozycje zostają.
2. Żadna wiadomość asystenta w rozmowie (podsumowanie, zapowiedź usuwanych ustawień, wiadomość po zmianie tekstem)
   nie zawiera składni wzorca „*”, a pliki ustawień dalej mają wzorce.
"""

import unittest

from test_kreator_rozmowa import FRAZY, Podstawa
from test_kreator_rozmowa_liczby_zagranica import zmiana

from automat import start_rozmowa_odsiew as ro
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import strona_start

TRZY = ("Chief Accountant", "Senior Accountant", "Kierownik działu księgowości")
SZCZEBLE = {
    **FRAZY,
    "linkedin": [{"grupa": "Księgowość", "stanowiska": ["Accountant", "Chief Accountant", "Senior Accountant"]},
                 {"grupa": "Kierownictwo", "stanowiska": ["Kierownik działu księgowości"]}],
    "pracuj": ["księgowa", "Kierownik działu księgowości", "Księgowa w biurze rachunkowym"],
    "zagraniczne": ["accountant", "Chief Accountant", "Senior Accountant"],
}
WZORCE = {**FRAZY, "rdzen": ["księgow*", "*biuro rachunkowe*", "rozrachun*"]}


class Rozmowa(Podstawa):
    def kroki(self, poziom, cv="tak"):
        strona_start.strona(self.w, 2)
        for pola in (dict(odp="gotowe", wyb__obszary=["Księgowość"]), dict(odp=f"cv_0={cv}"),
                     dict(odp="gotowe", wyb__poziom=list(poziom)), dict(odp="gotowe", wyb__tryb=["zdalna"]),
                     dict(odp="stawka=0"), dict(odp="umowa="), dict(odp="zagranica=tak")):
            odp = self.post(**pola)
            self.assertEqual(odp.kod, 303, (pola, self.ostatnia()["tekst"]))

    def zapisz(self):
        self.assertEqual(self.post(odp="podsumowanie=zapisz").kod, 303, self.ostatnia()["tekst"])
        self.assertTrue(rs.wczytaj(self.kon)["zapisano"], self.ostatnia()["tekst"])

    def czujka(self) -> str:
        return (self.config / "czujka.toml").read_text(encoding="utf-8")

    def agent(self) -> str:
        return "\n".join(m["tekst"] for m in rs.wczytaj(self.kon)["wiadomosci"] if m["rola"] == "Agent")


class TestOdrzuconeSzczeble(Rozmowa):
    def setUp(self):
        super().setUp()
        self.model.odpowiedzi["frazy"] = SZCZEBLE

    def test_tylko_specjalista_pomija_trzy_stanowiska(self):
        self.kroki(["specjalista"])
        pod = self.ostatnia()["tekst"]
        listy = "\n".join(l for l in pod.splitlines() if l.startswith(("- LinkedIn:", "- Pracuj.pl:", "- Zagraniczne")))
        self.assertIn("Accountant", listy)
        for s in TRZY:
            self.assertNotIn(s, listy)
        zdanie = next(l for l in pod.splitlines() if l.startswith("- Pomijam Chief"))
        for s in TRZY:
            self.assertIn(s, zdanie)
        self.assertIn("odrzucasz stanowiska dyrektorskie, seniorskie i kierownicze.", zdanie)
        self.assertEqual(zdanie.count("Pomijam"), 1)
        self.zapisz()
        tekst, c = self.czujka(), self.toml("czujka.toml")
        for s in TRZY:
            self.assertNotIn(s, tekst)
        li = c["portale"]["linkedin"]
        self.assertEqual(li["grupy"], {"ksiegowosc": ["Accountant"]})
        self.assertEqual(li["kolejnosc"], ["ksiegowosc"])  # pusta grupa „Kierownictwo” znika
        self.assertEqual(c["portale"]["pracuj"]["frazy"], ["księgowa", "Księgowa w biurze rachunkowym"])
        self.assertIn("chief*", li["filtry"]["tytul_zakazane"])  # filtr tytułu dalej ma wzorce

    def test_zmiana_tekstem_mowi_o_pominieciu(self):
        """Prośba tekstem o stanowisko odrzuconego szczebla: zapis go pomija, a wiadomość mówi o tym jednym zdaniem."""
        self.kroki(["specjalista"])
        nowa = {**SZCZEBLE, "pracuj": [*SZCZEBLE["pracuj"], "Dyrektor finansowy"]}
        self.model.odpowiedzi["zmiana"] = zmiana(nowa, "Dodaję Dyrektor finansowy.")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj dyrektora finansowego").kod, 303)
        zdanie = self.ostatnia()["tekst"].split("\n\n", 1)[0]
        self.assertEqual(zdanie, "Pomijam Dyrektor finansowy: odrzucasz stanowiska dyrektorskie.")
        self.zapisz()
        self.assertNotIn("Dyrektor finansowy", self.czujka())

    def test_wybrane_szczeble_zostawiaja_wszystkie(self):
        self.kroki(["starszy", "kierownik", "dyrektor"])
        pod = self.ostatnia()["tekst"]
        self.assertNotIn("Pomijam Chief", pod)
        for s in TRZY:
            self.assertIn(s, pod)
        self.zapisz()
        c = self.toml("czujka.toml")
        self.assertEqual(c["portale"]["linkedin"]["kolejnosc"], ["ksiegowosc", "kierownictwo"])
        self.assertEqual(c["portale"]["linkedin"]["grupy"]["kierownictwo"], ["Kierownik działu księgowości"])
        self.assertIn("Kierownik działu księgowości", c["portale"]["pracuj"]["frazy"])

    def test_slowa_odrzucenia_z_cv(self):
        """Odpowiedź „nie” na pytanie z CV odsiewa frazę pasującą do jego słów tytułu, z opisem z CV."""
        self.kroki(["starszy", "kierownik", "dyrektor"], cv="nie")
        self.assertIn("- Pomijam Księgowa w biurze rachunkowym: odrzucasz oferty biur rachunkowych.", self.ostatnia()["tekst"])
        self.zapisz()
        self.assertNotIn("Księgowa w biurze rachunkowym", self.czujka())

    def test_odsiew_tym_samym_filtrem_co_czujka(self):
        """Kontrprzykład: „Accountant” i „Kierownik” bez gwiazdki nie zawierają odrzuconego słowa, więc zostają."""
        p, pominiete = ro.odsiej({"pracuj": ["Accountant", "Chiefly Accountant", "Head of Finance", "Kierownik"]},
                                 [("stanowiska dyrektorskie", rz.SLOWA_POZIOMU["dyrektor"]),
                                  ("stanowiska kierownicze", ("manager", "head of*"))])
        self.assertEqual(p["pracuj"], ["Accountant", "Kierownik"])
        self.assertEqual(pominiete, [("Chiefly Accountant", "stanowiska dyrektorskie"), ("Head of Finance", "stanowiska kierownicze")])

    def test_ta_sama_nazwa_raz(self):
        """Ta sama pozycja z LinkedIna i Pracuj.pl (inna wielkość liter) jest w zdaniu o pominięciu raz."""
        _, pominiete = ro.odsiej({"linkedin": [{"grupa": "a", "stanowiska": ["Dyrektor finansowy"]}], "pracuj": ["dyrektor finansowy"]},
                                 [("stanowiska dyrektorskie", rz.SLOWA_POZIOMU["dyrektor"])])
        self.assertEqual(ro.zdanie(pominiete), "Pomijam Dyrektor finansowy: odrzucasz stanowiska dyrektorskie.")

    def test_po_dodaj_mimo_to_tylko_pominiecie(self):
        """„Dodaj mimo to” dla stanowiska odrzuconego szczebla: zapis bez niego i bez zapowiedzi „Dodane”."""
        self.kroki(["specjalista"])
        nowa = {**SZCZEBLE, "pracuj": [*SZCZEBLE["pracuj"], "Dyrektor finansowy"]}
        self.model.odpowiedzi["zmiana"] = {**zmiana(nowa, "Dodaję."), "sprzecznosc": "W CV nie ma kierowania. Dodać mimo to?"}
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj dyrektora finansowego").kod, 303)
        self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
        self.assertTrue(self.ostatnia()["tekst"].startswith("Zapisane. Pomijam Dyrektor finansowy: odrzucasz stanowiska dyrektorskie."),
                        self.ostatnia()["tekst"])
        self.assertNotIn("Dyrektor finansowy", self.czujka())


class TestWzorceZwyklymiSlowami(Rozmowa):
    def test_druga_rozmowa_bez_gwiazdek(self):
        self.model.odpowiedzi["frazy"] = WZORCE
        self.kroki(["specjalista"], cv="nie")
        self.zapisz()
        rs.usun(self.kon)  # druga rozmowa zastępuje ustawienia pierwszej
        self.model.odpowiedzi["frazy"] = {**FRAZY, "rdzen": ["accountant"]}
        self.kroki(["specjalista", "starszy"])
        pod = self.ostatnia()["tekst"]
        self.assertIn("Zastępuję dotychczasowe ustawienia", pod)
        for slowo in ("księgow…", "biuro rachunkowe", "rozrachun…"):
            self.assertIn(slowo, pod)
        self.model.odpowiedzi["zmiana"] = zmiana({**FRAZY, "rdzen": ["accountant", "kontroling*", "*controll*"]},
                                                 "Dodaję kontroling* do słów tytułu.")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj kontroling").kod, 303)
        self.assertIn("dodaję „kontroling…”, „controll”", self.ostatnia()["tekst"])
        self.assertNotIn("*", self.agent())
        self.zapisz()
        self.assertNotIn("*", self.agent())
        c = self.toml("czujka.toml")
        self.assertIn("kontroling*", c["filtry"]["tytul_rdzen"])  # zapis dalej dostaje wzorce


class TestOknoJakMakieta(unittest.TestCase):
    def test_karta_rozmowy_bez_marginesu(self):
        """Okno rozmowy wypełnia kartę jak na makiecie 4: reguła karty bez paddingu jest silniejsza niż wspólna `.cv-card`."""
        from automat import start_widok

        css = start_widok.START_CSS
        self.assertIn(".onboarding-shell .cv-card {\n  padding: 16px 20px;", css)  # wspólna reguła kart kreatora
        self.assertIn(".onboarding-shell .cv-card.kr-czat-karta{padding:0;", css)


class TestTekstem(unittest.TestCase):
    def test_wzorce(self):
        for wzorzec, tekst in (("rozrachun*", "rozrachun…"), ("*biuro rachunkowe*", "biuro rachunkowe"), ("księgowa", "księgowa"),
                               ("head of*", "head of…"), ("*ledger", "…ledger"),
                               ("wynagrodze*, rozrachun*, ledger", "wynagrodze…, rozrachun…, ledger"),
                               ("„*poland*”, „*europe*”", "„poland”, „europe”")):
            with self.subTest(wzorzec):
                self.assertEqual(ro.tekstem(wzorzec), tekst)


if __name__ == "__main__":
    unittest.main()
