"""Granice i deklaracje z wyborów w rozmowie: gotowe pytania-wybory i szablony linii `⛔`/`⚠`, bez modelu.

Kategorie granic (paczka 3): stanowisko, branża, AI, język, kod. Deklaracje ogólne (paczka 4): forma
zatrudnienia, godziny, relokacja. Pytania o te kategorie układa `baza_granice_pytania`; `propozycje(dane, pytanie, wybor)` zamienia wybór użytkownika na propozycje linii
(`baza_propozycja`), które zapisują się dopiero po zatwierdzeniu.

Wybór: lista zaznaczonych opcji (wybor_wiele), jedna opcja (wybor) albo {"poziom", "codziennie"} (jezyk).
"""

from __future__ import annotations

from automat import baza_czytaj as bc
from automat import baza_propozycja as bp

BRAKI = "00-rdzen/swiadome-braki.md"
JEZYKI = "00-rdzen/jezyki.md"
DEKLARACJE = "00-rdzen/deklaracje-ogolne.md"
SEKCJE = {
    "stanowisko": "Stanowiska bez doświadczenia",
    "branza": "Branże bez doświadczenia",
    "ai": "AI — granice tego, co wolno deklarować",
    "kod": "Kod i praca z zespołem technicznym",
    "forma": "Forma zatrudnienia i wymiar",
    "godziny": "Godziny i strefa czasowa",
    "relokacja": "Relokacja",
}
BRANZE = (
    "finanse i bankowość",
    "medycyna i farmacja",
    "e-commerce",
    "IT i oprogramowanie",
    "przemysł i produkcja",
    "edukacja",
    "nieruchomości",
    "turystyka",
    "administracja publiczna",
    "dobra szybkozbywalne (FMCG)",
)
# klucz → (opcja na ekranie, opis do granicy w trzeciej osobie)
AI = {
    "asystenci": ("Używam asystentów AI do tekstów", "używa asystentów AI do tekstów"),
    "narzedzia": ("Wdrażam gotowe narzędzia AI w firmie", "wdraża gotowe narzędzia AI"),
    "automatyzacje": ("Buduję automatyzacje z AI", "buduje automatyzacje z AI"),
    "programuje": ("Programuję z użyciem AI (API, kod)", "programuje z użyciem AI"),
    "modele": ("Trenuję albo dostrajam modele", "trenuje albo dostraja modele"),
}
POZIOMY = ("A1", "A2", "B1", "B2", "C1", "C2", "ojczysty")
KOD = {
    "Nie programuję": ("⛔", "**Kod** — nie programuje; nie pisz o programowaniu."),
    "Znam podstawy HTML i CSS": (
        "⚠",
        "**Kod** — podstawy HTML i CSS; nie pisz o programowaniu.",
    ),
    "Piszę proste skrypty": (
        "⚠",
        "**Kod** — pisze proste skrypty; nie pisz o programowaniu zawodowym.",
    ),
    "Programuję zawodowo": None,
}
FORMY = ("umowa o pracę", "B2B", "umowa zlecenie", "pełny etat", "część etatu")
GODZINY = {
    "Stałe godziny, mniej więcej 9–17": "Pracuje w stałych godzinach, mniej więcej 9–17.",
    "Elastyczne godziny": "Pracuje w elastycznych godzinach.",
    "Mogę pracować także wieczorami": "Może pracować także wieczorami.",
}
RELOKACJA = {
    "Nie przeprowadzę się": (
        "⛔",
        "**Relokacja** — bez przeprowadzki; nie deklaruj gotowości do relokacji.",
    ),
    "Tylko w Polsce i po rozmowie": (
        "⚠",
        "**Relokacja** — tylko w Polsce i po rozmowie z pracodawcą; nie deklaruj wyjazdów zagranicznych.",
    ),
    "Także za granicę": ("", "**Relokacja** — możliwa także za granicą."),
}


def _lista(wybor) -> list[str]:
    if isinstance(wybor, str):
        wybor = [wybor]
    return [" ".join(str(x).split()) for x in (wybor or []) if str(x).strip()]


def linie(
    kategoria: str, wybor, kontekst: dict | None = None
) -> list[tuple[str, str, str, str]]:
    """Linie z wyboru: [(plik, sekcja, znacznik, treść)]; pusta lista = nic do zapisania."""
    kontekst = kontekst or {}
    w = _lista(wybor) if kategoria != "jezyk" else wybor
    if kategoria == "stanowisko":
        return [
            (
                BRAKI,
                SEKCJE[kategoria],
                bc.ZAKAZ,
                f"**Stanowisko „{x}”** — nie pełnione pod tą nazwą; nie wpisuj go do CV ani listu.",
            )
            for x in w
        ]
    if kategoria == "branza":
        return [
            (
                BRAKI,
                SEKCJE[kategoria],
                bc.ZAKAZ,
                f"**Branża „{x}”** — brak doświadczenia w tej branży; nie sugeruj go.",
            )
            for x in w
        ]
    if kategoria == "ai":
        robi = [AI[k][1] for k in AI if AI[k][0] in w]
        nie = [AI[k][1] for k in AI if AI[k][0] not in w]
        if not robi:
            return [
                (
                    BRAKI,
                    SEKCJE["ai"],
                    bc.ZAKAZ,
                    "**AI** — nie używa narzędzi AI w pracy; nie pisz o AI.",
                )
            ]
        reszta = f"; nie pisz, że {' ani '.join(nie)}" if nie else ""
        return [
            (BRAKI, SEKCJE["ai"], bc.GRANICA, f"**AI** — {', '.join(robi)}{reszta}.")
        ]
    if kategoria == "kod":
        szablon = KOD.get(w[0]) if w else None
        return [(BRAKI, SEKCJE["kod"], *szablon)] if szablon else []
    if kategoria == "jezyk":
        poziom = str((wybor or {}).get("poziom", "")).strip()
        if poziom not in POZIOMY or poziom == "ojczysty":
            return []
        jezyk = kontekst["jezyk"]
        codziennie = (
            ", używany w pracy na co dzień"
            if (wybor or {}).get("codziennie")
            else ", nie w codziennej pracy"
        )
        return [
            (
                JEZYKI,
                f"{jezyk} — luki i zakazy",
                bc.GRANICA,
                f"**{jezyk}** — poziom {poziom}{codziennie}; nie podawaj wyższego poziomu.",
            )
        ]
    if kategoria == "forma":
        return (
            [
                (
                    DEKLARACJE,
                    SEKCJE["forma"],
                    "",
                    f"{', '.join(w)[:1].upper()}{', '.join(w)[1:]}.",
                )
            ]
            if w
            else []
        )
    if kategoria == "godziny":
        return (
            [(DEKLARACJE, SEKCJE["godziny"], "", GODZINY[w[0]])]
            if w and w[0] in GODZINY
            else []
        )
    if kategoria == "relokacja":
        return (
            [(DEKLARACJE, SEKCJE["relokacja"], *RELOKACJA[w[0]])]
            if w and w[0] in RELOKACJA
            else []
        )
    raise ValueError(f"nieznana kategoria {kategoria!r}")


def propozycje(dane, pytanie: dict, wybor) -> list[dict]:
    """Propozycje linii z wyboru użytkownika (do pokazania i zatwierdzenia); opcje spoza pytania są pomijane."""
    kontekst = pytanie.get("kontekst", {})
    if pytanie.get("typ") in ("wybor", "wybor_wiele"):
        wybor = [x for x in _lista(wybor) if x in pytanie.get("opcje", [])]
        if pytanie["typ"] == "wybor":
            wybor = wybor[:1]
    return [
        bp.nowa(pytanie.get("id", ""), plik, sekcja, tresc, znak, dane)
        for plik, sekcja, znak, tresc in linie(kontekst["kategoria"], wybor, kontekst)
    ]
