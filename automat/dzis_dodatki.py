"""Karty uzupełniające pod listą ekranu Dziś (`/`): baza faktów, skąd są oferty dziś i zwinięte „Nie pasowały”.

Zachowują wszystkie informacje i akcje z dawnego pulpitu (`Napisz mimo to`, gotowość bazy, portale, Dziennik pracy),
nie zajmując głównego obszaru skrzynki decyzji.
"""

from __future__ import annotations

from html import escape

from automat import (
    baza_gotowosc as bg,
    dubel,
    dubel_teksty,
    dzis_szczegoly as ds,
    ogloszenie_wygaslo as ogw,
    strona_dubel as sd,
    strona_karty as sk,
    strona_oferty as so,
    strona_pulpit as sp,
    strona_szablon as sz,
)
from automat import powrot
from automat.oferty_sekcje import z_biegu
from automat.dzis_filtry import FiltryDzis
from automat.ikony import ikona
from automat.strona_widok import Widok


def karta_bazy(w: Widok) -> str:
    """Zwarta karta gotowości bazy faktów z odnośnikiem do `/baza`."""
    dane = bg.dane_z_konfiguracji(w.kon)
    g = bg.gotowosc(dane)
    wiersze = []
    if g["baza"]:
        podpis = f"W bazie {sz.jest_czy_sa(g['fakty'])} {sz.odmiana(g['fakty'], 'fakt')}, w tym {g['z_liczba']} z liczbą."
        wiersze = [
            ("Rdzeń", "Gotowe" if g["rdzen"]["ok"] else "Do uzupełnienia", "bg-green-lt" if g["rdzen"]["ok"] else "bg-yellow-lt"),
            ("Granice", "Gotowe" if g["granice"]["ok"] else "Do uzupełnienia", "bg-green-lt" if g["granice"]["ok"] else "bg-yellow-lt"),
        ]
        if g["sprzecznosci"]:
            n = len(g["sprzecznosci"])
            wiersze.append(("Sprzeczności", f"{n} {sz.liczebnik(n, 'sprzeczność', 'sprzeczności', 'sprzeczności')}", "bg-yellow-lt"))
    else:
        podpis = "Z tej bazy powstają Twoje CV i listy."
    lista_html = "".join(
        f'<div class="cv-dzis-baza-row"><span>{escape(nazwa)}</span><span class="badge {kl}">{escape(stan)}</span></div>'
        for nazwa, stan, kl in wiersze
    )
    blokada = (
        f'<div class="cv-dzis-status warn" style="margin-top:10px">'
        f'<p class="cv-dzis-status-line">{ikona("alert-triangle", 16)}Poziom 2 czeka na uzupełnienie bazy.</p>'
        f'<p style="margin:0;font-size:13px">{escape(g["blokada"])}</p></div>'
        if g["blokada"]
        else ""
    )
    return (
        '<div class="card">'
        f'<div class="card-header cv-dzis-card-head"><h2 class="card-title">{ikona("shield-check", 18)}Baza faktów</h2>'
        '<a href="baza" style="font-size:13px">Twoje CV i fakty</a></div>'
        f'<div class="card-body"><p class="text-secondary" style="margin:0 0 8px;font-size:13px">{escape(podpis)}</p>'
        f"{lista_html}{blokada}</div></div>"
    )


def karta_zrodel(w: Widok, l: dict) -> str:
    """Zwarta karta „Skąd są oferty” za dziś z odnośnikiem do `/dziennik`."""
    lista = sp.portale_dzis(w)
    if not lista:
        cialo = '<p class="text-secondary" style="margin:0;font-size:13px">Dziś jeszcze nie szukałem.</p>'
    else:
        glowne, inne = lista[: sp.TOP_PORTALI], sum(n for _, n in lista[sp.TOP_PORTALI :])
        wiersze = glowne + ([("Inne strony", inne)] if inne else [])
        maks = max(n for _, n in wiersze)
        cialo = "".join(
            f'<div class="cv-dzis-src-row"><span>{escape(p)}</span>'
            f'<span class="cv-dzis-src-bar"><i style="width:{n / maks * 100:.1f}%"></i></span><b>{n}</b></div>'
            for p, n in wiersze
        ) + f'<div class="cv-dzis-src-total"><span>Razem dziś</span><b>{l["znalezione"]}</b></div>'
    return (
        '<div class="card">'
        f'<div class="card-header cv-dzis-card-head"><h2 class="card-title">{ikona("world", 18)}Skąd są oferty</h2>'
        '<a href="dziennik" style="font-size:13px">Dziennik pracy</a></div>'
        f'<div class="card-body">{cialo}</div></div>'
    )


def _wiersz_pominietej(w: Widok, o: dict, wroc: str) -> str:
    co = " · ".join(escape(x) for x in (o.get("firma") or "", o.get("lokalizacja") or "") if x)
    url = str(o.get("url") or o.get("kanal_url") or "")
    link_ogl = (
        f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" '
        f'style="display:inline-flex;align-items:center;gap:4px">Otwórz ogłoszenie{ikona("external-link", 14)}</a>'
        if url.startswith(("http://", "https://"))
        else ""
    )
    akcja_html = ""
    if ogw.wygaslo(o):
        akcja_html = f'<span class="badge bg-secondary-lt">{escape(ogw.ZNACZEK)}</span>'
    elif not str(o.get("powod") or "").startswith("już w toku"):
        t = sd.trafienie(w, o)
        if t is None:
            akcja_html = ds.formularz_klik("mimo", o, w.zn, w.aktywna)
        else:
            prog = w.kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
            odn = (
                f' <a href="{powrot.do_oferty(t.tab, t.wiersz, wroc)}">'
                f'{"Zobacz CV i list" if t.rodzaj == "cv_napisane" else "Zobacz"}</a>'
                if t.tab is not None and t.wiersz is not None
                else ""
            )
            akcja_html = f'<span class="text-secondary">{escape(dubel_teksty.opis(t, prog))}{odn}</span>'
            if t.rodzaj == "cv_napisane":
                akcja_html += ds.formularz_klik("aktualizuj", o, w.zn, w.aktywna)
            elif t.rodzaj == "podobne":
                akcja_html += ds.formularz_klik("mimo", o, w.zn, w.aktywna)
    return (
        '<div class="cv-dzis-skip-row">'
        f'<div><a href="{powrot.do_oferty(o["tab"], o["id"], wroc)}" style="font-weight:600">'
        f'{escape(o.get("tytul") or "(bez tytułu)")}</a>'
        f'{f" <span class=text-secondary>· {co}</span>" if co else ""} {link_ogl}</div>'
        f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">{akcja_html}</div></div>'
    )


def karta_pominiete(w: Widok, filtry: FiltryDzis) -> str:
    """Zwinięta karta „Nie pasowały” pod listą (oferty pominięte przez automat po powodzie z „Napisz mimo to”)."""
    lista = []
    for rekord in so.kolejka_wolna(w, "pominiete"):
        o = z_biegu(w, rekord)
        if filtry.czy_zrodlo_aktywne(o["portal"]):
            o["teczka"] = w.teczki_ofert.get((o["tab"], o["id"]))
            lista.append(o)
    wroc = filtry.adres()
    powody: dict[str, list[dict]] = {}
    for o in lista:
        powody.setdefault(sk.powod_po_ludzku(o.get("powod", "")), []).append(o)
    cialo = (
        "".join(
            f'<details class="cv-dzis-powod-gr"><summary>{escape(p[:1].upper() + p[1:])} <b>{len(oo)}</b></summary>'
            + "".join(_wiersz_pominietej(w, o, wroc) for o in filtry.posortuj(oo))
            + "</details>"
            for p, oo in sorted(powody.items(), key=lambda x: -len(x[1]))
        )
        if powody
        else '<p class="text-secondary" style="margin:12px 0 0;font-size:13px">Nic nie pominąłem.</p>'
    )
    return (
        '<div id="cv-dzis-pominiete"><details class="card cv-dzis-det">'
        f'<summary><span class="card-title" style="margin:0;display:inline-flex;align-items:center;gap:8px;font-size:15px">'
        f'{ikona("info-circle", 18)}Nie pasowały <span class="badge bg-secondary-lt">{len(lista)}</span></span>'
        '<span class="text-secondary cv-dzis-przelacznik">'
        f'<span class="cv-dzis-pokaz">Pokaż</span><span class="cv-dzis-ukryj">Ukryj</span>{ikona("chevron-down", 16)}</span></summary>'
        f'<div class="cv-dzis-det-body">{cialo}</div></details></div>'
    )
