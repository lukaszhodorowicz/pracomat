"""Górna sekcja zaległości („Starsze niż wczoraj” i „Nieocenione”) na ekranie Do zrobienia (`/`)."""

from __future__ import annotations

from automat import (
    dzis_karta as dk,
    dzis_pozycje as dpoz,
    dzis_szczegoly as ds,
    konfiguracja,
    odlozone,
    rama,
)
from automat.strona_widok import Widok


def podpowiedz_nieocenionych(kon) -> str:
    """Podpowiedź po najechaniu dla „Nieocenione” zgodna z `limit_ponowien_triazu` i `okno_dni`."""
    limit = int(kon.dane.get("limit_ponowien_triazu") or 0)
    if limit > 0:
        okno = int(kon.dane.get("okno_dni") or konfiguracja.DOMYSLNE["okno_dni"])
        return f"Automat wróci do nich w następnym cyklu (oferty z ostatnich {okno} dni)"
    return "Automat nie ocenia ich ponownie sam"


def sekcja(w: Widok, ile_starszych: int, ile_nieocenionych: int) -> str:
    """Jedna sekcja `.backlog-bar.backlog-split` nad kartą Hero; połowa znika przy 0, całość znika przy 0/0."""
    polowy: list[str] = []
    if ile_starszych > 0:
        tab0 = int(w.kon.tabele[0]) if getattr(w.kon, "tabele", None) else 625
        form = ds.formularz_klik(
            odlozone.ODLOZ_STARSZE,
            {"tab": tab0, "id": 0},
            w.zn,
            w.aktywna,
            etykieta="Odłóż wszystkie",
            z_ikona=False,
            klasa="btn-ghost-danger",
        )
        przejrzyj = dk.guzik_link("oferty?zalegle=1", "Przejrzyj")
        polowy.append(
            '<div class="backlog-half">'
            f'<div class="backlog-text"><strong>Starsze niż wczoraj:</strong> '
            f'{dpoz.licz(ile_starszych, "oferta", "oferty", "ofert")}</div>'
            f'<div class="backlog-actions">{form}{przejrzyj}</div></div>'
        )
    if ile_nieocenionych > 0:
        tip = rama.atrybuty_podpowiedzi(podpowiedz_nieocenionych(w.kon), "top")
        przejrzyj = dk.guzik_link("oferty?stan=nieoceniona", "Przejrzyj", atrybuty=tip)
        polowy.append(
            '<div class="backlog-half">'
            f'<div class="backlog-text"><strong>Nieocenione:</strong> '
            f'{dpoz.licz(ile_nieocenionych, "oferta", "oferty", "ofert")}</div>'
            f'<div class="backlog-actions">{przejrzyj}</div></div>'
        )
    if not polowy:
        return ""
    klasa = "backlog-bar backlog-split backlog-single" if len(polowy) == 1 else "backlog-bar backlog-split"
    return f'<section class="{klasa}" aria-label="Zaległości">{"".join(polowy)}</section>'
