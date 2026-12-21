"""Widok zakładki „Wzorce odsiewu” (`/ustawienia/odsiew`) w nowym wyglądzie: pigułki sekcji tej zakładki + karty."""

from __future__ import annotations

from html import escape

from automat import ustawienia_filtry_widok as ufw
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_podpowiedzi as upod
from automat import ustawienia_schemat as us
from automat.ikony import ikona
from automat.ustawienia_klucze_odsiew import ADRESY, DO_POTWIERDZENIA, OBSZAR_ROLI
from automat.ustawienia_klucze_szukanie import PORTALE

ODSIEW_SEKCJE = (
    ("wszystkie", "Wszystkie", "list-check"),
    ("wzorce", "Tryb pracy i bramki", "filter"),
    ("odsiew_skrypt", "Odsiew skryptem", "list-check"),
    ("adresy", ADRESY, "world"),
    ("odsiew", OBSZAR_ROLI, "list-check"),
    ("potwierdzenie", DO_POTWIERDZENIA, "list-check"),
    ("alarm_ai", "Alarm ofert AI", "sparkles"),
    ("progi", "Progi przeglądania", "adjustments"),
    ("kanal", "Zwiad kanału", "search"),
)


def _norm_sekcja_odsiewu(sekcja: str) -> str:
    s = (sekcja or "").strip()
    return s if s in {kod for kod, _, _ in ODSIEW_SEKCJE} else "wszystkie"


def _pasek_odsiewu(aktywna: str) -> str:
    chipy = []
    for kod, etykieta, ik in ODSIEW_SEKCJE:
        akt = aktywna == kod
        kl = "ust-filtr-zrodlo active" if akt else "ust-filtr-zrodlo"
        href = "ustawienia/odsiew" if kod == "wszystkie" else f"ustawienia/odsiew?sekcja={kod}"
        chipy.append(
            f'<a class="{kl}" href="{href}" data-ust-odsiew-sekcja="{kod}" '
            f'aria-pressed="{"true" if akt else "false"}">{ikona(ik, 15)}{escape(etykieta)}</a>'
        )
    return f'<div class="ust-filtr-zrodla" role="navigation" aria-label="Sekcje wzorców odsiewu">{"".join(chipy)}</div>'


def _blok_odsiewu(kod: str, zawartosc: str, aktywna: str) -> str:
    if not zawartosc:
        return ""
    ukryj = "" if aktywna in ("wszystkie", kod) else " hidden"
    return f'<div class="ust-filtr-panel" data-ust-odsiew-grupa="{kod}"{ukryj}>{zawartosc}</div>'


def widok_odsiew(
    klucze, dane: dict, wprowadzone, bledy: dict, info: dict, sekcja: str = "wszystkie", sekcja_id: str = "ust-filtry-sekcja"
) -> str:
    """Widok „Wzorce odsiewu” (`/ustawienia/odsiew`): pigułki sekcji tej zakładki + karty list i progów."""
    dane_o = dane.get("O") or {}
    kl = [k for k in klucze if k.plik in dane]
    adr = [k for k in kl if k.sekcja == ADRESY]
    potw = [k for k in kl if k.sekcja == DO_POTWIERDZENIA]
    skr = [k for k in kl if k.sciezka[0] == "odsiew_skrypt" or k.sciezka[:2] == ("triaz", "jezyk")]
    blad = next(iter(bledy), "")
    aktywna = (
        "adresy" if blad in {k.nazwa for k in adr}
        else "potwierdzenie" if blad in {k.nazwa for k in potw}
        else "odsiew_skrypt" if blad in {k.nazwa for k in skr}
        else _norm_sekcja_odsiewu(blad.split(".")[0].removesuffix("_portali"))
        if bledy
        else _norm_sekcja_odsiewu(sekcja)
    )

    zw = [k for k in kl if k.sekcja == "Zwiad kanału"]
    kl = [k for k in kl if k not in zw and k not in skr and k not in adr]
    wz_gl = [k for k in kl if k.nazwa.startswith("wzorce.") and not k.zwiniete]
    wz_dod = [k for k in kl if k.nazwa.startswith("wzorce.") and k.zwiniete]
    obszary = [k for k in kl if k.sekcja == OBSZAR_ROLI]
    ai_listy = [k for k in kl if k.nazwa.startswith("alarm_ai.") and k.typ == "lista"]
    ai_progi = [k for k in kl if k.nazwa.startswith("alarm_ai.") and k.typ != "lista"]
    pr_gl = [k for k in kl if k.nazwa.startswith("progi.") and not k.zwiniete]
    pr_dod = [k for k in kl if k.nazwa.startswith("progi.") and k.zwiniete]

    wz_czesci = []
    if wz_gl:
        karty = [ufw._karta_listy(k, k.etykieta, "filter", dane_o, wprowadzone, bledy.get(k.nazwa, "")) for k in wz_gl]
        wz_czesci.append(f'<div class="ust-grid-2">{"".join(karty)}</div>')
    if wz_dod:
        karty_d = [ufw._karta_listy(k, k.etykieta, "list-check", dane_o, wprowadzone, bledy.get(k.nazwa, "")) for k in wz_dod]
        wz_czesci.append(ufw._dodatkowe(karty_d, any(k.nazwa in bledy for k in wz_dod), "Dodatkowe wzorce trybu pracy i odsiewu"))
    karty_obszarow = [
        ufw._karta_listy(k, k.etykieta, "list-check", dane_o, wprowadzone, bledy.get(k.nazwa, ""))
        for k in obszary
    ]
    ai_czesci = []
    if ai_listy:
        karty_ai = [ufw._karta_listy(k, k.etykieta, "sparkles", dane_o, wprowadzone, bledy.get(k.nazwa, "")) for k in ai_listy]
        ai_czesci.append(f'<div class="ust-grid-2">{"".join(karty_ai)}</div>')
    if ai_progi:
        ai_czesci.append(ufw._karta_progow(ai_progi, "Progi alarmu AI", "sparkles", dane_o, wprowadzone, bledy))

    pr_czesci = []
    if pr_gl:
        pr_czesci.append(ufw._karta_progow(pr_gl, "Progi wstępnego przeglądania", "adjustments", dane_o, wprowadzone, bledy))
    if pr_dod:
        pr_czesci.append(
            ufw._dodatkowe(
                [ufw._karta_progow(pr_dod, "Dodatkowe progi przeglądania", "adjustments", dane_o, wprowadzone, bledy)],
                any(k.nazwa in bledy for k in pr_dod),
                "Dodatkowe progi przeglądania",
            )
        )

    def polityka(pola_polityki):
        pola = "".join(
            upod.przystosuj_pole(
                ctl.pole(k, us.obecna(k, dane_o), wprowadzone, bledy.get(k.nazwa, ""), info.get(k.nazwa)), k
            )
            for k in pola_polityki
        )
        return f'<div class="cv-card ust-card"><div class="ust-grid-kontakt form-grid-2">{pola}</div></div>' if pola else ""

    skr_czesci = []
    for grupa in dict.fromkeys(k.sekcja for k in skr):
        pola = [k for k in skr if k.sekcja == grupa]
        karty_s = [
            ufw._karta_listy(k, k.etykieta, "list-check", dane_o, wprowadzone, bledy.get(k.nazwa, ""))
            for k in pola if k.typ == "lista"
        ]
        progi_s = [k for k in pola if k.typ != "lista"]
        if progi_s:
            karty_s.append(polityka(progi_s))
        skr_czesci.append(ufw._dodatkowe(karty_s, any(k.nazwa in bledy for k in pola), grupa))

    adr_wspolne = [k for k in adr if k.sciezka[0] == "wzorce"]
    adr_czesci = []
    if adr_wspolne:
        karty_adr = [ufw._karta_listy(k, k.etykieta, "world", dane_o, wprowadzone, bledy.get(k.nazwa, "")) for k in adr_wspolne]
        adr_czesci.append(f'<div class="ust-grid-2">{"".join(karty_adr)}</div>')
    for prefiks, czesci, zrodlo in (("wzorce", wz_czesci, kl), ("alarm_ai", ai_czesci, kl), ("progi", pr_czesci, kl),
                                     ("wzorce", adr_czesci, adr), ("odsiew_skrypt", skr_czesci, kl)):
        for p, nazwa in PORTALE:
            pola = [k for k in zrodlo if k.sciezka[:2] == (f"{prefiks}_portali", p)]
            if pola:
                czesci.append(ufw._dodatkowe(
                    [polityka(pola)], any(k.nazwa in bledy for k in pola), f"Ustawienia źródła: {nazwa}"
                ))

    bloki = (
        _blok_odsiewu("wzorce", "".join(wz_czesci), aktywna)
        + _blok_odsiewu("adresy", "".join(adr_czesci), aktywna)
        + _blok_odsiewu("odsiew", f'<div class="ust-grid-2">{"".join(karty_obszarow)}</div>' if karty_obszarow else "", aktywna)
        + _blok_odsiewu("potwierdzenie", polityka(potw), aktywna)
        + _blok_odsiewu("alarm_ai", "".join(ai_czesci), aktywna)
        + _blok_odsiewu("progi", "".join(pr_czesci), aktywna)
        + _blok_odsiewu("odsiew_skrypt", "".join(skr_czesci), aktywna)
        + _blok_odsiewu("kanal", polityka(zw), aktywna)
    )
    val_sek = "" if aktywna == "wszystkie" else aktywna
    return (
        f'<section class="ust-sec" id="{escape(sekcja_id, quote=True)}" data-ust-sekcja="ust-filtry-sekcja" data-ust-js="odsiew-sekcje">'
        f'<h2 class="ust-sec-h2">{ikona("filter", 20)}<span>Wzorce odsiewu</span></h2>'
        f'<input type="hidden" name="_sekcja" value="{ctl._a(val_sek)}" data-ust-sekcja-input>'
        f'{_pasek_odsiewu(aktywna)}{bloki}</section>'
    )
