"""Testy portali na zapisanych odpowiedziach (fixtures z 6.11.2026): parsery, mapowanie pól, okna świeżości, blokady, bezpiecznik."""

import datetime as dt
import re
import unittest

from atrapy import TERAZ, AtrapaHttp, fx, fxj, kontekst
from czujka.http import BladHttp, Blokada
from pomoc_frazy import sprawdz
from czujka.zrodla import (
    euremotejobs, himalayas, jobicy, linkedin, n8n_zlecenia, nofluffjobs, pracuj, remoteok,
    remoterocketship, weworkremotely, workingnomads,
)  # justjoin.it i rocketjobs.pl: test_czujka_justjoin.py
from czujka.zrodla.linkedin_parser import parsuj_liste, parsuj_oferte

UST = sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": ["AI Consultant"]}, "zapytan_naraz": 1}}}).portale


def ust(nazwa, **zmiany):
    return {**UST[nazwa], **zmiany}


class TestLinkedInParser(unittest.TestCase):
    def test_lista_kart(self):
        karty = parsuj_liste(fx("li-listing.html"))
        self.assertEqual(len(karty), 10)
        k = karty[0]
        self.assertEqual((k["job_id"], k["tytul"], k["firma"]), ("4485825855", "AI Consultant", "DOU Polska"))
        self.assertEqual((k["miejsce"], k["data"]), ("Warsaw, Mazowieckie, Poland", "2026-11-05"))
        self.assertEqual(k["job_url"], "https://www.linkedin.com/jobs/view/4485825855")
        self.assertTrue(all(x["job_id"] and x["tytul"] and x["firma"] for x in karty))

    def test_strona_ogloszenia(self):
        o = parsuj_oferte(fx("li-oferta.html"))
        self.assertTrue(o["opis"].startswith("Creatio is an AI CRM"))
        self.assertGreater(len(o["opis"]), 3000)
        self.assertEqual((o["seniority"], o["typ_zatrudnienia"], o["branza"]), ("Not Applicable", "Full-time", "Internet Publishing"))
        self.assertEqual(o["posted_wzgledny"], "22 hours ago")

    def test_zaproszenie_to_nie_licznik_aplikujacych(self):
        def html(napis):
            return f'<span class="num-applicants__caption">{napis}</span>'

        self.assertEqual(parsuj_oferte(html("Be among the first 25 applicants"))["aplikujacy"], "")
        self.assertEqual(parsuj_oferte(html("47 applicants"))["aplikujacy"], "47")

    def test_pusta_odpowiedz(self):
        self.assertEqual(parsuj_liste(""), [])
        self.assertEqual(parsuj_oferte("")["opis"], "")


def lista_z_fixture(strony_po_pierwszej=""):
    listing = fx("li-listing.html")
    return lambda url, p, d: listing if p.get("start") == 0 else strony_po_pierwszej


class TestLinkedInBieg(unittest.TestCase):
    def bieg(self, znane=(), stan=None, lista=None, szczegoly=None, **zmiany):
        http = AtrapaHttp([(linkedin.BAZA_LISTING, lista or lista_z_fixture()), (linkedin.BAZA_OFERTA, szczegoly or fx("li-oferta.html"))])
        k = kontekst(ust("linkedin", **zmiany), http, znane=znane, stan=stan or {})
        return linkedin.zbierz(k), k, http

    def test_filtry_tytulow_i_nowe_oferty_ze_szczegolami(self):
        w, k, http = self.bieg()
        self.assertEqual((w.pobrane, len(w.oferty), w.odrzucone), (10, 8, {"ban": 2}))
        self.assertFalse(w.przerwany or w.wstrzymany)
        o = w.oferty[0]
        self.assertEqual((o["job_id"], o["seniority"], o["employment_type"]), ("4485825855", "Not Applicable", "Full-time"))
        self.assertEqual(o["posted"], "2026-11-05")  # data z karty, nie „22 hours ago”
        self.assertEqual(w.tabela, 625)

    def test_znane_oferty_nie_dociagaja_stron_ogloszen(self):
        w, k, http = self.bieg(znane={"4485825855"})
        self.assertEqual(len(w.oferty), 7)
        adresy = [u for u, _, _ in http.zapytania if u.startswith(linkedin.BAZA_OFERTA)]
        self.assertEqual(len(adresy), 7)
        self.assertNotIn(linkedin.BAZA_OFERTA + "4485825855", adresy)

    def test_czarna_lista_firm(self):
        http = AtrapaHttp([(linkedin.BAZA_LISTING, lista_z_fixture()), (linkedin.BAZA_OFERTA, fx("li-oferta.html"))])
        ustawienia = ust("linkedin")
        ustawienia["filtry"] = {**ustawienia["filtry"], "firmy_blokowane": ["DOU"]}
        k = kontekst(ustawienia, http)
        w = linkedin.zbierz(k)
        self.assertEqual(len(w.oferty), 7)
        self.assertEqual(w.odrzucone["firma zablokowana: DOU"], 1)

    def test_stawka_z_opisu_gdy_lista_nie_podaje_widelek(self):
        szczegoly = fx("li-oferta.html").replace("Creatio is an AI CRM", "Wynagrodzenie: 20 000 - 25 000 PLN netto. Creatio is an AI CRM", 1)
        w, _, _ = self.bieg(szczegoly=szczegoly)
        self.assertTrue(any(o["salary"].startswith("20 000 - 25 000 PLN") for o in w.oferty))

    def test_stan_zapisuje_sukces_grupy_i_okno_rosnie_z_czasem(self):
        w, k, _ = self.bieg()
        self.assertEqual(k.stan["linkedin"]["grupy"]["g"]["ostatni_sukces"], "2026-11-06T14:00:00+00:00")
        u = ust("linkedin")
        trzy_godziny_pozniej = TERAZ + dt.timedelta(hours=3)
        self.assertEqual(linkedin.okno_grupy(k.stan["linkedin"]["grupy"]["g"], u, trzy_godziny_pozniej), 3 * 3600 + 3600)
        self.assertEqual(linkedin.okno_grupy({}, u, TERAZ), 86400)  # brak sukcesu = sufit
        self.assertEqual(linkedin.okno_grupy(k.stan["linkedin"]["grupy"]["g"], u, TERAZ), 7200)  # podłoga

    def test_blokada_przerywa_bieg_i_nie_przesuwa_znacznika(self):
        stan = {"linkedin": {"grupy": {"g": {"ostatni_sukces": "2026-11-06T10:00:00+00:00"}}, "cisza_biegi": 0}}
        w, k, _ = self.bieg(stan=stan, lista=lambda u, p, d: Blokada(u))
        self.assertTrue(w.przerwany)
        self.assertEqual(w.oferty, [])
        self.assertEqual(k.stan["linkedin"]["grupy"]["g"]["ostatni_sukces"], "2026-11-06T10:00:00+00:00")

    def test_blokada_przy_stronie_ogloszenia_nie_zapisuje_ofert_bez_opisu_i_nie_przesuwa_znacznika(
        self,
    ):
        # pierwsza strona ogłoszenia rzuca BladHttp, więc żadna karta nie ma opisu i żadna nie idzie do zapisu
        w, k, _ = self.bieg(szczegoly=BladHttp("x"), min_probka=100)
        self.assertTrue(w.przerwany)
        self.assertEqual(w.oferty, [])
        self.assertNotIn("g", k.stan["linkedin"]["grupy"])

    def test_bezpiecznik_parsera_wstrzymuje_zapis(self):
        w, k, _ = self.bieg(szczegoly="<html>pusto</html>")  # 8 ofert bez opisu przy próbce >= 5
        self.assertTrue(w.wstrzymany)
        self.assertEqual(w.oferty, [])
        self.assertIn("parser pękł", w.alarmy[0])

    def test_podejrzana_odpowiedz_bez_kart_liczy_sie_do_bezpiecznika(self):
        duza_bez_kart = "<html>" + "x" * 6000 + "</html>"
        w, _, _ = self.bieg(lista=lambda u, p, d: duza_bez_kart, min_probka=1)
        self.assertTrue(w.wstrzymany)

    def test_alarm_ciszy_po_zadanej_liczbie_pustych_biegow(self):
        stan = {"linkedin": {"grupy": {}, "cisza_biegi": 2}}
        w, k, _ = self.bieg(znane={x["job_id"] for x in parsuj_liste(fx("li-listing.html"))}, stan=stan, alarm_cisza_biegi=3)
        self.assertEqual(k.stan["linkedin"]["cisza_biegi"], 3)
        self.assertIn("zero nowych ofert", w.alarmy[0])

    def test_strona_bez_nowych_numerow_konczy_paginacje(self):
        listing = fx("li-listing.html")
        w, _, http = self.bieg(lista=lambda u, p, d: listing)  # ten sam listing na każdej stronie
        zapytania_listy = [1 for u, _, _ in http.zapytania if u.startswith(linkedin.BAZA_LISTING)]
        self.assertEqual(len(zapytania_listy), 2)


class TestPracuj(unittest.TestCase):
    def test_mapowanie_oferty_z_grupy(self):
        g = fxj("pracuj.json")["groupedOffers"][0]
        o = pracuj.oferty_z_grupy(g)[0]
        self.assertEqual(o["lokalizacja"], "Cała Polska")
        self.assertEqual(o["job_id"], "")  # klucz to adres, jak w tabeli 624
        self.assertEqual(o["work_mode"], "Praca zdalna")
        self.assertEqual(o["posted"], "2026-11-06")
        self.assertTrue(o["url"].startswith("https://www.pracuj.pl/praca/"))

    def test_bieg_filtruje_swieze_ban_i_zapisuje_do_tabeli_624(self):
        u = ust("pracuj", frazy=["n8n"])
        http = AtrapaHttp([(pracuj.API, lambda url, p, d: fxj("pracuj.json") if p["pn"] == 1 else {"groupedOffers": []})])
        w = pracuj.zbierz(kontekst(u, http))
        self.assertEqual((w.pobrane, len(w.oferty), w.odrzucone, w.tabela), (3, 1, {"ban": 2}, 624))
        self.assertEqual(w.oferty[0]["tytul"], "Senior Rekruter IT")
        self.assertEqual(http.zapytania[0][1], {"kw": "n8n", "pn": 1, "rop": 100})

    def test_wygasla_oferta_odpada(self):
        u = ust("pracuj", frazy=["n8n"], dni=3650)
        d = fxj("pracuj.json")
        for g in d["groupedOffers"]:
            g["expirationDate"] = "2026-11-01T00:00:00Z"
        http = AtrapaHttp([(pracuj.API, lambda url, p, dd: d if p["pn"] == 1 else {"groupedOffers": []})])
        w = pracuj.zbierz(kontekst(u, http))
        self.assertEqual(w.oferty, [])
        self.assertEqual(w.odrzucone, {"wygasła": 15})

    def test_martwa_fraza_nie_przewraca_biegu(self):
        u = ust("pracuj", frazy=["a", "n8n"])
        http = AtrapaHttp([(pracuj.API, lambda url, p, d: BladHttp("x") if p["kw"] == "a" else (fxj("pracuj.json") if p["pn"] == 1 else {"groupedOffers": []}))])
        w = pracuj.zbierz(kontekst(u, http))
        self.assertEqual(len(w.oferty), 1)
        self.assertTrue(w.bledy)

    def test_blokada_przerywa_portal(self):
        u = ust("pracuj", frazy=["a", "b"])
        http = AtrapaHttp([(pracuj.API, Blokada("x"))])
        w = pracuj.zbierz(kontekst(u, http))
        self.assertTrue(w.przerwany)
        self.assertEqual(len(http.zapytania), 1)


class TestAgregatory(unittest.TestCase):
    def test_himalayas(self):
        http = AtrapaHttp([(himalayas.URL, fxj("himalayas.json"))])
        w = himalayas.zbierz(kontekst(ust("himalayas", frazy=["automation", "trainer"]), http))
        self.assertEqual((w.pobrane, len(http.zapytania)), (6, 2))  # dwa razy ta sama odpowiedź = dedup po guid
        o = w.oferty[0]
        self.assertEqual((o["lokalizacja"], o["seniority"], o["employment_type"]), ("United Arab Emirates", "Senior", "Full Time"))
        self.assertTrue(o["job_id"].startswith("himalayas_"))
        self.assertEqual(o["posted"], "2026-10-04")
        self.assertEqual(o["meta"]["salperiod"], "annual")

    def test_jobicy_i_salary_z_nulli_jak_w_n8n(self):
        j = fxj("jobicy.json")["jobs"][0]
        o = jobicy.wiersz(j)
        self.assertEqual(o["job_id"], "jobicy_159264")
        self.assertEqual((o["lokalizacja"], o["seniority"], o["job_function"]), ("USA", "Director", "Sales"))
        o2 = jobicy.wiersz({**j, "annualSalaryMin": 100000, "annualSalaryMax": None, "salaryCurrency": "USD"})
        self.assertEqual(o2["salary"], "100000-null USD/annual")

    def test_remoteok_pobiera_oferty_z_listy_i_pomija_note_prawna(self):
        dane = fxj("remoteok.json")
        http = AtrapaHttp([(remoteok.URL, dane)])
        w = remoteok.zbierz(kontekst(ust("remoteok"), http))
        self.assertEqual(len(w.oferty), len(dane) - 1)
        self.assertEqual(w.pobrane, len(dane) - 1)
        self.assertTrue(all(o["job_id"].startswith("remoteok_") for o in w.oferty))
        w0 = remoteok.zbierz(kontekst(ust("remoteok"), AtrapaHttp([(remoteok.URL, [dane[0]])])))
        self.assertEqual(w0.oferty, [])

    def test_nofluffjobs_okno_48h_dedup_i_liczby_jak_js(self):
        post = fxj("nofluffjobs.json")["postings"]
        http = AtrapaHttp([("https://nofluffjobs.com/api/search/posting", {"postings": post})])
        w = nofluffjobs.zbierz(kontekst(ust("nofluffjobs", max_stron=2), http))
        self.assertEqual(len(w.oferty), 8)
        self.assertEqual(w.oferty[0]["salary"], "25200-26880 PLN/month (b2b)")
        self.assertIn('Warszawa', w.oferty[0]['lokalizacja'])
        stare = [dict(p, posted=1791000000000) for p in post]  # połowa października: starsze niż okno 48 h
        w2 = nofluffjobs.zbierz(kontekst(ust("nofluffjobs", max_stron=2), AtrapaHttp([("https://nofluffjobs.com/api/search/posting", {"postings": stare})])))
        self.assertEqual(w2.oferty, [])

    def test_nofluffjobs_zachowuje_oba_warianty_tego_samego_tytulu(self):
        p = fxj("nofluffjobs.json")["postings"][0]
        a = dict(p, id="x-warszawa", url="x-warszawa")
        b = dict(p, id="x-Remote", url="x-remote")
        http = AtrapaHttp([("https://nofluffjobs.com/api/search/posting", {"postings": [a, b]})])
        w = nofluffjobs.zbierz(kontekst(ust("nofluffjobs", max_stron=1), http))
        self.assertEqual([o["job_id"] for o in w.oferty], ["nofluff_x-warszawa", "nofluff_x-remote"])

    def test_weworkremotely(self):
        http = AtrapaHttp([("https://weworkremotely.com", fx("weworkremotely.xml"))])
        w = weworkremotely.zbierz(kontekst(ust("weworkremotely", okno_h=24 * 30), http))
        o = w.oferty[0]
        self.assertEqual((o["tytul"], o["firma"], o["lokalizacja"]), ("Client Success Manager", "Bask Health", "North America Only"))
        self.assertEqual(o["job_id"], "wwr_bask-health-client-success-manager")
        self.assertEqual(len(w.oferty), 6)  # dwa kanały z tą samą treścią: dedup po adresie

    def test_workingnomads_zapytanie_i_mapowanie(self):
        http = AtrapaHttp([(workingnomads.URL, fxj("workingnomads.json"))])
        w = workingnomads.zbierz(kontekst(ust("workingnomads"), http))
        self.assertEqual(len(w.oferty), 8)
        o = w.oferty[0]
        self.assertEqual((o["job_id"], o["seniority"], o["employment_type"]), ("wnomads_2001559", "entry", "ft"))
        self.assertTrue(o["kanal_url"].startswith("https://job-boards.greenhouse.io/"))
        wymagane = http.zapytania[0][2]["query"]["bool"]["must"]
        self.assertEqual(wymagane[2], {"range": {"pub_date": {"gte": "now-1d"}}})

    def test_zlecenia_n8n_tylko_szukajacy_bez_for_hire_i_bez_meta(self):
        http = AtrapaHttp([(n8n_zlecenia.URL, fxj("n8n-zlecenia.json"))])
        w = n8n_zlecenia.zbierz(kontekst(ust("n8n_zlecenia", okno_h=24 * 30), http))
        self.assertEqual(len(w.oferty), 11)
        self.assertTrue(all(o["tytul"].startswith("[ZLECENIE n8n] ") and "meta" not in o for o in w.oferty))
        self.assertFalse(any("Guidelines" in o["tytul"] for o in w.oferty))

    def test_euremotejobs_tylko_swieze_bloki(self):
        http = AtrapaHttp([(euremotejobs.URL, fxj("euremotejobs.json"))])
        w = euremotejobs.zbierz(kontekst(ust("euremotejobs", frazy=["automation"]), http))
        self.assertEqual(sorted(o["job_id"] for o in w.oferty), ["eurj_60193", "eurj_60197"])
        o = next(x for x in w.oferty if x["job_id"] == "eurj_60197")
        self.assertEqual((o["lokalizacja"], o["employment_type"], o["job_function"]), ("Bulgaria, Macedonia, Portugal", "full time", "engineering"))
        self.assertEqual(o["posted"], "2026-11-06")
        self.assertEqual(euremotejobs.godziny_temu("Posted an hour ago"), 1)
        self.assertEqual(euremotejobs.godziny_temu("Posted 2 weeks ago"), 336)

    def test_blokada_agregatora_oznacza_portal_jako_przerwany(self):
        w = himalayas.zbierz(kontekst(ust("himalayas", frazy=["a", "b"]), AtrapaHttp([(himalayas.URL, Blokada("429"))])))
        self.assertTrue(w.przerwany)


class TestRemoteRocketship(unittest.TestCase):
    def test_odsiew_mapy_po_slugu(self):
        kand, licz = {}, {"mapa": 0, "okno": 0, "slug": 0}
        remoterocketship.odsiew_slugu(fx("rr-mapa.xml"), "Poland", 0, kand, licz)
        # 2 slugi z `python` odpadają od razu na ujednoliconej liście `tytul_zakazane` zamiast dopiero po pobraniu strony (było 9).
        self.assertEqual((licz["mapa"], licz["okno"], licz["slug"]), (40, 40, 7))
        self.assertIn("rr_inpost-eu/process-automation-designer-poland-remote-4", kand)
        self.assertFalse(any("devops" in k or "sap-" in k or "python-" in k for k in kand))  # zakazane w tytule i wykluczone systemy

    def test_json_ld_oferty(self):
        jp = remoterocketship.job_posting(fx("rr-oferta.html"))
        o = remoterocketship.wiersz("rr_x", {"url": "https://rr/x", "loc_dom": "Poland"}, jp, 0)
        self.assertEqual((o["tytul"], o["firma"], o["lokalizacja"], o["posted"]), ("Process Automation Designer", "InPost Group", "Poland", "2026-11-06"))
        self.assertEqual(o["employment_type"], "full-time")
        self.assertIsNone(remoterocketship.wiersz("rr_y", {"url": "u", "loc_dom": "Poland"}, None, 0))

    def test_bieg_pobiera_tylko_nieznane_i_przerywa_na_403(self):
        mapa, oferta = fx("rr-mapa.xml"), fx("rr-oferta.html")
        u = ust("remoterocketship", limit=3, odstep_s=0)
        http = AtrapaHttp([("https://www.remoterocketship.com/sitemap", mapa), ("https://www.remoterocketship.com/company", oferta)])
        znane = {"rr_inpost-eu/process-automation-designer-poland-remote-4"}
        w = remoterocketship.zbierz(kontekst(u, http, znane=znane))
        stron_ofert = [1 for url, _, _ in http.zapytania if "/company/" in url]
        self.assertEqual(len(stron_ofert), 3)  # limit
        self.assertEqual(w.pobrane, 3)
        http2 = AtrapaHttp([("https://www.remoterocketship.com/sitemap", mapa), ("https://www.remoterocketship.com/company", Blokada("403"))])
        w2 = remoterocketship.zbierz(kontekst(u, http2))
        self.assertTrue(w2.przerwany)
        self.assertEqual(w2.oferty, [])


if __name__ == "__main__":
    unittest.main()
