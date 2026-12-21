"""Pełny bieg `odsiew.uruchom` na magazynie SQLite z atrapą modelu: na sucho bez zapisu, normalnie z zapisem przez bramkę magazynu."""

import datetime
import json
import unittest
from unittest import mock

import pomoc_odsiew as po

from automat import ustawienia_zapis
from automat.magazyn_sqlite import MagazynSqlite
from automat.magazyn_wspolne import OdmowaZapisu
from odsiew import koszty, uruchom, wiersze, zwiad
from odsiew import ustawienia as ust

WIERSZE = [
    po.wiersz(1),  # zdalna, wszystkie kryteria zamknięte
    po.wiersz(2, opis="Tryb pracy: praca stacjonarna. " + po.OPIS_BIURO.replace("Praca w pełni zdalna: nie. ", "")),
    po.wiersz(3, opis="krótko"),  # do dociągnięcia opisu
    po.wiersz(4, firma="Zakazana sp. z o.o."),  # czarna lista
    po.wiersz(5, firma="Gamma", pobrano=datetime.date.today().isoformat(), opis="Analiza raportów i usprawnianie procesów. " * 15),  # nieznany tryb
    po.wiersz(6, status="WYSŁANE 2026-10-01", tytul="Brand Manager", firma="Beta"),
    po.wiersz(7, tytul="Brand Manager", firma="Beta Poland"),  # duplikat wysłanego 6
]


class TestOdsiewBieg(unittest.TestCase):
    def setUp(self):
        self.enterContext(po.osobna_pula())
        self.kat = po.konfiguracja(WIERSZE, test=self, firmy=["Zakazana"])
        self.atrapa = po.AtrapaModelu({})
        self.atrapa.podmien(self)
        stare = (zwiad.warstwy, koszty.kurs_nbp)
        zwiad.warstwy, koszty.kurs_nbp = po.ATRAPA_WARSTW, lambda: (4.0, "test")
        self.addCleanup(
            lambda: (
                setattr(zwiad, "warstwy", stare[0]),
                setattr(koszty, "kurs_nbp", stare[1]),
            )
        )

    def _wiersz(self, id_):
        mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
        try:
            w = mag._zapytanie(
                "SELECT status_aplikacji, triaz, kanal, ocena_wstepna, status_zrodlo, ocena_trybu, powod_odsiewu, odsiew_skryptem FROM oferty WHERE tab = 625 AND id = ?",
                (id_,),
            )[0]
            return dict(w)
        finally:
            mag.zamknij()

    def test_na_sucho_nic_nie_zapisuje_a_plan_i_koszt_sa_w_plikach(self):
        przed = [self._wiersz(i) for i in range(1, 8)]
        self.assertEqual(
            uruchom.main(["--config", str(self.kat / "odsiew.toml"), "--na-sucho"]), 0
        )
        self.assertEqual([self._wiersz(i) for i in range(1, 8)], przed)
        plan = [
            json.loads(l)
            for p in (ust.KATALOG / "na-sucho").glob("*.jsonl")
            for l in p.read_text().splitlines()
        ]
        wpisy = {p["wpis"]["id"]: p["wpis"] for p in plan if p["etap"] == "pula"}
        self.assertEqual(wpisy[1]["Triaż"], "KANDYDAT")
        self.assertNotIn("Ocena wstępna", wpisy[1])
        self.assertEqual(wpisy[1]["Kanał"], "Ashby")
        self.assertEqual(wpisy[2]["Triaż"], "ODRZUC")
        self.assertIn("odsiew skryptem: tryb pracy", wpisy[2]["Status aplikacji"])
        self.assertEqual(wpisy[3]["Triaż"], "DO_POTWIERDZENIA")
        self.assertIn("czarna lista", wpisy[4]["Status aplikacji"])
        self.assertEqual(wpisy[5]["Triaż"], "DO_POTWIERDZENIA_KRYTERIUM")
        self.assertNotIn("Ocena wstępna", wpisy[5])
        self.assertEqual(wpisy[5]["Kanał"], "Ashby")
        self.assertNotIn("Ocena wstępna", wpisy[2])
        self.assertIn("duplikat wysłanego 6", wpisy[7]["Status aplikacji"])
        koszt = [
            json.loads(l)
            for l in (ust.KATALOG / "koszty.jsonl").read_text().splitlines()
        ]
        self.assertTrue(koszt[-1]["dry_run"])
        self.assertIn("claude_wywolania", koszt[-1])
        self.assertCountEqual(self.atrapa.wywolania, ["zwiad"] * 2)
        self.assertFalse((ust.KATALOG / "alarmy.log").exists())

    def test_odrzuty_po_zwiadzie_respektuja_liste_konta(self):
        for wlaczony, status in ((True, "ODRZUCONE"), (False, "")):
            with self.subTest(wlaczony=wlaczony):
                kat = po.konfiguracja([po.wiersz(1)], test=self)
                plik = kat / "odsiew.toml"
                reguly = '["wygasla"]' if wlaczony else '[]'
                with plik.open("a", encoding="utf-8") as f:
                    f.write(f"\n[odsiew]\nauto_odrzut_po_zwiadzie = {reguly}\n")
                with mock.patch("odsiew.przebieg.kanal_recon", return_value={"zyje": False, "dowody": ["HTTP 410"]}):
                    self.assertEqual(uruchom.main(["--config", str(plik)]), 0)
                faktyczny = self._wiersz(1)["status_aplikacji"]
                self.assertEqual(faktyczny.split(" ")[0] if faktyczny else "", status)

    def test_bieg_zapisuje_przez_magazyn(self):
        self.assertEqual(uruchom.main(["--config", str(self.kat / "odsiew.toml")]), 0)
        w1, w2, w3, w5, w7 = (self._wiersz(i) for i in (1, 2, 3, 5, 7))
        self.assertEqual(
            (w1["triaz"], w1["kanal"], w1["ocena_wstepna"], w1["status_aplikacji"]),
            ("KANDYDAT", "Ashby", "", ""),
        )
        self.assertEqual(w2["triaz"], "ODRZUC")
        self.assertTrue(w2["status_aplikacji"].startswith("ODRZUCONE"))
        self.assertEqual(
            (w3["triaz"], w3["status_aplikacji"]), ("DO_POTWIERDZENIA", "")
        )
        for w, status in ((w1, "w grze"), (w2, "odpadła w kroku 2"), (w3, "do sprawdzenia")):
            self.assertEqual(json.loads(w["odsiew_skryptem"])["status"], status)
            self.assertEqual(w["ocena_trybu"], "")
        self.assertEqual(w5["triaz"], "DO_POTWIERDZENIA_KRYTERIUM")
        self.assertEqual(w5["ocena_wstepna"], "")
        self.assertEqual(w5["kanal"], "Ashby")
        self.assertIn("do potwierdzenia: tryb pracy:", w5["powod_odsiewu"])
        self.assertTrue(w7["status_aplikacji"].startswith("POMINIĘTE"))
        self.assertEqual(self._wiersz(6)["status_aplikacji"], "WYSŁANE 2026-10-01")
        [raport] = (ust.KATALOG / "raporty").glob("odsiew-*.txt")
        tekst_raportu = raport.read_text()
        self.assertIn("🎯 KANDYDACI:\n  • Marketing Automation Specialist (Alfa → Ashby) [#1]", tekst_raportu)
        self.assertIn("[kryterium] Marketing Automation Specialist", tekst_raportu)
        self.assertIn("kandydaci: 1, do potwierdzenia: 2", tekst_raportu)
        # Pełny odsiew podsumowuje szukanie adresu jak krok kanału: grupy i czas (D-2026-12-16-07).
        self.assertRegex(tekst_raportu, r"Szukanie adresu: adresy: z pamięci 0 \(\d+ s\), ze skryptu 0 \(\d+ s\), "
                                        r"od ChatGPT 2 \(\d+ s\), bez wyniku 0 \(\d+ s\)")

        self.atrapa.wywolania.clear()
        self.assertEqual(uruchom.main(["--config", str(self.kat / "odsiew.toml")]), 0)
        self.assertEqual(self.atrapa.wywolania, [])
        self.assertEqual(self._wiersz(5), w5)

    def test_zapis_z_panelu_kieruje_otwarte_kryterium_do_kolejki(self):
        plik = self.kat / "odsiew.toml"
        ustawienia_zapis.zapisz(plik, {("odsiew", "oferta_do_potwierdzenia"): "kolejka"}, litera="O")
        self.assertEqual(uruchom.main(["--config", str(plik)]), 0)
        for id_ in (1, 5):
            w = self._wiersz(id_)
            self.assertEqual((w["triaz"], w["kanal"], w["ocena_wstepna"]), ("KANDYDAT", "Ashby", ""))
        otwarta = self._wiersz(5)
        self.assertIn("do potwierdzenia: tryb pracy:", otwarta["powod_odsiewu"])
        self.assertTrue(any(
            o["krok"] == "model" and o["kryterium"] == "tryb pracy" and o["decyzja"] == "nie wiem"
            for o in json.loads(otwarta["odsiew_skryptem"])["odsiew"]
        ))
        self.assertCountEqual(self.atrapa.wywolania, ["zwiad"] * 2)

    def test_slad_biegu_zawiera_decyzje_i_zapis_osobno_dla_oferty(self):
        from automat import slad_langfuse

        (self.kat / "automat.toml").write_text(
            '[langfuse]\nadres = "https://example.test"\nklucz_publiczny = "test"\nklucz_tajny = "env:TEST"\n'
        )
        eksport = {}
        def odbierz(sesja, nazwa, etap, wezly):
            eksport[sesja] = {w.nazwa: w for w in wezly}

        with mock.patch.object(slad_langfuse, "Eksporter", return_value=odbierz):
            self.assertEqual(uruchom.main(["--config", str(self.kat / "odsiew.toml")]), 0)

        kandydat = eksport["625/1"]
        self.assertIn("Odsiew skryptem: tryb pracy", kandydat)
        self.assertNotIn("Triaż modelem", kandydat)
        self.assertIn("Odsiew: kryteria i szukanie kanału", kandydat)
        self.assertEqual(
            kandydat["Odsiew: zapis do bazy ofert"].wyjscie["zmiany"]["Triaż"],
            {"przed": "", "po": "KANDYDAT"},
        )
        self.assertIn("Odsiew: czarna lista pracodawców", eksport["625/4"])
        self.assertNotIn("Triaż modelem", eksport["625/4"])
        self.assertIn("Odsiew: czy to duplikat wysłanego", eksport["625/7"])

    def test_zmiana_profilu_ponawia_tylko_oferte_bez_statusu(self):
        config = str(self.kat / "odsiew.toml")
        self.assertEqual(uruchom.main(["--config", config]), 0)
        odrzucona = self._wiersz(2)
        (self.kat / "kandydat.toml").write_text('[preferencje]\ntryb_pracy = ["stacjonarna"]\n')
        cele = self.kat / "cele.json"
        cele.write_text('{"625": [1, 2]}')
        self.assertEqual(uruchom.main(["--config", config, "--tylko-id", str(cele), "--scisle-id"]), 0)
        self.assertIn("odsiew skryptem: tryb pracy", self._wiersz(1)["status_aplikacji"])
        self.assertEqual(self._wiersz(2), odrzucona)

    def test_bramka_magazynu_odsiewu(self):
        wiersze.otworz(False)
        with self.assertRaises(OdmowaZapisu):
            wiersze.zapisz(625, [{"id": 1, "Status aplikacji": "WYSŁANE (automat)"}])
        with self.assertRaises(OdmowaZapisu):
            wiersze.zapisz(625, [{"id": 1, "Job Title": "podmiana tytułu"}])
        przed = self._wiersz(6)
        wiersze.zapisz(
            625,
            [
                {
                    "id": 6,
                    "Triaż": "ODRZUC",
                    "Status aplikacji": "ODRZUCONE 2026-11-06 (x)",
                }
            ],
        )
        self.assertEqual(self._wiersz(6), przed)  # wiersz z WYSŁANE pominięty w całości
        wiersze.zapisz(
            625,
            [
                {
                    "id": 5,
                    "Triaż": "ODRZUC",
                    "Status aplikacji": "ODRZUCONE 2026-11-06 (x)",
                }
            ],
        )
        self.assertEqual(self._wiersz(5)["triaz"], "ODRZUC")
        wiersze.MAG.zamknij()

    def test_przelicz_tryb_12952_bez_modelu_i_bez_zmiany_checkpointu(self):
        kat = self.kat
        mag = MagazynSqlite(ust.KON)
        self.addCleanup(mag.zamknij)
        mag.wstaw(625, [po.wiersz(12952, tytul='AI Skills Trainer', firma='Firma Zeta',
                                 opis='Design online courses. Benefits: Work entirely remotely', triaz='SZKOLENIE_AI')],
                  zachowaj_id=True)
        mag.wstaw(625, [po.wiersz(12953, tytul='Trener', firma='Alfa',
                                 opis='Praca stacjonarna')], zachowaj_id=True)
        mag.zapisz_odsiew(625, [{'id': 12953, 'Triaż': 'DO_POTWIERDZENIA_WYMOG',
                                'Powód odsiewu': 'Sprawdź wymagany certyfikat'}])
        cele = kat / 'cele.json'
        cele.write_text('{"625": [12952, 12953]}')
        self.assertEqual(uruchom.main(['--config', str(kat / 'odsiew.toml'), '--przelicz-tryb', '--tylko-id', str(cele)]), 0)
        w = self._wiersz(12952)
        self.assertEqual(w['triaz'], 'SZKOLENIE_AI')
        self.assertEqual(json.loads(w['ocena_trybu'])['werdykt'], 'pasuje')
        self.assertEqual(self.atrapa.wywolania, [])
        blokada = self._wiersz(12953)
        self.assertEqual(blokada['triaz'], 'DO_POTWIERDZENIA_WYMOG')
        self.assertEqual(blokada['powod_odsiewu'], 'Sprawdź wymagany certyfikat')
        self.assertEqual(json.loads(blokada['ocena_trybu'])['werdykt'], 'nie_pasuje')

    def test_baserow_nie_nadpisuje_wyslanego(self):
        import pomoc
        from atrapa_baserow import AtrapaBaserow, wiersz_baserow

        from automat.magazyn_baserow import MagazynBaserow

        atrapa = AtrapaBaserow(
            {
                625: [
                    wiersz_baserow({"id": 1, "status": "WYSŁANE 2026-11-01"}),
                    wiersz_baserow({"id": 2}),
                ],
                624: [],
            }
        )
        mag = MagazynBaserow(pomoc.kon(), otworz=atrapa)
        pominiete = mag.zapisz_odsiew(
            625,
            [
                {
                    "id": 1,
                    "Triaż": "ODRZUC",
                    "Status aplikacji": "ODRZUCONE 2026-11-06 (x)",
                },
                {
                    "id": 2,
                    "Triaż": "ODRZUC",
                    "Status aplikacji": "ODRZUCONE 2026-11-06 (x)",
                },
            ],
        )
        self.assertEqual(pominiete, 1)
        w1, w2 = atrapa.tabele[625]
        self.assertEqual(
            (w1["Status aplikacji"], w1["Triaż"]), ("WYSŁANE 2026-11-01", "")
        )
        self.assertEqual(
            (w2["Status aplikacji"], w2["Triaż"]),
            ("ODRZUCONE 2026-11-06 (x)", "ODRZUC"),
        )
        self.assertEqual([i["id"] for z in atrapa.zapisy() for i in z[2]["items"]], [2])

    def test_eurj_bez_flaresolverra_z_konfiguracji(self):
        from odsiew import opisy

        def nie_wolno(*a, **k):
            raise AssertionError("FlareSolverr wywołany bez [opisy] flaresolverr_url")

        stare = (opisy.fetch_txt, opisy._d.fetch_flaresolverr, opisy._flaresolverr)
        opisy.fetch_txt = lambda url, timeout=30: "<html>wyzwanie przeglądarki</html>"
        opisy._d.fetch_flaresolverr = opisy._flaresolverr = nie_wolno
        self.addCleanup(
            lambda: (
                setattr(opisy, "fetch_txt", stare[0]),
                setattr(opisy._d, "fetch_flaresolverr", stare[1]),
                setattr(opisy, "_flaresolverr", stare[2]),
            )
        )
        self.assertEqual(
            opisy.opis_dla(
                {"Job ID": "eurj_1", "Job URL": "https://eu.example.test/1"}
            ),
            (None, "BŁĄD http"),
        )


if __name__ == "__main__":
    unittest.main()
