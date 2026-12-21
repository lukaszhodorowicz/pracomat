"""Elementy ekranu Do zrobienia (`/`) 1:1 z makietą `docs/wyglad-2026-12/do-zrobienia.html`.

Karta powitalna, nagłówek sekcji, karta oferty z panelem `.score-panel`, wiersz tak/nie i stany puste.
Opisy sekcji i guzików stoją w `data-tooltip`, a progi oceny pochodzą z ustawienia `progi_kolejki`.
"""

from __future__ import annotations

import re
import zlib
from html import escape

from automat import dzis_metadane as dm, dzis_ocena as do, oferty_filtry as of, rama
from automat.ikony import ikona
from automat.odswiez import CO_PASEK, atrybuty as odswiez_atrybuty

WARIANTY_LOGO = 8
MAKS_LOKALIZACJI_QUICK = 32


def inicjaly(firma: str) -> str:
    slowa = re.findall(r"[^\W_]+", str(firma or ""))
    if len(slowa) == 1:
        return slowa[0][:2].upper()[:2]
    return "".join(s[0].upper()[0] for s in slowa[:2]) or "•"


def logo(firma: str) -> str:
    wariant = zlib.crc32(str(firma or "").strip().lower().encode("utf-8")) % WARIANTY_LOGO
    return f'<div class="company-logo logo-{wariant}" aria-hidden="true">{escape(inicjaly(firma))}</div>'


def meta(o: dict) -> str:
    """Wiersz metadanych z ikonami pinezki, teczki i znaku `$` (dla kart „Do wysłania” i „Nowe oferty”)."""
    wiersze = []
    miejsce, umowa, stawka = dm.miejsce(o), dm.umowa(o), dm.stawka(o)
    for nazwa, tekst in (("map-pin", miejsce), ("briefcase", umowa), ("dollar", stawka)):
        if tekst:
            pelna = escape(tekst, quote=True)
            wiersze.append(f'<span class="meta-item">{ikona(nazwa, 14)}<span title="{pelna}">{pelna}</span></span>')
    return f'<div class="meta-grid">{"".join(wiersze)}</div>' if wiersze else ""


def tagi(lista: list[tuple[str, str]]) -> str:
    if not lista:
        return ""
    return '<div class="tag-row">' + "".join(
        f'<span class="tag{" " + k if k else ""}">{escape(t)}</span>' for k, t in lista
    ) + "</div>"


def firma_i_portal(o: dict, *, z_trybem: bool = False) -> str:
    """Wiersz firmy: `Firma · Branża · Portal` (a na kartach decyzyjnych dodatkowo `· Tryb / Lokalizacja`)."""
    firma = str(o.get("firma") or "").strip()
    portal = of.nazwa_portalu(str(o.get("portal") or "").strip())
    pola = (dm.branza(o), portal, dm.miejsce(o) if z_trybem else "")
    widoczne = [f'<strong class="cv-dzis-firma">{escape(firma)}</strong>'] if firma else []
    widoczne.extend(escape(pole) for pole in pola if pole)
    pelna = escape(" · ".join(pole for pole in (firma, *pola) if pole), quote=True)
    return f'<div class="offer-company" title="{pelna}">{" · ".join(widoczne)}</div>'


def karta_oferty(
    o: dict,
    adres: str,
    zdanie: str,
    glowny: str,
    poboczny: str,
    *,
    tagi_karty: list[tuple[str, str]],
    decyzja: bool = False,
    etykieta_oceny: str = "",
    sprawdzenia: list[tuple[str, str]] | None = None,
) -> str:
    """Karta oferty 1:1 z makietą: logo, tagi, tytuł, firma, metadane (poza decyzjami), powód, stopka i `.score-panel`."""
    klasa = "offer-card decision-card" if decyzja else "offer-card"
    nota = "human-reason amber-note" if decyzja else "human-reason"
    meta_html = "" if decyzja else meta(o)
    panel = do.panel_oceny(o, etykieta=etykieta_oceny, sprawdzenia=sprawdzenia, decyzja=decyzja)
    return (
        f'<article class="{klasa}" data-pozycja>'
        '<div class="card-main"><div class="card-top">'
        f"{logo(o.get('firma') or '')}"
        '<div class="card-header-content">'
        f"{tagi(tagi_karty)}"
        f'<a class="offer-title cv-dzis-tyt" href="{escape(adres, quote=True)}">{escape(o.get("tytul") or "(bez tytułu)")}</a>'
        f"{firma_i_portal(o, z_trybem=decyzja)}{meta_html}"
        f'<p class="{nota} cv-dzis-zdanie">{escape(zdanie)}</p>'
        "</div></div>"
        f'<div class="card-footer"><div class="card-actions cv-dzis-akcja">{poboczny}{glowny}</div></div></div>'
        f"{panel}</article>"
    )


def _skroc_miejsce(miejsce: str) -> str:
    t = " ".join(miejsce.split())
    if len(t) <= MAKS_LOKALIZACJI_QUICK:
        return escape(t)
    czesci = [c.strip() for c in t.split(",") if c.strip()]
    krotkie = ", ".join(czesci[:2]) + "…" if len(czesci) > 2 else t[: MAKS_LOKALIZACJI_QUICK - 1].rstrip(" ,") + "…"
    return f'<span{rama.atrybuty_podpowiedzi(t, "top")}>{escape(krotkie)}</span>'


def wiersz_pytania(o: dict, adres: str, zdanie: str, glowny: str, poboczny: str) -> str:
    """Wiersz „Szybkie pytania tak/nie”: tytuł + metadane (bez procentu), pigułki akcji i pierścień oceny po prawej."""
    czesci = [f'<span class="cv-dzis-firma">{escape(str(o.get("firma") or ""))}</span>']
    if miejsce := str(o.get("lokalizacja") or "").strip():
        czesci.append(_skroc_miejsce(miejsce))
    return (
        '<div class="quick-row" data-pozycja>'
        '<div class="quick-info"><div class="quick-title-line">'
        f'<a class="quick-title cv-dzis-tyt" href="{escape(adres, quote=True)}">{escape(o.get("tytul") or "(bez tytułu)")}</a>'
        f'<span class="quick-meta">{" · ".join(czesci)}</span></div>'
        f'<p class="quick-doubt cv-dzis-zdanie">{escape(zdanie)}</p></div>'
        f'<div class="quick-actions cv-dzis-akcja">{poboczny}{glowny}</div>'
        f'{do.ocena_szybka(o)}</div>'
    )


def naglowek_sekcji(opis: str, tytul: str, ile: int, kropka: str, prawa: str = "") -> str:
    """Nagłówek sekcji: kropka, tytuł, licznik i ikona „i”; opis stoi w `data-tooltip`, nie pod tytułem."""
    return (
        '<div class="section-head">'
        f'<div class="section-title-wrap" tabindex="0"{rama.atrybuty_podpowiedzi(opis, "top")}>'
        f'<span class="section-dot {kropka}"></span><h2 class="section-title">{escape(tytul)}</h2>'
        f'<span class="section-count">{ile}</span>'
        f'<span class="section-info-icon" aria-hidden="true">{ikona("info-circle", 14)}</span></div>{prawa}</div>'
    )


def guzik_link(adres: str, etykieta: str, klasa: str = "btn-outline cv-btn-outline", atrybuty: str = "") -> str:
    return f'<a class="{klasa}"{atrybuty} href="{escape(adres, quote=True)}">{escape(etykieta)}</a>'


def _pigulka_cyklu_wnetrze(ostatnie_krotkie: str, nastepne: str, wskaznik: str, trwa: bool) -> str:
    if trwa:
        tekst = wskaznik or "Szukanie trwa…"
        return (
            '<span class="pulse-dot running status-dot status-dot-animated status-green" aria-hidden="true"></span>'
            f'<span>{escape(tekst)}</span>'
        )
    ost = ostatnie_krotkie or "brak"
    kol = "wkrótce" if nastepne == "przy najbliższym uruchomieniu" else (nastepne or "—")
    return (
        '<span class="pulse-dot" aria-hidden="true"></span>'
        f'<span>Ostatnie: {escape(ost)} • Kolejne: {escape(kol)}</span>'
    )


def karta_powitalna(
    tytul: str,
    lejek: str,
    ile: int,
    ostatnie_krotkie: str,
    nastepne: str,
    wskaznik: str,
    trwa: bool,
    zn: str,
    aktywna: bool,
    tab0: int,
) -> str:
    """Karta Hero 1:1: nagłówek + jedno zdanie (bez daty i linku), pigułka cyklu i przycisk „Szukaj nowych ofert teraz”."""
    odswiez = odswiez_atrybuty("fragment/pasek", CO_PASEK) if trwa else ""
    cykl = (
        f'<a class="cycle-status" id="cv-dzis-cykl" href="dziennik"{odswiez}'
        f'{rama.atrybuty_podpowiedzi("Szczegóły pracy automatu", "bottom")}>'
        f"{_pigulka_cyklu_wnetrze(ostatnie_krotkie, nastepne, wskaznik, trwa)}</a>"
    )
    wyl = ' disabled title="podgląd bez zapisu (--na-sucho)"' if not aktywna else (" disabled" if trwa else "")
    szukaj = (
        '<form method="post" action="klik" class="hero-search-form">'
        '<input type="hidden" name="akcja" value="szukaj_teraz">'
        f'<input type="hidden" name="tab" value="{int(tab0)}">'
        '<input type="hidden" name="wiersz" value="0">'
        f'<input type="hidden" name="znacznik" value="{escape(zn, quote=True)}">'
        f'<button type="submit" class="btn-outline cv-btn-outline" id="btnSearchNow"{wyl}>'
        f'{ikona("search", 14)}Szukaj nowych ofert teraz</button></form>'
    )
    return (
        f'<section class="hero-strip cv-dzis-head" id="cv-dzis-head" data-dzis-razem="{ile}">'
        f'<div class="hero-copy"><h1 id="heroHeadline">{escape(tytul)}</h1><p>{escape(lejek)}</p></div>'
        f'<div class="hero-right"><div class="hero-cycle-row">{cykl}{szukaj}</div></div></section>'
    )


def baner_logowania(blokada: str, adres_logowania: str, adres_dostawcy: str) -> str:
    """Czerwony pasek „wygasło logowanie do konta AI” z dwoma guzikami."""
    return (
        '<div class="critical-banner" role="alert"><div class="critical-banner-left">'
        f'<div class="critical-icon">{ikona("alert-triangle", 19)}</div>'
        f'<h2 class="critical-title">{escape(blokada)}</h2></div>'
        '<div class="critical-actions">'
        f'{guzik_link(adres_logowania, "Zaloguj się kontem ChatGPT", "btn-danger-solid cv-btn-danger")}'
        f'{guzik_link(adres_dostawcy, "Wybierz innego dostawcę", "btn-outline cv-btn-outline")}</div></div>'
    )


def stan_pusty(rodzaj: str, nastepne: str, wyslane: int, starsze: int) -> str:
    """Karta pustego ekranu: pierwsze użycie, wszystko załatwione lub trwający cykl."""
    if rodzaj == "pierwsze":
        ik, tytul = ikona("sparkles", 28), "Tu pojawią się Twoje codzienne sprawy"
        tekst = (
            "Gdy uzupełnisz bazę faktów z CV i automat zacznie szukać, ułoży w tym miejscu tylko te oferty, "
            "które wymagają Twojej decyzji lub wysłania."
        )
        akcje = guzik_link("baza", "Uzupełnij bazę CV", "btn-primary cv-btn-primary")
    elif rodzaj == "szukanie":
        ik, tytul = ikona("search", 28), "Szukanie ofert właśnie trwa"
        tekst = "Gdy automat znajdzie oferty wymagające Twojej uwagi, trafią do tej kolejki."
        akcje = ""
    else:
        ik, tytul = ikona("check", 28), "Wszystkie dzisiejsze sprawy załatwione"
        tekst = "Kolejka jest czysta." + (f" Automat sprawdzi nowe ogłoszenia ponownie {nastepne}." if nastepne else "")
        akcje = guzik_link("wyslane", f"Sprawdź wysłane aplikacje ({wyslane})") if wyslane else ""
        if starsze:
            akcje += guzik_link("oferty?zalegle=1", f"Przejrzyj starsze oferty ({starsze})")
    pod = f'<div class="empty-actions">{akcje}</div>' if akcje else ""
    return (
        f'<div class="empty-state-card" data-stan-pusty="{escape(rodzaj, quote=True)}"><div class="empty-icon">{ik}</div>'
        f"<h2>{escape(tytul)}</h2><p>{escape(tekst)}</p>{pod}</div>"
    )
