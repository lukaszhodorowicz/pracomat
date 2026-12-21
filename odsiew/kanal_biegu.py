"""Szukanie adresu w pełnym odsiewie i ponownym triażu tak samo jak w kroku kanału (D-2026-12-16-07, zasada 3).

Zwiad dostaje pamięć tablic firm (a przez nią zamek firmy), grupa i czas wyniku trafiają do podsumowania biegu
w Dzienniku, a spór o adres (`spor_kanalu`) czeka w zbiorze biegu, aż wpis „do potwierdzenia” trafi do magazynu,
i dopiero wtedy staje się pytaniem z przyciskami (`automat/spor_kanalu.py`). Bieg na sucho nie zapisuje pamięci
ani pytań.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from automat import pamiec_tablic, spor_kanalu, zwiad_pamieci
from odsiew import kopie_wyniki, log, ustawienia as ust
from odsiew.ustawienia import brama_modelu


@dataclass
class Zbior:
    """Wyniki szukania adresu w jednym biegu: grupy z czasem i spory czekające na zapis wpisu."""

    metryki: dict = field(default_factory=dict)
    spory: dict = field(default_factory=dict)  # id oferty -> dowody sporu


_ZBIOR: ContextVar[Zbior | None] = ContextVar("kanal_biegu", default=None)
_WCZYTANE: dict = {}  # plik automat.toml obok odsiew.toml -> konfiguracja (bez zmiany `ust.KON_AUTOMATU`)


@contextmanager
def zbieraj(zbior: Zbior | None = None):
    """Zbiór biegu dla wszystkich ofert szukanych w tym bloku."""
    token = _ZBIOR.set(zbior if zbior is not None else Zbior())
    try:
        yield _ZBIOR.get()
    finally:
        _ZBIOR.reset(token)


def kon_automatu():
    """Konfiguracja automatu biegu: wczytana przez `--config-automatu` albo plik automat.toml obok odsiew.toml."""
    kon = ust.KON_AUTOMATU
    if not isinstance(kon, (str, Path)):
        return kon
    if str(kon) not in _WCZYTANE:
        from automat import konfiguracja

        try:
            _WCZYTANE[str(kon)] = konfiguracja.wczytaj(str(kon)) if Path(kon).is_file() else None
        except Exception as e:  # noqa: BLE001 — bez konfiguracji szukanie działa bez pamięci i pytań
            log(f"[kanał] konfiguracja automatu nieczytelna ({type(e).__name__}): szukanie bez pamięci tablic")
            _WCZYTANE[str(kon)] = None
    return _WCZYTANE[str(kon)]


def stan_db(na_sucho: bool):
    """Baza pamięci tablic z konfiguracji automatu; na sucho i bez konfiguracji pamięć jest wyłączona."""
    return None if na_sucho else kopie_wyniki.sciezka_stan_db(kon_automatu())


def szukaj(o: dict, recon, *, na_sucho: bool = False) -> dict | None:
    """Wynik `recon(o)` z pamięcią tablic; grupa, czas i spór trafiają do bieżącego zbioru biegu."""
    zbior = _ZBIOR.get()
    t0 = time.monotonic()
    try:
        with pamiec_tablic.uzyj(stan_db(na_sucho)):
            k = recon(o)
    except brama_modelu.BladModelu:
        if zbior is not None:
            zwiad_pamieci.dolicz(zbior.metryki, None, time.monotonic() - t0)
        raise
    if zbior is not None:
        zwiad_pamieci.dolicz(zbior.metryki, k, time.monotonic() - t0)
        if k and k.get("spor_kanalu") and not na_sucho:
            zbior.spory[o["id"]] = k["spor_kanalu"]
    return k


def zglos_spor(tab: int, wiersz: dict, *, kon=None, stan=None) -> bool:
    """Po zapisie wpisu oferty: pytanie z przyciskami o sporny adres zebrany w tym biegu (raz na ofertę).

    Z otwartym `stan` (ponowny triaż po pytaniu o tryb) pytanie powstaje w tej samej bazie stanu.
    """
    zbior = _ZBIOR.get()
    spor = zbior.spory.pop(wiersz.get("id"), None) if zbior is not None else None
    if not spor:
        return False
    kon = kon if kon is not None else kon_automatu()
    if kon is None:
        log(f"[kanał] tab {tab} #{wiersz.get('id')}: pytanie o sporny adres nie powstało (brak konfiguracji automatu)")
        return False
    if stan is not None:
        return spor_kanalu.zglos(kon, stan, {**wiersz, "tab": tab}, spor)
    return spor_kanalu.zglos_z_cyklu(kon, tab, wiersz, spor)


def opis() -> str:
    """Zdanie do Dziennika: adresy z pamięci, ze skryptu, od ChatGPT i bez wyniku wraz z czasem."""
    zbior = _ZBIOR.get()
    return zwiad_pamieci.opis(zbior.metryki) if zbior is not None else ""


def metryki():
    """Kopia liczników zakończonego zadania."""
    zbior = _ZBIOR.get()
    return dict(zbior.metryki) if zbior else {}


def dolicz_metryki(wynik):
    """Łączy liczniki osobnych ofert w wątku etapu."""
    zbior = _ZBIOR.get()
    if zbior is not None:
        for klucz, wartosc in wynik.items():
            zbior.metryki[klucz] = zbior.metryki.get(klucz, 0) + wartosc
