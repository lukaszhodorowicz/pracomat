"""Zdanie panelu o limicie konta modelu na ekranach Automat i Do zrobienia, odświeżane bez przeładowania strony.

Dostawcę i konto czyta na bieżąco z ustawień (modele.toml obok automat.toml), a termin z `stan.db` przez
`automat/limit_konta.py`. Element odpytuje `fragment/limit-konta` co kilka sekund; po terminie zdanie znika samo.
Pełna strona i fragment składają treść tą samą funkcją `wnetrze`.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import limit_konta, logowanie_chatgpt
from automat.konfiguracja import modele_plik

ADRES = "fragment/limit-konta"
CO_S = 5


def _klucz(kon) -> str | None:
    plik = modele_plik.znajdz(katalog_obok=getattr(kon, "katalog", None))
    if not plik:
        return None
    try:
        return modele_plik.wczytaj(plik)["klucz"]
    except modele_plik.BladPlikuModeli:
        return None


def stan(kon) -> tuple[float, str] | None:
    """(termin, dostawca) limitu konta z bieżących ustawień albo None, gdy limitu nie ma lub minął."""
    dostawca = logowanie_chatgpt.dostawca_na_biezaco(kon)
    try:
        termin = limit_konta.termin(dostawca, sciezka=Path(kon["sciezki.stan_db"]).expanduser(), klucz=_klucz(kon))
    except KeyError:
        return None
    return (termin, dostawca) if termin else None


def wnetrze(kon) -> str:
    biezacy = stan(kon)
    if not biezacy:
        return ""
    return (
        '<div class="critical-banner" role="status"><div class="critical-banner-left">'
        f'<h2 class="critical-title">{escape(limit_konta.zdanie(*biezacy))}</h2></div></div>'
    )


def element(kon) -> str:
    """Element do pełnej strony: pusty, gdy limitu nie ma, ale nadal odpytuje, więc zdanie pojawi się samo."""
    return f'<div id="cv-limit-konta" data-odswiez="{ADRES}" data-co="{CO_S}">{wnetrze(kon)}</div>'


def fragment(w) -> dict:
    return {"html": wnetrze(w.kon), "dalej": True}
