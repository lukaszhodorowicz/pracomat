"""Jedno liczenie `GET /api/agent/czeka` naraz w panelu.

Panel (`ThreadingHTTPServer`) liczy każde zapytanie w osobnym wątku do końca, także porzucone przez
klienta po przekroczeniu limitu czasu. Kilka sesji agenta z kanałem naraz mnożyło więc ciężkie liczenie
`czeka` i zatykało panel (zdarzenie 9.12.2026, P-9258). Tutaj:

- zapytanie o ten sam wynik (ta sama konfiguracja i ten sam agent), które trafi na trwające liczenie,
  nie liczy drugi raz, tylko czeka na wynik trwającego i dostaje ten sam wynik;
- liczenia o różne wyniki (inni agenci) idą po kolei, nigdy równolegle.

Tę samą zasadę stosuje klient MCP (`mcp_agenta_klient`): kanał nie wysyła nowego `czeka`, dopóki
poprzednie trwa (do odpowiedzi albo do limitu czasu klienta).
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Hashable


class _Liczenie:
    """Jedno trwające liczenie i wynik dzielony przez wszystkich czekających."""

    def __init__(self) -> None:
        self.gotowe = threading.Event()
        self.wynik: Any = None
        self.blad: BaseException | None = None


class JednoNaraz:
    """Najwyżej jedno liczenie naraz; równoległe wywołania z tym samym kluczem dzielą jeden wynik."""

    def __init__(self) -> None:
        self._zamek_mapy = threading.Lock()
        self._zamek_liczenia = threading.Lock()
        self._trwajace: dict[Hashable, _Liczenie] = {}

    def wynik(self, klucz: Hashable, licz: Callable[[], Any]) -> Any:
        """Zwraca wynik `licz()`; kto trafi na trwające liczenie z tym kluczem, czeka na jego wynik."""
        with self._zamek_mapy:
            biezace = self._trwajace.get(klucz)
            prowadze = biezace is None
            if prowadze:
                biezace = self._trwajace[klucz] = _Liczenie()
        if not prowadze:
            biezace.gotowe.wait()
        else:
            try:
                with self._zamek_liczenia:
                    biezace.wynik = licz()
            except BaseException as e:  # noqa: BLE001 — błąd trafia do wszystkich czekających
                biezace.blad = e
            finally:
                with self._zamek_mapy:
                    self._trwajace.pop(klucz, None)
                biezace.gotowe.set()
        if biezace.blad is not None:
            raise biezace.blad
        return biezace.wynik

    def trwa(self) -> int:
        """Liczba trwających liczeń (do testów i diagnostyki)."""
        with self._zamek_mapy:
            return len(self._trwajace)


PANEL = JednoNaraz()


def wspolny_wynik(klucz: Hashable, licz: Callable[[], Any]) -> Any:
    """Wspólne liczenie `czeka` w panelu (jedna instancja na proces panelu)."""
    return PANEL.wynik(klucz, licz)
