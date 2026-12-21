"""Ekran „Dodaj z CV” w nowym wyglądzie `moje-cv.html`: pasek dwóch kroków, krok 1 (wklejenie CV)
i krok 2 „Sprawdź fakty” (lista faktów z wyciągu do zaznaczenia).

Krok 2 dostaje wynik `baza_wyciag` ({pewne, niepewne}): przy każdym fakcie pole zaznaczenia, plakietka tematu, treść
i cytat z CV. Fakty z liczbą albo stanowiskiem nie są zaznaczone z góry; reszta jest. Nie ma „zaznacz wszystko”.
Pola formularza: `f<i>` (pole zaznaczenia, wartość „ok”) i `t<i>` (treść do poprawienia, rozwijana pod faktem),
gdzie `i` to numer faktu na liście „pewnych”. Licznik zaznaczonych i liczba na przycisku „Zapisz N faktów” liczy
serwer, a po kliknięciu odświeża `panel.js` (formularz z `data-licznik`). Opisy siedzą w `data-tooltip`.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from automat import rama
from automat import strona_szablon as sz
from automat.ikony import ikona as ikona_tabler

CSS = (Path(__file__).parent / "panel_baza.css").read_text(encoding="utf-8")
TEMATY = (
    ("kontakt", "Kontakt", "pin"),
    ("profil", "Profil", "doc"),
    ("doswiadczenie", "Doświadczenie", "case"),
    ("edukacja", "Wykształcenie", "target"),
    ("jezyki", "Języki", "globe"),
    ("umiejetnosci", "Umiejętności", "sparkle"),
    ("publikacje", "Publikacje i media", "msg"),
)
RX_POGRUBIENIE = re.compile(r"\*\*(.+?)\*\*")
FORMY_FAKTU = ("fakt", "fakty", "faktów")
WYGASL = "Ten wyciąg został już zapisany albo wygasł. Wróć do „Dodaj z CV” i spróbuj ponownie."
OPIS_WKLEJ = (
    "Otwórz swoje CV (plik PDF albo Word) lub swój profil na LinkedIn zapisany jako PDF, zaznacz cały tekst, "
    "skopiuj i wklej tutaj. Układ nie ma znaczenia, liczy się treść."
)


def tekst_faktu(tresc: str) -> str:
    """Treść faktu jako bezpieczny HTML; `**x**` to pogrubienie."""
    return RX_POGRUBIENIE.sub(r"<strong>\1</strong>", escape(tresc))


def kroki(aktywny: int) -> str:
    """Pasek trzech kroków kreatora (bez odnośników: dalsze ekrany powstają później)."""
    opisy = (("Twoje CV", "wklejone"), ("Sprawdź fakty", "zatwierdź te, które się zgadzają"), ("Kilka pytań", "o to, czego w CV nie ma"))
    wyniki = []
    for n, (nazwa, podpis) in enumerate(opisy, 1):
        klasa = "step done" if n < aktywny else ("step active" if n == aktywny else "step")
        znak = '<svg class="i i-sm" style="stroke-width: 2.8"><use href="#i-check" /></svg>' if n < aktywny else str(n)
        wyniki.append(f'<div class="{klasa}"><span class="step-num">{znak}</span><span class="step-txt"><b>{escape(nazwa)}</b><span>{escape(podpis)}</span></span></div>')
    return '<nav class="stepper" aria-label="Kroki">' + "".join(wyniki) + "</nav>"


def _grupa(ik: str, nazwa: str, ile: int, tresc: str, ostrzez: bool = False, formy: tuple = ("fakt", "fakty", "faktów")) -> str:
    return (
        f'<section class="fact-group"><div class="fg-head{" no" if ostrzez else ""}">'
        f'<span class="sec-ico">{sz.ikona(ik)}</span><h3>{escape(nazwa)}</h3>'
        f'<span class="fg-count">{ile} {sz.liczebnik(ile, *formy)}</span></div>{tresc}</section>'
    )


def pasek_dwoch(aktywny: int) -> str:
    """Pasek dwóch kroków: 1 „Dodaj z CV”, 2 „Sprawdź fakty”."""
    wyniki = []
    for n, nazwa in ((1, "Dodaj z CV"), (2, "Sprawdź fakty")):
        if n > 1:
            wyniki.append('<span class="cv-step-sep" aria-hidden="true"></span>')
        klasa = "cv-step active" if n == aktywny else ("cv-step done" if n < aktywny else "cv-step")
        biezacy = ' aria-current="step"' if n == aktywny else ""
        wyniki.append(f'<span class="{klasa}"{biezacy}><span class="cv-step-num">{n}</span><span>{nazwa}</span></span>')
    return f'<nav class="cv-steps" aria-label="Kroki">{"".join(wyniki)}</nav>'


def ekran_wklej(znacznik: str, akcja: str, gora: str = "", *, kreator: bool = False, tekst: str = "", blad: str = "") -> str:
    """Krok 1: pole wklejenia tekstu CV i przycisk „Wyciągnij fakty”; plik CV wgrywa się w kreatorze (`start_krok5`), a jego tekst trafia do tego pola."""
    walidacja = ' novalidate id="kr5-wklej"' if kreator else ""  # id: „Wstecz” kreatora wysyła ten formularz
    blad_html = (
        f'<p class="cv-inline-blad" id="cv-blad" role="alert">{escape(blad)}</p>' if blad else ""
    )
    pole_blad = ' aria-invalid="true" aria-describedby="cv-blad"' if blad else ""
    recznie = (
        '<button class="cv-btn-outline" type="submit" name="recznie" value="1"'
        f'{rama.atrybuty_podpowiedzi("Zapisz wklejony tekst bez użycia modelu AI jako jeden wpis do późniejszej edycji.")}>'
        f'{ikona_tabler("file-text", 15)}<span>Zapisz tekst jako jeden fakt</span></button>'
    )
    naglowek = (
        '<div class="pane-toolbar">'
        '<div class="pane-toolbar-info">'
        f'<div class="pane-toolbar-title" tabindex="0"{rama.atrybuty_podpowiedzi(OPIS_WKLEJ)}>'
        f'{ikona_tabler("upload", 16)}<span>Dodaj z CV</span>{rama.ikona_podpowiedzi()}</div>'
        "</div></div>"
    )
    return (
        '<div class="cv-fact-form">'
        + ("" if kreator else pasek_dwoch(1))
        + gora
        + naglowek
        + f'<form method="post" action="{escape(akcja, quote=True)}" class="cv-fact-form"{walidacja}>'
        f'<input type="hidden" name="znacznik" value="{escape(znacznik, quote=True)}">'
        f'<label class="field-label" for="tekst-cv"{rama.atrybuty_podpowiedzi(OPIS_WKLEJ)}>'
        f'{ikona_tabler("file-text", 16)}<span>Treść CV</span>{rama.ikona_podpowiedzi()}</label>'
        '<textarea id="tekst-cv" class="text-area cv-paste-area" name="tekst" rows="12" required '
        f'placeholder="Wklej tu treść swojego CV albo wgraj plik wyżej…" aria-label="Treść CV"{pole_blad}>'
        f"{escape(tekst)}</textarea>{blad_html}"
        '<div class="cv-paste-footer">'
        f'<span class="cv-paste-privacy">{ikona_tabler("shield-check", 16)}'
        "<span>Twoje dane zostają na Twoim komputerze.</span></span>"
        '<div class="pane-toolbar-actions">'
        f"{recznie}"
        '<button class="cv-btn-primary" type="submit" data-zaczynam="Czytam CV…"'
        f'{rama.atrybuty_podpowiedzi("Wyciągniemy propozycje faktów i pokażemy dokładny cytat z Twojego tekstu. Nic nie trafi do bazy bez Twojego potwierdzenia.")}>'
        f'{ikona_tabler("sparkles", 16)}<span>Wyciągnij fakty</span></button>'
        "</div></div></form></div>"
    )


def _nazwa_tematu(temat: str) -> str:
    return next((n for k, n, _ in TEMATY if k == temat), temat.capitalize())


def wiersz_faktu(i: int, f: dict, szkic: dict | None = None) -> str:
    """Jeden fakt: pole zaznaczenia, plakietka tematu (i znaczniki), treść, cytat z CV, rozwijana poprawka treści."""
    znaczniki = ""
    wymaga_osobno = bool(f.get("liczba")) or f["tresc"].startswith("**Stanowisko**")
    if f["tresc"].startswith("**Stanowisko**"):
        znaczniki += (
            '<span class="entry-badge boundary" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Nazwa stanowiska wymaga osobnego potwierdzenia — celowo nie zaznaczono domyślnie.")}>'
            "potwierdź osobno</span>"
        )
    elif f.get("liczba"):
        znaczniki += (
            '<span class="entry-badge boundary" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Fakt z liczbą wymaga osobnego potwierdzenia — celowo nie zaznaczono domyślnie.")}>'
            "liczba: potwierdź osobno</span>"
        )
    if f.get("znacznik") == "⚠":
        znaczniki += (
            '<span class="entry-badge boundary" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Granica zakresu — automat nie będzie wyolbrzymiać tego wpisu.")}>'
            "granica</span>"
        )
    sekcja = (
        f'<span class="fact-meta">{escape(f["sekcja"])}</span>' if f.get("sekcja") else ""
    )
    zaznacz = ("" if f.get("liczba") else " checked") if szkic is None else (" checked" if szkic.get(f"f{i}") else "")
    tresc = f["tresc"] if szkic is None else szkic.get(f"t{i}", f["tresc"])  # poprawka sprzed „Wstecz” kreatora
    klasa_karty = "extract-card needs-confirm" if wymaga_osobno else "extract-card"
    return (
        f'<div class="{klasa_karty}" data-fakt-pewny>'
        f'<label class="extract-check-row" for="f{i}">'
        f'<input type="checkbox" id="f{i}" name="f{i}" value="ok"{zaznacz}>'
        '<span class="extract-body">'
        '<span class="fact-badges-line">'
        f'<span class="entry-section-pill">{escape(_nazwa_tematu(f["temat"]))}</span>{znaczniki}{sekcja}</span>'
        f'<span class="fact-text">{tekst_faktu(f["tresc"])}</span>'
        f'<span class="quote-block">„{escape(f.get("cytat", ""))}”</span>'
        "</span></label>"
        '<details class="cv-extract-edit">'
        f'<summary>{ikona_tabler("pencil", 14)}<span>Popraw treść</span></summary>'
        '<div class="field" style="margin-top:8px">'
        f'<label class="field-label" for="t{i}"'
        f'{rama.atrybuty_podpowiedzi("Zapiszę poprawioną treść, jeśli fakt jest zaznaczony.")}>'
        f'<span>Jak to ma brzmieć?</span>{rama.ikona_podpowiedzi()}</label>'
        f'<textarea class="text-area" id="t{i}" name="t{i}" rows="2">{escape(tresc)}</textarea>'
        "</div></details></div>"
    )


def _niepewne(niepewne: list[dict]) -> str:
    wiersze = "".join(
        '<div class="extract-card">'
        f'<div class="fact-text">{tekst_faktu(f["tresc"].lstrip("⛔⚠ "))}</div>'
        f'<div class="fact-meta">{ikona_tabler("info-circle", 14)}<span>{escape(f.get("powod", ""))}</span></div>'
        "</div>"
        for f in niepewne
    )
    ile = len(niepewne)
    tip = (
        "Tych faktów nie zapiszę, dopóki nie zgadzają się dokładnie z Twoim CV. "
        "Jeśli któryś jest prawdziwy, dodasz go później ręcznie."
    )
    return (
        '<section class="cv-fact-form-card">'
        f'<h3 class="cv-fact-form-title" tabindex="0"{rama.atrybuty_podpowiedzi(tip)}>'
        f'{ikona_tabler("alert-triangle", 17)}<span>Tego nie umiałem sprawdzić</span>'
        f'<span class="static-badge amber">{ile} {sz.liczebnik(ile, *FORMY_FAKTU)}</span>'
        f"{rama.ikona_podpowiedzi()}</h3>"
        f'<div class="cv-extract-list">{wiersze}</div></section>'
    )


def ekran_sprawdz(
    wynik: dict,
    znacznik: str,
    akcja: str = "start/5/zapisz",
    id_wyciagu: str = "",
    wstecz: str = "start/5",
    kreator: bool = False,
    szkic: dict | None = None,
) -> str:
    """Krok 2 „Sprawdź fakty” (treść strony do wstawienia w ramę); `wstecz` to adres kroku 1, `szkic` zaznaczenia."""
    pewne = wynik.get("pewne", [])
    niepewne = wynik.get("niepewne", [])
    osobno = sum(1 for f in pewne if f.get("liczba"))
    ile = len(pewne)
    zaznaczone = ile - osobno if szkic is None else sum(1 for i in range(ile) if szkic.get(f"f{i}"))
    kolejne = [(i, f) for t, _, _ in TEMATY for i, f in enumerate(pewne) if f["temat"] == t]
    kolejne += [(i, f) for i, f in enumerate(pewne) if f["temat"] not in {t for t, _, _ in TEMATY}]
    opis_tip = (
        f"Wypisałem {ile} {sz.liczebnik(ile, *FORMY_FAKTU)} z Twojego CV. Każdy fakt ma cytat z Twojego CV. "
        "Odznacz to, co jest nieprawdą albo przesadą. W CV użyję tylko zaznaczonych."
        + (f" {osobno} z nich ma liczbę albo stanowisko, więc zatwierdź je osobno." if osobno else "")
    )
    pasek = (
        '<div class="pane-toolbar">'
        '<div class="pane-toolbar-info">'
        f'<div class="pane-toolbar-title" tabindex="0"{rama.atrybuty_podpowiedzi(opis_tip)}>'
        f'{ikona_tabler("list-check", 16)}<span>Zaznacz, co się zgadza</span>'
        f'<span class="profile-tab-count">{ile}</span>{rama.ikona_podpowiedzi()}</div>'
        "</div>"
        '<div class="pane-toolbar-actions">'
        f'<a class="cv-btn-outline cv-btn-sm" href="{escape(wstecz, quote=True)}">'
        f'{ikona_tabler("arrow-left", 15)}<span>Inne CV</span></a>'
        "</div></div>"
    )
    lista = (
        '<div class="cv-fact-form">'
        f'<h3 class="cv-fact-form-title">{ikona_tabler("list-check", 16)}<span>Sprawdź fakty</span></h3>'
        f'<div class="cv-extract-list">{"".join(wiersz_faktu(i, f, szkic) for i, f in kolejne)}</div></div>'
        if pewne
        else (
            '<div class="empty-state">'
            f'<div class="empty-icon neutral" aria-hidden="true">{ikona_tabler("file-text", 22)}</div>'
            '<h3 class="empty-title">Nie znalazłem w tym tekście faktów do zapisania.</h3>'
            '<div class="empty-actions">'
            f'<a class="cv-btn-primary" href="{escape(wstecz, quote=True)}">{ikona_tabler("upload", 15)}<span>Dodaj z CV</span></a>'
            "</div></div>"
        )
    )
    formularz = (
        f'<form method="post" action="{escape(akcja, quote=True)}" class="cv-fact-form" data-licznik'
        + (' id="kr5-fakty">' if kreator else ">")
        + f'<input type="hidden" name="znacznik" value="{escape(znacznik, quote=True)}">'
        f'<input type="hidden" name="wyciag" value="{escape(id_wyciagu, quote=True)}">'
        + lista
        + '<div class="cv-paste-footer">'
        f'<span class="cv-paste-privacy">Zaznaczone: <span data-ile>{zaznaczone}</span> z {ile}</span>'
        '<button class="cv-btn-primary" type="submit"'
        f'{rama.atrybuty_podpowiedzi("Zapiszę tylko zaznaczone fakty i do niczego innego ich nie użyję.")}>'
        f'{ikona_tabler("check", 16)}<span>Zapisz <span data-ile>{zaznaczone}</span> '
        f'<span data-forma="{"|".join(FORMY_FAKTU)}">{sz.liczebnik(zaznaczone, *FORMY_FAKTU)}</span></span></button>'
        "</div></form>"
    )
    return (
        '<div class="cv-fact-form">'
        + ("" if kreator else pasek_dwoch(2))
        + pasek
        + formularz
        + (_niepewne(niepewne) if niepewne else "")
        + "</div>"
    )


def ekran_wygasl(wstecz: str, kreator: bool = False) -> str:
    """Krok 2 po zapisie (albo bez wyciągu): komunikat i powrót do kroku 1."""
    return (
        '<div class="cv-fact-form">'
        + ("" if kreator else pasek_dwoch(2))
        + '<section class="alert-banner" role="alert">'
        '<div class="alert-left">'
        f'<div class="alert-icon" aria-hidden="true">{ikona_tabler("alert-circle", 18)}</div>'
        f'<div class="alert-text"><div class="alert-title">{escape(WYGASL)}</div></div>'
        "</div>"
        '<div class="alert-actions">'
        f'<a class="btn-banner-amber" href="{escape(wstecz, quote=True)}">'
        f'{ikona_tabler("upload", 15)}<span>Dodaj z CV</span></a></div></section></div>'
    )
