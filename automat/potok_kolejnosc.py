"""Kolejność pisania CV: decyzje właściciela przed wyborem automatu, dalej od najwyższego procentu."""

from __future__ import annotations

from automat import agent_tokeny, stan as st
from automat.kolejka_kryteria import ocena


def wybrane_z_procentem(stan: st.Stan) -> list[tuple[str, tuple[int, int], float]]:
    """(źródło decyzji, (tab, wiersz), procent) ofert WYBRANA: kliknięcia od najstarszego, potem od najwyższego procentu."""
    wybrane = list(reversed(stan.aplikacje(st.WYBRANA)))
    if not wybrane:
        return []
    kolejka = ((stan.ostatni_bieg() or {}).get("wynik") or {}).get("kolejka") or ()
    procenty = {(o["tab"], o["id"]): ocena(o) for o in kolejka}
    agenty = agent_tokeny.nazwy_agentow(stan)
    pozycje = []
    for a in wybrane:
        klucz = (a["tab"], a["wiersz"])
        start = stan.ostatnie_przejscie(*klucz, st.WYBRANA)
        pozycje.append((start["zrodlo"] if start else a["zrodlo"], klucz, procenty.get(klucz, -1.0)))

    def miejsce(p):
        return (0, 0.0) if agent_tokeny.czy_decyzja_wlasciciela(p[0], agenty=agenty) else (1, -p[2])

    return sorted(pozycje, key=miejsce)


def wybrane_po_kolei(stan: st.Stan) -> list[dict]:
    """Wiersze `aplikacje` ofert WYBRANA w kolejności pisania."""
    wiersze = {(a["tab"], a["wiersz"]): a for a in stan.aplikacje(st.WYBRANA)}
    return [wiersze[klucz] for _, klucz, _ in wybrane_z_procentem(stan) if klucz in wiersze]
