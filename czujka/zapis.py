"""Zapis nowych ofert do magazynu automatu (SQLite albo Baserow) i wybór nowych względem znanych kluczy.

Czujka nie zna formatu magazynu: woła `dodaj_oferty` z `automat.magazyn`, który pilnuje dubli i pustego statusu
aplikacji (statusy zapisuje tylko bramka). Oferta dostaje `zrodlo = "czujka:<portal>"`, żeby było widać, skąd przyszła.
`SesjaZapisu` obsługuje zapis na bieżąco po każdym portalu i frazie LinkedIna pod wspólną blokadą zbioru znanych kluczy:
najpierw zapis ofert do magazynu, dopiero po sukcesie dopisanie kluczy, znaczników fraz i zapis `czujka-stan.json`.
"""

from __future__ import annotations

import threading
from pathlib import Path

from czujka import stan as modul_stanu
from czujka.oferta import klucz
from czujka.slad_etapu import zapis


def wybierz_nowe(wyniki: list, znane: set) -> None:
    """Uzupełnia `wynik.nowe`: oferty, których klucza nie ma w `znane` (także między portalami w tym biegu); `znane` rośnie."""
    for w in wyniki:
        w.nowe = []
        for o in w.oferty:
            k = klucz(o)
            if not k or k in znane:
                continue
            znane.add(k)
            w.nowe.append(o)


def zapisz_paczke(magazyn, tabela: int, portal: str, oferty: list) -> int:
    """Dopisuje paczkę nowych ofert jednego portalu do jego tabeli; zwraca liczbę dopisanych wierszy."""
    if not oferty:
        return 0
    paczka = [{**o, "opis": (o.get("opis") or ""), "zrodlo": f"czujka:{portal}"} for o in oferty]
    return zapis(magazyn, tabela, paczka)


def zapisz(magazyn, wyniki: list) -> dict:
    """Dopisuje nowe oferty każdego portalu do jego tabeli; pomija portale wstrzymane. Zwraca {portal: liczba dopisanych}."""
    dopisane = {}
    for w in wyniki:
        if w.wstrzymany or not w.nowe:
            continue
        dopisane[w.portal] = zapisz_paczke(magazyn, w.tabela, w.portal, w.nowe)
    return dopisane


class ZnaneKlucze:
    """Wspólny, chroniony zbiór znanych kluczy współdzielony między wątkami pobierania i zapisu."""

    def __init__(self, bazowe: set, blokada: threading.RLock | None = None):
        self._zbior = bazowe
        self._blokada = blokada or threading.RLock()

    def __contains__(self, wartosc) -> bool:
        with self._blokada:
            return wartosc in self._zbior

    def __len__(self) -> int:
        with self._blokada:
            return len(self._zbior)

    def __iter__(self):
        with self._blokada:
            return iter(list(self._zbior))

    def wybierz(self, oferty: list) -> list:
        """Zwraca oferty spoza zbioru (bez powtórek wewnątrz paczki); nie zmienia zbioru."""
        with self._blokada:
            widziane: set = set()
            nowe = []
            for o in oferty:
                k = klucz(o)
                if not k or k in self._zbior or k in widziane:
                    continue
                widziane.add(k)
                nowe.append(o)
            return nowe

    def dopisz(self, oferty: list) -> None:
        with self._blokada:
            for o in oferty:
                k = klucz(o)
                if k:
                    self._zbior.add(k)


class SesjaZapisu:
    """Zapis na bieżąco: magazyn -> zbiór znanych -> znacznik i stan (dopiero po udanym zapisie ofert)."""

    def __init__(self, magazyn, znane: ZnaneKlucze, stan: dict, plik_stanu: Path | None, *, po_zapisie_porcji=None):
        self.magazyn = magazyn
        self.znane = znane
        self.stan = stan
        self.plik_stanu = plik_stanu
        self.po_zapisie_porcji = po_zapisie_porcji
        self.dopisane: dict[str, int] = {}

    def zapisz_porcje(self, w, oferty: list, po_zapisie=None) -> int:
        """Dopisuje nowe oferty z `oferty`; dopiero po sukcesie aktualizuje `znane`, woła `po_zapisie` i zapisuje `stan`."""
        with self.znane._blokada:
            nowe = self.znane.wybierz(oferty)
            ile = 0
            if nowe:
                ile = zapisz_paczke(self.magazyn, w.tabela, w.portal, nowe)
                self.znane.dopisz(nowe)
                w.nowe.extend(nowe)
                self.dopisane[w.portal] = self.dopisane.get(w.portal, 0) + ile
            if po_zapisie is not None:
                zmieniono = po_zapisie()
                if zmieniono and self.plik_stanu is not None:
                    modul_stanu.zapisz(self.plik_stanu, self.stan)
        if ile and self.po_zapisie_porcji is not None:
            self.po_zapisie_porcji(w.tabela, w.portal, ile)
        return ile
