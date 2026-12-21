"""Opakowanie obcej treści dla kroków potoku: ten sam moduł co `vps/model_obca_tresc.py` (leży obok bramy modelu).

Kroki importują stąd: `opakuj(tekst, zrodlo)` daje tekst w granicach danych z ostrzeżeniem, `REGULA` to zdanie
do zadań, które odwołują się do obcych plików (oferta.md, strony firmy), `w_granicach` służy testom.
"""

from __future__ import annotations

import sys
from pathlib import Path

_VPS = str(Path(__file__).resolve().parents[1] / "vps")
if _VPS not in sys.path:
    sys.path.insert(0, _VPS)

from model_obca_tresc import KONIEC, OSTRZEZENIE, POCZATEK, REGULA, opakuj, w_granicach  # noqa: E402,F401
