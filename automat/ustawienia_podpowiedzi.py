"""Adapter HTML wspólnych kontrolek (`ustawienia_kontrolki*`) dla nowego wyglądu ekranu Ustawienia.

Wspólne kontrolki (`ustawienia_kontrolki*.py`) zostają bez zmian, bo współdzieli je kreator `/start` (cv-match-96).
Ten moduł przenosi widoczne podpisy opcji (`.ust-opis`, `.ust-sw-desc`, `.ust-poziom-desc`, `title`) do `data-tooltip`
z ikoną `.tip-indicator` oraz dopina klasy i plakietki kart nowego wyglądu (`docs/wyglad-2026-12/ustawienia.html`).
"""

from __future__ import annotations

import re
from html import escape, unescape

from automat import rama
from automat import ustawienia_kontrolki_wybor as ctl_w
from automat.ikony import ikona

RX_OPIS = re.compile(r'<small class="opis ust-opis[^"]*">(.*?)</small>', re.S)
RX_SW_DESC = re.compile(r'<small class="ust-sw-desc[^"]*">(.*?)</small>', re.S)
RX_TITLE_RADIO = re.compile(r'<label class="btn ust-radio-btn"(?: title="([^"]+)")?>')
RX_TRYB_KAFEL = re.compile(
    r'<label class="ust-tile ust-tile-tryb">(\s*<input[^>]*value="([^"]+)"[^>]*>)'
    r'.*?<span class="ust-tile-name">(.*?)</span>.*?</label>',
    re.S,
)
RX_POZIOM_KAFEL = re.compile(r'<(label|div) class="ust-tile ust-tile-poziom([^"]*)"([^>]*)>(.*?)</\1>', re.S)
RX_GRUPA_LI = re.compile(
    r'<div class="pole ust-pole ust-grupa"[^>]*>.*?<textarea[^>]*>.*?</textarea>.*?</div></div>', re.S
)

TRYBY_IKONY = {kod: ik for kod, _, ik in ctl_w.TRYBY_OPIS}
POZIOMY_PLAKIETKI = {
    1: ("Pełna kontrola", "gray"),
    2: ("Zalecany", "green"),
    3: ("Zablokowany", "gray"),
}


def _wstaw_atr(fragment: str, wzorzec: str, atrybuty: str) -> str:
    return re.sub(wzorzec, lambda m: f"{m.group(1)}{atrybuty}>", fragment, count=1) if atrybuty else fragment


def _dodaj_ikone_i(fragment: str, wzorzec: str) -> str:
    ico = rama.ikona_podpowiedzi()
    return re.sub(
        wzorzec,
        lambda m: m.group(0) if "tip-indicator" in m.group(1) else f"{m.group(1)}{ico}{m.group(2)}",
        fragment,
        count=1,
        flags=re.S,
    )


def _wyjmij_opis(html: str, wzorzec: re.Pattern) -> tuple[str, str]:
    m = wzorzec.search(html)
    return (html[: m.start()] + html[m.end() :], unescape(m.group(1)).strip()) if m else (html, "")


def _przypnij_opis(html: str, opis: str, wzor_kontener: str, kotwica: str, wzor_etykieta: str) -> str:
    if not opis:
        return html
    html = _wstaw_atr(html, wzor_kontener, rama.atrybuty_podpowiedzi(opis, kotwica=kotwica))
    return _dodaj_ikone_i(html, wzor_etykieta)


def zamien_radio_btn(html: str) -> str:
    """Zamienia przyciski `.btn.ust-radio-btn` na `.opt-btn.ust-radio-btn` oraz `title` na `data-tooltip`."""
    return RX_TITLE_RADIO.sub(
        lambda m: f'<label class="opt-btn ust-radio-btn"{rama.atrybuty_podpowiedzi(unescape(m.group(1))) if m.group(1) else ""}>',
        html,
    )


def _klasy_chipow(html: str) -> str:
    return (
        html.replace('class="ust-chips"', 'class="ust-chips chip-list"')
        .replace('class="ust-chip"', 'class="ust-chip tag-chip mint"')
        .replace('class="ust-chip-del"', 'class="ust-chip-del tag-chip-remove"')
        .replace('class="ust-chip-add"', 'class="ust-chip-add chip-add-trigger"')
        .replace('class="form-control ust-chips-src"', 'class="text-area form-control ust-chips-src"')
    )


def _klasy_pol(html: str) -> str:
    return (
        zamien_radio_btn(html)
        .replace('class="ust-btn-row"', 'class="ust-btn-row cv-btn-group"')
        .replace('class="ust-btn-row ', 'class="ust-btn-row cv-btn-group ')
        .replace('class="ust-stepper"', 'class="ust-stepper stepper"')
        .replace('class="btn btn-icon ust-step-btn"', 'class="ust-step-btn stepper-btn"')
        .replace('class="form-select"', 'class="select-input form-select"')
        .replace('<textarea class="form-control"', '<textarea class="text-area form-control"')
        .replace('class="form-control"', 'class="text-input form-control"')
        .replace('class="btn btn-no"', 'class="cv-btn-outline cv-btn-sm ust-btn-sprawdz"')
        .replace('class="form-label ust-label"', 'class="ust-label field-label"')
        .replace('class="pole ust-pole"', 'class="pole ust-pole field"')
        .replace('class="pole ust-pole ', 'class="pole ust-pole field ')
    )


def tryb_pracy(html: str, opis: str = "") -> str:
    """Przerabia kafelki `ctl.tryb_pracy` na karty wyboru `.choice-card` bez wymyślonych opisów."""
    html = html.replace('<div class="ust-grid-3">', '<div class="ust-grid-3 choice-grid-3">', 1)
    if opis:
        html = _wstaw_atr(html, r'(<div class="ust-tryb-wrap"[^>]*)>', rama.atrybuty_podpowiedzi(opis))

    def _kafel(m: re.Match) -> str:
        inp, kod, nazwa = m.group(1), m.group(2), m.group(3)
        ik = TRYBY_IKONY.get(kod, "home")
        return (
            f'<label class="ust-tile ust-tile-tryb choice-card">{inp}'
            '<div class="choice-card-top"><span class="choice-kicker">Tryb pracy</span>'
            f'<span class="choice-check ust-tile-check" aria-hidden="true">{ikona("check", 13)}</span></div>'
            f'<span class="choice-title">{ikona(ik, 17)}<span>{nazwa}</span></span></label>'
        )

    return RX_TRYB_KAFEL.sub(_kafel, html)


def poziom_kafle(html: str, opis: str = "") -> str:
    """Przerabia kafelki `ctl.poziom_kafle` na karty `.choice-card` z plakietkami i opisami w `data-tooltip`."""
    html = html.replace('<div class="ust-grid-3">', '<div class="ust-grid-3 choice-grid-3">', 1)
    if opis:
        html = _wstaw_atr(html, r'(<div class="ust-poziom-wrap"[^>]*)>', rama.atrybuty_podpowiedzi(opis))

    def _kafel(m: re.Match) -> str:
        extra_cls, inner = m.group(2), m.group(4)
        m_num = re.search(r'<span class="ust-poziom-num">(\d+)</span>', inner)
        m_name = re.search(r'<span class="ust-poziom-name">(.*?)</span>', inner, re.S)
        m_desc = re.search(r'<span class="ust-poziom-desc">(.*?)</span>', inner, re.S)
        m_inp = re.search(r'<input\b[^>]*>', inner)
        numer = int(m_num.group(1)) if m_num else 1
        nazwa = m_name.group(1) if m_name else ""
        tip = rama.atrybuty_podpowiedzi(unescape(m_desc.group(1)).strip() if m_desc else "")
        if "ust-tile-locked" in extra_cls:
            plakietka_zabl, kolor_zabl = POZIOMY_PLAKIETKI[3]
            return (
                f'<div class="ust-tile ust-tile-poziom ust-tile-locked choice-card locked" '
                f'aria-disabled="true" tabindex="0"{tip}>'
                f'<div class="choice-card-top"><span class="choice-kicker">Poziom {numer}</span>'
                f'<span class="choice-lock-icon" aria-hidden="true">{ikona("lock", 13)}</span></div>'
                f'<span class="choice-title"><span>{nazwa}</span>{rama.ikona_podpowiedzi()}</span>'
                f'<div class="choice-footer"><span class="static-badge {kolor_zabl}">{ikona("lock", 11)}{escape(plakietka_zabl)}</span></div></div>'
            )
        poza = "Ustawione poza tym ekranem" in inner
        plakietka, kolor = ("Ustawione poza tym ekranem", "amber") if poza else POZIOMY_PLAKIETKI.get(numer, ("", "gray"))
        kropka = '<span class="badge-dot" aria-hidden="true"></span>' if kolor in ("green", "amber") else ""
        return (
            f'<label class="ust-tile ust-tile-poziom choice-card"{tip}>{m_inp.group(0) if m_inp else ""}'
            f'<div class="choice-card-top"><span class="choice-kicker">Poziom {numer}</span>'
            f'<span class="choice-check ust-tile-check" aria-hidden="true">{ikona("check", 13)}</span></div>'
            f'<span class="choice-title"><span>{nazwa}</span>{rama.ikona_podpowiedzi()}</span>'
            f'<div class="choice-footer"><span class="static-badge {kolor}">{kropka}{escape(plakietka)}</span></div></label>'
        )

    html = zamien_radio_btn(RX_POZIOM_KAFEL.sub(_kafel, html))
    return re.sub(
        r'(<label class="opt-btn ust-radio-btn"[^>]*>.*?</label>)',
        r'<div class="ust-btn-row" style="margin-top:8px;">\1</div>',
        html,
        count=1,
        flags=re.S,
    )


def przelacznik_karta(html: str, opis_zapasowy: str = "") -> str:
    """Przenosi `.ust-sw-desc` z `ctl.przelacznik_karta` do `data-tooltip` i dopina klasę `.switch-card`."""
    html, opis = _wyjmij_opis(html, RX_SW_DESC)
    wl = " checked" in html
    html = html.replace('class="card ust-sw-card"', f'class="card ust-sw-card switch-card{" on" if wl else ""}"', 1)
    return _przypnij_opis(
        html, opis or opis_zapasowy, r'(<label class="card ust-sw-card[^"]*"[^>]*)>',
        ".ust-sw-title", r'(<span class="ust-sw-title"[^>]*>.*?)(</span>)',
    )


def wybor_tak_nie_karta(html: str, opis_zapasowy: str = "") -> str:
    """Przenosi `.ust-sw-desc` z `ctl.wybor_tak_nie_karta` do `data-tooltip` i dopina klasy `.cv-card` / `.opt-btn`."""
    html, opis = _wyjmij_opis(html, RX_SW_DESC)
    html = (
        html.replace('class="card ust-tri-card"', 'class="cv-card card ust-tri-card"', 1)
        .replace('class="ust-tri-group"', 'class="ust-tri-group cv-btn-group"', 1)
        .replace('class="btn ust-tri-btn ', 'class="opt-btn ust-tri-btn ')
    )
    return _przypnij_opis(
        html, opis or opis_zapasowy, r'(<div class="cv-card card ust-tri-card"[^>]*)>',
        ".ust-sw-title", r'(<span class="ust-sw-title"[^>]*>.*?)(</span>)',
    )


def portal_karta(html: str, opis: str = "") -> str:
    """Dodaje `.portal-toggle` oraz `data-tooltip` z opisem portalu do `ctl.portal_karta`."""
    wl = " checked" in html
    html = html.replace('class="card ust-portal-card"', f'class="card ust-portal-card portal-toggle{" on" if wl else ""}"', 1)
    return _wstaw_atr(html, r'(<label class="card ust-portal-card[^"]*"[^>]*)>', rama.atrybuty_podpowiedzi(opis, kotwica=".ust-portal-nazwa")) if opis else html


def chipy_lista(html: str) -> str:
    """Przenosi `.ust-opis` z `ctl.chipy_lista` do `data-tooltip` i dopina klasy chipów makiety."""
    html, opis = _wyjmij_opis(html, RX_OPIS)
    html = _klasy_pol(_klasy_chipow(html))
    if '<section class="card ust-card"' in html:
        html = html.replace('<section class="card ust-card"', '<section class="cv-card card ust-card"', 1)
        return _przypnij_opis(html, opis, r'(<section class="cv-card card ust-card"[^>]*)>', ".ust-sec-h2", r'(<h2 class="ust-sec-h2"[^>]*>.*?)(</h2>)')
    return _przypnij_opis(html, opis, r'(<div class="pole ust-pole[^"]*"[^>]*)>', ".ust-label", r'(<label class="ust-label[^"]*"[^>]*>.*?)(</label>)')


def stawka_suwak(html: str) -> str:
    """Przenosi `.ust-opis` z `ctl.stawka_suwak` do `data-tooltip` i dopina `.cv-card`."""
    html, opis = _wyjmij_opis(html, RX_OPIS)
    html = html.replace('<section class="card ust-card"', '<section class="cv-card card ust-card"', 1)
    return _przypnij_opis(html, opis, r'(<section class="cv-card card ust-card"[^>]*)>', ".ust-sec-h2", r'(<h2 class="ust-sec-h2"[^>]*>.*?)(</h2>)')


def stepper_liczba(html: str) -> str:
    """Przenosi `.ust-opis` z `ctl.stepper_liczba` do `data-tooltip` i dopina klasy steppera."""
    html, opis = _wyjmij_opis(html, RX_OPIS)
    html = _klasy_pol(html)
    if '<div class="card ust-card"' in html:
        html = html.replace('<div class="card ust-card"', '<div class="cv-card card ust-card"', 1)
        return _przypnij_opis(html, opis, r'(<div class="cv-card card ust-card"[^>]*)>', ".ust-step-card-title", r'(<label class="ust-step-card-title"[^>]*>.*?)(</label>)')
    return _przypnij_opis(html, opis, r'(<div class="pole ust-pole[^"]*"[^>]*)>', ".ust-label", r'(<label class="ust-label[^"]*"[^>]*>.*?)(</label>)')


def grupy_linkedin(html: str) -> str:
    """Przenosi opisy grup z `ctl.grupy_linkedin` do `data-tooltip` i dopina klasy chipów."""
    def _grupa(m: re.Match) -> str:
        blok, opis = _wyjmij_opis(m.group(0), RX_OPIS)
        return _przypnij_opis(
            _klasy_pol(_klasy_chipow(blok)), opis,
            r'(<div class="pole ust-pole[^"]*"[^>]*)>', ".ust-label", r'(<label class="ust-label[^"]*"[^>]*>.*?)(</label>)',
        )

    return _klasy_pol(_klasy_chipow(RX_GRUPA_LI.sub(_grupa, html)))


def harmonogram_karta(html: str) -> str:
    """Przenosi trzy podpisy `.ust-opis` z `ctl.harmonogram_karta` do `data-tooltip` i dopina klasy nowego wyglądu."""
    granica = '<div class="ust-harm-godziny"'
    if granica in html:
        cz1, cz2 = html.split(granica, 1)
        cz2 = granica + cz2
        cz1, opis_co = _wyjmij_opis(cz1, RX_OPIS)
        if opis_co and '<div class="ust-harm-co">' in cz1:
            przed, blok = cz1.split('<div class="ust-harm-co">', 1)
            cz1 = f'{przed}<div class="ust-harm-co"{rama.atrybuty_podpowiedzi(opis_co, kotwica=".ust-model-bar-lbl")}>{_dodaj_ikone_i(blok, r"(<span class=\"ust-model-bar-lbl\">.*?)(</span>)")}'
        cz2, opis_godz = _wyjmij_opis(cz2, RX_OPIS)
        cz2 = _przypnij_opis(cz2, opis_godz, r'(<div class="ust-harm-godziny"[^>]*)>', ".ust-label", r'(<label class="form-label ust-label"[^>]*>.*?)(</label>)')
        cz2, opis_tryb = _wyjmij_opis(cz2, RX_OPIS)
        if opis_tryb and '<div class="ust-harm-tryb">' in cz1:
            przed_t, po_t = cz1.split('<div class="ust-harm-tryb">', 1)
            cz1 = f'{przed_t}<div class="ust-harm-tryb"{rama.atrybuty_podpowiedzi(opis_tryb, kotwica=".ust-model-bar-lbl")}>{_dodaj_ikone_i(po_t, r"(<span class=\"ust-model-bar-lbl\">.*?)(</span>)")}'
        html = cz1 + cz2
    html = (
        html.replace('class="card ust-card ust-harm-karta"', 'class="cv-card card ust-card ust-harm-karta"', 1)
        .replace('class="btn btn-primary" data-ust-rytm-co=', 'class="opt-btn btn-primary active" data-ust-rytm-co=')
        .replace('class="btn" data-ust-rytm-co=', 'class="opt-btn" data-ust-rytm-co=')
    )
    return _klasy_pol(html)


def przystosuj_pole(html: str, k=None) -> str:
    """Uniwersalny adapter dla wyniku `ctl.pole(...)`, `ctl.grupa_przyciskow(...)` lub `ctl.podzbior_kafle(...)`."""
    opis_k = getattr(k, "opis", "") if k is not None else ""
    if 'class="ust-tryb-wrap"' in html:
        return tryb_pracy(html, opis_k)
    if 'class="ust-poziom-wrap"' in html:
        return poziom_kafle(html, opis_k)
    if 'data-ust-js="suwak"' in html:
        return stawka_suwak(html)
    if 'class="card ust-sw-card"' in html:
        return przelacznik_karta(html, opis_k)
    if 'class="card ust-tri-card"' in html:
        return wybor_tak_nie_karta(html, opis_k)
    if 'data-ust-js="chipy"' in html:
        return chipy_lista(html)
    if 'data-ust-js="stepper"' in html:
        return stepper_liczba(html)
    html, opis = _wyjmij_opis(html, RX_OPIS)
    return _przypnij_opis(
        _klasy_pol(_klasy_chipow(html)),
        opis or opis_k,
        r'(<div class="pole ust-pole[^"]*"[^>]*)>',
        ".ust-label",
        r'(<(?:label|span) class="ust-label[^"]*"[^>]*>.*?)(</(?:label|span)>)',
    )
