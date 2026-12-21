"""Dodatkowe wspólne kontrolki formularzy ustawień i kreatora: kafelki modelu AI, grupa przycisków rytmu i podpowiedzi chipów.

Korzystają z tych samych źródeł prawdy co ekran ustawień (`DOSTAWCY_OPIS`, `strona_agent_ai.gotowosc`, `ustawienia_schemat`),
bez duplikowania logiki wykrywania ani walidacji.
"""

from __future__ import annotations

from html import escape

from automat import limit_pobierania
from automat import strona_agent_ai as sai
from automat import ustawienia_schemat as us
from automat.ikony import ikona
from automat.ustawienia_klucze_modele import DOSTAWCY_OPIS
from automat.ustawienia_kontrolki_wybor import _a, _blad_html, _id, przycisk_nie_wybrano, teksty
from automat.ustawienia_typy import Klucz

RYTM_OPCJE = (
    (30, "30 min"),
    (60, "godzinę"),
    (180, "3 godziny"),
    (1440, "dzień"),
)
RYTM_PRESETY = (
    (30, "minut", "30 min"),
    (1, "godzin", "godzinę"),
    (3, "godzin", "3 godziny"),
    (24, "godzin", "dzień"),
)


def _plakietka_dostawcy(wymaga: str, gotowy: bool) -> tuple[str, str]:
    if wymaga == "program":
        return ("Wykryty", "badge bg-green-lt") if gotowy else ("Nie wykryto", "badge bg-yellow-lt")
    if wymaga == "klucz":
        return ("Klucz zapisany", "badge bg-green-lt") if gotowy else ("Płatne za użycie", "badge bg-secondary-lt")
    if wymaga == "codex":
        return ("Gotowy", "badge bg-green-lt") if gotowy else ("Wymaga połączenia z kontem ChatGPT", "badge bg-secondary-lt")
    return ("Gotowy", "badge bg-green-lt") if gotowy else ("Nieustawiony", "badge bg-secondary-lt")


def dostawca_kafle(
    k: Klucz, dane_m: dict, wprowadzone: dict | None = None, blad: str = ""
) -> str:
    """Kafelki wyboru dostawcy modelu AI (`model.dostawca`) z plakietką wykrycia / stanu gotowości."""
    t = teksty(k, us.obecna(k, dane_m), wprowadzone)
    aktualna = t[-1] if t else "claude-cli"
    n = _a(k.nazwa)
    kafle = []
    dostepne = [d for d in DOSTAWCY_OPIS if d[0] in dict(k.opcje)]
    for dostawca, nazwa, opis, wymaga in dostepne:
        gotowy, _ = sai.gotowosc(wymaga, dane_m)
        plakietka, klasa_plakietki = _plakietka_dostawcy(wymaga, gotowy)
        kafle.append(
            f'<label class="ust-tile ust-tile-model" data-dostawca="{_a(dostawca)}">'
            f'<input class="ust-sr-input" type="radio" name="{n}" value="{_a(dostawca)}"{" checked" if aktualna == dostawca else ""}>'
            f'<span class="ust-tile-check" aria-hidden="true">{ikona("check", 14)}</span>'
            f'<span class="ust-model-name">{escape(nazwa)}</span>'
            f'<span class="ust-model-desc">{escape(opis)}</span>'
            f'<span class="{klasa_plakietki} ust-model-badge">{escape(plakietka)}</span>'
            "</label>"
        )
    obcy = ""
    if aktualna and aktualna not in dict(k.opcje):
        obcy = (
            f'<label class="ust-obcy"><input type="radio" name="{n}" value="{_a(aktualna)}" checked> '
            f'<span>{escape(aktualna)} (ustawione poza tym ekranem)</span></label>'
        )
    return (
        f'<div class="ust-model-wrap" id="{_id(k.nazwa)}">'
        f'<div class="ust-grid-model">{"".join(kafle)}</div>'
        f"{obcy}{_blad_html(blad)}</div>"
    )


def rytm_przyciski(
    k: Klucz,
    wartosc,
    wprowadzone: dict | None = None,
    blad: str = "",
    karta: bool = True,
) -> str:
    """Wybór częstotliwości szukania (`harmonogram.co_minut`) grupą przycisków radio; zachowuje niestandardową wartość z pliku."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    aktualna = (t[-1] if t else "60").strip() or "60"
    n = _a(k.nazwa)
    opcje = list(RYTM_OPCJE)
    if aktualna not in {str(o) for o, _ in opcje}:
        opcje.append((aktualna, f"{aktualna} min"))
    przyciski = "".join(
        '<label class="btn ust-radio-btn">'
        f'<input class="ust-sr-input" type="radio" name="{n}" value="{_a(o)}"{" checked" if str(o) == aktualna else ""}>'
        f"<span>{escape(nazwa)}</span></label>"
        for o, nazwa in opcje
    )
    opis = f'<small class="opis ust-opis text-secondary">{escape(k.opis)}</small>' if k.opis else ""
    grupa = f'<div class="ust-btn-row" role="radiogroup" aria-label="Jak często szukam">{przyciski}</div>'
    if karta:
        return (
            f'<div class="card ust-card" id="{id_}"><div class="card-body ust-rytm-card">'
            f'<div class="ust-rytm-head"><span class="ust-rytm-title">{ikona("clock", 18)}Szukam co</span>{grupa}</div>'
            f"{opis}{_blad_html(blad)}</div></div>"
        )
    return (
        f'<div class="pole ust-pole" id="{id_}">'
        f'<span class="form-label ust-label">{escape(k.etykieta)}</span>'
        f"{grupa}{opis}{_blad_html(blad)}</div>"
    )


def harmonogram_karta(
    klucze_mapa: dict[str, Klucz],
    dane_a: dict,
    wprowadzone: dict | None = None,
    bledy: dict | None = None,
    nastepne: str = "",
    start_limitu=None,
) -> str:
    """Karta wyboru harmonogramu: tryb „co X minut/godzin” albo „o wybranych godzinach” + „Następne szukanie”."""
    bledy = bledy or {}
    k_tryb = klucze_mapa["harmonogram.tryb"]
    k_co = klucze_mapa["harmonogram.co"]
    k_jedn = klucze_mapa["harmonogram.jednostka"]
    k_godz = klucze_mapa["harmonogram.godziny"]

    t_tryb = teksty(k_tryb, us.obecna(k_tryb, dane_a), wprowadzone)
    tryb = t_tryb[-1] if t_tryb else ""
    t_co = teksty(k_co, us.obecna(k_co, dane_a), wprowadzone)
    co_str = (t_co[-1] if t_co else "60").strip()
    t_jedn = teksty(k_jedn, us.obecna(k_jedn, dane_a), wprowadzone)
    wybor_jedn = t_jedn[-1] if t_jedn else ""
    jedn = wybor_jedn or "minut"
    t_godz = teksty(k_godz, us.obecna(k_godz, dane_a), wprowadzone)
    godz_str = (t_godz[-1] if t_godz else "12:00").strip()

    try:
        co_int = int(co_str)
        ef_min = co_int * 60 if jedn == "godzin" else co_int
    except ValueError:
        ef_min = -1

    tryb_btns = "".join(
        '<label class="btn ust-radio-btn">'
        f'<input class="ust-sr-input" type="radio" name="{_a(k_tryb.nazwa)}" value="{_a(o)}"{" checked" if str(o) == tryb else ""}>'
        f"<span>{escape(nazwa)}</span></label>"
        for o, nazwa in k_tryb.opcje
    )
    tryb_btns += przycisk_nie_wybrano(k_tryb, tryb)
    presety = "".join(
        f'<button type="button" class="btn{" btn-primary" if ef_min == (p_co * 60 if p_jedn == "godzin" else p_co) else ""}" '
        f'data-ust-rytm-co="{p_co}" data-ust-rytm-jedn="{p_jedn}" '
        f'aria-pressed="{"true" if ef_min == (p_co * 60 if p_jedn == "godzin" else p_co) else "false"}">{escape(etyk)}</button>'
        for p_co, p_jedn, etyk in RYTM_PRESETY
    )
    min_co, max_co = (1, 24) if jedn == "godzin" else (15, 1440)
    jedn_btns = "".join(
        '<label class="btn ust-radio-btn">'
        f'<input class="ust-sr-input" type="radio" name="{_a(k_jedn.nazwa)}" value="{_a(o)}"{" checked" if str(o) == wybor_jedn else ""}>'
        f"<span>{escape(nazwa)}</span></label>"
        for o, nazwa in k_jedn.opcje
    )

    jedn_btns += przycisk_nie_wybrano(k_jedn, wybor_jedn)

    sekcja_co = (
        '<div class="ust-harm-co">'
        '<div class="ust-rytm-body p-0"><span class="ust-model-bar-lbl">Szukam co</span>'
        f'<div class="ust-rytm-presets" role="group" aria-label="Szybki wybór odstępu">{presety}</div>'
        '<div class="ust-rytm-custom"><div class="ust-stepper" data-ust-js="stepper">'
        '<button type="button" class="btn btn-icon ust-step-btn" data-ust-krok="-1" aria-label="Mniej">−</button>'
        f'<input type="number" step="1" min="{min_co}" max="{max_co}" class="ust-step-val" '
        f'id="{_id(k_co.nazwa)}" name="{_a(k_co.nazwa)}" value="{_a(co_str)}" inputmode="numeric" aria-label="{_a(k_co.etykieta)}">'
        '<button type="button" class="btn btn-icon ust-step-btn" data-ust-krok="1" aria-label="Więcej">+</button>'
        "</div>"
        f'<div class="ust-btn-row ust-harm-jedn" data-pole="{_a(k_jedn.nazwa)}" role="radiogroup" aria-label="{_a(k_jedn.etykieta)}">{jedn_btns}</div>'
        "</div></div>"
        f'<small class="opis ust-opis text-secondary">{escape(k_co.opis)}</small>'
        f'{_blad_html(bledy.get(k_co.nazwa, ""))}{_blad_html(bledy.get(k_jedn.nazwa, ""))}'
        "</div>"
    )
    sekcja_godz = (
        f'<div class="ust-harm-godziny" data-pole="{_a(k_godz.nazwa)}">'
        f'<label class="form-label ust-label" for="{_id(k_godz.nazwa)}">{escape(k_godz.etykieta)}</label>'
        f'<input type="text" class="form-control" id="{_id(k_godz.nazwa)}" name="{_a(k_godz.nazwa)}" '
        f'value="{_a(godz_str)}" placeholder="np. 12:00 albo 08:00, 18:00">'
        f'<small class="opis ust-opis text-secondary">{escape(k_godz.opis)}</small>'
        f'{_blad_html(bledy.get(k_godz.nazwa, ""))}'
        "</div>"
    )
    nast_html = ""
    if nastepne:
        limit_tekst = limit_pobierania.zdanie_limitu(dane_a.get("harmonogram"), start_limitu)
        nast_html = (
            f'<p id="ust-nastepne-szukanie" class="ust-harm-nastepne m-0">Następne szukanie: {escape(nastepne)}</p>'
            f'<p id="ust-limit-pobierania" class="ust-harm-limit m-0">{escape(limit_tekst)}</p>'
        )
    return (
        f'<div class="card ust-card ust-harm-karta" data-ust-js="rytm" data-pole="{_a(k_tryb.nazwa)}">'
        '<div class="card-body ust-card-stack">'
        '<div class="ust-harm-tryb">'
        f'<span class="ust-model-bar-lbl">{escape(k_tryb.etykieta)}</span>'
        f'<div class="ust-btn-row" role="radiogroup" aria-label="{_a(k_tryb.etykieta)}">{tryb_btns}</div>'
        "</div>"
        f'{_blad_html(bledy.get(k_tryb.nazwa, ""))}'
        f"{sekcja_co}{sekcja_godz}"
        f'<small class="opis ust-opis text-secondary">{escape(k_tryb.opis)}</small>'
        f"{nast_html}"
        "</div></div>"
    )


def podpowiedzi_html(podpowiedzi: tuple[str, ...], aktywne: set[str]) -> str:
    """Klikalne chipy podpowiedzi dla kontrolki `chipy_lista` (przełączane przez `panel.js`, bez `name`)."""
    if not podpowiedzi:
        return ""
    przyciski = "".join(
        f'<button type="button" class="ust-podpowiedz" data-ust-podpowiedz="{_a(p)}" '
        f'aria-pressed="{"true" if p in aktywne else "false"}">{escape(p)}</button>'
        for p in podpowiedzi
    )
    return f'<div class="ust-podpowiedzi" aria-label="Podpowiedzi">{przyciski}</div>'


def podzbior_kafle(
    k: Klucz, wartosc, wprowadzone: dict | None = None, blad: str = ""
) -> str:
    """Wybór wielu opcji jako kafelki/chipy z zaznaczeniem."""
    id_, t = _id(k.nazwa), teksty(k, wartosc, wprowadzone)
    n = _a(k.nazwa)
    wybrane = set(t)
    opcje = "".join(
        '<label class="ust-chip-check">'
        f'<input class="ust-sr-input" type="checkbox" name="{n}" value="{_a(o)}"{" checked" if str(o) in wybrane else ""}>'
        f'<span class="ust-chip-check-box" aria-hidden="true">{ikona("check", 14)}</span>'
        f"<span>{escape(nazwa)}</span></label>"
        for o, nazwa in k.opcje
    )
    opis = f'<small class="opis ust-opis text-secondary">{escape(k.opis)}</small>' if k.opis else ""
    return (
        f'<div class="pole ust-pole" id="{id_}" data-pole="{n}">'
        f'<span class="form-label ust-label">{escape(k.etykieta)}</span>'
        f'<input type="hidden" name="{n}" value="">'
        f'<div class="ust-chips">{opcje}</div>'
        f"{opis}{_blad_html(blad)}</div>"
    )


def lista_modeli(k: Klucz, wartosc, wprowadzone, blad: str) -> str:
    id_ = _id(k.nazwa)
    t = teksty(k, wartosc, wprowadzone)
    wybrany = t[-1] if t else ""
    opcje = "".join(
        f'<option value="{_a(w)}"{" selected" if w == wybrany else ""}>{escape(n)}</option>'
        for w, n in k.opcje
    )
    return (
        f'<div class="pole ust-pole" data-pole="{_a(k.nazwa)}">'
        f'<label class="form-label ust-label" for="{id_}">{escape(k.etykieta)}</label>'
        f'<select class="form-select" id="{id_}" name="{_a(k.nazwa)}">{opcje}</select>'
        f'{_blad_html(blad)}</div>'
    )
