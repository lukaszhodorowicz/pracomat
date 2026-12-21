"""Normalizacja trybu pracy do prezentacji i filtrowania katalogu oraz karty oferty."""

from __future__ import annotations

import re

from odsiew import skrypt_zapis

TRYBY = {
    "Zdalnie": ("world", re.compile(r"\b(?:remote|zdal\w*)\b", re.I)),
    "Hybrydowo": ("building", re.compile(r"\b(?:hybrid|hybryd\w*)\b", re.I)),
    "Stacjonarnie": ("map-pin", re.compile(r"\b(?:on[ -]?site|stacjon\w*)\b", re.I)),
}
_NAZWA_KATALOG = {"zdalna": "Zdalnie", "hybrydowa": "Hybrydowo", "stacjonarna": "Stacjonarnie"}
_NAZWA_KARTA = {"zdalna": "Zdalna", "hybrydowa": "Hybrydowa", "stacjonarna": "Stacjonarna"}


# Te integracje dostarczają wyniki ze swoich list ofert zdalnych.
_ZRODLA_ZDALNE = frozenset({
    "jobicy",
    "remoteok",
    "euremotejobs",
    "himalayas",
    "remoterocketship",
    "weworkremotely",
    "workingnomads",
})


def tryb_pracodawcy(o: dict) -> dict | None:
    """Zapisany tryb pracy ze strony pracodawcy (`{tryb, zrodlo, cytat, adres}`) albo None."""
    return skrypt_zapis.tryb_pracodawcy(o) if isinstance(o, dict) else None


def etykieta_pracodawcy(o: dict) -> str:
    """Czytelna nazwa trybu od pracodawcy na kartę oferty („Zdalna”, „Hybrydowa”, „Stacjonarna”) albo pusty tekst."""
    tp = tryb_pracodawcy(o)
    return _NAZWA_KARTA.get(str((tp or {}).get("tryb") or "").lower(), "")


def tryby_oferty(o: dict) -> tuple[str, ...]:
    if tekst := str(o.get("work_mode") or ""):
        dopasowane = tuple(nazwa for nazwa, (_, wzorzec) in TRYBY.items() if wzorzec.search(tekst))
        if dopasowane:
            return dopasowane
    if tp := tryb_pracodawcy(o):
        if et := _NAZWA_KATALOG.get(str(tp.get("tryb") or "").lower()):
            return (et,)
    if tekst := str(o.get("lokalizacja") or ""):
        dopasowane = tuple(nazwa for nazwa, (_, wzorzec) in TRYBY.items() if wzorzec.search(tekst))
        if dopasowane:
            return dopasowane
    return ("Zdalnie",) if o.get("portal") in _ZRODLA_ZDALNE else ()
