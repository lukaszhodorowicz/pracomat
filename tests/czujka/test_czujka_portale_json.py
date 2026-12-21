"""Testy `--portale-json` czujki: liczby per portal i liczniki HTTP rozpisane różnicą przed i po każdym portalu."""

import json
import tempfile
import unittest
from pathlib import Path

from atrapy import AtrapaHttp
from czujka.http import BladHttp
from czujka.zrodla import himalayas
from test_czujka_uruchom import bieg, http_portali, toml


class AtrapaZBledami(AtrapaHttp):
    """Atrapa, która jak prawdziwy `Http` liczy błąd HTTP, gdy trasa kończy się wyjątkiem."""

    def _odpowiedz(self, url, parametry, dane):
        try:
            return super()._odpowiedz(url, parametry, dane)
        except Exception:
            self.licznik["bledy_http"] += 1
            raise


class TestPortaleJson(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.k = Path(self._t.name)
        self.addCleanup(self._t.cleanup)

    def _bieg(self, http):
        plik = self.k / "portale.json"
        kod, wy, _ = bieg(
            "--config",
            str(toml(self.k)),
            "--portale-json",
            str(plik),
            "--wynik-json",
            str(self.k / "w.json"),
            http=http,
        )
        return (
            kod,
            wy,
            {p["portal"]: p for p in json.loads(plik.read_text(encoding="utf-8"))},
        )

    def test_blad_w_jednym_portalu_liczy_sie_tylko_temu_portalowi_a_suma_rowna_licznikowi(
        self,
    ):
        trasy = [
            (p, BladHttp("503") if p == himalayas.URL else o)
            for p, o in http_portali().trasy
        ]
        http = AtrapaZBledami(trasy)
        kod, wy, portale = self._bieg(http)
        self.assertEqual(kod, 2)
        self.assertEqual(portale["himalayas"]["bledy_http"], 1)
        self.assertTrue(portale["himalayas"]["bledy"])
        self.assertEqual(portale["pracuj"]["bledy_http"], 0)
        self.assertEqual(portale["jobicy"]["bledy_http"], 0)
        self.assertEqual(
            sum(p["bledy_http"] for p in portale.values()), http.licznik["bledy_http"]
        )
        self.assertEqual(
            sum(p["zapytania"] for p in portale.values()), http.licznik["zapytania"]
        )
        self.assertIn(f"błędów_http={http.licznik['bledy_http']}", wy)

    def test_liczby_portalu_maja_komplet_pol_a_wynik_json_zostaje_bez_zmian(self):
        kod, _, portale = self._bieg(http_portali())
        self.assertEqual(kod, 0)
        self.assertEqual(
            set(portale["pracuj"]),
            {
                "portal",
                "tabela",
                "pobrane",
                "po_filtrach",
                "nowe",
                "zapytania",
                "bledy_http",
                "blokady",
                "przerwany",
                "wstrzymany",
                "bledy",
                "odrzucone",
                "podsumowanie",
                "zatrzymany",
            },
        )
        self.assertEqual(
            (
                portale["pracuj"]["pobrane"],
                portale["pracuj"]["po_filtrach"],
                portale["pracuj"]["nowe"],
            ),
            (3, 1, 1),
        )
        self.assertGreater(portale["pracuj"]["zapytania"], 0)
        wynik = json.loads((self.k / "w.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(wynik[0]), {"portal", "klucz", "tytul", "firma", "url", "posted"}
        )

    def test_bez_przelacznika_plik_nie_powstaje(self):
        bieg("--config", str(toml(self.k)), http=http_portali())
        self.assertFalse((self.k / "portale.json").exists())


if __name__ == "__main__":
    unittest.main()
