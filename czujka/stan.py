"""Stan trwały czujki w jednym pliku JSON: czasy przejrzenia każdej frazy LinkedIna (`linkedin.grupy.<grupa>.frazy`) i licznik biegów bez nowych ofert.

Zapis przez plik tymczasowy i `os.replace`, więc przerwany zapis nie zostawia pół pliku; nieczytelny albo brakujący plik to
stan pusty (frazy LinkedIna zaczynają od zasiewu krótkim oknem, `okno_zasiew_s`). Stary zapis z samym `ostatni_sukces` grupy wczytuje się bez zmian.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def wczytaj(plik: Path) -> dict:
    try:
        dane = json.loads(Path(plik).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dane if isinstance(dane, dict) else {}


def zapisz(plik: Path, stan: dict) -> None:
    plik = Path(plik)
    plik.parent.mkdir(parents=True, exist_ok=True)
    tmp = plik.with_name(plik.name + ".tmp")
    tmp.write_text(json.dumps(stan, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, plik)
