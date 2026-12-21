"""Czekanie kroku równoległego cyklu na zajęty serwer: bez limitu, ze sprawdzeniem co 30 s (D-2026-12-15-11).

Cykl trwa wiele godzin, więc chwila powyżej progu bezpiecznika nie może skończyć kroku. Kroki uruchamiane osobno
i „Oceń ponownie” wołają `bezpiecznik.sprawdz` same i dalej kończą się od razu z powodem.
"""

from __future__ import annotations

import re

from automat import bezpiecznik, konfiguracja
from odsiew import log

CO_ILE_S = 30
PRZERWANY = "cykl przerwany"


class CzekanieNaSerwer:
    """Wywołanie wraca pustym tekstem, gdy serwer jest wolny, albo powodem, gdy cykl jest przerywany."""

    def __init__(self, koord, krok: str, kon):
        self._koord, self._krok, self._kon = koord, krok, kon
        self.czekal_s = 0.0
        self.wstrzymana: tuple[int, int] | None = None

    def kolejnosc(self, cele: list) -> list:
        """Oferta, przed którą krok czekał, idzie pierwsza (o ile w tym czasie nie wypadła z kolejki)."""
        return sorted(cele, key=lambda c: (c[0], c[1]["id"]) != self.wstrzymana) if self.wstrzymana else cele

    def __call__(self, oferta: tuple[int, int] | None = None) -> str:
        """Czeka na wolny serwer; po czekaniu `wstrzymana` = `oferta`, bo jej wiersz trzeba odczytać na nowo."""
        self.wstrzymana = None
        potok = self._kon.dane.get("potok", konfiguracja.POTOK_DOMYSLNE)
        start, czekal = self._koord.zegar(), False
        try:
            while not self._koord.przerwany():
                powod = bezpiecznik.sprawdz(potok)
                if not powod:
                    return ""
                powod = re.sub(r"(\d)\.(\d)", r"\1,\2", powod)
                self._koord.ustaw_czekanie(self._krok, powod)
                if not czekal:
                    log(f"[{self._krok}] {powod}")
                czekal, self.wstrzymana = True, oferta
                self._koord.odczekaj(CO_ILE_S)
            return PRZERWANY
        finally:
            if czekal:
                czas = max(0.0, self._koord.zegar() - start)
                self.czekal_s += czas
                self._koord.ustaw_czekanie(self._krok, "")
                log(f"[{self._krok}] koniec czekania na serwer po {round(czas)} s")
