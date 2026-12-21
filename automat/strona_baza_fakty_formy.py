"""Formularze edycji, usuwania i dodawania wpisów na ekranie faktów bazy (`strona_baza_fakty.py`).

Bez JavaScriptu i bez `<select>`: wybór rodzaju i sekcji to klikalne grupy przycisków radio,
a opisy opcji siedzą w atrybutach `data-tooltip`.
"""

from __future__ import annotations

from html import escape

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import baza_dzialy as dz
from automat import rama
from automat import strona_baza_wyciag as sbw
from automat.ikony import ikona
from automat.strona_widok import Widok

RODZAJE_WYBOR = (
    ("", "fakt", "Zwykły", "", "Potwierdzone osiągnięcie, rola lub umiejętność."),
    (
        bc.GRANICA,
        "granica",
        "Granica",
        "is-boundary",
        "Co znasz częściowo — automat nie może wyolbrzymiać tego tematu.",
    ),
    (
        bc.ZAKAZ,
        "zakaz",
        "Zakaz",
        "is-ban",
        "Temat wykluczony — automat nigdy nie wpisze go do CV.",
    ),
)


def wybor_rodzaju(aktualny: str) -> str:
    """Trzy przyciski wyboru rodzaju faktu (Zwykły / Granica / Zakaz) jako grupa radio z `data-tooltip`."""
    opcje = "".join(
        f'<label class="cv-radio-pill{" " + klasa if klasa else ""}"{rama.atrybuty_podpowiedzi(opis)}>'
        f'<input type="radio" name="rodzaj" value="{wartosc}"{" checked" if znak == aktualny else ""}>'
        f"<span>{etykieta}</span></label>"
        for znak, wartosc, etykieta, klasa, opis in RODZAJE_WYBOR
    )
    return (
        '<span class="field-label">Rodzaj:</span>'
        f'<div class="cv-radio-group" role="radiogroup" aria-label="Rodzaj faktu">{opcje}</div>'
    )


def wybor_sekcji(sekcje: list[str]) -> str:
    """Wybór sekcji kliknięciem (grupa przycisków radio, bez `<select>`)."""
    if not sekcje:
        return ""
    opcje = [
        '<label class="cv-radio-pill">'
        '<input type="radio" name="sekcja" value="" checked><span>Bez sekcji</span></label>'
    ]
    for s in sekcje:
        opcje.append(
            '<label class="cv-radio-pill">'
            f'<input type="radio" name="sekcja" value="{escape(s, quote=True)}">'
            f"<span>{escape(s)}</span></label>"
        )
    return (
        '<div class="cv-fact-form-bar">'
        '<span class="field-label">Sekcja:</span>'
        f'<div class="cv-radio-group" role="radiogroup" aria-label="Sekcja">{"".join(opcje)}</div></div>'
    )


def wiersz_popraw(w: Widok, slug: str, x: dict) -> str:
    """Wiersz faktu w trybie poprawiania w miejscu: pole treści, trzy przyciski rodzaju, Anuluj i Zapisz."""
    skrot = escape(x["skrot"], quote=True)
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    powrot = f"baza/fakty/{escape(slug, quote=True)}#fakt-{skrot}"
    tip_edycji = "Zmień treść. Zapiszę ją z dopiskiem, że poprawiono ją w panelu."
    return (
        f'<div class="fact-row is-editing" id="fakt-{skrot}">'
        '<form method="post" action="baza/popraw" class="cv-fact-form">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="skrot" value="{skrot}">'
        f'<label class="field-label" for="ed-{skrot}"{rama.atrybuty_podpowiedzi(tip_edycji)}>'
        f'<span>Popraw wpis</span>{rama.ikona_podpowiedzi()}</label>'
        f'<textarea id="ed-{skrot}" class="text-area" name="tresc" required maxlength="{ba.MAKS_TRESC}" rows="2" '
        f'aria-label="Treść faktu">{escape(x["tresc"])}</textarea>'
        '<div class="cv-fact-form-bar">'
        f'{wybor_rodzaju(x["znacznik"])}'
        '<span class="cv-fact-spacer"></span>'
        f'<a class="cv-btn-outline cv-btn-sm" href="{powrot}">{ikona("x", 15)}<span>Anuluj</span></a>'
        f'<button type="submit" class="cv-btn-primary cv-btn-sm"{wyl}>{ikona("check", 15)}<span>Zapisz</span></button>'
        "</div></form></div>"
    )


def wiersz_usun(w: Widok, slug: str, x: dict) -> str:
    """Wiersz faktu w trybie potwierdzenia usunięcia w miejscu."""
    skrot = escape(x["skrot"], quote=True)
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    powrot = f"baza/fakty/{escape(slug, quote=True)}#fakt-{skrot}"
    return (
        f'<div class="fact-row is-deleting" id="fakt-{skrot}">'
        '<form method="post" action="baza/usun" class="cv-fact-form">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="skrot" value="{skrot}">'
        f'<div class="cv-fact-delete-head" tabindex="0"{rama.atrybuty_podpowiedzi("Nigdy nie użyję go w CV.")}>'
        f'{ikona("alert-triangle", 18)}<span>Usunąć ten fakt?</span>{rama.ikona_podpowiedzi()}</div>'
        f'<div class="cv-fact-delete-box">{sbw.tekst_faktu(x["tresc"])}</div>'
        '<div class="cv-fact-form-bar"><span class="cv-fact-spacer"></span>'
        f'<a class="cv-btn-outline cv-btn-sm" href="{powrot}">{ikona("x", 15)}<span>Anuluj</span></a>'
        f'<button type="submit" class="cv-btn-danger cv-btn-sm"{wyl}>{ikona("trash", 15)}<span>Usuń fakt</span></button>'
        "</div></form></div>"
    )


def karta_dodaj(w: Widok, slug: str, sekcje: list[str], *, otwarta: bool = False) -> str:
    """Formularz „Dodaj fakt” (POST `baza/dodaj`) z wyborem sekcji i rodzaju kliknięciem."""
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    rodzaj = dz.RODZAJE.get(slug)
    wybor = wybor_rodzaju(rodzaj or "")
    return (
        f'<section id="dodaj-fakt" class="cv-fact-form-card"{"" if otwarta else " hidden"}>'
        f'<h3 class="cv-fact-form-title">{ikona("plus", 16)}<span>Dodaj fakt</span></h3>'
        '<form method="post" action="baza/dodaj" class="cv-fact-form">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="temat" value="{escape(slug, quote=True)}">'
        f"{wybor_sekcji(sekcje)}"
        f'<textarea id="tr" class="text-area" name="tresc" required maxlength="{ba.MAKS_TRESC}" rows="2" '
        'placeholder="Wpisz nowy fakt, granicę albo zakaz…" aria-label="Nowy fakt"></textarea>'
        '<div class="cv-fact-form-bar">'
        f'{wybor}<span class="cv-fact-spacer"></span>'
        f'<button type="submit" class="cv-btn-primary"{wyl}>{ikona("plus", 15)}<span>Dodaj fakt</span></button>'
        "</div></form></section>"
    )


def usun_pusty_temat(w: Widok, slug: str, plik: str) -> str:
    """Przycisk „Usuń pusty temat” (POST `baza/usun-temat`): tylko dla tematu umiejętności bez faktów."""
    if not plik.startswith("10-umiejetnosci/"):
        return ""
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    return (
        '<form method="post" action="baza/usun-temat" class="m-0">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="temat" value="{escape(slug, quote=True)}">'
        f'<button type="submit" class="cv-btn-outline danger-soft cv-btn-sm"{wyl}>'
        f'{ikona("trash", 15)}<span>Usuń pusty temat</span></button></form>'
    )
