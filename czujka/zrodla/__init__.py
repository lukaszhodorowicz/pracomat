"""Rejestr portali czujki: nazwa → moduł z funkcją `zbierz(kontekst) -> Wynik`, kolejność zbierania i podział na grupy.

Kolejność agregatorów jest kolejnością z węzła n8n; wspólny filtr i dedup (tytuł + firma) idą w tej kolejności, więc
pierwszy portal wygrywa. LinkedIn i pracuj.pl mają własne filtry w module, remoterocketship również (własny dedup).
"""

from __future__ import annotations

from czujka.zrodla import (
    euremotejobs,
    himalayas,
    jobicy,
    justjoin,
    linkedin,
    n8n_zlecenia,
    nofluffjobs,
    pracuj,
    remoteok,
    remoterocketship,
    rocketjobs,
    weworkremotely,
    workingnomads,
)

# Agregatory poddawane wspólnemu filtrowi (kolejność z n8n); zlecenia n8n omijają go (brak `meta`).
AGREGATORY = {
    "himalayas": himalayas, "jobicy": jobicy, "remoteok": remoteok, "nofluffjobs": nofluffjobs,
    "justjoin": justjoin, "rocketjobs": rocketjobs, "weworkremotely": weworkremotely,
    "workingnomads": workingnomads, "n8n_zlecenia": n8n_zlecenia, "euremotejobs": euremotejobs,
}  # fmt: skip
PORTALE = {"linkedin": linkedin, "pracuj": pracuj, **AGREGATORY, "remoterocketship": remoterocketship}
