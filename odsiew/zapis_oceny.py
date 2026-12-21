"""Zapis wyniku oceny dopasowania z ponownym odczytem wiersza pod wspólnym zamkiem równoległego cyklu.

Krok kanału, krok oceny i drugie sprawdzenie zapisują tę samą kolumnę `Powód odsiewu`. Odczyt bieżącego wiersza,
sprawdzenie stanu oferty i zapis odbywają się pod jednym zamkiem, żeby żaden krok nie nadpisał zmiany innego.
"""

from __future__ import annotations

from contextlib import nullcontext

from odsiew import dopasowanie_magazyn as dop_zapis
from odsiew.nieocenione import nieoceniona

ZAPISANA = "zapisana"
POMINIETA = "pominieta"
ODRZUCONA = "odrzucona"


def zamek_lub_nic(zamek):
    """Zwraca zamek albo pusty kontekst dla kroków uruchamianych osobno."""
    return nullcontext() if zamek is None else zamek


def zapisz_ocene(magazyn, tab: int, wiersz: dict, wynik: dict, tekst: str, *, zamek=None, dopisz_powod=None) -> str:
    """Zapisuje ocenę oferty i zwraca `zapisana`, `pominieta` (zapis pominięty) albo `odrzucona` (oferta ma już status).

    Pod zamkiem czyta bieżący wiersz: oferta odrzucona w międzyczasie (np. przez zwiad kanału) nie dostaje oceny,
    oferta czekająca na ponowienie (NIEOCENIONA) zachowuje swój `Powód odsiewu`, a pozostałe dopisują ocenę
    do najświeższego powodu zamiast do starego zrzutu. `dopisz_powod` (np. komunikat kopii) uzupełnia ten powód.
    """
    with zamek_lub_nic(zamek):
        powod_baza = wiersz.get("Powód odsiewu")
        zachowaj_powod = False
        try:
            sw = magazyn.wiersz(tab, wiersz["id"])
        except Exception:  # noqa: BLE001 — bez świeżego odczytu zostaje powód z pobranego wiersza
            sw = None
        if sw is not None:
            if str(sw.get("status") or "").strip():
                return ODRZUCONA
            if nieoceniona(sw.get("triaz"), sw.get("powod_odsiewu")):
                zachowaj_powod = True
            elif sw.get("powod_odsiewu"):
                powod_baza = sw["powod_odsiewu"]
        if dopisz_powod is not None and not zachowaj_powod:
            powod_baza = dopisz_powod(powod_baza or "")
        pola = dop_zapis.wpis(wynik, tekst, powod_baza)
        if zachowaj_powod:
            pola.pop("Powód odsiewu", None)
        if magazyn.zapisz_odsiew(tab, [{"id": wiersz["id"], **pola}]):
            return POMINIETA
        return ZAPISANA
