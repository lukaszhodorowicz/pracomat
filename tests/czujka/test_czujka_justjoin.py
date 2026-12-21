"""Testy justjoin.it i rocketjobs.pl na prawdziwych odpowiedziach API kandydata z 20.11.2026 (przycięte do kilku ofert)."""

import datetime as dt
import unittest

from atrapy import AtrapaHttp, fxj, kontekst
from czujka.http import BladHttp
from pomoc_frazy import sprawdz
from czujka.zrodla import justjoin, rocketjobs

UST = sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": ["AI Consultant"]}, "zapytan_naraz": 1}}}).portale
TERAZ = dt.datetime(2026, 11, 20, 11, 0, tzinfo=dt.timezone.utc)  # przy oknie 1 h świeże są oferty od 10:00
JJ = "https://justjoin.it/api/candidate-api/offers"
RJ = "https://rocketjobs.pl/api/candidate-api/offers"


def ust(nazwa, **zmiany):
    return {**UST[nazwa], **zmiany}


def bieg(modul, nazwa, odpowiedz, **zmiany):
    """Bieg portalu na atrapie, która każde zapytanie do API kandydata obsługuje `odpowiedz`; (wynik, zapytania)."""
    adres = JJ if nazwa == "justjoin" else RJ
    http = AtrapaHttp([(adres, odpowiedz)])
    w = modul.zbierz(kontekst(ust(nazwa, **{"okno_h": 1, **zmiany}), http, teraz=TERAZ))
    return w, http.zapytania


class TestJustJoin(unittest.TestCase):
    def test_zapytanie_o_oferty_zdalne_od_najnowszych(self):
        _, zapytania = bieg(justjoin, "justjoin", fxj("justjoin-strona1.json"))
        url, parametry, _ = zapytania[0]
        self.assertEqual(url, JJ)
        oczekiwane = {"sortBy": "publishedAt", "orderBy": "descending", "itemsCount": 100, "from": 0}
        self.assertEqual(parametry, oczekiwane)

    def test_okno_i_stop_na_pierwszej_starej_ofercie(self):
        w, zapytania = bieg(justjoin, "justjoin", fxj("justjoin-strona1.json"))
        tytuly = ["IT Performance Manager", "Project Manager", "Mid Software Engineer / Backend Engineer – AI Platform", "Senior Leader Kotlin Engineer"]
        self.assertEqual([o["tytul"] for o in w.oferty], tytuly)
        self.assertEqual(len(zapytania), 1)  # oferta z 9:15 jest starsza niż okno: koniec bez drugiej strony
        self.assertEqual(w.bledy, [])

    def test_pola_oferty_jak_dotad(self):
        o = bieg(justjoin, "justjoin", fxj("justjoin-strona1.json"))[0].oferty[0]
        self.assertEqual(o["job_id"], "justjoin_049f49c7-6e9d-4587-bae1-dcc6a108203d")
        self.assertEqual(o["url"], "https://justjoin.it/job-offer/in4ge-sp-z-o-o--it-performance-manager-warszawa-pm")
        self.assertEqual((o["firma"], o["lokalizacja"], o["posted"]), ("in4ge sp. z o.o.", "Warszawa", "2026-11-20"))
        self.assertEqual((o["salary"], o["seniority"], o["employment_type"]), ("150-170 PLN/hour", "mid", "b2b / b2b_contract"))
        self.assertEqual((o["job_function"], o["industry"]), ("pm", "Warszawa"))
        m = o["meta"]
        self.assertEqual((m["seniority"], m["employment"], m["salmin"], m["salmax"], m["salperiod"]), (["mid"], "b2b / b2b_contract", 150, 170, "hour"))
        self.assertEqual(m["location"], "")  # samo miasto nie jest informacją o kraju

    def test_stawka_z_waluty_oryginalnej_a_nie_z_przeliczenia(self):
        oferty = {o["tytul"]: o for o in bieg(justjoin, "justjoin", fxj("justjoin-strona1.json"))[0].oferty}
        self.assertEqual(oferty["Senior Leader Kotlin Engineer"]["salary"], "7500-8500 USD/month")  # pierwsza na liście jest kwota w PLN z przeliczenia
        self.assertEqual(oferty["Project Manager"]["salary"], "13000-15000 PLN/month")
        self.assertEqual(oferty["Mid Software Engineer / Backend Engineer – AI Platform"]["salary"], "")

    def test_kolejna_strona_od_kursora_z_odpowiedzi(self):
        strona = fxj("justjoin-strona1.json")
        pusta = {"data": [], "meta": {"from": 100, "next": {"cursor": None, "itemsCount": 100}}}
        w, zapytania = bieg(justjoin, "justjoin", lambda url, p, d: strona if p["from"] == 0 else pusta, okno_h=24)
        self.assertEqual([p["from"] for _, p, _ in zapytania], [0, 100])
        self.assertEqual(len(w.oferty), 6)

    def test_brak_kursora_konczy_zbieranie(self):
        strona = fxj("justjoin-strona1.json")
        strona["meta"]["next"]["cursor"] = None
        w, zapytania = bieg(justjoin, "justjoin", strona, okno_h=24, max_stron=20)
        self.assertEqual((len(zapytania), len(w.oferty)), (1, 6))

    def test_blad_strony_nie_przewraca_portalu(self):
        w, _ = bieg(justjoin, "justjoin", BladHttp("404"))
        self.assertEqual(w.oferty, [])
        self.assertTrue(w.bledy)

    def test_siedem_cyfr_ulamka_sekundy(self):
        self.assertEqual(justjoin.data("2026-11-20T10:40:00.3683102Z"), "2026-11-20T10:40:00.368310Z")
        self.assertEqual(justjoin.data("2026-11-22T08:15:55.457Z"), "2026-11-22T08:15:55.457Z")


class TestRocketJobs(unittest.TestCase):
    def test_ten_sam_silnik_pod_adresem_rocketjobs(self):
        w, zapytania = bieg(rocketjobs, "rocketjobs", fxj("rocketjobs-strona1.json"))
        self.assertEqual(zapytania[0][0], RJ)
        self.assertNotIn('remoteWorkOptions', zapytania[0][1])
        tytuly = ["🚀 Growth Associate – CEO Office 🚀", "Financial Services Consulting Lead", "Transformation Lead"]
        self.assertEqual([o["tytul"] for o in w.oferty], tytuly)
        o = w.oferty[1]
        self.assertEqual(o["job_id"], "rocketjobs_7d979aa8-9244-40f2-a94e-9bf40a6c40ec")
        self.assertEqual(o["url"], "https://rocketjobs.pl/oferta-pracy/youriteams-financial-services-consulting-lead-warszawa-finanse-kontroling")
        self.assertEqual((o["salary"], o["seniority"], o["job_function"]), ("150-180 PLN/hour", "manager", "finanse-kontroling"))


if __name__ == "__main__":
    unittest.main()
