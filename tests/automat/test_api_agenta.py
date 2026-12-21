"""Testy API zewnętrznego agenta: tokeny z zakresem, odczyt, decyzje, baza, nowe brzmienie, tryb proponowania, panel i SSE."""

from __future__ import annotations

import datetime
import http.client
import json
import queue
import tempfile
import threading
import time
import unittest
import urllib.parse
from types import SimpleNamespace
from pathlib import Path
from unittest import mock

import pytest

import atrapa_bramy as ab
import pomoc
import pomoc_ustawienia as pu
from automat import (
    agent_propozycje,
    agent_tokeny,
    agent_zdarzenia,
    api_agenta,
    baza_czytaj as bc,
    blokada,
    baza_dziennik as bd,
    baza_zapis as bz,
    konfiguracja,
    mcp_agenta_format,
    ocena_pytania as op,
    potok,
    potok_w_tle,
    rozstrzygniecia as roz,
    rozstrzygniecia_baza as rb,
    rozstrzygniecia_kroki as rk,
    serwer_strony,
    serwer_trasy,
    stan as st,
    strona,
    straznik_krokow,
    teczka,
    wybor,
)
from automat.strona_widok import Widok
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle

BAZA_URL = f"/{pu.TOKEN}"


def _utworz_baze(dane: Path) -> None:
    kat = dane / bc.BAZA
    (kat / "00-rdzen").mkdir(parents=True, exist_ok=True)
    (kat / "10-umiejetnosci").mkdir(parents=True, exist_ok=True)
    (kat / "20-bank").mkdir(parents=True, exist_ok=True)
    (kat / "00-rdzen" / "doswiadczenie.md").write_text(
        "# Doświadczenie\n\n"
        "- **Narzędzia AI** — wdrażałem Claude, n8n oraz Python w zespole produktowym _(potw. 2026-11-01, z CV)_\n"
        "- **Zarządzanie** — prowadziłem warsztaty z zespołami B2B _(potw. 2026-11-01, z CV)_\n",
        encoding="utf-8",
    )
    (kat / "00-rdzen" / "swiadome-braki.md").write_text(
        "# Świadome braki\n\n"
        "- ⛔ **Python** — nie programuję produkcyjnie w Pythonie _(potw. 2026-11-01, z CV)_\n",
        encoding="utf-8",
    )
    bz.zloz_cv(dane)


def _utworz_teczke_z_sprzecznoscia(
    wyniki: Path, dane: Path, stan: st.Stan, tab: int = 624, wiersz: int = 171
) -> tuple[Path, dict]:
    oferta = {
        "tab": tab,
        "id": wiersz,
        "firma": "Alfa Studio",
        "tytul": "AI Lead",
        "url": "https://alfa.test/171",
    }
    kat = teczka.zaloz(wyniki, oferta, "2026-12-06T10:00:00+00:00", pomoc.DZIS)
    teczka.zapisz(kat, "oferta.md", "# AI Lead\n\nOpis oferty Alfa Studio.")
    teczka.zapisz(kat, "ocena.md", "# Ocena\n\n**Score: 86%**\n\nDobre dopasowanie.")
    teczka.zapisz(kat, "research-firmy.md", "# Research\n\nFirma produktowa.")
    teczka.zapisz(kat, "cv-dopasowane.md", "# CV dopasowane\n\nTreść CV.")
    teczka.zapisz(kat, "list-motywacyjny.md", "# List\n\nTreść listu.")
    teczka.zapisz(kat, "formularz.json", {"system": "ashby", "werdykt_kanalu": "CV + LIST", "pola": []})
    teczka.zapisz_stan_biegu(kat, ["wiersz", "tryb", "kanal", "zywotnosc", "formularz", "oferta", "ocena", "research"], "cv")
    wpisy = bc.wpisy(dane)
    wa = next(w for w in wpisy if "Narzędzia AI" in w["tresc"])
    wb = next(w for w in wpisy if "nie programuję" in w["tresc"])
    r = rb.utworz_sprzecznosc_bazy(
        krok="cv",
        zrodlo="piszacy:cv",
        wpis_a={"plik": wa["plik"], "linia": wa["nr"], "tresc": wa["tresc"], "skrot": wa["skrot"]},
        wpis_b={"plik": wb["plik"], "linia": wb["nr"], "tresc": wb["tresc"], "skrot": wb["skrot"]},
        opis="Python: fakt kontra zakaz",
        dane=dane,
        nr=1,
    )
    roz.zapisz(kat, [r])
    stan.przejdz(tab, wiersz, st.WYBRANA, "automat", "kolejka", oferta)
    stan.przejdz(tab, wiersz, st.CV_W_TOKU, "automat", f"teczka: {kat.name}", oferta)
    stan.przejdz(tab, wiersz, st.DECYZJA, "automat", "czeka na decyzję: sprzeczność w bazie (cv)", oferta)
    return kat, r


class BazaTestuAPI(unittest.TestCase):
    tryb_agenta = "decyduje_sam"

    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        cfg = pu.kopia_wzorow(self.dir)
        self.dane = self.dir / "dane"
        _utworz_baze(self.dane)
        tekst = cfg.read_text(encoding="utf-8")
        tekst = tekst.replace('dane = "dane/przyklad"', f'dane = "{self.dane}"')
        if self.tryb_agenta != "tylko_proponuje":
            tekst = tekst.replace('tryb = "tylko_proponuje"', f'tryb = "{self.tryb_agenta}"')
        cfg.write_text(tekst, encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(cfg))
        self.wyniki = Path(self.kon["sciezki.wyniki"])
        self.magazyn = AtrapaMagazynu()
        self.stan = st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.wyniki, dane=self.dane)
        self.addCleanup(self.stan.zamknij)

    def api(self, metoda: str, sciezka: str, token: str | None = None, cialo: dict | None = None):
        adres = urllib.parse.urlsplit(sciezka)
        naglowki = {"Authorization": f"Bearer {token}"} if token is not None else {}
        dane = json.dumps(cialo, ensure_ascii=False).encode("utf-8") if cialo is not None else b""
        return api_agenta.obsluz_api(
            self.kon, self.magazyn, self.stan, metoda, adres.path, naglowki, dane,
            zapytanie=urllib.parse.parse_qs(adres.query),
        )


class BazaTestuHTTP(BazaTestuAPI):
    def setUp(self):
        super().setUp()
        self.serwer = serwer_strony.zrob_serwer(self.kon, self.magazyn)
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def api(self, metoda: str, sciezka: str, token: str | None = None, cialo: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        nag = {}
        if token is not None:
            nag["Authorization"] = f"Bearer {token}"
        dane_b = None
        if cialo is not None:
            dane_b = json.dumps(cialo, ensure_ascii=False).encode("utf-8")
            nag["Content-Type"] = "application/json; charset=utf-8"
        c.request(metoda, f"{BAZA_URL}/api/agent/{sciezka}", dane_b, nag)
        r = c.getresponse()
        raw = r.read().decode("utf-8")
        c.close()
        return r.status, json.loads(raw) if raw else {}

    def html_req(
        self, metoda: str, sciezka: str, pola: dict | None = None, naglowki: dict | None = None
    ):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        cialo = urllib.parse.urlencode(pola, doseq=True) if pola is not None else None
        nag = {"Content-Type": "application/x-www-form-urlencoded"} if cialo is not None else {}
        if naglowki:
            nag.update(naglowki)
        c.request(metoda, f"{BAZA_URL}/{sciezka}", cialo, nag)
        r = c.getresponse()
        tresc = r.read().decode("utf-8")
        nag_odp = dict(r.getheaders())
        c.close()
        return r.status, tresc, nag_odp


class TestPoprawCvPoZmianieBazy(BazaTestuHTTP):
    def przygotuj_oferte(self, tab, wiersz, firma, stan_koncowy):
        oferta = dict(tab=tab, id=wiersz, firma=firma, tytul="AI Lead", url=f"https://oferta.test/{wiersz}")
        dzis = datetime.date.today()
        kat = teczka.zaloz(self.wyniki, oferta, dzis.isoformat(), dzis)
        teczka.zapisz(kat, "cv-dopasowane.md", "Firma Wzorcowa — obecnie")
        teczka.zapisz(kat, "list-motywacyjny.md", "Doświadczenie w AI.")
        roz.zapisz(kat, [])
        for stan in (st.WYBRANA, st.CV_W_TOKU, stan_koncowy):
            self.stan.przejdz(tab, wiersz, stan, "automat", "test", oferta)
        return kat

    def test_firmadelta_panel_poprawia_swieze_cv_bez_tak(self):
        kat = self.przygotuj_oferte(625, 13016, "Firma Delta", st.CV_GOTOWE)
        _, html, _ = self.html_req("GET", "oferta/625/13016")
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, tresc, _ = self.html_req("POST", "klik", {
                "znacznik": strona.znacznik(self.kon["strona.token"]),
                "akcja": "popraw_cv_fakty", "tab": 625, "wiersz": 13016,
            })
        self.assertEqual(kod, 303, tresc)
        self.assertTrue('name="akcja" value="popraw_cv_fakty"' in html)
        self.assertTrue('data-zaczynam="Zaczynam…"' in html)
        _, postep, _ = self.html_req("GET", "oferta/625/13016")
        # potok jest podstawiony, więc nie zapisał początku kroku: karta czeka na jego znacznik, nie zgaduje kroku
        self.assertTrue("Oczekuję na rozpoczęcie kroku" in postep and "Piszę CV" in postep)
        start.assert_called_once_with(mock.ANY, 625, 13016)
        self.assertEqual(teczka.czytaj_znacznik(kat)["wstrzymany_krok"], "cv")
        self.assertTrue((kat / "_rozstrzygniecia.json").is_file())

    def test_poprawa_cv_zachowuje_blokujace_rozstrzygniecie_odpowiedzi(self):
        tab, wiersz = 625, 13178
        kat = self.przygotuj_oferte(tab, wiersz, "Firma Epsilon", st.DECYZJA)
        roz.zapisz(kat, [roz.utworz(
            id="r1", krok="odpowiedzi", dokument="odpowiedzi",
            sporna_rzecz="Firma Wzorcowa — obecnie",
            z_czym_sie_kloci={"cytat_bazy": "Firma Wzorcowa — 2026"},
            odpowiedzi=roz.odpowiedzi_dla_faktu(),
        )])
        teczka.zapisz_stan_biegu(kat, ["cv", "list"], "odpowiedzi")
        znacznik = teczka.czytaj_znacznik(kat)
        historia = roz.wczytaj(kat)
        _, tok = agent_tokeny.utworz(self.stan, "redaktor", ["decyzje"])

        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, tresc, _ = self.html_req("POST", "klik", {
                "znacznik": strona.znacznik(self.kon["strona.token"]),
                "akcja": "popraw_cv_fakty", "tab": tab, "wiersz": wiersz,
            })
            self.assertEqual(kod, 409, tresc)
            self.assertIn("odpowiedzi", tresc)
            kod, tresc = self.api("POST", f"oferta/{tab}/{wiersz}/popraw-cv", tok, {
                "uzasadnienie": "Zmieniono datę końca w bazie.",
            })
            self.assertEqual(kod, 409, tresc)
            self.assertIn("odpowiedzi", str(tresc))
        start.assert_not_called()
        self.assertEqual(self.stan.stan_wiersza(tab, wiersz), st.DECYZJA)
        self.assertEqual(teczka.czytaj_znacznik(kat), znacznik)
        self.assertEqual(roz.wczytaj(kat), historia)

    def test_firmabeta_api_poprawia_swieze_cv_bez_tak(self):
        _, tok = agent_tokeny.utworz(self.stan, "redaktor", ["decyzje"])
        for numer, (adres, stan_koncowy, dane) in enumerate((
            ("napisz", st.CV_GOTOWE, {"tryb": "aktualizuj"}),
            ("popraw-cv", st.CV_GOTOWE, {}),
            ("popraw-cv", st.DECYZJA, {}),
            ("popraw-cv", st.ZATRZYMANA, {}),
        )):
            with self.subTest(adres=adres, stan=stan_koncowy):
                wiersz = 20595 + numer
                kat = self.przygotuj_oferte(624, wiersz, "FIRMA BETA", stan_koncowy)
                with mock.patch("automat.potok_w_tle.uruchom") as start:
                    kod, odpowiedz = self.api("POST", f"oferta/624/{wiersz}/{adres}", tok, {
                        **dane, "uzasadnienie": "Zmieniono datę końca w bazie.",
                    })
                self.assertEqual(kod, 200, odpowiedz)
                start.assert_called_once_with(mock.ANY, 624, wiersz)
                self.assertTrue((kat / "_rozstrzygniecia.json").is_file())


class TestAutoryzacjaIZakresy(BazaTestuHTTP):
    def test_bez_tokena_zly_token_i_wylaczony_token_daja_403(self):
        self.assertEqual(self.api("GET", "czeka", token=None)[0], 403)
        self.assertEqual(self.api("GET", "czeka", token="nieistniejacy")[0], 403)

        rec, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt"])
        self.assertEqual(self.api("GET", "czeka", token=tok)[0], 200)

        agent_tokeny.wylacz(self.stan, rec["id"])
        self.assertEqual(self.api("GET", "czeka", token=tok)[0], 403)

    def test_zakres_odczyt_nie_moze_decydowac_ani_zmieniac_bazy(self):
        _, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        _, tok_odczyt = agent_tokeny.utworz(self.stan, "czytelnik", ["odczyt"])
        _, tok_dec = agent_tokeny.utworz(self.stan, "decydent", ["odczyt", "decyzje"])

        kod_dec, _ = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij",
            token=tok_odczyt,
            cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_a"}}, "uzasadnienie": "Wiem z rozmowy."},
        )
        self.assertEqual(kod_dec, 403)

        kod_baza, _ = self.api(
            "POST",
            "baza/dodaj",
            token=tok_odczyt,
            cialo={"plik": "00-rdzen/doswiadczenie.md", "tresc": "**Nowy** — fakt", "uzasadnienie": "Z sesji."},
        )
        self.assertEqual(kod_baza, 403)

        kod_baza2, _ = self.api(
            "POST",
            "baza/dodaj",
            token=tok_dec,
            cialo={"plik": "00-rdzen/doswiadczenie.md", "tresc": "**Nowy** — fakt", "uzasadnienie": "Z sesji."},
        )
        self.assertEqual(kod_baza2, 403)

    def test_tworzenie_i_wylaczanie_tokena_w_ustawieniach_pokazany_raz(self):
        kod, html, _ = self.html_req("GET", "ustawienia/samodzielnosc")
        self.assertEqual(kod, 200)
        zn = strona.znacznik(pu.TOKEN)
        kod_post, html_post, _ = self.html_req(
            "POST",
            "ustawienia/samodzielnosc",
            {
                "znacznik": [zn],
                "agent_token_akcja": ["utworz"],
                "agent_nazwa": ["moj-agent"],
                "agent_zakres": ["odczyt", "decyzje"],
            },
        )
        self.assertEqual(kod_post, 200)
        self.assertIn("cvm_agent_", html_post)
        # Wyciągnij wygenerowany token z odpowiedzi
        import re
        m = re.search(r"cvm_agent_[A-Za-z0-9_-]+", html_post)
        self.assertIsNotNone(m)
        surowy = m.group(0)
        # Na kolejnym GET token nie jest już pokazywany
        _, html_get, _ = self.html_req("GET", "ustawienia/samodzielnosc")
        self.assertNotIn(surowy, html_get)
        self.assertIn("moj-agent", html_get)
        # Token działa w API
        self.assertEqual(self.api("GET", "czeka", token=surowy)[0], 200)
        # Wyłączenie tokena w Ustawieniach
        token_id = agent_tokeny.lista(self.stan)[0]["id"]
        kod_wyl, _, _ = self.html_req(
            "POST",
            "ustawienia/samodzielnosc",
            {"znacznik": [zn], "agent_token_akcja": ["wylacz"], "agent_token_id": [str(token_id)]},
        )
        self.assertIn(kod_wyl, (200, 303))
        self.assertEqual(self.api("GET", "czeka", token=surowy)[0], 403)

    def test_tokeny_agenta_w_ustawieniach_dzialaja_z_x_fragment(self):
        import re

        zn = strona.znacznik(pu.TOKEN)
        nag_frag = {"X-Fragment": "1", "X-Adres": "ustawienia/samodzielnosc"}

        # Utworzenie tokena w przeglądarce (X-Fragment: 1) zwraca fragment z data-podmien i jednorazowym tokenem
        kod_ok, frag_ok, _ = self.html_req(
            "POST",
            "ustawienia/samodzielnosc",
            {
                "znacznik": [zn],
                "agent_token_akcja": ["utworz"],
                "agent_nazwa": ["asystent-ui"],
                "agent_zakres": ["odczyt", "decyzje"],
            },
            naglowki=nag_frag,
        )
        self.assertEqual(kod_ok, 200)
        self.assertNotIn("<!doctype html", frag_ok.lower())
        self.assertIn('id="ust-tokeny-agenta" data-podmien="ust-tokeny-agenta"', frag_ok)
        self.assertIn('id="agent-nowy-token"', frag_ok)
        self.assertIn("asystent-ui", frag_ok)
        self.assertIn("Aktywny", frag_ok)
        m = re.search(r"cvm_agent_[A-Za-z0-9_-]+", frag_ok)
        self.assertIsNotNone(m)
        surowy = m.group(0)
        self.assertEqual(self.api("GET", "czeka", token=surowy)[0], 200)

        # Błąd walidacji (zarezerwowana nazwa) zwraca 400 z fragmentem do podmiany i komunikatem błędu
        kod_bl, frag_bl, _ = self.html_req(
            "POST",
            "ustawienia/samodzielnosc",
            {
                "znacznik": [zn],
                "agent_token_akcja": ["utworz"],
                "agent_nazwa": ["mac"],
                "agent_zakres": ["odczyt"],
            },
            naglowki=nag_frag,
        )
        self.assertEqual(kod_bl, 400)
        self.assertNotIn("<!doctype html", frag_bl.lower())
        self.assertIn('id="ust-tokeny-agenta" data-podmien="ust-tokeny-agenta"', frag_bl)
        self.assertIn("alert-danger", frag_bl)
        self.assertNotIn("cvm_agent_", frag_bl)

        # Wyłączenie tokena w przeglądarce (X-Fragment: 1) zwraca 200 z odświeżoną tabelą i wyłącza token
        token_id = agent_tokeny.lista(self.stan)[0]["id"]
        kod_wyl, frag_wyl, _ = self.html_req(
            "POST",
            "ustawienia/samodzielnosc",
            {"znacznik": [zn], "agent_token_akcja": ["wylacz"], "agent_token_id": [str(token_id)]},
            naglowki=nag_frag,
        )
        self.assertEqual(kod_wyl, 200)
        self.assertNotIn("<!doctype html", frag_wyl.lower())
        self.assertIn('id="ust-tokeny-agenta" data-podmien="ust-tokeny-agenta"', frag_wyl)
        self.assertIn("Wyłączony", frag_wyl)
        self.assertNotIn('value="wylacz"', frag_wyl)
        self.assertEqual(self.api("GET", "czeka", token=surowy)[0], 403)

    def test_nazwy_agenta_wysylki_sa_zarezerwowane_i_nie_koliduja_z_decyzjami(self):
        from automat import magazyn_wspolne as mw

        for zabroniona in ("mac", "serwer", "SERWER", "wysylka"):
            with self.assertRaises(agent_tokeny.BladTokena):
                agent_tokeny.utworz(self.stan, zabroniona, ["odczyt"])

        # Bramka magazynu nie ufa agentowi wysyłki (agent:mac / agent:serwer), ufa agentowi decyzji
        with self.assertRaises(mw.OdmowaZapisu):
            mw.sprawdz_zapis("ODRZUCONE 2026-12-06 (agent:serwer)", "agent:serwer", [])
        with self.assertRaises(mw.OdmowaZapisu):
            mw.sprawdz_zapis("ODRZUCONE 2026-12-06 (agent:mac)", "agent:mac", [])
        mw.sprawdz_zapis("ODRZUCONE 2026-12-06 (decyzja agent:klaudiusz, test)", "agent:klaudiusz", [])

        # Wpisy wysyłki (agent:serwer, agent:mac) nie trafiają do karty „Decyzje agenta” na stronie oferty
        # i ich odrzucenie (ogłoszenie zdjęte) nie daje się cofnąć jako odrzucenie właściciela/agenta decyzji.
        oferta = {"tab": 625, "id": 77, "firma": "WysylkaCo", "tytul": "Lead", "url": "https://w.test/77"}
        self.stan.przejdz(625, 77, st.WYBRANA, "automat", "start", oferta)
        self.stan.przejdz(625, 77, st.CV_W_TOKU, "automat", "piszę", oferta)
        self.stan.przejdz(625, 77, st.CV_GOTOWE, "automat", "gotowe", oferta)
        self.stan.przejdz(625, 77, st.DO_WYSYLKI, "wlasciciel:strona", "wysyłka", oferta)
        self.stan.przejdz(625, 77, st.W_WYSYLCE, "agent:serwer", "wysyłka reczna, zadanie 1", oferta)
        self.stan.przejdz(625, 77, st.ZATRZYMANA, "agent:serwer", "ogłoszenie zdjęte", oferta)
        self.stan.przejdz(625, 77, st.ODRZUCONA, "agent:serwer", "ogłoszenie zdjęte", oferta)

        kod_of, html_of, _ = self.html_req("GET", "oferta/625/77")
        self.assertEqual(kod_of, 200)
        self.assertNotIn("cv-decyzje-agenta", html_of)

        kod_cof, _ = serwer_strony.obsluz_klik(
            self.kon,
            self.magazyn,
            self.stan,
            {"akcja": "cofnij_odrzucenie", "tab": "625", "wiersz": "77"},
            sprawdz_znacznik=False,
        )
        self.assertEqual(kod_cof, 409)


class TestOdczytIZapisBazy(BazaTestuAPI):
    def test_odczyt_oferty_rozstrzygniec_bazy_i_do_wyboru(self):
        _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        dzis_d = datetime.date.today()
        o_wybor = [
            pomoc.oferta(
                id=55,
                tytul="Growth AI Lead",
                firma="Beta",
                posted=dzis_d.isoformat(),
                pobrano=f"{dzis_d.isoformat()}T08:00:00Z",
            )
        ]
        self.stan.zapisz_bieg(wybor.wybierz(o_wybor, [], [], self.kon, None, dzis_d, 0))
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt"])

        kod, czeka = self.api("GET", "czeka", token=tok)
        self.assertEqual(kod, 200)
        self.assertTrue(any(p["tab"] == 624 and p["wiersz"] == 171 for p in czeka["pozycje"]))

        kod, of_d = self.api("GET", "oferta/624/171", token=tok)
        self.assertEqual(kod, 200)
        self.assertEqual(of_d["stan"], st.DECYZJA)
        self.assertIn("Opis oferty Alfa Studio", of_d["ogloszenie"]["tresc"])
        self.assertIn("Score: 86%", of_d["ocena"]["tresc"])
        self.assertIn("Firma produktowa", of_d["research"])
        self.assertIn("Treść CV", of_d["cv"]["md"])
        self.assertIn("Treść listu", of_d["list"])
        self.assertTrue(of_d["pliki"])

        kod, roz_d = self.api("GET", "oferta/624/171/rozstrzygniecia", token=tok)
        self.assertEqual(kod, 200)
        self.assertEqual(len(roz_d["rozstrzygniecia"]), 1)
        self.assertEqual(roz_d["rozstrzygniecia"][0]["rodzaj"], "sprzecznosc_bazy")

        kod, wyb_d = self.api("GET", "oferty-do-wyboru", token=tok)
        self.assertEqual(kod, 200)
        self.assertTrue(any(o["id"] == 55 for o in wyb_d["oferty"]))

        kod, baza_d = self.api("GET", "baza", token=tok)
        self.assertEqual(kod, 200)
        self.assertTrue(all("skrot" in w for w in baza_d["wpisy"]))
        kod, podglad = self.api("GET", "baza/cv", token=tok)
        self.assertEqual(kod, 200)
        self.assertIn("Narzędzia AI", podglad["podglad_cv"])

    def test_zapis_bazy_przez_api_dziennik_i_podglad_cv(self):
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt", "baza"])
        kod, d = self.api(
            "POST",
            "baza/dodaj",
            token=tok,
            cialo={
                "plik": "10-umiejetnosci/nowe.md",
                "tresc": "**SQL** — codzienna analiza danych w BigQuery",
                "uzasadnienie": "Właściciel używa BigQuery w bieżącym projekcie.",
            },
        )
        self.assertEqual(kod, 200, d)
        skrot = d["skrot"]
        self.assertIn("SQL", (self.dane / "cv-bazowe.md").read_text(encoding="utf-8"))

        kod2, d2 = self.api(
            "POST",
            "baza/zastap",
            token=tok,
            cialo={
                "skrot": skrot,
                "tresc": "**SQL** — analiza danych w BigQuery i PostgreSQL",
                "uzasadnienie": "Doprecyzowanie o PostgreSQL.",
            },
        )
        self.assertEqual(kod2, 200, d2)
        # Stary skrót daje teraz 409
        self.assertEqual(
            self.api("POST", "baza/usun", token=tok, cialo={"skrot": skrot, "uzasadnienie": "Stary."})[0],
            409,
        )
        wpisy_dz = bd.czytaj(self.dane, kto="agent:klaudiusz")
        self.assertEqual(len(wpisy_dz), 2)
        self.assertEqual(wpisy_dz[0]["uzasadnienie"], "Doprecyzowanie o PostgreSQL.")


class TestOdczytDecyzjeIBaza(BazaTestuHTTP):
    def test_rozstrzygnij_tryb_hybryda_zapisuje_autora_i_wznawia(self):
        oferta = pomoc.oferta(tab=624, id=171, tytul="AI Lead", firma="Alfa Studio")
        kat = teczka.zaloz(self.wyniki, oferta, "2026-12-06T10:00:00+00:00", pomoc.DZIS)
        r = rk.rozstrzygniecie_trybu(mock.Mock(oferta=oferta), "Elastyczne warunki pracy.")
        roz.zapisz(kat, [r])
        teczka.zapisz_stan_biegu(kat, ["wiersz"], "tryb")
        self.stan.przejdz(624, 171, st.WYBRANA, "automat", "kolejka", oferta)
        self.stan.przejdz(624, 171, st.CV_W_TOKU, "automat", f"teczka: {kat.name}", oferta)
        self.stan.przejdz(624, 171, st.DECYZJA, "automat", "czeka na decyzję: niejasny tryb", oferta)
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt", "decyzje"])

        uzas = "Właściciel potwierdził wyjątek dla tej oferty hybrydowej."
        with mock.patch.object(potok_w_tle, "uruchom") as start:
            kod, odp = self.api(
                "POST", "oferta/624/171/rozstrzygnij", token=tok,
                cialo={"odpowiedzi": {r["id"]: {"dzialanie": "hybryda"}}, "uzasadnienie": uzas},
            )
        self.assertEqual(kod, 200, odp)
        self.assertTrue(odp["zastosowano"])
        start.assert_called_once()
        self.assertEqual(self.stan.stan_wiersza(624, 171), st.WYBRANA)
        zapis = roz.wczytaj(kat)[0]
        self.assertEqual((zapis["odpowiedz"], zapis["kto"], zapis["uzasadnienie"]), ("hybryda", "agent:klaudiusz", uzas))

    def test_decyzja_sprzecznosc_bazy_decyzja_wybrana_cv_w_toku_i_panel(self):
        kat, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt", "decyzje", "baza"])

        # Brak uzasadnienia -> 400
        kod_bez, _ = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij",
            token=tok,
            cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_a"}}},
        )
        self.assertEqual(kod_bez, 400)

        uzas = "Właściciel w sesji z 6.12 potwierdził, że korzysta z Pythona w projektach AI."
        with mock.patch.object(potok_w_tle, "uruchom") as m_start:
            kod, odp = self.api(
                "POST",
                "oferta/624/171/rozstrzygnij",
                token=tok,
                cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_a"}}, "uzasadnienie": uzas},
            )
        self.assertEqual(kod, 200, odp)
        self.assertTrue(odp["zastosowano"])
        self.assertEqual(self.stan.stan_wiersza(624, 171), st.WYBRANA)
        m_start.assert_called_once()

        # Sprawdź zapis w rozstrzygnięciach i decyzje.zrodlo
        zapisane = roz.wczytaj(kat)[0]
        self.assertEqual(zapisane["kto"], "agent:klaudiusz")
        self.assertEqual(zapisane["uzasadnienie"], uzas)
        wiersze = self.stan.decyzje_oferty(624, 171)
        self.assertTrue(any(w["zrodlo"] == "agent:klaudiusz" and uzas in (w.get("uzasadnienie") or "") for w in wiersze))

        # Wznowienie potoku przeprowadza WYBRANA -> CV_W_TOKU -> CV_GOTOWE
        p, _, _ = ab.zbuduj(katalog=self.wyniki)
        p.kon.dane["sciezki"]["dane"] = str(self.dane)
        p.stan = self.stan
        with (
            ab.blokada_biegu(self.kon),
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            koniec = p.przetworz(624, 171)
        self.assertEqual(koniec, st.CV_GOTOWE, self.stan.aplikacja(624, 171))
        stany_przejsc = [
            (w["z_stanu"], w["do_stanu"])
            for w in self.stan.decyzje_oferty(624, 171)
            if w["akcja"] == "przejscie"
        ]
        self.assertIn((st.DECYZJA, st.WYBRANA), stany_przejsc)
        self.assertIn((st.WYBRANA, st.CV_W_TOKU), stany_przejsc)

        # Panel pokazuje agent:klaudiusz i uzasadnienie na stronie oferty i w dzienniku
        kod_of, html_of, _ = self.html_req("GET", "oferta/624/171")
        self.assertEqual(kod_of, 200)
        self.assertIn("agent:klaudiusz", html_of)
        self.assertIn(uzas, html_of)

        kod_dz, html_dz, _ = self.html_req("GET", "dziennik/archiwum")
        self.assertEqual(kod_dz, 200)
        self.assertIn("agent:klaudiusz", html_dz)
        self.assertIn(uzas, html_dz)

    def test_nowe_brzmienie_spornej_linii_zastepuje_tylko_te_linie(self):
        kat, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt", "decyzje", "baza"])
        wpisy_przed = bc.wpisy(self.dane)
        inny_fakt = next(w["tresc"] for w in wpisy_przed if "Zarządzanie" in w["tresc"])
        zakaz_przed = next(w["tresc"] for w in wpisy_przed if "nie programuję" in w["tresc"])

        nowa_tresc = "**Narzędzia AI** — wdrażałem Claude i n8n w zespole produktowym (bez pisania kodu w Pythonie)"
        uzas = "Uściślenie na podstawie rozmowy: Claude i n8n zostają, Python usunięty."
        with mock.patch.object(potok_w_tle, "uruchom"):
            kod, odp = self.api(
                "POST",
                "oferta/624/171/rozstrzygnij",
                token=tok,
                cialo={
                    "odpowiedzi": {
                        r["id"]: {
                            "dzialanie": "nowe_brzmienie",
                            "wlasne_brzmienie": nowa_tresc,
                            "cel": "a",
                        }
                    },
                    "uzasadnienie": uzas,
                },
            )
        self.assertEqual(kod, 200, odp)
        self.assertEqual(self.stan.stan_wiersza(624, 171), st.WYBRANA)

        # Wznowienie potoku stosuje nowe_brzmienie przez baza_zapis.zastap
        p, _, _ = ab.zbuduj(katalog=self.wyniki)
        p.kon.dane["sciezki"]["dane"] = str(self.dane)
        p.stan = self.stan
        with (
            ab.blokada_biegu(self.kon),
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            wynik = p.przetworz(624, 171)
        self.assertEqual(wynik, st.CV_GOTOWE, self.stan.aplikacja(624, 171))

        wpisy_po = bc.wpisy(self.dane)
        tresci_po = [w["tresc"] for w in wpisy_po]
        self.assertEqual(len(wpisy_po), len(wpisy_przed))
        self.assertIn(nowa_tresc, tresci_po)
        self.assertIn(inny_fakt, tresci_po)
        self.assertIn(zakaz_przed, tresci_po)
        dziennik_b = bd.czytaj(self.dane, kto="agent:klaudiusz")
        self.assertEqual(len(dziennik_b), 1)
        self.assertEqual(dziennik_b[0]["akcja"], "zastap")
        self.assertEqual(dziennik_b[0]["uzasadnienie"], uzas)

    def test_konflikty_409_cv_w_toku_i_nieaktualny_skrot_bazy(self):
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt", "decyzje", "baza"])
        oferta = {"tab": 625, "id": 99, "firma": "Gamma", "tytul": "PM", "url": "https://g.test/99"}
        self.stan.przejdz(625, 99, st.WYBRANA, "automat", "start", oferta)
        self.stan.przejdz(625, 99, st.CV_W_TOKU, "automat", "piszę", oferta)

        kod, _ = self.api(
            "POST",
            "oferta/625/99/odrzuc",
            token=tok,
            cialo={"powod": "nie ta branża", "uzasadnienie": "Test konfliktu."},
        )
        self.assertEqual(kod, 409)

        kod_b, _ = self.api(
            "POST",
            "baza/zastap",
            token=tok,
            cialo={"skrot": "nieaktualny00", "tresc": "**X** — Y", "uzasadnienie": "Test 409."},
        )
        self.assertEqual(kod_b, 409)

        kod_u, _ = self.api(
            "POST",
            "baza/usun",
            token=tok,
            cialo={"skrot": "nieaktualny00", "uzasadnienie": "Test 409."},
        )
        self.assertEqual(kod_u, 409)

    def test_zostaw_wlascicielowi_usuwa_z_czeka_tego_agenta_a_pytanie_zostaje_w_panelu(self):
        _, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        _, tok_a = agent_tokeny.utworz(self.stan, "agent-a", ["odczyt", "decyzje"])
        _, tok_b = agent_tokeny.utworz(self.stan, "agent-b", ["odczyt", "decyzje"])

        kod, _ = self.api(
            "POST",
            "oferta/624/171/zostaw-wlascicielowi",
            token=tok_a,
            cialo={"rozstrzygniecie_id": r["id"], "uzasadnienie": "Brak pewności, wolę decyzję człowieka."},
        )
        self.assertEqual(kod, 200)

        _, czeka_a = self.api("GET", "czeka", token=tok_a)
        self.assertFalse(any(p.get("rozstrzygniecie_id") == r["id"] for p in czeka_a["pozycje"]))

        _, czeka_b = self.api("GET", "czeka", token=tok_b)
        self.assertTrue(any(p.get("rozstrzygniecie_id") == r["id"] for p in czeka_b["pozycje"]))

        kod_of, html_of, _ = self.html_req("GET", "oferta/624/171")
        self.assertEqual(kod_of, 200)
        self.assertIn("Do rozstrzygnięcia", html_of)
        self.assertIn("Python: fakt kontra zakaz", html_of)

    def test_decyzje_napisz_odrzuc_wznow_kanal_i_pytania_nieblokujace(self):
        _, tok = agent_tokeny.utworz(self.stan, "klaudiusz", ["odczyt", "decyzje", "baza"])
        dzis_d = datetime.date.today()
        oferty = [
            pomoc.oferta(id=101, firma="FirmaA", tytul="Lead A", posted=dzis_d.isoformat(), pobrano=f"{dzis_d.isoformat()}T08:00:00Z"),
            pomoc.oferta(id=102, firma="FirmaB", tytul="Lead B", posted=dzis_d.isoformat(), pobrano=f"{dzis_d.isoformat()}T08:00:00Z"),
        ]
        self.stan.zapisz_bieg(wybor.wybierz(oferty, [], [], self.kon, None, dzis_d, 0))

        # napisz CV
        with mock.patch.object(potok_w_tle, "uruchom") as m_start:
            kod, d = self.api("POST", "oferta/625/101/napisz", token=tok, cialo={"uzasadnienie": "Wysokie dopasowanie."})
        self.assertEqual(kod, 200, d)
        self.assertEqual(self.stan.stan_wiersza(625, 101), st.WYBRANA)
        m_start.assert_called_once()

        # odrzuć z powodem
        kod, d = self.api(
            "POST",
            "oferta/625/102/odrzuc",
            token=tok,
            cialo={"powod": "nie ta branża", "uzasadnienie": "Branża spoza profilu kandydata."},
        )
        self.assertEqual(kod, 200, d)
        self.assertEqual(self.stan.stan_wiersza(625, 102), st.ODRZUCONA)
        self.assertEqual(self.magazyn.zapisy[-1][3], "agent:klaudiusz")

        # wznów z ZATRZYMANA
        self.stan.przejdz(625, 101, st.CV_W_TOKU, "automat", "start")
        self.stan.przejdz(625, 101, st.ZATRZYMANA, "automat", "przekroczony czas")
        with mock.patch.object(potok_w_tle, "uruchom"):
            kod, d = self.api("POST", "oferta/625/101/wznow", token=tok, cialo={"uzasadnienie": "Chwilowy błąd sieci."})
        self.assertEqual(kod, 200, d)
        self.assertEqual(self.stan.stan_wiersza(625, 101), st.WYBRANA)

        # kanał: pisz_z_linkiem
        self.stan.przejdz(625, 101, st.CV_W_TOKU, "automat", "start")
        self.stan.przejdz(625, 101, st.ZATRZYMANA, "automat", "kanał: brak formularza")
        with mock.patch.object(potok_w_tle, "uruchom"):
            kod, d = self.api(
                "POST",
                "oferta/625/101/kanal",
                token=tok,
                cialo={
                    "akcja": "pisz_z_linkiem",
                    "kanal_url": "https://jobs.ashbyhq.com/firma-a/101",
                    "uzasadnienie": "Znalazłem oficjalny link formularza.",
                },
            )
        self.assertEqual(kod, 200, d)
        self.assertEqual(self.stan.stan_wiersza(625, 101), st.WYBRANA)

        # nieblokujące pytania z oceny (rozstrzygnij-pytania)
        kat = teczka.zaloz(self.wyniki, {"tab": 625, "id": 101, "firma": "FirmaA", "tytul": "Lead A"}, "2026-12-06T11:00:00+00:00", dzis_d)
        luka = op.utworz_luke(1, "Czy masz doświadczenie z Looker Studio?", "Wymaganie z oferty")
        roz.zapisz(kat, [luka])
        kod, d = self.api(
            "POST",
            "oferta/625/101/rozstrzygnij-pytania",
            token=tok,
            cialo={
                "odpowiedzi": {luka["id"]: {"dzialanie": "tak", "wlasne_brzmienie": "Tworzyłem raporty w Looker Studio."}},
                "uzasadnienie": "Potwierdzone przez właściciela.",
            },
        )
        self.assertEqual(kod, 200, d)
        self.assertEqual(roz.otwarte(kat, wstrzymuje=False), [])
        self.assertEqual(roz.wczytaj(kat)[0]["kto"], "agent:klaudiusz")
        self.assertTrue(any("Looker Studio" in w["tresc"] for w in bc.wpisy(self.dane)))


class TestTrybTylkoProponuje(BazaTestuHTTP):
    tryb_agenta = "tylko_proponuje"

    def test_domyslny_tryb_nie_zmienia_stanu_ani_bazy_a_panel_pokazuje_podpowiedz(self):
        self.assertEqual(api_agenta.tryb_agenta(self.kon), "tylko_proponuje")
        kat, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        _, tok = agent_tokeny.utworz(self.stan, "doradca", ["odczyt", "decyzje", "baza"])
        uzas = "Na podstawie projektów z 2026 roku wpis A jest aktualny."

        kod, odp = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij",
            token=tok,
            cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_a"}}, "uzasadnienie": uzas},
        )
        self.assertIn(kod, (200, 202))
        self.assertFalse(odp["zastosowano"])
        self.assertEqual(odp["tryb"], "tylko_proponuje")
        # Stan oferty i rozstrzygnięcie bez zmian
        self.assertEqual(self.stan.stan_wiersza(624, 171), st.DECYZJA)
        self.assertEqual(roz.wczytaj(kat)[0]["odpowiedz"], "")

        # Baza też bez zmian w trybie tylko_proponuje
        baza_przed = (self.dane / "cv-bazowe.md").read_text(encoding="utf-8")
        kod_b, odp_b = self.api(
            "POST",
            "baza/dodaj",
            token=tok,
            cialo={
                "plik": "00-rdzen/doswiadczenie.md",
                "tresc": "**Nowy fakt** — tylko propozycja",
                "uzasadnienie": "Z notatek z sesji.",
            },
        )
        self.assertIn(kod_b, (200, 202))
        self.assertFalse(odp_b["zastosowano"])
        self.assertEqual((self.dane / "cv-bazowe.md").read_text(encoding="utf-8"), baza_przed)

        # Panel pokazuje podpowiedź przy pytaniu z uzasadnieniem i przyciskiem zastosowania
        kod_of, html_of, _ = self.html_req("GET", "oferta/624/171")
        self.assertEqual(kod_of, 200)
        self.assertIn("agent:doradca", html_of)
        self.assertIn(uzas, html_of)
        self.assertIn("zastosuj_propozycje_agenta", html_of)

        # Jedno kliknięcie w panelu stosuje propozycję
        prop_id = odp["propozycja"]["id"]
        with mock.patch.object(potok_w_tle, "uruchom") as m_start:
            kod_kl, _, _ = self.html_req(
                "POST",
                "klik",
                {
                    "znacznik": [strona.znacznik(pu.TOKEN)],
                    "akcja": ["zastosuj_propozycje_agenta"],
                    "tab": ["624"],
                    "wiersz": ["171"],
                    "propozycja_id": [str(prop_id)],
                },
            )
        self.assertEqual(kod_kl, 303)
        self.assertEqual(self.stan.stan_wiersza(624, 171), st.WYBRANA)
        self.assertEqual(roz.wczytaj(kat)[0]["kto"], "agent:doradca")
        m_start.assert_called_once()

        # Podpowiedź bazy widać na /baza i da się ją zastosować jednym kliknięciem
        kod_b_html, html_b, _ = self.html_req("GET", "baza")
        self.assertEqual(kod_b_html, 200)
        self.assertIn("agent:doradca", html_b)
        self.assertIn("Nowy fakt", html_b)
        kod_b_kl, _, _ = self.html_req(
            "POST",
            "klik",
            {
                "znacznik": [strona.znacznik(pu.TOKEN)],
                "akcja": ["zastosuj_propozycje_agenta"],
                "tab": ["0"],
                "wiersz": ["0"],
                "powrot": ["baza"],
                "propozycja_id": [str(odp_b["propozycja"]["id"])],
            },
        )
        self.assertEqual(kod_b_kl, 303)
        self.assertIn("Nowy fakt", (self.dane / "cv-bazowe.md").read_text(encoding="utf-8"))

        # Zmiana ustawienia w panelu na decyduje_sam działa natychmiast bez restartu
        _, html_u, _ = self.html_req("GET", "ustawienia/samodzielnosc")
        pola_u = pu.pola_formularza(html_u, "ustawienia/samodzielnosc")
        pola_u["agent.tryb"] = ["decyduje_sam"]
        kod_u, _, _ = self.html_req("POST", "ustawienia/samodzielnosc", pola_u)
        self.assertEqual(kod_u, 303)
        self.assertEqual(api_agenta.tryb_agenta(self.kon), "decyduje_sam")
        kod_b2, odp_b2 = self.api(
            "POST",
            "baza/dodaj",
            token=tok,
            cialo={
                "plik": "00-rdzen/doswiadczenie.md",
                "tresc": "**Drugi fakt** — od razu zapisany",
                "uzasadnienie": "Po przełączeniu na decyduje_sam.",
            },
        )
        self.assertEqual(kod_b2, 200, odp_b2)
        self.assertTrue(odp_b2["zastosowano"])
        self.assertIn("Drugi fakt", (self.dane / "cv-bazowe.md").read_text(encoding="utf-8"))

    def test_propozycje_zastepowanie_zamykanie_i_oznaczenie_w_czeka(self):
        kat, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        _, tok_a = agent_tokeny.utworz(self.stan, "doradca-a", ["odczyt", "decyzje"])
        _, tok_b = agent_tokeny.utworz(self.stan, "doradca-b", ["odczyt", "decyzje"])

        # Przed propozycją czeka pokazuje propozycja_czeka=False
        _, cz0 = self.api("GET", "czeka", token=tok_a)
        poz0 = next(p for p in cz0["pozycje"] if p.get("rozstrzygniecie_id") == r["id"])
        self.assertFalse(poz0["propozycja_czeka"])

        # Pierwsza propozycja agenta A
        kod1, odp1 = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij",
            token=tok_a,
            cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_a"}}, "uzasadnienie": "Pierwsza analiza A."},
        )
        self.assertEqual(kod1, 202, odp1)
        prop1_id = odp1["propozycja"]["id"]

        # czeka oznacza dla agenta A, że propozycja już czeka, a dla agenta B nie
        _, cz_a = self.api("GET", "czeka", token=tok_a)
        poz_a = next(p for p in cz_a["pozycje"] if p.get("rozstrzygniecie_id") == r["id"])
        self.assertTrue(poz_a["propozycja_czeka"])
        self.assertEqual(poz_a["propozycja_id"], prop1_id)

        _, cz_b = self.api("GET", "czeka", token=tok_b)
        poz_b = next(p for p in cz_b["pozycje"] if p.get("rozstrzygniecie_id") == r["id"])
        self.assertFalse(poz_b["propozycja_czeka"])

        # Druga propozycja tego samego agenta A zastępuje pierwszą (zostaje 1 oczekująca dla A)
        kod2, odp2 = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij",
            token=tok_a,
            cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_b"}}, "uzasadnienie": "Poprawiona analiza A."},
        )
        self.assertEqual(kod2, 202, odp2)
        prop2_id = odp2["propozycja"]["id"]
        self.assertNotEqual(prop1_id, prop2_id)
        oczek_a = [p for p in agent_propozycje.oczekujace(self.stan, tab=624, wiersz=171) if p["agent"] == "doradca-a"]
        self.assertEqual(len(oczek_a), 1)
        self.assertEqual(oczek_a[0]["id"], prop2_id)
        self.assertEqual(agent_propozycje.pobierz(self.stan, prop1_id)["stan"], "zastapiona")

        # Drugi agent B składa własną propozycję (teraz czekają 2: po jednej na agenta)
        kod_b, odp_b = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij",
            token=tok_b,
            cialo={"odpowiedzi": {r["id"]: {"dzialanie": "prawdziwy_a"}}, "uzasadnienie": "Analiza B."},
        )
        self.assertEqual(kod_b, 202, odp_b)
        prop_b_id = odp_b["propozycja"]["id"]
        self.assertEqual(len(agent_propozycje.oczekujace(self.stan, tab=624, wiersz=171)), 2)

        # Zastosowanie propozycji A zamyka również oczekującą propozycję B — strona oferty nie ma już przycisków
        with mock.patch.object(potok_w_tle, "uruchom"):
            kod_kl, _, _ = self.html_req(
                "POST",
                "klik",
                {
                    "znacznik": [strona.znacznik(pu.TOKEN)],
                    "akcja": ["zastosuj_propozycje_agenta"],
                    "tab": ["624"],
                    "wiersz": ["171"],
                    "propozycja_id": [str(prop2_id)],
                },
            )
        self.assertEqual(kod_kl, 303)
        self.assertEqual(agent_propozycje.pobierz(self.stan, prop2_id)["stan"], "zastosowana")
        self.assertEqual(agent_propozycje.pobierz(self.stan, prop_b_id)["stan"], "nieaktualna")
        self.assertEqual(agent_propozycje.oczekujace(self.stan, tab=624, wiersz=171), [])
        kod_of, html_of, _ = self.html_req("GET", "oferta/624/171")
        self.assertEqual(kod_of, 200)
        self.assertNotIn("zastosuj_propozycje_agenta", html_of)

        # Rozstrzygnięcie pytania bezpośrednio w panelu również zamyka propozycje agenta (także nieblokujące)
        luka = op.utworz_luke(1, "Czy znasz Airflow?", "Wymaganie z oferty")
        roz.zapisz(kat, [*roz.wczytaj(kat), luka])
        kod_l, odp_l = self.api(
            "POST",
            "oferta/624/171/rozstrzygnij-pytania",
            token=tok_a,
            cialo={
                "odpowiedzi": {luka["id"]: {"dzialanie": "tak", "wlasne_brzmienie": "Używałem Airflow."}},
                "uzasadnienie": "Z notatek.",
            },
        )
        self.assertEqual(kod_l, 202, odp_l)
        self.assertEqual(len(agent_propozycje.oczekujace(self.stan, tab=624, wiersz=171)), 1)
        kod_pan, _, _ = self.html_req(
            "POST",
            "klik",
            {
                "znacznik": [strona.znacznik(pu.TOKEN)],
                "akcja": ["rozstrzygnij_pytania"],
                "tab": ["624"],
                "wiersz": ["171"],
                f"odp_{luka['id']}": ["pomin"],
            },
        )
        self.assertEqual(kod_pan, 303)
        self.assertEqual(agent_propozycje.oczekujace(self.stan, tab=624, wiersz=171), [])

    def test_propozycje_bazy_na_ekranie_baza_odswiezaja_sie_z_x_fragment(self):
        _, tok = agent_tokeny.utworz(self.stan, "doradca-baza", ["odczyt", "baza"])
        zn = strona.znacznik(pu.TOKEN)
        nag_baza = {"X-Fragment": "1", "X-Adres": "baza"}

        kod1, odp1 = self.api(
            "POST",
            "baza/dodaj",
            token=tok,
            cialo={
                "plik": "00-rdzen/doswiadczenie.md",
                "tresc": "**Fakt zastosowany** — potwierdzony w sesji",
                "uzasadnienie": "Z notatek.",
            },
        )
        self.assertEqual(kod1, 202, odp1)
        kod2, odp2 = self.api(
            "POST",
            "baza/dodaj",
            token=tok,
            cialo={
                "plik": "00-rdzen/doswiadczenie.md",
                "tresc": "**Fakt odrzucony** — nie dodawać",
                "uzasadnienie": "Z notatek.",
            },
        )
        self.assertEqual(kod2, 202, odp2)

        # Zastosowanie pierwszej propozycji przez X-Fragment: 1 na /baza odświeża cv-nav i cv-main
        kod_z, frag_z, _ = self.html_req(
            "POST",
            "klik",
            {
                "znacznik": [zn],
                "akcja": ["zastosuj_propozycje_agenta"],
                "tab": ["0"],
                "wiersz": ["0"],
                "powrot": ["baza"],
                "propozycja_id": [str(odp1["propozycja"]["id"])],
            },
            naglowki=nag_baza,
        )
        self.assertEqual(kod_z, 200)
        self.assertNotIn("<!doctype html", frag_z.lower())
        self.assertIn('data-podmien="cv-nav"', frag_z)
        self.assertIn('data-podmien="cv-main"', frag_z)
        self.assertIn("cv-baza-propozycje-agenta", frag_z)
        self.assertNotIn("Fakt zastosowany", frag_z.split("cv-baza-propozycje-agenta", 1)[1].split("</section>", 1)[0])
        self.assertIn("Fakt odrzucony", frag_z)
        self.assertIn("1 czeka", frag_z)
        self.assertIn("Fakt zastosowany", (self.dane / "cv-bazowe.md").read_text(encoding="utf-8"))

        # Odrzucenie drugiej propozycji przez X-Fragment: 1 usuwa całą kartę propozycji z #cv-main
        kod_o, frag_o, _ = self.html_req(
            "POST",
            "klik",
            {
                "znacznik": [zn],
                "akcja": ["odrzuc_propozycje_agenta"],
                "tab": ["0"],
                "wiersz": ["0"],
                "powrot": ["baza"],
                "propozycja_id": [str(odp2["propozycja"]["id"])],
            },
            naglowki=nag_baza,
        )
        self.assertEqual(kod_o, 200)
        self.assertNotIn("<!doctype html", frag_o.lower())
        self.assertIn('data-podmien="cv-nav"', frag_o)
        self.assertIn('data-podmien="cv-main"', frag_o)
        self.assertNotIn("cv-baza-propozycje-agenta", frag_o)
        self.assertNotIn("Fakt odrzucony", (self.dane / "cv-bazowe.md").read_text(encoding="utf-8"))


class TestStrumienZdarzenSSE(BazaTestuHTTP):
    def _otworz_sse(self, token: str, last_event_id: int | None = None, *, timeout: float = 5):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        nag = {"Authorization": f"Bearer {token}"}
        if last_event_id is not None:
            nag["Last-Event-ID"] = str(last_event_id)
        c.request("GET", f"{BAZA_URL}/api/agent/zdarzenia", headers=nag)
        r = c.getresponse()
        return c, r

    @staticmethod
    def _czytaj_zdarzenie(resp, kolejka: queue.Queue):
        ev_id, ev_typ, ev_dane = "", "", []
        try:
            while True:
                linia = resp.readline()
                if not linia:
                    break
                tekst = linia.decode("utf-8", "replace").rstrip("\r\n")
                if tekst == "":
                    if ev_dane:
                        kolejka.put({"id": ev_id, "event": ev_typ, "data": json.loads("\n".join(ev_dane))})
                        ev_id, ev_typ, ev_dane = "", "", []
                elif tekst.startswith("id:"):
                    ev_id = tekst[3:].strip()
                elif tekst.startswith("event:"):
                    ev_typ = tekst[6:].strip()
                elif tekst.startswith("data:"):
                    ev_dane.append(tekst[5:].strip())
        except (OSError, ValueError):
            return

    def test_zdarzenie_w_otwartym_strumieniu_w_2s_last_event_id_i_nie_blokuje_panelu(self):
        _, tok = agent_tokeny.utworz(self.stan, "sluchacz", ["odczyt"])
        c, resp = self._otworz_sse(tok)
        self.addCleanup(c.close)
        self.assertEqual(resp.status, 200)
        self.assertIn("text/event-stream", resp.getheader("Content-Type", ""))

        q: queue.Queue = queue.Queue()
        watek = threading.Thread(target=self._czytaj_zdarzenie, args=(resp, q), daemon=True)
        watek.start()

        # Otwarte połączenie SSE nie blokuje panelu ani innych żądań API
        kod_panel, _, _ = self.html_req("GET", "ustawienia/samodzielnosc")
        self.assertEqual(kod_panel, 200)
        kod_api, _ = self.api("GET", "czeka", token=tok)
        self.assertEqual(kod_api, 200)

        # Zatrzymanie oferty na sprzeczności bazy daje zdarzenie w ciągu 2 s
        t0 = time.monotonic()
        _, r = _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)
        ev = q.get(timeout=2.0)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(ev["data"]["tab"], 624)
        self.assertEqual(ev["data"]["wiersz"], 171)
        self.assertIn(r["id"], ev["data"]["rozstrzygniecia_ids"])
        pierwsze_id = int(ev["id"])

        # Zamknij połączenie, wyemituj kolejne zdarzenie i połącz się z Last-Event-ID
        c.close()
        self.stan.przejdz(624, 171, st.WYBRANA, "agent:sluchacz", "ok")
        self.stan.przejdz(624, 171, st.CV_W_TOKU, "automat", "start")
        self.stan.przejdz(624, 171, st.CV_GOTOWE, "automat", "teczka: gotowe")

        c2, resp2 = self._otworz_sse(tok, last_event_id=pierwsze_id)
        self.addCleanup(c2.close)
        q2: queue.Queue = queue.Queue()
        threading.Thread(target=self._czytaj_zdarzenie, args=(resp2, q2), daemon=True).start()
        ev2 = q2.get(timeout=2.0)
        self.assertGreater(int(ev2["id"]), pierwsze_id)
        self.assertEqual(ev2["data"]["rodzaj"], "cv_gotowe")
        self.assertEqual(ev2["data"]["tab"], 624)
        self.assertEqual(ev2["data"]["wiersz"], 171)

    def test_zapis_progu_w_panelu_uruchamia_alarm_w_sse_i_czeka(self):
        _, tok = agent_tokeny.utworz(self.stan, "straznik", ["odczyt"])
        self.stan.przejdz(624, 171, st.WYBRANA, "panel")
        self.stan.przejdz(624, 171, st.ZWIAD, "automat")
        plik = Path(self.kon["sciezki.stan_db"]).with_name("potok.lock")
        zamek = blokada.zajmij(plik)
        self.addCleanup(zamek.close)
        start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=15)
        straznik_krokow.rozpocznij(self.stan, 624, 171, "research", start.isoformat())
        self.assertFalse(any(p["rodzaj"] == "oferta_utknela" for p in self.api("GET", "czeka", tok)[1]["pozycje"]))
        c, resp = self._otworz_sse(tok, last_event_id=0, timeout=8)
        self.addCleanup(c.close)
        self.addCleanup(resp.close)

        adres = "ustawienia/samodzielnosc"
        kod, html, _ = self.html_req("GET", adres)
        self.assertEqual(kod, 200)
        pola = pu.pola_formularza(html, adres)
        self.assertEqual(pola["potok.alarm_kroku_min"], ["30"])
        pola["potok.alarm_kroku_min"] = ["10"]
        self.assertEqual(self.html_req("POST", adres, pola)[0], 303)
        _, rodzaj, dane = next(z for z in mcp_agenta_format.parsuj_strumien_sse(iter(resp.readline, b""))
                                if z[1] == "oferta_utknela")
        self.assertEqual(rodzaj, "oferta_utknela")
        self.assertEqual(dane["przyczyna"], "za długo")
        self.assertEqual(dane["od_kiedy"], start.isoformat())
        kanal = mcp_agenta_format.formatuj_zdarzenie_sse(dane)
        self.assertIn("research", kanal["content"])
        self.assertIn("wznow", kanal["meta"]["narzedzie"])

        kod, czeka = self.api("GET", "czeka", tok)
        self.assertEqual(kod, 200)
        incydent = next(p for p in czeka["pozycje"] if p["rodzaj"] == "oferta_utknela")
        self.assertEqual((incydent["oferta"], incydent["krok"]), ("624/171", "research"))
        kod, html, _ = self.html_req("GET", "dziennik")
        self.assertEqual(kod, 200)
        self.assertIn("Oferta utknęła", html)
        self.assertIn('href="oferta/624/171"', html)

    def test_wylaczenie_tokena_zamyka_otwarty_strumien_i_nie_dostarcza_zdarzen(self):
        rec, tok = agent_tokeny.utworz(self.stan, "odcinany", ["odczyt"])
        c, resp = self._otworz_sse(tok)
        self.addCleanup(c.close)
        self.assertEqual(resp.status, 200)

        q: queue.Queue = queue.Queue()
        zamknieto = threading.Event()

        def _czytaj():
            self._czytaj_zdarzenie(resp, q)
            zamknieto.set()

        watek = threading.Thread(target=_czytaj, daemon=True)
        watek.start()

        # Poczekaj chwilę na wejście pętli SSE w stan oczekiwania, potem wyłącz token i wyemituj zdarzenie
        time.sleep(0.1)
        self.assertTrue(agent_tokeny.wylacz(self.stan, rec["id"]))
        _utworz_teczke_z_sprzecznoscia(self.wyniki, self.dane, self.stan)

        self.assertTrue(zamknieto.wait(timeout=2.0), "Otwarty strumień SSE nie zamknął się po wyłączeniu tokena")
        self.assertTrue(q.empty(), f"Wyłączony token dostał zdarzenia: {list(q.queue)}")
        self.assertEqual(self.api("GET", "czeka", token=tok)[0], 403)

    def test_emituj_bieg_wysyla_oferte_do_wyboru_tylko_raz_i_przycina_tabele(self):
        dzis_d = datetime.date.today()
        o1 = pomoc.oferta(id=55, tytul="Lead 1", firma="Alfa", posted=dzis_d.isoformat(), pobrano=f"{dzis_d.isoformat()}T08:00:00Z")
        o2 = pomoc.oferta(id=56, tytul="Lead 2", firma="Beta", posted=dzis_d.isoformat(), pobrano=f"{dzis_d.isoformat()}T08:00:00Z")

        w1 = wybor.wybierz([o1], [], [], self.kon, None, dzis_d, 0)
        self.stan.zapisz_bieg(w1)
        self.stan.zapisz_bieg(w1)
        self.stan.zapisz_bieg(w1)

        zd1 = [z for z in agent_zdarzenia.od_id(self.stan, 0) if z["rodzaj"] == "oferta_do_wyboru"]
        self.assertEqual(len(zd1), 1)
        self.assertEqual(zd1[0]["wiersz"], 55)

        # Nowa oferta w kolejnym biegu generuje jedno nowe zdarzenie, bez powtarzania 55
        w2 = wybor.wybierz([o1, o2], [], [], self.kon, None, dzis_d, 0)
        self.stan.zapisz_bieg(w2)
        zd2 = [z for z in agent_zdarzenia.od_id(self.stan, 0) if z["rodzaj"] == "oferta_do_wyboru"]
        self.assertEqual([z["wiersz"] for z in zd2], [55, 56])

        # Tabela agent_zdarzenia jest przycinana do MAKS_ZDARZEN przy zachowaniu rosnących id
        with mock.patch.object(agent_zdarzenia, "MAKS_ZDARZEN", 5):
            ids = [agent_zdarzenia.dopisz(self.stan, "cv_gotowe", 625, i, {"oferta": f"625/{i}"}) for i in range(1, 10)]
        self.assertEqual(ids, sorted(ids))
        pozostale = agent_zdarzenia.od_id(self.stan, 0)
        self.assertEqual(len(pozostale), 5)
        self.assertEqual([z["id"] for z in pozostale], ids[-5:])
        # Po przycięciu oferta 55 nadal nie jest zgłaszana drugi raz
        self.stan.zapisz_bieg(w2)
        self.assertEqual([z for z in agent_zdarzenia.od_id(self.stan, ids[-1]) if z["rodzaj"] == "oferta_do_wyboru"], [])

    def test_strumien_sse_nie_otwiera_pelnego_stanu_w_petli(self):
        _, tok = agent_tokeny.utworz(self.stan, "lekki", ["odczyt"])
        oryg_init = st.Stan.__init__
        wywolania = []

        def _licz(inst, *a, **kw):
            wywolania.append((a, kw))
            return oryg_init(inst, *a, **kw)

        with mock.patch.object(st.Stan, "__init__", _licz):
            c, resp = self._otworz_sse(tok)
            self.addCleanup(c.close)
            self.assertEqual(resp.status, 200)
            # Czekamy > 3 cykle odpytywania (3 * 0.25s)
            time.sleep(0.85)
            c.close()

        # Tylko pojedyncze sprawdzenie tokena przy połączeniu (bez ponownego otwierania Stan w pętli co 0,25 s)
        self.assertLessEqual(len(wywolania), 1, f"Stan otwierany wielokrotnie w strumieniu SSE: {len(wywolania)}")


@pytest.fixture
def blad_kroku(monkeypatch):
    def bez_sieci(*args, **kwargs):
        pytest.fail("Test prezentacji błędu otwiera gniazdo sieciowe")

    monkeypatch.setattr("socket.socket", bez_sieci)
    baza = BazaTestuAPI()
    try:
        baza.setUp()
        baza.stan.przejdz(624, 171, st.WYBRANA, "panel")
        baza.stan.przejdz(624, 171, st.ZWIAD, "automat")
        p = potok.Potok(baza.kon, baza.magazyn, baza.stan, None, None)
        k = SimpleNamespace(oferta={"tab": 624, "id": 171})

        def krok(_):
            raise RuntimeError("Bearer testowy-sekret")

        with ab.blokada_biegu(baza.kon), pytest.raises(RuntimeError, match="testowy-sekret"):
            p._krok(k, "bieg", "research", krok)
        baza.stan.przejdz(624, 171, st.ZATRZYMANA, "automat")
        yield baza
    finally:
        baza.doCleanups()


@pytest.mark.parametrize("widok", ["czeka", "mcp", "panel"])
def test_blad_kroku_w_czeka_panelu_i_kanale_mcp(blad_kroku, widok):
    baza = blad_kroku
    if widok == "panel":
        w = Widok(baza.kon, baza.stan, strona.znacznik(baza.kon["strona.token"]))
        wynik = serwer_trasy.strona(w, ["dziennik"], {})
        assert wynik is not None
        assert "Błąd kroku" in wynik
        assert "RuntimeError" in wynik
    else:
        _, tok = agent_tokeny.utworz(baza.stan, "straznik", ["odczyt"])
        kod, czeka = baza.api("GET", "czeka", tok)
        assert kod == 200
        incydent = next(p for p in czeka["pozycje"] if p["rodzaj"] == "krok_blad")
        if widok == "czeka":
            assert incydent["przyczyna"] == incydent["powod"] == "RuntimeError"
            wynik = czeka
        else:
            wynik = mcp_agenta_format.formatuj_pozycje_czeka(incydent)
            assert "research" in wynik["content"]
            assert "RuntimeError" in wynik["content"]
            assert "wznow" in wynik["meta"]["narzedzie"]
    assert "testowy-sekret" not in str(wynik)


if __name__ == "__main__":
    unittest.main()
