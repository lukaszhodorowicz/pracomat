"""Testy ekranu rozmowy uzupełniającej (strona_baza_rozmowa, baza_rozmowa_akcje, serwer_rozmowa) na kopii Anny, atrapa modelu.

Trasy panelu idą przez `pomoc_serwer.zadanie_w_pamieci` w procesie testu, bez otwierania portu HTTP.
"""

import json
import os
import re
import shutil
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from pomoc import KORZEN, kon
from pomoc_serwer import zadanie_w_pamieci
from test_baza_rozmowa import Atrapa, paczka5

from automat import baza_czytaj as bc
from automat import baza_rozmowa as br
from automat import baza_rozmowa_akcje as bra
from automat import baza_zapis as bz
from automat import stan as st
from automat import strona

TOKEN = "tajny-token-strony-testowy-01"
DOSW = "00-rdzen/doswiadczenie.md"
STARA = "Przygotowywała treści do mediów społecznościowych i raporty miesięczne dla pięciu klientów."
NOWA = "Przygotowywała treści do mediów społecznościowych i raporty miesięczne dla pięciu klientów agencji."


class Podstawa(unittest.TestCase):
    odpowiedzi_modelu: tuple = ()
    tylko_odczyt = False

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dane = self.tmp / "dane"
        shutil.copytree(KORZEN / "dane/przyklad", self.dane)
        self.kon = kon(1)
        self.kon.dane["sciezki"].update(
            {"dane": str(self.dane), "stan_db": str(self.tmp / "stan.db")}
        )
        st.Stan(self.tmp / "stan.db").zamknij()
        self.zn = strona.znacznik(TOKEN)
        self.atrapa = Atrapa(*self.odpowiedzi_modelu)
        p = mock.patch.object(
            bra, "brama_etapu", lambda k, etap: (self.atrapa, "model-test", "medium")
        )
        p.start()
        self.addCleanup(p.stop)

    def zadanie(self, metoda, sciezka, cialo=None):
        """Żądanie przez prawdziwą obsługę tras panelu w procesie testu, bez otwierania portu HTTP."""
        naglowki = {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
        tresc = urllib.parse.urlencode(cialo).encode() if cialo else b""
        return zadanie_w_pamieci(self.kon, metoda, f"/{TOKEN}/{sciezka}", tresc, naglowki, tylko_odczyt=self.tylko_odczyt)

    def post(self, sciezka, **pola):
        return self.zadanie("POST", sciezka, {"znacznik": self.zn, **pola})

    def rozmowa(self):
        return br.wczytaj(self.dane)

    def pytanie(self, rodzaj):
        return next(p for p in self.rozmowa()["pytania"] if p["rodzaj"] == rodzaj)

    def plik(self, wzgl=DOSW):
        return (self.dane / "baza-nowa" / wzgl).read_text(encoding="utf-8")

    def ze_stanowiskami(self):
        """Kandydat z listą stanowisk: rozmowa dostaje pytanie o granice stanowisk; paczka 5 od modelu jest pusta."""
        plik = self.tmp / "kandydat.toml"
        plik.write_text(
            '[preferencje]\nstanowiska = ["Specjalista marketingu"]\n', encoding="utf-8"
        )
        self.kon.dane["sciezki"]["kandydat"] = str(plik)
        self.atrapa.odpowiedzi.insert(0, json.dumps({"pytania": []}))

    def zaloz_dlugą_rozmowe(self, n=12):
        pytania = [
            {
                "paczka": 1,
                "rodzaj": "zakres",
                "typ": "tekst",
                "tresc": f"Pytanie numer {i}?",
                "opcje": [],
                "kontekst": {},
            }
            for i in range(n)
        ]
        br.zapisz_stan(
            self.dane,
            {
                "wersja": 1,
                "utworzona": "x",
                "stanowiska": [],
                "pytania": br.uloz(pytania),
            },
        )


class TestEkranPytan(Podstawa):
    def test_get_rozmowa_i_kreator_daja_200_bez_nazw_plikow_modeli_i_znakow(self):
        for adres in ("baza/rozmowa", "start/5/rozmowa/1"):
            kod, html, nag = self.zadanie("GET", adres)
            self.assertEqual(kod, 200, adres)
            self.assertIn("Kilka pytań o to, czego w CV nie ma", html)
            for zakazane in ("⛔", "⚠", ".md", "model-test", "<script>"):
                self.assertNotIn(zakazane, html, adres)
            self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'], adres)
            self.assertIn("default-src 'none'", nag["Content-Security-Policy"])
        self.assertIn("Dopytaj mnie", self.zadanie("GET", "baza")[1])
        self.assertEqual(self.zadanie("GET", "start/5/rozmowa/99")[0], 404)
        self.assertEqual(self.zadanie("GET", "start/5/rozmowa/abc")[0], 404)

    def test_ekran_ma_jedno_pytanie_pasek_postepu_temat_szczegoly_i_przyciski(self):
        self.zaloz_dlugą_rozmowe(12)
        html = self.zadanie("GET", "baza/rozmowa")[1]
        self.assertEqual(html.count("active-question-card"), 1)
        self.assertIn("Pytanie 1 z 12", html)
        self.assertIn('role="progressbar"', html)
        self.assertIn('href="baza?przerwano=1"', html)
        self.assertIn("Skończ na dziś", html)
        self.assertIn("static-badge", html)
        self.assertIn("Pytanie numer 0?", html)
        self.assertIn('class="upcoming-q-text">Pytanie numer 1?', html)
        self.assertIn("<details", html)
        self.assertIn("Dopisz szczegóły", html)
        self.assertIn('name="p_p01" value="1"', html)
        self.assertIn("Pomiń", html)
        self.assertIn("Zapisz i przejdź dalej →", html)
        self.assertNotIn("<select", html)
        html3 = self.zadanie("GET", "start/5/rozmowa/3")[1]
        self.assertIn("Pytanie 3 z 12", html3)
        self.assertIn("Pytanie numer 2?", html3)
        self.assertNotIn("Pytanie numer 0?", html3)
        self.assertEqual(self.zadanie("GET", "start/5/rozmowa/13")[0], 404)

    def test_pomin_oznacza_tylko_jedno_pytanie_i_przerwanie_wraca_na_kolejne(self):
        self.zaloz_dlugą_rozmowe(12)
        r = self.rozmowa()
        br.pomin(self.dane, r["pytania"][0]["id"])
        br.pomin(self.dane, r["pytania"][1]["id"])
        html = self.zadanie("GET", "baza/rozmowa")[1]
        self.assertIn("Pytanie 3 z 12", html)
        self.assertIn("Pytanie numer 2?", html)
        self.assertIn("<strong>Pytanie numer 0?</strong>", html)
        self.assertIn("Zapamiętałem", self.zadanie("GET", "baza?przerwano=1")[1])
        kod, _, nag = self.post(
            "baza/rozmowa/odpowiedz",
            ekran="3",
            pytanie="p03",
            p_p03="1",
        )
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/rozmowa"))
        stany = [p["stan"] for p in self.rozmowa()["pytania"][:5]]
        self.assertEqual(stany, ["pominiete", "pominiete", "pominiete", "nowe", "nowe"])
        html4 = self.zadanie("GET", "baza/rozmowa")[1]
        self.assertIn("Pytanie 4 z 12", html4)
        self.assertIn("Pytanie numer 3?", html4)

    def test_typy_pytan_maja_przyciski_wyboru_bez_select_i_przelacznik_jezyka(self):
        pytania = [
            {
                "paczka": 3,
                "rodzaj": "granica",
                "typ": "wybor",
                "tresc": "Jak wygląda Twoja praca z kodem?",
                "opcje": ["Nie programuję", "Piszę proste skrypty"],
                "kontekst": {"kategoria": "kod"},
            },
            {
                "paczka": 3,
                "rodzaj": "granica",
                "typ": "wybor_wiele",
                "tresc": "W których branżach nie masz doświadczenia?",
                "opcje": ["e-commerce", "edukacja"],
                "kontekst": {"kategoria": "branza"},
            },
            {
                "paczka": 3,
                "rodzaj": "granica",
                "typ": "jezyk",
                "tresc": "Angielski: jaki masz poziom?",
                "opcje": ["B1", "B2", "C1"],
                "kontekst": {"kategoria": "jezyk", "jezyk": "Angielski"},
            },
        ]
        br.zapisz_stan(
            self.dane,
            {
                "wersja": 1,
                "utworzona": "x",
                "stanowiska": [],
                "pytania": br.uloz(pytania),
            },
        )
        h1 = self.zadanie("GET", "start/5/rozmowa/1")[1]
        self.assertIn('type="radio" name="o_p01"', h1)
        self.assertIn('class="radio-option"', h1)
        self.assertIn("Nie programuję", h1)
        self.assertNotIn("<select", h1)

        h2 = self.zadanie("GET", "start/5/rozmowa/2")[1]
        self.assertIn('type="checkbox" name="o_p02_0"', h2)
        self.assertIn("e-commerce", h2)
        self.assertNotIn("<select", h2)

        h3 = self.zadanie("GET", "start/5/rozmowa/3")[1]
        self.assertIn('type="radio" name="o_p03"', h3)
        self.assertIn('role="switch"', h3)
        self.assertIn('name="c_p03"', h3)
        self.assertIn("Używam go na co dzień w pracy", h3)
        self.assertIn("Języki", h3)

    def test_wypelnione_pytanie_w_kreatorze_odsyla_do_kolejnego(self):
        self.zaloz_dlugą_rozmowe(3)
        br.pomin(self.dane, "p01")
        kod, html, _ = self.zadanie("GET", "start/5/rozmowa/1")
        self.assertEqual(kod, 200)
        self.assertIn("Ten ekran jest już wypełniony", html)
        self.assertIn('href="start/5/rozmowa/2"', html)
        self.assertIn("Przejdź do kolejnych pytań", html)

    def test_koniec_rozmowy_i_brak_bazy(self):
        for p in self.rozmowa_nowa()["pytania"]:
            br.pomin(self.dane, p["id"])
        html_koniec = self.zadanie("GET", "baza/rozmowa")[1]
        self.assertIn("To wszystko na teraz", html_koniec)
        self.assertIn('href="baza"', html_koniec)
        html_kreator = self.zadanie("GET", "start/5/rozmowa/1")[1]
        self.assertIn("To wszystko na teraz", html_kreator)
        self.assertIn('href="start/2"', html_kreator)  # po „Twoje CV” idzie rozmowa „Czego szukasz”
        shutil.rmtree(self.dane / "baza-nowa")
        (self.dane / br.PLIK).unlink()
        html_brak = self.zadanie("GET", "baza/rozmowa")[1]
        self.assertIn("Najpierw dodaj swoje CV", html_brak)
        self.assertIn("Dodaj z CV", html_brak)
        self.assertNotIn("Wklej CV", html_brak)

    def rozmowa_nowa(self):
        self.zadanie("GET", "baza/rozmowa")
        return self.rozmowa()

    def test_paczka_5_tylko_gdy_kandydat_ma_stanowiska(self):
        bez = len(self.rozmowa_nowa()["pytania"])
        (self.dane / br.PLIK).unlink()
        plik = self.tmp / "kandydat.toml"
        plik.write_text(
            '[preferencje]\nstanowiska = ["specjalista 0", "specjalista 1"]\n',
            encoding="utf-8",
        )
        self.kon.dane["sciezki"]["kandydat"] = str(plik)
        self.atrapa.odpowiedzi.append(json.dumps(paczka5(2, 3)))
        z = self.rozmowa_nowa()["pytania"]
        self.assertGreater(len(z), bez)
        self.assertEqual(self.atrapa.wywolania[0]["krok"], "baza_pytania")


class TestPropozycje(Podstawa):
    odpowiedzi_modelu = ({"tresc": NOWA, "znacznik": "", "zastepuje": None},)

    def wyslij_zakres(self):
        self.zadanie("GET", "baza/rozmowa")
        zakres = self.pytanie("zakres")
        stara = next(w for w in bc.wpisy(self.dane) if w["tresc"] == STARA)
        self.atrapa.odpowiedzi[:] = [
            json.dumps({"tresc": NOWA, "znacznik": "", "zastepuje": stara["nr"]})
        ]
        kod, html, _ = self.post(
            "baza/rozmowa/odpowiedz",
            ekran="1",
            pytanie=zakres["id"],
            **{f"o_{zakres['id']}": "Robiłam treści i raporty dla klientów agencji."},
        )
        self.assertEqual(kod, 200, html[:300])
        return (
            zakres,
            re.search(r'name="rozmowa" value="([0-9a-f]{16})"', html).group(1),
            html,
        )

    def test_zastapienie_pokazuje_stara_i_nowa_tresc_a_zapis_nie_zmienia_liczby_linii(
        self,
    ):
        _, id_, html = self.wyslij_zakres()
        self.assertIn("Było:", html)
        self.assertIn("Będzie:", html)
        self.assertIn("zb-porownanie", html)
        self.assertIn("zb-bylo", html)
        self.assertIn("zb-bedzie", html)
        self.assertIn('type="submit"', html)
        self.assertIn('name="w0" value="zapisz"', html)
        self.assertIn('name="w0" value="nowy"', html)
        self.assertIn('name="w0" value="nie"', html)
        self.assertIn("Zapisz zmianę", html)
        self.assertIn("Dopisz jako nowy", html)
        self.assertIn("Nie zapisuj", html)
        self.assertNotIn('type="radio"', html)
        self.assertIn(STARA, html)
        self.assertIn(NOWA, html)
        self.assertEqual(self.plik().count(STARA), 1)  # do kliknięcia nic nie zapisano
        przed = len(self.plik().splitlines())
        kod, _, nag = self.post("baza/rozmowa/zapisz", rozmowa=id_, w0="zapisz")
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/rozmowa"))
        self.assertEqual(len(self.plik().splitlines()), przed)
        self.assertIn(NOWA, self.plik())
        self.assertNotIn(STARA, self.plik())
        self.assertEqual(self.pytanie("zakres")["stan"], "zapisane")

    def test_szczegoly_dopisuja_sie_do_odpowiedzi_otwartej_i_wyboru(self):
        self.ze_stanowiskami()
        self.zadanie("GET", "baza/rozmowa")
        zakres = self.pytanie("zakres")
        self.atrapa.odpowiedzi[:] = [
            json.dumps({"tresc": NOWA, "znacznik": "", "zastepuje": None})
        ]
        kod_t, html_t, _ = self.post(
            "baza/rozmowa/odpowiedz",
            pytanie=zakres["id"],
            **{
                f"o_{zakres['id']}": "Robiłam raporty.",
                f"d_{zakres['id']}": "dla 5 klientów",
            },
        )
        self.assertEqual(kod_t, 200)
        self.assertIn("dla 5 klientów", self.atrapa.wywolania[-1]["tresc"])
        self.assertIn("Nowy fakt:", html_t)
        self.assertNotIn('type="radio"', html_t)

        g = self.pytanie("granica")
        k = g["opcje"].index("kierownik marketingu")
        kod, html, _ = self.post(
            "baza/rozmowa/odpowiedz",
            pytanie=g["id"],
            **{f"o_{g['id']}_{k}": "1", f"d_{g['id']}": "tylko zespół 2-osobowy"},
        )
        self.assertEqual(kod, 200)
        self.assertIn("Nowy fakt:", html)
        self.assertIn("tylko zespół 2-osobowy", html)
        self.assertNotIn('type="radio"', html)
        self.assertEqual(self.post("baza/rozmowa/odpowiedz", pytanie="p99")[0], 400)

    def test_wiele_propozycji_z_wyboru_pozwala_zdecydowac_osobno(self):
        self.ze_stanowiskami()
        self.zadanie("GET", "baza/rozmowa")
        g = self.pytanie("granica")
        k0 = g["opcje"].index("kierownik marketingu")
        k1 = g["opcje"].index("dyrektor marketingu")
        kod, html, _ = self.post(
            "baza/rozmowa/odpowiedz",
            pytanie=g["id"],
            **{f"o_{g['id']}_{k0}": "1", f"o_{g['id']}_{k1}": "1"},
        )
        self.assertEqual(kod, 200)
        self.assertIn("Zapisz zaznaczone", html)
        self.assertIn('name="w0"', html)
        self.assertIn('name="w1"', html)
        id_ = re.search(r'name="rozmowa" value="([0-9a-f]{16})"', html).group(1)
        kod, _, _ = self.post("baza/rozmowa/zapisz", rozmowa=id_, w0="zapisz", w1="nie")
        self.assertEqual(kod, 303)
        zakazy = [w["tresc"] for w in bc.wpisy(self.dane) if w["znacznik"] == bc.ZAKAZ]
        self.assertTrue(any("kierownik marketingu" in t for t in zakazy))
        self.assertFalse(any("dyrektor marketingu" in t for t in zakazy))

    def test_dopisz_jako_nowy_dodaje_linie_a_nie_zapisuj_pomija_pytanie(self):
        _, id_, _ = self.wyslij_zakres()
        przed = len(self.plik().splitlines())
        self.assertEqual(
            self.post("baza/rozmowa/zapisz", rozmowa=id_, w0="nowy")[0], 303
        )
        self.assertEqual(len(self.plik().splitlines()), przed + 1)
        self.assertIn(STARA, self.plik())
        self.assertIn(NOWA, self.plik())

    def test_nie_zapisuj_nie_dotyka_bazy_i_pomija_pytanie(self):
        _, id_, _ = self.wyslij_zakres()
        przed = self.plik()
        self.assertEqual(
            self.post("baza/rozmowa/zapisz", rozmowa=id_, w0="nie")[0], 303
        )
        self.assertEqual(self.plik(), przed)
        self.assertEqual(self.pytanie("zakres")["stan"], "pominiete")

    def test_bez_wyboru_400_nieaktualny_skrot_409_podwojny_klik_409(self):
        _, id_, _ = self.wyslij_zakres()
        self.assertEqual(self.post("baza/rozmowa/zapisz", rozmowa=id_)[0], 400)
        stara = next(w for w in bc.wpisy(self.dane) if w["tresc"] == STARA)
        bz.zastap(self.dane, stara["skrot"], "Zmieniona w międzyczasie.")
        kod, tresc, _ = self.post("baza/rozmowa/zapisz", rozmowa=id_, w0="zapisz")
        self.assertEqual(kod, 409)
        self.assertIn("Odśwież", tresc)
        self.assertEqual(self.pytanie("zakres")["stan"], "nowe")
        _, id2, _ = self.wyslij_zakres_po_zmianie()
        self.assertEqual(
            self.post("baza/rozmowa/zapisz", rozmowa=id2, w0="zapisz")[0], 303
        )
        self.assertEqual(
            self.post("baza/rozmowa/zapisz", rozmowa=id2, w0="zapisz")[0], 409
        )

    def wyslij_zakres_po_zmianie(self):
        zakres = self.pytanie("zakres")
        aktualna = next(
            w for w in bc.wpisy(self.dane) if w["tresc"] == "Zmieniona w międzyczasie."
        )
        self.atrapa.odpowiedzi[:] = [
            json.dumps({"tresc": NOWA, "znacznik": "", "zastepuje": aktualna["nr"]})
        ]
        kod, html, _ = self.post(
            "baza/rozmowa/odpowiedz", ekran="1", **{f"o_{zakres['id']}": "Jeszcze raz."}
        )
        self.assertEqual(kod, 200)
        return (
            zakres,
            re.search(r'name="rozmowa" value="([0-9a-f]{16})"', html).group(1),
            html,
        )

    def test_zly_znacznik_i_zly_numer_ekranu_i_propozycji(self):
        self.zadanie("GET", "baza/rozmowa")
        self.assertEqual(
            self.zadanie(
                "POST", "baza/rozmowa/odpowiedz", {"znacznik": "x", "ekran": "1"}
            )[0],
            403,
        )
        self.assertEqual(self.post("baza/rozmowa/odpowiedz", ekran="99")[0], 400)
        self.assertEqual(self.post("baza/rozmowa/zapisz", rozmowa="../../x")[0], 400)

    def test_granica_z_wyboru_daje_zakaz_z_etykieta_a_zapis_linii_zakazu(self):
        self.ze_stanowiskami()
        self.zadanie("GET", "baza/rozmowa")
        g = self.pytanie("granica")
        k = g["opcje"].index("kierownik marketingu")
        kod, html, _ = self.post(
            "baza/rozmowa/odpowiedz", ekran="1", **{f"o_{g['id']}_{k}": "1"}
        )
        self.assertEqual(kod, 200)
        self.assertIn(">zakaz<", html)
        self.assertNotIn("⛔", html)
        id_ = re.search(r'name="rozmowa" value="([0-9a-f]{16})"', html).group(1)
        self.assertEqual(
            self.post("baza/rozmowa/zapisz", rozmowa=id_, w0="zapisz")[0], 303
        )
        zakazy = [
            w
            for w in bc.wpisy(self.dane)
            if w["znacznik"] == bc.ZAKAZ and "kierownik marketingu" in w["tresc"]
        ]
        self.assertEqual(len(zakazy), 1)

    def test_kreator_po_zapisie_wraca_na_kolejny_ekran_kreatora(self):
        self.ze_stanowiskami()
        self.zadanie("GET", "start/5/rozmowa/1")
        g = self.pytanie("granica")
        k = g["opcje"].index("kierownik marketingu")
        _, html, _ = self.post(
            "start/5/rozmowa/odpowiedz", ekran="1", **{f"o_{g['id']}_{k}": "1"}
        )
        self.assertIn('action="start/5/rozmowa/zapisz"', html)
        id_ = re.search(r'name="rozmowa" value="([0-9a-f]{16})"', html).group(1)
        kod, _, nag = self.post("start/5/rozmowa/zapisz", rozmowa=id_, w0="zapisz")
        self.assertEqual(kod, 303)
        self.assertTrue(nag["Location"].startswith(f"/{TOKEN}/start/5/rozmowa/"))


class TestPoprawkiPrzegladu(Podstawa):
    odpowiedzi_modelu = ()

    def test_konflikt_w_srodku_serii_nie_przesuwa_wyborow_i_nie_zapisuje_odrzuconego(
        self,
    ):
        stara = next(w for w in bc.wpisy(self.dane) if w["tresc"] == STARA)
        prop = lambda tresc, **kw: {
            "pytanie": "p01",
            "rodzaj": "nowy",
            "plik": DOSW,
            "sekcja": "Agencja Wzorowa · 2019 – 2021",
            "tresc": tresc,
            "znacznik": "",
            "stara": "",
            "skrot": "",
            "kandydaci": [],
            "uwaga": "",
            **kw,
        }
        lista = [
            prop("Fakt A odrzucony."),
            prop("Fakt B nieaktualny.", rodzaj="zastap", stara=STARA, skrot="0" * 12),
            prop("Fakt C odrzucony."),
        ]
        id_ = "0123456789abcdef"
        (self.dane / bra.KATALOG).mkdir()
        (self.dane / bra.KATALOG / f"{id_}.json").write_text(
            json.dumps({"propozycje": lista}), encoding="utf-8"
        )
        pola = {"rozmowa": id_, "w0": "nie", "w1": "zapisz", "w2": "nie"}
        self.assertEqual(self.post("baza/rozmowa/zapisz", **pola)[0], 409)
        self.assertEqual(self.post("baza/rozmowa/zapisz", **pola)[0], 409)
        tresci = [w["tresc"] for w in bc.wpisy(self.dane)]
        self.assertNotIn("Fakt C odrzucony.", tresci)
        self.assertNotIn("Fakt A odrzucony.", tresci)
        self.assertIn(stara["tresc"], tresci)

    def test_blad_modelu_przy_paczce_5_nie_zrywa_polaczenia_zostaja_paczki_1_4(self):
        class Pada(Atrapa):
            def zapytaj(self, *a, **k):
                raise self.BladModelu("429")

        self.atrapa = Pada()
        plik = self.tmp / "kandydat.toml"
        plik.write_text(
            '[preferencje]\nstanowiska = ["Specjalista marketingu"]\n', encoding="utf-8"
        )
        self.kon.dane["sciezki"]["kandydat"] = str(plik)
        kod, html, _ = self.zadanie("GET", "baza/rozmowa")
        self.assertEqual(kod, 200)
        self.assertIn("Kilka pytań", html)

    def test_podglad_na_sucho_nie_zaklada_rozmowy_ani_nie_wola_modelu(self):
        self.tylko_odczyt = True
        plik = self.tmp / "kandydat.toml"
        plik.write_text(
            '[preferencje]\nstanowiska = ["Specjalista marketingu"]\n', encoding="utf-8"
        )
        self.kon.dane["sciezki"]["kandydat"] = str(plik)
        kod, html, _ = self.zadanie("GET", "baza/rozmowa")
        self.assertEqual(kod, 200)
        self.assertIn("Podgląd", html)
        self.assertFalse((self.dane / br.PLIK).exists())
        self.assertEqual(self.atrapa.wywolania, [])

    def test_po_zapisie_faktow_jest_przycisk_do_rozmowy_w_kreatorze(self):
        self.assertIn(
            'href="start/5/rozmowa/1"', self.zadanie("GET", "baza?zapisano=3")[1]
        )

    def test_cyfry_spoza_ascii_to_400_albo_404_nie_500(self):
        self.zadanie("GET", "baza/rozmowa")
        self.assertEqual(self.post("baza/rozmowa/odpowiedz", ekran="²")[0], 400)
        self.assertEqual(self.zadanie("GET", "start/5/rozmowa/%C2%B2")[0], 404)

    def test_blad_modelu_przy_odpowiedzi_to_502_a_brak_modele_toml_to_503_bez_zmiany_stanu(
        self,
    ):
        self.zadanie("GET", "baza/rozmowa")
        zakres = self.pytanie("zakres")

        class Pada(Atrapa):
            def zapytaj(self, *a, **k):
                raise self.BladModelu("429")

        self.atrapa = Pada()
        pola = {f"o_{zakres['id']}": "Robiłam raporty."}
        self.assertEqual(self.post("baza/rozmowa/odpowiedz", ekran="1", **pola)[0], 502)
        self.assertEqual(self.pytanie("zakres")["stan"], "nowe")

        def brak(k, etap):
            raise bra.Odmowa(
                503, "Rozmowa uzupełniająca nie jest jeszcze skonfigurowana."
            )

        with mock.patch.object(bra, "brama_etapu", brak):
            self.assertEqual(
                self.post("baza/rozmowa/odpowiedz", ekran="1", **pola)[0], 503
            )
        self.assertEqual(self.pytanie("zakres")["stan"], "nowe")

    def test_stare_propozycje_znikaja_przy_kolejnym_ekranie(self):
        self.zadanie("GET", "baza/rozmowa")
        (self.dane / bra.KATALOG).mkdir()
        stary = self.dane / bra.KATALOG / "aaaaaaaaaaaaaaaa.json"
        stary.write_text('{"propozycje": []}', encoding="utf-8")
        os.utime(stary, (time.time() - 3 * 24 * 3600,) * 2)
        self.post("baza/rozmowa/odpowiedz", ekran="1")
        self.assertFalse(stary.exists())


class TestStanowiskaKandydata(unittest.TestCase):
    """Odczyt listy stanowisk z kandydat.toml: samo wywołanie funkcji, bez serwera."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.kon = kon(1)

    def test_wzor_kandydat_toml_ma_pole_stanowiska_czytane_przez_rozmowe(self):
        self.kon.dane["sciezki"]["kandydat"] = str(
            KORZEN / "config/przyklad/kandydat.toml"
        )
        self.assertEqual(bra.stanowiska_kandydata(self.kon), [])  # wzór ma pustą listę: stanowiska ustawia rozmowa w kreatorze
        karta = self.tmp / "kandydat-z-lista.toml"
        karta.write_text('[preferencje]\nstanowiska = ["Księgowa", "Specjalistka ds. płac"]\n', encoding="utf-8")
        self.kon.dane["sciezki"]["kandydat"] = str(karta)
        self.assertEqual(bra.stanowiska_kandydata(self.kon), ["Księgowa", "Specjalistka ds. płac"])
        self.kon.dane["sciezki"]["kandydat"] = str(self.tmp / "nie-ma.toml")
        self.assertEqual(bra.stanowiska_kandydata(self.kon), [])


if __name__ == "__main__":
    unittest.main()
