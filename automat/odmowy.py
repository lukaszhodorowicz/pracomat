"""Odczekanie po odmowie portalu: plik `odmowy.json` w katalogu stanu tej maszyny (system → do kiedy bieg go nie rusza).

Po wyniku „portal odrzucił połączenie” bieg wysyłki przez `odczekanie_po_odmowie_min` nie przejmuje zadań tego
systemu, żeby nie dobijać się do portalu co pięć minut i nie ryzykować konta. Stan leży obok dziennika biegu,
nie w `stan.db`, bo dotyczy tej maszyny i jej adresu. Uszkodzony plik to brak odczekania (nie blokuje wysyłki).
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

from automat import odmowa_portalu as op
from automat.konfiguracja import system_dla_adresu

DOMYSLNE_MIN = 120


def system_zadania(kon, teczka) -> str | None:
    """Nazwa systemu z `kanal_url` w do-wysylki.json teczki; None, gdy brak pliku, adresu albo systemu w systemy.toml."""
    try:
        d = json.loads((Path(teczka) / "do-wysylki.json").read_text(encoding="utf-8"))
        s = system_dla_adresu(kon.systemy, d.get("kanal_url") or "")
    except (OSError, ValueError, AttributeError):
        return None
    return s.nazwa if s else None


class Odmowy:
    """Plik JSON `{system: czas_konca (sekundy epoki)}`; zegar wstrzykiwany w testach."""

    def __init__(self, plik, zegar=time.time):
        self.plik, self.zegar = Path(plik), zegar

    def _wczytaj(self) -> dict:
        try:
            dane = json.loads(self.plik.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return (
            {k: float(v) for k, v in dane.items() if isinstance(v, (int, float))}
            if isinstance(dane, dict)
            else {}
        )

    def zapisz(self, system: str, minuty: int) -> None:
        """Wstrzymuje system na `minuty` minut od teraz (0 = bez odczekania)."""
        if minuty <= 0:
            return
        dane = self._wczytaj()
        dane[system] = self.zegar() + minuty * 60
        self.plik.parent.mkdir(parents=True, exist_ok=True)
        self.plik.write_text(
            json.dumps(dane, indent=1, ensure_ascii=False), encoding="utf-8"
        )

    def pozostalo_min(self, system: str) -> int:
        """Ile minut (w górę) zostało do końca odczekania; 0 = system wolny."""
        zostalo = self._wczytaj().get(system, 0) - self.zegar()
        return math.ceil(zostalo / 60) if zostalo > 0 else 0

    @staticmethod
    def po_odmowie(powod: str) -> bool:
        """Czy powód wyniku mówi, że portal odrzucił połączenie (także po przedrostku „po kliknięciu wysyłki: ”)."""
        return op.PREFIKS in str(powod)
