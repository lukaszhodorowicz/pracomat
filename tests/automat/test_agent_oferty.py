"""Rozmowa o ofercie przez panel HTTP, ustawienia, zapis historii i Dziennik."""

import http.client
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import pomoc
import pomoc_oferty
import pomoc_panel
import pomoc_ustawienia as pu
import test_strona_ustawienia as tsu
from pomoc_serwer import AtrapaMagazynu
from test_panel_oferty_dzis import warszawa

from automat import agent_oferty as ao
from automat import baza_rozmowa_akcje as bra
from automat import serwer_strony as sv
from automat import stan as st
from automat import brama, obca_tresc
from automat import ustawienia_schemat as us
from automat import strona
from automat.baza_akcje import Odmowa
from automat.ustawienia_klucze_modele import PYTANIA_AGENTA

TAB, WIERSZ = 624, 77
DOMYSLNE = "Streść użytkownikowi, czym jest ta oferta."
ODP_ZLA = 'Pierwszy akapit.\n\n<script>alert("agent")</script> drugi akapit'


class BladModelu(RuntimeError):
    """Jak `vps/model.BladModelu`."""


class AtrapaBramy:
    """Brama modelu: zwraca `tekst` albo rzuca `BladModelu`; zapisuje każde wywołanie."""

    BladModelu = BladModelu

    def __init__(self, tekst="Odpowiedź atrapy.", uzycie=None):
        self.tekst, self.wywolania = tekst, []
        self.uzycie = uzycie or {"we": 1, "wy": 1, "usd": 0.0}

    def zapytaj(self, krok, system, tresc, model, timeout, prob=2, system_staly=""):
        self.wywolania.append(
            {
                "krok": krok,
                "system": system,
                "tresc": tresc if isinstance(tresc, str) else "\n\n".join(m["content"] for m in tresc),
                "model": model,
                "timeout": timeout,
            }
        )
        if isinstance(self.tekst, Exception):
            raise self.tekst
        return self.tekst, dict(self.uzycie)

    def etap(self, kon, etap):
        """Zamiennik `brama_etapu`: zapamiętuje etap, zwraca (brama, model, wysiłek)."""
        self.etap_pytany = etap
        return self, "model-atrapa", "medium"


class Swiat(unittest.TestCase):
    """Konfiguracja panelu z magazynem SQLite w katalogu tymczasowym, bez serwera."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, s, _ = pomoc_panel.swiat(self.kat)
        self.kon.katalog = self.kat
        s.zamknij()
        pomoc_oferty.zasiej(self.kon, self.kat, warszawa())

    def plik(self, tab=TAB, wiersz=WIERSZ) -> Path:
        return self.kat / "agent-oferty" / f"{tab}-{wiersz}.json"


class TestPolecenie(Swiat):
    def test_s1_bez_wpisu_domyslne_polecenie(self):
        self.assertEqual(ao.DOMYSLNY_PROMPT, DOMYSLNE)
        self.kon.dane.pop("agent_oferty", None)
        self.assertEqual(ao.propozycje(self.kon), list(PYTANIA_AGENTA))
        for pusty in ({}, {"prompt": ""}, {"prompt": "   \n"}):
            self.kon.dane["agent_oferty"] = pusty
            self.assertEqual(ao.propozycje(self.kon), list(PYTANIA_AGENTA), pusty)

    def test_s2_wlasne_polecenie_z_ustawien(self):
        self.kon.dane["agent_oferty"] = {"prompt": "  Wypisz trzy ryzyka tej oferty.  "}
        self.assertEqual(ao.propozycje(self.kon)[0], "Wypisz trzy ryzyka tej oferty.")


class TestZapytaj(Swiat):
    def test_s3_zapisuje_historie_i_wysyla_pytanie(self):
        self.kon.dane["agent_oferty"] = {"prompt": "Wypisz trzy ryzyka tej oferty."}
        atrapa = AtrapaBramy("Ryzyko pierwsze.")
        wynik = ao.zapytaj(self.kon, TAB, WIERSZ, {}, brama_etapu=atrapa.etap)
        self.assertEqual(atrapa.etap_pytany, "agent_oferty")
        self.assertEqual(len(atrapa.wywolania), 1)
        w = atrapa.wywolania[0]
        self.assertEqual(w["krok"], "agent_oferty")
        self.assertEqual(w["model"], "model-atrapa")
        self.assertEqual(w["system"], ao.ZASADY)
        self.assertIn("Wypisz trzy ryzyka tej oferty.", w["tresc"])
        for fragment in (
            "Specjalista ds. Automatyzacji AI",
            "Firma Gamma Centrum Usług Wspólnych",
            "Twój zakres obowiązków",
        ):
            self.assertIn(fragment, w["tresc"])
        zapis = json.loads(self.plik().read_text(encoding="utf-8"))
        self.assertEqual(zapis, [
            {"rola": "Ty", "tekst": "Wypisz trzy ryzyka tej oferty."},
            {"rola": "Agent", "tekst": "Ryzyko pierwsze."},
        ])
        self.assertEqual(ao.historia(self.kon, TAB, WIERSZ), zapis)
        self.assertEqual(wynik["odpowiedz"], "Ryzyko pierwsze.")

    def test_api_druga_tura_ma_role_staly_prefiks_i_punkty_pamieci(self):
        import model

        stan = st.Stan(self.kon["sciezki.stan_db"])
        self.addCleanup(stan.zamknij)
        odpowiedz = {
            "content": [{"type": "text", "text": "Poprzednia odpowiedź"}],
            "usage": {"cache_read_input_tokens": 1234},
        }
        with (
            mock.patch.dict(model.USTAWIENIA),
            mock.patch.dict(os.environ, {"TEST_KLUCZ": "atrapa"}),
            mock.patch.object(model.model_api, "_wyslij", return_value=odpowiedz) as wyslij,
        ):
            b = brama.Brama({"modele": {
                "dostawca": "api", "wysilek": "medium", "klucz": "env:TEST_KLUCZ", "pamiec_ttl": "1h",
            }}, model=model)
            for pytanie in ("Pierwsze pytanie", "Drugie pytanie", "Trzecie pytanie"):
                ao.zapytaj(self.kon, TAB, WIERSZ, {}, stan=stan, pytanie=pytanie,
                           brama_etapu=lambda *_: (b, "model-atrapa", "medium"))
        pierwsza, druga, trzecia = [w.args[1]["messages"] for w in wyslij.call_args_list]
        self.assertEqual([m["role"] for m in druga], ["user", "user", "assistant", "user"])
        bloki = [m["content"][0] for m in druga]
        punkt = {"type": "ephemeral"}
        self.assertEqual([b.get("cache_control") for b in bloki], [punkt, None, punkt, None])
        self.assertEqual(pierwsza[0], druga[0])
        self.assertTrue(obca_tresc.w_granicach(bloki[0]["text"], "Twój zakres obowiązków"))
        self.assertTrue(obca_tresc.w_granicach(bloki[1]["text"], "Pierwsze pytanie"))
        self.assertTrue(obca_tresc.w_granicach(bloki[2]["text"], "Poprzednia odpowiedź"))
        self.assertEqual(bloki[3]["text"], "Drugie pytanie")
        self.assertEqual(druga[2]["content"][0]["text"], trzecia[2]["content"][0]["text"])
        self.assertEqual(stan.kroki_oferty(0, 0)[1]["we_cache_odczyt"], 1234)

    def test_limit_wysyla_najnowsze_pelne_tury_i_zachowuje_calosc_w_panelu(self):
        historia = [
            {"rola": "Ty", "tekst": "Dawne pytanie"},
            {"rola": "Agent", "tekst": "Dawna odpowiedź"},
            {"rola": "Ty", "tekst": "Nowsze pytanie"},
            {"rola": "Agent", "tekst": "Nowsza odpowiedź"},
        ]
        self.plik().parent.mkdir()
        self.plik().write_text(json.dumps(historia), encoding="utf-8")
        przed = self.plik().read_bytes()
        atrapa = AtrapaBramy(BladModelu("limit czasu"))
        with mock.patch.object(ao, "LIMIT_HISTORII", 1400):
            with self.assertRaises(Odmowa):
                ao.zapytaj(self.kon, TAB, WIERSZ, {}, brama_etapu=atrapa.etap, pytanie="Obecne pytanie")
            self.assertEqual(self.plik().read_bytes(), przed)
            atrapa.tekst = "Nowa odpowiedź"
            ao.zapytaj(self.kon, TAB, WIERSZ, {}, brama_etapu=atrapa.etap, pytanie="Obecne pytanie")
        tresc = atrapa.wywolania[-1]["tresc"]
        self.assertIn("Nowsze pytanie", tresc)
        self.assertIn("Nowsza odpowiedź", tresc)
        self.assertNotIn("Dawne pytanie", tresc)
        self.assertNotIn("Dawna odpowiedź", tresc)
        self.assertEqual(ao.historia(self.kon, TAB, WIERSZ), historia + [
            {"rola": "Ty", "tekst": "Obecne pytanie"},
            {"rola": "Agent", "tekst": "Nowa odpowiedź"},
        ])
        self.assertIn("Dawna odpowiedź", ao.zawartosc(self.kon, {}, TAB, WIERSZ))

    def test_s3_brak_albo_zepsuty_plik_to_none(self):
        self.assertIsNone(ao.odpowiedz(self.kon, TAB, WIERSZ))
        self.plik().parent.mkdir(parents=True)
        self.plik().write_text("{nie json", encoding="utf-8")
        self.assertIsNone(ao.odpowiedz(self.kon, TAB, WIERSZ))

    def test_s4_blad_modelu_to_503_i_brak_pliku(self):
        atrapa = AtrapaBramy(BladModelu("limit czasu"))
        with self.assertRaises(Odmowa) as e:
            ao.zapytaj(self.kon, TAB, WIERSZ, {}, brama_etapu=atrapa.etap)
        self.assertEqual(e.exception.kod, 503)
        self.assertFalse(self.plik().exists())

    def test_s4_blad_modelu_nie_kasuje_starej_odpowiedzi(self):
        ao.zapytaj(
            self.kon, TAB, WIERSZ, {}, brama_etapu=AtrapaBramy("Stara odpowiedź.").etap
        )
        with self.assertRaises(Odmowa):
            ao.zapytaj(
                self.kon, TAB, WIERSZ, {}, brama_etapu=AtrapaBramy(BladModelu("x")).etap
            )
        self.assertEqual(
            ao.odpowiedz(self.kon, TAB, WIERSZ)["odpowiedz"], "Stara odpowiedź."
        )

    def test_s4_klik_bez_skonfigurowanego_modelu_to_503_i_brak_pliku(self):
        """P-6666: prawdziwe brama_etapu przy braku modele.toml zwraca 503 z komunikatem o ustawieniach modelu, nie o Rozmowie uzupełniającej."""
        s = st.Stan(self.kon["sciezki.stan_db"])
        self.addCleanup(s.zamknij)
        self.kon.katalog = self.kat
        with mock.patch.dict(os.environ, {"CV_MATCH_MODELE": ""}):
            kod, zdanie = ao.klik(self.kon, s, TAB, WIERSZ)
        self.assertEqual(kod, 503)
        self.assertIn("model", zdanie.lower())
        self.assertIn("ustawie", zdanie.lower())
        self.assertNotIn("rozmow", zdanie.lower())
        self.assertFalse(self.plik().exists())

    def test_p6666_zepsuty_modele_toml_tez_mowi_o_ustawieniach_modelu(self):
        s = st.Stan(self.kon["sciezki.stan_db"])
        self.addCleanup(s.zamknij)
        self.kon.katalog = self.kat
        (self.kat / "modele.toml").write_text("to nie jest toml = [", encoding="utf-8")
        with mock.patch.dict(os.environ, {"CV_MATCH_MODELE": ""}):
            kod, zdanie = ao.klik(self.kon, s, TAB, WIERSZ)
        self.assertEqual(kod, 503)
        self.assertIn("model", zdanie.lower())
        self.assertIn("ustawie", zdanie.lower())
        self.assertNotIn("rozmow", zdanie.lower())
        self.assertFalse(self.plik().exists())

    def test_p6666_rownolegle_pytania_o_te_sama_oferte_nie_koliduja_na_pliku_tmp(self):
        """P-6666: dwa równoległe pytania o tę samą ofertę używają unikalnych plików tymczasowych i nie dają 500."""
        bariera = threading.Barrier(2, timeout=5)

        def watek(tekst):
            bariera.wait()
            ao.zapytaj(self.kon, TAB, WIERSZ, {}, brama_etapu=AtrapaBramy(tekst).etap)

        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=2) as watki:
            wyniki = [watki.submit(watek, tekst) for tekst in ("Odpowiedź pierwsza.", "Odpowiedź druga.")]
            for wynik in wyniki:
                wynik.result(timeout=10)
        rozmowa = ao.historia(self.kon, TAB, WIERSZ)
        self.assertEqual([m["rola"] for m in rozmowa], ["Ty", "Agent", "Ty", "Agent"])
        self.assertEqual({m["tekst"] for m in rozmowa[1::2]}, {"Odpowiedź pierwsza.", "Odpowiedź druga."})
        self.assertEqual(list((self.kat / "agent-oferty").glob("*.tmp")), [])

    def test_s5_pusta_odpowiedz_to_503_i_brak_pliku(self):
        for pusta in ("", "  \n\n "):
            with self.assertRaises(Odmowa) as e:
                ao.zapytaj(
                    self.kon, TAB, WIERSZ, {}, brama_etapu=AtrapaBramy(pusta).etap
                )
            self.assertEqual(e.exception.kod, 503, repr(pusta))
            self.assertFalse(self.plik().exists(), repr(pusta))

    def test_kw1_zapytaj_zapisuje_krok_ok_z_kosztem_i_krok_blad(self):
        s = st.Stan(self.kon["sciezki.stan_db"])
        self.addCleanup(s.zamknij)
        uzycie = {"we": 1200, "wy": 340, "usd": 0.0123}
        ao.zapytaj(self.kon, TAB, WIERSZ, {}, stan=s,
                   brama_etapu=AtrapaBramy("Ryzyko pierwsze.", uzycie).etap)
        kroki = [r for r in s.kroki_oferty(0, 0) if r["krok"] == "agent_oferty"]
        self.assertEqual(len(kroki), 1, s.kroki_oferty(0, 0))
        r = kroki[0]
        self.assertEqual((r["tab"], r["wiersz"], r["bieg"], r["wynik"]), (0, 0, "agent", "ok"))
        self.assertEqual(r["model"], "model-atrapa")
        self.assertAlmostEqual(r["usd"], 0.0123)
        self.assertEqual((r["we"], r["wy"]), (1200, 340))
        self.assertTrue(r["powod"].startswith(f"{TAB}/{WIERSZ}"), r["powod"])
        with self.assertRaises(Odmowa):
            ao.zapytaj(self.kon, TAB, WIERSZ, {}, stan=s,
                       brama_etapu=AtrapaBramy(BladModelu("limit czasu")).etap)
        kroki = [r for r in s.kroki_oferty(0, 0) if r["krok"] == "agent_oferty"]
        self.assertEqual([r["wynik"] for r in kroki], ["ok", "blad"])
        self.assertEqual(kroki[1]["bieg"], "agent")
        self.assertTrue(kroki[1]["powod"].startswith(f"{TAB}/{WIERSZ}"), kroki[1]["powod"])


class Serwer(Swiat):
    """Prawdziwy serwer HTTP panelu; brama modelu podmieniona w `automat.baza_rozmowa_akcje.brama_etapu`."""

    def setUp(self):
        super().setUp()
        self.atrapa = AtrapaBramy(ODP_ZLA)
        p = mock.patch.object(bra, "brama_etapu", self.atrapa.etap)
        p.start()
        self.addCleanup(p.stop)
        self.token = self.kon["strona.token"]
        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        self.port = self.serwer.server_address[1]
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)

    def zadanie(self, metoda, sciezka, cialo=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        naglowki = (
            {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
        )
        c.request(metoda, f"/{self.token}/{sciezka}", cialo, naglowki)
        r = c.getresponse()
        return r.status, r.getheader("Location"), r.read().decode()

    def klik(self, tab=TAB, wiersz=WIERSZ, znacznik=None):
        pola = {
            "znacznik": znacznik
            if znacznik is not None
            else strona.znacznik(self.token),
            "akcja": "zapytaj",
            "tab": str(tab),
            "wiersz": str(wiersz),
        }
        return self.zadanie("POST", "klik", urllib.parse.urlencode(pola))

    def strona_oferty(self) -> str:
        kod, _, html = self.zadanie("GET", f"oferta/{TAB}/{WIERSZ}")
        self.assertEqual(kod, 200)
        return html


class TestKlikPrzezSerwer(Serwer):
    def test_s6_klik_to_303_na_panel_agenta(self):
        kod, adres, _ = self.klik()
        self.assertEqual(kod, 303)
        self.assertTrue(adres.endswith(f"oferta/{TAB}/{WIERSZ}#agent"), adres)
        self.assertEqual(len(self.atrapa.wywolania), 1)
        self.assertTrue(self.plik().exists())

    def test_s6_oferty_nie_ma_to_404(self):
        kod, _, _ = self.klik(wiersz=99999)
        self.assertEqual(kod, 404)
        self.assertEqual(self.atrapa.wywolania, [])

    def test_s7_strona_oferty_pokazuje_odpowiedz_z_escapowanym_html(self):
        self.assertEqual(self.klik()[0], 303)
        html = self.strona_oferty()
        panel = html[html.index('<dialog id="agent"') :]
        panel = panel[: panel.index("</dialog>")]
        self.assertIn("Zapytaj agenta", html)
        self.assertIn("<p>Pierwszy akapit.</p>", panel)
        self.assertIn(
            "&lt;script&gt;alert(&quot;agent&quot;)&lt;/script&gt; drugi akapit", panel
        )
        self.assertNotIn('<script>alert("agent")', html)
        self.assertIn('name="akcja" value="zapytaj"', html)

    def test_s7_panel_agenta_nad_trescia_ogloszenia(self):
        html = self.strona_oferty()
        self.assertIn('<dialog id="agent"', html)
        self.assertLess(html.index('id="agent"'), html.index("Treść ogłoszenia"))

    def test_s7_bez_odpowiedzi_panel_ma_polecenie_i_przycisk(self):
        self.kon.dane["agent_oferty"] = {"prompt": "Czy <b>to</b> praca zdalna?"}
        for przygotuj in (lambda: None, self._zepsuty_plik):
            przygotuj()
            html = self.strona_oferty()
            panel = html[html.index('id="agent"') :]
            panel = panel[: panel.index("</dialog>")]
            self.assertIn("Czy &lt;b&gt;to&lt;/b&gt; praca zdalna?", panel)
            self.assertIn('name="akcja" value="zapytaj"', html)
            self.assertNotIn('class="r-agent"', panel)

    def _zepsuty_plik(self):
        self.plik().parent.mkdir(parents=True, exist_ok=True)
        self.plik().write_text("{nie json", encoding="utf-8")

    def test_s4_blad_modelu_przez_serwer_to_503(self):
        self.atrapa.tekst = BladModelu("model milczy")
        kod, _, _ = self.klik()
        self.assertEqual(kod, 503)
        self.assertFalse(self.plik().exists())

    def test_s8_zly_znacznik_to_403_bez_modelu(self):
        for zly in ("x", ""):
            kod, _, _ = self.klik(znacznik=zly)
            self.assertEqual(kod, 403, repr(zly))
        self.assertEqual(self.atrapa.wywolania, [])
        self.assertFalse(self.plik().exists())


class TestUstawienia(tsu.Podstawa):
    def test_s9_propozycje_pytan_sa_w_profilu(self):
        kod, html, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        self.assertIn('name="agent_oferty.prompt"', html)
        self.assertIn("Propozycje pytań", html)


class TestPolecenieZUstawienBezRestartu(tsu.Podstawa):
    """KB1: zapis polecenia w Ustawieniach działa w już uruchomionym panelu (prawdziwe pliki wzorów w katalogu tymczasowym)."""

    POLECENIE = "Wypisz trzy ryzyka."

    def setUp(self):
        super().setUp()
        pomoc_oferty.zasiej(self.kon, self.dir, warszawa())
        self.atrapa = AtrapaBramy("Ryzyko pierwsze.")
        p = mock.patch.object(bra, "brama_etapu", self.atrapa.etap)
        p.start()
        self.addCleanup(p.stop)

    def panel_agenta(self) -> str:
        kod, html, _ = self.get(f"oferta/{TAB}/{WIERSZ}")
        self.assertEqual(kod, 200)
        panel = html[html.index('<dialog id="agent"') :]
        return panel[: panel.index("</dialog>")]

    def test_kb1_zapis_w_ustawieniach_dziala_bez_restartu(self):
        self.assertIn(PYTANIA_AGENTA[0], self.panel_agenta())
        pola = self.formularz("modele")
        self.assertNotIn("agent_oferty.prompt", pola)
        pola["agent_oferty.prompt"] = [self.POLECENIE]
        kod, tresc, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, tresc[:300])
        self.assertIn(self.POLECENIE, self.kon.plik.read_text(encoding="utf-8"))
        panel = self.panel_agenta()
        self.assertIn(self.POLECENIE, panel)
        self.assertNotIn(PYTANIA_AGENTA[0], panel)
        kod, _, nag = self.post("klik", {"znacznik": strona.znacznik(pu.TOKEN), "akcja": "zapytaj",
                                          "tab": str(TAB), "wiersz": str(WIERSZ)})
        self.assertEqual(kod, 303, nag)
        self.assertEqual(len(self.atrapa.wywolania), 1)
        self.assertIn(self.POLECENIE, self.atrapa.wywolania[0]["tresc"])
        self.assertIn(self.POLECENIE, self.panel_agenta())


class TestFormatModelu(unittest.TestCase):
    def test_tylko_rozmowa_o_ofercie_pomija_sufiks_json(self):
        import model

        for dostawca, modul, funkcja, system_arg in (
            ("claude-cli", model, "_cli_uruchom", 1),
            ("api", model.model_api, "zapytaj", 0),
            ("chatgpt", model.model_codex, "zapytaj", 0),
        ):
            with self.subTest(dostawca=dostawca), mock.patch.dict(model.USTAWIENIA), mock.patch.object(
                modul, funkcja, return_value="Tekst odpowiedzi."
            ) as wykonaj:
                b = brama.Brama({"modele": {"dostawca": dostawca, "wysilek": "medium", "klucz": "env:TEST_KLUCZ"}}, model=model)
                b.zapytaj("agent_oferty", "Reguły", "Pytanie", "model-atrapa", 10)
                self.assertEqual(wykonaj.call_args.args[system_arg], "Reguły")
                b.zapytaj("ocena", "Reguły", "Pytanie", "model-atrapa", 10)
                self.assertEqual(wykonaj.call_args.args[system_arg], "Reguły" + model.SUFIKS_JSON)


class TestRozmowaOferty(Serwer):
    def rozmowa(self, akcja, **pola):
        return self.zadanie("POST", "agent-oferty", urllib.parse.urlencode({
            "akcja": akcja, "tab": TAB, "wiersz": WIERSZ,
            "znacznik": strona.znacznik(self.token), **pola,
        }))

    def test_panel_i_propozycje(self):
        html = self.strona_oferty()
        self.assertEqual(html.count('aria-label="Zapytaj agenta"'), 1)
        self.assertEqual(html.count("data-agent-propozycja"), 3)
        us.sciezki_plikow(self.kon)["A"].write_text(
            '[agent_oferty]\nprompt = ["Jakie są benefity?"]\n', encoding="utf-8"
        )
        html = self.strona_oferty()
        self.assertEqual(html.count("data-agent-propozycja"), 1)
        self.assertIn("Jakie są benefity?", html)

    def test_rozmowa_o_ofercie_z_kolejki_dzis_bez_wpisu_w_magazynie(self):
        pola = {
            "akcja": "pytanie", "tab": 625, "wiersz": 1,
            "znacznik": strona.znacznik(self.token), "pytanie": "Jakie to stanowisko?",
        }
        kod, _, html = self.zadanie("POST", "agent-oferty", urllib.parse.urlencode(pola))
        self.assertEqual(kod, 200, html)
        self.assertIn("Kierowniczka marketingu", html)
        self.assertTrue(obca_tresc.w_granicach(self.atrapa.wywolania[-1]["tresc"], "Kierowniczka marketingu"))

    def test_style_panelu_na_trzech_ekranach(self):
        """Panel otwiera się na ekranie oferty, na Dziś i we Wszystkich ofertach; każda z tych stron niesie jego arkusz."""
        for adres in (f"oferta/{TAB}/{WIERSZ}", "?oferta=625-1", "oferty"):
            with self.subTest(adres=adres):
                kod, _, html = self.zadanie("GET", adres)
                self.assertEqual(kod, 200)
                style = "".join(html.split("<style>")[1:]).split("</style>")[0]
                for regula in (
                    ".cv-agent {", ".cv-agent[open] {", ".cv-agent-dymek {", ".cv-agent-ty {",
                    ".cv-agent-propozycje", ".cv-agent { width: 100%; }",
                ):
                    self.assertIn(regula, style)
                # Arkusz panelu niesie własne zmienne z zapasem wartości domyślnych z wyglad.css.
                self.assertIn("background: var(--bg-shell, #ffffff)", style)

    def test_zly_znacznik_nie_wysyla_pytania(self):
        kod, _, _ = self.rozmowa("pytanie", pytanie="Jaka umowa?", znacznik="obcy")
        self.assertEqual(kod, 403)
        self.assertEqual(self.atrapa.wywolania, [])

    def test_panel_przy_prawej_krawedzi_i_na_calym_ekranie_telefonu(self):
        import pytest

        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(
                executable_path=str(chromium),
                env=pomoc.env_chrome(kat_tmp),
            )
            try:
                page = browser.new_page(reduced_motion="reduce")
                page.route("https://**/*", lambda route: route.abort())
                page.set_default_timeout(5000)
                podglad_dzis = "?oferta=625-1#cv-dzis-podglad"
                for adres in (f"oferta/{TAB}/{WIERSZ}", podglad_dzis, "oferty"):
                    for szerokosc, wysokosc in ((1280, 900), (390, 800)):
                        with self.subTest(adres=adres, szerokosc=szerokosc):
                            page.set_viewport_size({"width": szerokosc, "height": wysokosc})
                            page.goto(f"http://127.0.0.1:{self.port}/{self.token}/{adres}")
                            if adres == podglad_dzis:
                                playwright.expect(page.locator("#cv-dzis-podglad")).to_be_visible()
                            url = page.url
                            page.locator("#cv-main").get_by_role("button", name="Zapytaj agenta", exact=True).first.click()
                            panel = page.get_by_role("dialog")
                            playwright.expect(panel.locator("[data-agent-propozycja]")).to_have_count(3)
                            box = panel.bounding_box()
                            self.assertEqual(box["y"], 0)
                            self.assertEqual(box["height"], wysokosc)
                            self.assertEqual(box["x"] + box["width"], szerokosc)
                            if szerokosc == 390:
                                self.assertEqual(box["width"], szerokosc)
                            else:
                                self.assertGreater(box["x"], 0)
                            page.keyboard.press("Escape")
                            playwright.expect(panel).to_be_hidden()
                            self.assertEqual(page.url, url)
                            if adres == podglad_dzis and szerokosc == 390:
                                page.get_by_role("link", name="Wróć do listy").click()
                                playwright.expect(page.locator("#cv-dzis-podglad")).to_be_hidden()
                            katalog_plik = self.kat / "agent-oferty" / "katalog.json"
                            katalog_plik.parent.mkdir(parents=True, exist_ok=True)
                            katalog_plik.write_text(
                                json.dumps([
                                    {"rola": "Ty", "tekst": "Poprzednie pytanie katalogu"},
                                    {"rola": "Agent", "tekst": "Poprzednia odpowiedź katalogu"},
                                ]),
                                encoding="utf-8",
                            )
                            page.locator("[data-agent-katalog]").click()
                            asystent = page.get_by_role("dialog", name="Asystent")
                            playwright.expect(asystent).to_be_visible()
                            if adres.startswith("oferta/"):
                                playwright.expect(asystent.locator('[data-agent-zakres="oferta"]')).to_have_attribute("aria-selected", "true")
                                asystent.locator('[data-agent-zakres="katalog"]').click()
                            else:
                                playwright.expect(asystent.locator('[data-agent-zakres="oferta"]')).to_have_attribute("aria-disabled", "true")
                            playwright.expect(asystent.locator('[data-agent-zakres="katalog"]')).to_have_attribute("aria-selected", "true")
                            playwright.expect(asystent.locator("[data-agent-propozycja]")).to_have_count(3)
                            playwright.expect(asystent.get_by_text("Poprzednia odpowiedź katalogu")).to_be_visible()
                            asystent.get_by_role("button", name="Nowa rozmowa").click()
                            playwright.expect(asystent.get_by_text("Poprzednia odpowiedź katalogu")).to_be_hidden()
                            playwright.expect(asystent.locator(".cv-agent-thread-status")).to_have_text("Nowy wątek")
                            playwright.expect(asystent.get_by_role("button", name="Nowa rozmowa")).to_have_attribute("aria-disabled", "true")
                            playwright.expect(asystent.get_by_role("textbox")).to_be_enabled()
                            self.assertFalse(katalog_plik.exists())
                            page.keyboard.press("Escape")
                            playwright.expect(asystent).to_be_hidden()
            finally:
                browser.close()

    def test_historia_ogloszenie_i_reset(self):
        self.atrapa.tekst = "Poprzednia odpowiedź"
        self.assertEqual(self.rozmowa("pytanie", pytanie="Pierwsze pytanie")[0], 200)
        self.atrapa.tekst = "Następna odpowiedź"
        self.assertEqual(self.rozmowa("pytanie", pytanie="Drugie pytanie")[0], 200)
        dane = self.atrapa.wywolania[-1]["tresc"]
        self.assertTrue(obca_tresc.w_granicach(dane, "Twój zakres obowiązków"))
        self.assertTrue(obca_tresc.w_granicach(dane, "Pierwsze pytanie"))
        self.assertTrue(obca_tresc.w_granicach(dane, "Poprzednia odpowiedź"))
        self.assertFalse(obca_tresc.w_granicach(dane, "Drugie pytanie"))
        self.assertIn("Następna odpowiedź", self.strona_oferty())
        self.assertEqual(self.rozmowa("reset")[0], 200)
        self.assertEqual(ao.historia(self.kon, TAB, WIERSZ), [])

    def test_stary_plik_i_akapity(self):
        self.plik().parent.mkdir()
        podsumowanie = {"podsumowanie": "Tekst A.\n\nTekst B."}
        for plik, pytanie in (
            (podsumowanie, DOMYSLNE),
            ({"polecenie": "Co to za oferta?", "odpowiedz": json.dumps(podsumowanie)}, "Co to za oferta?"),
        ):
            with self.subTest(plik=plik):
                self.plik().write_text(json.dumps(plik), encoding="utf-8")
                html = self.strona_oferty()
                self.assertIn(pytanie, html)
                self.assertIn("<p>Tekst A.</p><p>Tekst B.</p>", html)
                self.assertNotIn("podsumowanie", html)

    def test_dziennik_pokazuje_tokeny_z_pamieci_dla_pytania(self):
        self.atrapa.uzycie["we_cache_odczyt"] = 1234
        self.assertEqual(self.rozmowa("pytanie", pytanie="Jaka umowa?")[0], 200)
        kod, _, html = self.zadanie("GET", "dziennik/archiwum")
        self.assertEqual(kod, 200)
        self.assertIn("Tokeny odczytane z pamięci podręcznej", html)
        self.assertIn("<td>1234</td>", html)

    def test_blad_post_i_dziennik(self):
        self.atrapa.tekst = BladModelu("tajny szczegół")
        kod, _, html = self.rozmowa("pytanie", pytanie="Jaka umowa?")
        self.assertEqual(kod, 503)
        self.assertIn("Agent nie odpowiedział", html)
        self.assertNotIn("tajny szczegół", html)
        s = st.Stan(self.kon["sciezki.stan_db"])
        self.addCleanup(s.zamknij)
        krok, = s.kroki_oferty(0, 0)
        self.assertEqual(krok["wynik"], "blad")
        self.assertIn("tajny szczegół", krok["powod"])


    def test_przycisk_agenta_katalogu_na_stronach_panelu(self):
        for adres in ("", "oferty", f"oferta/{TAB}/{WIERSZ}", "wyslane", "baza", "dziennik", "ustawienia"):
            kod, _, html = self.zadanie("GET", adres)
            self.assertEqual(kod, 200, adres)
            pasek = html.split('<header class="cv-topbar', 1)[1].split("</header>", 1)[0]
            self.assertIn("data-agent-katalog", pasek, adres)
            self.assertIn("Asystent", pasek, adres)

    def test_katalog_http_wymaga_znacznika_i_nie_wymaga_id_oferty(self):
        def otworz(znacznik):
            return self.zadanie("POST", "agent-katalogu", urllib.parse.urlencode({
                "akcja": "otworz", "znacznik": znacznik,
            }))

        self.assertEqual(otworz("zly")[0], 403)
        kod, _, html = otworz(strona.znacznik(self.token))
        self.assertEqual(kod, 200)
        self.assertIn("Wszystkie oferty", html)
        self.assertIn("Nowa rozmowa", html)

if __name__ == "__main__":
    unittest.main()
