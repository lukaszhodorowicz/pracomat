"""Strona jednej oferty (`/oferta/<tab>/<wiersz>`): karta z przyciskami, pliki teczki, dwa zdjęcia ekranu z wysyłki.

Kroków, kosztów i historii decyzji tej oferty ekran nie pokazuje (leżą w `stan.db`; zbiorcze koszty są w `/dziennik`).

Zdjęcia to `zrzut-przed.png` i `zrzut-po.png` w `_wysylka/<czas>-<tryb>/` teczki (starsze wysyłki mają jeden `zrzut.png`).
Katalog dowodu wskazuje `wynik.json` z numerem zadania; bez niego bierze najnowszy katalog z trybem zadania.
Każdy obrazek leży w osobnej linii HTML, a nagłówek `img-src 'self'` zezwala tylko na pliki z tego serwera.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from urllib.parse import quote

from automat import stan as st
from automat import stan_wysylki as sv
from automat import strona_karty as k
from automat import strona_oferty as so
from automat import strona_szablon as sz
from automat.strona_widok import Widok

PLIKI = (
    ("raport.html", "Raport z oceną"),
    ("pytania.md", "Pytania do Ciebie"),
    ("weryfikacja.md", "Sprawdzenie faktów"),
    ("jak-aplikowac.md", "Jak aplikować"),
)
ZDJECIA = (("zrzut-przed.png", "Przed wysłaniem"), ("zrzut-po.png", "Po wysłaniu"))


def cel_linku(nazwa: str) -> str:
    """Atrybut linku do pliku teczki: dokument `.md` otwiera się jako strona panelu, reszta (PDF, raport) w nowej karcie."""
    return "" if nazwa.lower().endswith(".md") else ' target="_blank" rel="noopener"'


def pliki_teczki(kat: Path) -> list:
    """[(podpis, nazwa pliku)] do pobrania: CV i list z `do-wysylki.json` (albo po wzorcu nazwy), potem dokumenty oceny."""
    wynik = []
    try:
        d = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
        wynik += [
            (podpis, d[klucz])
            for klucz, podpis in (("cv", "CV"), ("list", "List motywacyjny"))
            if d.get(klucz) and (kat / d[klucz]).is_file()
        ]
    except (OSError, ValueError):
        wynik += [("CV", p.name) for p in sorted(kat.glob("CV-*.pdf"))[:1]]
        wynik += [
            ("List motywacyjny", p.name)
            for p in [*kat.glob("*Letter*.pdf"), *kat.glob("List-*.pdf")][:1]
        ]
    return wynik + [(podpis, n) for n, podpis in PLIKI if (kat / n).is_file()]


def katalog_dowodu(kat: Path, z: dict) -> Path | None:
    """Katalog `_wysylka/<...>` zadania `z`: po numerze w `wynik.json`, a bez niego najnowszy z tym samym trybem."""
    dowody = (
        sorted(p for p in (kat / "_wysylka").glob("*") if p.is_dir())
        if (kat / "_wysylka").is_dir()
        else []
    )
    for p in reversed(dowody):
        try:
            if (
                json.loads((p / "wynik.json").read_text(encoding="utf-8"))
                .get("zadanie", {})
                .get("id")
                == z["id"]
            ):
                return p
        except (OSError, ValueError, AttributeError):
            continue
    return next((p for p in reversed(dowody) if p.name.endswith(f"-{z['tryb']}")), None)


def zdjecia(w: Widok, kat: Path | None, a: dict | None, tab: int, wiersz: int) -> str:
    """Sekcja ze zdjęciami ekranu z ostatniego zadania wysyłki; pusty tekst, gdy oferta nie miała zadania."""
    z = sv.Wysylki(w.s).ostatnie(tab, wiersz) if a else None
    if not z or not kat:
        return ""
    dowod = katalog_dowodu(kat, z)
    nazwy = [n for n in (dowod.iterdir() if dowod else []) if n.name.endswith(".png")]
    wybrane = [(n, p) for n, p in ZDJECIA if dowod and (dowod / n).is_file()] or (
        [("zrzut.png", "Zdjęcie ekranu z wysyłki")]
        if dowod and (dowod / "zrzut.png").is_file()
        else []
    )
    if not wybrane:
        tekst = (
            "Zdjęć ekranu z tej wysyłki nie mam."
            if not nazwy
            else "Zdjęcia ekranu mają niespodziewane nazwy."
        )
        return sz.sekcja("zoom", "Zdjęcia ekranu z wysyłki", None, "", sz.pusto(tekst))
    figury = []
    for n, podpis in wybrane:
        url = f"teczka/{tab}/{wiersz}/_wysylka/{dowod.name}/{n}"
        figury.append(
            f'<figure class="foto"><a href="{url}" target="_blank" rel="noopener">\n<img src="{url}" alt="{escape(podpis)}" loading="lazy">\n</a>'
            f"<figcaption>{escape(podpis)}</figcaption></figure>"
        )
    return sz.sekcja(
        "zoom",
        "Zdjęcia ekranu z wysyłki",
        None,
        "Kliknij zdjęcie, żeby zobaczyć je w pełnym rozmiarze w nowej karcie.",
        '<div class="zdjecia">' + "\n".join(figury) + "</div>",
    )


def _oferta_z_biegu(w: Widok, tab: int, wiersz: int) -> tuple:
    """(lista ostatniego biegu, oferta) albo (None, None); lista decyduje, jakie przyciski ma oferta."""
    for klucz in ("kolejka", "pominiete", "do_potwierdzenia", "nieocenione"):
        for o in so.wynik_biegu(w).get(klucz, []):
            if o["tab"] == tab and o["id"] == wiersz:
                return klucz, o
    return None, None


def strona_oferta(w: Widok, tab: int, wiersz: int) -> str | None:
    """Strona oferty albo None, gdy oferty nie ma ani w stanie automatu, ani w ostatnim biegu (wtedy 404).

    Oferta z własnym stanem w potoku ma przyciski wg stanu; oferta jeszcze bez stanu (NOWA, POMINIETA) ma te same
    przyciski co na liście: kolejka i „do potwierdzenia” napisz albo odrzuć, pominięta tylko „napisz mimo to”.
    """
    a = w.s.aplikacja(tab, wiersz)
    klucz, z_biegu = _oferta_z_biegu(w, tab, wiersz)
    if not a and not z_biegu:
        return None
    kat = w.teczki_ofert.get((tab, wiersz))
    if a and a["stan"] not in (st.NOWA, st.POMINIETA):
        karta = so.karta_aplikacji(w, a)
    elif klucz == "pominiete":
        karta = so.karta_pominietej(w, z_biegu)
    elif z_biegu:
        karta = so.karta_kolejki(w, z_biegu)
    else:
        karta = so.karta_aplikacji(w, a)
    if kat:
        linki = "".join(
            f'<li><a href="teczka/{tab}/{wiersz}/{quote(n, safe="")}"{cel_linku(n)}>{escape(p)}</a></li>'
            for p, n in pliki_teczki(kat)
        )
        pliki = sz.sekcja(
            "doc",
            "Pliki tej oferty",
            None,
            "PDF i raport otwierają się w nowej karcie.",
            f'<div class="panel"><ul class="pliki">{linki or "<li>Pliki jeszcze nie powstały.</li>"}</ul></div>',
        )
    else:
        pliki = sz.sekcja(
            "doc",
            "Pliki tej oferty",
            None,
            "",
            sz.pusto(
                "Teczki jeszcze nie ma. Powstanie, gdy zacznę pisać CV do tej oferty."
            ),
        )
    nazwa = (a or z_biegu).get("tytul") or "Oferta"
    tresc = (
        '<p class="wroc"><a href="oferty">← Wróć do ofert</a></p>'
        + karta
        + pliki
        + zdjecia(w, kat, a, tab, wiersz)
    )
    return w.zloz(nazwa, "oferty", tresc)
