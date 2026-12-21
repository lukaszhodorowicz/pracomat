"""Ekran katalogu ofert i jego nagłówek."""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import oferty_filtry as f
from automat.oferty_filtry_widok import pasek_filtrow
from automat import oferty_liczniki as ol
from automat import oferty_szukaj
from automat import oferty_wszystkie as ow
from automat import rama
from automat.ikony import ikona as ikona_tabler
from automat.odswiez import CO_PASEK, atrybuty as odswiez_atrybuty
from automat.strona_szablon import liczebnik

OFERTY_CSS = (Path(__file__).with_name("oferty.css")).read_text(encoding="utf-8")

ZAKLADKI_WIDOKU = (
    ("", "Wszystkie", "layout-grid", "Cały katalog zebranych ogłoszeń ze wszystkich portali"),
    ("decyzja", "Do decyzji", "clock", "Ocenione oferty czekające na Twoją decyzję o napisaniu CV"),
    ("pytania-blokady", "Pytania i blokady", "circle-question", "Oferty czekające na odpowiedź lub usunięcie blokady"),
    ("gotowe", "CV gotowe", "circle-check", "Oferty z gotowym, zweryfikowanym CV gotowe do wysyłki"),
    ("w-trakcie", "W trakcie", "loader", "Automat aktualnie przygotowuje lub wysyła zgłoszenie"),
    ("wyslana", "Wysłane", "send", "Aplikacje już wysłane — ze szczegółami i potwierdzeniem w teczce"),
    ("pominieta", "Pominięte", "ban", "Pominięte automatycznie poniżej progu lub poza kryteriami"),
    ("odrzucona", "Odrzucone", "x", "Oferty odrzucone ręcznie przez Ciebie"),
)

def _zakladki(filtry: f.Filtry, liczniki: dict[str, int]) -> str:
    przyciski = []
    for kl, nazwa, ik, opis in ZAKLADKI_WIDOKU:
        aktywna = filtry.zakladka == kl and not filtry.stan
        klasa = "status-tab cv-tab active" if aktywna else "status-tab cv-tab"
        cur = ' aria-current="page"' if aktywna else ""
        tip = rama.atrybuty_podpowiedzi(opis, "bottom")
        adres = filtry.adres(zakladka=kl, stan="", strona=1)
        data_tab = kl or "all"
        przyciski.append(
            f'<a href="{escape(adres, quote=True)}" class="{klasa}" data-tab="{escape(data_tab, quote=True)}"{cur}{tip}>'
            f'<span class="tab-icon">{ikona_tabler(ik, 14)}</span>'
            f"{escape(nazwa)} "
            f'<span class="tab-count tabular">{ow.liczba_fmt(liczniki.get(kl, 0))}</span></a>'
        )
    return f'<nav class="status-tabs-wrap" id="cv-oferty-tabs" aria-label="Stan oferty">{"".join(przyciski)}</nav>'


def cel_szukania(w, zapytanie: dict) -> str | None:
    """Jednoznaczny numer lub adres otwiera ofertę z całego katalogu."""
    q = (zapytanie.get("q") or [""])[0].strip()
    if (dopasuj := oferty_szukaj.dopasowanie_dokladne(q)) is None:
        return None
    wyniki = [o for o in ol.katalog_ofert(w) if dopasuj(o)]
    return f"oferta/{wyniki[0]['tab']}/{wyniki[0]['id']}" if len(wyniki) == 1 else None


def pigulka_skanowania_wnetrze(d: dict) -> str:
    if d["trwa"]:
        return rama.pasek_wnetrze(d["ostatnie"], d["nastepne"], d["wskaznik"], True)
    skan = f"Ostatnie skanowanie: {d['ostatnie_skanowanie']}" if d["ostatnie_skanowanie"] else "Jeszcze nie skanowano"
    return f'<span class="cv-pulse-dot status-dot status-green" aria-hidden="true"></span><span class="tabular">{escape(skan)}</span>'


def _pigulka_skanowania(d: dict) -> str:
    odswiez = odswiez_atrybuty("fragment/pasek/oferty", CO_PASEK) if d["trwa"] else ""
    return f'<a class="cv-cykl cv-oferty-skan" href="dziennik" id="cv-cykl"{odswiez}>{pigulka_skanowania_wnetrze(d)}</a>'


def strona(w, zapytanie: dict) -> str:
    """Cały ekran `/oferty` dla zapytania z adresu (`parse_qs`)."""
    filtry = f.Filtry.z_zapytania(zapytanie, w.dzis_warszawa)
    wszystkie = ol.katalog_ofert(w)
    liczniki_z = ow.liczby_zakladek(w, filtry)
    lista = ow.pasujace(w, filtry)
    razem = len(wszystkie)
    ile_portali = len({o["portal"] for o in wszystkie if o.get("portal")})
    meta_portale = f" · {ow.liczba_fmt(ile_portali)} {liczebnik(ile_portali, 'portal', 'portale', 'portali')}"
    meta_tekst = f"{ow.liczba_fmt(razem)} {liczebnik(razem, 'ogłoszenie', 'ogłoszenia', 'ogłoszeń')}{meta_portale}"
    pasek_lewa = (
        '<div class="page-title-row" id="cv-oferty-head">'
        '<h1 class="page-h1 view-title">Oferty</h1>'
        f'<span class="catalog-meta-pill cv-oferty-meta tabular"{rama.atrybuty_podpowiedzi(ow.podpis_sortu(filtry), "bottom")}>{escape(meta_tekst)}</span>'
        "</div>"
    )
    tresc = (
        f'<div class="cv-stack">{_zakladki(filtry, liczniki_z)}{pasek_filtrow(w, filtry)}'
        f'{rama.wskaznik_listy()}<div id="cv-oferty-postep"></div>{ow.sekcja(w, filtry, lista)}</div>'
    )
    d = w.dane_ramy()
    return rama.strona_html(
        "Oferty", "oferty", tresc, w.token, d["liczniki"], d["ostatnie"], d["nastepne"], d["wskaznik"], d["trwa"],
        dodatkowy_css=OFERTY_CSS, agent_aktywny=w.aktywna, pasek_lewa=pasek_lewa,
        pasek_prawa=_pigulka_skanowania(d), stan_automatu=d["stan_automatu"],
    )
