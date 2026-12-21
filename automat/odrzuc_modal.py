"""Przycisk „Odrzuć ofertę” (ikona `x`) i okno wyboru powodu odrzucenia (modal Tablera).

Wspólny element dla ekranu Dziś (`dzis_szczegoly.py`) i ekranu oferty (`oferta_akcje.py`):
- jeden przycisk otwierający modal (`data-modal-otworz`),
- powody z `powody_odrzutu` (albo `POWODY_ODRZUTU`) jako klikalne kafelki natychmiast wysyłające POST `/klik`,
- kafelek „Inny powód” niczego nie wysyła: otwiera pole „Własny powód” (osobny formularz z przyciskiem „Odrzuć”,
  Enter w polu wysyła własny powód); gdy listy powodów nie kończy „Inny powód”, pole jest widoczne od razu,
- przycisk „Anuluj” zamykający okno.
"""

from __future__ import annotations

from html import escape

from automat import stan as st
from automat.ikony import ikona
from automat.magazyn import ZRODLO_STRONA
from automat.strona import POWODY_ODRZUTU
from automat.strona_slowa import etykieta_powodu

MAKS_DLUGOSC_POWODU = 200
POWOD_INNY = "inny powód"  # kafelek tej wartości otwiera pole własnego powodu zamiast odrzucać


def wybierz_powod(pola: dict, dozwolone: list | None) -> tuple[str | None, str]:
    """Waliduje powód odrzucenia z listy albo własny; zwraca `(powód, '')` albo `(None, komunikat)`."""
    lista = dozwolone or POWODY_ODRZUTU
    powod = pola.get("powod", "")
    inny = " ".join(pola.get("inny_powod", "").split())
    if powod and not (powod == POWOD_INNY and inny):
        return (powod, "") if powod in lista else (None, "powód spoza listy")
    if not inny:
        return None, "wybierz powód albo wpisz własny"
    if len(inny) > MAKS_DLUGOSC_POWODU:
        return None, f"powód jest za długi (maksymalnie {MAKS_DLUGOSC_POWODU} znaków)"
    return inny, ""


def id_modala(o: dict) -> str:
    """Stabilny identyfikator okna modala dla konkretnej oferty."""
    return f"cv-modal-odrzuc-{int(o['tab'])}-{int(o['id'])}"


def _ukryte_pola(o: dict, zn: str) -> str:
    return "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(val), quote=True)}">'
        for n, val in (
            ("akcja", "odrzuc"),
            ("tab", o["tab"]),
            ("wiersz", o["id"]),
            ("znacznik", zn),
        )
    )


def przycisk(
    modal_id: str,
    aktywna: bool,
    klasa: str = "btn btn-ghost-danger",
    rozmiar_ikony: int = 18,
    etykieta: str = "Odrzuć ofertę",
    *,
    z_ikona: bool = True,
) -> str:
    """Jeden przycisk „Odrzuć ofertę” (albo krótsze `etykieta`) z ikoną `x`, otwierający modal wyboru powodu."""
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    ik = ikona("x", rozmiar_ikony) if z_ikona else ""
    return (
        f'<button type="button" class="{escape(klasa, quote=True)}" '
        f'data-modal-otworz="{escape(modal_id, quote=True)}" '
        f'aria-haspopup="dialog" aria-controls="{escape(modal_id, quote=True)}"{wyl}>'
        f"{ik}{escape(etykieta)}</button>"
    )


def modal(
    o: dict,
    zn: str,
    aktywna: bool,
    powody: list | None,
    modal_id: str = "",
) -> str:
    """Modal Tablera z kafelkami powodów, polem „Inny powód” oraz przyciskami „Odrzuć” i „Anuluj”."""
    mid = modal_id or id_modala(o)
    lista = powody or POWODY_ODRZUTU
    ukryte = _ukryte_pola(o, zn)
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    wyl_pole = "" if aktywna else " disabled"

    tytul = str(o.get("tytul") or "").strip()
    firma = str(o.get("firma") or "").strip()
    podpis_txt = " · ".join(c for c in (tytul, firma) if c)
    podpis_html = f'<p class="cv-odrzuc-oferta">{escape(podpis_txt)}</p>' if podpis_txt else ""

    def kafelek(p) -> str:
        wartosc = escape(str(p), quote=True)
        napis = escape(etykieta_powodu(str(p)))
        if str(p) == POWOD_INNY:  # tylko otwiera pole własnego powodu, formularza nie wysyła
            return (
                f'<button type="button" name="powod" value="{wartosc}" data-odrzuc-inny '
                f'class="btn cv-odrzuc-kafelek cv-odrzuc-kafelek-inny"{wyl}>{napis}</button>'
            )
        return (
            f'<button type="submit" name="powod" value="{wartosc}" '
            f'class="btn cv-odrzuc-kafelek"{wyl}>{napis}</button>'
        )

    kafelki = "".join(kafelek(p) for p in lista)
    pole_ukryte = " hidden" if POWOD_INNY in [str(p) for p in lista] else ""
    mid_esc = escape(mid, quote=True)
    return (
        f'<div class="modal cv-modal" id="{mid_esc}" tabindex="-1" role="dialog" '
        f'aria-modal="true" aria-labelledby="{mid_esc}-tytul" data-cv-modal="odrzuc" hidden>'
        '<div class="modal-dialog modal-dialog-centered" role="document">'
        '<div class="modal-content">'
        '<div class="modal-header">'
        f'<h3 class="modal-title" id="{mid_esc}-tytul">Powód odrzucenia</h3>'
        '<button type="button" class="btn-close" data-modal-zamknij aria-label="Zamknij"></button>'
        "</div>"
        '<div class="modal-body cv-odrzuc-body">'
        f"{podpis_html}"
        '<p class="text-secondary cv-odrzuc-opis">Wybierz powód — kliknięcie kafelka od razu odrzuci ofertę. '
        'Własny powód wpiszesz po wybraniu „Inny powód”.</p>'
        f'<form method="post" action="klik" class="cv-odrzuc-kafelki-form">{ukryte}'
        f'<div class="cv-odrzuc-kafelki">{kafelki}</div></form>'
        '<div class="cv-odrzuc-blad" data-modal-blad></div>'
        "</div>"
        f'<form method="post" action="klik" class="cv-odrzuc-inny-form">{ukryte}'
        f'<div class="cv-odrzuc-inny-wrap" data-odrzuc-inny-pole{pole_ukryte}>'
        f'<label class="form-label" for="{mid_esc}-inny">Własny powód</label>'
        f'<input type="text" id="{mid_esc}-inny" name="inny_powod" class="form-control" '
        f'maxlength="{MAKS_DLUGOSC_POWODU}" placeholder="Wpisz własny powód…"{wyl_pole}>'
        "</div>"
        '<div class="modal-footer">'
        '<button type="button" class="btn me-auto" data-modal-zamknij>Anuluj</button>'
        f'<button type="submit" class="btn btn-danger" data-odrzuc-inny-wyslij{pole_ukryte}{wyl}>{ikona("x", 18)}Odrzuć</button>'
        "</div></form>"
        "</div></div></div>"
    )


def baner_cofnij(
    tab: int,
    wiersz: int,
    zn: str,
    aktywna: bool,
    opis_odrzucenia: str = "",
    *,
    tytul: str = "",
    baner_id: str = "",
) -> str:
    """Baner potwierdzenia odrzucenia z przyciskiem „Cofnij” (`akcja=cofnij_odrzucenie`)."""
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(val), quote=True)}">'
        for n, val in (("akcja", "cofnij_odrzucenie"), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    )
    nag = f"Oferta „{tytul}” została odrzucona." if tytul else "Oferta została odrzucona."
    szcz = f" {opis_odrzucenia}" if opis_odrzucenia and opis_odrzucenia != "Odrzucona." else ""
    id_attr = f' id="{escape(baner_id, quote=True)}"' if baner_id else ""
    return (
        f'<div class="alert alert-secondary cv-odrzuc-baner"{id_attr} role="status">'
        f'<div class="cv-odrzuc-baner-txt">{ikona("info-circle", 18)}'
        f'<span><strong>{escape(nag)}</strong>{escape(szcz)}</span></div>'
        f'<form method="post" action="klik" class="cv-odrzuc-cofnij-form">{ukryte}'
        f'<button type="submit" class="btn btn-sm"{wyl}>{ikona("refresh", 16)}Cofnij</button></form></div>'
    )


def baner_odrzucenia_oferty(w, a: dict | None, opis: str, tab: int, wiersz: int) -> str:
    """Baner potwierdzenia odrzucenia z przyciskiem „Cofnij” dla ofert odrzuconych ze strony."""
    if not a or a.get("stan") != st.ODRZUCONA:
        return ""
    wpis = w.s.ostatnie_przejscie(tab, wiersz, st.ODRZUCONA)
    if not wpis or wpis.get("zrodlo") != ZRODLO_STRONA:
        return ""
    return baner_cofnij(
        tab, wiersz, w.zn, w.aktywna, opis, baner_id="cv-odrzuc-baner"
    )
