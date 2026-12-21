"""Testy RemoteOK (prawdziwa odpowiedź z 1.12.2026) i zgłaszania błędu, gdy agregator dostaje 200, a parser daje 0 ofert."""

import json
import tempfile
import unittest
from pathlib import Path

from atrapy import TERAZ, AtrapaHttp, fxj, kontekst
from automat import dziennik
from czujka import uruchom
from czujka.konfiguracja import DOMYSLNE
from pomoc_frazy import sprawdz
from czujka.zrodla import AGREGATORY, remoteok
from test_czujka_http import Odp, blad, klient
from test_czujka_uruchom import bieg, toml

UST = sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": ["AI Consultant"]}, "zapytan_naraz": 1}}}).portale


def ust_portali(**wlaczone):
    kon = {
        "agregatory": {"frazy": ["AI Automation Specialist"]},
        "portale": {n: {"wlaczony": n in wlaczone, **wlaczone.get(n, {})} for n in DOMYSLNE},
    }
    return sprawdz(kon)


class TestRemoteOkOdczyt(unittest.TestCase):
    def test_probka_prawdziwej_odpowiedzi_daje_oferty_bez_pre_filtra_fraz(self):
        dane = fxj("remoteok-2026-12.json")
        http = AtrapaHttp([(remoteok.URL, dane)])
        w = remoteok.zbierz(kontekst(UST["remoteok"], http))
        self.assertGreater(w.pobrane, 0)
        self.assertEqual(w.pobrane, 6)
        self.assertEqual(len(w.oferty), 6)
        self.assertEqual(w.bledy, [])
        self.assertTrue(all(o["job_id"].startswith("remoteok_") for o in w.oferty))
        po_id = {o["job_id"]: o for o in w.oferty}
        self.assertEqual(po_id["remoteok_1138360"]["tytul"], "GTM Lead - Outbound & Prospecting")
        self.assertEqual(po_id["remoteok_1138360"]["firma"], "ElevenLabs")
        self.assertEqual(po_id["remoteok_1138360"]["salary"], "")
        self.assertEqual(po_id["remoteok_1138354"]["salary"], "120000-140000 USD/annual")
        self.assertEqual(po_id["remoteok_1138229"]["lokalizacja"], "Worldwide")

    def test_odpowiedz_niebedaca_lista_daje_zero_bez_wyjatku(self):
        http = AtrapaHttp([(remoteok.URL, {"error": "rate limited"})])
        w = remoteok.zbierz(kontekst(UST["remoteok"], http))
        self.assertEqual((w.pobrane, w.oferty), (0, []))


class TestPustyWynikParsera(unittest.TestCase):
    def test_odpowiedz_200_z_pustym_wynikiem_parsera_daje_wpis_w_bledy_dla_agregatorow(self):
        przypadki = [
            ("remoteok", [{"last_updated": 1, "legal": "terms"}]),
            ("remoteok", []),
            ("himalayas", {"jobs": []}),
            ("jobicy", {"jobs": []}),
            ("workingnomads", {"hits": {"hits": []}}),
            ("weworkremotely", "<rss><channel></channel></rss>"),
            ("nofluffjobs", {"postings": []}),
            ("justjoin", {"data": []}),
            ("rocketjobs", {"data": []}),
            ("euremotejobs", "<html><body>challenge</body></html>"),
            ("n8n_zlecenia", {"topic_list": {"topics": []}}),
        ]
        self.assertEqual({p for p, _ in przypadki}, set(AGREGATORY))
        for portal, odp in przypadki:
            with self.subTest(portal=portal, odp=type(odp).__name__):
                tresc = odp if isinstance(odp, str) else json.dumps(odp)
                http, _ = klient(*(Odp(tresc) for _ in range(5)))
                u = ust_portali(**{portal: {"frazy": ["automation"]}})
                (w,) = uruchom.zbierz_portale(u, set(), {}, TERAZ, http)
                self.assertEqual(w.pobrane, 0)
                self.assertGreater(w.zapytania, 0)
                self.assertEqual(w.bledy_http, 0)
                self.assertTrue(w.bledy, f"oczekiwano wpisu w bledy dla {portal}")
                self.assertTrue(any("200" in b and "0" in b for b in w.bledy), w.bledy)

    def test_pusty_wynik_parsera_trafia_do_portale_json_i_portale_biegi(self):
        with tempfile.TemporaryDirectory() as t:
            k = Path(t)
            plik = k / "portale.json"
            http = AtrapaHttp([(remoteok.URL, [{"last_updated": 1, "legal": "terms"}])])
            kod, wy, _ = bieg(
                "--config",
                str(toml(k, wlaczone=("remoteok",))),
                "--na-sucho",
                "--portale-json",
                str(plik),
                http=http,
            )
            self.assertEqual(kod, 2)
            self.assertIn("BŁĄD:", wy)
            dane = json.loads(plik.read_text(encoding="utf-8"))
            self.assertEqual(len(dane), 1)
            self.assertEqual(dane[0]["portal"], "remoteok")
            self.assertEqual(dane[0]["pobrane"], 0)
            self.assertTrue(dane[0]["bledy"])
            db = dziennik.otworz(k / "stan.db")
            self.addCleanup(db.close)
            dziennik.zapisz_portale(db, "2026-12-01T10:00:00+00:00", "2026-12-01T10:00:00+00:00", dane)
            blad_w_panelu = dziennik.ostatni_blad(db, "remoteok", "2026-12-01")
            self.assertTrue(blad_w_panelu)
            self.assertIn("200", blad_w_panelu)

    def test_oferty_odrzucone_przez_wspolny_filtr_nie_daja_bledu_parsera(self):
        with tempfile.TemporaryDirectory() as t:
            k = Path(t)
            plik = k / "portale.json"
            http = AtrapaHttp([(remoteok.URL, fxj("remoteok-2026-12.json"))])
            kod, _, _ = bieg(
                "--config",
                str(toml(k, wlaczone=("remoteok",))),
                "--na-sucho",
                "--portale-json",
                str(plik),
                http=http,
            )
            dane = json.loads(plik.read_text(encoding="utf-8"))
            self.assertEqual(kod, 0)
            self.assertEqual(dane[0]["pobrane"], 6)
            self.assertEqual(dane[0]["po_filtrach"], 0)
            self.assertEqual(dane[0]["bledy"], [])

    def test_blad_http_nie_doklada_wpisu_o_odpowiedzi_200(self):
        http, _ = klient(blad(500), blad(500), blad(500))
        u = ust_portali(remoteok={})
        (w,) = uruchom.zbierz_portale(u, set(), {}, TERAZ, http)
        self.assertEqual(w.pobrane, 0)
        self.assertEqual(len(w.bledy), 1)
        self.assertNotIn("200", w.bledy[0])

    def test_ponowienie_po_429_zakonczone_200_z_zerem_daje_wpis_w_bledy(self):
        http, _ = klient(blad(429), Odp("[]"))
        u = ust_portali(remoteok={})
        (w,) = uruchom.zbierz_portale(u, set(), {}, TERAZ, http)
        self.assertEqual(w.pobrane, 0)
        self.assertEqual((w.zapytania, w.bledy_http), (2, 1))
        self.assertTrue(any("200" in b and "0" in b for b in w.bledy), w.bledy)

    def test_nie_agregator_z_zerem_pobranych_nie_dostaje_bledu_agregatora(self):
        http, _ = klient(Odp("<urlset></urlset>"), Odp("<urlset></urlset>"))
        u = ust_portali(remoterocketship={"odstep_s": 0})
        (w,) = uruchom.zbierz_portale(u, set(), {}, TERAZ, http)
        self.assertEqual(w.pobrane, 0)
        self.assertEqual(w.bledy, [])


if __name__ == "__main__":
    unittest.main()
