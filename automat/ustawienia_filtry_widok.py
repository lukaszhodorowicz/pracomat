"""Widok sekcji „Filtry” w Ustawieniach (nowy wygląd): chipy źródeł, karty słów z ×, Jak wspólne/Własne, Przywróć domyślne.

Opisy opcji siedzą wyłącznie w `data-tooltip` z `.tip-indicator` (bez widocznych podpisów pod opcjami).
"""

from __future__ import annotations

from html import escape

from automat import rama
from automat import ustawienia_filtry_akcje as ufa
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_podpowiedzi as upod
from automat import ustawienia_schemat as us
from automat.ikony import ikona
from automat.ustawienia_klucze_szukanie import PORTALE
from automat.ustawienia_typy import Klucz

KARTY_GLOWNE = (
    ("tytul_zakazane", "Odrzucam, gdy tytuł zawiera", "x"),
    ("tytul_wyjatki", "Chyba że zawiera", "check"),
    ("tytul_szum", "Szum", "alert-circle"),
    ("wykluczone_systemy", "Pomijane systemy", "adjustments"),
    ("firmy_blokowane", "Firmy pomijane", "building"),
)
KARTY_N8N = (
    ("zlecenia_szuka", "Zlecenia: szuka wykonawcy", "search"),
    ("zlecenia_oferuje", "Zlecenia: oferuje usługi i pomijane", "x"),
)
POLA_PROGI = ("min_roczne", "min_mies", "max_wiek_dni")
KROKI_LICZB = {
    "min_roczne": 1000, "min_mies": 500, "max_wiek_dni": 1,
    "prog_3b_znakow": 50, "prog_3b_agenta_znakow": 20, "okno_alternatywy_znakow": 10,
}


def _odmiana_opcji(n: int) -> str:
    if n == 1:
        return "1 opcja"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return f"{n} opcje"
    return f"{n} opcji"


def _przycisk_domyslne(cel: str, tytul: str) -> str:
    return (
        f'<button type="submit" name="przywroc_domyslne" value="{ctl._a(cel)}" '
        f'class="ust-btn-domyslne" aria-label="Przywróć domyślne: {ctl._a(tytul)}">'
        f'{ikona("refresh", 13)}Przywróć domyślne</button>'
    )


def _chipy_edycja(k: Klucz, tekst: str, tytul: str, blad: str, ton: str = "") -> str:
    id_, n = ctl._id(k.nazwa), ctl._a(k.nazwa)
    elementy = [linia.strip() for linia in tekst.splitlines() if linia.strip()]
    ton_kl = f" {ton}" if ton else ""
    chipy = "".join(
        f'<span class="ust-chip tag-chip{ton_kl}" data-ust-chip><span class="ust-chip-txt" data-ust-chip-txt>{escape(el)}</span>'
        f'<button type="button" class="ust-chip-del tag-chip-remove" data-ust-usun aria-label="Usuń {ctl._a(el)}">{ikona("x", 12)}</button></span>'
        for el in elementy
    )
    dodaj = (
        '<span class="ust-chip-add-wrap" data-ust-dodaj-wrap>'
        f'<input type="text" class="ust-chip-input" data-ust-nowy data-ust-stale-pole="1" '
        f'placeholder="dodaj słowo" aria-label="Dodaj pozycję do listy: {ctl._a(tytul)}">'
        f'<button type="button" class="ust-chip-add chip-add-trigger" data-ust-dodaj>{ikona("plus", 13)}Dodaj</button></span>'
    )
    wiersze = max(3, min(10, tekst.count("\n") + 2))
    return (
        f'<div class="ust-chips-wrap" data-ust-js="chipy"><div class="ust-chips chip-list" data-ust-lista>{chipy}{dodaj}</div>'
        f'<textarea class="text-area form-control ust-chips-src" id="{id_}" name="{n}" rows="{wiersze}">{escape(tekst)}</textarea>'
        f"{ctl._blad_html(blad)}</div>"
    )


def _podglad_wyszarzony(elementy: list, klucz_wsp: str = "") -> str:
    atryb = f' data-ust-wsp-podglad="{ctl._a(klucz_wsp)}"' if klucz_wsp else ""
    wnetrze = (
        "".join(f'<span class="ust-chip tag-chip ust-chip-wsp">{escape(str(el))}</span>' for el in elementy)
        if elementy
        else '<span class="ust-filtr-pusto">Brak słów (pusta lista)</span>'
    )
    return f'<div class="ust-chips chip-list ust-chips-wsp"{atryb}>{wnetrze}</div>'


def _karta_listy(
    k: Klucz, tytul: str, ik: str, dane_pliku: dict, wprowadzone, blad: str,
    wyszarzone: bool = False, podglad: list | None = None, klucz_wsp: str = "",
) -> str:
    t = ctl.teksty(k, us.obecna(k, dane_pliku), wprowadzone)
    tekst, n = (t[-1] if t else ""), ctl._a(k.nazwa)
    opis_tip = (
        f"Wartości wspólne — przełącz na „Własne”, aby edytować. {k.opis}"
        if wyszarzone and k.opis
        else ("Wartości wspólne — przełącz na „Własne”, aby edytować." if wyszarzone else (k.opis or "Wpisz i naciśnij Enter."))
    )
    tip = rama.atrybuty_podpowiedzi(opis_tip, kotwica=".ust-filtr-card-h3")
    nag_akcja = '<span class="static-badge gray">Jak wspólne</span>' if wyszarzone else _przycisk_domyslne(k.nazwa, tytul)
    nag = (
        '<div class="ust-filtr-card-head">'
        f'<h3 class="ust-filtr-card-h3">{ikona(ik, 17)}<span>{escape(tytul)}</span>{rama.ikona_podpowiedzi()}</h3>'
        f"{nag_akcja}</div>"
    )
    ton = "exclude" if k.sciezka[-1] in ("tytul_zakazane", "tytul_szum", "firmy_blokowane", "wykluczone_systemy", "anty_sygnaly", "blokery") else "mint"
    if wyszarzone:
        ukryte = f'<textarea class="ust-chips-src" name="{n}" hidden>{escape(tekst)}</textarea>'
        cialo = f"{_podglad_wyszarzony(podglad or [], klucz_wsp)}{ukryte}{ctl._blad_html(blad)}"
    else:
        firmy = k.opcjonalny and k.sciezka[-1] == "firmy_blokowane"
        podpis = "Firmy z listy wspólnej:" if firmy else "Obecnie przejmuje ze wspólnych:"
        dziedz = (
            f'<div class="ust-filtr-dziedziczone"><span class="ust-para-sub">{podpis}</span>'
            f"{_podglad_wyszarzony(podglad or [], klucz_wsp)}</div>"
            if firmy or (k.opcjonalny and not tekst.strip() and podglad)
            else ""
        )
        cialo = f"{dziedz}{_chipy_edycja(k, tekst, tytul, blad, ton=ton)}"
    klasa = "cv-card ust-card ust-filtr-card ust-filtr-card-wsp" if wyszarzone else "cv-card ust-card ust-filtr-card"
    return f'<section class="{klasa}" data-pole="{n}"{tip}>{nag}{cialo}</section>'


def _stepper_filtra(k: Klucz, wartosc, wprowadzone, blad: str) -> str:
    if k.typ in ("ulamek", "wybor"):
        return upod.przystosuj_pole(ctl.pole(k, wartosc, wprowadzone, blad), k)
    id_, t = ctl._id(k.nazwa), ctl.teksty(k, wartosc, wprowadzone)
    val_str, n = (t[-1] if t else ""), ctl._a(k.nazwa)
    krok = KROKI_LICZB.get(k.sciezka[-1], 1)
    gr = (f' min="{int(k.min)}"' if k.min is not None else "") + (f' max="{int(k.max)}"' if k.max is not None else "")
    szer = " ust-step-wide" if (k.max is not None and k.max >= 10000) else ""
    tip = rama.atrybuty_podpowiedzi(k.opis, kotwica=".ust-label")
    ik_tip = rama.ikona_podpowiedzi() if k.opis else ""
    return (
        f'<div class="pole ust-pole field" data-pole="{n}"{tip}>'
        f'<label class="ust-label field-label" for="{id_}">{escape(k.etykieta)}{ik_tip}</label>'
        '<div class="ust-stepper stepper" data-ust-js="stepper">'
        f'<button type="button" class="ust-step-btn stepper-btn" data-ust-krok="-{krok}" aria-label="Mniej">−</button>'
        f'<input type="number" step="1"{gr} class="ust-step-val{szer}" id="{id_}" name="{n}" value="{ctl._a(val_str)}" inputmode="numeric" aria-label="{ctl._a(k.etykieta)}">'
        f'<button type="button" class="ust-step-btn stepper-btn" data-ust-krok="{krok}" aria-label="Więcej">+</button>'
        f"</div>{ctl._blad_html(blad)}</div>"
    )


def _karta_progow(
    klucze_progow: list[Klucz], tytul: str, ik: str, dane_pliku: dict, wprowadzone, bledy: dict,
    wyszarzone: bool = False, wspolne: dict | None = None,
) -> str:
    if not klucze_progow:
        return ""
    cel = ",".join(k.nazwa for k in klucze_progow)
    nag_akcja = '<span class="static-badge gray">Jak wspólne</span>' if wyszarzone else _przycisk_domyslne(cel, tytul)
    nag = f'<div class="ust-filtr-card-head"><h3 class="ust-filtr-card-h3">{ikona(ik, 17)}<span>{escape(tytul)}</span></h3>{nag_akcja}</div>'
    if wyszarzone:
        pozycje = []
        for k in klucze_progow:
            t = ctl.teksty(k, us.obecna(k, dane_pliku), wprowadzone)
            val_str, n = (t[-1] if t else ""), ctl._a(k.nazwa)
            wsp_w = (wspolne or {}).get(k.sciezka[-1], "")
            tip = rama.atrybuty_podpowiedzi(k.opis, kotwica=".ust-label")
            ik_tip = rama.ikona_podpowiedzi() if k.opis else ""
            pozycje.append(
                f'<div class="pole ust-pole field" data-pole="{n}"{tip}><span class="ust-label field-label">{escape(k.etykieta)}{ik_tip}</span>'
                f'<span class="ust-filtr-wsp-num" data-ust-wsp-liczba="{ctl._a(k.sciezka[-1])}">{escape(str(wsp_w))}</span>'
                f'<input type="hidden" name="{n}" value="{ctl._a(val_str)}">{ctl._blad_html(bledy.get(k.nazwa, ""))}</div>'
            )
        cialo = f'<div class="ust-grid-kontakt form-grid-2">{"".join(pozycje)}</div>'
    else:
        cialo = '<div class="ust-grid-kontakt form-grid-2">' + "".join(
            _stepper_filtra(k, us.obecna(k, dane_pliku), wprowadzone, bledy.get(k.nazwa, "")) for k in klucze_progow
        ) + "</div>"
    klasa = "cv-card ust-card ust-filtr-card ust-filtr-card-wsp" if wyszarzone else "cv-card ust-card ust-filtr-card"
    return f'<section class="{klasa}" data-pole="{ctl._a(klucze_progow[0].nazwa)}">{nag}{cialo}</section>'


def _pasek_zrodel(aktywne: str, z_wlasnymi: set[str]) -> str:
    kl_wsp = "ust-filtr-zrodlo active" if aktywne == "wspolne" else "ust-filtr-zrodlo"
    chipy = [
        f'<a class="{kl_wsp}" href="ustawienia/filtry" data-ust-filtr-zrodlo="wspolne" '
        f'aria-pressed="{"true" if aktywne == "wspolne" else "false"}">{ikona("world", 15)}Wspólne</a>'
    ]
    for kod, etykieta in PORTALE:
        akt = aktywne == kod
        kl = "ust-filtr-zrodlo active" if akt else "ust-filtr-zrodlo"
        kropka = '<span class="ust-filtr-dot" aria-hidden="true"></span>' if kod in z_wlasnymi else ""
        chipy.append(
            f'<a class="{kl}" href="ustawienia/filtry?zrodlo={kod}" data-ust-filtr-zrodlo="{kod}" '
            f'aria-pressed="{"true" if akt else "false"}">{escape(etykieta)}{kropka}</a>'
        )
    return f'<div class="ust-filtr-zrodla" role="navigation" aria-label="Źródła filtrów">{"".join(chipy)}</div>'


def _dodatkowe(karty: list[str], otwarte: bool, etykieta: str) -> str:
    if not karty:
        return ""
    licznik = f'<span class="collapsible-count">{escape(_odmiana_opcji(len(karty)))}</span>'
    return (
        f'<details class="collapsible-card ust-zaaw{" has-error" if otwarte else ""}"{" open" if otwarte else ""}>'
        '<summary class="collapsible-trigger ust-zaaw-sum">'
        f'<span class="collapsible-title-row">{ikona("adjustments", 17)}<span class="collapsible-title">{escape(etykieta)}</span>{licznik}</span>'
        f'<span class="collapsible-chevron ust-zaaw-chev" aria-hidden="true">{ikona("chevron-down", 16)}</span></summary>'
        f'<div class="collapsible-body ust-zaaw-body"><div class="ust-grid-2">{"".join(karty)}</div></div></details>'
    )


def _pasek_trybu(kod: str, etykieta: str, ma_wlasne: bool) -> str:
    stan_badge = (
        '<span class="static-badge green"><span class="badge-dot" aria-hidden="true"></span>Własne</span>'
        if ma_wlasne
        else '<span class="static-badge gray">Jak wspólne</span>'
    )
    tip = rama.atrybuty_podpowiedzi(
        "Własne ustawienia dla tego źródła." if ma_wlasne else "Używa ustawień wspólnych; kliknij „Własne”, aby nadpisać."
    )
    return (
        f'<div class="cv-card ust-card ust-filtr-tryb-card" data-pole="tryb.{kod}"{tip}><div class="ust-filtr-tryb-bar">'
        f'<div class="ust-filtr-tryb-info"><span class="ust-filtr-tryb-nazwa">{escape(etykieta)}</span>{stan_badge}{rama.ikona_podpowiedzi()}</div>'
        f'<div class="ust-filtr-tryb-group" role="group" aria-label="Tryb filtrów: {ctl._a(etykieta)}" '
        f'data-ust-filtr-tryb="{kod}" data-tryb="{"wlasne" if ma_wlasne else "wspolne"}">'
        f'<button type="submit" name="filtr_wspolne" value="{kod}" class="ust-filtr-tryb-btn{" active" if not ma_wlasne else ""}" '
        f'aria-pressed="{"true" if not ma_wlasne else "false"}">{ikona("world", 15)}Jak wspólne</button>'
        f'<button type="submit" name="filtr_wlasne" value="{kod}" class="ust-filtr-tryb-btn{" active" if ma_wlasne else ""}" '
        f'aria-pressed="{"true" if ma_wlasne else "false"}">{ikona("pencil", 15)}Własne</button></div></div></div>'
    )


def _panel_zrodla(
    kod: str, etykieta: str, klucze_zrodla: list[Klucz], dane_c: dict, wspolne: dict, wprowadzone, bledy: dict, aktywne: bool
) -> str:
    mapa = {k.sciezka[-1]: k for k in klucze_zrodla}
    jest_portal = kod != "wspolne"
    ma_wlasne = ufa.ma_wlasne_portalu(klucze_zrodla, dane_c) if jest_portal else True
    wyszarzone = jest_portal and not ma_wlasne

    czesci = [_pasek_trybu(kod, etykieta, ma_wlasne)] if jest_portal else []
    uzyte: set[str] = set()
    karty_gl = []
    for np, tytul, ik in KARTY_GLOWNE + (KARTY_N8N if kod == "n8n_zlecenia" else ()):
        if (k := mapa.get(np)) is None:
            continue
        uzyte.add(np)
        podglad = wspolne.get(np, [])
        karty_gl.append(_karta_listy(k, tytul, ik, dane_c, wprowadzone, bledy.get(k.nazwa, ""), wyszarzone, podglad, np))
    if karty_gl:
        czesci.append(f'<div class="ust-grid-2">{"".join(karty_gl)}</div>')

    progi_kl = [mapa[n] for n in POLA_PROGI if n in mapa]
    uzyte.update(k.sciezka[-1] for k in progi_kl)
    if progi_kl:
        czesci.append(_karta_progow(progi_kl, "Progi stawki i wieku oferty", "cash", dane_c, wprowadzone, bledy, wyszarzone, wspolne))

    parametry = [k for k in klucze_zrodla if k.sciezka[-1] not in uzyte and k.typ in ("liczba", "ulamek", "wybor")]
    uzyte.update(k.sciezka[-1] for k in parametry)
    reszta_kl = [k for k in klucze_zrodla if k.sciezka[-1] not in uzyte]
    karty_dod = [
        _karta_listy(
            k, k.etykieta, "list-check", dane_c, wprowadzone, bledy.get(k.nazwa, ""), wyszarzone,
            wspolne.get(k.sciezka[-1], []),
            k.sciezka[-1],
        )
        for k in reszta_kl
    ]
    if parametry:
        karty_dod.insert(0, _karta_progow(parametry, "Punktacja, stawka i region", "adjustments",
                                         dane_c, wprowadzone, bledy, wyszarzone, wspolne))
    et_dod = "Dodatkowe filtry treści, tytułu i zleceń" if kod == "wspolne" else "Dodatkowe filtry treści i tytułu"
    czesci.append(_dodatkowe(karty_dod, any(k.nazwa in bledy for k in (*reszta_kl, *parametry)), et_dod))
    return f'<div class="ust-filtr-panel" data-ust-filtr-panel="{kod}"{"" if aktywne else " hidden"}>{"".join(czesci)}</div>'


def widok_filtry(klucze, dane: dict, wprowadzone, bledy: dict, info: dict, zrodlo: str = "wspolne") -> str:
    """Sekcja „Filtry” (`/ustawienia/filtry`): chipy Wspólne + 13 portali oraz karty dla każdego źródła."""
    dane_c = dane.get("C") or {}
    wspolne = ufa.efektywne_wspolne(dane_c)
    aktywne = ufa.zrodlo_z_klucza(next(iter(bledy))) if bledy else ufa.norm_zrodlo(zrodlo)
    grupy: dict[str, list[Klucz]] = {"wspolne": [], **{kod: [] for kod, _ in PORTALE}}
    for k in klucze:
        if k.plik in dane:
            grupy[ufa.zrodlo_z_klucza(k.nazwa)].append(k)
    z_wlasnymi = {kod for kod, _ in PORTALE if ufa.ma_wlasne_portalu(grupy[kod], dane_c)}
    panele = [_panel_zrodla("wspolne", "Wspólne", grupy["wspolne"], dane_c, wspolne, wprowadzone, bledy, aktywne == "wspolne")]
    panele += [_panel_zrodla(kod, et, grupy[kod], dane_c, wspolne, wprowadzone, bledy, aktywne == kod) for kod, et in PORTALE]
    val_zr = "" if aktywne == "wspolne" else aktywne
    return (
        '<section class="ust-sec" id="ust-filtry-sekcja" data-ust-js="filtry-zrodla">'
        f'<h2 class="ust-sec-h2">{ikona("filter", 20)}<span>Filtry</span></h2>'
        f'<input type="hidden" name="_zrodlo" value="{ctl._a(val_zr)}" data-ust-zrodlo-input>'
        f'{_pasek_zrodel(aktywne, z_wlasnymi)}{"".join(panele)}</section>'
    )
