"""Wyszukiwanie i szybkie filtry listy faktów."""

from automat import baza_czytaj as bc
from automat import baza_gotowosc as bg
from automat import rama
from automat.ikony import ikona

FILTRY = (
    ("all", "Wszystkie", "", "Wszystkie wpisy w dziale."),
    ("numeric", "Z liczbą", "", "Wpisy zawierające liczbę, procent lub skalę."),
    ("boundary", "Granice", " boundary-chip", "Granice zakresu, których automat nie wyolbrzymia."),
    ("ban", "Zakazy", " ban-chip", "Tematy wykluczone ze wszystkich CV."),
)


def rodzaje(wpis: dict) -> list[str]:
    return [
        klucz for klucz, pasuje in (
            ("all", True),
            ("numeric", bg.z_liczba(wpis["tresc"])),
            ("boundary", wpis["znacznik"] == bc.GRANICA),
            ("ban", wpis["znacznik"] == bc.ZAKAZ),
        ) if pasuje
    ]


def pasek(wpisy: list[dict]) -> str:
    liczniki = [rodzaje(wpis) for wpis in wpisy]
    przyciski = "".join(
        f'<button type="button" class="filter-chip{klasa}{" active" if klucz == "all" else ""}" '
        f'data-fact-filter="{klucz}" aria-pressed="{"true" if klucz == "all" else "false"}"'
        f'{rama.atrybuty_podpowiedzi(opis)}>{etykieta}'
        f'<span class="chip-count">{sum(klucz in r for r in liczniki)}</span></button>'
        for klucz, etykieta, klasa, opis in FILTRY
    )
    szukaj = "Szukaj faktu, firmy, liczby, granicy lub zakazu…"
    return (
        '<div class="search-and-filters"><div class="search-wrap">'
        f'<span class="search-icon">{ikona("search", 16)}</span>'
        f'<input type="search" class="search-input" data-fact-search aria-label="Szukaj wpisów w bazie" placeholder="{szukaj}">'
        '<button type="button" class="search-clear" data-fact-clear-search aria-label="Wyczyść wyszukiwanie" hidden>✕</button>'
        '</div><div class="quick-filters-row">'
        f'<div class="quick-filters-group" role="group" aria-label="Szybkie filtry wpisów">{przyciski}</div>'
        f'<div class="results-meta"><span aria-live="polite">Pokazuję <strong data-fact-count>{len(wpisy)}</strong>'
        f' z <strong>{len(wpisy)}</strong></span>'
        '<button type="button" class="text-link-btn" data-fact-reset hidden>Wyczyść</button></div></div></div>'
    )


def stronicowanie() -> str:
    return (
        '<nav class="facts-pagination" aria-label="Strony wpisów" data-fact-pagination hidden>'
        '<button type="button" class="cv-btn-outline cv-btn-sm" data-fact-page="-1">Poprzednia</button>'
        '<span data-fact-page-number aria-live="polite"></span>'
        '<button type="button" class="cv-btn-outline cv-btn-sm" data-fact-page="1">Następna</button></nav>'
    )
