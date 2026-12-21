"""Układ strony panelu w wyglądzie makiety: rama aplikacji, menu, pasek z datą i szukaniem, sekcje i karty zwijane.

Skrypt strony to tylko `panel.js` (odświeżanie paska cyklu i postępu pisania bez przeładowania); widoki to osobne adresy,
zwijanie to `<details>`, adresy względne działają dzięki `<base href="/<token>/">`. CSS (`panel.css`) i ikony (`panel_ikony.svg`) leżą obok i są wczytywane raz przy starcie.
Wszystkie teksty z danych przechodzą przez `escape`; ten moduł nie zna stanów ani bazy.
"""

from __future__ import annotations

import datetime
from html import escape
from pathlib import Path

from automat import rama

KATALOG = Path(__file__).parent
CSS = (KATALOG / "panel.css").read_text(encoding="utf-8")
IKONY = (KATALOG / "panel_ikony.svg").read_text(encoding="utf-8")
DNI = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
MIESIACE = (
    "stycznia",
    "lutego",
    "marca",
    "kwietnia",
    "maja",
    "czerwca",
    "lipca",
    "sierpnia",
    "września",
    "października",
    "listopada",
    "grudnia",
)
KOLORY = (
    "#2f6fb5",
    "#8a4fbf",
    "#e07a1f",
    "#d1495b",
    "#2a9d8f",
    "#5c6b7a",
    "#ea4b71",
    "#3d8b5a",
)
MENU = (
    ("pulpit", "./", "grid", "Pulpit"),
    ("oferty", "oferty", "case", "Oferty"),
    ("wyslane", "wyslane", "send", "Wysłane"),
    ("baza", "baza", "doc", "Twoje CV"),
    ("ustawienia", "ustawienia", "gear", "Ustawienia"),
)


def ikona(nazwa: str, rozmiar: str = "i-sm") -> str:
    """Ikona z wbudowanego sprite'u; `rozmiar` to klasa CSS (`i-sm`, `i-xs` albo pusta)."""
    return f'<svg class="i {rozmiar}"><use href="#i-{nazwa}" /></svg>'


def liczebnik(n: int, jeden: str, kilka: str, wiele: str) -> str:
    """Forma rzeczownika po liczbie: 1 oferta, 2 oferty, 5 ofert, 22 oferty."""
    if n == 1:
        return jeden
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return kilka
    return wiele


FORMY_RZECZOWNIKOW = {
    "granica": ("granica", "granice", "granic"),
    "fakt": ("fakt", "fakty", "faktów"),
    "sprzeczność": ("sprzeczność", "sprzeczności", "sprzeczności"),
    "pytanie": ("pytanie", "pytania", "pytań"),
    "oferta": ("oferta", "oferty", "ofert"),
    "temat": ("temat", "tematy", "tematów"),
}


def odmiana(n: int, rzeczownik: str) -> str:
    """Liczba z rzeczownikiem we właściwej formie: „1 fakt”, „2 fakty”, „5 faktów”, „584 fakty”."""
    return f"{n} {liczebnik(n, *FORMY_RZECZOWNIKOW[rzeczownik])}"


def jest_czy_sa(n: int) -> str:
    """Orzeczenie przy liczbie: „jest 1 fakt”, „są 2 fakty”, „jest 5 faktów”, „są 584 fakty”."""
    return "są" if liczebnik(n, "jeden", "kilka", "wiele") == "kilka" else "jest"


def data_po_polsku(d: datetime.date) -> str:
    """„Niedziela, 8 listopada 2026”."""
    return f"{DNI[d.weekday()].capitalize()}, {d.day} {MIESIACE[d.month - 1]} {d.year}"


def formatuj_date(d: datetime.date | datetime.datetime | str | None) -> str:
    """Jednolity format daty w całym panelu: „20.11.2026” (D.M.RRRR bez zer wiodących)."""
    if isinstance(d, datetime.datetime):
        x = d.date()
    elif isinstance(d, datetime.date):
        x = d
    else:
        try:
            x = datetime.date.fromisoformat(str(d or "")[:10])
        except ValueError:
            return ""
    return f"{x.day}.{x.month}.{x.year}"


def kolor_logo(firma: str) -> str:
    """Stały kolor kółka z literą firmy (ta sama firma, ten sam kolor)."""
    return KOLORY[sum(map(ord, firma or "?")) % len(KOLORY)]


def logo_firmy(firma: str) -> str:
    litera = escape((firma or "?").strip()[:1].upper() or "?")
    return f'<div class="clogo" style="background: {kolor_logo(firma)}">{litera}</div>'


def pasek_wnetrze(dzis: datetime.date, ostatnie: str, nastepne: str, wskaznik: str = "", trwa: bool = False) -> str:
    """Zawartość plakietki stanu cyklu ze wspólnej ramy (zostawiona dla zgodności wywołań)."""
    return rama.pasek_wnetrze(ostatnie, nastepne, wskaznik, trwa)


def szkielet(
    tytul: str,
    aktywny: str,
    tresc: str,
    token: str,
    dzis: datetime.date,
    liczniki: dict | None = None,
    ostatnie: str = "",
    nastepne: str = "",
    wskaznik: str = "",
    odswiez: bool = False,
    *,
    agent_aktywny: bool = True,
    stan_automatu: str = "ok",
) -> str:
    """Cała strona we wspólnej ramie z dołączonym `panel.css` dla istniejących wnętrz ekranów."""
    return rama.strona_html(
        tytul,
        aktywny,
        tresc,
        token,
        liczniki,
        ostatnie,
        nastepne,
        wskaznik,
        odswiez,
        dodatkowy_css=CSS,
        ikony_sprite=IKONY,
        agent_aktywny=agent_aktywny,
        stan_automatu=stan_automatu,
    )


def naglowek(h1: str, opis_html: str = "") -> str:
    """Duży nagłówek strony; `opis_html` jest już bezpiecznym HTML-em (składa go wywołujący)."""
    return f'<div class="page-head"><h1>{escape(h1)}</h1>{f"<p>{opis_html}</p>" if opis_html else ""}</div>'


def _glowa(ik: str, tytul: str, ile: int | None, opis: str, hot: bool = False) -> str:
    licznik = (
        f' <span class="count{" hot" if hot else ""}">{ile}</span>'
        if ile is not None
        else ""
    )
    return (
        f'<div class="sec-head"><div class="sec-title"><span class="sec-ico">{ikona(ik)}</span>'
        f"<h2>{escape(tytul)}{licznik}</h2></div>{f'<p>{escape(opis)}</p>' if opis else ''}</div>"
    )


def sekcja(
    ik: str,
    tytul: str,
    ile: int | None,
    opis: str,
    tresc: str,
    hot: bool = False,
    id_: str = "",
) -> str:
    """Sekcja zawsze rozwinięta: nagłówek z licznikiem i opisem, potem karty."""
    ident = f' id="{id_}"' if id_ else ""
    return f'<section{ident} class="section">{_glowa(ik, tytul, ile, opis, hot)}{tresc}</section>'


def grupa(
    ik: str, tytul: str, ile: int, opis: str, tresc: str, otwarta: bool = False
) -> str:
    """Sekcja zwijana przez `<details>` (bez skryptów); domyślnie zwinięta."""
    return (
        f'<details class="group"{" open" if otwarta else ""}><summary><span class="sec-ico">{ikona(ik)}</span>'
        f'<span class="sum-text"><h2>{escape(tytul)}{f' <span class="count">{ile}</span>' if ile is not None else ""}</h2><span>{escape(opis)}</span></span>'
        f'<span class="toggle"><span class="t-closed">Pokaż</span><span class="t-open">Zwiń</span>{ikona("chev")}</span>'
        f"</summary>{tresc}</details>"
    )


def pusto(tekst: str) -> str:
    return f'<div class="card placeholder"><p>{escape(tekst)}</p></div>'


def panel_boczny(ik: str, tytul: str, opis: str, tresc: str) -> str:
    """Panel w prawej kolumnie pulpitu: nagłówek z opisem i ramka z treścią."""
    return f'{_glowa(ik, tytul, None, opis)}<section class="panel">{tresc}</section>'
