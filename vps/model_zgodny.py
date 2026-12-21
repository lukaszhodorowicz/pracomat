"""Bezpośrednie połączenia Chat Completions z OpenAI oraz lokalnym Ollama."""

import json

import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from automat.cykl_pula_modelu import sprawdz_odmowe
from automat import slad

import model_koszty
import model_mcp
from model_api import BladModelu
from model_domyslny import DOMYSLNY, ModelKatalogu
from model_ustawienia import DOMYSLNY_ADRES_OLLAMA, adres_ollama

ADRES_OPENAI = "https://api.openai.com/v1/"


class _BezPrzekierowan(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class _Przejsciowy(BladModelu):
    pass


def _json(dostawca, klucz, zasob, timeout, cialo=None, *, ollama_url=""):
    naglowki = {"Content-Type": "application/json"}
    if dostawca == "openai":
        naglowki["Authorization"] = f"Bearer {klucz}"
    try:
        baza = adres_ollama(ollama_url or DOMYSLNY_ADRES_OLLAMA) + "/v1/" if dostawca == "ollama" else ADRES_OPENAI
    except ValueError as e:
        raise BladModelu(str(e)) from None
    zadanie = Request(
        baza + zasob,
        data=json.dumps(cialo).encode() if cialo is not None else None,
        headers=naglowki,
    )
    opcje = [ProxyHandler({})] if dostawca == "ollama" else []
    try:
        with build_opener(_BezPrzekierowan(), *opcje).open(zadanie, timeout=timeout) as odp:
            return json.load(odp)
    except HTTPError as e:
        if e.code == 429:
            sprawdz_odmowe(naglowki=e.headers, http_429=True, dostawca=dostawca)
        if e.code in (401, 403):
            raise BladModelu(f"{dostawca}: odrzucony klucz API") from None
        wyjatek = _Przejsciowy if e.code == 429 or e.code >= 500 else BladModelu
        raise wyjatek(f"{dostawca}: odpowiedź HTTP {e.code}") from None
    except (URLError, TimeoutError, OSError):
        raise _Przejsciowy(f"{dostawca}: brak połączenia") from None
    except ValueError:
        raise BladModelu(f"{dostawca}: nieczytelna odpowiedź") from None


def katalog(dostawca, klucz="", timeout=5, *, ollama_url=""):
    dane = _json(dostawca, klucz, "models", timeout, ollama_url=ollama_url)
    try:
        identyfikatory = sorted({m["id"] for m in dane["data"] if isinstance(m.get("id"), str)})
    except (TypeError, KeyError, AttributeError):
        raise BladModelu(f"{dostawca}: nieczytelny katalog modeli") from None
    if dostawca == "openai":
        identyfikatory = [
            m for m in identyfikatory if m.startswith(("gpt-", "o3", "o4"))
            and not any(fragment in m for fragment in ("audio", "realtime", "transcribe", "tts", "image"))
        ]
    domyslny = next((m for m in ("gpt-4.1", "gpt-4o", *identyfikatory) if m in identyfikatory), "")
    return tuple(ModelKatalogu(m, m, (), polecany=m == domyslny) for m in identyfikatory)


def _model(dostawca, klucz, model, timeout, ollama_url):
    if model != DOMYSLNY:
        return model
    polecany = next((m.id for m in katalog(dostawca, klucz, timeout, ollama_url=ollama_url) if m.polecany), None)
    if not polecany:
        raise BladModelu(f"{dostawca}: brak dostępnych modeli")
    return polecany


@slad.wezel("API zgodne z OpenAI: wywołanie modelu", typ="generation", pomin=("klucz",))
def _tura(dostawca, klucz, model, cialo, timeout, rodzaj, ollama_url):
    from automat import limit_konta  # noqa: PLC0415 — limit_konta importuje model_api

    limit_konta.przed_wywolaniem(dostawca)
    start = time.monotonic()
    try:
        odp = _json(dostawca, klucz, "chat/completions", timeout, {"model": model, **cialo}, ollama_url=ollama_url)
        slad.dane(odp)
        wybor = odp["choices"][0]
        wiadomosc = wybor["message"]
        if wybor["finish_reason"] not in ("stop", "tool_calls"):
            raise BladModelu(f"{dostawca}: odpowiedź nie została ukończona")
        if not (wiadomosc.get("content") or wiadomosc.get("tool_calls")):
            raise BladModelu(f"{dostawca}: pusta odpowiedź")
    except (KeyError, TypeError, IndexError, AttributeError):
        raise BladModelu(f"{dostawca}: nieczytelna odpowiedź modelu") from None
    zuzycie = odp.get("usage") or {}
    cache = (zuzycie.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    uzycie = {
        "input_tokens": max(0, (zuzycie.get("prompt_tokens") or 0) - cache),
        "cache_read_input_tokens": cache,
        "output_tokens": zuzycie.get("completion_tokens") or 0,
    }
    model_koszty.zapisz(rodzaj, {"usage": uzycie}, time.monotonic() - start, False, model=model)
    return wiadomosc


def pytanie(dostawca, klucz, model, system, tresc, prob, timeout, rodzaj, *, ollama_url=""):
    for nr in range(max(prob, 1)):
        try:
            model = _model(dostawca, klucz, model, 5 if timeout is None else min(timeout, 5), ollama_url)
            wiadomosc = _tura(dostawca, klucz, model, {"messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": tresc},
            ]}, timeout, rodzaj, ollama_url)
            if not isinstance(wiadomosc.get("content"), str):
                raise BladModelu(f"{dostawca}: brak odpowiedzi tekstowej")
            return wiadomosc["content"]
        except _Przejsciowy:
            if nr + 1 >= max(prob, 1):
                raise
            time.sleep(min(2 ** nr, 8))
    raise BladModelu(f"{dostawca}: brak odpowiedzi")


def agent(dostawca, klucz, model, system, tresc, narzedzia, katalog_roboczy, timeout, rodzaj, *, dozwolone=None, env=None, ollama_url=""):
    koniec = None if timeout is None else time.monotonic() + timeout

    def pozostalo():
        if koniec is None:
            return None
        ile = koniec - time.monotonic()
        if ile <= 0:
            raise BladModelu(f"{dostawca}: agent przekroczył limit czasu")
        return ile

    reszta = pozostalo()
    model = _model(dostawca, klucz, model, 5 if reszta is None else min(reszta, 5), ollama_url)
    historia = [{"role": "system", "content": system}, {"role": "user", "content": tresc}]
    cialo = {"messages": historia}
    otoczenie = {k: v for k, v in os.environ.items() if not klucz or klucz not in v}
    env = {k: v for k, v in (env or {}).items() if not klucz or klucz not in str(v)}
    with model_mcp.sesja(narzedzia, dozwolone, katalog_roboczy, env) as (_, serwery, _):
        serwer = serwery.get(model_mcp.NAZWA)
        if serwer:
            spec = model_mcp.wywolaj(serwer, "tools/list", {}, otoczenie, pozostalo())
            cialo["tools"] = [
                {"type": "function", "function": {
                    "name": t["name"], "description": t["description"], "parameters": t["inputSchema"],
                }} for t in spec["tools"]
            ]
        while True:
            wiadomosc = _tura(dostawca, klucz, model, cialo, pozostalo(), rodzaj, ollama_url)
            wywolania = wiadomosc.get("tool_calls")
            if not wywolania:
                return wiadomosc["content"]
            if not serwer:
                raise BladModelu(f"{dostawca}: model zażądał narzędzia bez przydziału")
            historia.append({"role": "assistant", "content": wiadomosc.get("content"), "tool_calls": wywolania})
            for wywolanie in wywolania:
                funkcja = wywolanie["function"]
                try:
                    argumenty = json.loads(funkcja["arguments"])
                except (TypeError, ValueError):
                    raise BladModelu(f"{dostawca}: nieczytelne argumenty narzędzia") from None
                wynik = model_mcp.wywolaj(
                    serwer, "tools/call", {"name": funkcja["name"], "arguments": argumenty},
                    otoczenie, pozostalo(),
                )
                historia.append({"role": "tool", "tool_call_id": wywolanie["id"], "content": wynik["content"][0]["text"]})
