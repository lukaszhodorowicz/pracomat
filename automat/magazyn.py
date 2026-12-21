"""Wybór wejścia magazynu ofert: `Magazyn(kon, ...)` zwraca SQLite (domyślnie) albo Baserow wg pola `magazyn` w konfiguracji.

Cienka warstwa: logika leży w magazyn_sqlite.py i magazyn_baserow.py, wspólny interfejs, wyjątki
i bramka zapisu statusu (`sprawdz_zapis`) w magazyn_wspolne.py. Reszta automatu importuje stąd
nazwy jak dotąd (`Magazyn`, `OdmowaZapisu`, `BladMagazynu`, `ZRODLO_*`).
"""

from __future__ import annotations

from automat.magazyn_wspolne import (
    ZRODLO_STRONA,
    ZRODLO_WYSYLKA,
    BazaMagazynu,
    BladMagazynu,
    OdmowaZapisu,
    sprawdz_zapis,
)

__all__ = [
    "ZRODLO_STRONA",
    "ZRODLO_WYSYLKA",
    "BazaMagazynu",
    "BladMagazynu",
    "Magazyn",
    "OdmowaZapisu",
    "sprawdz_zapis",
]


def Magazyn(kon, tylko_odczyt: bool = False, otworz=None) -> BazaMagazynu:
    """Wejście magazynu z konfiguracji; `otworz` (atrapa HTTP) dotyczy tylko Baserow i służy testom."""
    if kon.dane["magazyn"] == "baserow":
        from automat.magazyn_baserow import MagazynBaserow  # noqa: PLC0415 — Baserow tylko na żądanie

        return MagazynBaserow(kon, tylko_odczyt=tylko_odczyt, otworz=otworz)
    from automat.magazyn_sqlite import MagazynSqlite  # noqa: PLC0415

    return MagazynSqlite(kon, tylko_odczyt=tylko_odczyt)
