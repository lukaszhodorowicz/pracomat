"""Karta gotowości bazy i banery blokady/sprzeczności na ekranie Moje CV (`moje-cv.html`).

Czyta stan z `baza_gotowosc`.
Opisy opcji siedzą w atrybutach `data-tooltip` zamiast jako widoczne podpisy pod opcjami.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import baza_gotowosc as bg
from automat import rama
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_widok import Widok

ADRES_FAKTOW = "baza/fakty"
OPIS_RDZENIA = "Role z datami i zakresem, profil, języki, wykształcenie i forma pracy."
OPIS_GRANIC = "Czego nie wolno o Tobie pisać: stanowiska, branże, AI, języki."


def _kafelek_licznika(
    etykieta: str, wartosc: int, podpowiedz: str, *, adres: str = "", konflikt: bool = False
) -> str:
    klasa = "metric-tile has-conflict" if konflikt else "metric-tile"
    tip = rama.atrybuty_podpowiedzi(podpowiedz)
    srodek = (
        f'<div class="metric-tile-top"><span class="metric-name">{escape(etykieta)}</span></div>'
        f'<div class="metric-value tabular">{wartosc}</div>'
    )
    if adres:
        return f'<a class="{klasa}" href="{escape(adres, quote=True)}"{tip}>{srodek}</a>'
    return f'<div class="{klasa}" tabindex="0"{tip}>{srodek}</div>'


def _swiatlo(etykieta: str, ok: bool, gotowe_tekst: str, tip: str) -> str:
    klasa = "ready" if ok else "blocked"
    stan = gotowe_tekst if ok else "Wymaga uzupełnienia"
    ik = ikona("check" if ok else "alert-circle", 14)
    return (
        f'<span class="status-pill {klasa}" tabindex="0"{rama.atrybuty_podpowiedzi(tip)}>'
        f'<span class="status-pill-icon" aria-hidden="true">{ik}</span>'
        f"<span>{etykieta}: <strong>{stan}</strong></span></span>"
    )


def karty(w: Widok, adres_granic: str) -> str:
    """Karta gotowości bazy z dwoma światłami, stanem Poziomu 2 i czterema licznikami."""
    dane = bg.dane_z_konfiguracji(w.kon)
    g = bg.gotowosc(dane)

    rdzen_ok, granice_ok = bool(g["rdzen"]["ok"]), bool(g["granice"]["ok"])
    poziom2_ok = not g["blokada"]
    n_sprz = len(g["sprzecznosci"])

    tip_rdzen = (
        f"Rdzeń bazy jest gotowy: {OPIS_RDZENIA}"
        if rdzen_ok
        else (f"W rdzeniu bazy brakuje: {', '.join(g['rdzen']['braki'])}." if g["rdzen"]["braki"] else g["blokada"] or OPIS_RDZENIA)
    )
    tip_granice = (
        f"Granice i zakazy są gotowe — {OPIS_GRANIC}"
        if granice_ok
        else (f"W granicach: {'; '.join(g['granice']['braki'])}." if g["granice"]["braki"] else g["blokada"] or OPIS_GRANIC)
    )
    tip_p2 = (
        "Automat może pisać dopasowane CV wyłącznie na podstawie Twoich potwierdzonych faktów."
        if poziom2_ok
        else g["blokada"]
    )
    poziom2 = (
        f'<div class="level-pill {"unlocked" if poziom2_ok else "locked"}" tabindex="0"{rama.atrybuty_podpowiedzi(tip_p2)}>'
        f'{ikona("lock-open" if poziom2_ok else "lock", 15)}'
        f'<span><strong>{"Poziom 2 odblokowany" if poziom2_ok else "Poziom 2 zablokowany"}</strong></span>'
        f"{rama.ikona_informacji()}</div>"
    )
    kafelki = (
        '<div class="metrics-grid">'
        + _kafelek_licznika("Wszystkie fakty", g["fakty"], "Potwierdzone fakty w bazie, z których automat buduje dopasowane CV.", adres="baza?dzial=wszystkie#tematy")
        + _kafelek_licznika("Fakty z liczbą", g["z_liczba"], "Potwierdzone fakty z konkretną liczbą, procentem lub skalą (poza samymi latami).", adres="baza?filtr=numeric#tematy")
        + _kafelek_licznika("Granice i zakazy", g["granice"]["ile"], "Granice zakresu i zakazy — kliknij, aby przejść do działu granic i zakazów.", adres=adres_granic)
        + _kafelek_licznika(
            "Sprzeczności",
            n_sprz,
            "Wymaga rozstrzygnięcia — kliknij, aby przejść do sprzecznych wpisów."
            if n_sprz
            else "Baza jest spójna — brak sprzeczności między faktami a zakazami.",
            adres="baza#sprzecznosci" if n_sprz else "baza#tematy",
            konflikt=bool(n_sprz),
        )
        + "</div>"
    )
    return (
        '<section class="cv-card readiness-card" aria-label="Gotowość bazy wiedzy">'
        '<div class="readiness-top"><div class="readiness-lights">'
        '<span class="readiness-label">Gotowość bazy</span>'
        f'{_swiatlo("Rdzeń bazy", rdzen_ok, "Gotowy", tip_rdzen)}'
        f'{_swiatlo("Granice i zakazy", granice_ok, "Gotowe", tip_granice)}</div>'
        f"{poziom2}</div>{kafelki}</section>"
    )


def _cel_wpisu(wpis: dict) -> str:
    return f"{ADRES_FAKTOW}/{escape(Path(wpis['plik']).stem, quote=True)}#fakt-{escape(wpis['skrot'], quote=True)}"


def _przyciski_sprzecznosci(lista: list[dict]) -> str:
    elementy = []
    for s in lista:
        elementy.append(
            f'<li><strong>{escape(s["nazwa"])}</strong>'
            f'<a class="btn-banner-amber" href="{_cel_wpisu(s["fakt"])}">Popraw fakt</a>'
            f'<a class="btn-banner-amber" href="{_cel_wpisu(s["zakaz"])}">Popraw zakaz</a></li>'
        )
    pozostale = ""
    if len(elementy) > 1:
        pozostale = (
            '<details class="cv-conflict-more">'
            f'<summary>+ {len(elementy) - 1} innych <span>Pokaż</span></summary>'
            f'<ul class="cv-conflict-links">{"".join(elementy[1:])}</ul></details>'
        )
    tip = rama.atrybuty_podpowiedzi("Pokaż oba wpisy, aby je porównać i samodzielnie poprawić albo usunąć.")
    return (
        '<details class="cv-conflict-actions">'
        f'<summary class="btn-banner-amber"{tip}>Rozstrzygnij teraz</summary>'
        f'<ul class="cv-conflict-links">{elementy[0]}</ul>{pozostale}</details>'
    )


def szczegoly(w: Widok) -> str:
    """Pod kartą gotowości: trwały baner blokady Poziomu 2 oraz baner sprzeczności z odnośnikami do obu wpisów."""
    g = bg.gotowosc(bg.dane_z_konfiguracji(w.kon))
    wynik = ""
    if g["blokada"]:
        wynik += (
            '<section class="alert-banner critical" id="blokada-poziomu-2" aria-live="polite">'
            f'<div class="alert-left" tabindex="0"{rama.atrybuty_podpowiedzi(g["blokada"])}>'
            f'<div class="alert-icon" aria-hidden="true">{ikona("lock", 18)}</div>'
            '<div class="alert-text"><div class="alert-title">'
            '<span>Automat nie może jeszcze tworzyć CV (Poziom 2 zablokowany)</span>'
            f'{rama.ikona_podpowiedzi()}</div></div></div>'
            '<div class="alert-actions"><a class="btn-banner-red" href="baza/wklej"'
            f'{rama.atrybuty_podpowiedzi("Otwórz ekran Dodaj z CV, aby szybko uzupełnić wymagane fakty.")}>'
            f'{ikona("upload", 15)}<span>Dodaj z CV i odblokuj</span></a></div></section>'
        )
    if g["sprzecznosci"]:
        n = len(g["sprzecznosci"])
        tytul = (
            f'Wykryto sprzeczność: „{escape(g["sprzecznosci"][0]["nazwa"])}” zapisane jako fakt i jako zakaz'
            if n == 1
            else f'Wykryto {sz.odmiana(n, "sprzeczność")} w bazie faktów'
        )
        tip = (
            "Ten sam temat figuruje jako potwierdzony fakt i jako zakaz. "
            "Otwórz jeden z wpisów, aby go poprawić albo usunąć."
        )
        wynik += (
            '<section class="alert-banner" id="sprzecznosci" aria-live="polite">'
            f'<div class="alert-left" tabindex="0"{rama.atrybuty_podpowiedzi(tip)}>'
            f'<div class="alert-icon" aria-hidden="true">{ikona("alert-triangle", 18)}</div>'
            f'<div class="alert-text"><div class="alert-title"><span>{tytul}</span>'
            f'{rama.ikona_podpowiedzi()}</div></div></div>'
            f'{_przyciski_sprzecznosci(g["sprzecznosci"])}</section>'
        )
    return wynik


def karty_z_ramka(w: Widok, adres_granic: str) -> str:
    """Karta gotowości w kontenerze `cv-gotowosc` i banery pod nią."""
    return f'<div id="cv-gotowosc">{karty(w, adres_granic)}</div>' + szczegoly(w)
