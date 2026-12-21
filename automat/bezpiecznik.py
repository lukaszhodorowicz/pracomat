"""Bezpiecznik serwera przed startem oferty lub biegu.

Potok i kroki odsiewu startują tylko przy `MemAvailable` co najmniej `potok.min_wolna_pamiec_mb`
i obciążeniu z ostatniej minuty najwyżej `potok.max_obciazenie`. Inaczej praca czeka, a strona pokazuje powód.
"""

from __future__ import annotations

import os
from pathlib import Path

MEMINFO = Path("/proc/meminfo")


def wolna_pamiec_mb(meminfo: Path = MEMINFO) -> int | None:
    """`MemAvailable` z /proc/meminfo w MB; None, gdy pliku nie ma (Mac, Windows)."""
    try:
        for linia in meminfo.read_text(encoding="ascii").splitlines():
            if linia.startswith("MemAvailable:"):
                return int(linia.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def obciazenie() -> float:
    """Średnie obciążenie z ostatniej minuty; 0.0, gdy system go nie podaje (Windows)."""
    try:
        return os.getloadavg()[0]
    except (AttributeError, OSError):
        return 0.0


def sprawdz(potok: dict, pamiec=None, load=None) -> str:
    """Pusty tekst, gdy można startować; inaczej powód „czeka: serwer zajęty (…)”.

    `pamiec` i `load` podmieniane w testach; brak odczytu pamięci (Mac, Windows) nie blokuje startu.
    """
    mb = wolna_pamiec_mb() if pamiec is None else pamiec
    obc = obciazenie() if load is None else load
    prog_mb = int(potok["min_wolna_pamiec_mb"])
    prog_obc = float(potok["max_obciazenie"])
    braki = []
    if mb is not None and mb < prog_mb:
        braki.append(f"wolna pamięć {mb} MB < {prog_mb} MB")
    if obc > prog_obc:
        braki.append(f"obciążenie {obc:.1f} > {prog_obc:g}")
    return f"czeka: serwer zajęty ({'; '.join(braki)})" if braki else ""
