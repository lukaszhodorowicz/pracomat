"""Adres powrotu z ekranu oferty (`?wroc=…`): lista, z której człowiek otworzył ofertę, razem z jej filtrami.

Przyjmuje wyłącznie względne adresy trzech list panelu (Dziś `./`, Wysłane `wyslane`, Wszystkie oferty `oferty`),
bez protokołu, hosta, ukośnika na początku i przejść `..`; wszystko inne jest pomijane i link wraca do `oferty`.
Moduł nie importuje niczego z panelu, żeby listy i ekran oferty mogły z niego korzystać bez pętli importów.
"""

from __future__ import annotations

from urllib.parse import quote, urlsplit

NAPISY = {"": "Dziś", "wyslane": "Wysłane", "oferty": "Wszystkie oferty"}
DOMYSLNY = "oferty"
MAKS_DLUGOSC = 2000


def _ekran(adres: str) -> str | None:
    """Klucz ekranu z `NAPISY` albo None, gdy adres nie jest wewnętrzną listą panelu."""
    if not isinstance(adres, str) or not adres or len(adres) > MAKS_DLUGOSC:
        return None
    if adres != adres.strip() or any(ord(z) < 32 or z in "\\\x7f" for z in adres):
        return None
    if adres.startswith("/") or "#" in adres:
        return None
    try:
        cz = urlsplit(adres)
    except ValueError:
        return None
    if cz.scheme or cz.netloc:
        return None
    sciezka = "" if cz.path == "./" else cz.path
    if sciezka == "" and not adres.startswith("./"):
        return None  # Dziś zapisujemy zawsze jako `./…`, żeby odnośnik nie zależał od bieżącej strony
    return sciezka if sciezka in NAPISY else None


def bezpieczny(adres) -> str:
    """Adres powrotu bez zmian, gdy prowadzi do listy panelu; inaczej pusty tekst."""
    return adres if _ekran(adres) is not None else ""


def napis(adres) -> str:
    """Nazwa ekranu, do którego wraca link: „Dziś”, „Wysłane” albo „Wszystkie oferty”."""
    return NAPISY[_ekran(adres) if _ekran(adres) is not None else DOMYSLNY]


def cel(adres) -> str:
    """Adres, pod który prowadzi link powrotu (domyślnie lista wszystkich ofert bez filtrów)."""
    return bezpieczny(adres) or DOMYSLNY


def do_oferty(tab: int, wiersz: int, wroc: str = "", kotwica: str = "") -> str:
    """Adres ekranu oferty z zapamiętaną listą: `oferta/625/900?wroc=oferty%3Fq%3DAI`."""
    w = bezpieczny(wroc)
    return f"oferta/{int(tab)}/{int(wiersz)}" + (f"?wroc={quote(w, safe='')}" if w else "") + kotwica
