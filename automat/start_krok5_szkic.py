"""Szkic kroku 5 kreatora („Twoje CV”): „Wstecz” zachowuje tekst CV albo ekran faktów z zaznaczeniami.

„Wstecz” w kroku 5 to przycisk formularza bieżącego ekranu (atrybut `form`), więc serwer dostaje to, co jest na ekranie:
na ekranie wklejania tekst CV (wklejony, wczytany z PDF albo DOCX, z poprawkami), na ekranie faktów identyfikator
wyciągu, zaznaczenia `f<i>` i poprawione treści `t<i>`. Szkic leży w stanie kreatora (`start_stan.zapisz_szkic`),
powrót na `/start/5` pokazuje ten sam ekran z tymi samymi danymi, a zapis faktów do bazy szkic kasuje.
Tryb tylko do odczytu niczego nie zapisuje.
"""

from __future__ import annotations

import re

from automat import start_stan as ss

KROK = 5
FORM_WKLEJ = "kr5-wklej"
FORM_FAKTY = "kr5-fakty"
RX_POLE_FAKTU = re.compile(r"[ft]\d{1,4}")


def _lista(v) -> list:
    return [str(x) for x in v] if isinstance(v, (list, tuple)) else [str(v)]


def zapisz_wstecz(kon, pola: dict, aktywna: bool = True) -> None:
    """Zapamiętuje ekran kroku 5 z pól formularza (wartości jako napisy albo listy napisów)."""
    if not aktywna:
        return
    if pola.get("wyciag"):
        szkic = {k: _lista(v) for k, v in pola.items() if k == "wyciag" or RX_POLE_FAKTU.fullmatch(k)}
        if tekst := (ss.szkic(kon, KROK) or {}).get("tekst"):
            szkic["tekst"] = tekst  # tekst z ekranu wklejania przydaje się po „Inne CV”
    else:
        szkic = {"tekst": _lista(pola.get("tekst", ""))}
    ss.zapisz_szkic(kon, KROK, szkic)


def wyczysc(kon, aktywna: bool = True) -> None:
    """Po zapisie faktów do bazy szkic kroku 5 nie jest już potrzebny."""
    if aktywna and ss.szkic(kon, KROK) is not None:
        ss.zapisz_szkic(kon, KROK, None)


def szkic(kon) -> dict:
    """Zapisany szkic kroku 5 (pusty słownik, gdy go nie ma)."""
    return ss.szkic(kon, KROK) or {}


def tekst(kon) -> str:
    return (szkic(kon).get("tekst") or [""])[-1]


def wyciag(kon) -> str:
    """Identyfikator wyciągu, na którego ekranie faktów użytkownik kliknął „Wstecz” (pusty, gdy go nie ma)."""
    return (szkic(kon).get("wyciag") or [""])[-1]


def zaznaczenia(kon, id_wyciagu: str) -> dict | None:
    """Zaznaczenia i poprawki faktów zapisane dla wyciągu `id_wyciagu` albo None (domyślne zaznaczenia ekranu)."""
    s = szkic(kon)
    if not id_wyciagu or (s.get("wyciag") or [""])[-1] != id_wyciagu:
        return None
    return {k: v[-1] for k, v in s.items() if RX_POLE_FAKTU.fullmatch(k) and v}
