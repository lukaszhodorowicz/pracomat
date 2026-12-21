"""Testy API agenta dla uruchamiania i podglądu cyklu (`POST/GET /api/agent/cykl`), limitu dziennego, trybu propozycji i `cykl_koniec`."""

from __future__ import annotations

import datetime
import http.client
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu
from test_api_agenta import BAZA_URL, BazaTestuHTTP
from test_start_cykl import WIERSZE_PROBY, program

from test_cykl import Pracownik

from automat import (
    agent_tokeny,
    agent_zdarzenia,
    api_agenta_cykl,
    blokada,
    cykl as cykl_mod,
    dziennik,
    harmonogram,
    start_cykl,
    start_proba,
    strona,
)


def _poczekaj_na_koniec(kon, timeout_s: float = 8.0) -> None:
    koniec = time.monotonic() + timeout_s
    while time.monotonic() < koniec:
        if not start_cykl.trwa(kon):
            return
        time.sleep(0.03)
    raise AssertionError("cykl w tle nie zakończył się w czasie")


class TestApiAgentaCykl(BazaTestuHTTP):
    tryb_agenta = "decyduje_sam"

    def setUp(self):
        super().setUp()
        self.sygnal = self.dir / "sygnal-cykl"
        p = mock.patch.object(
            start_cykl,
            "polecenie",
            return_value=program(
                0,
                "[10:00:00] czujka   ok         kod=0 1.2 s nowych ofert: 3\n"
                "[10:00:04] koniec   ok         kod=0 0.0 s\n",
            ),
        )
        p.start()
        self.addCleanup(p.stop)

    def _token(self, nazwa: str = "asystent", zakresy=("odczyt", "decyzje")) -> str:
        _, tok = agent_tokeny.utworz(self.stan, nazwa, list(zakresy))
        return tok

    def test_post_cykl_wymaga_zakresu_decyzje_i_uzasadnienia(self):
        tok_odczyt = self._token("czytelnik", ("odczyt",))
        tok_dec = self._token("decydent", ("odczyt", "decyzje"))

        kod_bez, _ = self.api("POST", "cykl", token=None, cialo={"uzasadnienie": "test"})
        self.assertEqual(kod_bez, 403)

        kod_zak, odp_zak = self.api("POST", "cykl", token=tok_odczyt, cialo={"uzasadnienie": "test"})
        self.assertEqual(kod_zak, 403)
        self.assertIn("decyzje", odp_zak["blad"])

        kod_u, odp_u = self.api("POST", "cykl", token=tok_dec, cialo={})
        self.assertEqual(kod_u, 400)
        self.assertIn("uzasadnienie", odp_u["blad"])

        kod_get, odp_get = self.api("GET", "cykl", token=tok_odczyt)
        self.assertEqual(kod_get, 200, odp_get)
        self.assertFalse(odp_get["trwa"])
        self.assertEqual(odp_get["limit_dzienny"], 3)
        self.assertEqual(odp_get["zostalo_dzis"], 3)

    def test_post_cykl_uruchamia_w_tle_drugi_daje_409_i_zapisuje_dziennik(self):
        tok = self._token("agent-alfa", ("odczyt", "decyzje"))
        wiersze = (
            "[10:00:00] czujka   ok         kod=0 1.2 s nowych ofert: 4\n"
            "[10:00:02] koniec   ok         kod=0 0.0 s\n"
        )
        with mock.patch.object(
            start_cykl, "polecenie", return_value=program(0, wiersze, str(self.sygnal))
        ):
            kod1, odp1 = self.api(
                "POST",
                "cykl",
                token=tok,
                cialo={"uzasadnienie": "Właściciel poprosił o świeże oferty przed południem."},
            )
            self.assertEqual(kod1, 202, odp1)
            self.assertTrue(odp1["zastosowano"])
            self.assertTrue(odp1["bieg_id"])
            self.assertEqual(odp1["kto"], "agent:agent-alfa")
            self.assertEqual(odp1["zostalo_dzis"], 2)

            # Drugi POST w trakcie daje 409
            kod2, odp2 = self.api(
                "POST",
                "cykl",
                token=tok,
                cialo={"uzasadnienie": "Druga próba w trakcie biegu."},
            )
            self.assertEqual(kod2, 409, odp2)
            self.assertTrue(odp2["trwa"])

            # GET cykl w trakcie pokazuje trwa=True i kto uruchomił
            kod_g1, odp_g1 = self.api("GET", "cykl", token=tok)
            self.assertEqual(kod_g1, 200, odp_g1)
            self.assertTrue(odp_g1["trwa"])
            self.assertEqual(odp_g1["kto"], "agent:agent-alfa")
            self.assertEqual(odp_g1["bieg_id"], odp1["bieg_id"])
            self.assertTrue(odp_g1["start"])
            self.assertEqual(odp_g1["koniec"], "")
            self.assertIsNone(odp_g1["kod"])
            self.assertEqual(odp_g1["zostalo_dzis"], 2)

            # Kończymy proces-atrapę
            self.sygnal.write_text("ok", encoding="utf-8")
            _poczekaj_na_koniec(self.kon)

        # GET cykl po zakończeniu pokazuje koniec, kod wyjścia i ostatnie linie wydruku
        kod_g2, odp_g2 = self.api("GET", "cykl", token=tok)
        self.assertEqual(kod_g2, 200, odp_g2)
        self.assertFalse(odp_g2["trwa"])
        self.assertEqual(odp_g2["kto"], "agent:agent-alfa")
        self.assertTrue(odp_g2["koniec"])
        self.assertEqual(odp_g2["kod"], 0)
        self.assertIn("nowych ofert: 4", odp_g2["wydruk"])
        self.assertTrue(any("nowych ofert: 4" in linia for linia in odp_g2["ostatnie_linie"]))
        self.assertEqual(odp_g2["zostalo_dzis"], 2)

        # Dziennik decyzji ma autora agent:<nazwa> i uzasadnienie
        decyzje = self.stan.decyzje_akcji("uruchom_cykl")
        self.assertEqual(len(decyzje), 1)
        self.assertEqual(decyzje[0]["zrodlo"], "agent:agent-alfa")
        self.assertEqual(decyzje[0]["uzasadnienie"], "Właściciel poprosił o świeże oferty przed południem.")

        # Widoczne też w panelu Dziennik
        kod_d, html_d, _ = self.html_req("GET", "dziennik/archiwum")
        self.assertEqual(kod_d, 200)
        self.assertIn("agent:agent-alfa", html_d)
        self.assertIn("Właściciel poprosił o świeże oferty przed południem.", html_d)

    def test_trwajacy_cykl_z_harmonogramu_lub_panelu_daje_409_i_nie_zuzywa_limitu(self):
        tok = self._token("agent-beta", ("odczyt", "decyzje"))

        # 1. Cykl z harmonogramu (trzyma cykl.lock) -> 409
        zamek_plik = Path(self.kon["sciezki.stan_db"]).parent / "cykl.lock"
        zamek = blokada.zajmij(zamek_plik)
        self.assertIsNotNone(zamek)
        try:
            blokada.opisz(zamek, "2026-12-07T08:00:00+01:00")
            kod_h, odp_h = self.api("POST", "cykl", token=tok, cialo={"uzasadnienie": "Sprawdzenie konfliktu z harmonogramem."})
            self.assertEqual(kod_h, 409, odp_h)

            kod_gh, odp_gh = self.api("GET", "cykl", token=tok)
            self.assertEqual(kod_gh, 200)
            self.assertTrue(odp_gh["trwa"])
            self.assertEqual(odp_gh["kto"], "harmonogram")
            self.assertEqual(odp_gh["zostalo_dzis"], 3)
        finally:
            blokada.opisz(zamek, "")
            zamek.close()

        # 2. Cykl uruchomiony z panelu (start_cykl.uruchom) -> w trakcie 409, po zakończeniu limit dalej 3
        with mock.patch.object(
            start_cykl, "polecenie", return_value=program(0, WIERSZE_PROBY, str(self.sygnal))
        ):
            self.assertTrue(start_cykl.uruchom(self.kon))
            kod_p, odp_p = self.api("POST", "cykl", token=tok, cialo={"uzasadnienie": "Sprawdzenie konfliktu z panelem."})
            self.assertEqual(kod_p, 409, odp_p)
            self.sygnal.write_text("ok", encoding="utf-8")
            _poczekaj_na_koniec(self.kon)

        kod_g, odp_g = self.api("GET", "cykl", token=tok)
        self.assertEqual(kod_g, 200)
        self.assertEqual(odp_g["kto"], "panel")
        self.assertEqual(odp_g["uzyto_dzis"], 0)
        self.assertEqual(odp_g["zostalo_dzis"], 3)

    def test_czwarty_post_tego_samego_dnia_daje_429_z_godzina_a_harmonogram_nie_zuzywa_limitu(self):
        tok = self._token("agent-limit", ("odczyt", "decyzje"))

        # Cykl z harmonogramu (bez API agenta) zapisany w dzienniku nie zużywa limitu
        for i in range(3):
            kod, odp = self.api(
                "POST",
                "cykl",
                token=tok,
                cialo={"uzasadnienie": f"Bieg agenta nr {i + 1}."},
            )
            self.assertEqual(kod, 202, odp)
            self.assertEqual(odp["zostalo_dzis"], 2 - i)
            _poczekaj_na_koniec(self.kon)

        # Czwarty bieg tego samego dnia daje 429 z godziną odnowienia (północ w strefie instancji)
        kod4, odp4 = self.api(
            "POST",
            "cykl",
            token=tok,
            cialo={"uzasadnienie": "Czwarty bieg ponad dzienny limit."},
        )
        self.assertEqual(kod4, 429, odp4)
        self.assertEqual(odp4["limit"], 3)
        self.assertEqual(odp4["uzyto_dzis"], 3)
        self.assertEqual(odp4["zostalo_dzis"], 0)
        self.assertTrue(odp4["wolno_od"])
        dt_od = datetime.datetime.fromisoformat(odp4["wolno_od"])
        self.assertEqual((dt_od.hour, dt_od.minute, dt_od.second), (0, 0, 0))
        self.assertIn("00:00", odp4["blad"])

        # Cykl z panelu nadal nie podlega limitowi agenta
        self.assertTrue(start_cykl.uruchom(self.kon))
        _poczekaj_na_koniec(self.kon)

        # Zmiana [agent] cykle_dziennie w Ustawienia -> Samodzielność na 4 od razu pozwala na kolejny bieg
        _, html_u, _ = self.html_req("GET", "ustawienia/samodzielnosc")
        pola_u = pu.pola_formularza(html_u, "ustawienia/samodzielnosc")
        self.assertIn("agent.cykle_dziennie", pola_u)
        self.assertEqual(pola_u["agent.cykle_dziennie"], ["3"])
        pola_u["agent.cykle_dziennie"] = ["4"]
        kod_u, _, _ = self.html_req("POST", "ustawienia/samodzielnosc", pola_u)
        self.assertEqual(kod_u, 303)

        kod5, odp5 = self.api(
            "POST",
            "cykl",
            token=tok,
            cialo={"uzasadnienie": "Po podniesieniu limitu do 4 w panelu."},
        )
        self.assertEqual(kod5, 202, odp5)
        self.assertEqual(odp5["limit_dzienny"], 4)
        self.assertEqual(odp5["zostalo_dzis"], 0)
        _poczekaj_na_koniec(self.kon)

    def test_cykl_koniec_trafia_do_strumienia_zdarzen_sse_po_zakonczeniu_cyklu(self):
        tok = self._token("agent-sse", ("odczyt", "decyzje"))
        ostatnie = agent_zdarzenia.ostatnie_id(self.stan)
        odebrane: list[str] = []
        polaczono = threading.Event()

        def _czytaj():
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
            c.request(
                "GET",
                f"{BAZA_URL}/api/agent/zdarzenia",
                headers={"Authorization": f"Bearer {tok}", "Last-Event-ID": str(ostatnie)},
            )
            r = c.getresponse()
            polaczono.set()
            while True:
                linia = r.readline()
                if not linia:
                    break
                tekst = linia.decode("utf-8", "replace")
                odebrane.append(tekst)
                if '"cykl_koniec"' in tekst:
                    break
            c.close()

        watek = threading.Thread(target=_czytaj, daemon=True)
        watek.start()
        self.assertTrue(polaczono.wait(timeout=3.0))

        wiersze = (
            "[10:00:00] czujka   ok         kod=0 1.0 s nowych ofert: 7\n"
            "[10:00:02] koniec   ok         kod=0 0.0 s\n"
        )
        with mock.patch.object(start_cykl, "polecenie", return_value=program(0, wiersze)):
            kod, odp = self.api(
                "POST",
                "cykl",
                token=tok,
                cialo={"uzasadnienie": "Test zdarzenia cykl_koniec w SSE."},
            )
            self.assertEqual(kod, 202, odp)
            _poczekaj_na_koniec(self.kon)

        watek.join(timeout=4.0)
        strumien = "".join(odebrane)
        self.assertIn("event: cykl_koniec", strumien)
        data_linia = next(l for l in odebrane if l.startswith("data:") and "cykl_koniec" in l)
        payload = json.loads(data_linia[5:].strip())
        self.assertEqual(payload["rodzaj"], "cykl_koniec")
        self.assertEqual(payload["kod"], 0)
        self.assertEqual(payload["nowe_oferty"], 7)
        self.assertEqual(payload["kto"], "agent:agent-sse")
        self.assertEqual(payload["bieg_id"], odp["bieg_id"])

    def test_get_cykl_po_biegu_agenta_z_wpisem_w_cykle_zwraca_agenta_a_pozniejszy_harmonogram_go_zastepuje(self):
        tok = self._token("agent-cykle", ("odczyt", "decyzje"))
        wiersze = (
            "[10:00:00] czujka   ok         kod=0 1.2 s nowych ofert: 4\n"
            "[10:00:02] koniec   ok         kod=0 0.0 s\n"
        )
        with mock.patch.object(
            start_cykl, "polecenie", return_value=program(0, wiersze, str(self.sygnal))
        ):
            kod1, odp1 = self.api(
                "POST",
                "cykl",
                token=tok,
                cialo={"uzasadnienie": "Test wpisu w tabeli cykle podczas biegu agenta."},
            )
            self.assertEqual(kod1, 202, odp1)
            dt_start = datetime.datetime.fromisoformat(odp1["start"])
            cykl_nr = (dt_start + datetime.timedelta(seconds=1)).isoformat(timespec="seconds")
            czas_kon = (dt_start + datetime.timedelta(seconds=2)).isoformat(timespec="seconds")

            def _dopisz(db):
                db.executescript(dziennik.SCHEMAT)
                dziennik.zapisz_krok(
                    db,
                    {"cykl": cykl_nr, "czas": cykl_nr, "krok": "czujka", "status": "ok", "kod": 0, "czas_s": 1.0, "uwagi": "nowych ofert: 4"},
                )
                dziennik.zapisz_krok(
                    db,
                    {"cykl": cykl_nr, "czas": czas_kon, "krok": "koniec", "status": "ok", "kod": 0, "czas_s": 0.0, "uwagi": ""},
                )

            try:
                self.stan.w_zamku(_dopisz)
            finally:
                self.sygnal.write_text("ok", encoding="utf-8")
                _poczekaj_na_koniec(self.kon)

        kod_g, odp_g = self.api("GET", "cykl", token=tok)
        self.assertEqual(kod_g, 200, odp_g)
        self.assertFalse(odp_g["trwa"])
        self.assertEqual(odp_g["kto"], "agent:agent-cykle")
        self.assertEqual(odp_g["bieg_id"], odp1["bieg_id"])
        self.assertEqual(odp_g["kod"], 0)
        self.assertIn("nowych ofert: 4", odp_g["wydruk"])

        # Późniejszy cykl z harmonogramu (po zakończeniu biegu agenta) staje się najnowszym w GET /cykl
        with (
            mock.patch.object(cykl_mod, "podproces", side_effect=Pracownik(nowych=1)),
            mock.patch.object(cykl_mod, "pula_do_triazu", return_value={}),
            mock.patch.object(cykl_mod, "pula_ponowien", return_value={}),
            mock.patch.object(cykl_mod.logowanie_chatgpt, "wylogowany", return_value=False),
            mock.patch.object(harmonogram, "czy_szukac", return_value=True),
        ):
            self.assertEqual(cykl_mod.main(["--config", str(self.kon.plik)]), 0)

        kod_gh, odp_gh = self.api("GET", "cykl", token=tok)
        self.assertEqual(kod_gh, 200, odp_gh)
        self.assertFalse(odp_gh["trwa"])
        self.assertEqual(odp_gh["kto"], "harmonogram")
        self.assertNotEqual(odp_gh["bieg_id"], odp1["bieg_id"])
        self.assertEqual(odp_gh["kod"], 0)
        self.assertEqual(odp_gh["uzyto_dzis"], 1)

    def test_cykl_z_harmonogramu_emituje_cykl_koniec_i_nie_zuzywa_limitu(self):
        tok = self._token("agent-harm", ("odczyt", "decyzje"))
        ostatnie = agent_zdarzenia.ostatnie_id(self.stan)

        with (
            mock.patch.object(cykl_mod, "podproces", side_effect=Pracownik(nowych=2)),
            mock.patch.object(cykl_mod, "pula_do_triazu", return_value={}),
            mock.patch.object(cykl_mod, "pula_ponowien", return_value={}),
            mock.patch.object(cykl_mod.logowanie_chatgpt, "wylogowany", return_value=False),
            mock.patch.object(harmonogram, "czy_szukac", return_value=True),
        ):
            kod_c = cykl_mod.main(["--config", str(self.kon.plik)])
        self.assertEqual(kod_c, 0)

        zdarzenia = [z for z in agent_zdarzenia.od_id(self.stan, ostatnie) if z["rodzaj"] == "cykl_koniec"]
        self.assertEqual(len(zdarzenia), 1)
        self.assertEqual(zdarzenia[0]["nowe_oferty"], 2)
        self.assertEqual(zdarzenia[0]["kod"], 0)
        self.assertEqual(zdarzenia[0]["kto"], "harmonogram")

        # Limit agenta nienaruszony
        _, odp_g = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_g["uzyto_dzis"], 0)
        self.assertEqual(odp_g["zostalo_dzis"], 3)

    def test_cykl_reczny_z_wiersza_polecen_ma_etykiete_recznie(self):
        tok = self._token("agent-cli", ("odczyt",))
        for i, flagi in enumerate((["--wymus"], ["--portal", "himalayas"]), start=1):
            ostatnie = agent_zdarzenia.ostatnie_id(self.stan)
            czas_ts = f"2026-12-07T10:20:0{i}+00:00"
            with (
                mock.patch.object(cykl_mod, "podproces", side_effect=Pracownik()),
                mock.patch.object(cykl_mod, "pula_do_triazu", return_value={}),
                mock.patch.object(cykl_mod, "pula_ponowien", return_value={}),
                mock.patch.object(cykl_mod.logowanie_chatgpt, "wylogowany", return_value=False),
                mock.patch.object(cykl_mod, "teraz", return_value=czas_ts),
            ):
                self.assertEqual(cykl_mod.main(["--config", str(self.kon.plik), *flagi]), 0)
            zd = [z for z in agent_zdarzenia.od_id(self.stan, ostatnie) if z["rodzaj"] == "cykl_koniec"]
            self.assertEqual(len(zd), 1, flagi)
            self.assertEqual(zd[0]["kto"], "recznie", flagi)

        _, odp_g = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_g["kto"], "recznie")
        self.assertEqual(odp_g["uzyto_dzis"], 0)

    def test_get_cykl_panel_i_stary_plik_bez_cykle_id_po(self):
        tok = self._token("agent-edge", ("odczyt",))
        # 1. Cykl z panelu z wpisem w tabeli cykle i kodem wyjścia 2 -> zachowuje panel, bieg_id, wydruk i kod 2
        with mock.patch.object(
            start_cykl, "polecenie", return_value=program(2, "BŁĄD KONFIGURACJI: test\n", str(self.sygnal))
        ):
            bieg = start_cykl.uruchom_bieg(self.kon, kto="panel")
            self.assertIsNotNone(bieg)
            dt_s = datetime.datetime.fromisoformat(bieg["start"])
            c_nr = (dt_s + datetime.timedelta(seconds=1)).isoformat(timespec="seconds")

            def _wstaw_panel(db):
                db.executescript(dziennik.SCHEMAT)
                dziennik.zapisz_krok(
                    db, {"cykl": c_nr, "czas": c_nr, "krok": "czujka", "status": "blad", "kod": 2, "czas_s": 0.1, "uwagi": "test"}
                )
                dziennik.zapisz_krok(
                    db, {"cykl": c_nr, "czas": c_nr, "krok": "koniec", "status": "blad", "kod": 1, "czas_s": 0.0, "uwagi": ""}
                )

            try:
                self.stan.w_zamku(_wstaw_panel)
            finally:
                self.sygnal.write_text("ok", encoding="utf-8")
                _poczekaj_na_koniec(self.kon)

        _, odp_p = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_p["kto"], "panel")
        self.assertEqual(odp_p["bieg_id"], bieg["bieg_id"])
        self.assertEqual(odp_p["kod"], 2)
        self.assertIn("BŁĄD KONFIGURACJI", odp_p["wydruk"])

        # 2. Stary zapis kreator-cykl.json bez cykle_id_po: wpis z cykle między start a koniec należy do biegu z pliku
        start_cykl._zapisz(
            self.kon,
            {
                "bieg_id": "cykl-stary-1",
                "start": "2026-12-07T09:00:00+01:00",
                "koniec": "2026-12-07T09:05:00+01:00",
                "kod": 0,
                "pid": 1,
                "kto": "agent:stary",
                "uzasadnienie": "test",
            },
        )

        def _wstaw_srodek(db):
            db.execute("DELETE FROM cykle")
            dziennik.zapisz_krok(
                db, {"cykl": "2026-12-07T09:00:02+01:00", "czas": "2026-12-07T09:04:59+01:00", "krok": "koniec", "status": "ok", "kod": 0, "czas_s": 0.0, "uwagi": ""}
            )

        self.stan.w_zamku(_wstaw_srodek)
        _, odp_st = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_st["kto"], "agent:stary")
        self.assertEqual(odp_st["bieg_id"], "cykl-stary-1")

        # Wpis z cykle rozpoczęty po `koniec` biegu z pliku to osobny cykl harmonogramu
        def _wstaw_po(db):
            dziennik.zapisz_krok(
                db, {"cykl": "2026-12-07T12:00:00+01:00", "czas": "2026-12-07T12:03:00+01:00", "krok": "koniec", "status": "ok", "kod": 0, "czas_s": 0.0, "uwagi": ""}
            )

        self.stan.w_zamku(_wstaw_po)
        _, odp_po = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_po["kto"], "harmonogram")
        self.assertEqual(odp_po["bieg_id"], "2026-12-07T12:00:00+01:00")

    def test_dzien_wedlug_strefy_instancji_i_brak_duplikatu_cykl_koniec(self):
        tok_info, _ = agent_tokeny.utworz(self.stan, "agent-strefa", ["odczyt", "decyzje"])
        # 3 biegi zapisane na 2026-12-07 (23:30 czasu polskiego = 22:30 UTC)
        dzis_pl = datetime.datetime(2026, 12, 7, 23, 30, 0, tzinfo=harmonogram.STREFA)
        for i in range(3):
            api_agenta_cykl._zapisz_start_agenta(
                self.stan, f"bieg-{i}", "2026-12-07", dzis_pl.isoformat(), "agent-strefa", "test"
            )
        kod_lim, odp_lim = api_agenta_cykl.uruchom_z_api(
            self.kon, self.stan, tok_info, {"uzasadnienie": "Po limicie o 23:30 PL."}, "decyduje_sam", teraz=dzis_pl
        )
        self.assertEqual(kod_lim, 429)
        self.assertEqual(odp_lim["wolno_od"], "2026-12-08T00:00:00+01:00")

        # O 00:01 czasu polskiego (23:01 UTC 7 grudnia!) zaczyna się już nowy dzień instancji: limit odnowiony
        jutro_pl_z_utc = datetime.datetime(2026, 12, 7, 23, 1, 0, tzinfo=datetime.timezone.utc)
        st_nowy = api_agenta_cykl.stan_cyklu(self.kon, self.stan, teraz=jutro_pl_z_utc)
        self.assertEqual(st_nowy["uzyto_dzis"], 0)
        self.assertEqual(st_nowy["zostalo_dzis"], 3)

        # Deduplikacja cykl_koniec dla tego samego bieg_id (realny cykl.py + start_cykl._bieg)
        przed = agent_zdarzenia.ostatnie_id(self.stan)
        id1 = agent_zdarzenia.emituj_cykl_koniec(
            self.kon["sciezki.stan_db"], bieg_id="bieg-dedup-1", cykl_id="c1", kto="agent:x", kod=0, nowe_oferty=5
        )
        id2 = agent_zdarzenia.emituj_cykl_koniec(
            self.kon["sciezki.stan_db"], bieg_id="bieg-dedup-1", cykl_id="c1", kto="agent:x", kod=0, nowe_oferty=5
        )
        self.assertGreater(id1, 0)
        self.assertEqual(id2, 0)
        zd = [z for z in agent_zdarzenia.od_id(self.stan, przed) if z["rodzaj"] == "cykl_koniec"]
        self.assertEqual(len(zd), 1)


class TestApiAgentaCyklTylkoProponuje(BazaTestuHTTP):
    tryb_agenta = "tylko_proponuje"

    def setUp(self):
        super().setUp()
        self.wywolano = 0

        def _fake_polecenie(kon):
            self.wywolano += 1
            return program(0, "[10:00:00] czujka ok kod=0 0.1 s nowych ofert: 1\n")

        p = mock.patch.object(start_cykl, "polecenie", side_effect=_fake_polecenie)
        p.start()
        self.addCleanup(p.stop)

    def test_tylko_proponuje_zwraca_202_bez_procesu_i_panel_ma_przycisk_uruchomienia(self):
        _, tok = agent_tokeny.utworz(self.stan, "asystent-prop", ["odczyt", "decyzje"])
        kod, odp = self.api(
            "POST",
            "cykl",
            token=tok,
            cialo={"uzasadnienie": "Dawno nie było świeżego szukania."},
        )
        self.assertEqual(kod, 202, odp)
        self.assertFalse(odp["zastosowano"])
        self.assertEqual(odp["tryb"], "tylko_proponuje")
        self.assertEqual(odp["propozycja"]["rodzaj"], "uruchom_cykl")
        self.assertEqual(self.wywolano, 0)
        self.assertFalse(start_cykl.trwa(self.kon))
        # Propozycja nie zużywa dziennego limitu
        _, odp_g = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_g["uzyto_dzis"], 0)
        self.assertEqual(odp_g["zostalo_dzis"], 3)

        # W panelu (Dziś) pojawia się propozycja z przyciskiem uruchomienia
        kod_html, html, _ = self.html_req("GET", "")
        self.assertEqual(kod_html, 200)
        self.assertIn("agent:asystent-prop", html)
        self.assertIn("Dawno nie było świeżego szukania.", html)
        self.assertIn("zastosuj_propozycje_agenta", html)
        self.assertIn("Uruchom cykl", html)

        # Kliknięcie przycisku uruchomienia przez właściciela startuje cykl i zamyka propozycję
        kod_kl, _, nag = self.html_req(
            "POST",
            "klik",
            pola={
                "znacznik": [strona.znacznik(pu.TOKEN)],
                "akcja": ["zastosuj_propozycje_agenta"],
                "tab": ["0"],
                "wiersz": ["0"],
                "powrot": ["dzis"],
                "propozycja_id": [str(odp["propozycja"]["id"])],
            },
        )
        self.assertEqual(kod_kl, 303)
        self.assertEqual(nag["Location"], f"{BAZA_URL}/")
        _poczekaj_na_koniec(self.kon)
        self.assertEqual(self.wywolano, 1)

        # Propozycja zniknęła z Dziś
        _, html_po, _ = self.html_req("GET", "")
        self.assertNotIn("Dawno nie było świeżego szukania.", html_po)

        # Uruchomienie przez przycisk w panelu zapisało decyzję w dzienniku, ale nie zużyło limitu API agenta
        decyzje = self.stan.decyzje_akcji("uruchom_cykl")
        self.assertEqual(len(decyzje), 1)
        self.assertEqual(decyzje[0]["zrodlo"], "agent:asystent-prop")
        self.assertEqual(decyzje[0]["uzasadnienie"], "Dawno nie było świeżego szukania.")
        _, odp_g2 = self.api("GET", "cykl", token=tok)
        self.assertEqual(odp_g2["uzyto_dzis"], 0)


if __name__ == "__main__":
    unittest.main()
