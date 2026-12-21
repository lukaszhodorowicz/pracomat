"""Ręczne ponowienie triażu po przerwie w dostępie do modelu, bez sieci."""

import json
import sys
import time
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu
from test_api_agenta import BazaTestuHTTP

from automat import agent_tokeny, oferty_magazyn, serwer_klik, strona
from automat.magazyn_sqlite import MagazynSqlite
from odsiew.nieocenione import NIEOCENIONA, POWOD


class TestPonowTriaz(BazaTestuHTTP):
    def setUp(self):
        super().setUp()
        self.kon.dane["sqlite"]["plik"] = str(self.dir / "oferty.db")
        mag = MagazynSqlite(self.kon)
        self.addCleanup(mag.zamknij)
        for tab, nr, data, triaz, ocena in (
            (625, 901, "2026-12-01", NIEOCENIONA, ""),
            (624, 901, "2026-12-05", NIEOCENIONA, ""),
            (625, 902, "2026-12-05", NIEOCENIONA, ""),
            (625, 903, "2026-12-05", "KANDYDAT", "85% (z wymogów)"),
            (625, 904, "2026-12-05", "", ""),
            (625, 905, "2026-12-05", "ODRZUC", ""),
        ):
            mag.wstaw(tab, [{
                "id": nr, "tytul": f"Stanowisko {tab}/{nr}",
                "url": f"https://example.test/{tab}/{nr}", "pobrano": data,
                "triaz": triaz, "powod_odsiewu": POWOD, "ocena": ocena,
            }], zachowaj_id=True)
            mag.zapisz_odsiew(tab, [{"id": nr, "Oferta pola": '{"metoda": "test", "pola": {}}'}])

    def test_panel_ponawia_dwie_zaznaczone_po_wylogowaniu(self):
        self.assertEqual(self.kon.dane["limit_ponowien_triazu"], 0)
        _, lista, _ = self.html_req("GET", "oferty?stan=nieoceniona")
        self.assertTrue('value="625/901"' in lista, "Brak pola wyboru oferty 625/901")
        self.assertIn('value="624/901"', lista)
        self.assertIn("Oceń ponownie zaznaczone", lista)
        self.assertIn('data-bez-fragmentu="1" data-ponow-triaz', lista)
        _, oferta, _ = self.html_req("GET", "oferta/625/901")
        self.assertIn("Oceń ponownie", oferta)

        from automat import ponow_triaz

        sygnal = self.dir / "dalej"
        atrapa = """
import json, sqlite3, sys, time
from pathlib import Path
db, sygnal, ids = map(Path, sys.argv[1:])
assert json.loads(ids.read_text()) == {"624": [901], "625": [901]}
with sqlite3.connect(db) as con:
    con.execute("UPDATE oferty SET triaz='KANDYDAT', ocena_wstepna='84% (z wymogów)' WHERE tab=624 AND id=901")
for _ in range(500):
    if sygnal.exists():
        break
    time.sleep(0.01)
with sqlite3.connect(db) as con:
    con.execute("UPDATE oferty SET triaz='ODRZUC', powod_odsiewu='tryb pracy nie pasuje' WHERE tab=625 AND id=901")
"""
        def polecenie(kon, plik):
            return [sys.executable, "-c", atrapa, kon["sqlite.plik"], str(sygnal), str(plik)]

        with mock.patch.object(ponow_triaz, "polecenie", polecenie):
            kod, tresc, _ = self.html_req("POST", "ponow-triaz", {
                "znacznik": strona.znacznik(pu.TOKEN), "oferta": ["625/901", "624/901"],
            })
            self.assertEqual(kod, 202, tresc)
            adres = "fragment/ponow-triaz/" + json.loads(tresc)["bieg_id"]
            try:
                self.poczekaj(adres, lambda w: w["trwa"] and w["oceniono"] == 1)
            finally:
                sygnal.touch()
            wynik = self.poczekaj(adres, lambda w: not w["trwa"])
        self.assertEqual((wynik["kod"], wynik["oceniono"]), (0, 2))
        for tab, nr, werdykt in ((624, 901, "KANDYDAT"), (625, 901, "ODRZUC"), (625, 902, NIEOCENIONA)):
            self.assertEqual(oferty_magazyn.oferta(self.kon, tab, nr)["triaz"], werdykt)

    def poczekaj(self, adres, warunek):
        for _ in range(200):
            kod, tresc, _ = self.html_req("GET", adres)
            self.assertEqual(kod, 200, tresc)
            wynik = json.loads(tresc)
            if warunek(wynik):
                return wynik
            time.sleep(0.02)
        self.fail(f"Brak oczekiwanego postępu: {wynik}")

    def test_dzis_liczy_zaleglosc_z_obu_dni_i_linkuje_filtr(self):
        _, html, _ = self.html_req("GET", "")
        self.assertIn("<strong>Nieocenione:</strong> 3 oferty</div>", html)
        self.assertIn('href="oferty?stan=nieoceniona">Przejrzyj</a>', html)
        _, lista, _ = self.html_req("GET", "oferty?stan=nieoceniona")
        self.assertIn("Stanowisko 625/901", lista)
        self.assertIn("Stanowisko 624/901", lista)
        self.assertNotIn("Stanowisko 625/903", lista)
        self.assertNotIn("Stanowisko 625/904", lista)

    def test_api_wymaga_decyzji_i_dzieli_limit_z_cyklem(self):
        cfg = Path(self.kon.plik)
        cfg.write_text(cfg.read_text().replace("cykle_dziennie = 3", "cykle_dziennie = 1"))
        _, odczyt = agent_tokeny.utworz(self.stan, "czytelnik", ["odczyt"])
        _, dec = agent_tokeny.utworz(self.stan, "decydent", ["odczyt", "decyzje"])
        dane = {"oferty": [{"tab": 625, "wiersz": 901}], "uzasadnienie": "Ponowienie po zalogowaniu"}
        self.assertEqual(self.api("POST", "ponow-triaz", cialo=dane)[0], 403)
        self.assertEqual(self.api("POST", "ponow-triaz", token=odczyt, cialo=dane)[0], 403)
        self.assertEqual(self.api("POST", "ponow-triaz", token=dec, cialo={"oferty": dane["oferty"]})[0], 400)
        odrzucona = {**dane, "oferty": [{"tab": 625, "wiersz": 905}]}
        self.assertEqual(self.api("POST", "ponow-triaz", token=dec, cialo=odrzucona)[0], 409)
        oceniona = {**dane, "oferty": [{"tab": 625, "wiersz": 903}]}
        self.assertEqual(self.api("POST", "ponow-triaz", token=dec, cialo=oceniona)[0], 409)

        from automat import ponow_triaz

        with mock.patch.object(ponow_triaz, "polecenie", return_value=[sys.executable, "-c", "pass"]):
            kod, odp = self.api("POST", "ponow-triaz", token=dec, cialo=dane)
            self.assertEqual(kod, 202, odp)
            self.assertEqual(odp["zostalo_dzis"], 0)
            kod, postep = self.api("GET", "ponow-triaz/" + odp["bieg_id"], token=odczyt)
            self.assertEqual((kod, postep["razem"]), (200, 1))
            self.poczekaj("fragment/ponow-triaz/" + odp["bieg_id"], lambda w: not w["trwa"])
        self.assertEqual(self.api("POST", "ponow-triaz", token=dec, cialo=dane)[0], 429)
        self.assertEqual(self.api("POST", "cykl", token=dec, cialo=dane)[0], 429)


    def test_api_proponuje_a_panel_uruchamia_bez_zuzycia_limitu(self):
        cfg = Path(self.kon.plik)
        cfg.write_text(cfg.read_text().replace('tryb = "decyduje_sam"', 'tryb = "tylko_proponuje"'))
        _, dec = agent_tokeny.utworz(self.stan, "decydent", ["odczyt", "decyzje"])
        dane = {"oferty": [{"tab": 625, "wiersz": 901}], "uzasadnienie": "Ponowienie po zalogowaniu"}
        kod, odp = self.api("POST", "ponow-triaz", token=dec, cialo=dane)
        self.assertEqual(kod, 202, odp)
        self.assertFalse(odp["zastosowano"])
        self.assertEqual(odp["zostalo_dzis"], 3)
        self.assertEqual(self.api("GET", "ponow-triaz", token=dec)[0], 404)
        kod, html, _ = self.html_req("GET", "")
        self.assertTrue("Oceń ponownie oferty 625/901" in html)

        from automat import ponow_triaz

        with mock.patch.object(ponow_triaz, "polecenie", return_value=[sys.executable, "-c", "pass"]):
            kod, tresc, _ = self.html_req("POST", "klik", {
                "znacznik": strona.znacznik(pu.TOKEN),
                "akcja": serwer_klik.AKCJA_ZASTOSUJ_PROPOZYCJE,
                "propozycja_id": odp["propozycja"]["id"],
                "tab": 0, "wiersz": 0, "powrot": "dzis",
            })
            self.assertEqual(kod, 303, tresc)
            kod, postep = self.api("GET", "ponow-triaz", token=dec)
            self.assertEqual(kod, 200, postep)
            self.poczekaj("fragment/ponow-triaz/" + postep["bieg_id"], lambda w: not w["trwa"])
        self.assertEqual(self.api("GET", "cykl", token=dec)[1]["zostalo_dzis"], 3)
