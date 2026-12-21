"""Kontrolki formularzy ustawień w stylu Tabler 1.4.0 + Tabler Icons 3.34.0.

Chipy z × i „+ Dodaj”, suwak stawki, przyciski −/+, pola tekstowe, grupy LinkedIna oraz dyspozytor `pole`.
Kontrolki wyboru (kafelki, przełączniki, grupy przycisków) leżą w `ustawienia_kontrolki_wybor.py` i są tu udostępnione.
"""

from __future__ import annotations

from html import escape

from automat import ustawienia_schemat as us
from automat.ustawienia_klucze_modele import czy_model
from automat.ikony import ikona
from automat.ustawienia_kontrolki_dod import dostawca_kafle, harmonogram_karta, lista_modeli, podpowiedzi_html, podzbior_kafle, rytm_przyciski  # noqa: F401
from automat.ustawienia_kontrolki_wybor import (  # noqa: F401 — publiczny interfejs kontrolek
    _a, _blad_html, _id, czy_tak_nie_wybor, grupa_przyciskow,
    portal_karta, poziom_kafle, przelacznik_karta, przycisk_nie_wybrano, teksty, tryb_pracy, wybor_tak_nie_karta,
)
from automat.ustawienia_stepper import stepper_liczba
from automat.ustawienia_typy import Klucz


def _chipy_html(
    nazwa: str,
    id_: str,
    tekst: str,
    etykieta: str,
    opis: str = "",
    blad: str = "",
    podpowiedzi: tuple[str, ...] = (),
) -> str:
    """Wspólny mechanizm chipów z przyciskiem × i „+ Dodaj”, spięty z `<textarea>` o nazwie pola."""
    n = _a(nazwa)
    elementy = [linia.strip() for linia in tekst.splitlines() if linia.strip()]
    chipy = "".join(
        '<span class="ust-chip" data-ust-chip>'
        f'<span class="ust-chip-txt" data-ust-chip-txt>{escape(el)}</span>'
        f'<button type="button" class="ust-chip-del" data-ust-usun aria-label="Usuń {_a(el)}">{ikona("x", 14)}</button>'
        "</span>"
        for el in elementy
    )
    dodaj = (
        '<span class="ust-chip-add-wrap" data-ust-dodaj-wrap>'
        f'<input type="text" class="ust-chip-input" data-ust-nowy placeholder="Wpisz i Enter…" aria-label="Dodaj pozycję: {_a(etykieta)}" hidden>'
        f'<button type="button" class="ust-chip-add" data-ust-dodaj>{ikona("plus", 14)}Dodaj</button>'
        "</span>"
    )
    wiersze = max(3, min(10, tekst.count("\n") + 2))
    opis_html = f'<small class="opis ust-opis text-secondary">{escape(opis)}</small>' if opis else ""
    podp = podpowiedzi_html(podpowiedzi, set(elementy))
    return (
        '<div class="ust-chips-wrap" data-ust-js="chipy">'
        f'<div class="ust-chips" data-ust-lista>{chipy}{dodaj}</div>{podp}'
        f'<textarea class="form-control ust-chips-src" id="{id_}" name="{n}" rows="{wiersze}">{escape(tekst)}</textarea>'
        f"{opis_html}{_blad_html(blad)}</div>"
    )


def chipy_lista(
    k: Klucz,
    wartosc,
    wprowadzone: dict | None = None,
    blad: str = "",
    karta: bool = False,
    ikona_naglowka: str = "",
    tytul: str | None = None,
    podpowiedzi: tuple[str, ...] = (),
) -> str:
    """Pole listy pozycji jako chipy z × i „+ Dodaj” (opcjonalnie jako osobna karta z nagłówkiem)."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    tekst = t[-1] if t else ""
    nazwa_etyk = tytul if tytul is not None else k.etykieta
    wnetrze = _chipy_html(k.nazwa, id_, tekst, nazwa_etyk, k.opis, blad, podpowiedzi)
    if karta:
        ik = ikona(ikona_naglowka, 20) if ikona_naglowka else ""
        return (
            f'<section class="card ust-card" data-pole="{_a(k.nazwa)}"><div class="card-body ust-card-stack">'
            f'<h2 class="ust-sec-h2">{ik}{escape(nazwa_etyk)}</h2>'
            f"{wnetrze}</div></section>"
        )
    return (
        f'<div class="pole ust-pole" data-pole="{_a(k.nazwa)}">'
        f'<label class="form-label ust-label" for="{id_}">{escape(nazwa_etyk)}</label>'
        f"{wnetrze}</div>"
    )


def _stawka_tekst(val_str: str) -> str:
    try:
        v = int(val_str.strip())
    except ValueError:
        return val_str or "bez progu"
    if v <= 0:
        return "bez progu"
    if v % 1000 == 0:
        return f"{v // 1000} tys. zł"
    return f"{v:,}".replace(",", " ") + " zł"


def stawka_suwak(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = ""
) -> str:
    """Karta „Najniższa stawka” z suwakiem 0–30 tys. zł i żywym podglądem wartości."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    val_str = t[-1] if t else "0"
    n = _a(k.nazwa)
    try:
        v = int(val_str.strip())
        poprawna = v >= 0
    except ValueError:
        v, poprawna = 0, False
    maks = max(30000, ((v + 999) // 1000) * 1000) if poprawna else 30000
    krok = 1000 if (poprawna and v % 1000 == 0) else 1
    suwak_name = f' name="{n}"' if poprawna else ""
    maks_tekst = f"{maks // 1000} tys. zł / mies."
    opis_html = f'<small class="opis ust-opis text-secondary">{escape(k.opis)}</small>' if k.opis else ""
    return (
        f'<section class="card ust-card" data-ust-js="suwak" data-pole="{n}">'
        '<div class="card-body ust-card-stack">'
        '<div class="ust-stawka-head">'
        f'<h2 class="ust-sec-h2">{ikona("cash", 20)}Najniższa stawka</h2>'
        f'<span class="ust-stawka-val" data-ust-stawka-out>{escape(_stawka_tekst(val_str))}</span>'
        "</div>"
        f'<input type="hidden" id="{id_}" name="{n}" value="{_a(val_str)}" data-ust-stawka-val>'
        f'<input type="range" class="form-range" min="0" max="{maks}" step="{krok}" value="{max(0, v)}"{suwak_name} data-ust-suwak aria-label="Najniższa stawka miesięcznie">'
        f'<div class="ust-stawka-skala text-secondary"><span>bez progu</span><span>{escape(maks_tekst)}</span></div>'
        f"{opis_html}{_blad_html(blad)}</div></section>"
    )


def _tekst(k: Klucz, t: list, id_: str) -> str:
    lista = f' list="dl-{id_}"' if k.opcje else ""
    podpowiedzi = (
        f'<datalist id="dl-{id_}">'
        + "".join(f'<option value="{_a(o)}">' for o, _ in k.opcje)
        + "</datalist>"
        if k.opcje
        else ""
    )
    return (
        f'<input type="text" class="form-control" id="{id_}" name="{_a(k.nazwa)}" '
        f'value="{_a(t[-1] if t else "")}" maxlength="{k.max_dl}"{lista}>{podpowiedzi}'
    )


def _liczba_prosta(k: Klucz, t: list, id_: str, nazwa: str | None = None) -> str:
    gr = (f' min="{_a(int(k.min))}"' if k.min is not None else "") + (
        f' max="{_a(int(k.max))}"' if k.max is not None else ""
    )
    return (
        f'<input type="number" step="1"{gr} class="form-control" id="{id_}" '
        f'name="{_a(nazwa or k.nazwa)}" value="{_a(t[-1] if t else "")}" inputmode="numeric">'
    )


def _kontrolka(k: Klucz, t: list, id_: str) -> str:
    n = _a(k.nazwa)
    if k.typ == "ulamek":
        return f'<input type="text" class="form-control" inputmode="decimal" id="{id_}" name="{n}" value="{_a(t[-1] if t else "")}">'
    if k.typ == "godzina":
        return (
            f'<input type="text" class="form-control" id="{id_}" name="{n}" '
            f'value="{_a(t[-1] if t else "")}" pattern="([01][0-9]|2[0-3]):[0-5][0-9]" maxlength="5" placeholder="GG:MM">'
        )
    if k.typ == "lista_godzin":
        return (
            f'<input type="text" class="form-control" id="{id_}" name="{n}" '
            f'value="{_a(t[-1] if t else "")}" placeholder="np. 12:00 albo 08:00, 18:00">'
        )
    if k.typ == "dluga":
        return f'<textarea class="form-control" id="{id_}" name="{n}" rows="4">{escape(t[-1] if t else "")}</textarea>'
    if k.typ == "para":
        return (
            '<div class="para">'
            f'<div class="ust-para-item"><span class="text-secondary ust-para-sub">Górny</span>{_liczba_prosta(k, [t[0]], id_)}</div>'
            f'<div class="ust-para-item"><span class="text-secondary ust-para-sub">Dolny</span>{_liczba_prosta(k, [t[1] if len(t) > 1 else ""], id_ + "-b")}</div>'
            "</div>"
        )
    if k.typ == "sekret":
        return (
            f'<div class="sekret"><input type="text" class="form-control" id="{id_}" name="{n}" '
            f'value="{_a(t[-1] if t else "")}" maxlength="{k.max_dl}" autocomplete="off">'
            f'<button class="btn btn-no" type="submit" name="sprawdz" value="{n}">{ikona("refresh", 16)}Sprawdź</button></div>'
        )
    return _tekst(k, t, id_)


def pole(
    k: Klucz,
    wartosc,
    wprowadzone: dict | None = None,
    blad: str = "",
    info: tuple | None = None,
) -> str:
    """Jedno pole formularza dobrane według rodzaju pola."""
    if k.typ == "wybor" and czy_model(k.nazwa):
        return lista_modeli(k, wartosc, wprowadzone, blad)
    if k.nazwa == "preferencje.tryb_pracy":
        return tryb_pracy(k, wartosc, wprowadzone, blad)
    if k.nazwa == "poziom":
        return poziom_kafle(k, wartosc, wprowadzone, blad)
    if k.nazwa == "preferencje.prog_stawki":
        return stawka_suwak(k, wartosc, wprowadzone, blad)
    if k.typ == "tak_nie":
        return przelacznik_karta(k, wartosc, wprowadzone, blad)
    if czy_tak_nie_wybor(k):
        return wybor_tak_nie_karta(k, wartosc, wprowadzone, blad)
    if k.typ == "wybor":
        return grupa_przyciskow(k, wartosc, wprowadzone, blad)
    if k.typ == "podzbior":
        return podzbior_kafle(k, wartosc, wprowadzone, blad)
    if k.typ == "lista":
        return chipy_lista(k, wartosc, wprowadzone, blad)
    if k.typ in ("liczba", "godziny", "minuty"):
        return stepper_liczba(k, wartosc, wprowadzone, blad)

    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    opis = f'<small class="opis ust-opis text-secondary">{escape(k.opis)}</small>' if k.opis else ""
    return (
        f'<div class="pole ust-pole" data-pole="{_a(k.nazwa)}">'
        f'<label class="form-label ust-label" for="{id_}">{escape(k.etykieta)}</label>'
        f"{_kontrolka(k, t, id_)}{opis}{_blad_html(blad, info)}</div>"
    )


def grupy_linkedin(dane: dict, wprowadzone: dict | None, bledy: dict) -> str:
    """Pola grup stanowisk LinkedIna jako chipy z × i „+ Dodaj” oraz zwijana sekcja nowej grupy."""
    wiersze = []
    for g, frazy in us.grupy_z_pliku(dane):
        nazwa = f"{us.PREFIKS_GRUP}.{g}"
        tekst = (wprowadzone or {}).get(nazwa, ["\n".join(frazy)])[-1]
        wiersze.append(
            f'<div class="pole ust-pole ust-grupa" data-pole="{_a(nazwa)}">'
            f'<label class="form-label ust-label" for="{_id(nazwa)}">Grupa „{escape(g)}”</label>'
            + _chipy_html(
                nazwa, _id(nazwa), tekst, f"Grupa {g}", "Usuń wszystkie chipy, aby usunąć grupę."
            )
            + "</div>"
        )
    nowa = (wprowadzone or {}).get(us.NOWA_NAZWA, [""])[-1]
    frazy = (wprowadzone or {}).get(us.NOWE_FRAZY, [""])[-1]
    b1, b2 = bledy.get(us.NOWA_NAZWA, ""), bledy.get(us.NOWE_FRAZY, "")
    otwarta = " open" if (b1 or b2 or nowa or frazy) else ""
    wiersze.append(
        f'<details class="ust-nowa-grupa"{otwarta}>'
        f'<summary class="ust-nowa-grupa-sum">{ikona("plus", 16)}Dodaj nową grupę</summary>'
        '<div class="ust-nowa-grupa-body">'
        f'<div class="pole ust-pole" data-pole="{_a(us.NOWA_NAZWA)}">'
        '<label class="form-label ust-label" for="p-nowa-grupa">Nazwa nowej grupy</label>'
        f'<input type="text" class="form-control" id="p-nowa-grupa" name="{_a(us.NOWA_NAZWA)}" value="{_a(nowa)}" maxlength="30">'
        f"{_blad_html(b1)}</div>"
        f'<div class="pole ust-pole" data-pole="{_a(us.NOWE_FRAZY)}">'
        '<label class="form-label ust-label" for="p-nowe-frazy">Stanowiska nowej grupy</label>'
        + _chipy_html(us.NOWE_FRAZY, "p-nowe-frazy", frazy, "Stanowiska nowej grupy", "", b2)
        + "</div></div></details>"
    )
    return "".join(wiersze)
