"""Sprawdzenie zmienionego pliku tym samym czytnikiem, którego używa program (automat, czujka, modele) przed zapisem.

Gdy plik był błędny już przed zmianą, nie oceniamy go (inaczej jeden stary błąd blokowałby każdą poprawkę).
Pliki kandydata, odsiewu i wysyłki: tylko schemat; odsiew kończy się błędem dopiero przy starcie, więc pełne sprawdzenie
zrobi następny cykl i będzie widoczne w dzienniku.
"""

from __future__ import annotations

import copy
import tempfile
from pathlib import Path


def _blad(e: Exception) -> str:
    return f"ustawienia nie przeszły sprawdzenia programu: {e}"


def sprawdz(litera: str, stare: dict, nowe: dict, tekst: str) -> None:
    """Rzuca `BladZapisu`, gdy czytnik programu odrzuci nowe dane, a stare przyjmował."""
    from automat.ustawienia_zapis import BladZapisu  # noqa: PLC0415 — zapis importuje ten moduł

    spr = {"A": _automat, "C": _czujka, "M": _modele}.get(litera)
    if spr is None:
        return
    try:
        spr(copy.deepcopy(stare), None)
    except Exception:  # noqa: BLE001 — stary plik już był zły: nie blokujemy poprawki
        return
    try:
        spr(copy.deepcopy(nowe), tekst)
    except Exception as e:  # noqa: BLE001 — każdy wyjątek czytnika to odmowa zapisu z jego komunikatem
        raise BladZapisu(_blad(e)) from None


def _automat(dane: dict, _tekst) -> None:
    from automat import konfiguracja  # noqa: PLC0415

    konfiguracja.sprawdz(dane)


def _czujka(dane: dict, _tekst) -> None:
    from czujka import konfiguracja  # noqa: PLC0415

    konfiguracja.sprawdz(dane)


def _modele(dane: dict, tekst) -> None:
    from automat.konfiguracja import modele_plik  # noqa: PLC0415 — wspólny czytnik z vps/

    if (
        tekst is None
    ):  # stan sprzed zmiany: ten sam czytnik na słowniku wymaga pliku, więc składamy go z danych
        import tomlkit  # noqa: PLC0415

        tekst = tomlkit.dumps(dane)
    with tempfile.TemporaryDirectory() as katalog:
        p = Path(katalog) / "modele.toml"
        p.write_text(tekst, encoding="utf-8")
        modele_plik.wczytaj(p)
