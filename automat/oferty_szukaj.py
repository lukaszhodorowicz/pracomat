"""Dopasowanie ofert po stanowisku, firmie, numerze lub adresie ogłoszenia."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

NUMER_OFERTY = re.compile(r"#?(?:([0-9]{1,19})/)?([0-9]{1,19})")
ADRES_OGLOSZENIA = re.compile(r"https?://\S+", re.IGNORECASE)
ZAMIANY = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "ß": "ss"})


def normuj(tekst: str) -> str:
    """Małe litery bez znaków diakrytycznych: „Łódź” → „lodz”."""
    t = unicodedata.normalize("NFKD", str(tekst or "").translate(ZAMIANY))
    return "".join(z for z in t if not unicodedata.combining(z)).casefold()


def slowa(tekst: str) -> list:
    """Całe słowa (litery i cyfry) po normowaniu; „Data&AI” → [„data”, „ai”]."""
    return re.findall(r"[^\W_]+", normuj(tekst))


def pasuje_nazwa(zapytanie: str, tytul: str, firma: str) -> bool:
    """Czy każde słowo zapytania jest całym słowem w stanowisku albo firmie; puste zapytanie pasuje zawsze."""
    szukane = slowa(zapytanie)
    return not szukane or set(szukane) <= set(slowa(f"{tytul} {firma}"))


def numer_oferty(tekst: str) -> tuple[int | None, int] | None:
    m = NUMER_OFERTY.fullmatch(tekst)
    if m:
        tab, wiersz = m.groups()
        return int(tab) if tab is not None else None, int(wiersz)
    return None


def pasuje_numer(o: dict, numer: tuple[int | None, int]) -> bool:
    tab, wiersz = numer
    return o.get("id") == wiersz and (tab is None or o.get("tab") == tab)


def dopasowanie_dokladne(q: str) -> Callable[[dict], bool] | None:
    """Predykat dla numeru oferty lub zapisanego adresu ogłoszenia."""
    if (numer := numer_oferty(q)) is not None:
        return lambda o: pasuje_numer(o, numer)
    if ADRES_OGLOSZENIA.fullmatch(q):
        return lambda o: o.get("url") == q
    return None


def pasuje(q: str, o: dict) -> bool:
    if (dopasuj := dopasowanie_dokladne(q)) is not None:
        return dopasuj(o)
    return pasuje_nazwa(q, o.get("tytul", ""), o.get("firma", ""))
