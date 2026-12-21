"""Przenośna blokada pliku (Mac, Linux, Windows): pilnuje, żeby jeden cykl albo potok trwał naraz.

`zajmij(plik)` zwraca uchwyt z metodą `close()` albo None, gdy blokadę trzyma inny proces. Blokada
zwalnia się sama przy zamknięciu uchwytu i przy końcu procesu (także po awarii), więc po przerwanym
cyklu nie zostaje „martwy” zamek. Na POSIX działa `fcntl.flock`, na Windows `msvcrt.locking`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

if sys.platform == "win32":
    import msvcrt

    def _zalozyc(f) -> bool:
        """Blokuje pierwszy bajt pliku bez czekania; False, gdy ktoś inny już go trzyma."""
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

else:
    import fcntl

    def _zalozyc(f) -> bool:
        """Blokada wyłączna bez czekania; False, gdy ktoś inny już ją trzyma."""
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:  # BlockingIOError to jego podklasa
            return False
        return True


def zajmij(plik) -> object | None:
    """Zakłada blokadę na pliku (tworzy go i katalog); uchwyt do zamknięcia albo None, gdy zajęta."""
    sciezka = Path(plik).expanduser()
    sciezka.parent.mkdir(parents=True, exist_ok=True)
    f = open(sciezka, "a+")  # noqa: SIM115 — uchwyt trzyma blokadę przez cały bieg
    if _zalozyc(f):
        return f
    f.close()
    return None


def zajeta(plik) -> bool:
    """True, gdy blokada na istniejącym pliku jest teraz zajęta (bez tworzenia ani zmieniania pliku)."""
    sciezka = Path(plik).expanduser()
    if not sciezka.is_file():
        return False
    try:
        with open(sciezka, "r+b" if sys.platform == "win32" else "rb") as f:
            return not _zalozyc(f)
    except OSError:
        return True


def opisz(uchwyt, tekst: str) -> None:
    """Wpisuje do pliku trzymanego zamka PID tego procesu i `tekst` (np. numer cyklu); pusty `tekst` czyści plik."""
    uchwyt.seek(0)
    uchwyt.truncate()
    if tekst:
        uchwyt.write(f"{os.getpid()}\n{tekst}\n")
    uchwyt.flush()


def opis(plik) -> tuple[int, str] | None:
    """(PID, tekst) z pliku zamka, gdy proces, który go wpisał, żyje; inaczej None. Niczego nie blokuje ani nie zmienia.

    Plik nieczytelny (np. Windows trzyma w nim zablokowany bajt, albo brak praw odczytu) to też None: panel nie wie wtedy,
    czy cykl trwa, i nic o nim nie pokazuje.
    """
    try:
        pid_tekst, tekst = Path(plik).expanduser().read_text(encoding="utf-8").split("\n")[:2]
        pid = int(pid_tekst)
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except PermissionError:  # proces żyje, tylko należy do kogoś innego
        pass
    except OSError:
        return None
    return pid, tekst
