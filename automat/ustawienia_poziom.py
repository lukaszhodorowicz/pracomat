"""Blokada poziomu 2 w ustawieniach: zapis „Poziom samodzielności = 2” jest odrzucony, gdy baza faktów nie jest gotowa.

Poziom 2 to CV pisane bez człowieka, więc wymaga zielonego Rdzenia i Granic bazy (`baza_gotowosc`). Odrzucenie niesie to samo
zdanie, które widać na pasku gotowości. Sprawdzana jest tylko zmiana na 2: zapis innych ustawień przy już ustawionym poziomie 2
(wartość bez zmiany) niczego nie blokuje.
"""

from __future__ import annotations

from automat import baza_gotowosc as bg
from automat import ustawienia_klucze as uk

NAZWA = "poziom"
POZIOM_Z_CV = 2


def blad_poziomu(zmiany: dict, kon) -> dict:
    """{„poziom”: zdanie} gdy `zmiany` (z `ustawienia_schemat.zbierz_zmiany`) ustawiają poziom 2 przy bazie niegotowej; inaczej {}."""
    k = uk.po_nazwie().get(NAZWA)
    if k is None or (zmiany.get(k.plik) or {}).get(k.sciezka) != POZIOM_Z_CV:
        return {}
    zdanie = bg.blokada_poziomu_2(kon)
    return {NAZWA: zdanie} if zdanie else {}
