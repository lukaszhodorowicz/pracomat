"""Testy nie zależą od obciążenia ani wolnej pamięci serwera, na którym biegną (cv-match-237).

Odczyty bezpiecznika podmienia `tests/conftest.py`; bez tego kroki cyklu na zajętym serwerze kończą się
„czeka: serwer zajęty” i testy padają bez zmiany w kodzie.
"""

import importlib

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium

# Progi, których prawdziwy serwer nie spełni: przechodzą tylko na odczytach podmienionych w conftest.
PROGI_NIE_DO_SPELNIENIA = {"min_wolna_pamiec_mb": 900_000_000, "max_obciazenie": 1e-9}


@pytest.mark.parametrize(
    "modul",
    [
        "automat.potok",
        "automat.cykl_czekanie",
        "odsiew.wymogi_uruchom",
        "odsiew.ocena_uruchom",
        "odsiew.ocena_uruchom_ponowne",
    ],
)
def test_krok_z_bezpiecznikiem_nie_widzi_prawdziwego_obciazenia_serwera(modul):
    assert importlib.import_module(modul).bezpiecznik.sprawdz(PROGI_NIE_DO_SPELNIENIA) == ""


def test_start_chrome_nie_widzi_prawdziwej_pamieci_serwera():
    from automat import chrome_start

    assert chrome_start.bezpiecznik.wolna_pamiec_mb() >= PROGI_NIE_DO_SPELNIENIA["min_wolna_pamiec_mb"]
