"""Teksty po ludzku o trafieniu reguły dubli (`automat/dubel.py`): odmowa przy kliknięciu i napis w panelu.

`etykieta` mówi bez pierwszej osoby, co już jest (CV z datą, oferta w przygotowaniu, zgłoszenie wysłane, CV na podobne
stanowisko); `opis` to ta sama etykieta jako zdanie.
`odmowa` dodaje to, co użytkownik może zrobić. Data w zapisie „7.11.2026” (dzień i miesiąc bez zera).
"""

from __future__ import annotations

import datetime

from automat.dubel import DNI_DOMYSLNIE, Trafienie


def data_pl(data: datetime.date | None) -> str:
    """Data w zapisie „7.11.2026”; pusty napis, gdy daty nie ma."""
    return f"{data.day}.{data.month}.{data.year}" if data else ""


def etykieta(t: Trafienie, prog: int = DNI_DOMYSLNIE) -> str:
    """Etykieta bez kropki o tym, co już jest do tej oferty („CV do tej oferty: 7.11.2026”)."""
    if t.rodzaj == "wyslana":
        return "Zgłoszenie na to ogłoszenie już poszło"
    if t.rodzaj == "w_toku":
        return "Duplikat ogłoszenia — jest już w przygotowaniu"
    if t.rodzaj == "podobne":
        return f"Do tej firmy jest CV na podobne stanowisko: {data_pl(t.data)}"
    dopisek = f", ponad {prog} dni temu" if t.do_aktualizacji else ""
    return f"CV do tej oferty: {data_pl(t.data)}{dopisek}"


def opis(t: Trafienie, prog: int = DNI_DOMYSLNIE) -> str:
    """Etykieta jako zdanie (z kropką), do odmowy i do starych ekranów."""
    return etykieta(t, prog) + "."


def numer(t: Trafienie) -> str:
    """Numer oferty bliźniaka „T/W” albo nazwa teczki, gdy bliźniak nie ma wiersza."""
    return f"{t.tab}/{t.wiersz}" if t.tab is not None else t.teczka


def odmowa(t: Trafienie, prog: int = DNI_DOMYSLNIE) -> str:
    """Zdanie odmowy: co już jest i co zrobić zamiast pisać drugie CV."""
    if t.rodzaj == "cv_napisane":
        koniec = "Żeby je odświeżyć, użyj przycisku „Zaktualizuj CV”."
    else:
        koniec = "Drugie CV do tego samego ogłoszenia nie powstanie."
    return f"{opis(t, prog)} {koniec} Oferta: {numer(t)}."
