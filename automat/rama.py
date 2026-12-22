"""Wspólna rama nowego wyglądu panelu: arkusz `wyglad.css` (z lokalnymi czcionkami), menu boczne, podpowiedzi i Asystent.

Korzystają z niej wszystkie ekrany panelu (bezpośrednio przez `rama.zloz` oraz przez `strona_szablon.szkielet`).
Wskaźnik stanu cyklu odświeża się sam przez `panel.js` i `fragment/pasek` bez przeładowania strony.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat.ikony import ikona as ikona_tabler
from automat.odswiez import CO_PASEK, z_skryptem
from automat.odswiez import atrybuty as odswiez_atrybuty

KATALOG = Path(__file__).parent
ADRES_WYGLAD = "wyglad.css"
ADRES_ZBIORCZE = "zbiorcze.css"
ADRES_OFERTA = "oferta.css"
ADRES_WYSLANE = "wyslane.css"
KATALOG_CZCIONEK = "czcionki"
TELEFON_CSS = (KATALOG / "rama_telefon.css").read_text(encoding="utf-8")
WYGLAD_CSS = (KATALOG / ADRES_WYGLAD).read_text(encoding="utf-8")
ZBIORCZE_CSS = (KATALOG / ADRES_ZBIORCZE).read_text(encoding="utf-8")
OFERTA_CSS = (KATALOG / ADRES_OFERTA).read_text(encoding="utf-8")
ARKUSZE_CSS = {ADRES_WYGLAD: WYGLAD_CSS, ADRES_ZBIORCZE: ZBIORCZE_CSS, ADRES_OFERTA: OFERTA_CSS,
               ADRES_WYSLANE: (KATALOG / ADRES_WYSLANE).read_text(encoding="utf-8")}
CZCIONKI: dict[str, bytes] = (
    {p.name: p.read_bytes() for p in sorted((KATALOG / KATALOG_CZCIONEK).glob("*.woff2"))}
    if (KATALOG / KATALOG_CZCIONEK).is_dir()
    else {}
)
# Karta zatrzymania kanału (`oferta_kanal_karta.py`) stoi na ekranie oferty i w szczegółach na Dziś.
KANAL_CSS = (KATALOG / "rama_kanal.css").read_text(encoding="utf-8")
AGENT_CSS = (KATALOG / "agent_oferty.css").read_text(encoding="utf-8")
CSS = (KATALOG / "rama.css").read_text(encoding="utf-8") + "\n" + KANAL_CSS
IKONY = (KATALOG / "panel_ikony.svg").read_text(encoding="utf-8")
NAZWA = "Pracomat"

IKONA_MARKI = ikona_tabler("wizard-brand", 22, grubosc=2.4)

# (klucz aktywnego ekranu, adres względny, ikona, etykieta z makiety do-zrobienia.html, podpowiedź)
MENU_GORNE = (
    ("pulpit", "./", "checkbox-card", "Do zrobienia", "Do zrobienia"),
    ("oferty", "oferty", "briefcase", "Oferty", "Oferty"),
    ("wyslane", "wyslane", "send", "Wysłane", "Wysłane"),
    ("baza", "baza", "file-lines", "Moje CV", "Moje CV"),
)
MENU_DOLNE = (
    ("dziennik", "dziennik", "activity", "Automat", "Automat"),
    ("ustawienia", "ustawienia", "settings", "Ustawienia", "Ustawienia"),
)
MENU = MENU_GORNE + MENU_DOLNE
ALIASY_MENU = {"dzis": "pulpit", "cv": "baza"}

DOMEK_PODPOWIEDZI = (
    '<div class="floating-tooltip" id="floatingTooltip" role="tooltip" aria-hidden="true">'
    '<span id="floatingTooltipText"></span>'
    '<span class="floating-tooltip-arrow" id="floatingTooltipArrow" aria-hidden="true"></span>'
    "</div>"
)


def zasob_statyczny(seg: list[str]) -> tuple[str | bytes, str] | None:
    """Zwraca `(treść, content_type)` dla lokalnych arkuszy CSS i plików czcionek woff2 albo None."""
    if len(seg) == 1 and seg[0] in ARKUSZE_CSS:
        return ARKUSZE_CSS[seg[0]], "text/css; charset=utf-8"
    if len(seg) == 2 and seg[0] == KATALOG_CZCIONEK and seg[1] in CZCIONKI:
        return CZCIONKI[seg[1]], "font/woff2"
    return None


def atrybuty_podpowiedzi(tekst: str, pozycja: str = "", kotwica: str = "") -> str:
    """Atrybuty `data-tooltip` dla silnika pływających podpowiedzi (ze spacją na początku)."""
    if not tekst:
        return ""
    cz = [f' data-tooltip="{escape(tekst, quote=True)}"']
    if pozycja in ("top", "bottom", "right"):
        cz.append(f' data-tooltip-pos="{pozycja}"')
    if kotwica:
        cz.append(f' data-tooltip-anchor="{escape(kotwica, quote=True)}"')
    return "".join(cz)


def ikona_podpowiedzi() -> str:
    """Dyskretna ikona „i” przy opcji z podpowiedzią po najechaniu (wzór: ustawienia.html)."""
    return '<span class="tip-indicator" aria-hidden="true">i</span>'


def ikona_informacji() -> str:
    """Ikona informacji z makiety Moje CV."""
    return (
        '<span class="tip-icon" aria-hidden="true">'
        '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/>'
        '<line x1="12" y1="8" x2="12.01" y2="8"/></svg></span>'
    )


def _pozycja_menu(
    klucz: str, adres: str, ik: str, nazwa: str, opis: str, biezacy: str, liczniki: dict, stan_automatu: str = "ok"
) -> str:
    n = int(liczniki.get(klucz) or 0)
    plakietka = ""
    if n > 0:
        if klucz == "pulpit":
            plakietka = f'<span class="cv-nav-badge">{n}</span>'
        elif klucz == "wyslane":
            plakietka = f'<span class="cv-nav-badge subtle">{n}</span>'
        elif klucz == "baza":
            plakietka = f'<span class="cv-nav-badge warn" title="Otwarte pytania do uzupełnienia">{n}</span>'
    kropka = ""
    if klucz == "dziennik":
        kl_kr = f"nav-status-dot {stan_automatu}" if stan_automatu in ("warn", "error") else "nav-status-dot"
        kropka = f'<span class="{kl_kr}" aria-hidden="true"></span>'
    klasa = "cv-nav-item active" if klucz == biezacy else "cv-nav-item"
    cur = ' aria-current="page"' if klucz == biezacy else ""
    tip = atrybuty_podpowiedzi(opis, "right")
    return (
        f'<a class="{klasa}" href="{adres}"{cur} aria-label="{escape(nazwa, quote=True)}"{tip}>'
        f"{plakietka}{kropka}{ikona_tabler(ik, 20)}<span>{nazwa}</span></a>"
    )


def _menu_boczne(aktywny: str, liczniki: dict, stan_automatu: str = "ok") -> str:
    biezacy = ALIASY_MENU.get(aktywny, aktywny)
    gorne = "".join(_pozycja_menu(*p, biezacy, liczniki, stan_automatu) for p in MENU_GORNE)
    dolne = "".join(_pozycja_menu(*p, biezacy, liczniki, stan_automatu) for p in MENU_DOLNE)
    marka = (
        f'<a class="cv-brand-mark" href="./" aria-label="{NAZWA}"'
        f'{atrybuty_podpowiedzi(f"{NAZWA} — Centrum decyzji", "right")}>{IKONA_MARKI}</a>'
    )
    przelacznik = (
        '<button type="button" class="cv-menu-toggle" aria-expanded="false" aria-controls="cv-nav">Menu</button>'
    )
    nav = (
        '<nav class="cv-nav" id="cv-nav" aria-label="Główne">'
        f'<div class="cv-nav-group">{gorne}</div>'
        f'<div class="cv-nav-group cv-nav-group-bottom">{dolne}</div>'
        "</nav>"
    )
    return f'<aside class="cv-rail d-print-none" aria-label="Nawigacja główna">{marka}{przelacznik}{nav}</aside>'


def tekst_cyklu(ostatnie: str = "", nastepne: str = "", wskaznik: str = "", trwa: bool = False) -> str:
    """Tekst stanu cyklu po prawej stronie paska górnego: trwający cykl, wynik ostatniego szukania albo brak szukania."""
    tekst = wskaznik or (f"ostatnie szukanie {ostatnie}" if ostatnie else "jeszcze nie szukałem")
    return tekst + (f" · następne {nastepne}" if nastepne and not trwa else "")


def pasek_wnetrze(ostatnie: str = "", nastepne: str = "", wskaznik: str = "", trwa: bool = False) -> str:
    """Zawartość plakietki stanu cyklu (bez zewnętrznego odnośnika); to samo zwraca trasa odświeżania `fragment/pasek`."""
    kropka = (
        "cv-pulse-dot is-running status-dot status-dot-animated status-green"
        if trwa
        else "cv-pulse-dot status-dot status-green"
    )
    tekst = escape(tekst_cyklu(ostatnie, nastepne, wskaznik, trwa))
    return f'<span class="{kropka}" aria-hidden="true"></span><span>{tekst}</span>'


def pasek_tytul(tytul: str, plakietka: str = "", opis: str = "", *, strzalka: bool = False, ikona_svg: bool = False) -> str:
    """Lewa część górnego paska: tytuł ekranu + opcjonalna plakietka z „i” albo separator `›`."""
    tip = atrybuty_podpowiedzi(opis, "bottom") if opis else ""
    if plakietka:
        ikona_info = ikona_informacji() if ikona_svg else ikona_podpowiedzi()
        return (
            f'<div class="page-title-row"><h1 class="page-h1">{escape(tytul)}</h1>'
            f'<span class="page-scope-tag" tabindex="0"{tip}><span>{escape(plakietka)}</span>{ikona_info}</span></div>'
        )
    if opis:
        return f'<div class="page-title-row"><h1 class="page-h1" tabindex="0"{tip}><span>{escape(tytul)}</span>{ikona_podpowiedzi()}</h1></div>'
    if strzalka:
        return f'<div class="page-title-row"><h1 class="page-h1 view-title">{escape(tytul)} <span class="title-chevron" aria-hidden="true">›</span></h1></div>'
    return f'<div class="page-title-row"><h1 class="page-h1">{escape(tytul)}</h1></div>'


def _gorny_pasek(
    tytul: str, ostatnie: str, nastepne: str, wskaznik: str, trwa: bool, przycisk_asystenta: str,
    pasek_lewa: str = "", pasek_prawa: str = "", pokaz_cykl: bool = False,
) -> str:
    lewa = pasek_lewa or pasek_tytul(tytul)
    cykl = ""
    if pokaz_cykl:
        odswiez = odswiez_atrybuty("fragment/pasek", CO_PASEK) if trwa else ""
        cykl = f'<a class="cv-cykl" href="dziennik" id="cv-cykl"{odswiez}>{pasek_wnetrze(ostatnie, nastepne, wskaznik, trwa)}</a>'
    return (
        '<header class="cv-topbar d-print-none" id="cv-topbar">'
        f'<div class="cv-topbar-left">{lewa}</div>'
        f'<div class="cv-topbar-right">{pasek_prawa}{cykl}{przycisk_asystenta}</div>'
        "</header>"
    )


def strona_html(
    tytul: str, aktywny: str, tresc: str, token: str, liczniki: dict | None = None,
    ostatnie: str = "", nastepne: str = "", wskaznik: str = "", trwa: bool = False,
    dodatkowy_css: str = "", ikony_sprite: str = "", *, agent_aktywny: bool = True,
    arkusz_ekranu: str = "", bez_menu: bool = False, pasek_lewa: str = "", pasek_prawa: str = "",
    pokaz_cykl: bool = False, stan_automatu: str = "ok", czas_zapisu: str = "",
    panel_prawy: str = "", pokaz_panel_prawy: bool = True,
) -> str:
    """Składa pełną stronę HTML we wspólnej ramie nowego wyglądu (z menu albo skupioną `bez_menu=True`)."""
    if bez_menu:
        from automat import rama_bez_menu
        return rama_bez_menu.strona(
            tytul, tresc, token, dodatkowy_css=dodatkowy_css, ikony_sprite=ikony_sprite,
            arkusz_ekranu=arkusz_ekranu, czas_zapisu=czas_zapisu,
        )
    from automat import agent_panel_widok, strona

    widoczny_panel = bool(panel_prawy and pokaz_panel_prawy)
    if panel_prawy and not widoczny_panel:
        # Podgląd oferty otwarty bez nawigacji może nadal mieć boczny panel z listy.
        panel_prawy = f"<template>{panel_prawy}</template>"
    ikona_asystenta = "plus"
    if aktywny in ("dziennik", "ustawienia"):
        ikona_asystenta = "message-circle-question"
    if widoczny_panel:
        ikona_asystenta = "sparkle"
    przycisk, okno = agent_panel_widok.elementy_ramy(
        strona.znacznik(token),
        agent_aktywny,
        otwarty=widoczny_panel,
        ikona_przycisku=ikona_asystenta,
    )
    link_ekranu = f'<link rel="stylesheet" href="{escape(arkusz_ekranu, quote=True)}">' if arkusz_ekranu else ""
    style = f"<style>{dodatkowy_css}\n{AGENT_CSS}\n{TELEFON_CSS}</style>"
    pasek = _gorny_pasek(
        tytul, ostatnie, nastepne, wskaznik, trwa, przycisk, pasek_lewa, pasek_prawa, pokaz_cykl
    )
    shell_cls = "cv-shell has-assistant" if widoczny_panel else "cv-shell"
    if aktywny == "dziennik":
        shell_cls += " cv-shell-dziennik"
    return z_skryptem(
        '<!doctype html><html lang="pl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<base href="/{escape(token, quote=True)}/"><title>{NAZWA} · {escape(tytul)}</title>'
        f'<link rel="stylesheet" href="{ADRES_WYGLAD}">{link_ekranu}'
        f"{style}</head><body>{ikony_sprite}"
        f'<div class="{shell_cls}">'
        f"{_menu_boczne(aktywny, liczniki or {}, stan_automatu)}"
        '<div class="cv-main-col">'
        f"{pasek}"
        '<div class="cv-canvas">'
        f'<main class="cv-main" id="cv-main">{tresc}</main>'
        "</div></div>"
        f"{panel_prawy}</div>"
        f"{okno}{DOMEK_PODPOWIEDZI}</body></html>\n"
    )


def zloz(
    w, tytul: str, aktywny: str, tresc: str, css_ekranu: str = "", *, arkusz_ekranu: str = "",
    bez_menu: bool = False, pasek_lewa: str = "", pasek_prawa: str = "",
    pokaz_cykl: bool = False, czas_zapisu: str = "",
) -> str:
    """Cała strona we wspólnej ramie dla ekranów korzystających z `rama.css` (opcjonalnie bez menu bocznego)."""
    d = w.dane_ramy()
    return strona_html(
        tytul, aktywny, tresc, w.token, d["liczniki"], d["ostatnie"], d["nastepne"], d["wskaznik"],
        d["trwa"], dodatkowy_css=CSS + ("\n" + css_ekranu if css_ekranu else ""),
        ikony_sprite=IKONY, agent_aktywny=w.aktywna, arkusz_ekranu=arkusz_ekranu, bez_menu=bez_menu,
        pasek_lewa=pasek_lewa, pasek_prawa=pasek_prawa, pokaz_cykl=pokaz_cykl,
        stan_automatu=d["stan_automatu"], czas_zapisu=czas_zapisu,
    )


from automat.rama_elementy import (  # noqa: E402, F401 — zachowany publiczny interfejs modułu `rama`
    grupa,
    naglowek,
    numer_strony,
    pusto,
    sekcja,
    strony,
    wskaznik_listy,
)
