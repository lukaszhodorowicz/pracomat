"""Słownik portali po stronie czujki: każdy portal z `PORTALE` ma opis przy module źródła, a bieg czujki zapisuje
tytuły i podziały pobranych ofert (sprzed wspólnego filtra) do bazy programu bez nowych zapytań do portali.

Dane zmyślone (np. „Księgowa, praca zdalna”, Firma Przykładowa). Bieg czujki idzie w procesie testu na atrapie HTTP.
"""

import json
import sqlite3
import tempfile
import types
import unittest
from pathlib import Path

from atrapy import TERAZ, AtrapaHttp, kontekst
from czujka.http import Http
from czujka.konfiguracja import filtry_portalu
from czujka.slownik import probka, probka_wyniku
from czujka.zrodla import PORTALE, himalayas, justjoin, linkedin, n8n_zlecenia, nofluffjobs, pracuj, remoterocketship
from test_czujka_http import Odp
from test_czujka_rownolegle import Zegar, toml_konfig, uruchom_main
from test_czujka_zrodla import ust

from automat import slownik_portali as sp, slownik_portali_cykl as spc, slownik_portali_tydzien as spt


def oferta_himalayas(tytul: str, guid: str, kategorie: list[str]) -> dict:
    return {
        "title": tytul, "companyName": "Firma Przykładowa", "locationRestrictions": [], "seniority": ["Senior"],
        "employmentType": "Full Time", "minSalary": None, "maxSalary": None, "salaryPeriod": "annual",
        "description": "remote accounting", "categories": kategorie, "parentCategories": ["Finance"],
        "pubDate": "1793966400", "applicationLink": f"https://h.test/{guid}", "guid": guid,
    }


class TestOpisPortalu(unittest.TestCase):
    def test_kazdy_portal_z_portale_ma_opis_przy_module_zrodla(self):
        self.assertEqual(len(PORTALE), 13)
        self.assertEqual(spc.braki_opisow(), [])

    def test_portal_bez_opisu_albo_z_niepelnym_opisem_jest_wykryty(self):
        """Kontrprzykłady na tej samej funkcji: brak `OPIS`, brak pola, pusty opis, nieznany sposób; pełny opis przechodzi."""
        pelny = dict(PORTALE["justjoin"].OPIS)
        portale = {
            "bez_opisu": types.SimpleNamespace(),
            "bez_pola": types.SimpleNamespace(OPIS={k: v for k, v in pelny.items() if k != "jezyk"}),
            "pusty_opis": types.SimpleNamespace(OPIS={**pelny, "opis": "  "}),
            "zly_sposob": types.SimpleNamespace(OPIS={**pelny, "sposob": "zgadywanie"}),
            "dobry": types.SimpleNamespace(OPIS=pelny),
        }
        self.assertEqual(spc.braki_opisow(portale), ["bez_opisu", "bez_pola", "pusty_opis", "zly_sposob"])

    def test_portale_z_lista_podzialow_to_dokladnie_te_pobierane_raz_w_tygodniu(self):
        z_lista = {n for n, o in spc.opisy().items() if o["lista_podzialow"]}
        self.assertEqual(z_lista, set(spt.POBIERZ))
        self.assertTrue({"pracuj", "justjoin", "rocketjobs", "nofluffjobs", "weworkremotely", "euremotejobs"} <= z_lista)
        self.assertNotIn("himalayas", z_lista)  # pełnej listy nie da się wydzielić: podziały tylko z ofert


class TestProbkaOfert(unittest.TestCase):
    def test_podzialy_portalu_z_prawdziwego_mapowania_ofert(self):
        nfj = nofluffjobs.wiersz({"title": "Księgowa", "name": "Firma Przykładowa", "url": "ksiegowa-1", "category": "finance"})
        jj = justjoin.wiersz("justjoin", "https://justjoin.it/job-offer/{slug}", {
            "title": "Księgowa", "companyName": "Firma Przykładowa", "slug": "ksiegowa-2", "guid": "g2",
            "category": {"key": "erp", "parentKey": None},
        })
        hm = himalayas.wiersz(oferta_himalayas("Accountant", "h1", ["Accountant", "Bookkeeper"]))
        self.assertEqual(probka(nofluffjobs, [nfj]), [("nofluff_ksiegowa-1", "Księgowa", [("finance", "")])])
        self.assertEqual(probka(justjoin, [jj]), [("justjoin_g2", "Księgowa", [("erp", "")])])
        self.assertEqual(probka(himalayas, [hm]), [  # kategorie nadrzędne (parentCategories) też trafiają do słownika
            ("himalayas_h1", "Accountant", [("Finance", ""), ("Accountant", "Finance"), ("Bookkeeper", "Finance")]),
        ])

    def test_modul_bez_pola_podzialu_daje_same_tytuly(self):
        modul = types.SimpleNamespace(OPIS={"pole_podzialu": ""})
        o = {"tytul": "Księgowa", "job_id": "x1", "url": "", "job_function": "nie liczy się"}
        self.assertEqual(probka(modul, [o, {"tytul": "bez klucza", "job_id": "", "url": ""}]), [("x1", "Księgowa", [])])


class TestBiegCzujki(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.k = Path(t.name)

    def test_po_biegu_slownik_ma_13_portali_i_podzialy_z_ofert_takze_odrzuconych_filtrem(self):
        """Druga oferta nie przechodzi wspólnego filtra (brak słowa z listy w tytule), ale jej tytuł i podziały trafiają do słownika."""
        oferty = {"jobs": [
            oferta_himalayas("AI Automation Manager", "h1", ["Automation-Manager"]),
            oferta_himalayas("Księgowa, praca zdalna", "h2", ["Accountant"]),
        ]}

        def otworz(zapytanie, timeout=None):
            if zapytanie.full_url.startswith(himalayas.URL):
                return Odp(json.dumps(oferty))
            raise AssertionError(f"bieg czujki pyta o nieznany adres: {zapytanie.full_url}")  # bez nowych zapytań

        cfg = toml_konfig(self.k, ("himalayas",))
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        kod, wydruk, _ = uruchom_main(["--config", str(cfg)], http=http)

        self.assertEqual(kod, 0, wydruk)
        slownik = sp.odczyt_z_pliku(self.k / "oferty.db", teraz=TERAZ)
        self.assertEqual(len(slownik["portale"]), 13)
        hm = next(p for p in slownik["portale"] if p["portal"] == "himalayas")
        self.assertEqual({(d["nazwa"], d["zrodlo"]) for d in hm["podzialy"]}, {
            ("Automation-Manager", "oferty"), ("Accountant", "oferty"), ("Finance", "oferty"),
        })
        self.assertEqual({s["nazwa"] for s in hm["stanowiska"]}, {"AI Automation Manager", "Księgowa, praca zdalna"})
        self.assertEqual(hm["odswiezono_z_portalu"], "")  # samodzielna czujka nie pobiera list portali
        with sqlite3.connect(self.k / "oferty.db") as db:
            zapisane = [r[0] for r in db.execute("SELECT tytul FROM oferty")]
        self.assertEqual(zapisane, ["AI Automation Manager"])


    def test_swieza_instalacja_zero_przyjetych_ofert_daje_13_portali(self):
        """Wszystkie pobrane oferty odpadają na filtrach, a plik bazy jeszcze nie istnieje: słownik i tak ma 13 portali."""
        oferty = {"jobs": [oferta_himalayas("Księgowa, praca zdalna", f"h{i}", ["Accountant"]) for i in range(3)]}

        def otworz(zapytanie, timeout=None):
            if zapytanie.full_url.startswith(himalayas.URL):
                return Odp(json.dumps(oferty))
            raise AssertionError(f"bieg czujki pyta o nieznany adres: {zapytanie.full_url}")

        cfg = toml_konfig(self.k, ("himalayas",))
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        kod, wydruk, _ = uruchom_main(["--config", str(cfg)], http=http)
        self.assertEqual(kod, 0, wydruk)
        slownik = sp.odczyt_z_pliku(self.k / "oferty.db", teraz=TERAZ)
        self.assertEqual(len(slownik["portale"]), 13)
        hm = next(p for p in slownik["portale"] if p["portal"] == "himalayas")
        self.assertEqual(hm["stanowisk_razem"], 1)
        self.assertEqual(hm["stanowiska"][0]["liczba"], 3)


def grupa_pracuj(nr: int, tytul: str) -> dict:
    return {
        "jobTitle": tytul, "companyName": "Firma Przykładowa", "lastPublicated": "2026-11-06T08:00:00Z",
        "expirationDate": "2026-12-31T00:00:00Z", "workModes": ["Praca zdalna"],
        "offers": [{"partitionId": str(nr), "offerAbsoluteUri": f"https://www.pracuj.pl/praca/przyklad,oferta,{nr}"}],
    }


class TestProbkaPrzedLokalnymOdsiewem(unittest.TestCase):
    """Źródła z własnym odsiewem (pracuj, LinkedIn, Remote Rocketship, n8n): zakaz w ustawieniach zmienia oferty po odsiewie,
    ale nie próbkę słownika; poprawny bieg bez zakazu daje tę samą próbkę (kontrprzykład na tych samych funkcjach)."""

    def test_pracuj_zakazany_rdzen_nie_zmniejsza_probki(self):
        dane = {"offersTotalCount": 2, "groupedOffers": [grupa_pracuj(1, "Księgowa"), grupa_pracuj(2, "Kierowca dostawczy")]}

        def bieg(filtry):
            http = AtrapaHttp([(pracuj.API, lambda u, p, d: dane if p["pn"] == 1 else {"groupedOffers": []})])
            w = pracuj.zbierz(kontekst(ust("pracuj", frazy=["księgowa"], filtry=filtry), http))
            return w, sorted(t for _, t, _ in probka_wyniku(pracuj, w))

        w_bez, probka_bez = bieg(filtry_portalu("pracuj", wlasne={"tytul_szum": []}))
        w_z, probka_z = bieg(filtry_portalu("pracuj", wlasne={"tytul_szum": ["*kierowc*", "*księgow*"]}))
        self.assertEqual(probka_bez, ["Kierowca dostawczy", "Księgowa"])
        self.assertEqual(probka_z, probka_bez)
        self.assertLess(len(w_z.oferty), len(w_bez.oferty) or 1)

    def test_linkedin_karty_znane_i_odrzucone_filtrem_trafiaja_do_probki(self):
        lista = "".join(
            f'<li><div data-entity-urn="urn:li:jobPosting:{nr}"><a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/{nr}"></a>'
            f'<h3 class="base-search-card__title">{tytul}</h3><h4 class="base-search-card__subtitle">Firma Przykładowa</h4>'
            f'<span class="job-search-card__location">Polska</span><time datetime="2026-11-06"></time></div></li>'
            for nr, tytul in ((101, "Księgowa"), (102, "Kadrowa"), (103, "Kierowca dostawczy"))
        )
        http = AtrapaHttp([
            (linkedin.BAZA_LISTING, lambda u, p, d: lista if p.get("start") == 0 else ""),
            (linkedin.BAZA_OFERTA, '<div class="show-more-less-html__markup">Opis przykładowy.</div>'),
        ])
        u = ust("linkedin", kolejnosc=["g"], grupy={"g": ["księgowa"]}, filtry=filtry_portalu("linkedin", wlasne={"tytul_szum": ["*kierowc*"]}))
        w = linkedin.zbierz(kontekst(u, http, znane={"102"}, stan={}))
        self.assertEqual({k for k, _, _ in probka_wyniku(linkedin, w)}, {"101", "102", "103"})
        self.assertNotIn("102", {o["job_id"] for o in w.oferty})  # znana: bez dociągania opisu
        self.assertFalse(any(u.endswith("102") or u.endswith("103") for u, _, _ in http.zapytania if u.startswith(linkedin.BAZA_OFERTA)))

    def test_n8n_cala_kategoria_trafia_do_probki_przed_odsiewem_slow(self):
        dane = {"topic_list": {"topics": [
            {"id": 1, "slug": "szukam-ksiegowej", "title": "Szukam księgowej do automatyzacji", "created_at": "2026-11-06T08:00:00Z", "tags": ["ksiegowosc"]},
            {"id": 2, "slug": "oferuje-pomoc", "title": "Oferuję pomoc przy przepływach", "created_at": "2026-11-06T08:00:00Z", "tags": []},
        ]}}
        filtry = {**filtry_portalu("n8n_zlecenia"), "zlecenia_szuka": ["*szukam*"], "zlecenia_oferuje": ["*oferuję*"]}
        w = n8n_zlecenia.zbierz(kontekst(ust("n8n_zlecenia", okno_h=24, filtry=filtry), AtrapaHttp([(n8n_zlecenia.URL, dane)])))
        self.assertEqual([o["job_id"] for o in w.oferty], ["n8njobs_1"])
        self.assertEqual({k: p for k, _, p in probka_wyniku(n8n_zlecenia, w)}, {"n8njobs_1": [("ksiegowosc", "")], "n8njobs_2": []})

    def test_remoterocketship_tytuly_z_mapy_przed_odsiewem_bez_pobierania_stron(self):
        mapa = "".join(
            f"<url><loc>https://www.remoterocketship.com/company/firma-przykladowa/jobs/{slug}</loc><lastmod>2026-11-06T08:00:00Z</lastmod></url>"
            for slug in ("ksiegowa-poland-remote", "kierowca-dostawczy-poland-remote")
        )
        filtry = filtry_portalu("remoterocketship", wlasne={"tytul_szum": ["*kierowc*"]})
        http = AtrapaHttp([("https://www.remoterocketship.com/sitemap", mapa), ("https://www.remoterocketship.com/company/", "<html></html>")])
        w = remoterocketship.zbierz(kontekst(ust("remoterocketship", regiony_pobierania=["pl"], limit=0, filtry=filtry), http))
        self.assertEqual(sorted(t for _, t, _ in probka_wyniku(remoterocketship, w)), ["Kierowca dostawczy", "Ksiegowa"])
        self.assertFalse(any("/company/" in u for u, _, _ in http.zapytania))  # bez dociągania stron ofert


if __name__ == "__main__":
    unittest.main()
