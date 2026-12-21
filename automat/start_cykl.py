"""Pierwszy prawdziwy cykl z kroku 7 kreatora: `python3 -m automat.cykl --config <plik>` w tle, stan w pliku obok stan.db.

Wzór: `start_proba.py` (stan w `kreator-cykl.json`, wydruk w `kreator-cykl.log`), ale bez `--na-sucho`: cykl zapisuje oferty
i woła model AI, więc kosztuje. Drugiego startu w trakcie pilnuje blokada w procesie strony; cykl sam pilnuje drugiej blokady
(`cykl.lock`) i kończy się kodem 4, gdy inny cykl (np. z harmonogramu) już trwa. Katalog `claude` trafia do PATH jak w cv-match-cykl.service.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

from automat import agent_zdarzenia, blokada
from automat import start_harmonogram as harm

REPO = Path(__file__).resolve().parents[1]
KOD_BLOKADY = 4  # cykl.py: inny cykl już trwa
LINII_LOGU = 25
STALE_KATALOGI = ("/usr/local/bin", "/usr/bin", "/bin")
OPISY_KODOW = {
    0: "Cykl zakończył się bez błędu.",
    1: "Któryś krok cyklu nie udał się. Szczegóły są w ostatnich liniach wydruku poniżej i w Dzienniku.",
    2: "Cykl odmówił startu z powodu konfiguracji. Szczegóły są w wydruku poniżej.",
    KOD_BLOKADY: "Inny cykl już trwa (na przykład z harmonogramu systemu). Poczekaj na jego koniec i uruchom ten jeszcze raz.",
    -1: "Nie udało się uruchomić cyklu.",
}
_BLOKADA = threading.Lock()
_WATKI: dict[Path, threading.Thread] = {}  # katalog stanu -> wątek, który czeka na proces cyklu i zapisuje jego wynik


def _katalog(kon) -> Path:
    return Path(kon["sciezki.stan_db"]).expanduser().parent


def _teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def stan(kon) -> dict | None:
    """Stan ostatniego startu: {"bieg_id", "start", "koniec", "kod", "pid", "kto", "uzasadnienie"} albo None."""
    try:
        return json.loads(
            (_katalog(kon) / "kreator-cykl.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None


def trwa(kon) -> bool:
    """Czy proces cyklu uruchomiony z tej strony działa. Wiek wpisu nie ma znaczenia: cykl może trwać dowolnie długo."""
    s = stan(kon)
    if not s or s.get("koniec") or s.get("pid") != os.getpid():  # wpis sprzed restartu strony jest martwy
        return False
    watek = _WATKI.get(_katalog(kon))
    return watek is not None and watek.is_alive()  # wątek żyje tak długo, jak proces cyklu (i zapis jego wyniku)


def blokada_cyklu_aktywna(kon, stan_db=None) -> tuple[bool, str]:
    """Sprawdza `cykl.lock` obok `stan.db` (np. cykl z harmonogramu); zwraca `(czy_trwa, numer_cyklu)`."""
    plik = _katalog(kon) / "cykl.lock"
    opis = blokada.opis(plik)
    if opis:
        _, numer = opis
        skonczony = False
        if stan_db is not None and hasattr(stan_db, "w_zamku") and numer:
            try:
                skonczony = bool(
                    stan_db.w_zamku(
                        lambda db: db.execute(
                            "SELECT 1 FROM cykle WHERE cykl=? AND krok='koniec'", (numer,)
                        ).fetchone()
                    )
                )
            except Exception:  # noqa: BLE001 — brak tabeli cykle przy nowej bazie
                skonczony = False
        if not skonczony:
            return True, numer
    if blokada.zajeta(plik):
        return True, opis[1] if opis else ""
    return False, ""


def tekst_logu(kon, nazwa: str = "kreator-cykl.log") -> str:
    """Cały wydruk pliku `nazwa` (obok stan.db) albo pusty napis."""
    try:
        return (_katalog(kon) / nazwa).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def koniec_logu(kon) -> str:
    return "\n".join(tekst_logu(kon).splitlines()[-LINII_LOGU:])


def opis_kodu(kod) -> str:
    """Słowami: co znaczy kod wyjścia cyklu."""
    return OPISY_KODOW.get(
        kod, f"Cykl zakończył się kodem {kod}. Szczegóły są w wydruku poniżej."
    )


def srodowisko(path_istniejacy: str | None = None) -> dict:
    """Środowisko cyklu: PATH z katalogiem `claude` na początku i ze stałymi katalogami (jak cv-match-cykl.service) na końcu."""
    przed = os.environ.get("PATH", "") if path_istniejacy is None else path_istniejacy
    kolejne, widziane = [], set()
    for k in [harm.katalog_claude(), *przed.split(os.pathsep), *STALE_KATALOGI]:
        if k and k not in widziane:
            widziane.add(k)
            kolejne.append(k)
    return {**os.environ, "PATH": os.pathsep.join(kolejne)}


def polecenie(kon, mini: bool = False) -> list:
    """Pełny cykl albo mini-cykl kreatora (kilka ofert do pierwszego procentu, `start_minicykl`)."""
    if mini:
        return [sys.executable, "-m", "automat.start_minicykl", "--config", str(kon.plik)]
    return [sys.executable, "-m", "automat.cykl", "--config", str(kon.plik), "--wymus"]


def _zapisz(kon, dane: dict) -> None:
    katalog = _katalog(kon)
    katalog.mkdir(parents=True, exist_ok=True)
    (katalog / "kreator-cykl.json").write_text(json.dumps(dane), encoding="utf-8")


def _nowe_z_logu(kon) -> int:
    m = re.search(r"nowych ofert:\s*(\d+)", tekst_logu(kon))
    return int(m.group(1)) if m else 0


def _max_id_cykli(stan_db) -> int:
    """Najwyższe `id` w tabeli `cykle` (0, gdy brak bazy, tabeli lub wpisów)."""
    if not stan_db or str(stan_db) == ":memory:":
        return 0
    plik = Path(stan_db).expanduser()
    if not plik.is_file():
        return 0
    try:
        conn = sqlite3.connect(str(plik), timeout=5.0)
        try:
            r = conn.execute("SELECT COALESCE(MAX(id), 0) FROM cykle").fetchone()
            return int(r[0]) if r else 0
        finally:
            conn.close()
    except sqlite3.Error:
        return 0


def _bieg(kon, bieg_id: str, start: str, kto: str, uzasadnienie: str, mini: bool = False) -> None:
    env = {**srodowisko(), "CV_MATCH_BIEG_ID": bieg_id, "CV_MATCH_CYKL_KTO": kto}
    try:
        with open(_katalog(kon) / "kreator-cykl.log", "w", encoding="utf-8") as log:
            kod = subprocess.run(
                polecenie(kon, mini=True) if mini else polecenie(kon),
                cwd=REPO,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            ).returncode
    except OSError:
        kod = -1
    _zapisz(
        kon,
        {
            "bieg_id": bieg_id,
            "start": start,
            "koniec": _teraz(),
            "kod": kod,
            "pid": os.getpid(),
            "kto": kto,
            "uzasadnienie": uzasadnienie,
            "mini": mini,
            "cykle_id_po": _max_id_cykli(kon["sciezki.stan_db"]),
        },
    )
    agent_zdarzenia.emituj_cykl_koniec(
        kon["sciezki.stan_db"],
        bieg_id=bieg_id,
        cykl_id=bieg_id,
        kto=kto,
        kod=kod,
        nowe_oferty=_nowe_z_logu(kon),
    )


def uruchom_bieg(
    kon, *, kto: str = "panel", uzasadnienie: str = "", sprawdz_lock: bool = False, stan_db=None, mini: bool = False
) -> dict | None:
    """Startuje cykl w tle (wspólny mechanizm dla panelu i API agenta); zwraca słownik biegu albo None, gdy inny cykl trwa."""
    with _BLOKADA:  # serwer jest wielowątkowy: sprawdzenie i zapis stanu muszą być jedną czynnością
        if trwa(kon):
            return None
        if sprawdz_lock and blokada_cyklu_aktywna(kon, stan_db=stan_db)[0]:
            return None
        start = _teraz()
        bieg_id = f"cykl-{start}-{secrets.token_hex(3)}"
        dane = {
            "bieg_id": bieg_id,
            "start": start,
            "koniec": "",
            "kod": None,
            "pid": os.getpid(),
            "kto": kto,
            "uzasadnienie": uzasadnienie,
            "mini": mini,
        }
        _zapisz(kon, dane)
        watek = threading.Thread(
            target=_bieg, args=(kon, bieg_id, start, kto, uzasadnienie, mini), daemon=True
        )
        _WATKI[_katalog(kon)] = watek
        watek.start()
    return dane


def uruchom(kon, *, kto: str = "panel", uzasadnienie: str = "", mini: bool = False) -> bool:
    """Startuje cykl (albo mini-cykl kreatora) w tle; False, gdy poprzedni start ze strony jeszcze trwa."""
    return uruchom_bieg(kon, kto=kto, uzasadnienie=uzasadnienie, mini=mini) is not None
