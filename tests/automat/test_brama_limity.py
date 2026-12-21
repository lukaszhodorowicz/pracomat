"""Testy przekazywania braku limitu i jawnego limitu czasu przez `Brama` i `vps/model.py` do dostawców."""

from __future__ import annotations

import asyncio
import io
import json
import subprocess
import sys
import types
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

import pytest

import pomoc
from automat import brama, kroki_modelu, weryfikacja
from automat.kroki_bramki import Kontekst
from automat.teczka import Pytania

sys.path.insert(0, str(pomoc.KORZEN / "vps"))
import model  # noqa: E402
import model_api  # noqa: E402
import model_codex  # noqa: E402
import model_codex_proces  # noqa: E402
import model_mcp  # noqa: E402
import model_zgodny  # noqa: E402
from model_prompt import ZadanieAgenta  # noqa: E402


def _kon(dostawca: str):
    k = pomoc.kon(2)
    k.dane["modele"]["dostawca"] = dostawca
    if dostawca in ("api", "openai"):
        k.dane["modele"]["klucz"] = "env:KLUCZ_TEST"
    return k


def _odp_http(dane: dict):
    bufor = io.BytesIO(json.dumps(dane).encode("utf-8"))
    odp = mock.MagicMock()
    odp.__enter__.return_value = bufor
    odp.__exit__.return_value = False
    return odp


class _FakeSDK:
    class ResultMessage:
        def __init__(self, result="OK"):
            self.result = result
            self.is_error = False
            self.subtype = "success"
            self.usage = {}
            self.total_cost_usd = 0.0

    class AssistantMessage:
        model = "claude-test"

    @staticmethod
    def ClaudeAgentOptions(**kw):
        return kw

    @classmethod
    async def query(cls, prompt, options):
        yield cls.ResultMessage("OK")


def _przechwyc_dostawce(stack: ExitStack, dostawca: str, tryb: str, odpowiedz: str = '{"ok": true}'):
    """Podstawia wyłącznie warstwę transportu dostawcy i zbiera przekazane wartości `timeout`."""
    limity = []
    stack.enter_context(mock.patch.dict("os.environ", {"KLUCZ_TEST": "tajny-klucz"}))
    stack.enter_context(mock.patch.object(brama.katalog_modeli.KATALOG, "pobierz", return_value=mock.Mock(model=lambda _: None)))

    if dostawca == "claude-cli":
        def fake_run(cmd, **kw):
            limity.append(kw["timeout"])
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": odpowiedz, "is_error": False}), "")

        stack.enter_context(mock.patch.object(model, "_sciezka_cli", return_value="claude"))
        stack.enter_context(mock.patch.object(model.subprocess, "run", side_effect=fake_run))
        return limity

    if dostawca == "chatgpt":
        def fake_wykonaj(cmd, **kw):
            limity.append(kw["timeout"])
            linia = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": odpowiedz}})
            return subprocess.CompletedProcess(cmd, 0, linia + "\n", "")

        stack.enter_context(mock.patch.object(model_codex, "sprawdz_logowanie"))
        stack.enter_context(mock.patch.object(model_codex, "sciezka_codex", return_value="codex"))
        stack.enter_context(mock.patch.object(model_codex_proces, "wykonaj", side_effect=fake_wykonaj))
        return limity

    if dostawca == "api" and tryb == "agent-sdk":
        prawdziwy_wait_for = asyncio.wait_for

        async def fake_wait_for(coro, timeout):
            limity.append(timeout)
            return await prawdziwy_wait_for(coro, timeout)

        stack.enter_context(mock.patch.dict(sys.modules, {"claude_agent_sdk": _FakeSDK}))
        stack.enter_context(mock.patch.object(asyncio, "wait_for", side_effect=fake_wait_for))
        return limity

    if dostawca == "api":
        def fake_urlopen(zadanie, timeout=None):
            limity.append(timeout)
            return _odp_http({
                "model": "claude-test",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": odpowiedz}],
                "usage": {},
            })

        def fake_mcp(serwer, metoda, params, env, timeout):
            limity.append(timeout)
            return {"tools": [{"name": "read", "description": "czytaj", "inputSchema": {"type": "object"}}]}

        stack.enter_context(mock.patch.object(model_api.urllib.request, "urlopen", side_effect=fake_urlopen))
        stack.enter_context(mock.patch.object(model_mcp, "wywolaj", side_effect=fake_mcp))
        return limity

    # openai / ollama
    class FakeOpener:
        def open(self, zadanie, timeout=None):
            limity.append(timeout)
            return _odp_http({
                "choices": [{"finish_reason": "stop", "message": {"content": odpowiedz}}],
                "usage": {},
            })

    stack.enter_context(mock.patch.object(model_zgodny, "build_opener", return_value=FakeOpener()))
    return limity


def _wywolaj_brame(b: brama.Brama, tryb: str, katalog: Path, timeout):
    if tryb == "zapytaj":
        return b.zapytaj("cv", "system", "treść", "model-test", timeout)
    zadanie = ZadanieAgenta(("prefiks",), "zadanie") if tryb == "agent-messages" else "zadanie"
    return b.agent("research", zadanie, "", "model-test", katalog, timeout)


PRZYPADKI_DOSTAWCOW = [
    ("claude-cli", "zapytaj"),
    ("claude-cli", "agent"),
    ("api", "zapytaj"),
    ("api", "agent-messages"),
    ("api", "agent-sdk"),
    ("chatgpt", "zapytaj"),
    ("chatgpt", "agent"),
    ("openai", "zapytaj"),
    ("openai", "agent"),
    ("ollama", "zapytaj"),
    ("ollama", "agent"),
]


@pytest.mark.parametrize(("dostawca", "tryb"), PRZYPADKI_DOSTAWCOW)
def test_brama_timeout_none_przekazuje_brak_limitu_do_dostawcy(tmp_path, dostawca, tryb):
    with ExitStack() as stack:
        limity = _przechwyc_dostawce(stack, dostawca, tryb)
        b = brama.Brama(_kon(dostawca), model=model)
        _wywolaj_brame(b, tryb, tmp_path, None)
    assert limity and all(limit is None for limit in limity)


@pytest.mark.parametrize(("dostawca", "tryb"), PRZYPADKI_DOSTAWCOW)
def test_brama_jawny_limit_dociera_bez_zmian_do_dostawcy(tmp_path, dostawca, tryb):
    with ExitStack() as stack:
        limity = _przechwyc_dostawce(stack, dostawca, tryb)
        b = brama.Brama(_kon(dostawca), model=model)
        _wywolaj_brame(b, tryb, tmp_path, 1234)
    assert len(limity) == 1
    if tryb in ("agent-messages",) or (dostawca in ("openai", "ollama") and tryb == "agent"):
        assert 1200 < limity[0] <= 1234
    else:
        assert limity == [1234]


@pytest.mark.parametrize(("dostawca", "tryb"), PRZYPADKI_DOSTAWCOW)
def test_bezposrednie_wywolanie_vps_model_bez_argumentu_zachowuje_domyslny_limit(tmp_path, dostawca, tryb):
    with ExitStack() as stack:
        limity = _przechwyc_dostawce(stack, dostawca, tryb)
        ust = {"dostawca": dostawca, "wysilek": "medium", "klucz": "env:KLUCZ_TEST" if dostawca in ("api", "openai") else ""}
        model.skonfiguruj(ust)
        if tryb == "zapytaj":
            model.zapytaj_model("system", "treść", model="model-test", prob=1)
            assert limity == [model.CZAS_MAX]
        else:
            zadanie = ZadanieAgenta(("prefiks",), "zadanie") if tryb == "agent-messages" else "zadanie"
            model.uruchom_agenta(zadanie, "", model="model-test", katalog=str(tmp_path))
            assert len(limity) == 1
            if tryb == "agent-messages" or dostawca in ("openai", "ollama"):
                assert 550 < limity[0] <= 600
            else:
                assert limity == [600]


def test_agent_messages_z_narzedziem_mcp_bez_limitu_przekazuje_none(tmp_path):
    """Pętla Messages bez limitu przekazuje `timeout=None` zarówno do API, jak i do narzędzia MCP."""
    limity_http, limity_mcp = [], []
    odpowiedzi = iter([
        {
            "model": "claude-test",
            "stop_reason": "tool_use",
            "content": [{"type": "tool_use", "id": "t1", "name": "read", "input": {"sciezka": "a.txt"}}],
            "usage": {},
        },
        {
            "model": "claude-test",
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "GOTOWE"}],
            "usage": {},
        },
    ])

    def fake_urlopen(zadanie, timeout=None):
        limity_http.append(timeout)
        return _odp_http(next(odpowiedzi))

    def fake_mcp(serwer, metoda, params, env, timeout):
        limity_mcp.append((metoda, timeout))
        if metoda == "tools/list":
            return {"tools": [{"name": "read", "description": "czytaj", "inputSchema": {"type": "object"}}]}
        return {"content": [{"text": "ramka\ntreść\nramka"}], "isError": False}

    with (
        mock.patch.dict("os.environ", {"KLUCZ_TEST": "tajny-klucz"}),
        mock.patch.object(brama.katalog_modeli.KATALOG, "pobierz", return_value=mock.Mock(model=lambda _: None)),
        mock.patch.object(model_api.urllib.request, "urlopen", side_effect=fake_urlopen),
        mock.patch.object(model_mcp, "wywolaj", side_effect=fake_mcp),
    ):
        b = brama.Brama(_kon("api"), model=model)
        tekst, _ = b.agent(
            "research", ZadanieAgenta(("prefiks",), "zadanie"), "Read", "model-test", tmp_path, None,
            dozwolone=(f"Read({tmp_path}/**)",),
        )
    assert tekst == "GOTOWE"
    assert limity_http == [None, None]
    assert limity_mcp == [("tools/list", None), ("tools/call", None)]


@pytest.mark.parametrize("dostawca", ("chatgpt", "claude-cli", "api"))
@pytest.mark.parametrize("wywolanie", ("zapytaj_json", "krok_research", "filtr_weryfikacji"))
def test_kroki_potoku_wysylaja_brak_limitu_przez_prawdziwa_brame(tmp_path, dostawca, wywolanie):
    """Wszystkie trzy wywołania modelu w potoku docierają do dostawcy z `timeout=None`."""
    kat = tmp_path / "teczka"
    kat.mkdir()
    (kat / "oferta.md").write_text("# Oferta\n", encoding="utf-8")
    (kat / "cv.html").write_text("<html>CV</html>", encoding="utf-8")
    dane_kat = tmp_path / "dane"
    (dane_kat / "baza-nowa").mkdir(parents=True)
    agenci_kat = tmp_path / "agenci"
    agenci_kat.mkdir()
    (agenci_kat / "cv-filtr-jasnosci.md").write_text("Instrukcja filtra.", encoding="utf-8")

    kon = _kon(dostawca)
    kon.dane["sciezki"]["dane"] = str(dane_kat)
    kon.dane["sciezki"]["agenci"] = str(agenci_kat)
    narz = types.SimpleNamespace(repo=pomoc.KORZEN, baza=lambda: "Baza faktów")

    odpowiedz = (
        '{"pole": "wartość"}'
        if wywolanie == "zapytaj_json"
        else ('Research gotowy.\n{"blokada": null}' if wywolanie == "krok_research" else "OK.\nWERDYKT: OK BEZ ZMIAN")
    )
    tryb = "zapytaj" if wywolanie == "zapytaj_json" else ("agent-messages" if dostawca == "api" else "agent")

    with ExitStack() as stack:
        limity = _przechwyc_dostawce(stack, dostawca, tryb, odpowiedz=odpowiedz)
        k = Kontekst(
            kon, None, narz, kat, Pytania(kat),
            {"tab": 625, "id": 1, "tytul": "T", "firma": "F", "url": "https://example.test/job"},
            brama=brama.Brama(kon, model=model),
        )
        k.dane["opis"] = "Opis oferty"
        if wywolanie == "zapytaj_json":
            wynik = kroki_modelu.zapytaj_json(k, "oferta", "sys", "treść", "cv", ("pole",))
            assert wynik == {"pole": "wartość"}
        elif wywolanie == "krok_research":
            (kat / "research-firmy.md").write_text("# Research\nFakt: https://example.test\n", encoding="utf-8")
            with mock.patch("automat.kanal_zrodla.ponow_po_researchu"):
                kroki_modelu.krok_research(k)
        else:
            werdykt, _, _ = weryfikacja._filtr(k, "cv-filtr-jasnosci", 1, [])
            assert werdykt == "OK"

    assert limity and all(limit is None for limit in limity)
