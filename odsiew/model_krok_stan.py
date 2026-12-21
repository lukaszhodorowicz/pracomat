"""Stan bieżącego kroku lokalnego modelu zapisywany dla ekranu Automat i Dziennika cyklu.

Plik `odsiew-krok.json` leży obok `cykl.lock` (katalog `stan.db`). Krok zapisuje atomowo początek
(`od_kiedy`), postęp (`zrobione`/`razem`) i ewentualny komunikat błędu modelu, dzięki czemu panel
pokazuje stan i czas trwania kroku na żywo bez przeładowania strony, a cykl zapisuje powód awarii
modelu w Dzienniku.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

from odsiew import ustawienia as ust

NAZWA_PANELU = "Model lokalny: kryteria otwarte"
PLIK_STANU = "odsiew-krok.json"


def teraz_iso() -> str:
    """Bieżący czas UTC w formacie ISO z dokładnością do sekundy."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def katalog_panelu(ustawienia=ust) -> Path | None:
    """Katalog pliku `stan.db` (i `cykl.lock`) dla statusu kroku na żywo w panelu albo None."""
    kon = getattr(ustawienia, "KON_AUTOMATU", None)
    if kon is None:
        return None
    try:
        sciezka = kon["sciezki.stan_db"]
    except (KeyError, TypeError):
        return None
    return Path(sciezka).expanduser().parent if sciezka else None


def zapisz_stan_panelu(
    katalog: str | Path | None,
    stan: str,
    *,
    zrobione: int = 0,
    razem: int = 0,
    od_kiedy: str = "",
    blad: str = "",
) -> None:
    """Atomowo zapisuje bieżący stan kroku lokalnego modelu obok `cykl.lock` dla ekranu Automat."""
    if not katalog:
        return
    kat = Path(katalog)
    if not kat.is_dir():
        return
    dane = {
        "pid": os.getpid(),
        "krok": "model_lokalny",
        "nazwa": NAZWA_PANELU,
        "stan": stan,
        "zrobione": int(zrobione),
        "razem": int(razem),
        "od_kiedy": od_kiedy or teraz_iso(),
        "blad": str(blad or ""),
    }
    cel = kat / PLIK_STANU
    tmp = kat / f".{PLIK_STANU}.{os.getpid()}.tmp"
    try:
        tmp.write_text(json.dumps(dane, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cel)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def odczytaj_stan_panelu(katalog: str | Path | None) -> dict | None:
    """Odczytuje zapisany stan kroku lokalnego modelu albo None przy braku/błędzie pliku."""
    if not katalog:
        return None
    plik = Path(katalog) / PLIK_STANU
    try:
        dane = json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dane if isinstance(dane, dict) else None


def wyczysc_stan_panelu(katalog: str | Path | None) -> None:
    """Usuwa poprzedni plik stanu kroku przed nowym uruchomieniem odsiewu w cyklu."""
    if not katalog:
        return
    try:
        (Path(katalog) / PLIK_STANU).unlink(missing_ok=True)
    except OSError:
        pass


def _pid_zyje(pid) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def aktywny_podkrok(katalog: str | Path | None) -> dict | None:
    """Słownik aktywnego podkroku odsiewu (`nazwa`, `zrobione`, `razem`, `od_kiedy`, `czas_s`) albo None."""
    dane = odczytaj_stan_panelu(katalog)
    if not dane or dane.get("stan") != "trwa" or not _pid_zyje(dane.get("pid")):
        return None
    od_kiedy = str(dane.get("od_kiedy") or "")
    czas_s = 0
    if od_kiedy:
        try:
            start = datetime.datetime.fromisoformat(od_kiedy)
            teraz = datetime.datetime.now(start.tzinfo or datetime.timezone.utc)
            czas_s = max(0, int((teraz - start).total_seconds()))
        except ValueError:
            czas_s = 0
    return {
        "krok": str(dane.get("krok") or "model_lokalny"),
        "nazwa": str(dane.get("nazwa") or NAZWA_PANELU),
        "zrobione": int(dane.get("zrobione") or 0),
        "razem": int(dane.get("razem") or 0),
        "od_kiedy": od_kiedy,
        "czas_s": czas_s,
    }


def formatuj_czas_s(sekundy: int) -> str:
    """Krótki zapis czasu trwania kroku w sekundach/minutach/godzinach."""
    s = max(0, int(sekundy or 0))
    h, reszta = divmod(s, 3600)
    m, sek = divmod(reszta, 60)
    if h:
        return f"{h} godz. {m} min {sek} s"
    if m:
        return f"{m} min {sek} s"
    return f"{sek} s"


def formatuj_podkrok(podkrok: dict) -> str:
    """Zwięzły opis bieżącego podkroku modelu do pigułki i wiersza cyklu na ekranie Automat."""
    postep = f" {podkrok['zrobione']}/{podkrok['razem']}" if podkrok.get("razem") else ""
    czas = formatuj_czas_s(podkrok.get("czas_s", 0))
    return f"{podkrok['nazwa']}{postep} ({czas})"
