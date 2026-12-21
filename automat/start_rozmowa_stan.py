"""Zapis rozmowy kroku „Czego szukasz” w pliku `.kreator-rozmowa.json` obok konfiguracji (zapis atomowy pod zamkiem).

Rozmowa przeżywa „Wstecz”, ponowne wejście i restart panelu: po powrocie do kroku widać ją całą. Wątek modelu
(`start_rozmowa_model`) i żądania panelu zmieniają ją wyłącznie przez `zmien`, więc dopisanie odpowiedzi modelu nie
nadpisze kliknięcia, które przyszło w tym samym czasie.

Kształt: `wiadomosci` (rola „Agent” albo „Ty”, tekst, przy pytaniu agenta `pytanie` z wierszami przycisków i `wybrane`),
`odpowiedzi` (ustalone wartości: obszary, poziom, tryb, miasto, dojazd, stawka, waluta, rozliczenie, umowa, zagranica,
odpowiedzi na pytania z CV), `kolejka` pytań do zadania, `cv` (streszczenie i propozycje z CV), `propozycja` (frazy
i portale z podsumowania), `oczekuje` (zmiana sprzeczna z CV czekająca na decyzję, z `oczekuje_zmiana`: zgoda na zagranicę, włączane portale), `zapisano`, `pisze` i `blad`.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import threading
from pathlib import Path

NAZWA_PLIKU = ".kreator-rozmowa.json"
_ZAMEK = threading.RLock()


def plik(kon) -> Path:
    return Path(kon.katalog) / NAZWA_PLIKU


def nowa() -> dict:
    return {
        "wersja": 1,
        "wiadomosci": [],
        "odpowiedzi": {},
        "kolejka": [],
        "cv": None,
        "propozycja": None,
        "oczekuje": None,
        "rozstrzygniecia": [],
        "zapisano": False,
        "pisze": "",
        "blad": "",
    }


def wczytaj(kon) -> dict | None:
    """Zapisana rozmowa albo None (brak albo uszkodzony plik: rozmowa zaczyna się od nowa)."""
    try:
        dane = json.loads(plik(kon).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {**nowa(), **dane} if isinstance(dane, dict) else None


def _zapisz(kon, r: dict) -> None:
    cel = plik(kon)
    fd, tmp = tempfile.mkstemp(dir=cel.parent, prefix=f".{cel.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        os.replace(tmp, cel)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextlib.contextmanager
def zmien(kon):
    """Rozmowa do zmiany w miejscu (nowa, gdy jej brak); zapis po wyjściu z bloku bez wyjątku."""
    with _ZAMEK:
        r = wczytaj(kon) or nowa()
        yield r
        _zapisz(kon, r)


def usun(kon) -> None:
    """Kasuje rozmowę (np. „Zacznij od nowa”)."""
    with _ZAMEK:
        plik(kon).unlink(missing_ok=True)


def aktywne_pytanie(r: dict) -> dict | None:
    """Pytanie z przyciskami czekające na odpowiedź (ostatnia wiadomość agenta bez wyboru) albo None."""
    for m in reversed(r.get("wiadomosci") or []):
        if m.get("rola") == "Agent" and m.get("pytanie") and m.get("wybrane") is None:
            return m
        if m.get("rola") == "Agent":
            return None
    return None


def wersja(r: dict | None) -> int:
    """Wersja rozmowy w formularzu (liczba wiadomości): odpowiedź z ekranu sprzed nowej wiadomości jest nieaktualna."""
    return len((r or {}).get("wiadomosci") or [])
