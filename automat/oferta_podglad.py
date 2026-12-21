"""Podgląd dokumentów teczki w zakładkach (CV (PDF), List motywacyjny, Odpowiedzi, O firmie, Ogłoszenie).

Czyta prawdziwe pliki z teczki oferty (`cv-dopasowane.md`, `list-motywacyjny.md`, `odpowiedzi-formularza*.md`,
`research-firmy.md`, `do-wysylki.json`) oraz treść ogłoszenia i składa bezpieczny HTML 1:1 wg `teczka-oferty.html`.
Przełączanie zakładek działa czystym CSS (bez skryptów); podczas pisania CV pokazuje szkielet ładowania.
"""

from __future__ import annotations

import datetime
import json
from html import escape
from pathlib import Path
from urllib.parse import quote

from automat import (
    formularz_podglad, oferta_cv_widok as ocv, oferta_list_widok as olw, rama, serwer_pliki, strona_cykl as sc, teczka,
)
from automat.ikony import ikona
from automat.oferta_md import md_na_html as md_na_html  # noqa: F401 — część interfejsu podglądu
from automat.strona_szablon import liczebnik

ZAKLADKI_KOLEJNOSC = (
    ("cv", "CV (PDF)", "file-text"),
    ("list", "List motywacyjny", "mail"),
    ("formularz", "Odpowiedzi", "message-square"),
    ("firma", "O firmie", "building"),
    ("ogloszenie", "Ogłoszenie", "list-check"),
)
KLUCZE_ZAKLADEK = tuple(k for k, _, _ in ZAKLADKI_KOLEJNOSC)


def _czytaj(kat: Path, *nazwy: str) -> tuple[str, str]:
    """(nazwa pierwszego istniejącego pliku, jego treść) albo ('', '')."""
    for n in nazwy:
        p = kat / n
        if p.is_file():
            try:
                return n, p.read_text(encoding="utf-8")
            except OSError:
                continue
    return "", ""


def _plik_pdf(kat: Path, nazwa: object) -> str:
    plik = serwer_pliki.dokument_teczki(kat, nazwa)
    return plik.name if plik and plik.suffix.lower() == ".pdf" else ""


def pliki_wysylki_teczki(kat: Path | None) -> dict:
    """Dane z `do-wysylki.json` (albo wzorców nazw PDF) w teczce: `cv_pdf`, `list_pdf`, `kanal`, `kanal_url`, `list_pominiety`."""
    wynik = {"cv_pdf": "", "list_pdf": "", "kanal": "", "kanal_url": "", "list_pominiety": False}
    if not kat or not kat.is_dir():
        return wynik
    dw = kat / "do-wysylki.json"
    if dw.is_file():
        try:
            d = json.loads(dw.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if isinstance(d, dict):
            cv = _plik_pdf(kat, d.get("cv_en")) or _plik_pdf(kat, d.get("cv"))
            lst = _plik_pdf(kat, d.get("list_en")) or _plik_pdf(kat, d.get("list"))
            if cv:
                wynik["cv_pdf"] = cv
            if lst:
                wynik["list_pdf"] = lst
            if "list" in d and d.get("list") is None and not d.get("list_en"):
                wynik["list_pominiety"] = True
            wynik["kanal"] = str(d.get("kanal") or "").strip()
            wynik["kanal_url"] = str(d.get("kanal_url") or "").strip()
    if not wynik["cv_pdf"]:
        for p in [*sorted(kat.glob("CV_*.pdf")), *sorted(kat.glob("CV-*.pdf")), kat / "cv-dopasowane.pdf"]:
            cv = _plik_pdf(kat, p.name)
            if cv:
                wynik["cv_pdf"] = cv
                break
    if not wynik["list_pdf"] and not wynik["list_pominiety"]:
        for p in [*sorted(kat.glob("*Letter*.pdf")), *sorted(kat.glob("List-*.pdf")), *sorted(kat.glob("List_*.pdf")), kat / "list-motywacyjny.pdf"]:
            if p.is_file():
                wynik["list_pdf"] = p.name
                break
    return wynik


def _czas_pliku(sciezka: Path | None) -> str:
    if not sciezka or not sciezka.is_file():
        return ""
    try:
        ts = sciezka.stat().st_mtime
    except OSError:
        return ""
    dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
    return sc.skrot_czasu(dt.isoformat())


def _pusto_zakladki(tekst: str) -> str:
    return f'<div class="cv-doc-empty">{ikona("info-circle", 18)}<span>{escape(tekst)}</span></div>'


_szkielet_html = ocv.szkielet_html


def _pasek_cv(kat: Path | None, wys: dict, nazwa_md: str) -> str:
    plik_nazwa = wys["cv_pdf"] or nazwa_md or "CV (PDF)"
    plik_sc = (kat / wys["cv_pdf"]) if (kat and wys["cv_pdf"]) else ((kat / nazwa_md) if (kat and nazwa_md) else None)
    czas = _czas_pliku(plik_sc)
    czesci = [f"<strong>{escape(plik_nazwa)}</strong>"]
    if czas:
        czesci.append(f"Zaktualizowano {escape(czas)}")
    if wys["cv_pdf"] and kat:
        n_str = teczka.strony_pdf(kat / wys["cv_pdf"])
        if n_str:
            czesci.append(f"{n_str} {liczebnik(n_str, 'strona', 'strony', 'stron')} A4")
    return (
        '<div class="cv-toolbar">'
        f'<span>{" · ".join(czesci)}</span>'
        "<span>Podgląd gotowy do druku (A4)</span>"
        "</div>"
    )


def _panel_zakladki(
    klucz: str, kat: Path | None, tab: int, wiersz: int, wys: dict,
    *, ogloszenie_html: str = "", firma: str = "", portal: str = "", tytul_oferty: str = "", opis_oferty: str = "",
) -> str:
    if klucz == "ogloszenie":
        zrodlo = f" · źródło: {escape(portal)}" if portal else ""
        bar = f'<div class="cv-toolbar"><span><strong>Treść oryginalnego ogłoszenia</strong>{zrodlo}</span></div>'
        tresc = ogloszenie_html or _pusto_zakladki("Treść tego ogłoszenia nie została pobrana.")
        return f'{bar}<div class="doc-prose-card">{tresc}</div>'
    if not kat or not kat.is_dir():
        return f'<div class="cv-sheet">{_pusto_zakladki("Teczki jeszcze nie ma. Powstanie, gdy zacznie się pisanie CV.")}</div>'
    if klucz == "cv":
        nazwa_md, md = olw.czytaj_cv_md(kat, _czytaj)
        bar = _pasek_cv(kat, wys, nazwa_md)
        if md.strip():
            wnetrze = ocv.renderuj_cv(md, tytul_oferty=tytul_oferty, opis_oferty=opis_oferty, firma=firma)
            return f'{bar}<div class="cv-sheet">{wnetrze}</div>'
        if wys["cv_pdf"]:
            return f'{bar}<div class="cv-sheet">{_pusto_zakladki("Plik PDF z CV jest gotowy do pobrania powyżej.")}</div>'
        return f'<div class="cv-sheet">{_pusto_zakladki("CV jeszcze nie powstało.")}</div>'
    if klucz == "list":
        return olw.panel_listu(kat, tab, wiersz, wys, firma=firma, czytaj_fn=_czytaj, pusto_fn=_pusto_zakladki)
    if klucz == "formularz":
        kandydaci = sorted(p.name for p in kat.glob("odpowiedzi-formularza*.md"))
        _, md = _czytaj(kat, *kandydaci)
        czyste = formularz_podglad.oczysc_odpowiedzi(md)
        n = ocv.policz_odpowiedzi(czyste)
        ile = f"<span>{n} {liczebnik(n, 'pole', 'pola', 'pól')}</span>" if n else ""
        bar = f'<div class="cv-toolbar"><span><strong>Odpowiedzi przygotowane pod formularz</strong></span>{ile}</div>'
        if czyste.strip():
            return f'{bar}<div class="doc-prose-card"><div class="cv-doc-md">{md_na_html(czyste)}</div></div>'
        return f'{bar}<div class="doc-prose-card">{_pusto_zakladki("Brak odpowiedzi do formularza w teczce.")}</div>'
    _, md = _czytaj(kat, "research-firmy.md")
    o_firmie = f" {escape(firma)}" if firma else ""
    bar = f'<div class="cv-toolbar"><span><strong>Krótka ściąga o firmie{o_firmie}</strong> · zebrana przed pisaniem CV</span></div>'
    if md.strip():
        return f'{bar}<div class="doc-prose-card"><div class="cv-doc-md">{md_na_html(md)}</div></div>'
    return f'{bar}<div class="doc-prose-card">{_pusto_zakladki("Brak informacji o firmie w teczce.")}</div>'


def _ma_dokumenty(kat: Path | None, wys: dict) -> bool:
    if not kat or not kat.is_dir():
        return False
    if wys["cv_pdf"] or wys["list_pdf"]:
        return True
    pliki = (
        "cv-dopasowane.html", "cv-dopasowane-en.html", "cv-dopasowane.md", "cv-dopasowane-en.md",
        "list-motywacyjny.md", "list-motywacyjny-en.md", "research-firmy.md",
    )
    return any((kat / n).is_file() for n in pliki) or any(kat.glob("odpowiedzi-formularza*.md"))


def _podpowiedz_zakladki(klucz: str, wys: dict, firma: str, portal: str, liczba_odp: int = 0) -> str:
    if klucz == "cv":
        return f"Podgląd dopasowanego CV ({wys['cv_pdf']})" if wys.get("cv_pdf") else "Podgląd dopasowanego CV"
    if klucz == "list":
        return f"List motywacyjny dopasowany do {firma}" if firma else "List motywacyjny dopasowany do oferty"
    if klucz == "formularz":
        return f"Gotowe odpowiedzi do pól formularza ({liczba_odp})" if liczba_odp else "Gotowe odpowiedzi do pól formularza"
    if klucz == "firma":
        return f"Krótka ściąga o firmie {firma} zebrana przed pisaniem CV" if firma else "Informacje o firmie"
    return f"Oryginalna treść ogłoszenia z portalu {portal}" if portal else "Oryginalna treść ogłoszenia"


def karta_zakladek(
    kat: Path | None,
    tab: int,
    wiersz: int,
    aktywna: str = "cv",
    *,
    ogloszenie_html: str = "",
    w_toku: bool = False,
    firma: str = "",
    portal: str = "",
    tytul_oferty: str = "",
    opis_oferty: str = "",
) -> tuple[str, bool]:
    """Zwraca `(HTML karty „Dokumenty do aplikacji”, czy zakładka Ogłoszenie została zawarta wewnątrz)`."""
    wys = pliki_wysylki_teczki(kat)
    ma_dok = _ma_dokumenty(kat, wys)

    if wys["cv_pdf"]:
        url_pdf = f"teczka/{int(tab)}/{int(wiersz)}/{quote(wys['cv_pdf'], safe='')}"
        tip_pdf = rama.atrybuty_podpowiedzi(f"Pobiera plik {wys['cv_pdf']}.")
        pobierz_btn = (
            '<div class="doc-actions-inline">'
            f'<a href="{url_pdf}" download="{escape(wys["cv_pdf"], quote=True)}" class="cv-btn-outline"{tip_pdf}>'
            f'{ikona("download", 14)}Pobierz PDF</a></div>'
        )
    else:
        kom_pdf = "Plik PDF będzie gotowy po zakończeniu generowania." if w_toku else "Plik PDF jeszcze nie powstał."
        tip_pdf = rama.atrybuty_podpowiedzi(kom_pdf)
        pobierz_btn = (
            '<div class="doc-actions-inline">'
            f'<button type="button" class="cv-btn-outline" disabled{tip_pdf}>'
            f'{ikona("download", 14)}Pobierz PDF</button></div>'
        )

    tytul_row = (
        '<div class="doc-head-top">'
        '<div class="card-title-row">'
        f'<span class="card-icon">{ikona("file-text", 15)}</span>'
        '<h2 class="card-title">Dokumenty do aplikacji</h2></div>'
        f"{pobierz_btn}</div>"
    )

    if w_toku and not ma_dok:
        return (
            '<section class="cv-card doc-card" aria-label="Dokumenty do aplikacji">'
            f'<div class="doc-card-head no-tabs">{tytul_row}</div>'
            f'<div class="doc-viewer-body">{_szkielet_html(firma)}</div></section>',
            False,
        )
    if not kat or not kat.is_dir():
        return (
            '<section class="cv-card doc-card" aria-label="Dokumenty do aplikacji">'
            f'<div class="doc-card-head no-tabs">{tytul_row}</div>'
            '<div class="doc-viewer-body">'
            f'{_pusto_zakladki("Teczki jeszcze nie ma. Dokumenty powstaną, gdy zacznie się pisanie CV.")}'
            "</div></section>",
            False,
        )
    if not ma_dok:
        return (
            '<section class="cv-card doc-card" aria-label="Dokumenty do aplikacji">'
            f'<div class="doc-card-head no-tabs">{tytul_row}</div>'
            '<div class="doc-viewer-body">'
            f'{_pusto_zakladki("Dokumenty jeszcze nie powstały.")}'
            "</div></section>",
            False,
        )

    kandydaci_odp = sorted(p.name for p in kat.glob("odpowiedzi-formularza*.md"))
    _, md_odp = _czytaj(kat, *kandydaci_odp)
    liczba_odp = ocv.policz_odpowiedzi(formularz_podglad.oczysc_odpowiedzi(md_odp))

    zakladki = ZAKLADKI_KOLEJNOSC if ogloszenie_html else ZAKLADKI_KOLEJNOSC[:4]
    klucze = tuple(k for k, _, _ in zakladki)
    wybrana = aktywna if aktywna in klucze else "cv"

    radia = "".join(
        f'<input type="radio" name="cv-doc-tab" id="cv-tab-{kl}" class="cv-tab-in"'
        + (" checked" if kl == wybrana else "")
        + ">"
        for kl, _, _ in zakladki
    )
    etykiety = []
    for kl, nazwa, ik in zakladki:
        licznik_html = f'<span class="doc-tab-count">{liczba_odp}</span>' if kl == "formularz" else ""
        etykiety.append(
            f'<label for="cv-tab-{kl}" class="doc-tab" role="tab"'
            f'{rama.atrybuty_podpowiedzi(_podpowiedz_zakladki(kl, wys, firma, portal, liczba_odp))}>'
            f'{ikona(ik, 14)}{escape(nazwa)}{licznik_html}</label>'
        )
    panele = "".join(
        f'<div class="cv-tab-panel" data-tab="{kl}" role="tabpanel">'
        f"{_panel_zakladki(kl, kat, tab, wiersz, wys, ogloszenie_html=ogloszenie_html, firma=firma, portal=portal, tytul_oferty=tytul_oferty, opis_oferty=opis_oferty)}"
        "</div>"
        for kl, _, _ in zakladki
    )
    return (
        f'<section class="cv-card doc-card cv-tabs" aria-label="Dokumenty do aplikacji">{radia}'
        f'<div class="doc-card-head">{tytul_row}'
        f'<div class="doc-tabs cv-tabs-head" role="tablist" aria-label="Zakładki dokumentów">{"".join(etykiety)}</div></div>'
        f'<div class="doc-viewer-body">{panele}</div></section>',
        bool(ogloszenie_html),
    )
