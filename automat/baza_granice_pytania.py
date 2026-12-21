"""Pytania-wybory o granice (paczka 3) i deklaracje ogólne (paczka 4): tylko kategorie, których baza jeszcze nie pokrywa.

Pokrycie kategorii czyta z istniejących linii `⛔`/`⚠` (stanowisko, branża, AI, kod, języki) i z sekcji pliku
deklaracji (forma, godziny, relokacja). Opcje stanowisk to szukane stanowiska z kreatora plus te same na
innym szczeblu, bez stanowisk, które kandydat pełnił. Szablony linii z wyborów są w `baza_granice`.
"""

from __future__ import annotations

import re

from automat.baza_granice import (
    AI,
    BRANZE,
    DEKLARACJE,
    FORMY,
    GODZINY,
    JEZYKI,
    KOD,
    POZIOMY,
    RELOKACJA,
    SEKCJE,
)

PREFIKSY = (
    "starszy specjalista",
    "młodszy specjalista",
    "specjalistka",
    "specjalista",
    "asystentka",
    "asystent",
    "kierowniczka",
    "kierownik",
    "dyrektorka",
    "dyrektor",
    "koordynatorka",
    "koordynator",
)
POKREWNE = ("asystent", "specjalista", "kierownik", "dyrektor")
RX_AI = re.compile(r"\bAI\b")
MAKS_STANOWISK = 8


def _granice(wpisy: list[dict]) -> list[dict]:
    return [w for w in wpisy if w["znacznik"]]


def pokryte(wpisy: list[dict]) -> set[str]:
    """Kategorie granic i deklaracji, które baza już ma (nie pytamy o nie drugi raz)."""
    g, wynik = _granice(wpisy), set()
    if any(w["nazwa"].startswith("Stanowisko „") for w in g):
        wynik.add("stanowisko")
    if any("Branż" in w["sekcja"] or w["nazwa"].startswith("Branża") for w in g):
        wynik.add("branza")
    if any(RX_AI.search(w["sekcja"]) or RX_AI.search(w["tresc"]) for w in g):
        wynik.add("ai")
    if any(
        "Kod" in w["sekcja"]
        or w["nazwa"] == "Kod"
        or "HTML" in w["tresc"]
        or "programow" in w["tresc"]
        for w in g
    ):
        wynik.add("kod")
    for kat in ("forma", "godziny", "relokacja"):
        klucz = SEKCJE[kat].split()[0].casefold()
        if any(
            w["plik"] == DEKLARACJE
            and (klucz in w["sekcja"].casefold() or klucz in w["nazwa"].casefold())
            for w in wpisy
        ):
            wynik.add(kat)
    return wynik


def jezyki_bez_granicy(wpisy: list[dict]) -> list[str]:
    """Języki z pliku języków (pogrubiona nazwa), które nie są ojczyste i nie mają jeszcze `⛔`/`⚠`."""
    j = [w for w in wpisy if w["plik"] == JEZYKI]
    nazwy = [
        w["nazwa"]
        for w in j
        if w["nazwa"] and not w["znacznik"] and "ojczyst" not in w["tresc"].casefold()
    ]
    wynik = []
    for n in dict.fromkeys(nazwy):
        ma = any(
            w["znacznik"]
            and (w["nazwa"] == n or w["sekcja"].casefold().startswith(n.casefold()))
            for w in j
        )
        if not ma:
            wynik.append(n)
    return wynik


def _norm(t: str) -> str:
    return " ".join(t.casefold().split())


def stanowiska_pokrewne(szukane: list[str], pelnione: list[str] = ()) -> list[str]:
    """Szukane stanowiska plus te same z innym szczeblem (asystent / specjalista / kierownik / dyrektor), bez pełnionych."""
    wynik = []
    for s in szukane:
        s = " ".join(str(s).split())
        if not s:
            continue
        wynik.append(s)
        niski = s.casefold()
        p = next((x for x in PREFIKSY if niski.startswith(x + " ")), None)
        if p:
            wynik += [f"{q}{s[len(p) :]}" for q in POKREWNE]
    pelne = {_norm(x) for x in pelnione}
    return [x for x in dict.fromkeys(wynik) if _norm(x) not in pelne][:MAKS_STANOWISK]


def _pytanie(
    kat: str, paczka: int, typ: str, tresc: str, opcje: list, **kontekst
) -> dict:
    return {
        "paczka": paczka,
        "rodzaj": "granica" if paczka == 3 else "deklaracja",
        "typ": typ,
        "tresc": tresc,
        "opcje": list(opcje),
        "kontekst": {"kategoria": kat, **kontekst},
    }


def pytania(
    wpisy: list[dict], stanowiska: list[str] = ()
) -> tuple[list[dict], list[dict]]:
    """(pytania paczki 3, pytania paczki 4) dla kategorii, których baza nie pokrywa."""
    jest = pokryte(wpisy)
    pelnione = [
        w["tresc"].split("—", 1)[-1].strip(" .")
        for w in wpisy
        if w["nazwa"] == "Stanowisko"
    ]
    p3, p4 = [], []
    opcje = stanowiska_pokrewne(list(stanowiska), pelnione)
    if "stanowisko" not in jest and opcje:
        p3.append(
            _pytanie(
                "stanowisko",
                3,
                "wybor_wiele",
                "Których z tych stanowisk nie było dotąd w Twojej pracy pod taką nazwą? Zaznacz wszystkie.",
                opcje,
            )
        )
    if "branza" not in jest:
        p3.append(
            _pytanie(
                "branza",
                3,
                "wybor_wiele",
                "W których z tych branż nie masz doświadczenia? Zaznacz wszystkie.",
                BRANZE,
            )
        )
    if "ai" not in jest:
        p3.append(
            _pytanie(
                "ai",
                3,
                "wybor_wiele",
                "Co naprawdę robisz z AI w pracy? Zaznacz wszystko, co pasuje.",
                [v[0] for v in AI.values()],
            )
        )
    for j in jezyki_bez_granicy(wpisy):
        p3.append(
            _pytanie(
                "jezyk",
                3,
                "jezyk",
                f"{j}: jaki masz poziom i czy używasz go w pracy na co dzień?",
                POZIOMY,
                jezyk=j,
            )
        )
    if "kod" not in jest:
        p3.append(
            _pytanie("kod", 3, "wybor", "Jak wygląda Twoja praca z kodem?", list(KOD))
        )
    if "forma" not in jest:
        p4.append(
            _pytanie(
                "forma",
                4,
                "wybor_wiele",
                "Na jakiej umowie i w jakim wymiarze chcesz pracować? Zaznacz wszystko, co pasuje.",
                FORMY,
            )
        )
    if "godziny" not in jest:
        p4.append(
            _pytanie(
                "godziny", 4, "wybor", "W jakich godzinach pracujesz?", list(GODZINY)
            )
        )
    if "relokacja" not in jest:
        p4.append(
            _pytanie(
                "relokacja",
                4,
                "wybor",
                "Czy przeprowadzisz się dla pracy?",
                list(RELOKACJA),
            )
        )
    return p3, p4
