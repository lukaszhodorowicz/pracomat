"""Zakładki, szybkie filtry i przypomnienie o oczekujących zgłoszeniach."""

from html import escape
from urllib.parse import urlencode

from automat import oferty_sort as osort, rama, stan_odpowiedzi as so
from automat.ikony import ikona
from automat.wyslane_wiersz import FILTRY_WYSLANYCH, KLASA_ETAPU, KOLUMNY_SORTU, SORT_DOMYSLNY

PROG_CISZY = 7
ETYKIETA_CISZY = f"Cisza ≥ {PROG_CISZY} dni"
OPIS_CISZY = f"Zgłoszenia w etapie „Czekam”, wysłane co najmniej {PROG_CISZY} dni temu."


def adres_listy(
    filtr: str, sort: str, rosnaco: bool, strona: int = 1, *, q: str = "", bez_potw: bool = False, dni30: bool = False, cisza: bool = False
) -> str:
    """Adres ekranu Wysłane z filtrem etapu, szybkimi filtrami, wyszukiwaniem i kolejnością."""
    pola: list[tuple[str, str]] = []
    if filtr != "wszystkie":
        pola.append(("stan", filtr))
    if q:
        pola.append(("q", q))
    if bez_potw:
        pola.append(("bez_potw", "1"))
    if dni30:
        pola.append(("dni", "30"))
    if cisza:
        pola.append(("cisza", "1"))
    pola.extend(osort.pola(sort, rosnaco, KOLUMNY_SORTU, SORT_DOMYSLNY))
    if strona > 1:
        pola.append(("strona", str(strona)))
    return "wyslane" + (f"?{urlencode(pola)}" if pola else "")


def _zakladki_etapow(wybrany: str, liczniki: dict[str, int], sort: str, rosnaco: bool, kw: dict) -> str:
    opisy = {"wszystkie": "Pokaż wszystkie wysłane zgłoszenia na jednym widoku.", **{kl: op for kl, _, _, _, op in so.STANY}}
    linki = []
    for klucz, (etykieta, _) in FILTRY_WYSLANYCH.items():
        adres = escape(adres_listy(klucz, sort, rosnaco, **kw), quote=True)
        akt = klucz == wybrany
        linki.append(
            f'<a href="{adres}" class="wyslane-stage-tab{" active" if akt else ""}"{" aria-current=\"true\"" if akt else ""}'
            f'{rama.atrybuty_podpowiedzi(opisy[klucz], "bottom")}>'
            f'<span class="wyslane-tab-dot is-{KLASA_ETAPU[klucz]}" aria-hidden="true"></span>'
            f'<span>{escape(etykieta)}</span><span class="wyslane-tab-count">{liczniki.get(klucz, 0)}</span></a>'
        )
    return (
        '<div class="wyslane-stage-tabs-row">'
        f'<nav class="wyslane-filtry wyslane-stage-tabs" aria-label="Etapy rekrutacji">{"".join(linki)}</nav></div>'
    )


def _szukaj_i_filtry(
    filtr: str, sort: str, rosnaco: bool, kw: dict, ile_bp: int, ile_cisza: int, ile_30: int, ile_pok: int, ile_all: int
) -> str:
    q, bez_potw, dni30, cisza = (kw[k] for k in ("q", "bez_potw", "dni30", "cisza"))
    ukryte = [
        f'<input type="hidden" name="{n}" value="{escape(v, quote=True)}">'
        for n, v in (
            ([("stan", filtr)] if filtr != "wszystkie" else [])
            + ([("bez_potw", "1")] if bez_potw else [])
            + ([("dni", "30")] if dni30 else [])
            + ([("cisza", "1")] if cisza else [])
            + osort.pola(sort, rosnaco, KOLUMNY_SORTU, SORT_DOMYSLNY)
        )
    ]
    wyczysc_q = (
        f'<a href="{escape(adres_listy(filtr, sort, rosnaco, **(kw | {"q": ""})), quote=True)}" '
        f'class="wyslane-search-clear" aria-label="Wyczyść wyszukiwanie"'
        f'{rama.atrybuty_podpowiedzi("Wyczyść wyszukiwanie", "bottom")}>{ikona("x", 13)}</a>'
        if q
        else ""
    )
    szukaj = (
        f'<form method="get" action="wyslane" class="cv-search-form wyslane-search-form">{"".join(ukryte)}'
        f'<div class="wyslane-search-wrap"><span class="wyslane-search-icon" aria-hidden="true">{ikona("search", 15)}</span>'
        f'<input type="search" name="q" value="{escape(q, quote=True)}" class="wyslane-search-input" '
        'placeholder="Szukaj po stanowisku, firmie, systemie rekrutacyjnym lub numerze oferty…" '
        f'aria-label="Szukaj wysłanych aplikacji">{wyczysc_q}</div></form>'
    )
    adres_bp = escape(adres_listy(filtr, sort, rosnaco, **(kw | {"bez_potw": not bez_potw})), quote=True)
    adres_30 = escape(adres_listy(filtr, sort, rosnaco, **(kw | {"dni30": not dni30})), quote=True)
    chip_bp = (
        f'<a href="{adres_bp}" class="wyslane-chip is-warn{" active" if bez_potw else ""}" '
        f'aria-pressed="{"true" if bez_potw else "false"}"'
        f'{rama.atrybuty_podpowiedzi("Zgłoszenia bez potwierdzenia z poczty, ekranu podziękowania ani serwera SMTP. Warto sprawdzić folder Spam.", "bottom")}>'
        f'{ikona("alert-triangle", 13)}<span>Bez potwierdzenia</span><span class="wyslane-chip-count">{ile_bp}</span></a>'
    )
    adres_cisza = escape(adres_listy(filtr, sort, rosnaco, **(kw | {"cisza": not cisza})), quote=True)
    chip_cisza = (
        f'<a href="{adres_cisza}" class="wyslane-chip{" active" if cisza else ""}" '
        f'aria-pressed="{str(cisza).lower()}"{rama.atrybuty_podpowiedzi(OPIS_CISZY, "bottom")}>'
        f'{ikona("clock", 13)}<span>{ETYKIETA_CISZY}</span><span class="wyslane-chip-count">{ile_cisza}</span></a>'
    )
    chip_30 = (
        f'<a href="{adres_30}" class="wyslane-chip{" active" if dni30 else ""}" '
        f'aria-pressed="{"true" if dni30 else "false"}"'
        f'{rama.atrybuty_podpowiedzi("Pokaż tylko zgłoszenia wysłane w ciągu ostatnich 30 dni.", "bottom")}>'
        f'{ikona("calendar", 13)}<span>Ostatnie 30 dni</span><span class="wyslane-chip-count">{ile_30}</span></a>'
    )
    ma_filtr = filtr != "wszystkie" or bool(q) or bez_potw or dni30 or cisza
    czysc = (
        f'<a href="wyslane" class="wyslane-clear-link"'
        f'{rama.atrybuty_podpowiedzi("Przywróć wszystkie etapy, wyłącz filtry i wyczyść wyszukiwanie.", "bottom")}>Wyczyść filtry</a>'
        if ma_filtr
        else ""
    )
    meta = "<span>Brak zgłoszeń</span>" if ile_all == 0 else f"<span>Pokazuję <strong>{ile_pok}</strong> z <strong>{ile_all}</strong></span>{czysc}"
    return (
        f'<div class="wyslane-search-and-filters">{szukaj}<div class="wyslane-quick-row">'
        f'<div class="wyslane-szybkie" role="group" aria-label="Szybkie filtry">'
        f'<span class="wyslane-quick-label">Szybkie filtry:</span>{chip_bp}{chip_cisza}{chip_30}</div>'
        f'<div class="wyslane-results-meta wyslane-szybkie">{meta}</div></div></div>'
    )


def baner_ciszy(ile: int, filtr: str, sort: str, rosnaco: bool, kw: dict) -> str:
    if not ile:
        return ""
    aktywny = kw["cisza"]
    etap = filtr if aktywny else "wszystkie"
    parametry = kw | {"cisza": not aktywny, "bez_potw": aktywny and kw["bez_potw"]}
    adres = escape(adres_listy(etap, sort, rosnaco, **parametry), quote=True)
    napis = "Filtr aktywny · Pokaż wszystkie" if aktywny else f"Pokaż czekające ≥ {PROG_CISZY} dni"
    if ile == 1:
        podmiot = "1 zgłoszenie czeka"
    elif 2 <= ile % 10 <= 4 and not 12 <= ile % 100 <= 14:
        podmiot = f"{ile} zgłoszenia czekają"
    else:
        podmiot = f"{ile} zgłoszeń czeka"
    return (
        '<section class="followup-banner" aria-live="polite">'
        f'<div class="followup-left" tabindex="0"{rama.atrybuty_podpowiedzi(OPIS_CISZY, "bottom")}>'
        f'<span class="followup-icon">{ikona("bell", 18)}</span><div class="followup-text">'
        f'<span class="followup-title">{podmiot} na odpowiedź co najmniej {PROG_CISZY} dni</span>'
        f'<span class="followup-info-dot">{ikona("info-circle", 14)}</span></div></div>'
        f'<a href="{adres}" class="btn-banner-amber{" active" if aktywny else ""}" '
        f'aria-pressed="{str(aktywny).lower()}"{rama.atrybuty_podpowiedzi(napis, "bottom")}>'
        f'{ikona("filter", 14)}<span>{napis}</span></a></section>'
    )


def kontrolki_listy(filtr, liczniki, sort, rosnaco, kw, ile_bp, ile_cisza, ile_30, ile_pok, ile_all):
    return (
        '<div class="wyslane-controls-head">'
        + _zakladki_etapow(filtr, liczniki, sort, rosnaco, kw)
        + _szukaj_i_filtry(filtr, sort, rosnaco, kw, ile_bp, ile_cisza, ile_30, ile_pok, ile_all)
        + "</div>"
    )
