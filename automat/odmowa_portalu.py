"""Rozpoznawanie strony odmowy portalu (429, blokada, Cloudflare, weryfikacja konta) po tytule i tekście strony.

Czysta funkcja bez przeglądarki. Wzorzec `ODMOWA` działa na tekście bez ogonków i wielkich liter. Tytuł sprawdzamy
zawsze; tekst strony tylko wtedy, gdy jest krótki (strona odmowy to kilka zdań, a długi opis oferty może zawierać
„zbyt wiele” albo „429” i nie wolno go z tego powodu zatrzymać).
"""

from __future__ import annotations

import re
import unicodedata

PREFIKS = "portal odrzucił połączenie"  # początek powodu zatrzymania; po nim bieg wstrzymuje system (odmowy.json)
MAKS_TEKST = 1500  # dłuższy tekst to treść strony, nie komunikat odmowy

ODMOWA = re.compile(
    r"\b(?:error|http|status|blad|kod)\s*429\b|^429\b|\b429 too many|too many requests|access denied|request blocked|unusual activity|nietypow\w* aktywnosc|"
    r"zbyt wiele (?:zapytan|zadan|prob)|just a moment|verify you are human|potwierdz,? ze to ty|"
    r"^cierpliwosci\.{2,3}|weryfikacji zabezpieczen|chroniona przed zlosliwymi botami|checking your browser|"
    r"performance (?:and|&) security by cloudflare|dzieki cloudflare|attention required",
    re.IGNORECASE,
)


def _gol(tekst) -> str:
    """Małe litery bez ogonków, pojedyncze spacje (ł nie rozkłada się w NFKD, więc osobno)."""
    t = str(tekst or "").replace("ł", "l").replace("Ł", "L")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().casefold()
    return " ".join(t.split())


def odmowa(tytul: str = "", tekst: str = "") -> str:
    """Cytat z tytułu albo krótkiego tekstu strony, który wygląda na odmowę portalu; pusty tekst, gdy to zwykła strona."""
    for zrodlo in (
        _gol(tytul),
        _gol(tekst) if len(str(tekst or "")) <= MAKS_TEKST else "",
    ):
        trafienie = ODMOWA.search(zrodlo)
        if trafienie:
            i = trafienie.start()
            return zrodlo[max(0, i - 30) : trafienie.end() + 60]
    return ""


def powod(tytul: str = "", tekst: str = "") -> str:
    """Powód zatrzymania „portal odrzucił połączenie: <cytat>” albo pusty tekst."""
    cytat = odmowa(tytul, tekst)
    return f"{PREFIKS}: {cytat}" if cytat else ""
