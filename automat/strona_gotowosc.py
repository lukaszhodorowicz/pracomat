"""Pasek gotowości bazy faktów jako HTML: Rdzeń, Granice i sprzeczności, bez JavaScriptu.

`pasek(g)` składa wiersze z wyniku `baza_gotowosc.gotowosc`.
`sekcja(w)` oddaje całą sekcję pulpitu (nagłówek, wiersze, zdanie o zamkniętym poziomie 2). Nowa karta gotowości
ekranu Moje CV leży w `strona_gotowosc_karty` i jest tutaj re-eksportowana jako `karty`, `szczegoly`, `karty_z_ramka`.
"""

from __future__ import annotations

from html import escape
from importlib.util import find_spec
from pathlib import Path

from automat import baza_gotowosc as bg
from automat import strona_gotowosc_karty as sgk
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_widok import Widok

ADRES_FAKTOW = sgk.ADRES_FAKTOW
EKRAN_BAZY = find_spec("automat.strona_baza") is not None
OPIS_RDZENIA = sgk.OPIS_RDZENIA
OPIS_GRANIC = sgk.OPIS_GRANIC

karty = sgk.karty
szczegoly = sgk.szczegoly
karty_z_ramka = sgk.karty_z_ramka


def _znak(ok: bool | None, tekst: str) -> str:
    """Etykieta stanu: zielona z haczykiem, czerwona z ostrzeżeniem, bez ikony gdy nie sprawdzono."""
    if ok is None:
        return f'<span class="reason">{escape(tekst)}</span>'
    ik, klasa = ("check", "reason ok") if ok else ("warn", "reason")
    return f'<span class="{klasa}">{sz.ikona(ik, "i-xs")} {escape(tekst)}</span>'


def _wiersz(nazwa: str, opis_html: str, znak: str) -> str:
    return (
        f'<div class="skip"><div class="skip-main"><p class="skip-title">{escape(nazwa)}</p>'
        f'<p class="skip-co">{opis_html}</p></div>{znak}</div>'
    )


def _odnosnik(wpis: dict, tekst: str, linki: bool) -> str:
    if not linki:
        return escape(tekst)
    cel = f"{ADRES_FAKTOW}/{escape(Path(wpis['plik']).stem)}#fakt-{escape(wpis['skrot'], quote=True)}"
    return f'<a href="{cel}">{escape(tekst)}</a>'


def _para_sprzecznych(s: dict, linki: bool) -> str:
    return f"{escape(s['nazwa'])}: {_odnosnik(s['fakt'], 'fakt', linki)} i {_odnosnik(s['zakaz'], 'zakaz', linki)}"


def _sprzecznosci(lista: list[dict], linki: bool) -> str:
    opis = " · ".join(_para_sprzecznych(s, linki) for s in lista)
    n = len(lista)
    return _wiersz(
        "Sprzeczności",
        opis,
        _znak(False, f"{n} {sz.liczebnik(n, 'sprzeczność', 'sprzeczności', 'sprzeczności')}"),
    )


def pasek(g: dict, linki: bool = EKRAN_BAZY) -> str:
    """Wiersze paska i, gdy poziom 2 jest zamknięty, zdanie z powodem; `linki` włącza odnośniki do faktów."""
    wiersze = []
    if g["baza"]:
        wiersze.append(
            _wiersz("Rdzeń", OPIS_RDZENIA, _znak(g["rdzen"]["ok"], "Gotowe" if g["rdzen"]["ok"] else "Do uzupełnienia"))
        )
        wiersze.append(
            _wiersz("Granice", OPIS_GRANIC, _znak(g["granice"]["ok"], "Gotowe" if g["granice"]["ok"] else "Do uzupełnienia"))
        )
        if g["sprzecznosci"]:
            wiersze.append(_sprzecznosci(g["sprzecznosci"], linki))
    lista = f'<div class="skip-list">{"".join(wiersze)}</div>' if wiersze else ""
    uwaga = ""
    if g["blokada"]:
        uwaga = (
            '<div class="problem-box" style="margin-top: 14px">'
            f'<p class="state-line">{sz.ikona("warn")} Poziom 2 czeka na uzupełnienie bazy.</p>'
            f'<p class="state-sub">{escape(g["blokada"])}</p></div>'
        )
    return lista + uwaga


def _opis(g: dict) -> str:
    if not g["baza"]:
        return "Z tej bazy piszę Twoje CV i listy."
    return f"W bazie {sz.jest_czy_sa(g['fakty'])} {sz.odmiana(g['fakty'], 'fakt')}, w tym {g['z_liczba']} z liczbą."


def sekcja(w: Widok) -> str:
    """Sekcja „Baza faktów” pulpitu; baza czytana z katalogu danych."""
    dane = bg.dane_z_konfiguracji(w.kon)
    g = bg.gotowosc(dane)
    return sz.sekcja("check", "Baza faktów", None, _opis(g), pasek(g))


def _licznik(liczba: int, etykieta: str, *, ostrzezenie: bool = False) -> str:
    klasa = " text-orange" if ostrzezenie else ""
    return (
        f'<div><strong class="cv-baza-liczba{klasa}">{liczba}</strong>'
        f'<div class="text-secondary">{etykieta}</div></div>'
    )


def _podsumowanie(g: dict, gotowe: int) -> str:
    procent = gotowe * 25
    n = len(g["sprzecznosci"])
    return (
        '<section class="card"><div class="card-body d-flex flex-wrap align-items-center gap-3 column-gap-5">'
        '<div class="cv-baza-postep"><div class="d-flex flex-wrap justify-content-between gap-2 mb-2">'
        f'<h2 class="card-title d-flex align-items-center gap-2 m-0">{ikona("list-check")}Gotowość bazy</h2>'
        f'<span class="text-secondary">{gotowe} z 4 części gotowe</span></div>'
        '<div class="progress progress-sm" role="progressbar" aria-label="Gotowość bazy" '
        f'aria-valuenow="{procent}" aria-valuemin="0" aria-valuemax="100">'
        f'<div class="progress-bar bg-blue" style="width:{procent}%"></div></div></div>'
        '<div class="d-flex flex-wrap gap-3 column-gap-5">'
        + _licznik(g["fakty"], f"{sz.liczebnik(g['fakty'], 'fakt', 'fakty', 'faktów')} w bazie")
        + _licznik(g["z_liczba"], "z liczbą")
        + _licznik(g["granice"]["ile"], "granic i zakazów")
        + _licznik(n, sz.liczebnik(n, "sprzeczność", "sprzeczności", "sprzeczności"), ostrzezenie=bool(n))
        + "</div></div></section>"
    )
