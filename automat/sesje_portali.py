"""Stan logowania do portali pracy w jednym pliku `sesje.json` (katalog `sciezki.stan` wysyłki) i uruchamianie logowania w tle.

Plik: `{system: {"stan": ..., "czas": ISO, "powod": tekst}}` (plus `blad`, gdy ostatniego sprawdzenia nie dało się wykonać); stan to `zalogowane`, `niezalogowane`, `logowanie_trwa`
albo `nie_dokonczono`. Zapis jest atomowy (plik tymczasowy i podmiana). Piszą tu tylko procesy trzymające blokadę
`wysylka.lock` (polecenie logowania, bieg wysyłki), a czyta panel, więc dwóch piszących naraz nie ma. Obok leżą
znacznik „gotowe” (`logowanie-<system>.gotowe`, tworzy go panel) i dziennik polecenia (`logowanie-<system>.log`).
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

ZALOGOWANE, NIEZALOGOWANE = "zalogowane", "niezalogowane"
LOGOWANIE_TRWA, NIE_DOKONCZONO = "logowanie_trwa", "nie_dokonczono"
STANY = (ZALOGOWANE, NIEZALOGOWANE, LOGOWANIE_TRWA, NIE_DOKONCZONO)
PLIK = "sesje.json"
ZAPAS_S = (
    120  # tyle po limicie logowania „trwa” bez żywego procesu uznajemy za porzucone
)
LIMIT_SPRAWDZANIA_S = 120  # po tym czasie znacznik „sprawdzanie w toku” bez odpowiedzi wygasa


def plik_stanu(kat) -> Path:
    return Path(kat).expanduser() / PLIK


def znacznik(kat, system: str) -> Path:
    """Plik, którego pojawienie się znaczy „skończyłem logowanie w oknie” (tworzy go przycisk „Gotowe”)."""
    return Path(kat).expanduser() / f"logowanie-{system}.gotowe"


def dziennik(kat, system: str) -> Path:
    """Plik z wyjściem polecenia logowania uruchomionego z panelu."""
    return Path(kat).expanduser() / f"logowanie-{system}.log"


def wczytaj(kat) -> dict:
    """Cały plik stanu; brak, uszkodzenie albo zły kształt to pusty słownik (panel pokaże „Nie sprawdzono”)."""
    try:
        dane = json.loads(plik_stanu(kat).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return (
        {k: v for k, v in dane.items() if isinstance(v, dict)}
        if isinstance(dane, dict)
        else {}
    )


def _zapisz_dane(kat, dane: dict) -> None:
    """Zapis atomowy całego pliku: plik tymczasowy obok, potem podmiana."""
    plik = plik_stanu(kat)
    plik.parent.mkdir(parents=True, exist_ok=True)
    tymczasowy = plik.with_name(f"{PLIK}.{os.getpid()}.tmp")
    tymczasowy.write_text(json.dumps(dane, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tymczasowy, plik)


def zapisz(kat, system: str, stan: str, powod: str = "", teraz: datetime.datetime | None = None) -> None:
    """Ustawia stan jednego systemu (kasuje dawny `blad`), resztę pliku zostawia; zapis atomowy."""
    if stan not in STANY:
        raise ValueError(f"nieznany stan logowania: {stan}")
    czas = (teraz or datetime.datetime.now().astimezone()).isoformat(timespec="seconds")
    _zapisz_dane(kat, {**wczytaj(kat), system: {"stan": stan, "czas": czas, "powod": powod}})


def zapisz_sprawdzanie(kat, system: str, teraz: datetime.datetime | None = None) -> None:
    """Zapisuje znacznik trwającego sprawdzenia sesji (poprzedni stan zostaje, dawny `blad` znika)."""
    dane = wczytaj(kat)
    stary = {k: v for k, v in dane.get(system, {}).items() if k != "blad"}
    czas = (teraz or datetime.datetime.now().astimezone()).isoformat(timespec="seconds")
    _zapisz_dane(kat, {**dane, system: {**stary, "sprawdzanie": czas}})


def zapisz_blad(kat, system: str, blad: str) -> None:
    """Sprawdzenie nie doszło do skutku (błąd przeglądarki): stan, czas i powód zostają, dochodzi pole `blad`."""
    dane = wczytaj(kat)
    stary = {k: v for k, v in dane.get(system, {}).items() if k != "sprawdzanie"}
    _zapisz_dane(kat, {**dane, system: {**stary, "blad": blad[:300]}})


def zapisz_gdy_wygasla(kon, system: str, powod: str) -> None:
    """Bieg wysyłki: powód „sesja … wygasła” zapisuje `niezalogowane`; inny powód i brak katalogu stanu nic nie zmieniają."""
    try:
        if "wygasła" in powod:
            zapisz(kon["sciezki.stan"], system, NIEZALOGOWANE, powod[:300])
    except (
        KeyError,
        OSError,
    ):  # stan logowania to dodatek: nie wolno nim zatrzymać biegu
        pass


def aktualny(
    wpis: dict | None, limit_s: int, teraz: datetime.datetime | None = None
) -> dict:
    """Wpis do pokazania: `logowanie_trwa` starsze niż limit z zapasem to porzucone logowanie (proces padł)."""
    wpis = dict(wpis or {})
    teraz_dt = teraz or datetime.datetime.now().astimezone()
    if wpis.get("sprawdzanie"):
        try:
            wiek_sp = teraz_dt - datetime.datetime.fromisoformat(wpis["sprawdzanie"])
        except (ValueError, TypeError):
            wiek_sp = None
        if wiek_sp is None or wiek_sp.total_seconds() > LIMIT_SPRAWDZANIA_S:
            wpis.pop("sprawdzanie", None)
            wpis.setdefault("blad", "Sprawdzenie nie odpowiedziało na czas.")
    if wpis.get("stan") == LOGOWANIE_TRWA:
        try:
            wiek = teraz_dt - datetime.datetime.fromisoformat(wpis["czas"])
        except (KeyError, ValueError, TypeError):
            return {**wpis, "stan": NIE_DOKONCZONO, "powod": "logowanie przerwane"}
        if wiek.total_seconds() > limit_s + ZAPAS_S:
            return {
                **wpis,
                "stan": NIE_DOKONCZONO,
                "powod": "okno logowania przestało odpowiadać",
            }
    return wpis


def uruchom_w_tle(repo, config, system: str, tryb: str, kat, popen=subprocess.Popen):
    """Polecenie logowania (`--start` albo `--sprawdz`) jako osobny proces odłączony od żądania HTTP; wyjście do dziennika."""
    if tryb not in ("start", "sprawdz"):
        raise ValueError(f"nieznany tryb logowania: {tryb}")
    Path(kat).expanduser().mkdir(parents=True, exist_ok=True)
    with open(dziennik(kat, system), "ab") as wyjscie:
        proces = popen(
            [
                sys.executable,
                "-m",
                "automat.chrome_logowanie",
                "--config",
                str(config),
                "--system",
                system,
                f"--{tryb}",
            ],
            cwd=str(repo),
            stdin=subprocess.DEVNULL,
            stdout=wyjscie,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    threading.Thread(
        target=proces.wait, daemon=True
    ).start()  # odbiera zakończony proces, żeby nie zostawał zombie
    return proces
