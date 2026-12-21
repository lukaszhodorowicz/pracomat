"""Pole liczbowe ustawień z przyciskami zmniejszania i zwiększania wartości."""

from html import escape

from automat import rama
from automat.ustawienia_kontrolki_wybor import _a, _blad_html, _id, teksty
from automat.ustawienia_typy import Klucz


def stepper_liczba(
    k: Klucz,
    wartosc,
    wprowadzone: dict | None = None,
    blad: str = "",
    karta: bool = False,
    etykieta: str | None = None,
    *,
    jednostka: str = "",
    podpowiedz: str = "",
) -> str:
    """Pole liczbowe z przyciskami − i + (oraz możliwością wpisania liczby)."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    val_str = t[-1] if t else ""
    n = _a(k.nazwa)
    tytul = etykieta if etykieta is not None else k.etykieta
    gr = (f' min="{_a(int(k.min))}"' if k.min is not None else "") + (
        f' max="{_a(int(k.max))}"' if k.max is not None else ""
    )
    opis = f'<small class="opis ust-opis text-secondary">{escape(k.opis)}</small>' if k.opis else ""
    pole = (
        f'<input type="number" step="1"{gr} class="ust-step-val" id="{id_}" name="{n}"'
        f' value="{_a(val_str)}" inputmode="numeric" aria-label="{_a(tytul)}">'
    )
    if jednostka:
        pole = f'<span class="stepper-value">{pole}<span class="stepper-unit">{escape(jednostka)}</span></span>'
    kontrolka = (
        f'<div class="ust-stepper" data-ust-js="stepper" role="group" aria-label="{_a(tytul)}">'
        '<button type="button" class="btn btn-icon ust-step-btn" data-ust-krok="-1" aria-label="Mniej">−</button>'
        f"{pole}"
        '<button type="button" class="btn btn-icon ust-step-btn" data-ust-krok="1" aria-label="Więcej">+</button>'
        "</div>"
    )
    if jednostka:
        tip = rama.atrybuty_podpowiedzi(podpowiedz, kotwica=".control-label")
        return (
            f'<div class="control-row" data-pole="{n}"{tip}>'
            f'<label class="control-label" for="{id_}">{escape(tytul)}{rama.ikona_podpowiedzi()}</label>'
            f"{kontrolka}{_blad_html(blad)}</div>"
        )
    if karta:
        return (
            f'<div class="card ust-card" data-pole="{n}"><div class="card-body ust-step-card">'
            f'<div class="ust-step-card-txt"><label class="ust-step-card-title" for="{id_}">{escape(tytul)}</label>{opis}</div>'
            f"{kontrolka}</div>{_blad_html(blad)}</div>"
        )
    return (
        f'<div class="pole ust-pole" data-pole="{n}">'
        f'<label class="form-label ust-label" for="{id_}">{escape(tytul)}</label>'
        f"{kontrolka}{opis}{_blad_html(blad)}</div>"
    )
