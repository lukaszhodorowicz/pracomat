"""Data publikacji ogłoszenia (pole `posted` z portalu) w tabeli ofert i w nagłówku oferty.

`posted` bywa samym dniem (`RRRR-MM-DD`) albo chwilą z godziną (ISO 8601); dzień pokazujemy
jako „16 gru”, chwilę jako „16 gru, 09:30” w strefie Europe/Warsaw. Puste albo nieczytelne
pole daje kreskę „—”. Sortowanie i filtry dalej korzystają z `pobrano`.
"""

from __future__ import annotations

import datetime
import re
from html import escape

from automat.ikony import ikona
from automat.strona_cykl import MIESIACE_SKROT, skrot_czasu

BRAK = "—"
_SAM_DZIEN = re.compile(r"\d{4}-\d{2}-\d{2}")


def opis(posted: object) -> str:
    """„16 gru”, „16 gru, 09:30” albo „—”, gdy pole jest puste lub nieczytelne."""
    txt = str(posted or "").strip()
    if not txt:
        return BRAK
    if _SAM_DZIEN.fullmatch(txt):
        try:
            d = datetime.date.fromisoformat(txt)
        except ValueError:
            return BRAK
        return f"{d.day} {MIESIACE_SKROT[d.month - 1]}"
    if len(txt) <= 10:
        return BRAK
    return skrot_czasu(txt) or BRAK


def linia_tabeli(o: dict) -> str:
    """Druga, mniejsza linia komórki „Znaleziona”: „opubl. 16 gru”."""
    return f'<span class="date-sub">opubl. {escape(opis(o.get("posted")))}</span>'


def komorka_naglowka(o: dict) -> str:
    """Pole „Opublikowana” w pasku metadanych nagłówka oferty, w wyglądzie pola „Znaleziona”."""
    return (
        '<div class="meta-cell">'
        f'<span class="meta-icon" aria-hidden="true">{ikona("calendar", 14)}</span>'
        '<div class="meta-text"><span class="meta-label">Opublikowana</span>'
        f'<span class="meta-val muted tabular">{escape(opis(o.get("posted")))}</span></div></div>'
    )
