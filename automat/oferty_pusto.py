"""Komunikat pustej listy na ekranie „Wszystkie oferty”: dlaczego nic nie widać i co kliknąć.

Kolejność: błąd odczytu magazynu, wyłączone wszystkie źródła, filtry, które się wykluczają (z nazwami obu),
włączone filtry bez trafień (z ich listą), pusta zakładka bez żadnego filtra, pusty magazyn.
O filtrach mówi tylko wtedy, gdy jakiś jest włączony; sama zakładka to nie filtr.
"""

from __future__ import annotations

from automat import oferty_czas as oczas
from automat import oferty_filtry as f
from automat import oferty_magazyn as om
from automat import oferty_stan as ostan


def _dzien(iso: str) -> str:
    r, m, d = iso.split("-")
    return f"{int(d)}.{int(m)}.{r}"


def _prog(filtry: f.Filtry) -> str:
    return "< 70%" if filtry.ocena_od == "ponizej-70" else f"{filtry.ocena_od}+"


def wlaczone(filtry: f.Filtry) -> list[str]:
    """Nazwy włączonych filtrów po ludzku (bez zakładki), w kolejności na ekranie."""
    nazwy = []
    if filtry.q:
        nazwy.append(f"szukanie „{filtry.q}”")
    if filtry.ocena_od:
        nazwy.append(f"ocena od {_prog(filtry)}")
    if filtry.od and filtry.do and not oczas.wlasny(filtry.od, filtry.do):
        nazwy.append(f"znaleziona {_dzien(filtry.od)}" if filtry.od == filtry.do else f"znaleziona od {_dzien(filtry.od)} do {_dzien(filtry.do)}")
    elif filtry.od or filtry.do or filtry.ostatnie:
        nazwy.append(f"znaleziona {oczas.opis(filtry.od, filtry.do, filtry.ostatnie)}")
    if filtry.portale:
        nazwy.append(("źródło " if len(filtry.portale) == 1 else "źródła ") + ", ".join(f.nazwa_portalu(p) for p in filtry.portale))
    if filtry.ocena:
        nazwy.append(f"ocena automatu „{dict(om.OCENY_FILTRA)[filtry.ocena]}”")
    if filtry.tryb:
        nazwy.append(f"tryb pracy „{filtry.tryb}”")
    if filtry.stan:
        nazwy.append(f"stan „{dict(ostan.OPCJE).get(filtry.stan, filtry.stan)}”")
    return nazwy


def sprzecznosc(filtry: f.Filtry) -> str:
    """Zdanie o dwóch filtrach, które nie mogą pasować do tej samej oferty; pusty tekst, gdy takich nie ma."""
    if filtry.ocena_od and filtry.ocena == "bez-oceny":
        return (
            f"Filtry „Ocena od: {_prog(filtry)}” i „Ocena automatu: Bez oceny” wykluczają się: "
            "oferta bez oceny nie ma wyniku w procentach. Wyłącz jeden z nich."
        )
    if oczas.sprzeczne(filtry.od, filtry.do):
        return (
            f"Daty „od {oczas.napis(filtry.od)}” i „do {oczas.napis(filtry.do)}” wykluczają się: "
            "początek okresu jest późniejszy niż koniec. Wybierz okres jeszcze raz."
        )
    return ""


def tekst(filtry: f.Filtry, blad_magazynu: str = "") -> str:
    """Jedno albo dwa zdania do pustej karty listy."""
    if blad_magazynu:
        return f"Nie udało się odczytać magazynu ofert ({blad_magazynu}). Lista pokaże się po naprawie pliku."
    if filtry.bez_zrodel:
        return "Wszystkie źródła są wyłączone. Włącz przynajmniej jedno, żeby zobaczyć oferty."
    if sprzecznosc(filtry):
        return sprzecznosc(filtry)
    zakladka = dict(ostan.ZAKLADKI).get(filtry.zakladka, "") if filtry.zakladka else ""
    nazwy = wlaczone(filtry)
    if nazwy:
        gdzie = f"W zakładce „{zakladka}” żadna oferta" if zakladka else "Żadna oferta"
        return f"{gdzie} nie pasuje do włączonych filtrów: {', '.join(nazwy)}."
    if zakladka:
        return f"W zakładce „{zakladka}” nie ma teraz żadnej oferty."
    return "Magazyn ofert jest pusty."
