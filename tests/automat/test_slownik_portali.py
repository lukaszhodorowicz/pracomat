"""Słownik portali w bazie programu: liczniki i okno 30 dni nazw stanowisk, podziały z ofert i z portalu, tygodniowe
pobranie list na atrapach odpowiedzi (zmyślone podziały), odczyt przez API agenta i widok tylko do odczytu w Ustawieniach.

Wszystko w procesie testu: atrapa klienta HTTP zamiast portali, zegar testu zamiast czekania, bez serwera i portu HTTP.
"""

import datetime as dt
import json
import re
import sqlite3
import tempfile
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu
from pomoc_serwer import zadanie_w_pamieci
from test_strona_ustawienia import BAZA, Podstawa

from automat import api_agenta, slownik_portali as sp, slownik_portali_cykl as spc, slownik_portali_tydzien as spt
from automat import slownik_portali_widok as spw

T0 = dt.datetime(2026, 12, 1, 10, 0, tzinfo=dt.timezone.utc)


class AtrapaHttp:
    """Odpowiedzi po adresie (tekst, obiekt JSON albo wyjątek); zapisuje adresy i pośredników zapytań."""

    def __init__(self, trasy: dict):
        self.trasy, self.zapytania, self.posrednik = trasy, [], ""

    def ustaw_posrednika(self, adres):
        self.posrednik = adres or ""

    def _odp(self, url):
        self.zapytania.append((url, self.posrednik))
        for poczatek, odp in self.trasy.items():
            if url.startswith(poczatek):
                if isinstance(odp, Exception):
                    raise odp
                return odp
        raise OSError(f"nieznany adres: {url}")

    def tekst(self, url, **_):
        return self._odp(url)

    def json(self, url, **_):
        return self._odp(url)


def next_data(kategorie: list[dict]) -> str:
    dane = {"props": {"pageProps": {"dehydratedState": {"queries": [
        {"queryKey": ["jobOffers", {}], "state": {"data": {}}},
        {"queryKey": ["dictionary", "categories"], "state": {"data": kategorie}},
    ]}}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(dane, ensure_ascii=False)}</script></html>'


def strumien_next(dane: dict, podzial: int = 40) -> str:
    """Strona Next.js: dane jako JSON w kilku napisach `self.__next_f.push([1,"…"])`, rozciętych w środku obiektu."""
    tekst = "0:" + json.dumps(dane, ensure_ascii=False, separators=(",", ":"))
    kawalki = [tekst[i : i + podzial] for i in range(0, len(tekst), podzial)]
    return "<html>" + "".join(f"<script>self.__next_f.push([1,{json.dumps(k)}])</script>" for k in kawalki) + "</html>"


# Układ jak na rocketjobs.pl (18.12.2026): kategoria główna ma `children` z kolejnością pól label, value, slug, key.
STRONA_JJ = strumien_next({"x": [{"categories": [
    {"label": "Księgowość", "key": "ksiegowosc", "value": 1, "slug": "ksiegowosc", "isMain": True, "parentKey": None, "children": [
        {"label": "Kadry & płace", "value": 11, "slug": "ksiegowosc-kadry", "key": "ksiegowosc-kadry", "isMain": False, "parentKey": "ksiegowosc"},
    ]},
    {"label": "Biuro", "key": "biuro", "value": 2, "slug": "biuro", "isMain": True, "parentKey": None, "children": []},
]}]})
STRONA_WWR = (
    '<p>Or, you can use the rss for each of our categories:</p>'
    '<p>• Obsługa klienta:<br/><a href="https://weworkremotely.com/categories/remote-obsluga-jobs.rss" rel="follow">x</a></p>'
    '<p>• Finanse i biuro:<br/><a href="https://weworkremotely.com/categories/remote-finanse-jobs.rss" rel="follow">x</a></p>'
)
STRONA_EURJ = (
    '<h3 class="widget-title">Remote jobs by Category</h3><div><ul class="menu">'
    '<li><a href="https://euremotejobs.com/jobs/remote-accounting-jobs/">Remote Accounting Jobs</a></li>'
    '<li><a href="https://euremotejobs.com/remote-office-jobs/">Remote Office Jobs</a></li>'
    '<li><a href="https://euremotejobs.com/jobs/all-remote-jobs/">All Remote Jobs</a></li></ul>'
    '<h3>Inne menu</h3><ul><li><a href="https://euremotejobs.com/o-nas/">O nas</a></li></ul>'
)
STRONA_NFJ = (
    '<h3 class="x"><a class="y" href="/pl/finance"> Finanse </a></h3>'
    '<h3 class="x"><a class="y" href="/pl/office-administration"> Administracja biurowa </a></h3>'
)
TRASY = {
    "https://www.pracuj.pl/praca": next_data([
        {"id": 9001, "name": "Finanse i księgowość", "parentId": None, "level": 1},
        {"id": 9001001, "name": "Księgowość", "parentId": 9001, "level": 2},
        {"id": 9001002, "name": "Inne", "parentId": 9001, "level": 2},
        {"id": 9002, "name": "Kadry", "parentId": None, "level": 1},
        {"id": 9002001, "name": "Inne", "parentId": 9002, "level": 2},
    ]),
    "https://justjoin.it/": STRONA_JJ,
    "https://rocketjobs.pl/": STRONA_JJ,
    "https://nofluffjobs.com/pl": STRONA_NFJ,
    "https://jobicy.com/api/v2/remote-jobs": {"industries": [{"industryName": "Accounting &amp; Finance", "industrySlug": "accounting"}]},
    "https://www.workingnomads.com/jobsapi/_search": {"aggregations": {"kategorie": {"buckets": [{"key": "Finance", "doc_count": 3}]}}},
    "https://weworkremotely.com/remote-job-rss-feed": STRONA_WWR,
    "https://euremotejobs.com/": STRONA_EURJ,
}


def baza():
    db = sp.otworz(":memory:")
    sp.zapisz_opisy(db, spc.opisy())
    return db


def portal(slownik: dict, nazwa: str) -> dict:
    return next(p for p in slownik["portale"] if p["portal"] == nazwa)


class TestZOfert(unittest.TestCase):
    def test_ta_sama_oferta_w_kolejnym_biegu_przesuwa_date_a_nie_liczbe(self):
        db = baza()
        sp.dopisz_z_ofert(db, {"justjoin": [("j1", "Księgowa", ["finance"]), ("j2", "Księgowa", ["finance"])]}, T0)
        sp.dopisz_z_ofert(db, {"justjoin": [("j1", "Księgowa", ["finance"])]}, T0 + dt.timedelta(days=2))
        jj = portal(sp.odczyt(db, teraz=T0 + dt.timedelta(days=2)), "justjoin")
        self.assertEqual(jj["stanowiska"], [{"nazwa": "Księgowa", "liczba": 2, "ostatnio": sp.teraz_iso(T0 + dt.timedelta(days=2))}])
        self.assertEqual([(d["nazwa"], d["zrodlo"], d["liczba_ofert"]) for d in jj["podzialy"]], [("finance", "oferty", 2)])
        self.assertEqual(jj["odswiezono_z_ofert"], sp.teraz_iso(T0 + dt.timedelta(days=2)))

    def test_wystapienia_starsze_niz_30_dni_wypadaja_z_liczby(self):
        db = baza()
        sp.dopisz_z_ofert(db, {"pracuj": [("u1", "Specjalista ds. kadr", [])]}, T0)
        sp.dopisz_z_ofert(db, {"pracuj": [("u2", "Asystentka biura", [])]}, T0 + dt.timedelta(days=31))
        pr = portal(sp.odczyt(db, teraz=T0 + dt.timedelta(days=31)), "pracuj")
        self.assertEqual([s["nazwa"] for s in pr["stanowiska"]], ["Asystentka biura"])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM slownik_wystapienia").fetchone()[0], 1)

    def test_slownik_ma_wszystkie_portale_a_portal_bez_listy_ma_adnotacje(self):
        db = baza()
        slownik = sp.odczyt(db, teraz=T0)
        self.assertEqual(len(slownik["portale"]), 13)
        self.assertEqual(portal(slownik, "remoteok")["uwaga"], sp.BEZ_LISTY)
        self.assertEqual(portal(slownik, "pracuj")["uwaga"], "")
        self.assertEqual(portal(slownik, "linkedin")["sposob"], "stanowisko")
        self.assertTrue(portal(slownik, "himalayas")["sam_filtruje_zdalna"])
        self.assertEqual(portal(slownik, "himalayas")["uwaga"], sp.BEZ_LISTY)
        self.assertEqual(portal(slownik, "weworkremotely")["sposob"], "podzial")
        self.assertFalse(portal(slownik, "n8n_zlecenia")["sam_filtruje_zdalna"])  # cała kategoria Jobs, bez filtra zdalności

    def test_linkedin_zaweza_do_zdalnej_tylko_w_trybie_listingu_2(self):
        """Tryby 1 i 3 to praca stacjonarna i hybrydowa, 0 (domyślny) nie wysyła `f_WT`; bez ustawień zostaje ostatni zapis."""
        db = baza()
        for tryb, zdalna in (("0", False), ("1", False), ("2", True), ("3", False)):
            with self.subTest(tryb=tryb):
                sp.zapisz_opisy(db, spc.opisy(ustawienia={"linkedin": {"tryb_listingu": tryb}}))
                self.assertIs(portal(sp.odczyt(db, teraz=T0), "linkedin")["sam_filtruje_zdalna"], zdalna)
        sp.zapisz_opisy(db, spc.opisy(ustawienia={"linkedin": {"tryb_listingu": "2"}}))
        sp.zapisz_opisy(db, spc.opisy(ustawienia={"pracuj": {}}))  # bieg bez LinkedIna nie zna jego trybu
        self.assertTrue(portal(sp.odczyt(db, teraz=T0), "linkedin")["sam_filtruje_zdalna"])
        self.assertFalse(portal(sp.odczyt(baza(), teraz=T0), "linkedin")["sam_filtruje_zdalna"])

    def test_swieza_instalacja_bez_przyjetych_ofert_ma_13_portali_probki_i_listy_tygodniowe(self):
        """Pierwszy bieg: pliku bazy jeszcze nie ma (zero przyjętych ofert), a słownik i tak powstaje w całości."""
        with tempfile.TemporaryDirectory() as k:
            plik = Path(k) / "dane" / "oferty.db"
            wyniki = [types.SimpleNamespace(portal="himalayas", probka=[("h1", "Accountant", [("Accountant", "Finance"), ("Finance", "")])])]
            zdanie = spc.po_biegu_czujki(plik, wyniki, teraz=T0, http=AtrapaHttp(TRASY), magazyn_sqlite=True)
            self.assertTrue(zdanie.startswith("słownik portali: 1 ofert; listy podziałów: pracuj 5"), zdanie)
            slownik = sp.odczyt_z_pliku(plik, teraz=T0)
            self.assertEqual(len(slownik["portale"]), 13)
            hm = portal(slownik, "himalayas")
            self.assertEqual({(d["nazwa"], d["nadrzedny"], d["zrodlo"]) for d in hm["podzialy"]}, {
                ("Accountant", "Finance", "oferty"), ("Finance", "", "oferty"),
            })
            self.assertEqual(hm["uwaga"], sp.BEZ_LISTY)
            self.assertEqual(len(portal(slownik, "pracuj")["podzialy"]), 5)
            with sqlite3.connect(plik) as db:  # pusty magazyn ofert jak po instalacji: kolejne kroki cyklu widzą zwykłą bazę
                self.assertEqual(db.execute("SELECT COUNT(*) FROM oferty").fetchone()[0], 0)


class TestTydzien(unittest.TestCase):
    def test_parsery_list_na_zmyslonych_odpowiedziach(self):
        self.assertEqual(spt.POBIERZ["pracuj"](AtrapaHttp(TRASY)), [
            {"nazwa": "Finanse i księgowość", "kod": "9001", "nadrzedny": ""},
            {"nazwa": "Księgowość", "kod": "9001001", "nadrzedny": "Finanse i księgowość"},
            {"nazwa": "Inne", "kod": "9001002", "nadrzedny": "Finanse i księgowość"},
            {"nazwa": "Kadry", "kod": "9002", "nadrzedny": ""},
            {"nazwa": "Inne", "kod": "9002001", "nadrzedny": "Kadry"},
        ])
        self.assertEqual(spt.POBIERZ["rocketjobs"](AtrapaHttp(TRASY)), [
            {"nazwa": "Księgowość", "kod": "ksiegowosc", "nadrzedny": ""},
            {"nazwa": "Kadry & płace", "kod": "ksiegowosc-kadry", "nadrzedny": "Księgowość"},
            {"nazwa": "Biuro", "kod": "biuro", "nadrzedny": ""},
        ])
        self.assertEqual(spt.POBIERZ["nofluffjobs"](AtrapaHttp(TRASY)), [{"nazwa": "Finanse", "kod": "finance"}, {"nazwa": "Administracja biurowa", "kod": "office-administration"}])
        self.assertEqual(spt.POBIERZ["jobicy"](AtrapaHttp(TRASY)), [{"nazwa": "Accounting & Finance", "kod": "accounting"}])
        self.assertEqual(spt.POBIERZ["workingnomads"](AtrapaHttp(TRASY)), [{"nazwa": "Finance"}])
        self.assertEqual(spt.POBIERZ["weworkremotely"](AtrapaHttp(TRASY)), [
            {"nazwa": "Obsługa klienta", "kod": "remote-obsluga-jobs"}, {"nazwa": "Finanse i biuro", "kod": "remote-finanse-jobs"},
        ])
        self.assertEqual(spt.POBIERZ["euremotejobs"](AtrapaHttp(TRASY)), [
            {"nazwa": "Accounting", "kod": "remote-accounting-jobs"}, {"nazwa": "Office", "kod": "remote-office-jobs"},
        ])
        self.assertNotIn("himalayas", spt.POBIERZ)  # mapa stron miesza kategorie z umiejętnościami: podziały tylko z ofert

    def test_podkategoria_bez_rodzica_w_strumieniu_nie_jest_gubiona(self):
        """Kontrprzykład dawnego parsera: ta sama lista w jednym napisie i w kawałkach daje te same podkategorie."""
        w_jednym = spt.lista_justjoin(strumien_next({"categories": json.loads(json.dumps(
            [{"label": "A", "key": "a", "children": [{"label": "B", "value": 3, "slug": "a-b", "key": "a-b"}]}]))}, podzial=10_000))
        w_kawalkach = spt.lista_justjoin(strumien_next({"categories": [{"label": "A", "key": "a", "children": [
            {"label": "B", "value": 3, "slug": "a-b", "key": "a-b"}]}]}, podzial=7))
        self.assertEqual(w_jednym, w_kawalkach)
        self.assertEqual([d["kod"] for d in w_jednym], ["a", "a-b"])

    def test_zmieniona_strona_bez_listy_to_blad_a_nie_pusta_lista(self):
        for nazwa, tresc in (
            ("pracuj", "<html></html>"), ("justjoin", "<html></html>"), ("nofluffjobs", "<h3>bez odnośnika</h3>"),
            ("weworkremotely", "<html>Just a moment...</html>"), ("euremotejobs", "<h3>Remote jobs by Category</h3><ul></ul>"),
        ):
            with self.subTest(nazwa), self.assertRaises(spt.BrakListy):
                spt.POBIERZ[nazwa](AtrapaHttp({"https://": tresc}))

    def test_blad_portalu_zostawia_poprzednia_liste_z_jej_data_a_reszta_idzie_dalej(self):
        db = baza()
        self.assertEqual(spt.odswiez(db, AtrapaHttp(TRASY), teraz=T0)["pracuj"], 5)
        trasy = {**TRASY, "https://www.pracuj.pl/praca": OSError("odmowa portalu")}
        wynik = spt.odswiez(db, AtrapaHttp(trasy), teraz=T0 + dt.timedelta(days=7))
        self.assertTrue(str(wynik["pracuj"]).startswith("błąd: OSError"))
        self.assertEqual(wynik["justjoin"], 3)
        pr = portal(sp.odczyt(db, teraz=T0 + dt.timedelta(days=7)), "pracuj")
        self.assertEqual({(d["nazwa"], d["nadrzedny"], d["zrodlo"], d["sprawdzono"]) for d in pr["podzialy"]}, {
            (n, nad, "portal", sp.teraz_iso(T0)) for n, nad in (
                ("Finanse i księgowość", ""), ("Księgowość", "Finanse i księgowość"), ("Inne", "Finanse i księgowość"),
                ("Kadry", ""), ("Inne", "Kadry"),
            )
        })
        self.assertEqual(pr["odswiezono_z_portalu"], sp.teraz_iso(T0))
        self.assertIn("odmowa portalu", pr["blad_z_portalu"])

    def test_pobiera_raz_w_tygodniu_takze_po_bledzie(self):
        db = baza()
        spt.odswiez(db, AtrapaHttp({**TRASY, "https://euremotejobs.com/": OSError("x")}), teraz=T0)
        http = AtrapaHttp(TRASY)
        self.assertEqual(spt.odswiez(db, http, teraz=T0 + dt.timedelta(days=6, hours=23)), {})
        self.assertEqual(http.zapytania, [])
        self.assertEqual(set(spt.odswiez(db, http, teraz=T0 + dt.timedelta(days=7))), set(spt.POBIERZ))

    def test_kazdy_portal_idzie_przez_swojego_posrednika(self):
        http = AtrapaHttp(TRASY)
        spt.odswiez(baza(), http, teraz=T0, posrednicy={"jobicy": "socks5h://127.0.0.1:1"})
        self.assertEqual({p for u, p in http.zapytania if u.startswith("https://jobicy")}, {"socks5h://127.0.0.1:1"})
        self.assertEqual({p for u, p in http.zapytania if not u.startswith("https://jobicy")}, {""})

    def test_podzial_z_portalu_liczy_oferty_po_kodzie(self):
        db = baza()
        spt.odswiez(db, AtrapaHttp(TRASY), teraz=T0, portale={"justjoin"})
        sp.dopisz_z_ofert(db, {"justjoin": [("j1", "Księgowa", ["ksiegowosc-kadry"]), ("j2", "Kadrowa", ["kadry-i-place"])]}, T0)
        jj = portal(sp.odczyt(db, teraz=T0), "justjoin")
        z_portalu = {d["nazwa"]: d["liczba_ofert"] for d in jj["podzialy"] if d["zrodlo"] == "portal"}
        self.assertEqual(z_portalu, {"Księgowość": 0, "Kadry & płace": 1, "Biuro": 0})  # kod podkategorii, nie podobna nazwa
        self.assertEqual(sp._klucz("artificialIntelligence"), sp._klucz("artificial-intelligence"))


class TestOdczyt(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plik = Path(t.name) / "oferty.db"
        db = sp.otworz(self.plik)
        sp.zapisz_opisy(db, spc.opisy())
        # Zapis z tym samym zegarem co odczyt w API i widoku (bieżąca chwila), więc okno 30 dni nie zależy od daty testu.
        self.teraz = dt.datetime.now(dt.timezone.utc)
        sp.dopisz_z_ofert(db, {"justjoin": [("j1", "Księgowa <zdalnie>", ["finance"]), ("j2", "Kadrowa", [])]}, self.teraz)
        db.close()
        self.kon = types.SimpleNamespace(dane={"magazyn": "sqlite", "sqlite": {"plik": str(self.plik)}})

    def test_api_agenta_zwraca_slownik_tylko_z_zakresem_odczytu(self):
        kod, dane = api_agenta._obsluz_get(self.kon, None, {"nazwa": "a", "zakresy": ["odczyt"]}, ["slownik-portali"], {"stanowisk": ["1"]})
        self.assertEqual(kod, 200)
        self.assertEqual(len(dane["portale"]), 13)
        jj = portal(dane, "justjoin")
        self.assertEqual((len(jj["stanowiska"]), jj["stanowisk_razem"]), (1, 2))
        self.assertEqual(api_agenta._obsluz_get(self.kon, None, {"nazwa": "a", "zakresy": []}, ["slownik-portali"], {})[0], 403)
        self.assertEqual(api_agenta._obsluz_get(self.kon, None, {"nazwa": "a", "zakresy": ["odczyt"]}, ["slownik-portali"], {"stanowisk": ["x"]})[0], 400)

    def test_brak_bazy_to_pusty_slownik(self):
        self.assertEqual(sp.odczyt_z_pliku(self.plik.with_name("brak.db"))["portale"], [])

    def test_widok_tylko_do_odczytu_z_data_odswiezenia(self):
        html = spw.sekcja(types.SimpleNamespace(kon=self.kon))
        self.assertIn("Słownik portali", html)
        self.assertIn(f"Ostatnie odświeżenie: {spw.data(sp.teraz_iso(self.teraz))}", html)
        self.assertIn('data-odswiez="fragment/slownik-portali"', html)
        self.assertIn("Księgowa &lt;zdalnie&gt; 1", html)
        self.assertEqual(html.count('<tr id="ust-slownik-'), 13)
        # Jedyny formularz to przycisk „Odśwież podziały teraz”; samego słownika nie da się edytować.
        self.assertEqual((html.count("<form"), html.count("<button")), (1, 1))
        self.assertEqual(html.count("<input"), html.count('<input type="hidden"'))
        for zakazane in ("<select", "<textarea"):
            self.assertNotIn(zakazane, html)

    def test_tabela_jak_na_makiecie(self):
        """Kolumny makiety, jak szuka, język fraz, podziały z liczbą, stanowiska z 30 dni, skąd i kiedy, znaczek i przycisk."""
        html = spw.sekcja(types.SimpleNamespace(kon=self.kon, zn="znacznik-testu"))
        naglowki = ["Portal", "Jak szuka", "Język fraz", "Podziały portalu", "Najczęstsze nazwy stanowisk (30 dni)", "Skąd i kiedy"]
        self.assertIn("".join(f"<th>{n}</th>" for n in naglowki), html)
        self.assertIn(f"odświeżony {spw.kiedy(sp.teraz_iso(self.teraz))}", html)
        self.assertIn('name="slownik_odswiez" value="1">Odśwież podziały teraz</button>', html)
        self.assertIn("<td><strong>LinkedIn</strong></td><td>nazwa stanowiska</td><td>ang., pol.</td>", html)
        self.assertIn("<td><strong>Just Join IT</strong></td><td>bez wyszukiwarki</td><td>—</td><td>1 kategoria (finance: 1)</td>", html)
        self.assertIn("<td>Kadrowa 1, Księgowa &lt;zdalnie&gt; 1</td><td>z ofert</td>", html)
        self.assertTrue(spw.kiedy(sp.teraz_iso(self.teraz)).startswith("dziś "))

    def test_odswiez_teraz_pobiera_listy_od_razu_i_pokazuje_date_z_portalu(self):
        w = types.SimpleNamespace(kon=self.kon, zn="z", token="t")
        lista = [{"nazwa": "Finanse", "kod": "f"}, {"nazwa": "Kadry", "kod": "k"}]
        self.assertTrue(spw.odswiez_teraz(w, http=object(), pobierz={"pracuj": lambda http: lista}, w_tle=False))
        html = spw.sekcja(w)
        self.assertIn("<td><strong>Pracuj.pl</strong></td><td>fraza</td><td>pol.</td><td>2 kategorie</td>", html)
        self.assertIn("z portalu · dziś", html)
        with mock.patch.object(spw, "odswiez_teraz", return_value=True) as teraz:  # bez sieci i wątku w tle
            odp = spw.obsluz(w, "szukanie", {"slownik_odswiez": ["1"]}, lambda kod, tresc="", location="": (kod, location))
        self.assertEqual(odp, (303, "/t/ustawienia/szukanie"))
        teraz.assert_called_once()


    def test_otwarta_karta_odswieza_blad_i_jego_usuniecie_po_udanym_pobraniu(self):
        """Fragment `fragment/slownik-portali` (trasa panelu, ten sam kod co strona) po zapisie błędu, a potem sukcesu."""
        from automat import odswiez_trasy

        w = types.SimpleNamespace(kon=self.kon)
        db = sp.otworz(self.plik)
        sp.zapisz_blad_portalu(db, "pracuj", "OSError: odmowa portalu", self.teraz)
        d = odswiez_trasy.fragment(w, ["slownik-portali"])
        self.assertTrue(d["dalej"])
        self.assertIn("Ostatnie pobranie listy nie udało się: OSError: odmowa portalu", d["html"])
        self.assertIn("błąd pobrania listy", d["html"])
        pozniej = self.teraz + dt.timedelta(minutes=5)
        sp.zapisz_liste_portalu(db, "pracuj", [{"nazwa": "Księgowość"}], pozniej)
        db.close()
        d = odswiez_trasy.fragment(w, ["slownik-portali"])
        self.assertNotIn("nie udało się", d["html"])
        self.assertIn(f"Ostatnie odświeżenie: {spw.data(sp.teraz_iso(pozniej))}", d["html"])
        self.assertIn(f"z portalu · {spw.kiedy(sp.teraz_iso(pozniej))}", d["html"])
        self.assertEqual(d["html"], spw.wnetrze(sp.odczyt_z_pliku(self.plik, stanowisk=spw.STANOWISK_W_WIDOKU)))

    def test_rozwiniety_portal_zostaje_rozwiniety_po_odswiezeniu(self):
        """Karta prosi skrypt panelu o zachowanie rozwiniętych `<details id>`; każdy portal ma własny identyfikator."""
        from automat import odswiez

        html = spw.sekcja(types.SimpleNamespace(kon=self.kon))
        self.assertIn("data-zachowaj-otwarte", html)
        self.assertEqual(html.count('id="ust-slownik-'), 13 + 1)  # 13 portali i sama karta
        self.assertIn('el.hasAttribute("data-zachowaj-otwarte")', odswiez.SKRYPT)


class TestKrokCzujkiCyklu(unittest.TestCase):
    def test_krok_czujki_dopisuje_slownik_i_zdanie_do_uwag(self):
        """Krok `czujka` cyklu (atrapa pobierania, prawdziwy koordynator) zapisuje próbki do pliku magazynu instalacji."""
        from automat import cykl_etap_czujka, cykl_kolejka, cykl_rownolegly
        from czujka.oferta import Wynik

        with tempfile.TemporaryDirectory() as k:
            plik = Path(k) / "oferty.db"  # jeszcze nie ma: pierwszy bieg bez przyjętych ofert
            kon = types.SimpleNamespace(dane={"magazyn": "sqlite", "sqlite": {"plik": str(plik)}})
            zapisane = []
            cykl = types.SimpleNamespace(
                id="c1", kon=kon, a=types.SimpleNamespace(na_sucho=False, portal=[]), statusy={},
                baza=types.SimpleNamespace(portale=lambda *a: None, ostatni_start=lambda *a: None),
                wynik_kodu=lambda nazwa, kod: ("ok", kod, ""), zapisz=lambda *a, **kw: zapisane.append(a),
            )
            wynik = Wynik("justjoin", probka=[("j1", "Księgowa", ["finance"])])
            ust_b = cykl_rownolegly.UstawieniaBiegu(czujka_fn=lambda sesja, *_: ([wynik], 0))
            koord = cykl_kolejka.KoordynatorCyklu("c1", katalog_postepu=Path(k), na_sucho=False)
            wyniki_krokow: dict = {}
            cykl_etap_czujka.watek_czujka(cykl, None, koord, ust_b, wyniki_krokow)
            self.assertEqual(wyniki_krokow["czujka"][0], "ok")
            self.assertIn("słownik portali: 1 ofert", wyniki_krokow["czujka"][2])
            jj = portal(sp.odczyt_z_pliku(plik), "justjoin")
            self.assertEqual(([d["nazwa"] for d in jj["podzialy"]], [s["nazwa"] for s in jj["stanowiska"]]), (["finance"], ["Księgowa"]))


class TestEkranUstawien(Podstawa):
    serwer_http = False  # obsługa tras w procesie testu, bez portu HTTP

    def test_zakladka_wyszukiwanie_pokazuje_slownik_z_bazy_instalacji(self):
        plik = sp.plik_slownika(self.kon.dane)
        db = sp.otworz(plik)
        sp.zapisz_opisy(db, spc.opisy())
        sp.dopisz_z_ofert(db, {"nofluffjobs": [("n1", "Księgowa", ["finance"])]}, T0)
        db.close()
        kod, html, _ = self.get("ustawienia/szukanie")
        self.assertEqual(kod, 200)
        self.assertEqual(html.count('id="ust-slownik-portali"'), 1)
        self.assertIn('data-portal="nofluffjobs"', html)


    def test_odswiez_podzialy_z_x_fragment_podmienia_tylko_karte_slownika(self):
        """Przycisk z panelu (X-Fragment: 1) dostaje 200 z kartą `data-podmien`, a bez nagłówka przekierowanie 303."""
        zn = re.search(r'name="znacznik" value="([^"]+)"', self.get("ustawienia/szukanie")[1]).group(1)
        cialo = urllib.parse.urlencode({"znacznik": zn, spw.AKCJA: "1"}).encode()
        naglowki = {"Content-Type": "application/x-www-form-urlencoded"}
        with mock.patch.object(spw, "odswiez_teraz", return_value=True) as teraz:  # bez sieci i wątku w tle
            kod, html, _ = zadanie_w_pamieci(self.kon, "POST", f"{BAZA}/ustawienia/szukanie", cialo,
                                             {**naglowki, "X-Fragment": "1"}, pu.AtrapaMagazynu())
            kod0, _, nag0 = zadanie_w_pamieci(self.kon, "POST", f"{BAZA}/ustawienia/szukanie", cialo, naglowki, pu.AtrapaMagazynu())
        self.assertEqual(kod, 200, html[:300])
        self.assertIn('id="ust-slownik-portali" data-podmien="ust-slownik-portali"', html)
        self.assertNotIn('data-podmien="cv-main"', html)
        self.assertNotIn("<html", html.lower())
        self.assertEqual((kod0, nag0.get("Location", "").endswith("/ustawienia/szukanie")), (303, True))
        self.assertEqual(teraz.call_count, 2)


if __name__ == "__main__":
    unittest.main()
