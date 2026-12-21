#!/usr/bin/env python3
"""Filtry tytułu, geo, poziomu i treści agregatorów: cienka nakładka na pakiet `czujka/` (tam leży jedyna kopia).

Listy słów i kolejność kontroli (węzły n8n „Agregatory pobierz+filtruj” i „Filtruj nowe agg”, stan 2026-10-08) są teraz w
`czujka/filtry.py`, odsiew po adresie Remote Rocketship w `czujka/zrodla/remoterocketship.py`. Ten plik zachowuje stare
nazwy i podpisy dla `bin/zrodlo-rr.py`, który przekazuje wiersze pod nazwami kolumn Baserow („Job Title”, „Posted”).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from czujka.filtry import asstr, czarna  # noqa: E402, F401
from czujka.filtry import powod_odrzucenia as _powod  # noqa: E402
from czujka.oferta import data_iso, do_ms  # noqa: E402, F401
from czujka.zrodla.remoterocketship import odsiew_slugu as odsiew_slug  # noqa: E402, F401


def powod_odrzucenia(row, it, teraz_ms):
    """Etap 3 filtra dla wiersza pod nazwami kolumn Baserow; zwraca powód odrzucenia albo None."""
    return _powod(row["Job Title"] or "", row["Posted"], it, teraz_ms)
