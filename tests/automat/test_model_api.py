"""Testy dostawcy `api` bramy modelu: klucz, Messages API, agent przez SDK, podpięcie w ustawieniach.

Bez sieci i bez prawdziwego klucza: `urlopen`, `subprocess.run` i pakiet `claude_agent_sdk` to atrapy.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.error
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

import pomoc
from automat import konfiguracja as k
from automat.brama import Brama

sys.path.insert(0, str(pomoc.KORZEN / "vps"))
import model  # noqa: E402
import model_api as ma  # noqa: E402
import model_koszty  # noqa: E402
import model_ustawienia as mu  # noqa: E402
import modele_plik as mp  # noqa: E402

KLUCZ = "klucz-testowy-0123456789"


class Odpowiedz:
    """Atrapa odpowiedzi `urlopen` (menedżer kontekstu z `read`)."""

    def __init__(self, dane):
        self.dane = json.dumps(dane).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.dane


def odpowiedz_api(tekst='{"ok": 1}', we=1000, wy=500, powod="end_turn"):
    return Odpowiedz(
        {
            "content": [
                {"type": "thinking", "thinking": "..."},
                {"type": "text", "text": tekst},
            ],
            "stop_reason": powod,
            "usage": {"input_tokens": we, "output_tokens": wy},
        }
    )


def blad_http(kod, tresc="błąd"):
    cialo = io.BytesIO(json.dumps({"error": {"message": tresc}}).encode("utf-8"))
    return urllib.error.HTTPError(ma.ADRES, kod, "x", {}, cialo)


def rodzaj(nazwa):
    """Osobny rodzaj na test, żeby suma w model_koszty.RODZAJE dotyczyła jednego wywołania."""
    return f"test-api-{nazwa}-{id(object())}"


class TestKlucz(unittest.TestCase):
    def test_keychain_przez_security(self):
        w = types.SimpleNamespace(returncode=0, stdout=KLUCZ + "\n")
        with mock.patch.object(ma.subprocess, "run", return_value=w) as run:
            self.assertEqual(ma.odczytaj_klucz("keychain:anthropic-api"), KLUCZ)
        self.assertEqual(
            run.call_args.args[0],
            ["security", "find-generic-password", "-s", "anthropic-api", "-w"],
        )

    def test_plik_zmienna_i_sama_wartosc(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "a.env").write_text(
                f"# komentarz\nANTHROPIC_API_KEY={KLUCZ}\n", encoding="utf-8"
            )
            (d / "b.txt").write_text(f"{KLUCZ}\n", encoding="utf-8")
            self.assertEqual(ma.odczytaj_klucz(f"plik:{d / 'a.env'}"), KLUCZ)
            self.assertEqual(ma.odczytaj_klucz(f"plik:{d / 'b.txt'}"), KLUCZ)

    def test_plik_kilka_zmiennych_bierze_anthropic(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "c.env").write_text(
                f"OPENAI_API_KEY=inny\nANTHROPIC_API_KEY={KLUCZ}\n", encoding="utf-8"
            )
            (d / "d.env").write_text(
                "OPENAI_API_KEY=inny\nGEMINI_API_KEY=inny2\n", encoding="utf-8"
            )
            self.assertEqual(ma.odczytaj_klucz(f"plik:{d / 'c.env'}"), KLUCZ)
            with self.assertRaises(ma.BladModelu) as c:
                ma.odczytaj_klucz(f"plik:{d / 'd.env'}")
            self.assertNotIn("inny", str(c.exception).replace(str(d), ""))

    def test_env(self):
        with mock.patch.dict(os.environ, {"MOJ_KLUCZ": KLUCZ}):
            self.assertEqual(ma.odczytaj_klucz("env:MOJ_KLUCZ"), KLUCZ)

    def test_pusty_klucz_to_blad(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "pusty.env").write_text("ANTHROPIC_API_KEY=\n", encoding="utf-8")
            nie_ma = types.SimpleNamespace(returncode=44, stdout="")
            with (
                mock.patch.dict(os.environ, {}, clear=True),
                mock.patch.object(ma.subprocess, "run", return_value=nie_ma),
            ):
                for spec in (
                    "",
                    "env:BRAK",
                    f"plik:{d / 'pusty.env'}",
                    "keychain:x",
                    "plik:/nie/ma",
                ):
                    with self.subTest(spec), self.assertRaises(ma.BladModelu):
                        ma.odczytaj_klucz(spec)

    def test_klucz_nie_trafia_do_komunikatu_bledu(self):
        """Usługa odbija klucz w treści błędu 401: wyjątek ma go zamaskowanego."""
        with (
            mock.patch.dict(os.environ, {"K": KLUCZ}),
            mock.patch.object(
                ma.urllib.request,
                "urlopen",
                side_effect=blad_http(401, f"zły klucz {KLUCZ}"),
            ),
        ):
            with self.assertRaises(ma.BladModelu) as c:
                ma.zapytaj(
                    "s",
                    "t",
                    "claude-sonnet-5-5",
                    "low",
                    1,
                    rodzaj("401k"),
                    None,
                    5,
                    "env:K",
                )
        self.assertNotIn(KLUCZ, str(c.exception))
        self.assertIn("401", str(c.exception))


class TestListaModeli(unittest.TestCase):
    def test_pobiera_strony_katalogu_anthropic(self):
        strony = [
            {"data": [{"id": "claude-1", "display_name": "Claude 1", "capabilities": {"effort": {
                "supported": True, "low": {"supported": True}, "medium": {"supported": False},
                "xhigh": {"supported": True},
            }}}], "last_id": "claude-1", "has_more": True},
            {"data": [{"id": "claude-2", "capabilities": {"effort": {"supported": False}}}], "has_more": False},
        ]
        with mock.patch.object(ma.urllib.request, "urlopen", side_effect=[
            io.BytesIO(json.dumps(p).encode()) for p in strony
        ]) as wyslij:
            wynik = ma.katalog_modeli(KLUCZ)
        self.assertEqual(wynik, (
            ma.ModelKatalogu("claude-1", "Claude 1", ("low", "xhigh"), polecany=True),
            ma.ModelKatalogu("claude-2", "claude-2", ()),
        ))
        a, b = [w.args[0] for w in wyslij.call_args_list]
        self.assertTrue(a.full_url.startswith("https://api.anthropic.com/v1/models?"))
        self.assertEqual(a.get_header("X-api-key"), KLUCZ)
        self.assertEqual(a.get_header("Anthropic-version"), ma.WERSJA_KATALOGU)
        self.assertIn("after_id=claude-1", b.full_url)

    def test_domyslny_model_w_zapytaniu_jest_pierwszy_z_katalogu_klucza(self):
        odpowiedz = {"content": [{"type": "text", "text": "OK"}], "model": "model-z-odpowiedzi"}
        r = rodzaj("domyslny")
        with (
            mock.patch.dict(os.environ, {"K": KLUCZ}),
            mock.patch.object(ma, "lista_modeli", return_value=(("model-z-listy", "Model"),)) as lista,
            mock.patch.object(ma, "_wyslij", return_value=odpowiedz) as wyslij,
            mock.patch.object(ma, "koszt_usd", return_value=0),
        ):
            self.assertEqual(ma.zapytaj("s", "t", "default", "", 1, r, None, klucz_spec="env:K"), "OK")
        lista.assert_called_once_with(KLUCZ)
        self.assertEqual(wyslij.call_args.args[1]["model"], "model-z-listy")
        self.assertEqual(model_koszty.RODZAJE[r]["model"], "model-z-odpowiedzi")


class TestZapytaj(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"K": KLUCZ})
        p.start()
        self.addCleanup(p.stop)

    def test_naglowki_model_tekst_i_koszt(self):
        r = rodzaj("ok")
        with mock.patch.object(
            ma.urllib.request, "urlopen", return_value=odpowiedz_api()
        ) as u:
            tekst = ma.zapytaj(
                "system",
                "treść",
                "claude-sonnet-5-5",
                "medium",
                2,
                r,
                None,
                30,
                "env:K",
            )
        self.assertEqual(tekst, '{"ok": 1}')
        req = u.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(req.get_header("X-api-key"), KLUCZ)
        self.assertEqual(req.get_header("Anthropic-version"), "2023-06-01")
        cialo = json.loads(req.data)
        self.assertEqual(cialo["model"], "claude-sonnet-5-5")
        # Pamięć podręczna promptu: punkt zapisu na bloku systemu (dokumentacja, „explicit breakpoints”).
        self.assertEqual(
            cialo["system"],
            [{"type": "text", "text": "system", "cache_control": {"type": "ephemeral"}}],
        )
        self.assertNotIn("cache_control", cialo)
        self.assertEqual(cialo["messages"], [{"role": "user", "content": "treść"}])
        self.assertEqual(cialo["output_config"], {"effort": "medium"})
        self.assertEqual(u.call_args.kwargs["timeout"], 30)
        # Sonnet 5.5: 2 USD wejście, 10 USD wyjście za milion tokenów.
        self.assertAlmostEqual(
            model_koszty.RODZAJE[r]["usd"], (1000 * 2 + 500 * 10) / 1e6
        )
        self.assertEqual(
            (model_koszty.RODZAJE[r]["we"], model_koszty.RODZAJE[r]["wy"]), (1000, 500)
        )

    def test_ponowienie_przy_529(self):
        odp = [blad_http(529, "overloaded"), odpowiedz_api("{}")]
        with (
            mock.patch.object(ma.urllib.request, "urlopen", side_effect=odp) as u,
            mock.patch.object(ma.time, "sleep") as spij,
        ):
            self.assertEqual(
                ma.zapytaj(
                    "s",
                    "t",
                    "claude-opus-5-5",
                    "low",
                    3,
                    rodzaj("529"),
                    None,
                    5,
                    "env:K",
                ),
                "{}",
            )
        self.assertEqual(u.call_count, 2)
        spij.assert_called_once_with(8)

    def test_401_bez_ponowien(self):
        with mock.patch.object(
            ma.urllib.request, "urlopen", side_effect=blad_http(401)
        ) as u:
            with self.assertRaises(ma.BladModelu):
                ma.zapytaj(
                    "s",
                    "t",
                    "claude-opus-5-5",
                    "low",
                    4,
                    rodzaj("401"),
                    None,
                    5,
                    "env:K",
                )
        self.assertEqual(u.call_count, 1)

    def test_obciecie_na_max_tokens_to_blad(self):
        with mock.patch.object(
            ma.urllib.request, "urlopen", return_value=odpowiedz_api(powod="max_tokens")
        ):
            with self.assertRaises(ma.BladModelu):
                ma.zapytaj(
                    "s",
                    "t",
                    "claude-opus-5-5",
                    "low",
                    1,
                    rodzaj("max"),
                    None,
                    5,
                    "env:K",
                )

    def test_model_spoza_cennika_koszt_zero_i_ostrzezenie(self):
        bufor = io.StringIO()
        r = rodzaj("cennik")
        with (
            mock.patch.object(
                ma.urllib.request, "urlopen", return_value=odpowiedz_api()
            ),
            contextlib.redirect_stderr(bufor),
        ):
            ma.zapytaj("s", "t", "model-nieznany", "low", 1, r, None, 5, "env:K")
        self.assertEqual(model_koszty.RODZAJE[r]["usd"], 0.0)
        self.assertIn("spoza cennika", bufor.getvalue())


@dataclass
class _Wynik:
    subtype: str = "success"
    is_error: bool = False
    result: str = "gotowe"
    usage: dict = None
    total_cost_usd: float = 0.42
    api_error_status: int = None


def atrapa_sdk(wynik):
    """Moduł udający claude_agent_sdk: zapisuje opcje, oddaje jeden ResultMessage."""
    sdk = types.ModuleType("claude_agent_sdk")
    sdk.wywolania = []

    class ClaudeAgentOptions:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    @dataclass
    class AssistantMessage:
        model: str

    sdk.AssistantMessage = AssistantMessage

    async def query(prompt, options):
        sdk.wywolania.append((prompt, options))
        yield AssistantMessage("model-z-wiadomosci")
        yield wynik

    sdk.ClaudeAgentOptions, sdk.ResultMessage, sdk.query = (
        ClaudeAgentOptions,
        _Wynik,
        query,
    )
    return sdk


class TestAgent(unittest.TestCase):
    def test_srodowisko_bez_abonamentu_i_koszt(self):
        sdk = atrapa_sdk(_Wynik(usage={"input_tokens": 10, "output_tokens": 5}))
        r = rodzaj("agent")
        env = {
            "K": KLUCZ,
            "CLAUDE_CODE_OAUTH_TOKEN": "abonament",
            "ANTHROPIC_AUTH_TOKEN": "brama",
        }
        with (
            mock.patch.dict(sys.modules, {"claude_agent_sdk": sdk}),
            mock.patch.dict(os.environ, env),
        ):
            tekst = ma.agent(
                "zadanie",
                "Bash",
                "claude-sonnet-5-5",
                "high",
                "/tmp",
                60,
                r,
                None,
                dozwolone="Bash(python3 x.py:*)",
                klucz_spec="env:K",
            )
            prompt, opcje = sdk.wywolania[0]
            # SDK nakłada `env` na odziedziczone środowisko: tak samo składamy je tutaj.
            proces = {**os.environ, **opcje.env}
        self.assertEqual(tekst, "gotowe")
        self.assertIn("cv_match_narzedzia", prompt)
        self.assertEqual(proces["ANTHROPIC_API_KEY"], KLUCZ)
        self.assertFalse(proces.get("CLAUDE_CODE_OAUTH_TOKEN"))
        self.assertFalse(proces.get("ANTHROPIC_AUTH_TOKEN"))
        self.assertEqual((opcje.model, opcje.effort), ("claude-sonnet-5-5", "high"))
        self.assertNotEqual(opcje.cwd, "/tmp")
        self.assertEqual(set(opcje.mcp_servers), {"cv_match_narzedzia"})
        self.assertTrue(opcje.strict_mcp_config)
        self.assertEqual(
            (opcje.tools, opcje.allowed_tools), ([], ["mcp__cv_match_narzedzia__bash"])
        )
        self.assertEqual(
            (opcje.permission_mode, opcje.setting_sources), ("dontAsk", [])
        )
        self.assertIn("no-session-persistence", opcje.extra_args)
        self.assertEqual(
            json.loads(opcje.settings), {"disableAllHooks": True, "disableClaudeAiConnectors": True}
        )
        self.assertAlmostEqual(model_koszty.RODZAJE[r]["usd"], 0.42)
        self.assertEqual(model_koszty.RODZAJE[r]["we"], 10)

    def test_blad_wyniku_to_bladmodelu_z_kosztem(self):
        sdk = atrapa_sdk(_Wynik(subtype="error_max_turns", is_error=True, result=""))
        r = rodzaj("agent-blad")
        with (
            mock.patch.dict(sys.modules, {"claude_agent_sdk": sdk}),
            mock.patch.dict(os.environ, {"K": KLUCZ}),
        ):
            with self.assertRaises(ma.BladModelu):
                ma.agent(
                    "z",
                    "",
                    "claude-sonnet-5-5",
                    "low",
                    None,
                    60,
                    r,
                    None,
                    klucz_spec="env:K",
                )
        self.assertEqual(model_koszty.RODZAJE[r]["bledy"], 1)
        self.assertAlmostEqual(model_koszty.RODZAJE[r]["usd"], 0.42)

    def test_wynik_agenta_bez_klucza(self):
        sdk = atrapa_sdk(_Wynik(result=f"środowisko: ANTHROPIC_API_KEY={KLUCZ}"))
        with (
            mock.patch.dict(sys.modules, {"claude_agent_sdk": sdk}),
            mock.patch.dict(os.environ, {"K": KLUCZ}),
        ):
            tekst = ma.agent(
                "z",
                "",
                "claude-sonnet-5-5",
                "low",
                None,
                60,
                rodzaj("maska"),
                None,
                klucz_spec="env:K",
            )
        self.assertNotIn(KLUCZ, tekst)
        self.assertIn("***", tekst)

    def test_srodowisko_agenta_czysci_sekrety_podprocesow(self):
        env = ma.srodowisko_agenta(KLUCZ)
        self.assertEqual(env["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"], "1")

    def test_brak_pakietu(self):
        with mock.patch.dict(sys.modules, {"claude_agent_sdk": None}):
            with self.assertRaises(ma.BladModelu) as c:
                ma.agent(
                    "z",
                    "",
                    "m",
                    "low",
                    None,
                    60,
                    rodzaj("brak"),
                    None,
                    klucz_spec="env:K",
                )
        self.assertIn("pip install", str(c.exception))


class TestPodpiecie(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        env = {k_: v for k_, v in os.environ.items() if k_ != mp.ZMIENNA}
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(mu.skonfiguruj, None)

    def test_modele_toml_api_trafia_do_dostawcy_api(self):
        (self.d / "modele.toml").write_text(
            '[model]\ndostawca = "api"\nmodel = "claude-sonnet-5-5"\nklucz = "keychain:x"\n',
            encoding="utf-8",
        )
        mu.skonfiguruj_z_plikow({}, str(self.d))
        self.assertEqual(
            (model.USTAWIENIA["dostawca"], model.USTAWIENIA["klucz"]),
            ("api", "keychain:x"),
        )
        w = types.SimpleNamespace(returncode=0, stdout=KLUCZ)
        with (
            mock.patch.object(ma.subprocess, "run", return_value=w) as run,
            mock.patch.object(
                ma.urllib.request, "urlopen", return_value=odpowiedz_api("{}")
            ) as u,
        ):
            self.assertEqual(
                model.zapytaj_model("sys", "treść", rodzaj=rodzaj("brama")), "{}"
            )
        self.assertEqual(run.call_args.args[0][-2:], ["x", "-w"])
        cialo = json.loads(u.call_args.args[0].data)
        self.assertEqual(cialo["model"], "claude-sonnet-5-5")
        tekst_systemu = cialo["system"][0]["text"]
        self.assertTrue(
            tekst_systemu.startswith("sys") and tekst_systemu.endswith(model.SUFIKS_JSON)
        )

    def test_api_bez_klucza_to_blad_konfiguracji(self):
        with self.assertRaises(SystemExit) as c:
            mu.skonfiguruj({"dostawca": "api"})
        self.assertIn("klucz", str(c.exception))
        (self.d / "modele.toml").write_text(
            '[model]\ndostawca = "api"\nmodel = "m"\n', encoding="utf-8"
        )
        with self.assertRaises(SystemExit):
            mu.skonfiguruj_z_plikow({}, str(self.d))

    def test_klucz_idzie_przez_konfiguracje_automatu_do_bramy(self):
        (self.d / "modele.toml").write_text(
            '[model]\ndostawca = "api"\nmodel = "m"\nklucz = "env:K"\n',
            encoding="utf-8",
        )
        modele = k.modele_z_pliku(self.d, ("cv",))
        self.assertEqual((modele["dostawca"], modele["klucz"]), ("api", "env:K"))
        atrapa = types.SimpleNamespace(BladModelu=ma.BladModelu, RODZAJE={})
        atrapa.skonfiguruj = lambda u: setattr(atrapa, "ust", u)
        Brama({"modele": modele}, model=atrapa)
        self.assertEqual(
            atrapa.ust, {"dostawca": "api", "wysilek": "medium", "klucz": "env:K", "cache_promptow": True}
        )

    def test_jedna_klasa_bledu(self):
        self.assertIs(model.BladModelu, ma.BladModelu)
        self.assertEqual(model.DOSTAWCY, ("claude-cli", "api", "chatgpt", "openai", "ollama"))


if __name__ == "__main__":
    unittest.main()
