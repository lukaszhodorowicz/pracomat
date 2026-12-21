"""Sortowanie list ofert parametrami adresu `sort` (kolumna) i `kierunek` (`rosnaco` albo `malejaco`).

Wspólne dla „Wszystkie oferty”, „Wysłane” i „Dziś”: opis kolumn (`Kolumna`), odczyt i zapis parametrów, układanie całej
listy (`uloz`: oferty bez wartości zawsze na końcu, remis zostaje w kolejności wejściowej) oraz odnośniki sortowania
(nagłówek tabeli albo przycisk) ze strzałką kierunku. Moduł nie importuje ekranów panelu, żeby każdy mógł z niego korzystać.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from html import escape

from czujka.stawka import stawka_miesieczna

ROSNACO, MALEJACO = "rosnaco", "malejaco"
STRZALKI = {True: "↑", False: "↓"}


@dataclass(frozen=True)
class Kolumna:
    """Kolumna, po której da się ułożyć listę."""

    klucz: str  # wartość parametru `sort`
    napis: str  # napis nagłówka albo przycisku
    od_rosnaco: bool  # kierunek po pierwszym kliknięciu
    rosnaco: str  # zdanie o kolejności rosnącej, np. „Firmy od A do Z.”
    malejaco: str


def kolumny(*lista: Kolumna) -> dict[str, Kolumna]:
    return {k.klucz: k for k in lista}


# Kolumny tabeli „Wszystkie oferty” (każdy sortowalny nagłówek); klucze wartości leżą w `oferty_wszystkie.KLUCZE_SORTU`.
KOLUMNY_OFERT = kolumny(
    Kolumna("ocena", "Ocena", False, "Najsłabiej ocenione na górze.", "Najlepiej ocenione na górze."),
    Kolumna("stanowisko", "Stanowisko", True, "Stanowiska od A do Z.", "Stanowiska od Z do A."),
    Kolumna("firma", "firma", True, "Firmy od A do Z.", "Firmy od Z do A."),
    Kolumna("zrodlo", "Źródło", True, "Źródła od A do Z.", "Źródła od Z do A."),
    Kolumna(
        "miejsce", "Miejsce i tryb", True,
        "Miejsca od A do Z, oferty bez miejsca na końcu.", "Miejsca od Z do A, oferty bez miejsca na końcu.",
    ),
    Kolumna(
        "stawka", "Stawka", False,
        "Najniższe stawki na górze, oferty bez stawki na końcu.", "Najwyższe stawki na górze, oferty bez stawki na końcu.",
    ),
    Kolumna(
        "stan", "Stan", True,
        "Stany od A do Z, oferty bez stanu na końcu.", "Stany od Z do A, oferty bez stanu na końcu.",
    ),
    Kolumna("data", "Znaleziona", False, "Najstarsze na górze.", "Najnowsze na górze."),
)


def odczytaj(sort: str, kierunek: str, kol: dict[str, Kolumna], domyslna: str) -> tuple[str, bool]:
    """(kolumna, czy rosnąco) z parametrów adresu; nieznana kolumna to domyślna, brak kierunku to pierwszy kierunek kolumny."""
    klucz = sort if sort in kol else domyslna
    if kierunek in (ROSNACO, MALEJACO):
        return klucz, kierunek == ROSNACO
    return klucz, kol[klucz].od_rosnaco


def pola(klucz: str, rosnaco: bool, kol: dict[str, Kolumna], domyslna: str) -> list[tuple[str, str]]:
    """Pary do adresu; domyślna kolejność listy nie trafia do adresu."""
    if klucz == domyslna and rosnaco == kol[domyslna].od_rosnaco:
        return []
    return [("sort", klucz), ("kierunek", ROSNACO if rosnaco else MALEJACO)]


def z_adresu(sort: str, kierunek: str, kol: dict[str, Kolumna], domyslna: str) -> dict[str, str]:
    """{"sort", "kierunek"} z parametrów adresu po sprawdzeniu; domyślna kolejność i bzdury dają pusty słownik."""
    return dict(pola(*odczytaj(sort, kierunek, kol, domyslna), kol, domyslna))


def po_kliku(klucz: str, aktywna: str, rosnaco: bool, kol: dict[str, Kolumna]) -> bool:
    """Kierunek po kliknięciu kolumny `klucz`: aktywna odwraca kierunek, inna zaczyna od swojego pierwszego."""
    return (not rosnaco) if klucz == aktywna else kol[klucz].od_rosnaco


def podpis(klucz: str, rosnaco: bool, kol: dict[str, Kolumna]) -> str:
    """Zdanie o bieżącej kolejności listy."""
    return kol[klucz].rosnaco if rosnaco else kol[klucz].malejaco


def uloz(lista: list, klucz, rosnaco: bool) -> list:
    """Lista ułożona po `klucz(o)`; None (brak wartości) zawsze na końcu, remis zostaje w kolejności wejściowej."""
    pary = [(klucz(o), o) for o in lista]
    z_wartoscia = sorted((p for p in pary if p[0] is not None), key=lambda p: p[0], reverse=not rosnaco)
    return [o for _, o in z_wartoscia] + [o for wartosc, o in pary if wartosc is None]


def stawka_liczba(o: dict) -> tuple | None:
    """(od, do) w zł miesięcznie z pola stawki ogłoszenia (godziny, dni i lata przeliczone) albo None, gdy firma nie podała kwoty."""
    od, do = stawka_miesieczna(re.sub(r"\bb2b\b", "", str(o.get("salary") or ""), flags=re.I))
    return None if od is None else (od, do)


def czas_sortu(wartosc) -> float | None:
    """Znacznik czasu (sekundy UTC) z daty albo daty i godziny ISO; pusty albo zepsuty zapis to None (na koniec)."""
    tekst = str(wartosc or "").strip()
    if not tekst:
        return None
    try:
        t = datetime.datetime.fromisoformat(tekst)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=datetime.timezone.utc)
    return t.timestamp()


def odnosnik(
    k: Kolumna, aktywna: str, rosnaco: bool, kol: dict[str, Kolumna], adres, klasa: str = "cv-sort", aria_current: bool = False
) -> str:
    """Odnośnik sortowania po kolumnie `k`; aktywny niesie strzałkę kierunku. `adres(klucz, rosnaco)` składa adres listy."""
    nowy = po_kliku(k.klucz, aktywna, rosnaco, kol)
    cel = podpis(k.klucz, nowy, kol).rstrip(".")
    jest_akt = k.klucz == aktywna
    strzalka = f' <span class="cv-sort-strzalka" aria-hidden="true">{STRZALKI[rosnaco]}</span>' if jest_akt else ""
    cur = ' aria-current="true"' if aria_current and jest_akt else ""
    return (
        f'<a class="{klasa}" href="{escape(adres(k.klucz, nowy), quote=True)}" data-sort="{k.klucz}"{cur} '
        f'title="Ułóż listę: {escape(cel[:1].lower() + cel[1:], quote=True)}">{escape(k.napis)}{strzalka}</a>'
    )


def aria(klucze: tuple, aktywna: str, rosnaco: bool) -> str:
    """Atrybut `aria-sort` dla nagłówka, w którym stoi aktywna kolumna."""
    return f' aria-sort="{"ascending" if rosnaco else "descending"}"' if aktywna in klucze else ""


def z_parametrami(adres: str, klucz: str, rosnaco: bool) -> str:
    """Adres listy z jawnymi parametrami sortowania (każdy nagłówek mówi wprost, po czym i w którą stronę układa)."""
    lacznik = "&" if "?" in adres else "?"
    return f"{adres}{lacznik}sort={klucz}&kierunek={ROSNACO if rosnaco else MALEJACO}"
