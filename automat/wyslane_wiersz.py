"""Wiersze i nagłówek 5-kolumnowej tabeli ekranu Wysłane: dane wysyłki, potwierdzenie, plakietka etapu z menu i akcje.

Wydzielony z `wyslane_ekran.py`, żeby każdy moduł panelu pozostał zwięzły (do 300 linii).
Wszystkie opisy opcji trafiają wyłącznie do `data-tooltip`, bez podpisów na ekranie.
"""

from __future__ import annotations

from datetime import date
from html import escape
from urllib.parse import quote

from automat import oferty_sort as osort
from automat import powrot, rama, stan as st
from automat import stan_odpowiedzi as so
from automat import stan_oferty_opis as opis_stanu
from automat.ikony import ikona
from automat.strona_oferta import pliki_teczki
from automat.strona_cykl import MIESIACE_SKROT, skrot_czasu
from automat.strona_szablon import kolor_logo
from automat.strona_widok import Widok
from automat.wyslane_potwierdzenie import modal_potwierdzenia

FILTRY_WYSLANYCH = {
    "wszystkie": ("Wszystkie", ""),
    **{kl: (et, kol) for kl, et, _, kol, _ in so.STANY},
}
KLASA_ETAPU = {
    "wszystkie": "all",
    "czeka": "waiting",
    "rozmowa": "interview",
    "odmowa": "rejected",
    "zamkniete": "closed",
}
SORT_DOMYSLNY = "data"
KOLUMNY_SORTU = osort.kolumny(
    osort.Kolumna("stanowisko", "Stanowisko", True, "Stanowiska od A do Z.", "Stanowiska od Z do A."),
    osort.Kolumna("firma", "firma", True, "Firmy od A do Z.", "Firmy od Z do A."),
    osort.Kolumna("data", "Wysłane", False, "Najdawniej wysłane na górze.", "Ostatnio wysłane na górze."),
    osort.Kolumna(
        "stan",
        "Etap rekrutacji",
        True,
        "Etapy w kolejności: czekam, rozmowa, odmowa, zamknięte.",
        "Etapy w kolejności: zamknięte, odmowa, rozmowa, czekam.",
    ),
)


def potwierdzenie_info(a: dict, z: dict, zdarzenie: str) -> tuple[bool, str, str]:
    """Zwraca `(czy_potwierdzone, etykieta_kolumny, tresc_tooltipu)` z prawdziwych danych zadania wysyłki."""
    z_poczty = str(z.get("potwierdzenie") or "").strip()
    z_strony = str(((z.get("dowod") or {}).get("potwierdzenie") or {}).get("cytat") or "").strip()
    if z_poczty:
        return True, "Potwierdzone (poczta)", f"Firma potwierdziła odbiór. Poczta: {z_poczty}"
    if z_strony.startswith("SMTP przyjął wiadomość "):
        return True, "Potwierdzone (SMTP)", f"Serwer poczty przyjął wiadomość. {z_strony}"
    if z_strony:
        return True, "Potwierdzone (strona)", f"Firma potwierdziła odbiór. {z_strony}"
    if a["stan"] == st.WYSLANA_NIEPOTW:
        return False, "Brak potwierdzenia", zdarzenie or "Wysłane, ale nie mam potwierdzenia. Sprawdź swoją skrzynkę."
    return False, "Brak potwierdzenia", "Brak zapisanego potwierdzenia z poczty ani ekranu podziękowania."


def metoda_wysylki(z: dict) -> tuple[str, str, str]:
    """Zwraca `(ikona, etykieta, tooltip)` sposobu wysyłki albo `("", "", "")`, gdy brak zadania wysyłki."""
    if not z:
        return "", "", ""
    system = str(z.get("system") or "").strip()
    tryb = str(z.get("tryb") or "").strip()
    if system == "mail":
        return "mail", "E-mail", "Wysłane e-mailem ze skrzynki z załączonym plikiem CV."
    if tryb == "reczna":
        opis = f"Wysłane ręcznie w oknie przeglądarki ({system})." if system else "Wysłane ręcznie w oknie przeglądarki."
        return "user", "Ręcznie", opis
    if tryb == "wyslij":
        opis = f"Wysłane przez Automat cv-match ({system})." if system else "Wysłane przez Automat cv-match."
        return "bolt", "Automat", opis
    return "", "", ""


def _sort_odnosnik(klucz: str, aktywna: str, rosnaco: bool, adres_fn, extra_tip: str = "") -> str:
    kol = KOLUMNY_SORTU[klucz]
    nowy = osort.po_kliku(kol.klucz, aktywna, rosnaco, KOLUMNY_SORTU)
    cel = osort.podpis(kol.klucz, nowy, KOLUMNY_SORTU).rstrip(".")
    jest_akt = kol.klucz == aktywna
    strzalka = f' <span class="cv-sort-strzalka" aria-hidden="true">{osort.STRZALKI[rosnaco]}</span>' if jest_akt else ""
    tip_tekst = f"Ułóż listę: {cel[:1].lower() + cel[1:]}." + (f" {extra_tip}" if extra_tip else "")
    klasa = "cv-sort is-active" if jest_akt else "cv-sort"
    return (
        f'<a class="{klasa}" href="{escape(adres_fn(kol.klucz, nowy), quote=True)}" '
        f'data-sort="{kol.klucz}"{rama.atrybuty_podpowiedzi(tip_tekst, "bottom")}>'
        f"{escape(kol.napis)}{strzalka}</a>"
    )


def naglowki_tabeli(sort: str, rosnaco: bool, adres_bazowy: str) -> str:
    """Nagłówek 5-kolumnowej tabeli z sortowaniem po kolumnach i opisami w `data-tooltip`."""

    def adres(kolumna: str, w_gore: bool) -> str:
        return osort.z_parametrami(adres_bazowy, kolumna, w_gore)

    k1 = (
        f'<th{osort.aria(("stanowisko", "firma"), sort, rosnaco)}>'
        + '<span class="th-tip">'
        + _sort_odnosnik("stanowisko", sort, rosnaco, adres)
        + " I "
        + _sort_odnosnik("firma", sort, rosnaco, adres)
        + "</span></th>"
    )
    k2 = f'<th{osort.aria(("data",), sort, rosnaco)}>{_sort_odnosnik("data", sort, rosnaco, adres)}</th>'
    k3 = (
        '<th><span class="th-tip" tabindex="0"'
        f'{rama.atrybuty_podpowiedzi("Źródło potwierdzenia odbioru: poczta, ekran podziękowania lub serwer SMTP. Najedź na status, aby zobaczyć szczegóły.", "bottom")}>'
        "Potwierdzenie</span></th>"
    )
    k4 = (
        f'<th{osort.aria(("stan",), sort, rosnaco)}>'
        + '<span class="th-tip">'
        + _sort_odnosnik("stan", sort, rosnaco, adres, "Kliknij plakietkę etapu w wierszu, aby zaktualizować status.")
        + "</span></th>"
    )
    k5 = (
        '<th><span class="th-tip" tabindex="0"'
        f'{rama.atrybuty_podpowiedzi("Szybki podgląd potwierdzenia wysyłki, wysłanego pliku CV i pełnej teczki oferty.", "bottom")}>'
        "Akcje</span></th>"
    )
    return f'<thead><tr class="wyslane-glowa">{k1}{k2}{k3}{k4}{k5}</tr></thead>'


def _dokumenty_wyslane(w: Widok, o: dict, adres: str, z: dict, cytat: str) -> tuple[str, str]:
    kat = w.teczki_ofert.get((o["tab"], o["id"]))
    link_cv = (
        '<button type="button" class="wyslane-action-btn" disabled'
        f'{rama.atrybuty_podpowiedzi("Brak zapisanego pliku wysłanego CV.", "top")}>'
        f'{ikona("file", 13)}<span>Wysłane CV</span></button>'
    )
    if kat is not None:
        cv = next((nazwa for podpis, nazwa in pliki_teczki(kat) if podpis == "CV"), "")
        if cv.lower().endswith(".pdf") and "/" not in cv and "\\" not in cv and not cv.startswith((".", "_")) and ".." not in cv:
            plik = f'teczka/{o["tab"]}/{o["id"]}/{quote(cv, safe="")}'
            link_cv = (
                f'<a class="wyslane-action-btn" href="{plik}" target="_blank" rel="noopener" '
                f'aria-label="Pokaż wysłane CV"'
                f'{rama.atrybuty_podpowiedzi(f"Otwórz wysłany plik CV w nowej karcie ({cv}).", "top")}>'
                f'{ikona("file", 13)}<span>Wysłane CV</span></a>'
            )
        elif opis_stanu.ma_cv(kat):
            link_cv = (
                f'<a class="wyslane-action-btn" href="{adres}" aria-label="Pokaż wysłane CV"'
                f'{rama.atrybuty_podpowiedzi("Otwórz zapisane CV i list motywacyjny w teczce oferty.", "top")}>'
                f'{ikona("file", 13)}<span>Wysłane CV</span></a>'
            )
    mid, modal = modal_potwierdzenia(o, z, cytat)
    przycisk_potw = ""
    if mid:
        mid_esc = escape(mid, quote=True)
        przycisk_potw = (
            f'<button type="button" class="wyslane-action-btn is-proof" '
            f'data-modal-otworz="{mid_esc}" aria-haspopup="dialog" aria-controls="{mid_esc}" '
            f'aria-label="Potwierdzenie wysyłki"'
            f'{rama.atrybuty_podpowiedzi("Pokaż zapisany dowód potwierdzenia wysyłki.", "top")}>'
            f'{ikona("circle-check", 13)}<span>Potwierdzenie</span></button>'
        )
    teczka_btn = (
        f'<a class="wyslane-action-btn" href="{adres}"'
        f'{rama.atrybuty_podpowiedzi(f"Otwórz pełną teczkę oferty #{o["id"]}.", "top")}>'
        '<span>Teczka</span></a>'
    )
    return przycisk_potw + link_cv + teczka_btn, modal


def _menu_etapu(w: Widok, o: dict, z: dict, wpis: dict | None, aktualny: str, filtr: str, wroc: str, open_up: bool) -> str:
    """Plakietka bieżącego etapu otwierająca menu wyboru etapu (`POST /wyslane/stan`)."""
    etykieta_akt, _ = FILTRY_WYSLANYCH[aktualny]
    klasa_akt = KLASA_ETAPU[aktualny]
    tip_trigger = f"{so.opis_zrodla(wpis, z)}. Kliknij, aby zmienić etap — ręczny wybór ma pierwszeństwo przed automatem."
    ukryte = (
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="tab" value="{int(o["tab"])}">'
        f'<input type="hidden" name="wiersz" value="{int(o["id"])}">'
        f'<input type="hidden" name="filtr" value="{escape(filtr, quote=True)}">'
        f'<input type="hidden" name="wroc" value="{escape(wroc, quote=True)}">'
    )
    opcje = []
    for kl, etykieta, _, _, opis in so.STANY:
        wybrana = kl == aktualny
        atryb = (
            rama.atrybuty_podpowiedzi(f"{etykieta}: {opis}", "right")
            if w.aktywna
            else ' disabled data-tooltip="W podglądzie nie można zmienić stanu" title="W podglądzie nie można zmienić stanu"'
        )
        opcje.append(
            f'<button type="submit" name="stan" value="{kl}" '
            f'class="wyslane-stage-option{" selected" if wybrana else ""}" '
            f'aria-pressed="{"true" if wybrana else "false"}"{atryb}>'
            f'<span class="wyslane-stage-option-left">'
            f'<span class="wyslane-tab-dot is-{KLASA_ETAPU[kl]}" aria-hidden="true"></span>'
            f'<span>{escape(etykieta)}</span></span>{ikona("check", 14) if wybrana else ""}</button>'
        )
    return (
        f'<details class="wyslane-stage-wrap{" open-up" if open_up else ""}" data-wyslane-menu>'
        f'<summary class="wyslane-stage-trigger is-{klasa_akt}"{rama.atrybuty_podpowiedzi(tip_trigger, "top")}>'
        f'<span class="wyslane-stage-dot" aria-hidden="true"></span><span>{escape(etykieta_akt)}</span>'
        f'<span class="wyslane-stage-chev" aria-hidden="true">{ikona("chevron-down", 13)}</span></summary>'
        '<div class="wyslane-stage-popover" role="menu">'
        '<div class="wyslane-stage-popover-head">Zmień etap rekrutacji</div>'
        '<form method="post" action="wyslane/stan" class="wyslane-stan-form" aria-label="Zmień stan odpowiedzi">'
        f'{ukryte}{"".join(opcje)}</form></div></details>'
    )


def _skrot_datowania(tekst: str) -> str:
    if len(tekst) > 10:
        return skrot_czasu(tekst) or "—"
    try:
        dzien = date.fromisoformat(tekst)
    except ValueError:
        return "—"
    return f"{dzien.day} {MIESIACE_SKROT[dzien.month - 1]}"


def wiersz_wyslanego(w: Widok, p: dict, filtr: str, wroc: str, open_up: bool) -> tuple[str, str]:
    """Składa jeden wiersz 5-kolumnowej tabeli i opcjonalny modal potwierdzenia."""
    z, wpis, o = p["z"], p["wpis"], p["o"]
    adres = escape(powrot.do_oferty(o["tab"], o["id"], wroc), quote=True)
    data = p["data"]
    data_widoczna = _skrot_datowania(data)
    firma = str(o.get("firma") or "").strip()
    system = str(z.get("system") or "").strip()
    meta = []
    if firma:
        litera = escape(firma[0].upper())
        meta.append(
            f'<span class="wyslane-company-avatar" style="background:{kolor_logo(firma)};" aria-hidden="true">{litera}</span>'
            f'<span class="wyslane-company-name">{escape(firma)}</span>'
        )
    if system:
        if meta:
            meta.append('<span class="wyslane-meta-sep" aria-hidden="true">·</span>')
        meta.append(f'<span class="wyslane-company-system">{escape(system)}</span>')
    if meta:
        meta.append('<span class="wyslane-meta-sep" aria-hidden="true">·</span>')
    meta.append(f'<span class="wyslane-offer-id">#{int(o["id"])}</span>')
    role_tip = f"Otwórz teczkę oferty — {firma} (#{o['id']})." if firma else f"Otwórz teczkę oferty #{o['id']}."
    kol1 = (
        '<td><div class="wyslane-role-cell">'
        f'<a class="wyslane-role-link" href="{adres}"{rama.atrybuty_podpowiedzi(role_tip, "top")}>'
        f'{escape(o["tytul"] or "(bez tytułu)")}</a>'
        f'<div class="wyslane-company-meta">{"".join(meta)}</div></div></td>'
    )
    met_ik, met_et, met_tip = metoda_wysylki(z)
    met_html = (
        f'<span class="wyslane-sent-method sent-method" tabindex="0"{rama.atrybuty_podpowiedzi(met_tip, "top")}>'
        f'{ikona(met_ik, 12)}<span>{escape(met_et)}</span></span>'
        if met_et
        else (
            '<span class="wyslane-sent-method sent-method" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Brak zapisanej metody wysyłki.", "top")}>'
            f'{ikona("info-circle", 12)}<span>Brak danych</span></span>'
        )
    )
    kol2 = (
        '<td><div class="wyslane-sent-cell">'
        f'<time class="wyslane-sent-date" datetime="{escape(data, quote=True)}">{escape(data_widoczna)}</time>'
        f"{met_html}</div></td>"
    )
    potw_ik = ikona("check", 11) if p["potw_ok"] else ikona("alert-triangle", 11)
    kol3 = (
        '<td><div class="wyslane-confirm-cell">'
        f'<span class="wyslane-confirm is-{"ok" if p["potw_ok"] else "warn"}" tabindex="0"'
        f'{rama.atrybuty_podpowiedzi(p["potw_tip"], "top")}>'
        f'<span class="wyslane-confirm-icon" aria-hidden="true">{potw_ik}</span>'
        f'<span class="wyslane-confirm-label">{escape(p["potw_et"])}</span></span></div></td>'
    )
    kol4 = f'<td><div class="wyslane-stage-cell">{_menu_etapu(w, o, z, wpis, p["stan"], filtr, wroc, open_up)}</div></td>'
    dokumenty, modal = _dokumenty_wyslane(w, o, adres, z, p["cytat"])
    kol5 = f'<td><div class="wyslane-actions-cell actions-cell">{dokumenty}</div></td>'
    klasa = "wyslane-wiersz needs-attention" if p["cisza"] else "wyslane-wiersz"
    return f'<tr class="{klasa}">{kol1}{kol2}{kol3}{kol4}{kol5}</tr>', modal
