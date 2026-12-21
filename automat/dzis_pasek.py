"""Pasek filtrów ekranu Dziś: szukanie, próg oceny, okres, kolejność kart i chipy źródeł (stan z `automat/dzis_filtry.py`).

Wszystkie elementy to zwykłe odnośniki i formularz GET; wybrana kolejność i filtry zostają w adresach.
"""

from __future__ import annotations

from html import escape

from automat import dzis_filtry as df
from automat import oferty_filtry as of
from automat import oferty_sort as osort
from automat import rama
from automat.ikony import ikona


def pasek_filtrow(filtry: df.FiltryDzis, zrodla_klucze: list[str]) -> str:
    ukryte = "".join(
        f'<input type="hidden" name="{escape(n, quote=True)}" value="{escape(v, quote=True)}">'
        for n, v in filtry.parametry(bez_q=True)
        if n != "oferta"
    )
    szukaj = (
        f'<form method="get" action="./" role="search" class="cv-dzis-f-search">{ukryte}'
        '<label class="form-label" for="szukaj">Szukaj</label><div class="cv-dzis-search-row"><div class="input-icon">'
        f'<span class="input-icon-addon">{ikona("search", 20)}</span>'
        f'<input id="szukaj" name="q" type="search" class="form-control" '
        f'placeholder="Stanowisko albo firma" value="{escape(filtry.q, quote=True)}"></div>'
        '<button type="submit" class="btn btn-primary">Szukaj</button></div></form>'
    )
    chipy = []
    for kl in zrodla_klucze:
        aktywne = filtry.czy_zrodlo_aktywne(kl)
        nazwa = escape(of.nazwa_portalu(kl), quote=True)
        przelacz = escape(filtry.adres_przelacz_zrodlo(kl, zrodla_klucze), quote=True)
        tylko = escape(filtry.adres(zrodla=(kl,), zrodla_brak=False, oferta=""), quote=True)
        kolor = df.kolor_portalu(kl) if aktywne else "#c9ced6"
        chipy.append(
            '<span class="cv-dzis-chip-grupa">'
            f'<a href="{przelacz}" class="cv-dzis-chip{" on" if aktywne else ""}" role="button" '
            f'aria-pressed="{str(aktywne).lower()}">'
            f'<span class="cv-dzis-chip-dot" style="background:{kolor}" aria-hidden="true"></span>{nazwa}</a>'
            f'<a href="{tylko}" class="cv-dzis-chip-tylko" aria-label="Pokaż tylko źródło {nazwa}">tylko to</a></span>'
        )
    if filtry.aktywne:
        bez_filtrow = df.FiltryDzis(sort=filtry.sort, kierunek=filtry.kierunek).adres()
        chipy.append(f'<a href="{escape(bez_filtrow, quote=True)}" class="btn btn-sm btn-ghost-secondary">Wyczyść filtry</a>')
    zrodla_html = (
        f'<div class="cv-dzis-f-src"><span class="form-label">Źródło</span><div class="cv-dzis-chips">{"".join(chipy)}</div></div>'
        if chipy
        else ""
    )
    progi = "".join(
        f'<a href="{escape(filtry.adres(ocena_od=w_, oferta=""), quote=True)}" '
        f'class="btn{" btn-primary" if filtry.ocena_od == w_ else ""}"'
        f'{" aria-current=\"true\"" if filtry.ocena_od == w_ else ""}>{escape(et)}</a>'
        for w_, et in df.PROGI
    )
    okresy = "".join(
        f'<a href="{escape(filtry.adres(kiedy=w_, oferta=""), quote=True)}" '
        f'class="btn{" btn-primary" if filtry.kiedy == w_ else ""}"'
        f'{" aria-current=\"true\"" if filtry.kiedy == w_ else ""}>{escape(et)}</a>'
        for w_, et in df.OKRESY
    )
    kol, sort, rosnaco = df.KOLUMNY_SORTU, filtry.sort_kolumna, filtry.sort_rosnaco
    kolejnosc = "".join(
        osort.odnosnik(k, sort, rosnaco, kol, filtry.adres_sortu, "btn btn-primary" if k.klucz == sort else "btn", aria_current=True)
        for k in kol.values()
    )
    return (
        '<div class="card" id="cv-dzis-filters"><div class="card-body cv-dzis-filters">'
        f'{szukaj}'
        f'<div class="cv-dzis-f-group"><span class="form-label">Ocena od</span>'
        f'<div class="btn-group w-100" role="group" aria-label="Ocena od">{progi}</div></div>'
        f'<div class="cv-dzis-f-group"><span class="form-label">Kiedy</span>'
        f'<div class="btn-group w-100" role="group" aria-label="Kiedy znaleziona">{okresy}</div></div>'
        f'<div class="cv-dzis-f-group cv-dzis-f-sort"><span class="form-label">Kolejność</span>'
        f'<div class="btn-group w-100 flex-wrap" role="group" aria-label="Kolejność listy">{kolejnosc}</div></div>'
        f"{zrodla_html}</div></div>" + rama.wskaznik_listy()
    )
