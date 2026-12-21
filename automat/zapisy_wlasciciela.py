"""Normalizacja historycznych oznaczeń właściciela zapisanych w bazach i plikach."""

import re

ZRODLO_WLASCICIELA = "wlasciciel"
ZRODLO_STRONA = ZRODLO_WLASCICIELA + ":strona"
ZRODLO_WYSYLKA = ZRODLO_STRONA + ":wysylka"
DECYZJA_WLASCICIELA = "decyzja właściciela"
_DAWNE_IMIE = "Łu" + "kasz"
_DAWNA_DECYZJA = re.compile(r"\bdecyzja " + _DAWNE_IMIE + r"a\b", re.IGNORECASE)


def zrodlo_wlasciciela(zrodlo: str) -> str:
    if zrodlo.startswith(_DAWNE_IMIE):
        return ZRODLO_WLASCICIELA + zrodlo[len(_DAWNE_IMIE):]
    return zrodlo


def opis_decyzji(tekst: str) -> str:
    return _DAWNA_DECYZJA.sub(DECYZJA_WLASCICIELA, tekst)


def odczytaj_wpis(wpis: dict) -> dict:
    """Ujednolica metadane odczytanego wpisu bez zmiany zapisu źródłowego."""
    for klucz in ("kto", "zrodlo"):
        if isinstance(wpis.get(klucz), str):
            wpis[klucz] = zrodlo_wlasciciela(wpis[klucz])
    if isinstance(wpis.get("powod"), str):
        wpis["powod"] = opis_decyzji(wpis["powod"])
    return wpis
