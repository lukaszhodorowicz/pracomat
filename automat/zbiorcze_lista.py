"""Elementy listy i filtrów kolejki dla `/baza/pytania` (wzór: `docs/wyglad-2026-12/zbiorcze-uzupelnianie.html`).

Składa odnośniki filtrów kolejki (`?filtr=`), listę powiązanych ofert, sekcję „Następne w kolejce” i zwijaną listę
ukończonych pytań (`<details>`, bez JavaScriptu). Nie zna tras ani zapisu; teksty z danych przechodzą przez `escape`.
"""

from __future__ import annotations

from html import escape
from urllib.parse import urlencode

from automat import stan as st
from automat.zbiorcze_kolejka import BAZA, BLOKUJE, FILTRY, WSZYSTKIE

ETYKIETY_FILTROW = {
    WSZYSTKIE: ("Wszystkie do odpowiedzi", ""),
    BLOKUJE: ("Wstrzymujące CV", "amber"),
    BAZA: ("Dla bazy faktów", "neutral"),
}
KLASY_FILTROW = {BLOKUJE: " blocking-chip", BAZA: " facts-chip"}


def oferty_slowami(n: int) -> str:
    """„1 oferty”, „5 ofert” (po „Dotyczy”)."""
    return "1 oferty" if n == 1 else f"{n} ofert"


def pytania_mianownik(n: int) -> str:
    """„1 pytanie”, „3 pytania”, „5 pytań”."""
    if n == 1:
        return "1 pytanie"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} pytania"
    return f"{n} pytań"


def adres_ekranu(adres: str, filtr: str = WSZYSTKIE, pytanie: str = "") -> str:
    """Adres ekranu z filtrem kolejki (`?filtr=`) i wskazanym pytaniem (`?pytanie=`); filtr „wszystkie” nie wchodzi do adresu."""
    zap = {}
    if filtr and filtr != WSZYSTKIE:
        zap["filtr"] = filtr
    if pytanie:
        zap["pytanie"] = pytanie
    return adres + (f"?{urlencode(zap)}" if zap else "")


def filtry(adres: str, aktywny: str, liczniki: dict) -> str:
    """Filtry kolejki jako odnośniki (kliknięcie otwiera tę samą kolejkę z innym filtrem), każdy z liczbą pytań."""
    chipy = []
    for f in FILTRY:
        etykieta, kropka = ETYKIETY_FILTROW[f]
        klasa = "filter-chip" + KLASY_FILTROW.get(f, "") + (" active" if f == aktywny else "")
        aktualny = ' aria-current="true"' if f == aktywny else ""
        dot = f'<span class="chip-dot {kropka}" aria-hidden="true"></span>' if kropka else ""
        chipy.append(
            f'<a class="{klasa}" href="{escape(adres_ekranu(adres, f), quote=True)}"{aktualny}>{dot}'
            f'<span>{escape(etykieta)}</span><span class="chip-count">{int(liczniki.get(f, 0))}</span></a>'
        )
    return (
        '<div class="queue-filters-row"><div class="queue-filters-group" role="group" '
        f'aria-label="Filtruj kolejkę pytań">{"".join(chipy)}</div></div>'
    )


def lista_ofert(oferty: list[dict], etykieta: str) -> str:
    """Oferty, na które wpływa odpowiedź: odnośniki do ofert z firmą, stanowiskiem i dopiskiem „(CV gotowe)”."""
    pozycje = [
        '<li class="offer-pill"><a href="oferta/{tab}/{wiersz}"><strong>{firma}</strong><span>· {tytul}</span>{gotowe}</a></li>'.format(
            tab=int(o["tab"]),
            wiersz=int(o["wiersz"]),
            firma=escape(o.get("firma") or "Oferta"),
            tytul=escape(o.get("tytul") or ""),
            gotowe='<span class="zb-cv-gotowe">(CV gotowe)</span>' if o.get("stan") == st.CV_GOTOWE else "",
        )
        for o in oferty
    ]
    nadmiar = len(pozycje) - 4
    reszta = (
        '<details class="offers-more"><summary>'
        f'<span class="zb-pokaz">+ {nadmiar} innych</span><span class="zb-ukryj">Zwiń <span aria-hidden="true">▲</span></span></summary>'
        f'<ul class="offers-list">{"".join(pozycje[4:])}</ul></details>'
        if nadmiar > 0 else ""
    )
    return (
        f'<div class="offers-context"><div class="offers-context-label">{escape(etykieta)}</div>'
        f'<ul class="offers-list">{"".join(pozycje[:4])}</ul>{reszta}</div>'
    )


def typ_odpowiedzi(ile: int) -> str:
    if not ile:
        return "Odpowiedź tekstowa"
    forma = "opcja" if ile == 1 else ("opcje" if 2 <= ile % 10 <= 4 and not 12 <= ile % 100 <= 14 else "opcji")
    return f"Wybór z listy ({ile} {forma})"


def wiersz_nastepnego(href: str, pytanie: str, rodzaj: tuple[str, str], ofert: int | None, typ: str) -> str:
    """Wiersz „Następne w kolejce”: odnośnik otwierający to pytanie (`rodzaj` to (klasa, tekst) plakietki)."""
    klasa, tekst = rodzaj
    wplyw = f'<span class="mini-tag blue tabular">Dotyczy {oferty_slowami(ofert)}</span>' if ofert is not None else ""
    return (
        f'<a class="upcoming-row" href="{escape(href, quote=True)}"><div class="upcoming-row-main">'
        f'<span class="upcoming-q-text">{escape(pytanie)}</span><span class="upcoming-q-meta">'
        f'<span class="mini-tag {klasa}">{escape(tekst)}</span>'
        f'{wplyw}'
        f'<span>· {escape(typ)}</span></span></div><span class="upcoming-jump">Otwórz</span></a>'
    )


def karta_nastepnych(wiersze: list[str]) -> str:
    nadmiar = len(wiersze) - 5
    reszta = (
        '<details class="upcoming-more"><summary>'
        f'<span class="zb-pokaz">Pokaż więcej (+ {nadmiar} innych) <span aria-hidden="true">▼</span></span>'
        '<span class="zb-ukryj">Zwiń <span aria-hidden="true">▲</span></span></summary>'
        f'<div class="upcoming-list">{"".join(wiersze[5:])}</div></details>'
        if nadmiar > 0 else ""
    )
    return (
        '<section class="upcoming-card" aria-label="Następne w kolejce"><div class="upcoming-head">'
        f'<h3 class="upcoming-title">Następne w kolejce</h3><span class="upcoming-count tabular">{pytania_mianownik(len(wiersze))}</span></div>'
        f'<div class="upcoming-list">{"".join(wiersze[:5])}</div>{reszta}</section>'
    )


def pozycja_ukonczona(pytanie: str, opis: str, odznaka: str, zakaz: bool = False) -> str:
    return (
        f'<div class="completed-item"><div><strong>{escape(pytanie)}</strong><span>{escape(opis)}</span></div>'
        f'<span class="completed-badge{" ban" if zakaz else ""}">{escape(odznaka)}</span></div>'
    )


def karta_ukonczonych(elementy: str, ile: int) -> str:
    """Zwijana lista zapisanych i pominiętych pytań (`<details>`, bez skryptu)."""
    return (
        '<details class="completed-card" aria-label="Ukończone w tej sesji"><summary class="completed-toggle">'
        f'<span>Ukończone w tej sesji ({ile})</span><span><span class="zb-pokaz">Pokaż ▼</span>'
        '<span class="zb-ukryj">Zwiń ▲</span></span></summary>'
        f'<div class="completed-list">{elementy}</div></details>'
    )
