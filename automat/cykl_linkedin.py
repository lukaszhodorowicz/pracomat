"""LinkedIn w cyklu: miejsca w puli zapytań wspólne dla procesów oraz limit odmów i miary przekazywane plikiem w cyklu po kolei.

Pisanie CV trwa obok pobierania w osobnym procesie (cv-match-228), a pula zapytań (`czujka/pula_linkedin.py`) żyje w procesie
cyklu. Żeby razem nie wyszło więcej niż `portale.linkedin.zapytan_naraz` zapytań naraz (D-2026-12-17-02), każde zapytanie
zajmuje jeden z plików `linkedin-<i>.lock` obok stan.db (i < N); po zapytaniu nie ma odstępu (dawne `tempo_s` jest wycofane).
W cyklu po kolei czujka i odsiew to osobne procesy, więc zatrzymanie LinkedIna i miary zapytań idą przez `linkedin.json`
w katalogu cyklu (w cyklu równoległym robi to wspólna pula `KoordynatorCyklu.zamek_linkedin`).
"""

from __future__ import annotations

import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

from automat import blokada, dopasowanie_kanalu
from czujka.pula_linkedin import LinkedinZatrzymany, ustawienia_z_pliku
from odsiew.opisy_linkedin import odczytaj_bieg, uwagi_z_miarami, zapisz_bieg

CO_ILE_S = 0.2  # co ile sekund proces sprawdza, czy zwolniło się miejsce zajęte przez inny proces


def plik_miejsca(katalog: Path, i: int) -> Path:
    return Path(katalog) / f"linkedin-{i}.lock"


@contextmanager
def miejsce_miedzy_procesami(katalog: Path, naraz, *, spij=time.sleep, stop=lambda: ""):
    """Jedno z `naraz()` miejsc wspólnych dla procesów na czas zapytania; niepusty `stop()` (powód) kończy czekanie wyjątkiem."""
    while True:
        if powod := stop():
            raise LinkedinZatrzymany(powod)
        uchwyt = next(filter(None, (blokada.zajmij(plik_miejsca(katalog, i)) for i in range(max(1, int(naraz()))))), None)
        if uchwyt is not None:
            break
        spij(CO_ILE_S)
    try:
        yield
    finally:
        uchwyt.close()


def _czujka_toml(kon) -> Path | None:
    """czujka.toml konta (`[sciezki] czujka` albo plik obok automat.toml), z którego cykl bierze liczbę miejsc."""
    try:
        return Path(kon["sciezki.czujka"]).expanduser()
    except (KeyError, TypeError):
        plik = getattr(kon, "plik", None)
        return Path(plik).expanduser().parent / "czujka.toml" if plik else None


def dla_adresu(url: str, kon, *, spij=time.sleep):
    """Miejsce we wspólnej puli LinkedIna dla zapytania spoza cyklu (pisanie CV); inne adresy i brak konfiguracji idą od razu."""
    if kon is None or not dopasowanie_kanalu.w_domenie(dopasowanie_kanalu.host(url), "linkedin.com"):
        return nullcontext()
    naraz = ustawienia_z_pliku(_czujka_toml(kon))["zapytan_naraz"]
    return miejsce_miedzy_procesami(Path(kon["sciezki.stan_db"]).expanduser().parent, lambda: naraz, spij=spij)


def plik(tmp: Path) -> Path:
    return Path(tmp) / "linkedin.json"


def po_czujce(tmp: Path, wpisy: list, nowych: int) -> str:
    """Uwagi czujki do Dziennika (z podsumowaniem LinkedIna); zatrzymanie LinkedIna zapisuje dla odsiewu tego cyklu."""
    zapisz_bieg(plik(tmp), "", next((p["zatrzymany"] for p in wpisy if p.get("zatrzymany")), ""))
    return "; ".join([f"nowych ofert: {nowych}", *(p["podsumowanie"] for p in wpisy if p.get("podsumowanie"))])


def z_miarami(tmp: Path, uwagi: str) -> str:
    """Uwagi kroku z miarami LinkedIna, które zostawił jego proces odsiewu; miary są zużywane, więc następny krok ich nie powtórzy."""
    bieg = odczytaj_bieg(plik(tmp))
    if bieg.get("podsumowanie"):
        zapisz_bieg(plik(tmp), "", str(bieg.get("zatrzymany") or ""))
    return uwagi_z_miarami(uwagi, str(bieg.get("podsumowanie") or ""))
