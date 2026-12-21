"""Pętla Anthropic Messages z punktami pamięci i wyłącznie przyznanymi narzędziami MCP."""

from automat.cykl_pula_modelu import LimitDostawcy

import os
import subprocess
import time
from hashlib import sha256

import model_api as api
import model_koszty
import model_mcp
from model_pamiec import bloki_systemu


def agent_messages(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, **kw):
    """Przebieg z jawnymi punktami pamięci. Wyniki MCP dziedziczą ograniczenia CLI."""
    klucz = api.odczytaj_klucz(kw.get("klucz_spec", ""))
    model = api._model_api(model, klucz)
    start = time.monotonic()
    limit = timeout

    def pozostalo():
        if limit is None:
            return None
        sekundy = limit - (time.monotonic() - start)
        if sekundy <= 0:
            raise TimeoutError
        return sekundy

    def wyslij(cialo):
        try:
            return api._wyslij(klucz, cialo, pozostalo())
        except api._Ponow as e:
            przerwa = max(8, e.czekaj)
            reszta = pozostalo()
            if reszta is not None and przerwa >= reszta:
                raise
            time.sleep(przerwa)
            return api._wyslij(klucz, cialo, pozostalo())

    # Narzędzie dostaje ten sam zakres plików i komend co w CLI oraz opuszcza proces z kluczem.
    env = {k: v for k, v in os.environ.items() if klucz not in v}
    env.update(api.srodowisko_agenta(""))
    env_narzedzi = {k: v for k, v in (kw.get("env") or {}).items() if klucz not in str(v)}
    wiadomosci = [{"role": "user", "content": zadanie.tresc}]
    ttl = "5m" if kw.get("cache_promptow", True) else None
    cialo = {
        "model": model, "max_tokens": api.MAX_TOKENS, "messages": wiadomosci,
        "system": bloki_systemu("", zadanie.bloki, ttl),
    }
    if ttl:
        cialo["cache_control"] = {"type": "ephemeral"}
    if wysilek:
        cialo["output_config"] = {"effort": wysilek}

    widziane_wyniki = {}
    try:
        with model_mcp.sesja(narzedzia, kw.get("dozwolone"), katalog, env_narzedzi) as (_, serwery, _):
            serwer = serwery.get(model_mcp.NAZWA)
            if serwer:
                spec = model_mcp.wywolaj(serwer, "tools/list", {}, env, pozostalo())
                cialo["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
                cialo["tools"] = [
                    {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
                    for t in spec["tools"]
                ]
            while True:
                od = time.monotonic()
                odp = wyslij(cialo)
                bloki = odp.get("content") or []
                uzycie = odp.get("usage") or {}
                powod = odp.get("stop_reason")
                tekst = "".join(b.get("text", "") for b in bloki if b["type"] == "text").strip()
                czy_narzedzia = powod == "tool_use" and serwer
                blad = not czy_narzedzia and (powod != "end_turn" or not tekst)
                wykonany = odp.get("model") or model
                model_koszty.zapisz(
                    rodzaj, {"usage": uzycie, "total_cost_usd": api.koszt_usd(wykonany, uzycie)},
                    time.monotonic() - od, blad, model=wykonany,
                )
                if blad:
                    raise api.BladModelu(f"agent api bez odpowiedzi ({powod})")
                if not czy_narzedzia:
                    return api._bez_klucza(tekst, klucz)
                wyniki = []
                for blok in bloki:
                    if blok["type"] != "tool_use":
                        continue
                    wynik = model_mcp.wywolaj(
                        serwer, "tools/call", {"name": blok["name"], "arguments": blok["input"]},
                        env, pozostalo(),
                    )
                    tresc = wynik["content"][0]["text"]
                    # MCP nadaje ramce losowy identyfikator. Klucz porównania obejmuje dane
                    # wewnątrz niej, a wiadomości już wysłane do modelu pozostają nietknięte.
                    dane = tresc.partition("\n")[2].rpartition("\n")[0]
                    skrot = sha256(dane.encode()).digest()
                    wczesniejszy = widziane_wyniki.setdefault(skrot, blok["id"])
                    if wczesniejszy != blok["id"]:
                        tresc = f"Wynik identyczny z poprzednim wynikiem narzędzia {wczesniejszy}."
                    wyniki.append({
                        "type": "tool_result", "tool_use_id": blok["id"],
                        "content": [{"type": "text", "text": tresc}], "is_error": wynik["isError"],
                    })
                if not wyniki:
                    raise api.BladModelu("agent api nie podał wywołania narzędzia")
                wiadomosci.extend(({"role": "assistant", "content": bloki}, {"role": "user", "content": wyniki}))
    except (LimitDostawcy, api.CzekaNaLimit):
        raise
    except Exception as e:
        opis = (
            f"agent api przekroczył limit czasu{f' {limit}s' if limit is not None else ''}"
            if isinstance(e, (TimeoutError, subprocess.TimeoutExpired))
            else f"agent api: {api._bez_klucza(e, klucz)[:160]}"
        )
        if log:
            log(opis)
        raise api.BladModelu(opis) from None
