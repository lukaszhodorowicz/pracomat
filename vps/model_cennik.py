"""Cennik modeli Anthropic i koszt jednego wywołania w USD z pól `usage` odpowiedzi.

Wydzielone z `vps/model_api.py` (limit 300 linii na plik); `model_api` re-eksportuje `koszt_usd`
i `CENNIK`, więc wołający kod się nie zmienia.
"""

import sys

# Cennik USD za milion tokenów, stan 06.11.2026, źródło:
# https://platform.claude.com/docs/en/about-claude/pricing (tabela „Model pricing”).
# Kolejno: wejście, zapis pamięci podręcznej 5 min, zapis 1 h, trafienie w pamięć, wyjście.
# Haiku 5.5 ma wyższe stawki dla promptów ponad 100 000 tokenów (CENNIK_DLUGI).
CENNIK_DATA = "2026-11-06"
CENNIK = {
    "claude-fable-5-1": (10, 12.5, 20, 0.25, 50),
    "claude-fable-5": (10, 12.5, 20, 1, 50),
    "claude-opus-5-5": (4, 5, 8, 0.2, 20),
    "claude-opus-5": (5, 6.25, 10, 0.5, 25),
    "claude-sonnet-5-5": (2, 2.5, 4, 0.1, 10),
    "claude-sonnet-5": (2, 2.5, 4, 0.2, 10),
    "claude-haiku-5-5": (0.1, 0.125, 0.2, 0.01, 0.5),
    "claude-haiku-4-5": (1, 1.25, 2, 0.1, 5),
}
CENNIK_DLUGI = {"claude-haiku-5-5": (100_000, (0.5, 0.625, 1, 0.05, 2.5))}


def koszt_usd(model, usage):
    """Koszt wywołania w USD z tokenów i CENNIK; model spoza cennika to 0 i ostrzeżenie na stderr."""
    c = CENNIK.get(model)
    if c is None:
        print(
            f"OSTRZEŻENIE: model {model!r} spoza cennika (stan {CENNIK_DATA}), koszt liczony jako 0",
            file=sys.stderr,
        )
        return 0.0
    usage = usage or {}
    u = {k: v for k, v in usage.items() if isinstance(v, (int, float))}
    zapis = int(u.get("cache_creation_input_tokens", 0))
    z1h = int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
    z1h = min(z1h, zapis)
    tok = [u.get("input_tokens", 0), zapis - z1h, z1h]
    tok += [u.get("cache_read_input_tokens", 0), u.get("output_tokens", 0)]
    prog, dlugi = CENNIK_DLUGI.get(model, (None, None))
    if prog is not None and tok[0] + sum(tok[1:4]) > prog:
        c = dlugi
    return sum(t * cena for t, cena in zip(tok, c)) / 1_000_000
