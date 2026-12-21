"""Krok „Czego szukasz” jako rozmowa z asystentem: zmyślona księgowa, odpowiedzi jak w makiecie, atrapa modelu.

Wywołania funkcji kreatora w procesie testu (bez serwera HTTP i bez wątków: `start_rozmowa_model.W_TLE = False`).
Sprawdza kolejność kroków, przyciski z opcji schematu, odpowiedź pisaną zamiast kliknięcia, jedno podsumowanie,
sprzeczność z CV jako pytanie (nie zapis), zapis trzech różnych list, grup LinkedIna i preferencji, puste stanowiska
kandydata (wyłączone kryterium „Stanowisko z Twojej listy”), zachowanie rozmowy po „Wstecz” i krok bez modelu.
"""

import contextlib
import io
import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu

from automat import baza_rozmowa as br
from automat import baza_rozmowa_akcje as bra
from automat import instaluj, konfiguracja, kryteria, stan, strona, strona_start
from automat import start_krok2 as k2
from automat import start_polaczenie
from automat import start_rozmowa_model as rm
from automat import start_rozmowa_stan as rs
from automat import start_stan as ss
from automat.strona_widok import Widok

OTWARCIE = {
    "powitanie": "Cześć Anno, przeczytałem Twoje CV. Masz 7 lat w księgowości, ostatnie 4 jako samodzielna księgowa w biurze rachunkowym.",
    "obszary": ["Księgowość", "Kadry i płace"],
    "miasto": {"nazwa": "Poznań", "dopelniacz": "Poznania"},
    "pytania": [{
        "pytanie": "Ostatnio pracowałaś w biurze rachunkowym. Oferty biur rachunkowych też pokazywać?",
        "tak": "Tak", "nie": "Nie, tylko firmy", "opis_odrzucenia": "oferty biur rachunkowych",
        "tytul": ["*biurze rachunkowym*"], "firmy": ["*biuro rachunkowe*"],
    }],
    "znane": {},
}
FRAZY = {
    "linkedin": [{"grupa": "Księgowość", "stanowiska": ["Accountant", "Senior Accountant", "Księgowa"]},
                 {"grupa": "płace", "stanowiska": ["Payroll Specialist", "Specjalista ds. płac"]}],
    "pracuj": ["księgowa", "specjalista ds. księgowości", "kadry i płace"],
    "zagraniczne": ["accountant", "payroll"],
    "rdzen": ["księgow*", "accountant", "payroll", "płac*"],
    "pomijam": [{"portal": "justjoin", "powod": "to portal tylko z ofertami IT"},
                {"portal": "n8n_zlecenia", "powod": "to zlecenia na automatyzacje, nie etaty"}],
}
SPRZECZNOSC = {
    "propozycja": {**FRAZY, "pracuj": [*FRAZY["pracuj"], "kontroling"]},
    "zdanie": "Dodaję kontroling.",
    "sprzecznosc": "W Twoim CV nie ma kontrolingu, więc oferty z kontrolingu mogą dostawać niską ocenę dopasowania. Dodać mimo to?",
    "dopytaj": "",
}
ODPOWIEDZ_DOJAZD = {"ustawienia": {"dojazd": 35}, "zdanie": "Ustawiam dojazd do 35 km od Poznania.", "dopytaj": ""}


class AtrapaModelu:
    """Brama z odpowiedziami po nazwie instrukcji; zapisuje treść każdego zapytania."""

    class BladModelu(Exception):
        pass

    def __init__(self, zmiana=SPRZECZNOSC):
        self.zapytania = []
        self.odpowiedzi = {"otwarcie": OTWARCIE, "odpowiedz": ODPOWIEDZ_DOJAZD, "frazy": FRAZY, "zmiana": zmiana}

    def zapytaj(self, krok, system, tresc, model, timeout=None, prob=1, system_staly=""):
        rodzaj = next(n for n in self.odpowiedzi if (Path(rm.__file__).parent / "prompty" / f"kreator-{n}.md").read_text(encoding="utf-8")[:60] in system)
        self.zapytania.append((rodzaj, tresc))
        return json.dumps(self.odpowiedzi[rodzaj], ensure_ascii=False), {}


class Podstawa(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dom = Path(t.name).resolve()
        for p in (mock.patch.dict(os.environ, {"HOME": str(self.dom)}), mock.patch.object(rm, "W_TLE", False)):
            p.start()
            self.addCleanup(p.stop)
        self.config = self.dom / "config"
        with contextlib.redirect_stdout(io.StringIO()):
            instaluj.main(["--katalog-config", str(self.config), "--bez-serwera", "--port", "0"])
        self.kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.stan = stan.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.kon["sciezki.wyniki"])
        self.addCleanup(self.stan.zamknij)
        self.w = Widok(self.kon, self.stan, strona.znacznik(self.kon["strona.token"]), True)
        self.model = AtrapaModelu()
        p = mock.patch.object(bra, "brama_etapu", lambda k, etap: (self.model, "model-test", "medium"))
        p.start()
        self.addCleanup(p.stop)
        ss.oznacz(self.kon, ss.POWITANIE)
        (self.config / "kandydat.toml").write_text('imie = "Anna"\nnazwisko = "Przykładowa"\n', encoding="utf-8")
        ss.zapisz_polaczenie(self.kon, "claude-cli", "Działa.")

    def post(self, **pola):
        """POST kroku 2 jak z bieżącego ekranu: ruch w rozmowie niesie jej wersję (`nr`), chyba że test poda własną."""
        pola = {"znacznik": [self.w.zn], **{k.replace("__", "."): v if isinstance(v, list) else [v] for k, v in pola.items()}}
        if (pola.get("odp") or pola.get("akcja")) and "nr" not in pola:
            pola["nr"] = [str(rs.wersja(rs.wczytaj(self.kon)))]
        return strona_start.obsluz_post(self.w, ["2"], pola)

    def toml(self, nazwa):
        return tomllib.loads((self.config / nazwa).read_text(encoding="utf-8"))

    def ostatnia(self):
        return rs.wczytaj(self.kon)["wiadomosci"][-1]

    def rozmowa_do_podsumowania(self):
        strona_start.strona(self.w, 2)
        kroki = (
            dict(odp="gotowe", wyb__obszary=["Księgowość", "Kadry i płace"]),
            dict(odp="cv_0=nie"),
            dict(odp="gotowe", wyb__poziom=["specjalista", "starszy"]),
            dict(odp="gotowe", wyb__tryb=["zdalna", "hybrydowa"]),
            dict(odp="miasto=Poznań"),
            dict(akcja="napisz", tekst="35 km, dalej nie dam rady dojeżdżać"),
            dict(akcja="napisz", tekst="9000"),
            dict(odp="waluta=PLN"),
            dict(odp="rozliczenie=brutto"),
            dict(odp="gotowe", wyb__umowa=["UoP", "B2B"]),
            dict(odp="zagranica=tak"),
        )
        for pola in kroki:
            odp = self.post(**pola)
            self.assertEqual(odp.kod, 303, (pola, odp.tresc[:300] if isinstance(odp.tresc, str) else odp))


class TestKolejnosc(Podstawa):
    def test_kolejnosc_krokow_dane_model_cv_czego_szukasz_narzedzia_poziom_proba(self):
        self.assertEqual(ss.KOLEJNOSC, (1, 3, 5, 2, 4, 6, 7))
        self.assertEqual([ss.nastepny(n) for n in (1, 3, 5, 2, 4, 6)], [3, 5, 2, 4, 6, 7])
        self.assertEqual([ss.poprzedni(n) for n in (3, 5, 2, 4)], [1, 3, 5, 2])
        html = strona_start.strona(self.w, 2)
        self.assertIn("Krok 4 z 7", html)
        nazwy = [n for n in ("Kim jesteś", "Model AI", "Twoje CV", "Czego szukasz", "Narzędzia", "Samodzielność", "Próba")]
        pozycje = [html.index(f'kr-step-name">{n}<') for n in nazwy]
        self.assertEqual(pozycje, sorted(pozycje))

    def test_bez_modelu_odeslanie_do_logowania_zamiast_formularza(self):
        ss.zapisz_polaczenie(self.kon, None)
        html = strona_start.strona(self.w, 2)
        self.assertIn("Wróć do kroku „Model AI”", html)
        self.assertIn('href="start/3"', html)
        self.assertNotIn("<textarea", html)
        self.assertEqual(self.model.zapytania, [])


    def test_proba_bez_zapisanego_szukania_nie_rusza_z_pustymi_frazami(self):
        for n in (1, 3, 5, 4, 6):
            ss.oznacz(self.kon, n)
        uruchomione = []
        with mock.patch.object(strona_start.cykl, "uruchom", lambda kon, mini: not uruchomione.append(mini)), \
                mock.patch.object(strona_start.proba, "uruchom", lambda kon, po: not uruchomione.append("proba")):
            for seg in (["7"], ["7", "mini"], ["7", "cykl"]):
                odp = strona_start.obsluz_post(self.w, seg, {"znacznik": [self.w.zn]})
                self.assertEqual(odp.kod, 409)
                self.assertIn(k2.BEZ_SZUKANIA, odp.tresc)
            self.assertEqual(uruchomione, [])
            ss.oznacz(self.kon, 2)
            self.assertEqual(strona_start.obsluz_post(self.w, ["7", "mini"], {"znacznik": [self.w.zn]}).kod, 303)
            self.assertEqual(uruchomione, [True])


class TestRozmowa(Podstawa):
    def test_tylko_okno_rozmowy_i_pierwsze_pytanie_z_przyciskami(self):
        html = strona_start.strona(self.w, 2)
        self.assertIn("Cześć Anno, przeczytałem Twoje CV.", html)
        self.assertIn("W czym szukasz pracy? Możesz wybrać kilka.", html)
        self.assertIn('name="wyb.obszary" value="Księgowość"', html)
        self.assertIn('<label class="cv-agent-chip" for="kr-rozmowa-tekst">Coś innego, napiszę</label>', html)
        self.assertIn('value="gotowe"', html)
        cialo = html.split('class="step-stage"')[1]
        for zakazane in ('type="radio"', "<select", "<table", "ust-chip", "choice-card"):
            self.assertNotIn(zakazane, cialo)
        self.assertRegex(html, r'kr-btn-dalej" type="submit" disabled')

    def test_cala_rozmowa_zapisuje_listy_preferencje_i_wylacza_kryterium_stanowisk(self):
        czujka_przed = (self.config / "czujka.toml").read_text(encoding="utf-8")
        self.rozmowa_do_podsumowania()
        wiad = rs.wczytaj(self.kon)["wiadomosci"]
        teksty = [m["tekst"] for m in wiad]
        self.assertIn("Księgowość, Kadry i płace", teksty)  # dymek użytkownika z wyborem
        self.assertIn("PLN, brutto", teksty)
        self.assertTrue(any(t.startswith("Ustawiam dojazd do 35 km od Poznania.") for t in teksty))
        self.assertIn("Jak daleko od Poznania możesz dojeżdżać?", teksty)
        podsumowanie = self.ostatnia()["tekst"]
        self.assertIn("- LinkedIn: Accountant, Senior Accountant, Księgowa, Payroll Specialist, Specjalista ds. płac.", podsumowanie)
        self.assertIn("Pomijam Just Join IT: to portal tylko z ofertami IT.", podsumowanie)
        self.assertIn("Odrzucam oferty biur rachunkowych i stanowiska juniorskie, kierownicze i dyrektorskie.", podsumowanie)
        self.assertTrue(podsumowanie.endswith("Zmienić coś, czy zapisuję?"))
        self.assertNotRegex(podsumowanie.replace("n8n", ""), r"\d")  # bez liczb ofert
        self.assertEqual([r for r, _ in self.model.zapytania], ["otwarcie", "odpowiedz", "frazy"])

        self.assertEqual(self.post(akcja="napisz", tekst="Dodaj jeszcze kontroling.").kod, 303)
        self.assertIn("Dodać mimo to?", self.ostatnia()["tekst"])
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "sprzecznosc")
        self.assertEqual((self.config / "czujka.toml").read_text(encoding="utf-8"), czujka_przed)  # pytanie, nie zapis
        self.assertFalse(rs.wczytaj(self.kon)["zapisano"])
        self.assertEqual(self.post().kod, 409)  # „Dalej” przed zapisem nie przechodzi

        self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
        self.assertTrue(self.ostatnia()["tekst"].startswith("Dodane i zapisane."))
        c, k = self.toml("czujka.toml"), self.toml("kandydat.toml")
        li = c["portale"]["linkedin"]
        self.assertEqual(li["kolejnosc"], ["ksiegowosc", "place"])
        self.assertEqual(li["grupy"], {"ksiegowosc": ["Accountant", "Senior Accountant", "Księgowa"],
                                       "place": ["Payroll Specialist", "Specjalista ds. płac"]})
        self.assertEqual(li.get("tryb_listingu", "0"), "0")  # zdalna i hybrydowa: LinkedIn bez zawężenia trybu
        listy = (c["portale"]["pracuj"]["frazy"], c["agregatory"]["frazy"], [s for g in li["grupy"].values() for s in g])
        self.assertEqual(listy[0], ["księgowa", "specjalista ds. księgowości", "kadry i płace", "kontroling"])
        self.assertEqual(listy[1], ["accountant", "payroll"])
        self.assertEqual(len({tuple(x) for x in listy}), 3)  # trzy różne listy, nie jedna wpisana trzy razy
        self.assertFalse(c["portale"]["justjoin"]["wlaczony"])
        self.assertTrue(c["portale"]["himalayas"]["wlaczony"])
        self.assertEqual(c["filtry"]["tytul_rdzen"], ["księgow*", "accountant", "payroll", "płac*"])
        self.assertIn("*biurze rachunkowym*", c["portale"]["linkedin"]["filtry"]["tytul_zakazane"])
        self.assertIn("kierownik*", c["portale"]["pracuj"]["filtry"]["tytul_zakazane"])
        self.assertIn("*biuro rachunkowe*", c["filtry"]["firmy_blokowane"])
        self.assertEqual(c["filtry"]["poziomy_ok"], ["mid-level", "mid", "middle", "regular", "specialist", "senior", "expert"])
        pref = k["preferencje"]
        self.assertEqual(pref["tryb_pracy"], ["zdalna", "hybrydowa"])
        self.assertEqual((pref["miasto_pracy"], pref["maks_dojazd_km"], pref["prog_stawki"]), ("Poznań", 35, 9000))
        self.assertEqual((pref.get("waluta_stawki", "PLN"), pref["rozliczenie_stawki"]), ("PLN", "brutto"))  # PLN to wartość domyślna
        self.assertEqual(sorted(pref["forma_umowy"]), ["B2B", "UoP"])
        self.assertFalse(pref.get("stanowiska"))
        self.assertNotIn("stanowisko", kryteria.aktywne(k))  # kryterium „Stanowisko z Twojej listy” wyłączone
        self.assertIn(2, ss.zrobione(self.kon))
        odp = self.post()
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/4"))

    def test_model_fraz_wie_slowami_co_osoba_odrzucila(self):
        """Odpowiedź „Nie, tylko firmy” na pytanie z CV trafia do modelu fraz opisem, a nie samym „cv_0: nie”."""
        self.rozmowa_do_podsumowania()
        tresc = next(t for rodzaj, t in self.model.zapytania if rodzaj == "frazy")
        odrzuca = tresc.split("<odrzuca>", 1)[1].split("</odrzuca>", 1)[0]
        self.assertIn("oferty biur rachunkowych", odrzuca)
        self.assertIn("<odrzuca>", (Path(rm.__file__).parent / "prompty" / "kreator-frazy.md").read_text(encoding="utf-8"))

    def test_nie_dodawaj_zostawia_propozycje_bez_zapisu(self):
        self.rozmowa_do_podsumowania()
        self.post(akcja="napisz", tekst="Dodaj jeszcze kontroling.")
        self.post(odp="sprzecznosc=nie")
        self.assertEqual(self.ostatnia()["tekst"], "Nie dodaję. Zmienić coś jeszcze, czy zapisuję?")
        self.assertNotIn("kontroling", rs.wczytaj(self.kon)["propozycja"]["pracuj"])
        self.assertFalse(rs.wczytaj(self.kon)["zapisano"])
        self.post(odp="podsumowanie=zapisz")
        self.assertNotIn("kontroling", self.toml("czujka.toml")["portale"]["pracuj"]["frazy"])

    def test_wybrane_przyciski_zaznaczone_i_rozmowa_po_wstecz_cala(self):
        self.rozmowa_do_podsumowania()
        odp = self.post(wstecz="1")
        self.assertEqual(odp.location, f"/{self.w.token}/start/5")
        html = strona_start.strona(self.w, 2)
        self.assertIn('<span class="cv-agent-chip kr-wyb">✓ Specjalista</span>', html)
        self.assertIn('<span class="cv-agent-chip">Młodszy specjalista</span>', html)
        self.assertIn("Ostatnio pracowałaś w biurze rachunkowym.", html)
        self.assertIn("Tak ustawię szukanie:", html)
        self.assertIn('value="podsumowanie=zapisz"', html)
        self.assertEqual([r for r, _ in self.model.zapytania].count("otwarcie"), 1)  # ponowne wejście nie zaczyna od nowa

    def test_waluta_czeka_na_oba_wiersze(self):
        strona_start.strona(self.w, 2)
        r = rs.wczytaj(self.kon)
        r["odpowiedzi"].update(obszary=["Księgowość"], cv_0="tak", poziom=["specjalista"], tryb=["zdalna"], stawka=9000)
        with rs.zmien(self.kon) as r2:
            r2.update(r)
            r2["wiadomosci"][-1]["wybrane"] = []
        from automat import start_rozmowa as sr

        with rs.zmien(self.kon) as r3:
            sr._dalej(r3)
        self.assertEqual(self.ostatnia()["tekst"], "9000 w jakiej walucie i jak liczone?")
        self.post(odp="waluta=EUR")
        self.assertIsNone(self.ostatnia().get("wybrane"))
        self.assertIn('class="cv-agent-chip kr-wyb" name="odp" value="waluta=EUR"', strona_start.strona(self.w, 2))
        self.post(odp="rozliczenie=netto")
        self.assertIn({"rola": "Ty", "tekst": "EUR, netto"}, rs.wczytaj(self.kon)["wiadomosci"])

    def test_pytania_o_doswiadczenie_dopisane_po_zapisie(self):
        dane = bra.ba.dane_kandydata(self.kon)
        baza = ss.baza_gotowosc.dane_z_konfiguracji(self.kon) / "baza-nowa" / "00-rdzen"
        baza.mkdir(parents=True)
        (baza / "doswiadczenie.md").write_text(
            "# Doświadczenie\n\n## Biuro Przykładowe\n\n- 2019-2026 — Samodzielna księgowa. [2026-12-17, z CV]\n", encoding="utf-8")
        br.zapisz_stan(dane, {"wersja": 1, "utworzona": "", "stanowiska": [], "pytania": []})
        self.rozmowa_do_podsumowania()
        with mock.patch("automat.baza_paczki.paczka_5", return_value=[]):
            self.post(odp="podsumowanie=zapisz")
        r = br.wczytaj(dane)
        self.assertEqual(r["stanowiska"], ["Accountant", "Senior Accountant", "Księgowa", "Payroll Specialist", "Specjalista ds. płac"])
        self.assertTrue(any(p["paczka"] == 3 and "stanowisk" in p["tresc"] for p in r["pytania"]))  # granica stanowisk


class TestWzor(unittest.TestCase):
    def test_wzor_czujki_nie_ma_list_wyszukiwania(self):
        c = tomllib.loads((pu.WZORY / "czujka.toml").read_text(encoding="utf-8"))
        self.assertEqual(c["portale"]["linkedin"].get("grupy", {}), {})
        self.assertEqual(c["portale"]["linkedin"]["kolejnosc"], [])
        self.assertEqual(c["portale"]["pracuj"]["frazy"], [])
        self.assertEqual(c["agregatory"]["frazy"], [])
        k = tomllib.loads((pu.WZORY / "kandydat.toml").read_text(encoding="utf-8"))
        self.assertFalse((k.get("preferencje") or {}).get("stanowiska"))

    def test_bez_podpowiedzi_stanowisk_w_kodzie(self):
        self.assertFalse(hasattr(strona_start, "PODPOWIEDZI_STANOWISK"))


if __name__ == "__main__":
    unittest.main()
