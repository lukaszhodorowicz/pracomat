"""Wybór sterownika przeglądarki wysyłki (Safari albo Chrome): wspólny błąd, odtworzenie z biegu, zrzut, sprzątanie.

Reszta automatu zna tylko ten moduł: `BladPrzegladarki` łapie błędy obu sterowników, `nowa(kon)` daje
sterownik według `[przegladarka] rodzaj`, `z_biegu(d)` odtwarza go w osobnym procesie agenta z `bieg.json`.
Sterowniki (`safari.py`, `chrome.py`) ładujemy dopiero w funkcjach, bo oba importują ten moduł.
"""

from __future__ import annotations

RODZAJE = ("safari", "chrome")


class BladPrzegladarki(RuntimeError):
    """Przeglądarka nie wykonała polecenia (Safari: osascript, Chrome: CDP) albo okno biegu zniknęło."""


def rodzaj(kon) -> str:
    """Rodzaj przeglądarki z `[przegladarka]`; bez sekcji to `safari`."""
    return str((kon.dane.get("przegladarka") or {}).get("rodzaj") or "safari")


def nowa(kon):
    """Sterownik nowego biegu: Safari albo uruchomiony Chrome (sprzątnąć `sprzatnij`)."""
    if rodzaj(kon) == "chrome":
        from automat.chrome import Chrome

        return Chrome.uruchom(kon.dane["przegladarka"])
    from automat.safari import Safari

    return Safari()


def polaczenie(sterownik) -> dict:
    """Opis do `bieg.json`; atrapa bez pola to Safari."""
    return dict(getattr(sterownik, "polaczenie", None) or {"rodzaj": "safari"})


def z_biegu(d: dict):
    """Odtwarza sterownik w procesie agenta z `bieg.json` (`d["przegladarka"]`, `d["okno"]`)."""
    p = d.get("przegladarka") or {}
    if p.get("rodzaj") == "chrome":
        from automat.chrome import Chrome

        return Chrome.polacz(int(p["port"]), p.get("okno") or d.get("okno"))
    from automat.safari import Safari

    return Safari(d.get("okno"))


def zrzut(sterownik, plik: str) -> bool:
    """Zrzut okna biegu do PNG; błąd albo brak uprawnienia to False (dowód tekstowy wystarcza)."""
    if hasattr(sterownik, "zrzut"):
        return sterownik.zrzut(plik)
    from automat import safari

    return safari.zrzut(sterownik, plik)


def sprzatnij(sterownik) -> None:
    """Kończy to, co bieg uruchomił (Chrome); Safari, atrapa i brak sterownika nic nie robią."""
    if sterownik is not None and hasattr(sterownik, "sprzatnij"):
        sterownik.sprzatnij()
