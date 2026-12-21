"""Limit czasu pobierania ofert wyliczany z odstępu ustawionego w harmonogramie.

Jedna funkcja `odstep_s` liczy odstęp między sąsiednimi startami w obu trybach
(„co X minut/godzin” i „o wybranych godzinach”, także przez północ i w dzień zmiany czasu).
Z odstępu wynikają oba limity dla czujki (`limity_s`): LinkedIn dostaje `odstęp − zapas`
(zapas = 1/6 odstępu, najwyżej 30 min), a całe pobieranie `limit LinkedIna + min(zapas / 2, 5 min)`.
"""

from __future__ import annotations

import datetime

from automat import harmonogram

MAX_ZAPAS_S = 30 * 60
MAX_RESZTA_S = 5 * 60
DOBA_S = 24 * 3600


def odstep_s(sekcja: dict | None, start: datetime.datetime | None = None) -> float:
    """Odstęp w sekundach między dwoma sąsiednimi startami harmonogramu otaczającymi `start`."""
    ust = harmonogram.odczytaj_ustawienia(sekcja)
    if ust["tryb"] == "co":
        return float(harmonogram.interwal_minut(ust) * 60)

    godziny = ust["godziny"]
    if not godziny:
        return float(DOBA_S)

    teraz_w = harmonogram._do_strefy(start if start is not None else harmonogram.teraz())
    start_utc = teraz_w.astimezone(harmonogram.UTC)
    dzien = teraz_w.date()
    sloty = sorted({
        harmonogram._slot_dnia(dzien + datetime.timedelta(days=przes), g).astimezone(harmonogram.UTC)
        for przes in (-2, -1, 0, 1, 2)
        for g in godziny
    })
    poprzedni = max(s for s in sloty if s <= start_utc)
    nastepny = min(s for s in sloty if s > start_utc)
    return (nastepny - poprzedni).total_seconds()


def limity_s(odstep_sekund: float) -> tuple[float, float]:
    """Zwraca `(limit_linkedin_s, limit_calosci_s)` dla podanego odstępu w sekundach."""
    odstep = max(0.0, float(odstep_sekund))
    zapas = min(odstep / 6.0, float(MAX_ZAPAS_S))
    linkedin = odstep - zapas
    calosc = linkedin + min(zapas / 2.0, float(MAX_RESZTA_S))
    return linkedin, calosc


def limity_harmonogramu(sekcja: dict | None, start: datetime.datetime | None = None) -> tuple[float, float]:
    """Zwraca `(limit_linkedin_s, limit_calosci_s)` wyliczone z ustawień `[harmonogram]`."""
    return limity_s(odstep_s(sekcja, start))


def formatuj_sekundy_arg(sekundy: float) -> str:
    """Zapis sekund do argumentu wiersza poleceń bez notacji naukowej (np. `3000`, `750`, `12.5`)."""
    wart = max(0.0, float(sekundy))
    if wart.is_integer():
        return str(int(wart))
    return f"{wart:.3f}".rstrip("0").rstrip(".")


def formatuj_czas(sekundy: float) -> str:
    """Formatuje czas po polsku: np. „50 min”, „11 godz. 30 min”, „12 min 30 s”."""
    cal = max(0, int(round(sekundy)))
    godz, reszta = divmod(cal, 3600)
    minuty, sek = divmod(reszta, 60)
    czesci = []
    if godz:
        czesci.append(f"{godz} godz.")
    if minuty:
        czesci.append(f"{minuty} min")
    if sek or not czesci:
        czesci.append(f"{sek} s")
    return " ".join(czesci)


def zdanie_limitu(sekcja: dict | None, start: datetime.datetime | None = None) -> str:
    """Jedno zdanie do ekranu Ustawienia → Harmonogram z limitem czasu pobierania (limit LinkedIna)."""
    limit_li, _ = limity_harmonogramu(sekcja, start)
    czas = formatuj_czas(limit_li)
    kropka = "" if czas.endswith(".") else "."
    return f"Pobieranie ofert potrwa najwyżej {czas}{kropka}"
