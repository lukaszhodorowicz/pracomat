"""Strony GET bazy faktów z formularzami: poprawianie i usuwanie faktu, bazowe CV, wklejanie CV, ekran „Sprawdź fakty”."""

from __future__ import annotations

import re
from html import escape

from automat import baza_akcje as ba
from automat import baza_czytaj, baza_cv, baza_gotowosc as bg, oferta_podglad, rama, strona
from automat import start_krok5 as k5
from automat import start_krok5_szkic as k5s
from automat import start_stan as ss
from automat import start_widok as sw
from automat import strona_baza_czesci as cz
from automat import strona_baza_fakty as sbf
from automat import strona_baza_wyciag as sbw
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_koszyki_tekst import bez_odwolan
from automat.strona_widok import Widok


def strona_popraw(w: Widok, skrot: str) -> str | None:
    """`/baza/popraw?skrot=…`: ekran faktów tematu z wybranym faktem otwartym do poprawy w miejscu."""
    return sbf.strona_popraw(w, skrot)


def strona_usun(w: Widok, skrot: str) -> str | None:
    """`/baza/usun?skrot=…`: ekran faktów tematu z potwierdzeniem usunięcia w miejscu faktu."""
    return sbf.strona_usun(w, skrot)


RX_ADNOTACJA_CV = re.compile(r"\s*_\(potw\.[^\n]*?\)_")
RX_ODNOSNIK_DO_BAZY = re.compile(r"[;,]?\s*\(?pełny zapis w `[^`\n]+\.md`\)?", re.IGNORECASE)


def bez_odnosnikow(tekst: str) -> str:
    """Bazowe CV bez adnotacji źródła, nazw plików i numerów wierszy; układ linii i wcięcia list zostają."""
    tekst = RX_ODNOSNIK_DO_BAZY.sub("", RX_ADNOTACJA_CV.sub("", tekst))
    return "\n".join(linia[: len(linia) - len(linia.lstrip())] + bez_odwolan(linia) for linia in tekst.split("\n"))


def strona_cv(w: Widok) -> str:
    """`/baza/cv`: zakładka „Bazowe CV” z automatycznie złożonym podglądem i akcją „Złóż na nowo”."""
    try:
        tekst = baza_cv.bez_naglowka(baza_cv.zloz_tekst(ba.dane_kandydata(w.kon)))
    except baza_czytaj.BladBazy:
        tekst = ""
    pliki = cz.pliki(w)
    g = bg.gotowosc(ba.dane_kandydata(w.kon))
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    if any(linia.startswith(("# ", "## ")) and linia != "# Bazowe CV" for linia in tekst.splitlines()):
        dokument = oferta_podglad.md_na_html(bez_odnosnikow(tekst))
        podglad = f'<article class="cv-baza-papier cv-paper">{dokument}</article>'
    else:
        podglad = (
            '<div class="empty-state">'
            f'<div class="empty-icon" aria-hidden="true">{ikona("file-cv", 24)}</div>'
            '<h2 class="empty-title">Dodaj fakty, żeby zobaczyć tutaj swoje bazowe CV.</h2>'
            '<div class="empty-actions">'
            f'<a class="cv-btn-primary" href="baza/wklej">{ikona("upload", 15)}<span>Dodaj z CV</span></a>'
            "</div></div>"
        )
    tip_cv = (
        "Składane automatycznie z Twoich faktów. Żeby je zmienić, zmień fakt. "
        "Granice i zakazy są tu automatycznie pomijane."
    )
    tytul_paska = (
        f"Bazowe CV złożone automatycznie z {sz.odmiana(g['fakty'], 'fakt')}"
        if g["fakty"]
        else "Bazowe CV"
    )
    pasek = (
        '<div class="pane-toolbar">'
        '<div class="pane-toolbar-info">'
        f'<div class="pane-toolbar-title" tabindex="0"{rama.atrybuty_podpowiedzi(tip_cv)}>'
        f'{ikona("file-cv", 16)}<span>{escape(tytul_paska)}</span>{rama.ikona_podpowiedzi()}</div>'
        "</div>"
        '<div class="pane-toolbar-actions">'
        '<form method="post" action="baza/cv" class="m-0">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<button type="submit" class="cv-btn-primary"'
        f'{rama.atrybuty_podpowiedzi("Przebuduj Bazowe CV na podstawie aktualnej listy potwierdzonych faktów.")}{wyl}>'
        f'{ikona("refresh", 15)}<span>Złóż na nowo</span></button></form>'
        "</div></div>"
    )
    wnetrze = f'<div class="tab-pane-pad">{pasek}<div id="cv-baza-cv">{podglad}</div></div>'
    return cz.rama_moje_cv(w, "Bazowe CV", "baza/cv", wnetrze, lista_plikow=pliki)


def _ramka_kreatora_5(w: Widok, tytul: str, wnetrze: str, zapisano: str = "", wstecz_form: str = "") -> str:
    """Rama kroku 5; „Dalej” dopiero przy zatwierdzonych faktach, „Wstecz” wysyła formularz `wstecz_form` (szkic)."""
    if w.aktywna:  # tryb tylko do odczytu (--na-sucho) nie zapisuje stanu kreatora
        ss.zapamietaj_krok(w.kon, 5)
    stan_bazy, dalej = k5.stan_bazy(w.kon, zapisano)
    scena = (
        '<section class="step-stage">'
        + sw.naglowek_kroku(5, sw.OPIS_KROKU_5)
        + stan_bazy
        + f'<div class="cv-card">{wnetrze}</div>'
        + sw.stopka(5, z_submit=False, dalej_href=dalej, wstecz_form=wstecz_form)
        + "</section>"
    )
    return sw.zloz_strone(w, tytul, sw.pasek(5, ss.zrobione(w.kon)) + scena, dodatkowy_css=sbw.CSS)


def strona_wklej(
    w: Widok, akcja: str = "baza/wyciag", kreator: bool = False, *, tekst: str = "", blad: str = "", zapisano: str = "",
    z_pliku: str = "",
) -> str:
    """Krok 1 „Dodaj z CV” (`/baza/wklej`, w kreatorze `/start/5`): pole na tekst CV, w kreatorze także wgranie pliku."""
    if kreator:
        if not (tekst or blad or z_pliku):
            tekst = k5s.tekst(w.kon)  # tekst sprzed „Wstecz” (wklejony, z pliku, z poprawkami)
        wnetrze = sbw.ekran_wklej(w.zn, akcja, k5.pole_pliku(w.zn, akcja, z_pliku), kreator=True, tekst=tekst, blad=blad)
        return _ramka_kreatora_5(w, "Twoje CV", wnetrze, zapisano, k5s.FORM_WKLEJ)
    wnetrze = f'<div class="tab-pane-pad">{sbw.ekran_wklej(w.zn, akcja, tekst=tekst, blad=blad)}</div>'
    return cz.rama_moje_cv(w, "Dodaj z CV", "baza/wklej", wnetrze)


def strona_kroku5(w: Widok, zapytanie: dict) -> str:
    """GET `/start/5`: po „Wstecz” z ekranu faktów wraca ten sam wyciąg z zaznaczeniami, inaczej ekran wklejania.

    `?inne=1` („Inne CV” na ekranie faktów) i `?zapisano=N` (po zapisie faktów) zawsze pokazują ekran wklejania.
    """
    zapisano = (zapytanie.get("zapisano") or [""])[0]
    id_ = k5s.wyciag(w.kon)
    if id_ and not zapisano and not (zapytanie.get("inne") or [""])[0] and ba.RX_ID.match(id_):
        try:
            ba.wczytaj_wyciag(w.kon, id_)
        except ba.Odmowa:
            pass  # wyciąg wygasł: zostaje ekran wklejania z tekstem ze szkicu
        else:
            return strona_sprawdz(w, id_, kreator=True)
    return strona_wklej(w, "start/5", kreator=True, zapisano=zapisano)


def adres_wyciagu(id_: str, kreator: bool) -> str:
    """Adres GET kroku 2 dla wyciągu `id_` (cel przekierowania po POST z CV)."""
    return f"{'start/5/fakty' if kreator else 'baza/wyciag'}?id={id_}"


def strona_sprawdz(w: Widok, id_wyciagu: str, kreator: bool = False) -> str | None:
    """Krok 2 „Sprawdź fakty” (`/baza/wyciag?id=…`, `/start/5/fakty?id=…`); zły numer to None (404).

    Strona tylko czyta zapisany wyciąg, więc odświeżenie nie wysyła CV do modelu drugi raz.
    """
    if not ba.RX_ID.match(id_wyciagu or ""):
        return None
    akcja, wstecz = ("start/5/zapisz", "start/5?inne=1") if kreator else ("baza/zapisz", "baza/wklej")
    form = ""
    try:
        wynik = ba.wczytaj_wyciag(w.kon, id_wyciagu)
    except ba.Odmowa:
        wnetrze = sbw.ekran_wygasl(wstecz, kreator=kreator)
    else:
        szkic = k5s.zaznaczenia(w.kon, id_wyciagu) if kreator else None
        wnetrze = sbw.ekran_sprawdz(
            wynik, strona.znacznik(w.token), akcja, id_wyciagu, wstecz, kreator=kreator, szkic=szkic
        )
        form = k5s.FORM_FAKTY
    if kreator:
        return _ramka_kreatora_5(w, "Sprawdź fakty", wnetrze, wstecz_form=form)
    return cz.rama_moje_cv(
        w,
        "Sprawdź fakty",
        "baza/wklej",
        f'<div class="tab-pane-pad">{wnetrze}</div>',
        pokaz_gotowosc=False,
    )
