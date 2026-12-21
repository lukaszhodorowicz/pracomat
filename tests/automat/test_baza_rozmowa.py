"""Testy rozmowy uzupełniającej (automat/baza_rozmowa.py, baza_paczki.py, baza_odpowiedz.py) na kopii bazy Anny, atrapa modelu."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pomoc import KORZEN

from automat import baza_czytaj as bc
from automat import baza_paczki as bpk
from automat import obca_tresc as obca
from automat import baza_propozycja as bp
from automat import baza_rozmowa as br
from automat import baza_zapis as bz
from automat import stan as st

WZOR = KORZEN / "dane" / "przyklad"
DOSW = bp.DOSWIADCZENIE
UZYCIE = {
    "we": 900,
    "we_cache_odczyt": 0,
    "we_cache_zapis": 0,
    "wy": 120,
    "usd": 0.0042,
}


class BladModelu(RuntimeError):
    pass


class Atrapa:
    """Brama zwracająca kolejne gotowe odpowiedzi i zapamiętująca wywołania."""

    BladModelu = BladModelu

    def __init__(self, *odpowiedzi):
        self.odpowiedzi = [json.dumps(o, ensure_ascii=False) for o in odpowiedzi]
        self.wywolania = []

    def zapytaj(self, krok, system, tresc, model, timeout, prob=1, system_staly=""):
        self.wywolania.append({"krok": krok, "system": system, "tresc": tresc})
        return self.odpowiedzi.pop(0), dict(UZYCIE)


def kopia_anny(test, bez_dat_agencji=False) -> Path:
    d = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, d, ignore_errors=True)
    shutil.copytree(WZOR, d / "dane")
    if bez_dat_agencji:
        p = d / "dane" / "baza-nowa" / DOSW
        p.write_text(
            p.read_text(encoding="utf-8").replace(
                "## Agencja Wzorowa · 2019 – 2021", "## Agencja Wzorowa"
            ),
            encoding="utf-8",
        )
    return d / "dane"


def plik(dane, wzgl=DOSW) -> Path:
    return dane / "baza-nowa" / wzgl


def paczka5(n_stanowisk, na_stanowisko=6):
    return {
        "pytania": [
            {
                "stanowisko": f"specjalista {i}",
                "temat": "kampanie płatne",
                "tresc": f"Pytanie {i}.{j}: z jakich narzędzi korzystasz?",
            }
            for i in range(n_stanowisk)
            for j in range(na_stanowisko)
        ]
    }


class TestPaczki(unittest.TestCase):
    def test_bez_dat_agencji_paczka_1_ma_jedno_pytanie_o_daty_tej_firmy(self):
        dane = kopia_anny(self, bez_dat_agencji=True)
        r = br.zacznij(dane)
        p1 = [p for p in r["pytania"] if p["paczka"] == 1]
        daty = [p for p in p1 if p["rodzaj"] == "daty"]
        self.assertEqual(len(daty), 1)
        self.assertEqual(daty[0]["kontekst"]["firma"], "Agencja Wzorowa")
        self.assertIn("Agencja Wzorowa", daty[0]["tresc"])

    def test_pelna_anna_nie_ma_pytan_o_daty_a_agencja_dostaje_zakres_i_liczbe(self):
        r = br.zacznij(kopia_anny(self))
        self.assertEqual([p for p in r["pytania"] if p["rodzaj"] == "daty"], [])
        self.assertEqual(
            [
                (p["rodzaj"], p["kontekst"]["firma"])
                for p in r["pytania"]
                if p["paczka"] in (1, 2)
            ],
            [("zakres", "Agencja Wzorowa"), ("liczby", "Agencja Wzorowa")],
        )

    def test_pytania_bez_nazw_plikow_i_slow_systemu(self):
        r = br.zacznij(
            kopia_anny(self, bez_dat_agencji=True), ["specjalista ds. marketingu"]
        )
        for p in r["pytania"]:
            for slowo in (".md", "⛔", "⚠", "uzupełnij", "luk"):
                self.assertNotIn(slowo, p["tresc"])

    def test_limit_25_pytan_z_paczka_5(self):
        dane = kopia_anny(self, bez_dat_agencji=True)
        atrapa = Atrapa(paczka5(8))
        r = br.zacznij(dane, [f"specjalista {i}" for i in range(8)], atrapa, "m")
        self.assertEqual(len(r["pytania"]), br.LIMIT)
        self.assertLessEqual(len(br.wczytaj(dane)["pytania"]), 25)
        self.assertIn("<limit>", atrapa.wywolania[0]["tresc"])
        self.assertTrue(obca.w_granicach(atrapa.wywolania[0]["tresc"], "specjalista 0"))
        self.assertEqual(atrapa.wywolania[0]["krok"], "baza_pytania")

    def test_paczka_5_odrzuca_slowa_systemu_obce_stanowiska_i_nadmiar(self):
        surowe = {
            "pytania": [
                {
                    "stanowisko": "Specjalista SEO",
                    "temat": "Pozycjonowanie",
                    "tresc": "Jakich narzędzi do SEO używasz?",
                },
                {
                    "stanowisko": "specjalista seo",
                    "temat": "pozycjonowanie",
                    "tresc": "Uzupełnij lukę w bazie.",
                },
                {"stanowisko": "kierownik", "temat": "x", "tresc": "Obce stanowisko?"},
            ]
            + [
                {
                    "stanowisko": "specjalista SEO",
                    "temat": "seo",
                    "tresc": f"Pytanie {i}?",
                }
                for i in range(10)
            ]
        }
        p = bpk.pytania_z_modelu(surowe, ["specjalista SEO"], limit=20)
        self.assertEqual(len(p), bpk.NA_STANOWISKO)
        self.assertEqual(p[0]["kontekst"]["plik"], "10-umiejetnosci/pozycjonowanie.md")
        self.assertEqual(p[0]["tresc"], "Jakich narzędzi do SEO używasz?")


class TestWznowienie(unittest.TestCase):
    def test_przerwanie_i_powrot_wraca_do_tego_samego_ekranu(self):
        dane = kopia_anny(self, bez_dat_agencji=True)
        r = br.zacznij(
            dane, [f"specjalista {i}" for i in range(2)], Atrapa(paczka5(2, 3)), "m"
        )
        self.assertGreater(br.liczba_ekranow(r), 1)
        self.assertEqual(br.biezacy_ekran(r), 0)
        for p in br.ekran(r, 0):
            br.pomin(dane, p["id"])
        br.pomin(
            dane, br.ekran(r, 1)[0]["id"]
        )  # ekran 2 zaczęty, przerwany po jednym pytaniu
        wznowiona = br.zacznij(
            dane, ["inne"], Atrapa(), "m"
        )  # bez od_nowa: wczytuje, nie układa od nowa
        self.assertEqual(
            [p["id"] for p in wznowiona["pytania"]], [p["id"] for p in r["pytania"]]
        )
        self.assertEqual(
            br.biezacy_ekran(json.loads((dane / br.PLIK).read_text(encoding="utf-8"))),
            1,
        )
        self.assertEqual(br.postep(wznowiona)["pominiete"], 6)

    def test_koniec_rozmowy(self):
        dane = kopia_anny(self)
        r = br.zacznij(dane)
        for p in r["pytania"]:
            br.pomin(dane, p["id"])
        self.assertIsNone(br.biezacy_ekran(br.wczytaj(dane)))


class TestOdpowiedz(unittest.TestCase):
    def _zakres(self, dane):
        r = br.zacznij(dane)
        return next(p for p in r["pytania"] if p["rodzaj"] == "zakres")

    def test_zastepuje_daje_stary_nowy_a_zapis_nie_zmienia_liczby_linii(self):
        dane = kopia_anny(self)
        p = self._zakres(dane)
        stara = next(
            w for w in bc.wpisy(dane) if w["tresc"].startswith("Przygotowywała treści")
        )
        przed = plik(dane).read_text(encoding="utf-8")
        nowa = "Przygotowywała treści do mediów społecznościowych i raporty miesięczne dla pięciu klientów agencji."
        atrapa = Atrapa({"tresc": nowa, "znacznik": "", "zastepuje": stara["nr"]})
        baza = Path(tempfile.mkdtemp()) / "stan.db"
        self.addCleanup(shutil.rmtree, baza.parent, ignore_errors=True)
        stan = st.Stan(str(baza))
        self.addCleanup(stan.zamknij)
        props = br.odpowiedz(
            dane,
            p["id"],
            "Robiłam treści i raporty miesięczne dla pięciu klientów agencji.",
            atrapa,
            "m",
            stan,
        )
        self.assertEqual(len(props), 1)
        self.assertEqual(
            (props[0]["rodzaj"], props[0]["stara"], props[0]["tresc"]),
            ("zastap", stara["tresc"], nowa),
        )
        self.assertEqual(
            plik(dane).read_text(encoding="utf-8"),
            przed,
            "propozycja nie może nic zapisać",
        )
        tresc = atrapa.wywolania[0]["tresc"]
        self.assertTrue(obca.w_granicach(tresc, f"{stara['nr']}: Przygotowywała"))
        self.assertTrue(obca.w_granicach(tresc, "Robiłam treści i raporty miesięczne"))
        br.zatwierdz(dane, props)
        po = plik(dane).read_text(encoding="utf-8")
        self.assertEqual(len(po.splitlines()), len(przed.splitlines()))
        self.assertIn(nowa + " _(potw. ", po)
        self.assertEqual(br.pytanie(br.wczytaj(dane), p["id"])["stan"], "zapisane")
        wiersz = stan.db.execute("SELECT bieg, krok, usd, wynik FROM kroki").fetchall()
        self.assertEqual(
            [tuple(x) for x in wiersz], [("baza", "baza_odpowiedz", 0.0042, "ok")]
        )

    def test_bez_zastepuje_nowy_fakt_w_tej_roli(self):
        dane = kopia_anny(self)
        p = self._zakres(dane)
        props = br.odpowiedz(
            dane,
            p["id"],
            "Pisałam też posty na bloga.",
            Atrapa({"tresc": "Pisała posty na bloga.", "zastepuje": None}),
            "m",
        )
        self.assertEqual(
            (props[0]["rodzaj"], props[0]["sekcja"]),
            ("nowy", "Agencja Wzorowa · 2019 – 2021"),
        )
        przed = len(plik(dane).read_text(encoding="utf-8").splitlines())
        br.zatwierdz(dane, props)
        tekst = plik(dane).read_text(encoding="utf-8")
        self.assertEqual(len(tekst.splitlines()), przed + 1)
        rola = tekst[tekst.index("## Agencja Wzorowa") :].split("\n## ")[0]
        self.assertIn("Pisała posty na bloga.", rola)  # w sekcji tej roli, przed kolejnym nagłówkiem

    def test_liczba_spoza_odpowiedzi_i_wyzsza_ranga_zostawiaja_slowa_uzytkownika(self):
        dane = kopia_anny(self)
        p = self._zakres(dane)
        odp = "Pomagałam przy raportach dla klientów."
        for tresc in (
            "Przygotowywała raporty dla 12 klientów.",
            "Kierowała raportowaniem dla klientów.",
        ):
            props = br.odpowiedz(
                dane, p["id"], odp, Atrapa({"tresc": tresc, "zastepuje": 9}), "m"
            )
            self.assertEqual((props[0]["tresc"], props[0]["rodzaj"]), (odp, "nowy"))
            self.assertTrue(props[0]["uwaga"])

    def test_pusta_odpowiedz_bez_wywolania_modelu(self):
        dane = kopia_anny(self)
        atrapa = Atrapa()
        self.assertEqual(
            br.odpowiedz(dane, self._zakres(dane)["id"], "   ", atrapa, "m"), []
        )
        self.assertEqual(atrapa.wywolania, [])

    def test_daty_zmieniaja_naglowek_roli(self):
        dane = kopia_anny(self, bez_dat_agencji=True)
        r = br.zacznij(dane)
        p = next(x for x in r["pytania"] if x["rodzaj"] == "daty")
        przed = plik(dane).read_text(encoding="utf-8")
        props = br.odpowiedz(
            dane,
            p["id"],
            "od 2019 do 2021",
            Atrapa({"tresc": "2019 – 2021", "zastepuje": None}),
            "m",
        )
        self.assertEqual(
            (props[0]["rodzaj"], props[0]["stara"], props[0]["tresc"]),
            ("naglowek", "Agencja Wzorowa", "Agencja Wzorowa · 2019 – 2021"),
        )
        br.zatwierdz(dane, props)
        po = plik(dane).read_text(encoding="utf-8")
        self.assertIn("## Agencja Wzorowa · 2019 – 2021\n", po)
        self.assertEqual(len(po.splitlines()), len(przed.splitlines()))

    def test_daty_z_cyfra_spoza_odpowiedzi_nie_przechodza(self):
        dane = kopia_anny(self, bez_dat_agencji=True)
        p = next(x for x in br.zacznij(dane)["pytania"] if x["rodzaj"] == "daty")
        props = br.odpowiedz(
            dane, p["id"], "jakoś od 2019", Atrapa({"tresc": "2019 – 2021"}), "m"
        )
        self.assertEqual(props[0]["tresc"], "")
        self.assertTrue(props[0]["uwaga"])


class TestKandydaci(unittest.TestCase):
    def test_ta_sama_pogrubiona_nazwa_w_tym_samym_pliku_to_stary_nowy(self):
        dane = kopia_anny(self)
        p = bp.nowa(
            "p01",
            "00-rdzen/jezyki.md",
            "Angielski — poziom",
            "**Angielski** — poziom C1.",
            "",
            dane,
        )
        self.assertEqual(p["rodzaj"], "zastap")
        self.assertTrue(p["stara"].startswith("**Angielski** — poziom B2"))

    def test_stanowisko_tylko_w_tej_samej_roli(self):
        dane = kopia_anny(self)
        p = bp.nowa(
            "p01",
            DOSW,
            "Agencja Wzorowa · 2019 – 2021",
            "**Stanowisko** — młodsza specjalistka.",
            "",
            dane,
        )
        self.assertEqual(len(p["kandydaci"]), 1)
        self.assertEqual(p["stara"], "**Stanowisko** — asystentka marketingu.")


class TestPoRecenzji(unittest.TestCase):
    def test_daty_potem_liczby_trafiaja_do_tej_samej_roli(self):
        dane = kopia_anny(self, bez_dat_agencji=True)
        r = br.zacznij(dane)
        daty = next(x for x in r["pytania"] if x["rodzaj"] == "daty")
        liczby = next(x for x in r["pytania"] if x["rodzaj"] == "liczby")
        br.zatwierdz(dane, br.odpowiedz(dane, daty["id"], "2019 – 2021", Atrapa({"tresc": "2019 – 2021"}), "m"))
        atrapa = Atrapa({"tresc": "Obsługiwała 5 klientów.", "zastepuje": None})
        props = br.odpowiedz(dane, liczby["id"], "Obsługiwałam 5 klientów.", atrapa, "m")
        self.assertIn("Przygotowywała treści", atrapa.wywolania[0]["tresc"], "model widzi linie roli po zmianie nagłówka")
        br.zatwierdz(dane, props)
        tekst = plik(dane).read_text(encoding="utf-8")
        self.assertEqual(sum(x.startswith("## Agencja Wzorowa") for x in tekst.splitlines()), 1)
        rola = tekst[tekst.index("## Agencja Wzorowa · 2019 – 2021") :].split("\n## ")[0]
        self.assertIn("Obsługiwała 5 klientów.", rola)

    def test_mocniejsze_slowa_z_rozmowy_nie_przechodza(self):
        dane = kopia_anny(self)
        p = next(x for x in br.zacznij(dane)["pytania"] if x["rodzaj"] == "zakres")
        odp = "Pomagałam przy kampaniach."
        for tresc in ("Prowadziła kampanie.", "Odpowiadała za kampanie.", "Koordynowała kampanie."):
            props = br.odpowiedz(dane, p["id"], odp, Atrapa({"tresc": tresc}), "m")
            self.assertEqual(props[0]["tresc"], odp, tresc)
            self.assertTrue(props[0]["uwaga"])

    def test_blad_drugiej_propozycji_nie_dubluje_pierwszej(self):
        dane = kopia_anny(self)
        r = br.zacznij(dane)
        zakres = next(x for x in r["pytania"] if x["rodzaj"] == "zakres")
        liczby = next(x for x in r["pytania"] if x["rodzaj"] == "liczby")
        pierwsza = br.odpowiedz(dane, zakres["id"], "Pisałam posty.", Atrapa({"tresc": "Pisała posty."}), "m")[0]
        druga = {**pierwsza, "pytanie": liczby["id"], "rodzaj": "zastap", "skrot": "nie-ma-takiego", "tresc": "Inny fakt."}
        with self.assertRaises(bz.KonfliktZapisu):
            br.zatwierdz(dane, [pierwsza, druga])
        self.assertEqual(br.pytanie(br.wczytaj(dane), zakres["id"])["stan"], "zapisane")
        self.assertEqual(br.pytanie(br.wczytaj(dane), liczby["id"])["stan"], "nowe")
        self.assertEqual(plik(dane).read_text(encoding="utf-8").count("Pisała posty."), 1)


if __name__ == "__main__":
    unittest.main()
