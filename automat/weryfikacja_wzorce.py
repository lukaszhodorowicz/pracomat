"""Wzorce odpowiedzi filtrów faktów i deklaracji: werdykty twierdzeń, zarzuty, propozycje, nagłówki dokumentów."""

from __future__ import annotations

import re

_RX_NAGLOWEK_DOK = re.compile(
    r"^\s*(?:#+\s*)?(?:\*{0,2})?(?:TWIERDZENIA\s*\(([^)]+)\)|"
    r"(CV|List|Odpowiedzi do formularza|Formularz)\s*(?:\([^)]*\))?)"
    r"\s*(?::\s*\*{0,2}|\*{0,2}\s*:?)\s*$",
    re.IGNORECASE,
)
_RX_POZYCJA = re.compile(r"^\s*(?:\*{1,2})?(\d+)\.\s+(.*)$")
_RX_CYTAT_DOKUMENTU = re.compile(r"^[ \t]*[-*•]?[ \t]*\*{0,2}Dokument\*{0,2}:\*{0,2}[ \t]*(.+)$", re.IGNORECASE | re.MULTILINE)
_RX_CYTAT = re.compile(r"(?:„([^”]+)”|\"([^\"]+)\")")
_RX_PLIK_LINIA = re.compile(r"([a-z0-9_-]+\.md):(\d+)", re.IGNORECASE)
_RX_PROPOZYCJA = re.compile(
    r"(?:^|\s)(?:→|-)?\s*(?:propozycja|proponuję|proponowane brzmienie|przeformułowanie|wierna wersja)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_ZERO_OBIEKT = r"(?:\s+(?:uwag\w*|pozycj\w*|twierdze\w*|zastrzeże\w*|błęd\w*|przypadk\w*|przekłama\w*|takich\s+\w+))?"
_ZERO_TRESC = (
    r"\*{0,2}\s*[:—–-]\s*\*{0,2}\s*(?:(?:0|brak|nie\s+(?:dotyczy|stwierdzono|wystąpił\w*|znaleziono|ma)|żadn\w*)"
    + _ZERO_OBIEKT
    + r")\s*\*{0,2}\s*[.;!]?\s*$"
)
# Werdykt pojedynczego twierdzenia: po strzałce, po etykiecie „Werdykt:” albo po dwukropku
# („„zdanie”: BRAK POKRYCIA …”). Etykieta z treścią zerową („BRAK POKRYCIA: brak.”) nie jest zarzutem.
_RX_WERDYKT_FAKT = re.compile(
    r"(?:→|->|:|^[ \t]*(?:[-*•][ \t]*)?\*{0,2}WERDYKT\*{0,2}[ \t]*:\*{0,2})"
    r"[ \t]*\*{0,2}(PRZEKŁAMANE|BRAK POKRYCIA)\b(?!" + _ZERO_TRESC + r")([^\n]*)",
    re.IGNORECASE | re.MULTILINE,
)
_RX_WERDYKT_LINIA = re.compile(
    r"^\s*(?:[#>]+\s*)?(?:[-*•]\s+)?\*{0,2}WERDYKT\b"
    r"(?:\s*\*{0,2}\s*:?\s*$|[^:\n]*?[:—–]\s*\*{0,2}\s*(?:OK\s+BEZ\s+ZMIAN|POPRAW)\b)",
    re.IGNORECASE,
)
_RX_ZARZUT_STRZALKA = re.compile(r"(?:→|->)\s*\*{0,2}(?:PRZEKŁAMANE|BRAK POKRYCIA)\b", re.IGNORECASE)
_RX_ZARZUT_ETYKIETA = re.compile(
    r"(?:(?:—|–|:|\s-)\*{0,2}\s*\*{0,2}|^\s*(?:[-*•]|\d+\.)?\s*\*{0,2})(PRZEKŁAMANE|BRAK POKRYCIA)\b",
    re.IGNORECASE,
)
_RX_ZERO_ZARZUTU = re.compile("^" + _ZERO_TRESC, re.IGNORECASE)
_RX_DEKL_DOK = re.compile(r"\((CV|list|odpowiedzi[^)]*|formularz[^)]*)\)", re.IGNORECASE)
