"""Próba na sucho z kroku 7 kreatora: `cykl --na-sucho --portal himalayas` w tle, wynik w pliku obok stan.db.

Przycisk uruchamia próbę w wątku serwera strony; stan (czas startu, koniec, kod wyjścia) leży w `kreator-proba.json`, a
ostatnie linie wydruku w `kreator-proba.log`. Próba nie zapisuje ofert ani nie woła płatnych modeli (tryb `--na-sucho` cyklu).
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LINII_LOGU = 25
_BLOKADA = threading.Lock()
_WATKI: dict[Path, threading.Thread] = {}  # katalog stanu -> wątek, który czeka na proces próby i zapisuje jego wynik


def _katalog(kon) -> Path:
    return Path(kon["sciezki.stan_db"]).expanduser().parent


def _teraz() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")  # noqa: DTZ005 — czas lokalny do pokazania w kreatorze


def stan(kon) -> dict | None:
    """Stan ostatniej próby: {"start", "koniec", "kod"} albo None, gdy jeszcze jej nie było."""
    try:
        return json.loads(
            (_katalog(kon) / "kreator-proba.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None


def trwa(kon) -> bool:
    """Czy proces próby uruchomionej z tej strony działa. Wiek wpisu nie ma znaczenia."""
    s = stan(kon)
    if not s or s.get("koniec") or s.get("pid") != os.getpid():  # wpis sprzed restartu strony jest martwy
        return False
    watek = _WATKI.get(_katalog(kon))
    return watek is not None and watek.is_alive()  # wątek żyje tak długo, jak proces próby (i zapis jej wyniku)


def koniec_logu(kon) -> str:
    try:
        linie = (
            (_katalog(kon) / "kreator-proba.log")
            .read_text(encoding="utf-8", errors="replace")
            .splitlines()
        )
    except OSError:
        return ""
    return "\n".join(linie[-LINII_LOGU:])


def _zapisz(kon, dane: dict) -> None:
    katalog = _katalog(kon)
    katalog.mkdir(parents=True, exist_ok=True)
    (katalog / "kreator-proba.json").write_text(json.dumps(dane), encoding="utf-8")


def polecenie(kon) -> list:
    return [
        sys.executable,
        "-m",
        "automat.cykl",
        "--config",
        str(kon.plik),
        "--na-sucho",
        "--portal",
        "himalayas",
    ]


def _bieg(kon, po_sukcesie) -> None:
    start = stan(kon)["start"]
    try:
        with open(_katalog(kon) / "kreator-proba.log", "w", encoding="utf-8") as log:
            kod = subprocess.run(
                polecenie(kon),
                cwd=REPO,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            ).returncode
    except OSError:
        kod = -1
    _zapisz(kon, {"start": start, "koniec": _teraz(), "kod": kod, "pid": os.getpid()})
    if kod == 0:
        po_sukcesie()


def uruchom(kon, po_sukcesie=lambda: None) -> bool:
    """Startuje próbę w tle; False, gdy poprzednia jeszcze trwa. `po_sukcesie` woła się po kodzie 0."""
    with _BLOKADA:  # serwer jest wielowątkowy: sprawdzenie i zapis stanu muszą być jedną czynnością
        if trwa(kon):
            return False
        _zapisz(kon, {"start": _teraz(), "koniec": "", "kod": None, "pid": os.getpid()})
        watek = threading.Thread(target=_bieg, args=(kon, po_sukcesie), daemon=True)
        _WATKI[_katalog(kon)] = watek
        watek.start()
    return True
