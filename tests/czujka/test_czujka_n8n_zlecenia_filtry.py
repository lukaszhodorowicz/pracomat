"""Zlecenia n8n: filtry na prawdziwej odpowiedzi community.n8n.io/c/jobs/13.json (1.12.2026).

Diagnoza z serwera (1.12.2026, stan.db `portale_biegi` za 28.11–1.12: 82 biegi, pobrane=5, po_filtrach=0):
- 25–30.11 na forum nie było żadnych nowych wątków (77 biegów dało pobrane=0 bez błędów HTTP),
- 5 pobrań z 1.12 (05:22–09:43 UTC) to 5 godzinnych pobrań tego samego jednego wątku (id=332530), odrzucanego
  wcześniej przez `ban` na słowo `engineer`. Po zdjęciu banu słowa `engineer` wyłącznie dla `n8n_zlecenia`
  wątek 332530 przechodzi filtry, a pozostałe bany (np. `developer`, `python`) i pozostałe źródła działają bez zmian.
"""

import datetime as dt
import unittest

from atrapy import AtrapaHttp, fxj, kontekst
from czujka.filtry import filtruj_agregatory, wykluczony_tytul
from czujka.konfiguracja import filtry_portalu
from czujka.oferta import Wynik, oferta
from czujka.tytuly import powod_tytulu, wzorzec_slow
from czujka.zrodla import n8n_zlecenia

TERAZ_GRUDZIEN = dt.datetime(2026, 12, 1, 10, 9, 9, tzinfo=dt.timezone.utc)
TERAZ_GRUDZIEN_MS = int(TERAZ_GRUDZIEN.timestamp() * 1000)


def bieg(dane, *, okno_h=24, teraz=TERAZ_GRUDZIEN, filtry=None):
    http = AtrapaHttp([(n8n_zlecenia.URL, dane)])
    ust = {"okno_h": okno_h}
    if filtry is not None:
        ust["filtry"] = filtry
    w = n8n_zlecenia.zbierz(kontekst(ust, http, teraz=teraz))
    przed_filtrem = [o["job_id"] for o in w.oferty]
    filtruj_agregatory([w], int(teraz.timestamp() * 1000), {"n8n_zlecenia": filtry} if filtry is not None else None)
    return w, przed_filtrem


def _wlasne_bez_engineer():
    baza = filtry_portalu("n8n_zlecenia")
    return {**baza, "tytul_zakazane": [s for s in baza["tytul_zakazane"] if "engineer" not in s]}


class TestN8nZleceniaFiltryNaPrawdziwejOdpowiedzi(unittest.TestCase):
    def test_okno_24h_z_1_grudnia_przepuszcza_watek_332530_przy_wlasnej_liscie_bez_engineer(self):
        # Próbka z 1.12.2026 (okno_h=24): przy własnej liście bez `engineer` wątek 332530 przechodzi filtry.
        w, przed = bieg(fxj("n8n-zlecenia-2026-12-01.json"), okno_h=24, teraz=TERAZ_GRUDZIEN, filtry=_wlasne_bez_engineer())
        self.assertEqual(w.pobrane, 1)
        self.assertEqual(przed, ["n8njobs_332530"])
        self.assertEqual([o["job_id"] for o in w.oferty], ["n8njobs_332530"])
        self.assertEqual(w.odrzucone, {})

    def test_okno_24h_w_dniach_ciszy_28_30_listopada_daje_zero_pobranych(self):
        # Między 24.11 (id=330606) a 1.12 (id=332530) nie pojawił się żaden wątek; w dniach 28–30.11 okno 24h daje 0.
        dane = fxj("n8n-zlecenia-2026-12-01.json")
        bez_grudnia = {"topic_list": {"topics": [t for t in dane["topic_list"]["topics"] if t["id"] != 332530]}}
        teraz_cisza = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.timezone.utc)
        w, przed = bieg(bez_grudnia, okno_h=24, teraz=teraz_cisza)
        self.assertEqual((w.pobrane, przed, w.oferty, w.odrzucone), (0, [], [], {}))

    def test_okno_31_dni_przepuszcza_zlecenia_z_engineer_a_szuka_dalej_odrzuca_cztery(self):
        dane = fxj("n8n-zlecenia-2026-12-01.json")
        watki = dane["topic_list"]["topics"]
        self.assertEqual(len(watki), 18)

        # W `zbierz()` bez ograniczenia okna odpadają 4 z 18 wątków — wszystkie za brak dopasowania wzorca `zlecenia_szuka`.
        szuka = wzorzec_slow(filtry_portalu("n8n_zlecenia")["zlecenia_szuka"])
        bez_szuka = [t["id"] for t in watki if not szuka.search(t["title"])]
        self.assertEqual(bez_szuka, [941, 327427, 327075, 326857])

        w, przed = bieg(dane, okno_h=24 * 31, teraz=TERAZ_GRUDZIEN, filtry=_wlasne_bez_engineer())
        self.assertEqual(w.pobrane, 14)
        self.assertEqual(len(przed), 14)

        # Po zdjęciu banu na `engineer` dla `n8n_zlecenia` wszystkie 14 wątków (w tym 4 z `engineer`) przechodzą filtry.
        self.assertEqual(w.odrzucone, {})
        self.assertEqual(len(w.oferty), 14)
        zostaly = {o["job_id"] for o in w.oferty}
        for jid in ("n8njobs_332530", "n8njobs_330154", "n8njobs_329465", "n8njobs_327196", "n8njobs_329316"):
            self.assertIn(jid, zostaly)

    def test_wszystkie_filtry_zrodla_i_ban_na_probkach_tytulow(self):
        swiezy = "2026-12-01T08:00:00.000Z"
        stary = "2026-11-20T08:00:00.000Z"
        dane = {
            "topic_list": {
                "topics": [
                    {"id": 1, "slug": "about", "created_at": swiezy, "title": "About the Jobs category"},
                    {"id": 2, "slug": "for-hire", "created_at": swiezy, "title": "[For Hire] Looking for n8n projects"},
                    {"id": 3, "slug": "no-szuka", "created_at": swiezy, "title": "Looking to Hire an n8n Expert"},
                    {"id": 4, "slug": "wykl", "created_at": swiezy, "title": "[HIRING] n8n + SAP ERP workflow freelancer"},
                    {"id": 5, "slug": "old", "created_at": stary, "title": "[HIRING] n8n workflow builder"},
                    {"id": 6, "slug": "eng-ok", "created_at": swiezy, "title": "Looking for an automation engineer: n8n bot"},
                    {"id": 7, "slug": "ok", "created_at": swiezy, "title": "[HIRING] Freelancer for n8n CRM workflow"},
                    {"id": 8, "slug": "ban-dev", "created_at": swiezy, "title": "Looking for an AI WhatsApp Developer"},
                ]
            }
        }
        # Sprawdzenie bezpośrednie poszczególnych reguł (własna lista n8n bez `engineer` vs wspólna lista):
        f_n8n = _wlasne_bez_engineer()
        f_agg = filtry_portalu("himalayas")
        self.assertTrue(wzorzec_slow(f_n8n["zlecenia_oferuje"]).search(dane["topic_list"]["topics"][1]["title"]))
        self.assertIsNone(wzorzec_slow(f_n8n["zlecenia_szuka"]).search(dane["topic_list"]["topics"][2]["title"]))
        self.assertTrue(wykluczony_tytul(dane["topic_list"]["topics"][3]["title"].lower(), f_n8n))
        self.assertEqual(powod_tytulu(dane["topic_list"]["topics"][5]["title"], f_agg), "ban")
        self.assertIsNone(powod_tytulu(dane["topic_list"]["topics"][5]["title"], f_n8n))
        self.assertIsNone(powod_tytulu("[ZLECENIE n8n] " + dane["topic_list"]["topics"][5]["title"], f_n8n))
        self.assertEqual(powod_tytulu("[ZLECENIE n8n] " + dane["topic_list"]["topics"][7]["title"], f_n8n), "ban")

        w, przed = bieg(dane, okno_h=24, teraz=TERAZ_GRUDZIEN, filtry=f_n8n)
        # Do `pobrane` trafiają id=6, id=7 i id=8; `ban` odrzuca tylko id=8 (developer), id=6 (engineer) i id=7 przechodzą.
        self.assertEqual(przed, ["n8njobs_6", "n8njobs_7", "n8njobs_8"])
        self.assertEqual([o["job_id"] for o in w.oferty], ["n8njobs_6", "n8njobs_7"])
        self.assertEqual(w.odrzucone, {"ban": 1})

    def test_inne_zrodla_dalej_odrzucaja_engineer(self):
        tytul = "Looking for an automation engineer: n8n booking bot & stateful CRM sync workflow"
        for profil in ("linkedin", "pracuj", "agregator"):
            self.assertEqual(powod_tytulu(tytul, profil), "ban")
        o = oferta("jobicy", tytul=tytul, firma="Acme", job_id="jobicy_1", posted="2026-12-01", lokalizacja="Worldwide")
        o["meta"] = {"seniority": [], "employment": "", "salmin": None, "salmax": None, "salperiod": "", "desc": "n8n", "categories": [], "location": "Worldwide"}
        w = Wynik("jobicy", oferty=[o])
        filtruj_agregatory([w], TERAZ_GRUDZIEN_MS)
        self.assertEqual(w.oferty, [])
        self.assertEqual(w.odrzucone, {"czarna lista": 1})


if __name__ == "__main__":
    unittest.main()
