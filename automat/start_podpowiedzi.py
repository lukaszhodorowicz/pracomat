"""Przenosi podpisy opcji ze wspólnych kontrolek `ustawienia_kontrolki` do podpowiedzi `data-tooltip` dla kreatora.

Dzięki temu kreator korzysta w 100% z tego samego HTML i logiki kontrolek co ekran Ustawień (bez duplikowania kodu
i bez zmian w `ustawienia_kontrolki*.py`), a jednocześnie spełnia zasadę braku podpisów pod opcjami na ekranie.
"""

from __future__ import annotations

import re
from html import unescape

from automat import rama
from automat.ikony import ikona

RX_OPIS = re.compile(r'<small class="opis ust-opis[^"]*">(.*?)</small>', re.S)
RX_SW_DESC = re.compile(r'<small class="ust-sw-desc[^"]*">(.*?)</small>', re.S)
RX_MODEL_KAFEL = re.compile(r'<label class="ust-tile ust-tile-model"[^>]*>.*?</label>', re.S)
RX_MODEL_OPIS = re.compile(r'<span class="ust-model-desc">(.*?)</span>', re.S)
RX_TILE_CHECK = re.compile(r'<span class="ust-tile-check" aria-hidden="true">.*?</span>', re.S)
RX_POZIOM_KAFEL = re.compile(r'<(label|div) class="ust-tile ust-tile-poziom[^"]*"[^>]*>.*?</\1>', re.S)
RX_POZIOM_OPIS = re.compile(r'<span class="ust-poziom-desc">(.*?)</span>', re.S)
RX_TITLE_RADIO = re.compile(r'(<label class="btn ust-radio-btn") title="([^"]+)"')

TRYBY_ETYKIETY = {
    "zdalna": "Zdalnie",
    "hybrydowa": "Hybrydowo",
    "stacjonarna": "Stacjonarnie",
}
TRYBY_PODPOWIEDZI = {
    "zdalna": "Praca zdalna w 100% — możesz zaznaczyć kilka trybów naraz.",
    "hybrydowa": "Praca mieszana (częściowo zdalna, częściowo w biurze).",
    "stacjonarna": "Praca stacjonarna na miejscu w biurze.",
}
RX_TRYB_KAFEL = re.compile(
    r'<label class="ust-tile ust-tile-tryb">(\s*<input[^>]*value="([^"]+)"[^>]*>)'
    r'.*?<span class="ust-tile-name">(.*?)</span>.*?</label>',
    re.S,
)


def _wstaw_atr(fragment: str, wzorzec_otwarcia: str, atrybuty: str) -> str:
    """Wstawia atrybuty przed zamykającym `>` pierwszego pasującego znacznika otwierającego."""
    if not atrybuty:
        return fragment
    return re.sub(wzorzec_otwarcia, lambda m: f"{m.group(1)}{atrybuty}>", fragment, count=1)


def _dodaj_ikone_i(fragment: str, wzorzec_etykiety: str) -> str:
    """Dopisuje dyskretną ikonę „i” (`.tip-indicator`) przed tagiem zamykającym pasującej etykiety."""
    ico = rama.ikona_podpowiedzi()
    return re.sub(wzorzec_etykiety, lambda m: f"{m.group(1)}{ico}{m.group(2)}", fragment, count=1, flags=re.S)


def _zamien_title_na_tooltip(html: str) -> str:
    """Zamienia atrybut `title` w przyciskach radio (np. „Nie wybrano”) na `data-tooltip`."""
    return RX_TITLE_RADIO.sub(
        lambda m: f"{m.group(1)}{rama.atrybuty_podpowiedzi(unescape(m.group(2)))}",
        html,
    )


def pole_z_tooltipem(html: str) -> str:
    """Przenosi `<small class="opis ust-opis">` i `<small class="ust-sw-desc">` z `ctl.pole` do `data-tooltip`."""
    if m := RX_SW_DESC.search(html):
        opis = unescape(m.group(1)).strip()
        bez = html[: m.start()] + html[m.end() :]
        if not opis:
            return bez
        tip = rama.atrybuty_podpowiedzi(opis, kotwica=".ust-sw-title")
        bez = _wstaw_atr(bez, r'(<label class="card ust-sw-card[^"]*"[^>]*)>', tip)
        return _dodaj_ikone_i(bez, r'(<span class="ust-sw-title"[^>]*>.*?)(</span>)')
    m = RX_OPIS.search(html)
    if not m:
        return html
    opis = unescape(m.group(1)).strip()
    bez = html[: m.start()] + html[m.end() :]
    if not opis:
        return bez
    tip = rama.atrybuty_podpowiedzi(opis, kotwica=".ust-label")
    bez = _wstaw_atr(bez, r'(<div class="pole ust-pole"[^>]*)>', tip)
    return _dodaj_ikone_i(bez, r'(<label class="form-label ust-label"[^>]*>.*?)(</label>)')


def tryby_z_tooltipem(html: str) -> str:
    """Przerabia kafelki `ctl.tryb_pracy` na kompaktowe karty `.choice-card` z kickerem „Tryb”, bez ikon w ramkach."""
    html = html.replace('<div class="ust-grid-3">', '<div class="ust-grid-3 choice-grid-3">', 1)

    def _kafel(m: re.Match) -> str:
        inp, kod, nazwa_dom = m.group(1), m.group(2), m.group(3)
        nazwa = TRYBY_ETYKIETY.get(kod, nazwa_dom)
        tip = rama.atrybuty_podpowiedzi(TRYBY_PODPOWIEDZI.get(kod, ""))
        return (
            f'<label class="ust-tile ust-tile-tryb choice-card"{tip}>{inp}'
            '<div class="choice-card-top">'
            '<span class="choice-kicker">Tryb</span>'
            f'<span class="choice-check ust-tile-check" aria-hidden="true">{ikona("wizard-check", 13, grubosc=3.2)}</span>'
            "</div>"
            f'<span class="choice-title"><span>{nazwa}</span>{rama.ikona_podpowiedzi()}</span>'
            "</label>"
        )

    return RX_TRYB_KAFEL.sub(_kafel, html)


def portal_z_tooltipem(html: str, nazwa: str, opis: str = "") -> str:
    """Dodaje `data-tooltip` do kafelka portalu z `ctl.portal_karta`."""
    tip = rama.atrybuty_podpowiedzi(opis or f"Pobieraj ogłoszenia z portalu {nazwa}")
    return _wstaw_atr(html, r'(<label class="card ust-portal-card"[^>]*)>', tip)


def kafle_modelu_z_tooltipem(html: str) -> str:
    """Przenosi `.ust-model-desc` z `ctl.dostawca_kafle` do `data-tooltip` na każdym kafelku dostawcy."""
    def _kafel(m: re.Match) -> str:
        blok = m.group(0)
        mo = RX_MODEL_OPIS.search(blok)
        if not mo:
            return blok
        opis = unescape(mo.group(1)).strip()
        bez = blok[: mo.start()] + blok[mo.end() :]
        if not opis:
            return bez
        tip = rama.atrybuty_podpowiedzi(opis)
        bez = _wstaw_atr(bez, r'(<label class="ust-tile ust-tile-model"[^>]*)>', tip)
        bez = RX_TILE_CHECK.sub(
            f'<span class="ust-tile-check" aria-hidden="true">{ikona("wizard-check", 13, grubosc=3.2)}</span>',
            bez,
            count=1,
        )
        return _dodaj_ikone_i(bez, r'(<span class="ust-model-name">.*?)(</span>)')

    return RX_MODEL_KAFEL.sub(_kafel, html)


def kafle_poziomu_z_tooltipem(html: str) -> str:
    """Przenosi `.ust-poziom-desc` z `ctl.poziom_kafle` do `data-tooltip` na każdym kafelku poziomu."""
    def _kafel(m: re.Match) -> str:
        tag = m.group(1)
        blok = m.group(0)
        mo = RX_POZIOM_OPIS.search(blok)
        if not mo:
            return blok
        opis = unescape(mo.group(1)).strip()
        bez = blok[: mo.start()] + blok[mo.end() :]
        if not opis:
            return bez
        tab = ' tabindex="0"' if tag == "div" else ""
        tip = rama.atrybuty_podpowiedzi(opis) + tab
        bez = _wstaw_atr(bez, rf'(<{tag} class="ust-tile ust-tile-poziom[^"]*"[^>]*)>', tip)
        return _dodaj_ikone_i(bez, r'(<span class="ust-poziom-name">.*?)(</span>)')

    return _zamien_title_na_tooltip(RX_POZIOM_KAFEL.sub(_kafel, html))


def stepper_z_tooltipem(html: str) -> str:
    """Przenosi `<small class="opis ust-opis">` z `ctl.stepper_liczba(..., karta=True)` do `data-tooltip`."""
    m = RX_OPIS.search(html)
    if not m:
        return html
    opis = unescape(m.group(1)).strip()
    bez = html[: m.start()] + html[m.end() :]
    if not opis:
        return bez
    tip = rama.atrybuty_podpowiedzi(opis, kotwica=".ust-step-card-title")
    bez = _wstaw_atr(bez, r'(<div class="card-body ust-step-card"[^>]*)>', tip)
    return _dodaj_ikone_i(bez, r'(<label class="ust-step-card-title"[^>]*>.*?)(</label>)')


def harmonogram_z_tooltipem(html: str) -> str:
    """Przenosi trzy podpisy `.ust-opis` z `ctl.harmonogram_karta` do `data-tooltip` przy odpowiednich nagłówkach."""
    granica = '<div class="ust-harm-godziny"'
    if granica not in html:
        return _zamien_title_na_tooltip(html)
    cz1, cz2 = html.split(granica, 1)
    cz2 = granica + cz2

    # 1. Opis trybu „co X” w części 1 (wewnątrz .ust-harm-co)
    if m_co := RX_OPIS.search(cz1):
        opis_co = unescape(m_co.group(1)).strip()
        cz1 = cz1[: m_co.start()] + cz1[m_co.end() :]
        if opis_co and '<div class="ust-harm-co">' in cz1:
            przed_co, blok_co = cz1.split('<div class="ust-harm-co">', 1)
            tip_co = rama.atrybuty_podpowiedzi(opis_co, kotwica=".ust-model-bar-lbl")
            blok_co = _dodaj_ikone_i(blok_co, r'(<span class="ust-model-bar-lbl">.*?)(</span>)')
            cz1 = f'{przed_co}<div class="ust-harm-co"{tip_co}>{blok_co}'

    # 2. Opis pola godzin (pierwszy .ust-opis w części 2)
    if m_godz := RX_OPIS.search(cz2):
        opis_godz = unescape(m_godz.group(1)).strip()
        cz2 = cz2[: m_godz.start()] + cz2[m_godz.end() :]
        if opis_godz:
            tip_g = rama.atrybuty_podpowiedzi(opis_godz, kotwica=".ust-label")
            cz2 = _wstaw_atr(cz2, r'(<div class="ust-harm-godziny"[^>]*)>', tip_g)
            cz2 = _dodaj_ikone_i(cz2, r'(<label class="form-label ust-label"[^>]*>.*?)(</label>)')

    # 3. Opis wyboru trybu (drugi .ust-opis w części 2 -> przypinamy do .ust-harm-tryb w części 1)
    if m_tryb := RX_OPIS.search(cz2):
        opis_tryb = unescape(m_tryb.group(1)).strip()
        cz2 = cz2[: m_tryb.start()] + cz2[m_tryb.end() :]
        if opis_tryb and '<div class="ust-harm-tryb">' in cz1:
            przed_t, po_t = cz1.split('<div class="ust-harm-tryb">', 1)
            tip_t = rama.atrybuty_podpowiedzi(opis_tryb, kotwica=".ust-model-bar-lbl")
            po_t = _dodaj_ikone_i(po_t, r'(<span class="ust-model-bar-lbl">.*?)(</span>)')
            cz1 = f'{przed_t}<div class="ust-harm-tryb"{tip_t}>{po_t}'

    return _zamien_title_na_tooltip(cz1 + cz2)
