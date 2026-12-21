"""Baza faktów w pamięci podręcznej modelu przy pisaniu CV: bloki systemu api, sklejka CLI, kroki pisania."""

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import atrapa_bramy as ab
import pomoc

from automat import konfiguracja as k
from automat.brama import Brama

sys.path.insert(0, str(pomoc.KORZEN / "vps"))
import model  # noqa: E402
import model_api as ma  # noqa: E402
import modele_plik as mp  # noqa: E402

KLUCZ = "sk-ant-test-pamiec"
BAZA = "# Baza faktów\n\nBAZA FAKTÓW (atrapa)"


def odpowiedz_api(tekst="{}"):
    """Atrapa odpowiedzi urlopen z Messages API."""
    dane = {
        "content": [{"type": "text", "text": tekst}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }
    odp = mock.MagicMock()
    odp.__enter__.return_value.read.return_value = json.dumps(dane).encode()
    return odp


def cialo_zapytania(system="instrukcja", **kw):
    """Ciało zapytania POST, które `model_api.zapytaj` wysłałby do API."""
    with (
        mock.patch.dict(os.environ, {"K": KLUCZ}),
        mock.patch.object(
            ma.urllib.request, "urlopen", return_value=odpowiedz_api()
        ) as u,
    ):
        ma.zapytaj(
            system,
            "treść",
            "claude-opus-5-5",
            "medium",
            1,
            "pamiec-test",
            None,
            30,
            "env:K",
            **kw,
        )
    return json.loads(u.call_args.args[0].data)


class TestBlokiApi(unittest.TestCase):
    def test_staly_prefiks_to_pierwszy_blok_z_punktem_pamieci(self):
        c = cialo_zapytania(system_staly=BAZA)
        self.assertEqual(
            c["system"],
            [
                {"type": "text", "text": BAZA, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "instrukcja"},
            ],
        )
        self.assertEqual(c["messages"], [{"role": "user", "content": "treść"}])
        self.assertNotIn("cache_control", c)

    def test_punkty_api_dziela_wspolny_prefiks_krokow(self):
        from model_prompt import prefiks
        from automat import obca_tresc

        tlo = prefiks(baza="Baza faktów", ogloszenie="<p>Opis</p><p>Opis</p>")
        ciala = [cialo_zapytania(krok, system_staly=tlo) for krok in ("cv", "list", "odpowiedzi", "ocena")]
        for c in ciala:
            self.assertEqual(c["system"][:-1], ciala[0]["system"][:-1])
            punkty = [b for b in c["system"] if "cache_control" in b]
            self.assertTrue(1 <= len(punkty) <= 4)
            self.assertTrue(obca_tresc.w_granicach(punkty[-1]["text"], "Opis"))
            self.assertEqual(punkty[-1]["text"].count("Opis"), 1)
            self.assertNotIn("<p>", punkty[-1]["text"])

    def test_agent_api_zachowuje_prefiks_po_wyniku_narzedzia(self):
        from model_prompt import ZadanieAgenta, prefiks
        from automat import obca_tresc

        ciala = []
        odpowiedzi = iter((
            {"stop_reason": "tool_use", "content": [
                {"type": "tool_use", "id": "tool_1", "name": "read", "input": {"sciezka": "plik.md"}},
            ]},
            {"stop_reason": "tool_use", "content": [
                {"type": "tool_use", "id": "tool_2", "name": "read", "input": {"sciezka": "plik.md"}},
            ]},
            {"stop_reason": "end_turn", "content": [{"type": "text", "text": "OK"}]},
        ))

        def wyslij(klucz, cialo, timeout):
            ciala.append(json.loads(json.dumps(cialo)))
            return next(odpowiedzi)

        with tempfile.TemporaryDirectory() as katalog:
            plik = Path(katalog) / "plik.md"
            plik.write_text("tekst pliku", encoding="utf-8")
            zadanie = ZadanieAgenta(prefiks(baza="Baza", ogloszenie="Oferta"), "Sprawdź plik.")
            with mock.patch.dict(os.environ, {"K": KLUCZ}), mock.patch.object(ma, "_wyslij", side_effect=wyslij):
                wynik = ma.agent(
                    zadanie, "Read", "claude-sonnet-5-5", "medium", katalog, 10, "filtr-test", None,
                    dozwolone=f"Read({plik})", klucz_spec="env:K",
                )
        self.assertEqual(wynik, "OK")
        pierwsze, drugie, trzecie = ciala
        for cialo in ciala[1:]:
            self.assertEqual(pierwsze["system"], cialo["system"])
            self.assertEqual(pierwsze["tools"], cialo["tools"])
            self.assertEqual(pierwsze["messages"], cialo["messages"][:1])
        wynik = drugie["messages"][-1]["content"][0]
        self.assertEqual(wynik["tool_use_id"], "tool_1")
        self.assertTrue(obca_tresc.w_granicach(wynik["content"][0]["text"], "tekst pliku"))
        self.assertEqual(trzecie["messages"][:3], drugie["messages"])
        self.assertEqual(
            trzecie["messages"][-1]["content"][0]["content"],
            [{"type": "text", "text": "Wynik identyczny z poprzednim wynikiem narzędzia tool_1."}],
        )


    def test_ttl_1h_na_bloku_stalym(self):
        c = cialo_zapytania(system_staly=BAZA, ttl="1h")
        self.assertEqual(
            c["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"}
        )
        self.assertNotIn("cache_control", c["system"][1])

    def test_bez_stalego_ladunek_jak_dotad(self):
        c = cialo_zapytania()
        self.assertEqual(
            c,
            {
                "model": "claude-opus-5-5",
                "max_tokens": ma.MAX_TOKENS,
                "messages": [{"role": "user", "content": "treść"}],
                "system": [
                    {
                        "type": "text",
                        "text": "instrukcja",
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                "output_config": {"effort": "medium"},
            },
        )
        self.assertEqual(ma.bloki_systemu(""), [])

    def test_brama_vps_api_sklada_bloki_i_sufiks_json(self):
        stare = dict(model.USTAWIENIA)
        self.addCleanup(
            lambda: (model.USTAWIENIA.clear(), model.USTAWIENIA.update(stare))
        )
        model.skonfiguruj({"dostawca": "api", "klucz": "env:K"})
        with (
            mock.patch.dict(os.environ, {"K": KLUCZ}),
            mock.patch.object(
                ma.urllib.request, "urlopen", return_value=odpowiedz_api()
            ) as u,
        ):
            model.zapytaj_model(
                "instr", "treść", prob=1, rodzaj="pamiec-vps", system_staly=BAZA
            )
        s = json.loads(u.call_args.args[0].data)["system"]
        self.assertEqual(
            s[0],
            {
                "type": "text",
                "text": BAZA,
                "cache_control": {"type": "ephemeral"},
            },
        )
        self.assertEqual(s[1], {"type": "text", "text": "instr" + model.SUFIKS_JSON})


class TestOdsiew(unittest.TestCase):
    def test_ttl_zalezy_od_etapu(self):
        from model_pamiec import ttl_etapu

        self.assertEqual(ttl_etapu("cv#12"), "5m")
        self.assertEqual(ttl_etapu("agent_oferty#13"), "5m")
        self.assertEqual(ttl_etapu("triaz"), "1h")


class TestCli(unittest.TestCase):
    def wolaj(self, **kw):
        with mock.patch.object(model, "_cli_uruchom", return_value="{}") as u:
            model._cli_zapytaj("instr", "treść", "m", "medium", 1, "r", None, **kw)
        return u.call_args.args[:2]

    def test_cli_wysyla_staly_system_osobno(self):
        self.assertEqual(
            self.wolaj(system_staly=BAZA), ("instr" + model.SUFIKS_JSON + "\n\n# Treść\n\ntreść", BAZA)
        )

    def test_cli_bez_stalego_jak_dotad(self):
        self.assertEqual(self.wolaj(), ("treść", "instr" + model.SUFIKS_JSON))

    def test_pomiar_punktu_pamieci_rozdziela_modele(self):
        from automat.pomiar_zapytan import Rejestrator

        r = Rejestrator({}, "")
        for krok, model in (("ocena", "opus"), ("research", "sonnet"), ("cv", "opus"), ("list", "opus")):
            r.zapisz_cli(krok, {
                "model": model,
                "system": [{"text": "Baza faktów", "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": krok}],
            })
        _, research, cv, list_ = r.wyniki
        self.assertGreater(research["wspolne"], 0)
        self.assertEqual(research["do_wspolnego_punktu"], 0)
        self.assertNotIn("do_wczesniejszego_punktu", research)
        self.assertEqual(cv["do_wspolnego_punktu"], 0)
        self.assertEqual(cv["wczesniejszy_krok"], "ocena")
        self.assertGreater(list_["do_wspolnego_punktu"], 0)

    def test_pomiar_pomija_wygasly_punkt(self):
        from automat.pomiar_zapytan import Rejestrator

        r = Rejestrator({}, "")
        punkty = {4: 3600, 8: 300}
        r.zapisz("ocena", "stalydanep1", punkty, chwila=0)
        r.zapisz("research", "inne", {}, chwila=200)
        r.zapisz("cv", "stalydanep2", punkty, chwila=300)
        self.assertEqual(r.wyniki[-1]["do_wczesniejszego_punktu"], 4)
        self.assertEqual(r.wyniki[-1]["wczesniejszy_krok"], "ocena")

    def test_pomiar_oceny_mierzy_agenta_wymogow_z_koszykami(self):
        from automat import pomiar_ocena
        from automat.pomiar_zapytan import Rejestrator
        from odsiew import ustawienia as ust

        r = Rejestrator({}, "")

        def agent(zadanie, narzedzia, *, rodzaj, katalog=None, **kw):
            r.zapisz_agenta(rodzaj, zadanie, narzedzia, katalog=katalog)
            (Path(katalog) / "ocena.json").write_text(r.odpowiedzi[rodzaj], encoding="utf-8")
            return r.odpowiedzi[rodzaj]

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ust.brama_modelu, "uruchom_agenta", side_effect=agent):
            wynik = pomiar_ocena.zmierz(
                r, Path(tmp), {"tytul": "Automation Lead"}, json.loads(ab.dopasowanie()),
            )
        self.assertEqual(wynik["procent"], 100)
        self.assertEqual([w["krok"] for w in r.wyniki], ["ocena_wymogow"])


class TestBramaAutomatu(unittest.TestCase):
    def atrapa(self):
        m = types.SimpleNamespace(RODZAJE={}, BladModelu=RuntimeError)
        m.skonfiguruj = lambda u: setattr(m, "ust", u)

        def zapytaj_model(system, tresc, **kw):
            m.kw = kw
            return "{}"

        m.zapytaj_model = zapytaj_model
        return m

    def test_staly_przechodzi_tylko_gdy_podany(self):
        m = self.atrapa()
        b = Brama(pomoc.kon(2), model=m)
        b.zapytaj("cv", "s", "t", "claude-opus-5-5", 60)
        self.assertNotIn("system_staly", m.kw)
        b.zapytaj("cv", "s", "t", "claude-opus-5-5", 60, system_staly=BAZA)
        self.assertEqual(m.kw["system_staly"], BAZA)

    def test_stary_ttl_jest_ignorowany(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "modele.toml"
            plik.write_text('[model]\nmodel = "m"\npamiec_ttl = "2h"\n', encoding="utf-8")
            self.assertNotIn("pamiec_ttl", mp.wczytaj(plik))
            from automat.ustawienia_klucze_modele import KLUCZE

            self.assertNotIn("model.pamiec_ttl", [k.nazwa for k in KLUCZE])




class TestKrokiPisania(unittest.TestCase):
    def test_lekkie_kroki_nie_czytaja_bazy(self):
        from types import SimpleNamespace
        from automat.kroki_modelu import prefiks_oferty

        narzedzia = SimpleNamespace(baza=mock.Mock(side_effect=AssertionError("zbędny odczyt bazy")))
        krok = SimpleNamespace(dane={"opis": "Wymaganie z ogłoszenia"}, narzedzia=narzedzia)
        self.assertIn("Wymaganie z ogłoszenia", "\n".join(prefiks_oferty(krok)))

    def test_baza_w_stalym_systemie_nie_w_tresci(self):
        widziane = {}
        filtry = []

        def zapisz(odp):
            def f(krok, kw):
                widziane.setdefault(krok.split("-")[0], []).append(kw)
                return odp

            return f

        def filtr(krok, kw):
            filtry.append(krok)
            return (
                "Uwaga do poprawy.\nWERDYKT: POPRAW"
                if len(filtry) == 1
                else "WERDYKT: OK BEZ ZMIAN"
            )

        d = ab.domyslne()
        odp = {n: zapisz(d[n]) for n in ("cv", "list", "odpowiedzi", "poprawka")}
        p, _, _ = ab.zbuduj(brama=ab.AtrapaBramy({**odp, "filtr": filtr}), test=self)
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            p.przetworz(625, 7)
        self.assertEqual(sorted(widziane), ["cv", "list", "odpowiedzi", "poprawka"])
        prefiks = widziane["cv"][0]["system_staly"]
        self.assertIn(BAZA, "\n\n".join(prefiks))
        for krok, wywolania in widziane.items():
            for kw in wywolania:
                self.assertEqual(kw["system_staly"], prefiks, krok)
                self.assertNotIn("BAZA FAKTÓW (atrapa)", kw["tresc"], krok)
                self.assertNotIn("BAZA FAKTÓW (atrapa)", kw["system"], krok)

    def test_kroki_procedury_dziela_wspolny_prefiks_bez_duplikacji_instrukcji(self):
        widziane = {}

        def zapisz(odp):
            def f(krok, kw):
                widziane.setdefault(krok, []).append(kw)
                return odp

            return f

        d = ab.domyslne()
        odp = {n: zapisz(d[n]) for n in ("oferta", "jak-aplikowac")}
        p, _, _ = ab.zbuduj(brama=ab.AtrapaBramy(odp), test=self)
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            p.przetworz(625, 7)
        self.assertEqual(sorted(widziane), ["jak-aplikowac", "oferta"])
        wspolny = widziane["oferta"][0]["system_staly"]
        self.assertIsInstance(wspolny, tuple)
        self.assertEqual(len(wspolny), 2)
        self.assertIn("# Procedura skilla dopasuj-cv", wspolny[0])
        self.assertNotIn("BAZA FAKTÓW (atrapa)", "\n".join(wspolny))
        for krok in ("oferta", "jak-aplikowac"):
            kw = widziane[krok][0]
            self.assertEqual(kw["system_staly"], wspolny, krok)
            self.assertNotIn("# Procedura skilla dopasuj-cv", kw["system"], krok)
            bloki = ma.bloki_systemu(kw["system"], kw["system_staly"])
            punkty = [b for b in bloki if "cache_control" in b]
            self.assertTrue(1 <= len(punkty) <= 4, krok)

    def test_filtry_weryfikacji_dziela_prefiks_dokumentow_a_fakty_dostaja_baze(self):
        from automat import obca_tresc as obca
        from model_prompt import ZadanieAgenta

        widziane = {}

        def filtr(krok, kw):
            widziane[krok] = kw
            return "WERDYKT: OK BEZ ZMIAN"

        p, _, _ = ab.zbuduj(brama=ab.AtrapaBramy({"filtr": filtr}), test=self)
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            p.przetworz(625, 7)
        bez_bash = (
            "filtr-cv-filtr-jezyka",
            "filtr-cv-filtr-jasnosci",
            "filtr-cv-krytyk-dopasowania",
            "filtr-cv-filtr-deklaracji",
        )
        wzor = widziane[bez_bash[0]]["zadanie"]
        self.assertIsInstance(wzor, ZadanieAgenta)
        self.assertIn("cv-dopasowane.md", wzor.system)
        self.assertIn("list-motywacyjny.md", wzor.system)
        self.assertIn("oferta.md", wzor.system)
        self.assertTrue(obca.w_granicach(wzor.system, "Marketing Automation Specialist"))
        for nazwa in bez_bash:
            kw = widziane[nazwa]
            self.assertEqual(kw["narzedzia"], "Read,Glob,Grep", nazwa)
            self.assertEqual(kw["zadanie"].bloki, wzor.bloki, nazwa)
            self.assertNotIn("## Plik oferta.md", kw["zadanie"].tresc, nazwa)
        fakty = widziane["filtr-cv-filtr-faktow"]["zadanie"]
        self.assertIsInstance(fakty, ZadanieAgenta)
        self.assertIn("BAZA FAKTÓW (atrapa)", fakty.system)
        self.assertIn("cv-dopasowane.md", fakty.tresc)

    def test_zwiad_ponowienie_zachowuje_zadanie_agenta(self):
        import pomoc_odsiew as po
        from model_prompt import ZadanieAgenta
        from odsiew import ustawienia as ust, zwiad

        po.konfiguracja(test=self)
        wywolania = []

        def atrapa_agenta(zadanie, narzedzia="", **kw):
            wywolania.append(zadanie)
            return "nie json" if len(wywolania) == 1 else '{"id": 1, "zyje": true, "ats": null, "kanal_url": null, "geo": "OK_PL", "dowody": [], "uwagi": ""}'

        with mock.patch.object(ust.brama_modelu, "uruchom_agenta", side_effect=atrapa_agenta):
            wynik = zwiad.kanal_recon_modelem({"id": 1, "title": "Rola", "company": "Firma", "url": "https://x.test", "desc": "Opis"})
        self.assertIsNotNone(wynik)
        self.assertEqual(len(wywolania), 2)
        self.assertIsInstance(wywolania[1], ZadanieAgenta)
        self.assertEqual(wywolania[1].bloki, wywolania[0].bloki)


if __name__ == "__main__":
    unittest.main()
