"""Okno „nowych” ofert odsiewu: ile godzin od `Pobrano` oferta bez triażu wciąż liczy się do biegu z zawężeniem (cykl)."""

from __future__ import annotations

import datetime

OKNO_DOMYSLNE_H = 24  # godziny; `[progi] okno_nowych_h` w odsiew.toml


def okno_godzin(progi: dict) -> int:
    """Liczba godzin okna z `[progi] okno_nowych_h` (domyślnie 24); stary klucz `okno_nowych_dni` liczy się jako dni × 24.

    Wartość spoza liczb całkowitych dodatnich to błąd konfiguracji.
    """
    if "okno_nowych_h" in progi:
        klucz, n, mnoznik = "okno_nowych_h", progi["okno_nowych_h"], 1
    elif "okno_nowych_dni" in progi:
        klucz, n, mnoznik = "okno_nowych_dni", progi["okno_nowych_dni"], 24
    else:
        return OKNO_DOMYSLNE_H
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(
            f"progi.{klucz} musi być liczbą całkowitą dodatnią, jest: {n!r}"
        )
    return n * mnoznik


def _czas(pobrano) -> datetime.datetime | None:
    """Chwila z `Pobrano` (ISO, z `Z` albo strefą; sama data = północ UTC); zła wartość = None."""
    tekst = str(pobrano or "").strip()
    if not tekst:
        return None
    try:
        t = datetime.datetime.fromisoformat(tekst.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def w_oknie(pobrano, godziny: int, teraz: datetime.datetime | None = None) -> bool:
    """Czy `Pobrano` jest nie starsze niż `godziny` godzin (UTC); brak albo zła data = nie; do godziny „w przyszłości” to zegar."""
    t = _czas(pobrano)
    if t is None:
        return False
    teraz = teraz or datetime.datetime.now(datetime.timezone.utc)
    return datetime.timedelta(hours=-1) <= teraz - t <= datetime.timedelta(hours=godziny)
