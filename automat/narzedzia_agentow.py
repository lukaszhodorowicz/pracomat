"""Spis narzędzi agentów modelu dla kroków potoku: ten sam moduł co `vps/model_narzedzia.py` (obok bramy modelu).

Każde wywołanie `brama.agent` bierze narzędzia i zgody stąd (`uprawnienia`), nigdzie indziej. Wolny `Bash`
oraz zapis bez zawężenia do teczki są w tym spisie niemożliwe.
"""

from __future__ import annotations

import sys
from pathlib import Path

_VPS = str(Path(__file__).resolve().parents[1] / "vps")
if _VPS not in sys.path:
    sys.path.insert(0, _VPS)

from model_narzedzia import (  # noqa: E402,F401
    SKRYPT_AGENTA_WYSYLKI,
    SKRYPT_CZYTAJ_STRONE,
    SKRYPT_SZUKAJ_FAKT,
    SPIS,
    SPIS_FUNKCYJNY,
    NiedozwoloneNarzedzia,
    Uprawnienia,
    narzedzia_funkcyjne,
    skrypt,
    sprawdz,
    uprawnienia,
    zgoda_skryptu,
    zgody,
)
