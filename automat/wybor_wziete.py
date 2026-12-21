"""Oferty przekazane do pisania w trakcie cyklu: widok stanu sprzed pisania dla wyboru i plik dla wyboru końcowego.

Wybór po zakończeniu ocen ma dać tę samą kolejkę i te same powody, jakie dałby wybór uruchomiony raz na końcu.
Dlatego oferta, której CV już powstaje albo powstało w tym cyklu, wchodzi do niego z danymi z chwili przekazania,
a jej teczka, stan i wpis w dzienniku są przed nim ukryte (inaczej bliźniak dostałby powód „CV już napisane”).
"""

from __future__ import annotations

import json
from pathlib import Path


class StanSprzedPisania:
    """Nakładka na `Stan` (tylko odczyt): bez ofert wziętych w tym cyklu; reszta metod idzie wprost do `Stan`."""

    def __init__(self, stan, wziete):
        self._stan, self._wziete = stan, wziete

    def stany(self) -> dict:
        return {klucz: s for klucz, s in self._stan.stany().items() if klucz not in self._wziete}

    def wziete_dzis(self, dzis: str, *, pomin=()) -> int:
        return self._stan.wziete_dzis(dzis, pomin={*pomin, *self._wziete})

    def wszystkie_aplikacje(self) -> list[dict]:
        return self._bez_wzietych(self._stan.wszystkie_aplikacje())

    def ostatnie_przejscia_miedzy(self, z_stanu: str, do_stanu: str) -> list[dict]:
        return self._bez_wzietych(self._stan.ostatnie_przejscia_miedzy(z_stanu, do_stanu))

    def _bez_wzietych(self, wiersze) -> list[dict]:
        return [w for w in wiersze if (w["tab"], w["wiersz"]) not in self._wziete]

    def __getattr__(self, nazwa: str):
        return getattr(self._stan, nazwa)


def dolacz(oferty: list, wziete: dict) -> list:
    """Oferty z magazynu, w których wzięte mają dane z chwili przekazania, także gdy pisanie zapisało im już status."""
    if not wziete:
        return oferty
    reszta = [o for o in oferty if (o["tab"], o["id"]) not in wziete]
    return sorted([*reszta, *wziete.values()], key=lambda o: (o["tab"], o["id"]))


def zapisz(plik: Path, wziete: dict) -> None:
    plik.write_text(json.dumps(list(wziete.values()), ensure_ascii=False), encoding="utf-8")


def odczytaj(plik: str | Path | None) -> dict:
    """{(tab, id): oferta} z pliku cyklu; bez pliku pusto."""
    if not plik:
        return {}
    return {(o["tab"], o["id"]): o for o in json.loads(Path(plik).read_text(encoding="utf-8"))}
