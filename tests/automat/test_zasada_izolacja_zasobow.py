"""Zasada z AGENTS.md (Lekcje z odrzuceń, Testy): odczyty zasobów serwera podmienione, progi sprawdzane naprawdę.

Testy zależne od zasobów serwera podmieniają odczyty obciążenia i wolnej pamięci (`tests/conftest.py`),
a bezpiecznik dalej porównuje je z progami własnym kodem. Przeciążenie symulują progi, których żaden
prawdziwy serwer nie spełnia: zwykły scenariusz musi mimo to wystartować. Test z jawnie podanymi
odczytami (argumenty, własny plik meminfo, podmieniony `os.getloadavg`) musi dostać odmowę startu.
"""

from __future__ import annotations

import importlib
import os

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import bezpiecznik
from automat.konfiguracja import POTOK_DOMYSLNE

# Uchwycone przy imporcie modułu, zanim fixture z conftest podmieni odczyt.
_PRAWDZIWE_GETLOADAVG = os.getloadavg

# Przeciążenie i brak pamięci względem progów: prawdziwy serwer nigdy ich nie spełni.
PROGI_PRZECIAZENIA = {"min_wolna_pamiec_mb": 900_000_000, "max_obciazenie": 1e-9}
# Odczyty serwera zajętego ponad domyślne progi z ustawień.
OBCIAZENIE_DUZE = 170.0
PAMIEC_MALA_MB = 1

MODULY_Z_BEZPIECZNIKIEM = (
    "automat.bezpiecznik",
    "automat.potok",
    "automat.cykl_czekanie",
    "odsiew.wymogi_uruchom",
    "odsiew.ocena_uruchom",
    "odsiew.ocena_uruchom_ponowne",
)


def _bezpiecznik(modul: str):
    m = importlib.import_module(modul)
    return m if modul == "automat.bezpiecznik" else m.bezpiecznik


@pytest.mark.parametrize("modul", MODULY_Z_BEZPIECZNIKIEM)
def test_zwykly_scenariusz_startuje_przy_symulowanym_przeciazeniu(modul):
    assert _bezpiecznik(modul).sprawdz(PROGI_PRZECIAZENIA) == ""


def test_podmienione_sa_odczyty_a_nie_sprawdzanie_progow():
    assert os.getloadavg is not _PRAWDZIWE_GETLOADAVG, "odczyt obciążenia nie jest podmieniony w testach"
    assert bezpiecznik.wolna_pamiec_mb() >= PROGI_PRZECIAZENIA["min_wolna_pamiec_mb"]
    kod = bezpiecznik.sprawdz.__code__
    assert kod.co_filename.endswith(os.path.join("automat", "bezpiecznik.py")), (
        "bezpiecznik.sprawdz podmieniony: testy muszą podmieniać odczyty, nie logikę progów"
    )
    assert bezpiecznik.obciazenie.__code__.co_filename == kod.co_filename


@pytest.mark.parametrize(
    "pamiec, load, oczekiwane",
    [
        (PAMIEC_MALA_MB, OBCIAZENIE_DUZE, ("wolna pamięć 1 MB", "obciążenie 170.0")),
        (PAMIEC_MALA_MB, 0.0, ("wolna pamięć 1 MB",)),
        (10**9, OBCIAZENIE_DUZE, ("obciążenie 170.0",)),
    ],
)
def test_jawne_odczyty_argumentami_daja_odmowe_startu(pamiec, load, oczekiwane):
    powod = bezpiecznik.sprawdz(POTOK_DOMYSLNE, pamiec=pamiec, load=load)
    assert powod.startswith("czeka: serwer zajęty")
    for fragment in oczekiwane:
        assert fragment in powod


def test_jawny_plik_meminfo_daje_odmowe_startu(tmp_path):
    plik = tmp_path / "meminfo"
    plik.write_text(f"MemTotal: 8000000 kB\nMemAvailable: {PAMIEC_MALA_MB * 1024} kB\n", encoding="ascii")
    pamiec = bezpiecznik.wolna_pamiec_mb(plik)
    assert pamiec == PAMIEC_MALA_MB
    assert "wolna pamięć 1 MB" in bezpiecznik.sprawdz(POTOK_DOMYSLNE, pamiec=pamiec, load=0.0)


def test_jawnie_podmienione_obciazenie_systemu_daje_odmowe_startu(monkeypatch):
    monkeypatch.setattr(os, "getloadavg", lambda: (OBCIAZENIE_DUZE, 0.0, 0.0))
    assert "obciążenie 170.0" in bezpiecznik.sprawdz(POTOK_DOMYSLNE)
