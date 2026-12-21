"""Testy poprawek po przeglądzie krytyka (KB1, KW1-KW4, KD1, KD2): każdy odtwarza scenariusz porażki z przeglądu."""

import http.server
import json
import threading
import unittest

from atrapy import TERAZ, AtrapaHttp, fx, fxj, kontekst
from czujka.filtry import filtruj_agregatory
from czujka.http import Blokada, Http
from pomoc_frazy import sprawdz
from czujka.zrodla import linkedin, n8n_zlecenia, pracuj
from czujka.stawka import stawka_miesieczna
import importlib.util

from atrapy import KORZEN

UST = sprawdz({"portale": {"linkedin": {"kolejnosc": ["a", "b"], "grupy": {"a": ["fraza a1", "fraza a2"], "b": ["fraza b"]}, "zapytan_naraz": 1}}}).portale
TERAZ_MS = int(TERAZ.timestamp() * 1000)


class TestKB1RefererZPolskimiZnakami(unittest.TestCase):
    def test_prawdziwy_klient_wysyla_naglowek_z_polskimi_znakami_bez_wyjatku(self):
        odebrane = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                odebrane.append(self.headers["Referer"])
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        serwer = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=serwer.serve_forever, daemon=True).start()
        self.addCleanup(serwer.shutdown)
        for fraza in ("wdrożenia AI", "wykładowca", "sztuczna inteligencja"):
            Http(odstep_s=0).json(f"http://127.0.0.1:{serwer.server_port}/x", naglowki=pracuj.naglowki(fraza))
        self.assertEqual(odebrane[0], "https://www.pracuj.pl/praca/wdro%C5%BCenia%20AI;kw")
        self.assertEqual(len(odebrane), 3)


class TestKW1BanDlaZlecenN8n(unittest.TestCase):
    def test_zlecenia_z_banem_odpadaja_a_reszta_zostaje(self):
        http = AtrapaHttp([(n8n_zlecenia.URL, fxj("n8n-zlecenia.json"))])
        w = n8n_zlecenia.zbierz(kontekst({**UST["n8n_zlecenia"], "okno_h": 24 * 30}, http))
        self.assertEqual(len(w.oferty), 11)
        filtruj_agregatory([w], TERAZ_MS)
        self.assertEqual(len(w.oferty), 8)
        self.assertEqual(w.odrzucone, {"ban": 3})
        self.assertFalse(any("Developer" in o["tytul"] for o in w.oferty))
        # Przy własnej liście n8n bez `engineer` wątek z engineer przechodzi
        w2 = n8n_zlecenia.zbierz(kontekst({**UST["n8n_zlecenia"], "okno_h": 24 * 30}, http))
        bez_eng = {**UST["n8n_zlecenia"]["filtry"], "tytul_zakazane": [s for s in UST["n8n_zlecenia"]["filtry"]["tytul_zakazane"] if "engineer" not in s]}
        filtruj_agregatory([w2], TERAZ_MS, {"n8n_zlecenia": bez_eng})
        self.assertIn("n8njobs_325192", [o["job_id"] for o in w2.oferty])


def lista(url, p, d):
    return fx("li-listing.html") if p.get("start") == 0 else ""


def bieg_dwoch_grup(szczegoly=None, lista_b=None, **zmiany):
    ust = {**UST["linkedin"], **zmiany}
    trasy = [(linkedin.BAZA_LISTING, lambda u, p, d: (lista_b or lista)(u, p, d) if p["keywords"] == "fraza b" else lista(u, p, d)),
             (linkedin.BAZA_OFERTA, szczegoly or fx("li-oferta.html"))]
    http = AtrapaHttp(trasy)
    k = kontekst(ust, http, stan={})
    return linkedin.zbierz(k), k, http


class TestKW3WspolneWidzianeMiedzyGrupami(unittest.TestCase):
    def test_ten_sam_listing_w_dwoch_grupach_daje_osiem_ofert_i_osiem_stron_ogloszen(self):
        w, k, http = bieg_dwoch_grup()
        self.assertEqual(len(w.oferty), 8)
        self.assertEqual(len({o["job_id"] for o in w.oferty}), 8)
        self.assertEqual(sum(1 for u, _, _ in http.zapytania if u.startswith(linkedin.BAZA_OFERTA)), 8)


class TestKW2StanPrzyWstrzymaniu(unittest.TestCase):
    def test_bezpiecznik_w_drugiej_grupie_nie_zostawia_znacznika_pierwszej(self):
        import re

        inne_numery = re.sub(r"urn:li:jobPosting:(\d+)", r"urn:li:jobPosting:\g<1>9", fx("li-listing.html"))  # 11 cyfr: nowe oferty grupy b

        def listing(u, p, d):
            if p.get("start") != 0:
                return ""
            return inne_numery if p["keywords"] == "fraza b" else fx("li-listing.html")

        def strona(u, p, d):
            return "<html>pusto</html>" if len(u.rsplit("/", 1)[1]) == 11 else fx("li-oferta.html")

        http = AtrapaHttp([(linkedin.BAZA_LISTING, listing), (linkedin.BAZA_OFERTA, strona)])
        k = kontekst({**UST["linkedin"], "min_probka": 5, "prog_pustych": 0.5}, http, stan={})
        w = linkedin.zbierz(k)
        self.assertTrue(w.wstrzymany)  # grupa b: 8 ofert, wszystkie bez opisu
        # Na sucho tak samo jak z zapisem: oferty grupy a (pełna, czysta próbka) zapisały się po swojej stronie przed
        # grupą b i zostają; frazy a nie są doczytane (runda 2 nie zaszła), więc nie mają znaczników; z grupy b nic nie zostaje.
        self.assertEqual(k.stan["linkedin"]["grupy"], {})
        self.assertEqual(len(w.oferty), 8)
        self.assertTrue(all(len(o["job_id"]) != 11 for o in w.oferty))


class TestKD1BlokadaWPozniejszejFrazie(unittest.TestCase):
    def test_karty_pierwszej_frazy_zostaja_a_znacznik_nie_idzie_do_przodu(self):
        def lista_z_blokada(u, p, d):
            if p["keywords"] == "fraza a2" and p.get("start") == 10:
                return Blokada(u)
            return fx("li-listing.html") if p.get("start") == 0 else ""

        http = AtrapaHttp([(linkedin.BAZA_LISTING, lista_z_blokada), (linkedin.BAZA_OFERTA, fx("li-oferta.html"))])
        k = kontekst({**UST["linkedin"], "min_probka": 100}, http, stan={})
        w = linkedin.zbierz(k)
        self.assertTrue(w.przerwany)
        self.assertEqual(len(w.oferty), 8)  # karty z frazy a1 zachowane (bez opisów: strony ogłoszeń po blokadzie pomijamy)
        grupa_a = k.stan["linkedin"]["grupy"]["a"]
        self.assertIn(
            "fraza a1", grupa_a["frazy"]
        )  # a1 przejrzana w całości: ma własny znacznik
        self.assertNotIn(
            "fraza a2", grupa_a["frazy"]
        )  # blokada w a2 nie przesuwa jej znacznika
        self.assertNotIn("ostatni_sukces", grupa_a)  # nie każda fraza grupy ma wpis, więc grupa bez znacznika


class TestKW4StawkaMiesieczna(unittest.TestCase):
    def test_przeliczenia_jak_w_wezle_n8n(self):
        self.assertEqual(stawka_miesieczna("18 000 - 24 000 PLN"), (18000, 24000))
        self.assertEqual(stawka_miesieczna("120–150 zł netto / godz."), (20160, 25200))
        self.assertEqual(stawka_miesieczna("44 800 € gross"), (15904, 15904))  # 44800 € × 4,26 > 60 tys. zł: roczne, / 12 (parytet z JS sprawdzony na 976 cytatach)
        self.assertEqual(stawka_miesieczna("15-20 tys. zł brutto"), (15000, 20000))
        self.assertEqual(stawka_miesieczna(""), (None, None))
        self.assertEqual(stawka_miesieczna("do uzgodnienia"), (None, None))
        self.assertEqual(stawka_miesieczna("b2b 18 000 PLN"), (18000, 18000))  # „b2b” (2) odpada, gdy jest kwota >= 100

    def test_oferta_linkedina_z_kwota_w_opisie_ma_dwie_liczby(self):
        szczegoly = fx("li-oferta.html").replace("Creatio is an AI CRM", "Wynagrodzenie: 18 000 - 24 000 PLN netto. Creatio is an AI CRM", 1)
        w, _, _ = bieg_dwoch_grup(szczegoly=szczegoly)
        o = next(x for x in w.oferty if x["job_id"] == "4485825855")
        self.assertEqual((o["salary"], o["stawka_od"], o["stawka_do"]), ("18 000 - 24 000 PLN", "18000", "24000"))


class TestKD2OknoPorownania(unittest.TestCase):
    def test_ulamki_sekund_i_zly_format_od(self):
        spec = importlib.util.spec_from_file_location("porownaj_czujki2", KORZEN / "bin" / "porownaj-czujki.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)

        class Z:
            def strony(self, tab, parametry=""):
                yield {"results": [{"Pobrano": "2026-11-06T13:58:57.300Z", "Job ID": "7", "Job URL": ""}]}

        wynik = m.klucze_n8n(Z(), [625], "2026-11-06T13:58:57Z", "2026-11-06T15:00:00Z")
        self.assertEqual(wynik, {"linkedin": {"7"}})
        with self.assertRaises(m.BladMagazynu):
            m.klucze_n8n(Z(), [625], "wczoraj wieczorem", "2026-11-06T15:00:00Z")


if __name__ == "__main__":
    unittest.main()
