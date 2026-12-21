"""Punkty pamięci podręcznej dla Anthropic Messages API."""

from model_prompt import bloki_prefiksu


def ttl_etapu(rodzaj):
    """Wspólne CV odsiewu wraca w wielu paczkach i późniejszych ocenach."""
    return "1h" if rodzaj.partition("#")[0] == "triaz" else "5m"


def _punkt(ttl):
    return {"type": "ephemeral", **({"ttl": "1h"} if ttl == "1h" else {})}


def wiadomosci_z_pamiecia(wiadomosci, ttl):
    """Zapisuje prefiks ogłoszenia i prefiks do końca historii przed bieżącym pytaniem."""
    if ttl is None:
        return list(wiadomosci)
    punkty = {0, len(wiadomosci) - 2}
    return [
        {
            "role": m["role"],
            "content": [{
                "type": "text",
                "text": m["content"],
                **({"cache_control": _punkt(ttl)} if i in punkty else {}),
            }],
        }
        for i, m in enumerate(wiadomosci)
    ]


def bloki_systemu(system, system_staly="", ttl="5m"):
    """Najpierw stałe bloki (maksymalnie dwa), potem instrukcja konkretnego kroku."""
    stale = bloki_prefiksu(system_staly)
    if ttl is None:
        return [{"type": "text", "text": tekst} for tekst in (*stale, system) if tekst]
    if not stale:
        return [{"type": "text", "text": system, "cache_control": _punkt(ttl)}] if system else []
    # Dłuższy TTL musi wystąpić przed krótszym. Ogłoszenie jest potrzebne tylko w obrębie oferty.
    bloki = [
        {"type": "text", "text": tekst, "cache_control": _punkt(ttl if i == 0 else "5m")}
        for i, tekst in enumerate(stale)
    ]
    return bloki + ([{"type": "text", "text": system}] if system else [])
