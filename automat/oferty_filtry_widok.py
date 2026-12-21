"""Kontrolki wyszukiwania i filtrowania ekranu Oferty."""

from __future__ import annotations

from collections import Counter
from html import escape

from automat import oferty_czas as oczas, oferty_filtry as f, oferty_liczniki as ol, oferty_magazyn as om, oferty_stan as ostan, rama
from automat.ikony import ikona as ikona_tabler
from automat.oferty_tabela import KOLORY_PORTALI, KOLOR_PORTALU_DOMYSLNY
from automat.oferty_tryb import TRYBY

# (kolor kropki, opis do data-tooltip) dla filtra „Ocena automatu”
WERDYKTY_META: dict[str, tuple[str, str]] = {
    "": ("", "Pokaż oferty z dowolną oceną automatu"),
    "pasuje": ("var(--sem-green-dot)", "Spełnia Twoje kryteria i przekracza próg dopasowania"),
    "ponizej-progu": ("var(--sem-gray-dot)", "Ocena poniżej ustawionego progu minimalnego"),
    "do-potwierdzenia": ("var(--sem-amber-dot)", "Dobre dopasowanie, ale wymaga potwierdzenia szczegółów"),
    "nie-pasuje": ("#94a3b8", "Niezgodne z twardymi kryteriami odsiewu"),
    "bez-oceny": ("#f59e0b", "Brak wyniku automatycznej oceny dla ogłoszenia"),
}


def _ukryte_pola_szukania(filtry: f.Filtry) -> str:
    return "".join(
        f'<input type="hidden" name="{n}" value="{escape(v, quote=True)}">'
        for n, v in filtry.pola(bez_q=True)
    )


def _szukaj(filtry: f.Filtry) -> str:
    wyczysc_q = (
        f'<a href="{escape(filtry.adres(q="", strona=1), quote=True)}" class="search-clear visible" '
        f'aria-label="Wyczyść wyszukiwanie"{rama.atrybuty_podpowiedzi("Wyczyść wyszukiwanie", "top")}>✕</a>'
        if filtry.q
        else ""
    )
    otwarte = bool(filtry.ocena or filtry.tryb)
    liczba = int(bool(filtry.ocena)) + int(bool(filtry.tryb))
    badge = f'<span class="filter-badge-count">{liczba}</span>' if liczba else ""
    return (
        '<form method="get" action="oferty" role="search" class="filter-search-row cv-search-form">'
        f"{_ukryte_pola_szukania(filtry)}"
        '<label class="sr-only" for="o-szukaj">Szukaj</label>'
        '<div class="search-box">'
        f"{ikona_tabler('search', 17)}"
        f'<input id="o-szukaj" type="text" name="q" value="{escape(filtry.q, quote=True)}" autocomplete="off" '
        'placeholder="Szukaj po stanowisku, firmie, numerze (#1248) lub wklej link ogłoszenia…">'
        f"{wyczysc_q}"
        '<kbd class="kbd-hint" data-tooltip="Skrót: naciśnij /, aby wyszukać">/</kbd></div>'
        f'<button type="button" class="btn-more-filters" aria-controls="o-wiecej-filtrow" aria-expanded="{str(otwarte).lower()}">'
        f'{ikona_tabler("filter-lines", 15)}Więcej filtrów{badge}</button></form>'
    )


def _progi_oceny(filtry: f.Filtry) -> str:
    przyciski = [
        f'<a href="{escape(filtry.adres(ocena_od=wartosc, strona=1), quote=True)}" '
        f'class="{"seg-btn active" if filtry.ocena_od == wartosc else "seg-btn"}"'
        f'{" aria-current=\"true\"" if filtry.ocena_od == wartosc else ""}>{escape(etykieta)}</a>'
        for wartosc, etykieta in f.PROGI_WIDOKU
    ]
    tip = rama.atrybuty_podpowiedzi("Pokaż oferty z oceną dopasowania co najmniej od wybranego progu", "top")
    return (
        f'<div class="facet-group"><span class="facet-label"{tip}>Ocena od:</span>'
        f'<div class="seg-group" role="group" aria-label="Ocena od">{"".join(przyciski)}</div></div>'
    )


def _okresy(w, filtry: f.Filtry) -> str:
    przyciski = [
        f'<a href="{escape(adres, quote=True)}" class="{"seg-btn active" if wl else "seg-btn"}"'
        f'{" aria-current=\"true\"" if wl else ""}>{escape(napis)}</a>'
        for napis, adres, wl in filtry.szybkie(w.dzis_warszawa)
    ]
    wlasny = oczas.wlasny(filtry.od, filtry.do)
    przyciski.append(
        f'<button type="button" class="{"seg-btn active" if wlasny else "seg-btn"}" aria-controls="o-wlasny-zakres" '
        f'aria-expanded="{str(wlasny).lower()}"{rama.atrybuty_podpowiedzi("Wybierz dzień, godzinę i minutę od-do", "top")}>'
        "Własny zakres</button>"
    )
    tip = rama.atrybuty_podpowiedzi("Zawęź listę do ofert znalezionych w wybranym okresie", "top")
    return (
        f'<div class="facet-group"><span class="facet-label"{tip}>Kiedy znaleziona:</span>'
        f'<div class="seg-group" role="group" aria-label="Kiedy znaleziona">{"".join(przyciski)}</div></div>'
    )


def _wlasny_zakres(filtry: f.Filtry) -> str:
    """Formularz „Własny zakres”: pola od i do z datą, godziną i minutą (Europe/Warsaw); puste „do” znaczy „teraz”."""
    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(v, quote=True)}">'
        for n, v in filtry.pola() if n not in ("od", "do", "okres")
    )
    pola = "".join(
        f'<label class="cv-zakres-pole"><span class="facet-label">{napis}</span>'
        f'<input type="datetime-local" step="60" name="{nazwa}" '
        f'value="{escape(wartosc if oczas.ma_godzine(wartosc) else "", quote=True)}"{dodatek}></label>'
        for napis, nazwa, wartosc, dodatek in (
            ("od", "od", filtry.od, " required"),
            ("do", "do", filtry.do, ' aria-describedby="o-zakres-teraz"'),
        )
    )
    zamkniete = "" if oczas.wlasny(filtry.od, filtry.do) else " hidden"
    return (
        f'<div class="disclosure-row" id="o-wlasny-zakres"{zamkniete}>'
        '<form method="get" action="oferty" class="cv-zakres-form" aria-label="Własny zakres">'
        f'{ukryte}{pola}<span class="cv-zakres-teraz" id="o-zakres-teraz">Puste „do” = teraz</span>'
        '<button type="submit" class="cv-btn-outline cv-btn-sm">Pokaż</button></form></div>'
    )


def _zrodla(w, filtry: f.Filtry) -> tuple[str, str]:
    wystapienia = Counter(o["portal"] for o in ol.katalog_ofert(w) if o.get("portal"))
    klucze = sorted(
        wystapienia.keys() | set(filtry.portale),
        key=lambda p: (-wystapienia[p], f.nazwa_portalu(p).casefold(), p),
    )
    chipy = []
    for kl in klucze:
        wl = kl in filtry.portale
        nowe = tuple(p for p in filtry.portale if p != kl) if wl else (*filtry.portale, kl)
        adres = filtry.adres(portale=nowe, strona=1)
        kolor = KOLORY_PORTALI.get(kl, KOLOR_PORTALU_DOMYSLNY)
        klasa = "facet-chip active" if wl else "facet-chip"
        nazwa = f.nazwa_portalu(kl)
        tip = rama.atrybuty_podpowiedzi(f"{'Usuń' if wl else 'Wybierz'} źródło {nazwa}", "top")
        chipy.append(
            f'<a href="{escape(adres, quote=True)}" class="{klasa}" aria-pressed="{str(wl).lower()}"{tip}>'
            f'<span class="portal-dot" style="background:{kolor}" aria-hidden="true"></span>{escape(nazwa)}</a>'
        )
    przycisk, reszta = "", ""
    if len(chipy) > 6:
        liczba = len(chipy) - 6
        aktywne = sum(kl in filtry.portale for kl in klucze[6:])
        otwarte = bool(aktywne)
        tekst_rozwin = f"+ {liczba} innych" + (f" ({aktywne})" if aktywne else "")
        zamkniete = "" if otwarte else " hidden"
        przycisk = (
            '<button type="button" class="facet-chip toggle-more" aria-controls="o-wiecej-zrodel" '
            f'aria-expanded="{str(otwarte).lower()}" data-tekst-rozwin="{tekst_rozwin}" data-tekst-zwin="Zwiń pozostałe">'
            f'<span>{"Zwiń pozostałe" if otwarte else tekst_rozwin}</span></button>'
        )
        reszta = (
            f'<div class="disclosure-row" id="o-wiecej-zrodel"{zamkniete}>'
            f'<span class="facet-label">Pozostałe portale ({liczba}):</span>'
            f'<div class="chip-group">{"".join(chipy[6:])}</div></div>'
        )
    glowne = (
        '<div class="facet-group"><span class="facet-label">Źródło:</span>'
        f'<div class="chip-group" role="group" aria-label="Źródło">{"".join(chipy[:6])}{przycisk}</div></div>'
    )
    return glowne, reszta


def _ocena_automatu(filtry: f.Filtry) -> str:
    przyciski = []
    for kl in ("", "pasuje", "do-potwierdzenia", "ponizej-progu", "nie-pasuje", "bez-oceny"):
        slowo = dict(om.OCENY_FILTRA).get(kl, "Wszystkie")
        aktywna = filtry.ocena == kl
        kolor, opis = WERDYKTY_META.get(kl, ("", slowo))
        kropka = f'<span class="portal-dot" style="background:{kolor}" aria-hidden="true"></span>' if kolor else ""
        przyciski.append(
            f'<a href="{escape(filtry.adres(ocena=kl, strona=1), quote=True)}" '
            f'class="{"facet-chip active" if aktywna else "facet-chip"}"'
            f'{" aria-current=\"true\"" if aktywna else ""}{rama.atrybuty_podpowiedzi(opis, "top")}>{kropka}{escape(slowo)}</a>'
        )
    tip_lbl = rama.atrybuty_podpowiedzi("Filtruj po werdykcie automatycznego odsiewu", "top")
    return (
        '<div class="facet-group">'
        f'<span class="facet-label"{tip_lbl}>Werdykt automatu:</span>'
        f'<div class="chip-group" role="group" aria-label="Werdykt automatu">{"".join(przyciski)}</div></div>'
    )


def _tryb_pracy(filtry: f.Filtry) -> str:
    przyciski = []
    for tryb in ("", *TRYBY):
        aktywny = filtry.tryb == tryb
        adres = escape(filtry.adres(tryb=tryb, strona=1), quote=True)
        przyciski.append(
            f'<a href="{adres}" class="seg-btn{" active" if aktywny else ""}"'
            f'{" aria-current=\"true\"" if aktywny else ""}>{tryb or "Wszystkie"}</a>'
        )
    return (
        '<div class="facet-group"><span class="facet-label">Tryb pracy:</span>'
        f'<div class="seg-group" role="group" aria-label="Tryb pracy">{"".join(przyciski)}</div></div>'
    )


def _pasek_aktywnych_filtrow(filtry: f.Filtry) -> str:
    if not filtry.aktywne:
        return ""
    chipy: list[tuple[str, str]] = []
    if filtry.q:
        chipy.append((f"Szukaj: „{filtry.q}”", filtry.adres(q="", strona=1)))
    if filtry.zakladka:
        chipy.append((f"Zakładka: {dict(ostan.ZAKLADKI).get(filtry.zakladka, filtry.zakladka)}", filtry.adres(zakladka="", strona=1)))
    if filtry.ocena_od:
        chipy.append((f"Ocena od: {dict(f.PROGI_WIDOKU).get(filtry.ocena_od, filtry.ocena_od + "%+")}", filtry.adres(ocena_od="", strona=1)))
    if filtry.od or filtry.do or filtry.ostatnie:
        et = oczas.opis(filtry.od, filtry.do, filtry.ostatnie)
        chipy.append((f"Znaleziona: {et}", filtry.adres(od="", do="", ostatnie="", strona=1)))
    if filtry.bez_zrodel:
        chipy.append(("Źródło: żadne", filtry.adres(portale=(), bez_zrodel=False, strona=1)))
    for p in filtry.portale:
        chipy.append((f"Źródło: {f.nazwa_portalu(p)}", filtry.adres(portale=tuple(x for x in filtry.portale if x != p), strona=1)))
    if filtry.ocena:
        chipy.append((f"Werdykt automatu: {dict(om.OCENY_FILTRA).get(filtry.ocena, filtry.ocena)}", filtry.adres(ocena="", strona=1)))
    if filtry.tryb:
        chipy.append((f"Tryb pracy: {filtry.tryb}", filtry.adres(tryb="", strona=1)))
    if filtry.stan:
        chipy.append((f"Stan: {dict(ostan.OPCJE).get(filtry.stan, filtry.stan)}", filtry.adres(stan="", strona=1)))
    if filtry.przejrzane:
        chipy.append(("Przejrzane", filtry.adres(przejrzane=False, strona=1)))
    if filtry.zalegle:
        chipy.append(("Zaległe", filtry.adres(zalegle=False, strona=1)))

    elementy = "".join(
        f'<a href="{escape(adres, quote=True)}" class="active-chip" aria-label="Usuń filtr: {escape(etykieta, quote=True)}"'
        f'{rama.atrybuty_podpowiedzi("Kliknij, aby usunąć ten filtr", "top")}>{escape(etykieta)} {ikona_tabler("x", 13)}</a>'
        for etykieta, adres in chipy
    )
    reset_url = f.Filtry(sort=filtry.sort, kierunek=filtry.kierunek, na_stronie=filtry.na_stronie).adres()
    wyczysc = (
        f'<a class="cv-btn-outline cv-btn-sm cv-clear" href="{escape(reset_url, quote=True)}"'
        f'{rama.atrybuty_podpowiedzi("Usuń wszystkie aktywne filtry", "top")}>{ikona_tabler("x", 14)}Wyczyść wszystkie filtry</a>'
    )
    return f'<div class="active-filters-bar"><div class="active-chips-list">{elementy}</div>{wyczysc}</div>'


def pasek_filtrow(w, filtry: f.Filtry) -> str:
    """Karta filtrów bez `<select>`: wyszukiwanie, ocena od, kiedy znaleziona (z własnym zakresem od-do), chipy źródeł, ocena automatu i pasek aktywnych filtrów."""
    zrodla, pozostale = _zrodla(w, filtry)
    zamkniete = "" if filtry.ocena or filtry.tryb else " hidden"
    return (
        '<section class="filter-card" id="cv-oferty-filters" aria-label="Wyszukiwanie i filtry">'
        f"{_szukaj(filtry)}"
        f'<div class="facets-row">{_progi_oceny(filtry)}{_okresy(w, filtry)}{zrodla}</div>{_wlasny_zakres(filtry)}{pozostale}'
        f'<div class="disclosure-row" id="o-wiecej-filtrow"{zamkniete}>'
        f'{_ocena_automatu(filtry)}{_tryb_pracy(filtry)}</div>{_pasek_aktywnych_filtrow(filtry)}'
        "</section>"
    )
