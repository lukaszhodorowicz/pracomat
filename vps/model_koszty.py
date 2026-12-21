"""Liczenie zużycia modelu w odsiewie cv-match: tokeny, koszt w USD, czas, liczba wywołań.

Używa tego wyłącznie brama `vps/model.py`. `UZYCIE` to suma biegu, `RODZAJE` podział na rodzaje
wywołań (triaz, ocena, zwiad, 3b, szkic); `pola_kosztow` daje pola do wiersza biegu w
`koszty.jsonl` (przedrostek `claude_`; osobno model prosty i model agenta), `linia_raportu` jedną linię do raportu biegu.
"""

from threading import Lock

from automat import slad

_POLA = (
    "wywolania",
    "bledy",
    "we",
    "we_cache_odczyt",
    "we_cache_zapis",
    "wy",
    "usd",
    "czas_s",
)
UZYCIE = {k: 0 for k in _POLA}
UZYCIE["usd"] = 0.0
UZYCIE["czas_s"] = 0.0
UZYCIE["odwroty"] = 0  # ile razy wołający przeszedł na zapasowy silnik (liczy wołający)
RODZAJE = {}
_ZAMEK = Lock()


def zapisz(rodzaj, odp, czas_s, blad, *, model="", model_sladu=None):
    """Dolicza jedno wywołanie (odpowiedź dostawcy w formacie claude-cli) do sumy i do rodzaju."""
    u = (odp or {}).get("usage") or {}
    wpis = {
        "wywolania": 1 if odp else 0,
        "bledy": 1 if blad else 0,
        "we": int(u.get("input_tokens") or 0),
        "we_cache_odczyt": int(u.get("cache_read_input_tokens") or 0),
        "we_cache_zapis": int(u.get("cache_creation_input_tokens") or 0),
        "wy": int(u.get("output_tokens") or 0),
        "usd": float((odp or {}).get("total_cost_usd") or 0.0),
        "czas_s": czas_s,
    }
    nazwy = set((odp or {}).get("modelUsage") or {})
    if model:
        nazwy.update(model.split("+"))
    if slad.aktywny():
        slad.model("+".join(sorted(nazwy)) if model_sladu is None else model_sladu,
                   tokeny_sladu(u) if u else None)
        if wpis["usd"]:
            slad.koszt_modelu(wpis["usd"])
    with _ZAMEK:
        r = RODZAJE.setdefault(rodzaj, {k: 0 for k in _POLA})
        if nazwy:
            r["model"] = "+".join(sorted(nazwy | set(filter(None, r.get("model", "").split("+")))))
        for k, v in wpis.items():
            UZYCIE[k] += v
            r[k] += v


def tokeny_sladu(usage):
    """Przekazuje Langfuse rozłączne liczniki i ich sumę."""
    mapowanie = {"input": "input_tokens", "output": "output_tokens",
                 "cache_read_input_tokens": "cache_read_input_tokens",
                 "cache_creation_input_tokens": "cache_creation_input_tokens"}
    if not isinstance(usage, dict):
        return {}
    tokeny = {k: usage[pole] for k, pole in mapowanie.items() if type(usage.get(pole)) is int}
    return {**tokeny, "total": sum(tokeny.values())} if tokeny else {}


def _zaokr(k, v):
    return round(v, 5) if k == "usd" else round(v, 1) if k == "czas_s" else v


def pola_kosztow(ust):
    """Pola do wiersza biegu w koszty.jsonl; `ust` to ustawienia bramy (dostawca, prosty, wysilek)."""
    p = {f"claude_{k}": _zaokr(k, v) for k, v in UZYCIE.items()}
    p["model_dostawca"] = ust["dostawca"]
    p["claude_model"] = f"{ust['prosty']}/{ust['wysilek']}"
    p["claude_model_agent"] = f"{ust['agent']}/{ust['wysilek']}"
    p["claude_rodzaje"] = {
        r: {k: _zaokr(k, v) for k, v in d.items()} for r, d in RODZAJE.items()
    }
    return p


def linia_raportu(ust):
    """Jedna linia do raportu biegu; pusta, gdy nie było wywołań."""
    u = UZYCIE
    if not (u["wywolania"] or u["bledy"] or u["odwroty"]):
        return ""
    wej = u["we"] + u["we_cache_odczyt"] + u["we_cache_zapis"]
    return (
        f"🔷 Model ({ust['dostawca']}, prosty {ust['prosty']}, agent {ust['agent']}, "
        f"wysiłek {ust['wysilek']}): "
        f"{u['wywolania']} wywołań, {u['bledy']} błędów, "
        f"{wej:,} tok. wej. (w tym z pamięci podręcznej {u['we_cache_odczyt']:,}) + "
        f"{u['wy']:,} tok. wyj. = {u['usd']:.4f} USD, {u['czas_s'] / 60:.1f} min"
        + (f"; odwrotów na DeepSeeka: {u['odwroty']}" if u["odwroty"] else "")
    )
