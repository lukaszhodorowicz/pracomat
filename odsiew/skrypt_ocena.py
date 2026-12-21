"""Wynik kroku odsiewu skryptem (D-2026-12-12-01): ocena jednego kryterium i najsilniejsza decyzja kroku.

Każdy krok odsiewu skryptem zwraca listę ocen {kryterium, decyzja, powod, cytat, krok}. Decyzje:
`odpada`, `do sprawdzenia` (człowiek dociąga treść), `do weryfikacji` (odrzucenie skryptu sprawdza model
na końcu, D-2026-12-12-02), `nie wiem` (rozstrzyga model) i `przechodzi`. Wynik kroku to najsilniejsza
decyzja w kolejności odpada > do sprawdzenia > do weryfikacji > nie wiem > przechodzi, jak w prototypie ofert.
"""

from automat import slad

ODPADA = "odpada"
DO_SPRAWDZENIA = "do sprawdzenia"
DO_WERYFIKACJI = "do weryfikacji"
NIE_WIEM = "nie wiem"
PRZECHODZI = "przechodzi"
SILA = (ODPADA, DO_SPRAWDZENIA, DO_WERYFIKACJI, NIE_WIEM, PRZECHODZI)


def ocena(kryterium, decyzja, powod, cytat="", *, krok=1):
    """Ocena jednego kryterium w jednolitym formacie wyniku kroku."""
    if decyzja not in SILA:
        raise ValueError(f"nieznana decyzja odsiewu skryptem: {decyzja!r}")
    return {"kryterium": kryterium, "decyzja": decyzja, "powod": powod, "cytat": cytat, "krok": krok}


def wynik_kroku(oceny):
    """Najsilniejsza decyzja spośród ocen kroku; krok bez ocen przepuszcza ofertę."""
    return min((o["decyzja"] for o in oceny), key=SILA.index, default=PRZECHODZI)


def decyzja_porownania(o):
    """Decyzja samego skryptu: przy odrzuceniu skierowanym do weryfikacji modelem pole `decyzja_skryptu`."""
    return o.get("decyzja_skryptu") or o["decyzja"]


def do_sladu(o, regula, **dodatki):
    """Zapisuje w bieżącym węźle śladu decyzję, powód i regułę z ustawień (D-2026-12-11-05); zwraca ocenę."""
    slad.dane({"decyzja": o["decyzja"], "powód": o["powod"], "reguła": regula, **dodatki})
    return o
