"""Czy ogłoszenie wygasło: jedno miejsce dla ekranu Dziś (znaczek, brak zachęty do pisania CV, koniec listy).

Nie sprawdza sieci. Korzysta z wyników, które już zostawił istniejący krok żywotności (`automat/zywotnosc_ogloszenia.py`):
werdykt MARTWA w teczce oferty (404 albo znacznik „wygasło” na stronie) oraz powód zatrzymania zapisany po takim wyniku.
"""

from __future__ import annotations

from automat import zywotnosc_ogloszenia as zo
from automat.strona_slowa import zdanie_zdjetego_ogloszenia

ZNACZEK = "Ogłoszenie wygasło"
ZDANIE = "Strona ogłoszenia już nie działa albo mówi, że oferta wygasła, więc nie warto pisać CV."


def cytat_wygasniecia(o: dict) -> str:
    """Cytat ze strony ogłoszenia, jeśli oferta wygasła; pusty tekst, gdy nic o tym nie wiadomo."""
    cytat = zo.wygaslo_w_teczce(o.get("teczka"))
    if cytat:
        return cytat
    powod = " ".join(str((o.get("aplikacja") or {}).get("powod") or "").split())
    if zdanie_zdjetego_ogloszenia(powod) or powod.lower().startswith("rola wygasła"):
        return powod
    return ""


def wygaslo(o: dict) -> bool:
    """Czy dla oferty jest zapisany dowód wygaśnięcia ogłoszenia."""
    return bool(cytat_wygasniecia(o))
