"""Kontrolki wyboru dla ustawień w stylu Tabler 1.4.0: kafelki, przełączniki, grupy przycisków i chipy wielokrotne.

Bez `<select>` i bez JavaScriptu (wybory działają na czystym HTML+CSS `:has(input:checked)`). Wspólne pomocniki
(`_id`, `_a`, `_blad_html`, `teksty`) używane są też przez `ustawienia_kontrolki.py`.
"""

from __future__ import annotations

from html import escape

from automat import sekret
from automat.ikony import ikona
from automat.ustawienia_typy import Klucz, do_pola, tryb_na_kafle

TRYBY_OPIS = (
    ("zdalna", "Zdalnie", "home"),
    ("hybrydowa", "Hybrydowo", "arrows-left-right"),
    ("stacjonarna", "Stacjonarnie", "building"),
)
POZIOMY_OPIS = (
    (1, "Szukam i pokazuję", "Znajduję i oceniam oferty. CV piszę po Twoim kliknięciu."),
    (2, "Piszę CV sam", "Do pasujących ofert sam piszę CV i list. Wysyłasz Ty."),
    (3, "Wysyłam sam", "Piszę i wysyłam. Włączasz tylko na piśmie."),
)
PORTAL_KOLORY = ("#066fd1", "#2b7a3b", "#b35900", "#6b45c7", "#0e7c86", "#b42318")


def _id(nazwa: str) -> str:
    return "p-" + nazwa.replace(".", "-").replace("_", "-")


def _a(tekst) -> str:
    return escape(str(tekst), quote=True)


def _blad_html(blad: str, info: tuple | None = None) -> str:
    out = f'<p class="blad ust-blad" role="alert">{escape(blad)}</p>' if blad else ""
    if info:
        klasa = "ok-msg ust-ok" if info[0] == "ok" else "blad ust-blad"
        out += f'<p class="{klasa}" role="status">{escape(info[1])}</p>'
    return out


def czy_tak_nie_wybor(k: Klucz) -> bool:
    return k.typ == "wybor" and {str(o[0]) for o in k.opcje} == {"tak", "nie"}


def teksty(k: Klucz, wartosc, wprowadzone: dict | None) -> list:
    """Zawartość pola jako lista tekstów: z formularza (po błędzie) albo z wartości w pliku."""
    if wprowadzone is not None and k.nazwa in wprowadzone:
        return list(wprowadzone[k.nazwa])
    if k.nazwa == 'preferencje.tryb_pracy':
        return list(tryb_na_kafle(wartosc))
    if k.typ == "tak_nie":
        return ["1" if wartosc else "0"]
    if k.typ == "lista":
        return ["\n".join(str(x) for x in (wartosc or []))]
    if k.typ == "lista_godzin":
        return [", ".join(str(x) for x in (wartosc or []))]
    if k.typ == "para":
        a, b = (list(wartosc or []) + ["", ""])[:2]
        return [str(a), str(b)]
    if k.typ == "podzbior":
        return [str(x) for x in (wartosc or [])]
    if k.typ == "sekret":
        w = str(wartosc or "")
        return [
            w if sekret.ma_przedrostek(w) else ""
        ]  # surowego sekretu w pliku nie pokazujemy
    return [str(do_pola(k, wartosc))]


def tryb_pracy(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = ""
) -> str:
    """Trzy kafelki wielokrotnego wyboru (Zdalnie, Hybrydowo, W biurze) zapisujące się do `preferencje.tryb_pracy`."""
    t = teksty(k, wartosc, wprowadzone)
    n = _a(k.nazwa)
    obcy_val = ""
    if wprowadzone is not None and k.nazwa in wprowadzone:
        niepuste = [x.strip() for x in t if x.strip()]
        if niepuste and niepuste[-1] in ("tylko zdalny", "hybryda dopuszczalna", "dowolny"):
            zaznaczone = set(tryb_na_kafle(niepuste[-1]))
        else:
            zaznaczone = set(niepuste)
    else:
        zaznaczone = set(tryb_na_kafle(wartosc))
        if wartosc and not zaznaczone:
            obcy_val = str(wartosc)

    kafle = []
    for kod, nazwa, ik in TRYBY_OPIS:
        wl = kod in zaznaczone
        kafle.append(
            '<label class="ust-tile ust-tile-tryb">'
            f'<input class="ust-sr-input" type="checkbox" name="{n}" value="{kod}"{" checked" if wl else ""}>'
            f'<span class="ust-tile-ico">{ikona(ik, 32)}</span>'
            f'<span class="ust-tile-name">{escape(nazwa)}</span>'
            f'<span class="ust-tile-check" aria-hidden="true">{ikona("check", 14)}</span>'
            "</label>"
        )
    obcy = (
        f'<label class="ust-obcy"><input type="checkbox" name="{n}" value="{_a(obcy_val)}" checked> '
        f'<span>{escape(obcy_val)} (ustawione poza tym ekranem)</span></label>'
        if obcy_val
        else ""
    )
    return (
        f'<div class="ust-tryb-wrap" id="{_id(k.nazwa)}" data-pole="{n}">'
        f'<input type="hidden" name="{n}" value="">'
        f'<div class="ust-grid-3">{"".join(kafle)}</div>'
        f"{obcy}{_blad_html(blad)}</div>"
    )


def przelacznik_karta(
    k: Klucz,
    wartosc,
    wprowadzone: dict | None = None,
    blad: str = "",
    etykieta: str | None = None,
    opis: str | None = None,
) -> str:
    """Przełącznik dwustanowy (`tak_nie`) w karcie z ikoną stanu."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    n = _a(k.nazwa)
    tytul = etykieta if etykieta is not None else k.etykieta
    podpis = opis if opis is not None else k.opis
    wl = bool(t and t[-1] == "1")
    opis_html = f'<small class="ust-sw-desc text-secondary">{escape(podpis)}</small>' if podpis else ""
    return (
        f'<div class="ust-sw-wrap" data-pole="{n}"><label class="card ust-sw-card" for="{id_}">'
        '<span class="card-body ust-sw-body">'
        '<span class="ust-sw-ico" aria-hidden="true">'
        f'<span class="ust-sw-on">{ikona("check", 16)}</span>'
        f'<span class="ust-sw-off">{ikona("x", 16)}</span>'
        "</span>"
        f'<span class="ust-sw-txt"><span class="ust-sw-title">{escape(tytul)}</span>{opis_html}</span>'
        '<span class="form-check form-switch m-0 ust-sw-ctl">'
        f'<input type="hidden" name="{n}" value="0">'
        f'<input class="form-check-input ust-switch-input" type="checkbox" role="switch" id="{id_}" name="{n}" value="1"{" checked" if wl else ""} aria-label="{_a(tytul)}">'
        "</span></span></label>"
        f"{_blad_html(blad)}</div>"
    )


def _norm_tak_nie(wartosc: str) -> str:
    """Zamienia angielskie/logiczne odpowiedniki (Yes/No, True/False) na „tak”/„nie” dla pól wyboru."""
    low = wartosc.strip().lower()
    if low in ("tak", "yes", "true"):
        return "tak"
    if low in ("nie", "no", "false"):
        return "nie"
    return wartosc


def wybor_tak_nie_karta(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = "", etykieta: str | None = None, opis: str | None = None
) -> str:
    """Karta dla pól `wybor` tak/nie z trzecim stanem: grupa przycisków Tak / Nie / Nie wybrano i ikona stanu."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    aktualna, n = _norm_tak_nie(t[-1] if t else ""), _a(k.nazwa)
    tytul = etykieta if etykieta is not None else k.etykieta
    podpis = opis if opis is not None else k.opis
    opcje = list(k.opcje)
    if "" not in [str(o[0]) for o in opcje]:
        opcje.append(("", "Nie wybrano"))
    if aktualna and aktualna not in [str(o[0]) for o in opcje]:
        opcje.append((aktualna, f"{aktualna} (ustawione poza tym ekranem)"))
    przyciski = "".join(
        f'<label class="btn ust-tri-btn {"ust-tri-tak" if str(o) == "tak" else "ust-tri-nie" if str(o) == "nie" else "ust-tri-brak"}">'
        f'<input class="ust-sr-input" type="radio" name="{n}" value="{_a(o)}"{" checked" if str(o) == aktualna else ""}>'
        f"<span>{escape(nazwa)}</span></label>"
        for o, nazwa in opcje
    )
    opis_html = f'<small class="ust-sw-desc text-secondary">{escape(podpis)}</small>' if podpis else ""
    return (
        f'<div class="ust-sw-wrap" id="{id_}" data-pole="{n}"><div class="card ust-tri-card"><div class="card-body ust-tri-body">'
        '<div class="ust-tri-head"><span class="ust-sw-ico ust-tri-ico" aria-hidden="true">'
        f'<span class="ust-tri-ico-tak">{ikona("check", 16)}</span><span class="ust-tri-ico-nie">{ikona("x", 16)}</span>'
        '<span class="ust-tri-ico-brak">?</span></span>'
        f'<span class="ust-sw-txt"><span class="ust-sw-title">{escape(tytul)}</span>{opis_html}</span></div>'
        f'<div class="ust-tri-group" role="radiogroup" aria-label="{_a(tytul)}">{przyciski}</div>'
        f"</div></div>{_blad_html(blad)}</div>"
    )


def portal_karta(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = "", indeks: int = 0
) -> str:
    """Kafelek portalu z kolorowym kwadratem z pierwszą literą i przełącznikiem."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    n = _a(k.nazwa)
    wl = bool(t and t[-1] == "1")
    litera = (k.etykieta or "?").strip()[:1].upper() or "?"
    kolor = PORTAL_KOLORY[indeks % len(PORTAL_KOLORY)]
    return (
        f'<div class="ust-portal-wrap" data-pole="{n}"><label class="card ust-portal-card" for="{id_}" style="--portal-kolor:{kolor}">'
        '<span class="card-body ust-portal-body">'
        f'<span class="ust-portal-litera" aria-hidden="true">{escape(litera)}</span>'
        f'<span class="ust-portal-nazwa">{escape(k.etykieta)}</span>'
        '<span class="form-check form-switch m-0 ust-sw-ctl">'
        f'<input type="hidden" name="{n}" value="0">'
        f'<input class="form-check-input ust-switch-input" type="checkbox" role="switch" id="{id_}" name="{n}" value="1"{" checked" if wl else ""} aria-label="{_a(k.etykieta)}">'
        "</span></span></label>"
        f"{_blad_html(blad)}</div>"
    )


def poziom_kafle(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = ""
) -> str:
    """Trzy kafelki poziomu samodzielności (1, 2 i zablokowany poziom 3 na piśmie)."""
    t = teksty(k, wartosc, wprowadzone)
    aktualna = t[-1] if t else ""
    n = _a(k.nazwa)
    kafle = []
    for numer, nazwa, opis in POZIOMY_OPIS:
        snum = str(numer)
        if numer == 3 and aktualna != "3":
            kafle.append(
                '<div class="ust-tile ust-tile-poziom ust-tile-locked" aria-disabled="true">'
                f'<span class="ust-poziom-num">{numer}</span>'
                f'<span class="ust-poziom-name">{escape(nazwa)}</span>'
                f'<span class="ust-poziom-desc">{escape(opis)}</span>'
                '<span class="badge bg-secondary-lt ust-poziom-lock">Tylko na piśmie</span>'
                "</div>"
            )
            continue
        kafle.append(
            '<label class="ust-tile ust-tile-poziom">'
            f'<input class="ust-sr-input" type="radio" name="{n}" value="{snum}"{" checked" if aktualna == snum else ""}>'
            f'<span class="ust-poziom-num">{numer}</span>'
            f'<span class="ust-poziom-name">{escape(nazwa)}</span>'
            f'<span class="ust-poziom-desc">{escape(opis)}</span>'
            + ('<span class="badge bg-yellow-lt ust-poziom-lock">Ustawione poza tym ekranem</span>' if numer == 3 else "")
            + "</label>"
        )
    obcy = ""
    if aktualna and aktualna not in ("1", "2", "3"):
        obcy = (
            f'<label class="ust-obcy"><input type="radio" name="{n}" value="{_a(aktualna)}" checked> '
            f'<span>{escape(aktualna)} (ustawione poza tym ekranem)</span></label>'
        )
    return (
        f'<div class="ust-poziom-wrap" id="{_id(k.nazwa)}" data-pole="{n}">'
        f'<div class="ust-grid-3">{"".join(kafle)}</div>'
        f"{obcy}{przycisk_nie_wybrano(k, aktualna)}{_blad_html(blad)}</div>"
    )


def przycisk_nie_wybrano(k: Klucz, aktualna: str, domyslna: str = "") -> str:
    """Pusty wybór przywraca domyślną wartość pola."""
    domyslna = domyslna or next((nazwa for wartosc, nazwa in k.opcje if wartosc == k.domyslna), "")
    opis = f' title="{_a(f"Domyślnie: {domyslna}")}"' if domyslna else ""
    return (
        f'<label class="btn ust-radio-btn"{opis}>'
        f'<input class="ust-sr-input" type="radio" name="{_a(k.nazwa)}" value=""'
        f'{" checked" if not aktualna else ""}><span>Nie wybrano</span></label>'
    )


def grupa_przyciskow(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = "", *, bez_pustej: bool = False
) -> str:
    """Wybór jednej opcji jako grupa przycisków z ukrytymi polami radio (bez `<select>`)."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    aktualna = t[-1] if t else ""
    n = _a(k.nazwa)
    opcje = list(k.opcje)
    if aktualna and aktualna not in [str(o[0]) for o in opcje]:
        opcje.append((aktualna, f"{aktualna} (ustawione poza tym ekranem)"))
    przyciski = "".join(
        '<label class="btn ust-radio-btn">'
        f'<input class="ust-sr-input" type="radio" name="{n}" value="{_a(o)}"{" checked" if str(o) == aktualna else ""}>'
        f"<span>{escape(nazwa)}</span></label>"
        for o, nazwa in opcje
    )
    if not bez_pustej and not any(o == "" for o, _ in opcje):
        przyciski += przycisk_nie_wybrano(k, aktualna)
    opis = f'<small class="opis ust-opis text-secondary">{escape(k.opis)}</small>' if k.opis else ""
    return (
        f'<div class="pole ust-pole" id="{id_}" data-pole="{n}">'
        f'<span class="form-label ust-label">{escape(k.etykieta)}</span>'
        f'<div class="ust-btn-row" role="radiogroup" aria-label="{_a(k.etykieta)}">{przyciski}</div>'
        f"{opis}{_blad_html(blad)}</div>"
    )
