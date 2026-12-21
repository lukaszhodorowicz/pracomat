"""Testy adaptera magazynu: odczyt z atrapą, bramka zapisu (WYSŁANE odmowa, ODRZUCONE tylko z uprawnieniem)."""

import json
import unittest
from pathlib import Path

import pomoc
from automat.magazyn import Magazyn, OdmowaZapisu, sprawdz_zapis

FIX = Path(__file__).parent / "fixtures"
POWODY = ["rola wygasła"]


def atrapa_odczytu(metoda, url, dane):
    plik = "baserow-strona2.json" if "page=2" in url else "baserow-strona1.json"
    return json.loads((FIX / plik).read_text(encoding="utf-8"))


class TestBramkaZapisu(unittest.TestCase):
    def test_wyslane_zawsze_odmowa(self):
        for status in (
            "WYSŁANE 2026-11-04 (Firma / formularz)",
            "wysłane 2026-11-04 (x)",
            "WYSLANE 2026-11-04 (x)",
        ):
            for zrodlo in ("automat", "wlasciciel:strona", "właściciel"):
                with self.assertRaises(OdmowaZapisu, msg=f"{status}/{zrodlo}"):
                    sprawdz_zapis(status, zrodlo, POWODY)

    def test_odrzucone_ze_strony_przechodzi(self):
        sprawdz_zapis(
            "ODRZUCONE 2026-11-04 (decyzja właściciela: strona, rola wygasła)",
            "wlasciciel:strona",
            POWODY,
        )

    def test_odrzucone_auto_z_powodem_z_listy_przechodzi(self):
        sprawdz_zapis(
            'ODRZUCONE 2026-11-04 (auto: rola wygasła, cytat: "closed")',
            "automat",
            POWODY,
        )

    def test_odrzucone_auto_z_powodem_spoza_listy_odmowa(self):
        with self.assertRaises(OdmowaZapisu):
            sprawdz_zapis(
                "ODRZUCONE 2026-11-04 (auto: nie lubię tej firmy)", "automat", POWODY
            )

    def test_odrzucone_automat_podpisany_jako_decyzja_wlasciciela_odmowa(self):
        with self.assertRaises(OdmowaZapisu):
            sprawdz_zapis(
                "ODRZUCONE 2026-11-04 (decyzja właściciela: strona, x)", "automat", POWODY
            )

    def test_inne_statusy_i_pusty_odmowa(self):
        for status in ("", "POMINIĘTE 2026-11-04 (duplikat)", "CZEKAMY"):
            with self.assertRaises(OdmowaZapisu):
                sprawdz_zapis(status, "wlasciciel:strona", POWODY)


class TestOdczyt(unittest.TestCase):
    def setUp(self):
        self.http = pomoc.AtrapaHttp(atrapa_odczytu)
        self.mag = Magazyn(pomoc.kon(), otworz=self.http)

    def test_kandydaci_ze_stronicowaniem_z_obu_tabel_bez_wierszy_ze_statusem(self):
        wynik = self.mag.kandydaci()
        self.assertEqual(sorted({o["id"] for o in wynik}), [101, 102, 103, 104])
        self.assertEqual({o["tab"] for o in wynik}, {625, 624})
        self.assertEqual(len(wynik), 8)  # cztery wiersze z dwóch stron, w obu tabelach
        self.assertTrue(all(o["status"] == "" for o in wynik))

    def test_kandydaci_pytaja_serwer_o_puste_statusy(self):
        self.mag.kandydaci()
        adresy = [w[1] for w in self.http.wywolania if "page=2" not in w[1]]
        self.assertTrue(all("filter__Status+aplikacji__empty" in a for a in adresy))

    def test_pola_oferty(self):
        o = next(x for x in self.mag.kandydaci() if x["id"] == 101)
        self.assertEqual(
            (o["firma"], o["tytul"], o["triaz"]),
            ("Testowa Spółka Alfa", "Marketing Automation Specialist", "KANDYDAT"),
        )
        self.assertEqual(o["kanal_url"], "https://jobs.lever.co/alfa/101")
        self.assertEqual(o["posted"], "2026-11-03")

    def test_wyslane_lapie_tez_pisownie_bez_ogonka(self):
        wynik = self.mag.wyslane()
        self.assertEqual(sorted({o["id"] for o in wynik}), [105, 106])
        self.assertEqual(len(wynik), 4)

    def test_naglowki_maja_token_i_user_agent(self):
        self.mag.kandydaci()
        naglowki = self.http.wywolania[0][3]
        self.assertEqual(naglowki["Authorization"], "Token token-testowy")
        self.assertIn("User-Agent", naglowki)


class TestZapis(unittest.TestCase):
    STATUS = "ODRZUCONE 2026-11-04 (decyzja właściciela: strona, rola wygasła)"

    def _http(self, obecny=""):
        def odp(metoda, url, dane):
            if metoda == "GET":
                return {"id": 7, "Status aplikacji": obecny}
            return {
                "items": [
                    {"id": 7, "Status aplikacji": dane["items"][0]["Status aplikacji"]}
                ]
            }

        return pomoc.AtrapaHttp(odp)

    def test_zapis_wysyla_jeden_batch_patch_z_poprawnym_ladunkiem(self):
        http = self._http()
        Magazyn(pomoc.kon(), otworz=http).ustaw_status(
            625, 7, self.STATUS, "wlasciciel:strona"
        )
        zapisy = http.zapisy()
        self.assertEqual(len(zapisy), 1)
        metoda, url, dane, _ = zapisy[0]
        self.assertEqual(metoda, "PATCH")
        self.assertIn("/table/625/batch/", url)
        self.assertEqual(dane, {"items": [{"id": 7, "Status aplikacji": self.STATUS}]})

    def test_wyslane_odmowa_i_zero_zapisow(self):
        http = self._http()
        with self.assertRaises(OdmowaZapisu):
            Magazyn(pomoc.kon(poziom=3), otworz=http).ustaw_status(
                625, 7, "WYSŁANE 2026-11-04 (x)", "automat"
            )
        self.assertEqual(http.wywolania, [])

    def test_tryb_tylko_do_odczytu_nic_nie_zapisuje(self):
        http = self._http()
        with self.assertRaises(OdmowaZapisu):
            Magazyn(pomoc.kon(), tylko_odczyt=True, otworz=http).ustaw_status(
                625, 7, self.STATUS, "wlasciciel:strona"
            )
        self.assertEqual(http.zapisy(), [])

    def test_wiersz_z_istniejacym_statusem_odmowa(self):
        http = self._http(obecny="WYSŁANE 2026-11-01 (ktoś był szybszy)")
        with self.assertRaises(OdmowaZapisu):
            Magazyn(pomoc.kon(), otworz=http).ustaw_status(
                625, 7, self.STATUS, "wlasciciel:strona"
            )
        self.assertEqual(http.zapisy(), [])

    def test_tabela_spoza_konfiguracji_odmowa(self):
        http = self._http()
        with self.assertRaises(OdmowaZapisu):
            Magazyn(pomoc.kon(), otworz=http).ustaw_status(
                999, 7, self.STATUS, "wlasciciel:strona"
            )
        self.assertEqual(http.wywolania, [])


if __name__ == "__main__":
    unittest.main()
