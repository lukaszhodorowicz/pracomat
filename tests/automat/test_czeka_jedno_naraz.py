"""Kanał agenta MCP nie zatyka panelu: `/api/agent/czeka` liczone najwyżej raz naraz (P-9258, zdarzenie 9.12.2026).

Sprawdzają:
- 4 równoległe zapytania `GET /czeka` do panelu (atrapa wolnego liczenia) liczą wynik raz i wszystkie 4 go dostają;
- liczenia dla różnych agentów nie idą równolegle;
- kanał MCP nie wysyła drugiego `/czeka`, dopóki pierwsze trwa (ponowne połączenie kanału ani narzędzie `co_czeka`).
"""

from __future__ import annotations

import http.server
import json
import socketserver
import threading
import time
import unittest
from unittest import mock

from automat import agent_tokeny, api_agenta, api_agenta_odczyt, czeka_jedno

PANEL_TOKEN = "T" * 24
AGENT_TOKEN = "cvm_agent_testowy_token_123456"


class _WolneLiczenie:
    """Atrapa `odczyt.czeka`: liczy wolno i zapisuje, ile liczeń było i ile szło naraz."""

    def __init__(self, sekundy: float = 0.4) -> None:
        self.sekundy = sekundy
        self.liczba = 0
        self.naraz = 0
        self.maks_naraz = 0
        self._zamek = threading.Lock()

    def __call__(self, kon, stan, agent_nazwa: str) -> dict:
        with self._zamek:
            self.liczba += 1
            self.naraz += 1
            self.maks_naraz = max(self.maks_naraz, self.naraz)
        time.sleep(self.sekundy)
        with self._zamek:
            self.naraz -= 1
        return {"pozycje": [{"id": f"wybor:1/{self.liczba}"}], "liczba": 1, "ostatnie_zdarzenie_id": 7, "agent": agent_nazwa}


def _token(stan, naglowki) -> dict:
    nazwa = str(naglowki.get("Authorization") or "").removeprefix("Bearer ")
    return {"nazwa": nazwa, "zakresy": ["odczyt"]}


class TestPanelLiczyCzekaRaz(unittest.TestCase):
    def _rownolegle(self, tokeny: list[str], liczenie: _WolneLiczenie) -> list[tuple[int, dict]]:
        kon, wyniki, zamek = object(), [], threading.Lock()
        start = threading.Barrier(len(tokeny))

        def _zapytaj(tok: str) -> None:
            start.wait()
            odp = api_agenta.obsluz_api(kon, None, None, "GET", "czeka", {"Authorization": f"Bearer {tok}"}, b"")
            with zamek:
                wyniki.append(odp)

        with mock.patch.object(agent_tokeny, "sprawdz_token", _token), mock.patch.object(api_agenta_odczyt, "czeka", liczenie):
            watki = [threading.Thread(target=_zapytaj, args=(t,)) for t in tokeny]
            for w in watki:
                w.start()
            for w in watki:
                w.join(timeout=10)
        return wyniki

    def test_cztery_rownolegle_czeka_licza_raz_i_wszystkie_dostaja_wynik(self):
        liczenie = _WolneLiczenie()
        wyniki = self._rownolegle(["agent-mac"] * 4, liczenie)
        self.assertEqual(liczenie.liczba, 1, "równoległe /czeka liczyły wynik więcej niż raz")
        self.assertEqual(len(wyniki), 4)
        self.assertTrue(all(kod == 200 for kod, _ in wyniki))
        self.assertTrue(all(dane == wyniki[0][1] for _, dane in wyniki))
        self.assertEqual(wyniki[0][1]["liczba"], 1)
        self.assertEqual(czeka_jedno.PANEL.trwa(), 0)

    def test_rozni_agenci_nie_licza_rownolegle_i_kazdy_dostaje_swoj_wynik(self):
        liczenie = _WolneLiczenie(0.2)
        wyniki = self._rownolegle(["agent-a", "agent-b", "agent-a", "agent-b"], liczenie)
        self.assertEqual(liczenie.maks_naraz, 1)
        self.assertLessEqual(liczenie.liczba, 2 + 1)
        self.assertEqual({d["agent"] for _, d in wyniki}, {"agent-a", "agent-b"})

    def test_blad_liczenia_trafia_do_czekajacych_i_nie_blokuje_nastepnego(self):
        rodzaj = czeka_jedno.JednoNaraz()
        with self.assertRaises(RuntimeError):
            rodzaj.wynik("k", lambda: (_ for _ in ()).throw(RuntimeError("x")))
        self.assertEqual(rodzaj.wynik("k", lambda: 5), 5)


class _WolnyPanel:
    """Atrapa API agenta: `/czeka` odpowiada po chwili, `/zdarzenia` 503; liczy zapytania /czeka i ich równoległość."""

    def __init__(self, sekundy: float = 0.6) -> None:
        self.czeka_liczba = 0
        self.czeka_naraz = 0
        self.czeka_maks_naraz = 0
        self.pierwsze_trwa = threading.Event()
        zamek, rodzic = threading.Lock(), self

        class _Obsluga(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                if self.path.endswith("/api/agent/czeka"):
                    with zamek:
                        rodzic.czeka_liczba += 1
                        rodzic.czeka_naraz += 1
                        rodzic.czeka_maks_naraz = max(rodzic.czeka_maks_naraz, rodzic.czeka_naraz)
                    rodzic.pierwsze_trwa.set()
                    time.sleep(sekundy)
                    with zamek:
                        rodzic.czeka_naraz -= 1
                    kod, dane = 200, {"pozycje": [], "liczba": 0, "ostatnie_zdarzenie_id": 3}
                else:
                    kod, dane = 503, {"blad": "niedostępny"}
                surowe = json.dumps(dane).encode()
                self.send_response(kod)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(surowe)))
                self.end_headers()
                self.wfile.write(surowe)

        class _Serwer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self._serwer = _Serwer(("127.0.0.1", 0), _Obsluga)
        self.panel_url = f"http://127.0.0.1:{self._serwer.server_address[1]}/{PANEL_TOKEN}"
        threading.Thread(target=self._serwer.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def zamknij(self) -> None:
        self._serwer.shutdown()
        self._serwer.server_close()


class TestKanalBezDrugiegoCzeka(unittest.TestCase):
    def test_kanal_nie_wysyla_drugiego_czeka_w_trakcie_pierwszego(self):
        from automat import mcp_agenta_kanal, mcp_agenta_klient, mcp_agenta_narzedzia

        panel = _WolnyPanel()
        self.addCleanup(panel.zamknij)
        klient = mcp_agenta_klient.KlientAPI(panel.panel_url, AGENT_TOKEN)
        kanal = mcp_agenta_kanal.KanalZdarzen(klient, lambda wiad: None, przerwa_start_s=30.0, log_blad=lambda m: None)
        self.addCleanup(kanal.zatrzymaj)
        kanal.uruchom()
        self.assertTrue(panel.pierwsze_trwa.wait(timeout=5))

        # W trakcie pierwszego /czeka: ponowne połączenie kanału i narzędzie co_czeka z tej samej sesji.
        wyniki: list = []
        watki = [
            threading.Thread(target=lambda: wyniki.append(kanal._przekaz_czeka())),
            threading.Thread(target=lambda: wyniki.append(mcp_agenta_narzedzia.wywolaj_narzedzie(klient, "co_czeka", {}))),
        ]
        for w in watki:
            w.start()
        for w in watki:
            w.join(timeout=10)

        self.assertEqual(panel.czeka_maks_naraz, 1, "kanał wysłał drugie /czeka, gdy pierwsze jeszcze trwało")
        self.assertEqual(panel.czeka_liczba, 1)
        self.assertEqual(len(wyniki), 2)
        self.assertIn(True, wyniki)
        self.assertTrue(any(isinstance(w, tuple) and w[1] is False and '"liczba": 0' in w[0] for w in wyniki))
        self.assertEqual(kanal.last_event_id, 3)


if __name__ == "__main__":
    unittest.main()
