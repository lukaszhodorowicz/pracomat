"""Sekcja „Teraz w pracy” na ekranie Do zrobienia (`/`): postęp pisania CV, wysyłki w toku i akcje ratunkowe."""

from __future__ import annotations

import datetime
from html import escape

from automat import (
    dzis_ocena as do,
    dzis_szczegoly as ds,
    odswiez,
    postep_pisania,
    powrot,
    rama,
    stan as st,
    stan_wysylki as sv_w,
    straznik_krokow,
)
from automat.ikony import ikona
from automat.strona_widok import STANY_W_PRACY, STANY_W_WYSYLCE, Widok


def _minuty_od(iso: str) -> int:
    dt = do.czas_lokalny(iso)
    if dt is None:
        return 1
    teraz = datetime.datetime.now(dt.tzinfo) if dt.tzinfo is not None else datetime.datetime.now()
    return max(1, round((teraz - dt).total_seconds() / 60))


def _wiersz_pisania(w: Widok, a: dict) -> str:
    tab, nr = int(a["tab"]), int(a["wiersz"])
    tytul = str(a.get("tytul") or f"Oferta {tab}/{nr}")
    firma = str(a.get("firma") or "")
    nag = f"{tytul} · {firma}" if firma else tytul
    adres = powrot.do_oferty(tab, nr, "./")

    kroki = postep_pisania.kroki(w.s, tab, nr)
    gotowe = [k for k in kroki if k["stan"] == "gotowe"]
    trwa = next((k for k in kroki if k["stan"] == "trwa"), None)
    proc = round(100 * len(gotowe) / len(kroki)) if kroki else 0

    czesci = [f'<span class="step-done">✓ {escape(k["nazwa"])}</span>' for k in gotowe[-2:]]
    if trwa:
        czesci.append(f'<span class="step-active">● {escape(trwa["nazwa"])}  · {escape(postep_pisania.szczegoly(trwa, w.kon))}</span>')
    elif not czesci:
        czesci.append(f'<span class="step-active">● W kolejce do pisania CV ({proc}%)</span>')
    tor = "<span>→</span>".join(czesci)

    return (
        '<div class="work-item">'
        '<div class="work-left">'
        f'<div class="work-title"><a class="work-title-link" href="{escape(adres, quote=True)}">{escape(nag)}</a>'
        '<span class="tag mint">Pisanie CV</span></div>'
        f'<div class="step-track">{tor}</div></div>'
        f'<div class="mini-bar" role="progressbar" aria-label="Ukończone kroki pisania CV" aria-valuenow="{proc}"><span style="width:{proc}%"></span></div></div>'
    )


def _wiersz_wysylki(w: Widok, a: dict, milczace_map: dict[tuple[int, int], dict]) -> str:
    tab, nr = int(a["tab"]), int(a["wiersz"])
    tytul = str(a.get("tytul") or f"Oferta {tab}/{nr}")
    firma = str(a.get("firma") or "")
    nag = f"{tytul} · {firma}" if firma else tytul
    adres = powrot.do_oferty(tab, nr, "./")
    o = {"tab": tab, "id": nr}

    if z := milczace_map.get((tab, nr)):
        min_trwa = _minuty_od(str(z.get("przyjeto") or a.get("zmieniono") or ""))
        nie_poszlo = ds.formularz_klik(
            "nie_poszlo", o, w.zn, w.aktywna, etykieta="Nie poszło", z_ikona=False, klasa="btn-subtle"
        )
        poszlo = ds.formularz_klik(
            "poszlo", o, w.zn, w.aktywna, etykieta="Poszło", z_ikona=False, klasa="btn-dark"
        )
        return (
            '<div class="work-item">'
            '<div class="work-left">'
            f'<div class="work-title"><a class="work-title-link" href="{escape(adres, quote=True)}">{escape(nag)}</a>'
            f'<span class="tag amber">Wysyłka trwa dłużej ({min_trwa} min)</span></div>'
            '<div class="step-track"><span>Formularz nie zwrócił potwierdzenia na czas. '
            "Sprawdź okno wysyłki i potwierdź wynik.</span></div></div>"
            f'<div class="quick-actions">{nie_poszlo}{poszlo}</div></div>'
        )

    krok = "Wysyłanie formularza" if a["stan"] == st.W_WYSYLCE else "Czeka na przejęcie wysyłki"
    return (
        '<div class="work-item">'
        '<div class="work-left">'
        f'<div class="work-title"><a class="work-title-link" href="{escape(adres, quote=True)}">{escape(nag)}</a>'
        '<span class="tag mint">Wysyłka w toku</span></div>'
        f'<div class="step-track"><span class="step-active">● {krok}</span></div></div></div>'
    )


def pozycje_html(w: Widok) -> tuple[str, int]:
    """Zwraca `(HTML wierszy .work-item, liczba aktywnych zadań)` dla „Teraz w pracy”."""
    apki = {(a["tab"], a["wiersz"]): a for a in w.aplikacje((*STANY_W_PRACY, *STANY_W_WYSYLCE))}
    for a in straznik_krokow.aplikacje_w_pracy(w.s):
        apki[(a["tab"], a["wiersz"])] = postep_pisania.stan_do_panelu(w.s, a)
    apki = sorted(apki.values(), key=lambda a: a["zmieniono"], reverse=True)
    if not apki:
        return "", 0
    milczace_map: dict[tuple[int, int], dict] = {}
    if any(a["stan"] in STANY_W_WYSYLCE for a in apki):
        try:
            for z in sv_w.Wysylki(w.s).milczace(w.milczenie):
                milczace_map[(int(z["tab"]), int(z["wiersz"]))] = z
        except Exception:  # noqa: BLE001 — stara baza bez tabeli wysylki
            pass

    wiersze = [
        _wiersz_wysylki(w, a, milczace_map) if a["stan"] in STANY_W_WYSYLCE else _wiersz_pisania(w, a)
        for a in apki
    ]
    return "".join(wiersze), len(wiersze)


def sekcja(w: Widok) -> str:
    """Zwijana biała karta „Teraz w pracy” z przełącznikiem „Zwiń ▴” / „Rozwiń ▾” i odświeżaniem na żywo."""
    wnetrze, ile = pozycje_html(w)
    if not ile:
        return ""
    co = odswiez.co_postep(w.kon)
    odswiez_attr = odswiez.atrybuty("fragment/w-pracy", co)
    tip = rama.atrybuty_podpowiedzi("Postęp na żywo — bez przeładowywania strony", "top")
    return (
        f'<section class="queue-section" id="sectionInProgress" data-w-pracy="{ile}">'
        '<div class="in-progress-box" id="inProgressBox">'
        '<button type="button" class="in-progress-header" data-dzis-zwin="inProgressBox" '
        'aria-expanded="true" aria-controls="inProgressItems">'
        f'<span class="section-title-wrap"{tip}>'
        '<span class="pulse-dot running" aria-hidden="true"></span>'
        '<h2 class="section-title">Teraz w pracy</h2>'
        f'<span class="section-count" id="inProgressCount">{ile}</span>'
        f'<span class="section-info-icon" aria-hidden="true">{ikona("info-circle", 14)}</span>'
        "</span>"
        '<span class="in-progress-toggle" id="inProgressToggleLabel">Zwiń ▴</span>'
        "</button>"
        f'<div class="in-progress-items" id="inProgressItems"{odswiez_attr}>{wnetrze}</div>'
        "</div></section>"
    )


def fragment(w: Widok) -> dict:
    """Fragment JSON dla trasy `GET fragment/w-pracy`: aktualna lista pracujących zadań i flaga `dalej`."""
    wnetrze, ile = pozycje_html(w)
    return {"html": wnetrze, "dalej": ile > 0, "liczba": ile}
