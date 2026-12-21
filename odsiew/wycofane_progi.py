"""Zgodność ze starymi konfiguracjami kont po wycofaniu limitów tekstu."""

import sys
from functools import lru_cache


@lru_cache(maxsize=None)
def _ostrzez(klucz):
    print(f"OSTRZEŻENIE: {klucz} jest wycofany i nie ogranicza tekstu ofert.", file=sys.stderr)


def pomin_limity_tekstu(dane):
    sekcje = [("progi", dane.get("progi"))]
    sekcje.extend((f"progi_portali.{nazwa}", progi)
                  for nazwa, progi in (dane.get("progi_portali") or {}).items())
    for nazwa, progi in sekcje:
        if isinstance(progi, dict):
            for klucz in ("limit_zapisanego_opisu", "limit_desc_do_modelu"):
                if klucz in progi:
                    del progi[klucz]
                    _ostrzez(f"{nazwa}.{klucz}")
