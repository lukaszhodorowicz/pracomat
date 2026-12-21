"""Wspólne drobiazgi odświeżania fragmentów panelu bez przeładowania strony (atrybuty elementu, znacznik skryptu, treść skryptu).

Żadna strona nie ma `<meta http-equiv="refresh">`: przeładowanie kasowało niezapisane zmiany w formularzach. Zamiast tego
element z `data-odswiez` odświeża tylko siebie (`panel_odswiez.js`, adresy fragmentów w `odswiez_trasy.py`).
Moduł nie importuje niczego z panelu, żeby obie ramy i strona oferty mogły z niego korzystać bez pętli importów.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

SKRYPT = "\n".join(
    (Path(__file__).parent / nazwa).read_text(encoding="utf-8")
    for nazwa in (
        "panel_odswiez.js",
        "panel_agent_oferty.js",
        "panel_podpowiedzi.js",
        "panel_baza.js",
        "panel_zbiorcze.js",
        "panel_ponow_triaz.js",
        "panel_wymogi_uzup.js",
    )
)
ADRES_SKRYPTU = "panel.js"
ZNACZNIK_SKRYPTU = f'<script src="{ADRES_SKRYPTU}" defer></script>'
CO_PASEK = 60  # sekundy między odświeżeniami paska stanu cyklu
CO_POSTEP = 2  # domyślny odstęp (s) między odświeżeniami postępu pisania CV


def co_postep(kon) -> int:
    """Odstęp odświeżania postępu pisania CV (s) z `[strona] co_postep_s` w automat.toml (na bieżąco) albo `CO_POSTEP`."""
    from automat import ustawienia_schemat as us  # noqa: PLC0415 — bez pętli importów na poziomie modułu

    val = None
    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])
        val = (dane.get("strona") or {}).get("co_postep_s")
    except (us.BladPliku, AttributeError, TypeError, KeyError):
        pass
    if val is None:
        try:
            val = (kon.dane.get("strona") or {}).get("co_postep_s")
        except (AttributeError, TypeError):
            val = None
    if isinstance(val, int) and not isinstance(val, bool) and 1 <= val <= 60:
        return val
    return CO_POSTEP


def atrybuty(adres: str, co: int) -> str:
    """Atrybuty elementu odświeżającego się samego co `co` sekund z adresu względnego `adres` (ze spacją na początku)."""
    return f' data-odswiez="{escape(adres, quote=True)}" data-co="{int(co)}"'


def atrybuty_stanu(tab: int, wiersz: int, rodzaj: str) -> str:
    """Atrybuty elementu, którego wnętrze `panel_odswiez.js` podmienia wpisem `stan[rodzaj]` z odpowiedzi fragmentu postępu."""
    return f' data-stan-oferty="{int(tab)}/{int(wiersz)}" data-stan-rodzaj="{escape(rodzaj, quote=True)}"'


def stan_zywy(tab: int, wiersz: int, rodzaj: str, html: str, tag: str = "span") -> str:
    """Opakowanie znaczka stanu poza `#postep`, odświeżane razem z postępem (także po zakończeniu biegu); nie zmienia układu."""
    return f'<{tag} style="display:contents"{atrybuty_stanu(tab, wiersz, rodzaj)}>{html}</{tag}>'


def z_skryptem(html: str) -> str:
    """Strona ze wspólnym `panel.js` w `<head>` (odświeżanie fragmentów, akcje POST/GET bez przeładowania i kontrolki)."""
    if ZNACZNIK_SKRYPTU in html or "</head>" not in html:
        return html
    return html.replace("</head>", ZNACZNIK_SKRYPTU + "</head>", 1)
