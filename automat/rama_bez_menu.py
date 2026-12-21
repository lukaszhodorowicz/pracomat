"""Skupiona rama stron bez menu bocznego i paska górnego (np. kreator pierwszego uruchomienia `/start*`).

Wydzielona z `rama.py` ze względu na limit 300 linii. Zachowuje ten sam dokument bazowy: `wyglad.css`,
opcjonalny `arkusz_ekranu`, lokalne czcionki, `id="cv-main"` dla podmiany fragmentów
(`serwer_fragmenty.py`), domek pływających podpowiedzi (`#floatingTooltip`) oraz skrypt `panel.js`.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat.ikony import ikona
from automat.odswiez import z_skryptem

CSS = (Path(__file__).parent / "rama_bez_menu.css").read_text(encoding="utf-8")


def naglowek(
    nazwa: str, ikona_marki: str, podtytul: str = "Pierwsza konfiguracja", czas_zapisu: str = ""
) -> str:
    """Nagłówek skupionej ramy z makiety `kreator.html`: marka, plakietka autozapisu i „Pomiń konfigurację”."""
    pod = (
        f'<span class="brand-sep" aria-hidden="true">·</span><span class="brand-sub">{escape(podtytul)}</span>'
        if podtytul
        else ""
    )
    czas = f' · <strong class="tabular">{escape(czas_zapisu)}</strong>' if czas_zapisu else ""
    autozapis = (
        '<div class="autosave-pill" id="headerAutosavePill" role="status" aria-live="polite">'
        '<span class="status-dot-sm" aria-hidden="true"></span>'
        f"<span>Zapisano automatycznie{czas}</span></div>"
    )
    return (
        '<header class="onboarding-header">'
        '<div class="brand-lockup">'
        f'<a class="brand-mark" href="./" aria-label="{escape(nazwa, quote=True)}">{ikona_marki}</a>'
        '<div class="brand-text-group">'
        f'<span class="brand-name">{escape(nazwa)}</span>{pod}'
        "</div></div>"
        '<div class="header-actions">'
        f"{autozapis}"
        '<a class="cv-btn-ghost" href="oferty">Pomiń konfigurację</a>'
        "</div></header>"
    )


def strona(
    tytul: str,
    tresc: str,
    token: str,
    *,
    dodatkowy_css: str = "",
    ikony_sprite: str = "",
    arkusz_ekranu: str = "",
    czas_zapisu: str = "",
) -> str:
    """Składa pełny dokument HTML w skupionej ramie bez menu bocznego i bez paska górnego."""
    from automat import rama

    link_ekranu = f'<link rel="stylesheet" href="{escape(arkusz_ekranu, quote=True)}">' if arkusz_ekranu else ""
    bloki_css = [CSS]
    if dodatkowy_css:
        bloki_css.append(dodatkowy_css)
    if rama.TELEFON_CSS:
        bloki_css.append(rama.TELEFON_CSS)
    style = f"<style>{'\n'.join(bloki_css)}</style>"
    return z_skryptem(
        '<!doctype html><html lang="pl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<base href="/{escape(token, quote=True)}/"><title>{escape(rama.NAZWA)} · {escape(tytul)}</title>'
        f'<link rel="stylesheet" href="{rama.ADRES_WYGLAD}">{link_ekranu}'
        f"{style}</head><body>{ikony_sprite}"
        '<div class="onboarding-shell">'
        f"{naglowek(rama.NAZWA, ikona('wizard-brand', 21, grubosc=2.4), czas_zapisu=czas_zapisu)}"
        f'<main class="onboarding-canvas" id="cv-main">{tresc}</main>'
        "</div>"
        f"{rama.DOMEK_PODPOWIEDZI}</body></html>\n"
    )
