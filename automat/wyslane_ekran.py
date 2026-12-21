"""Ekran Wysłane według makiety: etapy, szybkie filtry i materiały wysyłki."""

from __future__ import annotations

import datetime
from html import escape

from automat import oferty_sort as osort
from automat import rama, stan_wysylki, wyslane_poczta
from automat import stan_odpowiedzi as so
from automat import stan_oferty_opis as opis_stanu
from automat.ikony import ikona
from automat.oferty_filtry import normuj, strona_listy
from automat.strona_oferty import _o
from automat.strona_oferty_dzis import dzien_znalezienia
from automat.strona_widok import STANY_WYSLANE, Widok
from automat.wyslane_filtry import ETYKIETA_CISZY, PROG_CISZY, adres_listy, baner_ciszy, kontrolki_listy
from automat.wyslane_wiersz import (
    FILTRY_WYSLANYCH,
    KOLUMNY_SORTU,
    SORT_DOMYSLNY,
    metoda_wysylki,
    naglowki_tabeli,
    potwierdzenie_info,
    wiersz_wyslanego,
)


def _napis(wartosc) -> str | None:
    return normuj(str(wartosc or "").strip()) or None


KLUCZE_SORTU = {
    "stanowisko": lambda p: _napis(p["o"]["tytul"]),
    "firma": lambda p: _napis(p["o"]["firma"]),
    "data": lambda p: osort.czas_sortu(p["data"]),
    "stan": lambda p: (list(FILTRY_WYSLANYCH).index(p["stan"]), _napis(p["zdarzenie"]) or ""),
}


def _data_wyslania(a: dict, z: dict) -> str:
    return str(z.get("kliknieto") or z.get("zakonczono") or a["zmieniono"] or "")


def _wiek(data_iso: str, dzis: datetime.date) -> int | None:
    try:
        return (dzis - datetime.date.fromisoformat(dzien_znalezienia(data_iso))).days
    except ValueError:
        return None


def _stan_pusty(ile_all: int, filtr: str, kw: dict) -> str:
    if ile_all == 0:
        return (
            '<div class="wyslane-empty-state">'
            f'<div class="wyslane-empty-icon" aria-hidden="true">{ikona("send", 24)}</div>'
            '<h2 class="wyslane-empty-title">Jeszcze nic nie wysłałem.</h2>'
            '<p class="wyslane-empty-desc">Gdy wyślesz pierwsze zgłoszenie, pojawi się ono tutaj razem z '
            "potwierdzeniem wysyłki, wysłanym plikiem CV oraz śledzeniem odpowiedzi.</p>"
            '<div class="wyslane-empty-actions">'
            '<a href="./" class="cv-btn-primary">Przejdź do gotowych CV w „Do zrobienia”</a></div></div>'
        )
    q, bez_potw, dni30 = kw["q"], kw["bez_potw"], kw["dni30"]
    tylko_etap = filtr != "wszystkie" and not q and not bez_potw and not dni30 and not kw["cisza"]
    tytul = "Brak zgłoszeń w tym stanie." if tylko_etap else "Brak zgłoszeń dla wybranych filtrów."
    aktywne = [
        t for ok, t in (
            (filtr != "wszystkie", f"etap „{FILTRY_WYSLANYCH[filtr][0]}”"),
            (bez_potw, "„Bez potwierdzenia”"),
            (kw["cisza"], f"„{ETYKIETA_CISZY}”"),
            (dni30, "„Ostatnie 30 dni”"),
            (bool(q), f"fraza „{q}”"),
        ) if ok
    ]
    opis = (
        f"Żadne z {ile_all} wysłanych zgłoszeń nie pasuje jednocześnie do: {', '.join(aktywne)}."
        if aktywne
        else "Brak pasujących zgłoszeń."
    )
    return (
        '<div class="wyslane-empty-state">'
        f'<div class="wyslane-empty-icon is-filter" aria-hidden="true">{ikona("search", 23)}</div>'
        f'<h2 class="wyslane-empty-title">{escape(tytul)}</h2>'
        f'<p class="wyslane-empty-desc">{escape(opis)}</p>'
        '<div class="wyslane-empty-actions">'
        '<a href="wyslane" class="cv-btn-outline wyslane-pusto-reset">Wyczyść wszystkie filtry</a></div></div>'
    )


def _pasuje_szukanie(p: dict, q_norm: str) -> bool:
    if not q_norm:
        return True
    _, met_et, _ = metoda_wysylki(p["z"])
    hay = normuj(
        f"{p['o'].get('tytul', '')} {p['o'].get('firma', '')} {p['z'].get('system', '')} "
        f"#{p['o'].get('id', '')} {p['o'].get('id', '')} {met_et} {p['zdarzenie']}"
    )
    return q_norm in hay


def strona(w: Widok, zapytanie: dict | None = None) -> str:
    apki = w.aplikacje(STANY_WYSLANE)
    zap = zapytanie or {}
    filtr = (zap.get("stan") or ["wszystkie"])[0]
    if filtr not in FILTRY_WYSLANYCH:
        filtr = "wszystkie"
    q = str((zap.get("q") or [""])[0]).strip()
    q_norm = normuj(q.lstrip("#")) if q.startswith("#") and q[1:].isdigit() else normuj(q)
    bez_potw = str((zap.get("bez_potw") or [""])[0]).strip() == "1"
    dni30 = str((zap.get("dni") or [""])[0]).strip() == "30"
    cisza = (zap.get("cisza") or [""])[0] == "1"
    kw = {"q": q, "bez_potw": bez_potw, "dni30": dni30, "cisza": cisza}
    sort, rosnaco = osort.odczytaj(
        (zap.get("sort") or [""])[0], (zap.get("kierunek") or [""])[0], KOLUMNY_SORTU, SORT_DOMYSLNY
    )

    wysylki = stan_wysylki.Wysylki(w.s)
    odpowiedzi = so.Odpowiedzi(w.s).wszystkie()
    dzis = w.dzis_warszawa

    wszystkie: list[dict] = []
    for a in apki:
        z = wysylki.ostatnie(a["tab"], a["wiersz"]) or {}
        wpis = odpowiedzi.get((a["tab"], a["wiersz"]))
        stan, zdarzenie, cytat = opis_stanu.stan_odpowiedzi_wyslanej(a["stan"], z, wpis)
        data = _data_wyslania(a, z)
        wiek = _wiek(data, dzis)
        potw_ok, potw_et, potw_tip = potwierdzenie_info(a, z, zdarzenie)
        wszystkie.append({
            "a": a, "z": z, "wpis": wpis, "o": _o(a), "stan": stan, "zdarzenie": zdarzenie,
            "cytat": cytat, "data": data, "potw_ok": potw_ok, "potw_et": potw_et,
            "potw_tip": potw_tip, "w_30_dni": wiek is not None and 0 <= wiek <= 30,
            "cisza": stan == "czeka" and wiek is not None and wiek >= PROG_CISZY,
        })

    liczniki = {"wszystkie": len(wszystkie), **{kl: 0 for kl, _, _, _, _ in so.STANY}}
    for p in wszystkie:
        liczniki[p["stan"]] = liczniki.get(p["stan"], 0) + 1
    ile_bp = sum(1 for p in wszystkie if not p["potw_ok"])
    ile_cisza = sum(1 for p in wszystkie if p["cisza"])
    ile_30 = sum(1 for p in wszystkie if p["w_30_dni"])

    pasujace = [
        p for p in wszystkie
        if (filtr in ("wszystkie", p["stan"]))
        and (not bez_potw or not p["potw_ok"])
        and (not cisza or p["cisza"])
        and (not dni30 or p["w_30_dni"])
        and _pasuje_szukanie(p, q_norm)
    ]
    pasujace = osort.uloz(pasujace, KLUCZE_SORTU[SORT_DOMYSLNY], False)
    if (sort, rosnaco) != (SORT_DOMYSLNY, False):
        pasujace = osort.uloz(pasujace, KLUCZE_SORTU[sort], rosnaco)

    nr = rama.numer_strony(zap)
    strona_poz, stron = strona_listy(pasujace, nr)
    nr = min(nr, stron)

    def adres_strony(numer: int) -> str:
        return adres_listy(filtr, sort, rosnaco, numer, **kw)

    wroc = adres_strony(nr)
    strony_html = rama.strony(adres_strony, nr, stron)
    stopka = f'<div class="wyslane-strony">{strony_html}</div>' if strony_html else ""
    wiersze, modale = [], []
    for idx, p in enumerate(strona_poz):
        wiersz, modal = wiersz_wyslanego(w, p, filtr, wroc, idx >= len(strona_poz) - 2 and len(strona_poz) >= 4)
        wiersze.append(wiersz)
        if modal:
            modale.append(modal)

    adres_sort = adres_listy(filtr, SORT_DOMYSLNY, False, **kw)
    tabela = (
        '<div class="wyslane-table-scroll"><table class="wyslane-table">'
        + naglowki_tabeli(sort, rosnaco, adres_sort)
        + "<tbody>" + "".join(wiersze) + "</tbody></table></div>" + stopka
        if wiersze
        else _stan_pusty(len(wszystkie), filtr, kw)
    )
    zakres_tip = (
        "Co wysłałem i co odpowiedziały firmy. "
        "Stan odpowiedzi zmieniasz ręcznie przy każdym zgłoszeniu — Twój wybór ma pierwszeństwo przed automatem."
    )
    pasek_lewa = (
        '<div class="page-title-row"><h1 class="page-h1">Wysłane</h1>'
        f'<span class="page-scope-tag" tabindex="0"{rama.atrybuty_podpowiedzi(zakres_tip, "bottom")}>'
        f'<span>Śledzenie rekrutacji</span>{ikona("info-circle", 13)}</span></div>'
    )
    kontrolki = kontrolki_listy(
        filtr, liczniki, sort, rosnaco, kw, ile_bp, ile_cisza, ile_30, len(pasujace), len(wszystkie)
    )
    baner = baner_ciszy(ile_cisza, filtr, sort, rosnaco, kw)
    pasek_prawa = wyslane_poczta.pigulka_poczty(w, wroc)
    tresc = (
        f'<section class="wyslane-page" id="cv-wyslane">'
        f'{baner}<div class="wyslane-card">{kontrolki}{tabela}</div>{"".join(modale)}</section>'
    )
    return rama.zloz(w, "Wysłane", "wyslane", tresc, pasek_lewa=pasek_lewa,
                     pasek_prawa=pasek_prawa, arkusz_ekranu=rama.ADRES_WYSLANE)
