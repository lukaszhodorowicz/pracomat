"""Odczyt zdarzeń i identyfikatora modelu z wykonania Codex CLI."""
import json
import re

from automat import slad

_LOG_SESJI = "codex_core::session::session"
_MODEL_SESJI = re.compile(r"\bDEBUG\b.*? " + re.escape(_LOG_SESJI)
                         + r": Configuring session: model=([\w.-]+);")


def srodowisko(env):
    if slad.aktywny():
        return {**env, "RUST_LOG": f"warn,{_LOG_SESJI}=debug"}
    return env


def diagnostyka(stderr):
    """Oddziela identyfikator sesji od komunikatów błędów używanych przez bramę."""
    model = ""
    komunikaty = []
    for linia in (stderr or "").splitlines(keepends=True):
        trafienie = _MODEL_SESJI.search(linia)
        if trafienie:
            model = trafienie[1]
        elif not (f" {_LOG_SESJI}:" in linia and "DEBUG" in linia):
            komunikaty.append(linia)
    return model, "".join(komunikaty)


def zdarzenia(surowy: str, czy_odmowa_mcp) -> tuple:
    """(tekst, usage, błąd, model, odmowa MCP) ze strumienia JSONL `codex exec --json`."""
    tekst, usage, blad, ostatni_blad, model = "", None, "", "", ""
    odmowa_mcp = False
    for linia in (surowy or "").splitlines():
        try:
            z = json.loads(linia)
        except ValueError:
            continue
        if not isinstance(z, dict):
            continue
        typ = z.get("type")
        if typ in ("thread.started", "turn.started", "turn.completed"):
            nazwa = z.get("model")
            if isinstance(nazwa, str) and nazwa.strip():
                model = nazwa.strip()
        item = z.get("item") or {}
        if typ == "item.completed" and item.get("type") == "mcp_tool_call":
            with slad.obserwacja(item.get("tool") or "MCP", item.get("arguments"), typ="tool") as wezel:
                if wezel:
                    slad.dane(item.get("result") if item.get("error") is None else item["error"])
        if typ == "item.completed" and item.get("type") == "agent_message":
            tekst = str(item.get("text") or "")
        elif (
            typ == "item.completed" and item.get("type") == "mcp_tool_call"
            and item.get("server") == "cv_match_narzedzia" and item.get("status") == "failed"
        ):
            odmowa_mcp |= czy_odmowa_mcp(str((item.get("error") or {}).get("message") or ""))
        elif typ == "turn.completed":
            usage = z.get("usage") or {}
        elif typ == "turn.failed":
            blad = str((z.get("error") or {}).get("message") or "turn.failed")
        elif typ == "error":
            ostatni_blad = str(z.get("message") or "")
    return tekst.strip(), usage, blad or ostatni_blad, model, odmowa_mcp


def zuzycie(usage):
    """Zużycie w formacie `model_koszty.zapisz`; abonament nie ma ceny za pytanie, więc 0 USD."""
    if usage is None:
        return None
    we = int(usage.get("input_tokens") or 0)
    z_pamieci = int(usage.get("cached_input_tokens") or 0)
    return {
        "usage": {
            "input_tokens": max(0, we - z_pamieci),
            "cache_read_input_tokens": z_pamieci,
            "output_tokens": int(usage.get("output_tokens") or 0),
        },
        "total_cost_usd": 0.0,
    }
