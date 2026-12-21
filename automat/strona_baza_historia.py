"""Zakładka „Historia zmian” w Moje CV (`/baza/historia`): dziennik zmian bez limitu, filtr „kto” i przycisk „Cofnij”."""

from __future__ import annotations

import datetime
import re
import urllib.parse
from html import escape
from pathlib import Path

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import baza_dziennik as bd
from automat import rama, strona_cykl
from automat import strona_baza_czesci as cz
from automat import strona_baza_wyciag as sbw
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_widok import Widok

AKCJE_ETYKIETY = {
    "dodaj": ("Dodano", "green"),
    "zastap": ("Zmieniono", "blue"),
    "usun": ("Usunięto", "red"),
    "nieaktualne": ("Nieaktualne", "amber"),
    "naglowek": ("Nagłówek", "blue"),
    "rozstrzygniecie": ("Zapisano decyzję", "blue"),
    "cofnij": ("Cofnięto", "amber"),
}
_RX_OFERTA = re.compile(r"^(\d+)/(\d+)$")


def _czas_czytelny(iso: str) -> str:
    try:
        t = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return (iso or "")[:16].replace("T", " ")
    if strona_cykl.STREFA is not None and t.tzinfo is not None:
        t = t.astimezone(strona_cykl.STREFA)
    return f"{sz.formatuj_date(t.date())} {t:%H:%M}"


def _tresc_linii(linia: str) -> str:
    """Czytelna postać linii faktu albo nagłówka — bez surowych znaków ⛔/⚠ i bez adnotacji `_(potw. ...)_`."""
    tekst = str(linia or "").strip()
    if not tekst:
        return ""
    if tekst.startswith("#"):
        return f'<strong>{escape(tekst.lstrip("# ").strip())}</strong>'
    w = bc.czytaj_linie(tekst)
    if w is None:
        return escape(tekst.replace(bc.ZAKAZ, "").replace(bc.GRANICA, "").strip())
    plakietka = ""
    if w["znacznik"] == bc.ZAKAZ:
        plakietka = '<span class="entry-badge ban" style="margin-right:6px">zakaz</span>'
    elif w["znacznik"] == bc.GRANICA:
        plakietka = '<span class="entry-badge boundary" style="margin-right:6px">granica</span>'
    return plakietka + sbw.tekst_faktu(w["tresc"])


def _filtr_kto(autorzy: list[str], wybrany: str) -> str:
    opcje = [("", "Wszyscy")] + [(a, a) for a in autorzy]
    if wybrany and wybrany not in autorzy:
        opcje.append((wybrany, wybrany))
    przyciski = []
    for wartosc, etykieta in opcje:
        aktywny = wartosc == wybrany
        href = (
            f"baza/historia?kto={urllib.parse.quote(wartosc)}"
            if wartosc
            else "baza/historia"
        )
        klasa = "facet-chip active" if aktywny else "facet-chip"
        cur = ' aria-current="page"' if aktywny else ""
        przyciski.append(
            f'<a class="{klasa}" href="{href}"{cur}>{escape(etykieta)}</a>'
        )
    return (
        '<div class="cv-historia-filters" role="navigation" aria-label="Filtr autora">'
        f'<span class="field-label">{ikona("filter", 15)}<span>Kto:</span></span>'
        f'{"".join(przyciski)}</div>'
    )


def _link_oferty(oferta: str) -> str:
    m = _RX_OFERTA.match(oferta or "")
    if not m:
        return escape(oferta)
    tab, wiersz = m.group(1), m.group(2)
    return f'<a href="oferta/{tab}/{wiersz}">Oferta {tab}/{wiersz}</a>'


def _karta_zmiany(w: Widok, wpis: dict, cofniete: set[str], kto_filtr: str) -> str:
    etykieta_akcji, kolor = AKCJE_ETYKIETY.get(
        wpis.get("akcja", ""), (wpis.get("akcja") or "Zmiana", "gray")
    )
    kto = wpis.get("kto") or "system"
    kiedy = _czas_czytelny(wpis.get("kiedy", ""))
    plik_wzg = str(wpis.get("plik") or "")
    stem = Path(plik_wzg).stem if plik_wzg else ""
    if plik_wzg and not bc.czy_plik_tematu(plik_wzg):
        temat_html = f'<span class="entry-section-pill">Archiwalny wpis</span>'
    else:
        temat_nazwa = cz.etykieta(stem) if stem else "Baza faktów"
        temat_html = (
            f'<a class="entry-section-pill" href="baza/fakty/{escape(stem, quote=True)}">{escape(temat_nazwa)}</a>'
            if stem
            else f'<span class="entry-section-pill">{escape(temat_nazwa)}</span>'
        )
    sekcja = wpis.get("sekcja") or ""
    if sekcja:
        temat_html += f' <span class="fact-meta">· {escape(sekcja)}</span>'

    juz_cofnieto = wpis["id"] in cofniete
    badge_cof = '<span class="static-badge gray">Cofnięto</span>' if juz_cofnieto else ""

    meta_czesci = []
    if wpis.get("uzasadnienie"):
        meta_czesci.append(f'<span>{escape(wpis["uzasadnienie"])}</span>')
    if wpis.get("decyzja_id"):
        meta_czesci.append(f'<span>Decyzja: {escape(wpis["decyzja_id"])}</span>')
    if wpis.get("oferta"):
        meta_czesci.append(f'<span>{_link_oferty(wpis["oferta"])}</span>')
    meta_html = f'<div class="cv-historia-meta">{"".join(meta_czesci)}</div>' if meta_czesci else ""

    wiersze_diff = []
    if wpis.get("linia_przed"):
        wiersze_diff.append(
            '<div class="cv-historia-diff"><strong>Przed:</strong> '
            f'{_tresc_linii(wpis["linia_przed"])}</div>'
        )
    if wpis.get("linia_po"):
        wiersze_diff.append(
            '<div class="cv-historia-diff"><strong>Po:</strong> '
            f'{_tresc_linii(wpis["linia_po"])}</div>'
        )

    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    ukryty_kto = (
        f'<input type="hidden" name="kto" value="{escape(kto_filtr, quote=True)}">'
        if kto_filtr
        else ""
    )
    przycisk_cofnij = "" if wpis["akcja"] == "rozstrzygniecie" or not bc.czy_plik_tematu(plik_wzg) else (
        '<form method="post" action="baza/historia/cofnij" class="m-0">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="id" value="{escape(wpis["id"], quote=True)}">'
        f"{ukryty_kto}"
        f'<button type="submit" class="cv-btn-outline cv-btn-sm"'
        f'{rama.atrybuty_podpowiedzi("Cofnij tę pojedynczą zmianę i złóż Bazowe CV na nowo.")}{wyl}>'
        f'{ikona("arrow-left", 14)}<span>Cofnij</span></button></form>'
    )

    return (
        f'<div class="cv-historia-row" data-historia-id="{escape(wpis["id"], quote=True)}">'
        '<div class="cv-historia-head">'
        '<div class="cv-historia-badges">'
        f'<span class="static-badge {kolor}">{escape(etykieta_akcji)}</span>'
        f"{badge_cof}"
        f'<span class="static-badge blue">{escape(kto)}</span>'
        f'<span class="fact-meta tabular">{escape(kiedy)}</span>'
        f"{temat_html}</div>"
        f"{przycisk_cofnij}</div>"
        f'{"".join(wiersze_diff)}'
        f"{meta_html}</div>"
    )


def strona_historia(
    w: Widok,
    zapytanie: dict | None = None,
    *,
    blad: str = "",
) -> str:
    """`/baza/historia`: dziennik zmian bazy faktów (najnowsze u góry), filtr „kto” i przyciski „Cofnij”."""
    zap = zapytanie or {}
    kto_filtr = " ".join((zap.get("kto") or [""])[0].split())
    cofnieto_ok = (zap.get("cofnieto") or [""])[0] == "1"
    dane = ba.dane_kandydata(w.kon)
    autorzy = bd.autorzy(dane)
    wpisy = bd.czytaj(dane, kto=kto_filtr)
    cofniete = bd.cofniete_ids(dane)

    komunikat = ""
    if blad:
        komunikat = (
            '<section class="alert-banner" role="alert">'
            '<div class="alert-left">'
            f'<div class="alert-icon" aria-hidden="true">{ikona("alert-triangle", 18)}</div>'
            f'<div class="alert-text"><div class="alert-title">{escape(blad)}</div></div>'
            "</div></section>"
        )
    elif cofnieto_ok:
        komunikat = (
            '<section class="alert-banner success" role="status">'
            '<div class="alert-left">'
            f'<div class="alert-icon" aria-hidden="true">{ikona("check", 18)}</div>'
            '<div class="alert-text"><div class="alert-title">'
            "Cofnięto zmianę i złożono bazowe CV na nowo."
            "</div></div></div></section>"
        )

    if wpisy:
        lista_html = (
            '<div class="cv-historia-list" id="cv-baza-historia">'
            + "".join(_karta_zmiany(w, wpis, cofniete, kto_filtr) for wpis in wpisy)
            + "</div>"
        )
    else:
        opis_pusto = (
            "Brak zmian dla wybranego autora."
            if kto_filtr
            else "Historia zmian jest jeszcze pusta. Pojawi się po pierwszym zapisie do bazy."
        )
        lista_html = (
            '<div class="empty-state" id="cv-baza-historia">'
            f'<div class="empty-icon neutral" aria-hidden="true">{ikona("clock", 22)}</div>'
            f'<h2 class="empty-title">{escape(opis_pusto)}</h2></div>'
        )

    tip_hist = (
        "Każda zmiana w Twojej bazie faktów trafia tutaj bez limitu. "
        "Każdą niezmienioną później linię możesz cofnąć."
    )
    pasek = (
        '<div class="pane-toolbar">'
        '<div class="pane-toolbar-info">'
        f'<div class="pane-toolbar-title" tabindex="0"{rama.atrybuty_podpowiedzi(tip_hist)}>'
        f'{ikona("clock", 16)}<span>Historia zmian</span>{rama.ikona_podpowiedzi()}</div>'
        "</div>"
        f"{_filtr_kto(autorzy, kto_filtr)}</div>"
    )
    wnetrze = f'<div class="tab-pane-pad">{pasek}{lista_html}</div>'
    return cz.rama_moje_cv(w, "Historia zmian", "baza/historia", wnetrze, komunikaty=komunikat)
