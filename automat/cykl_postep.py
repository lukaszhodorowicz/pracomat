"""Żywy postęp równoległego cyklu w pliku `cykl-postep.json` obok `cykl.lock` dla paska panelu.

Cykl zapisuje atomowo liczniki (`pobrane`, `sprawdzone`, `z_procentem`) oraz listę aktualnie pracujących kroków,
dzięki czemu pasek w panelu pokazuje na bieżąco „Pobrane X, sprawdzone Y, z procentem Z” zamiast „krok X z N”.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

PLIK_POSTEPU = "cykl-postep.json"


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


def zapisz(
    katalog: str | Path | None,
    cykl_id: str,
    *,
    pobrane: int = 0,
    sprawdzone: int = 0,
    z_procentem: int = 0,
    aktywne_kroki: list[str] | tuple[str, ...] = (),
    kroki: dict | None = None,
) -> None:
    """Atomowo zapisuje liczniki bieżącego cyklu obok `cykl.lock`."""
    if not katalog:
        return
    kat = Path(katalog).expanduser()
    if not kat.is_dir():
        return
    dane = {
        "pid": os.getpid(),
        "cykl": str(cykl_id or ""),
        "pobrane": max(0, int(pobrane)),
        "sprawdzone": max(0, int(sprawdzone)),
        "z_procentem": max(0, int(z_procentem)),
        "aktywne_kroki": list(aktywne_kroki),
        "kroki": dict(kroki or {}),
    }
    cel = kat / PLIK_POSTEPU
    tmp = kat / f".{PLIK_POSTEPU}.{os.getpid()}.tmp"
    try:
        tmp.write_text(json.dumps(dane, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cel)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def odczytaj(katalog: str | Path | None, cykl_id: str | None = None) -> dict | None:
    """Czyta żywy postęp bieżącego cyklu (z weryfikacją PID i numeru cyklu) albo zwraca None."""
    if not katalog:
        return None
    plik = Path(katalog).expanduser() / PLIK_POSTEPU
    try:
        dane = json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dane, dict) or not _pid_zyje(dane.get("pid")):
        return None
    if cykl_id is not None and str(dane.get("cykl") or "") != str(cykl_id):
        return None
    return {
        "cykl": str(dane.get("cykl") or ""),
        "pobrane": max(0, int(dane.get("pobrane") or 0)),
        "sprawdzone": max(0, int(dane.get("sprawdzone") or 0)),
        "z_procentem": max(0, int(dane.get("z_procentem") or 0)),
        "aktywne_kroki": [str(k) for k in (dane.get("aktywne_kroki") or ())],
        "kroki": dict(dane.get("kroki") or {}),
    }


def wyczysc(katalog: str | Path | None) -> None:
    """Usuwa plik postępu po zakończeniu cyklu."""
    if not katalog:
        return
    try:
        (Path(katalog).expanduser() / PLIK_POSTEPU).unlink(missing_ok=True)
    except OSError:
        pass


def opis_liczb(postep: dict) -> str:
    """Zwięzły napis do paska panelu: powód, gdy któryś krok czeka na serwer, inaczej bieżące liczby cyklu."""
    for wpis in (postep.get("kroki") or {}).values():
        if isinstance(wpis, dict) and wpis.get("czeka"):
            return str(wpis["czeka"])
    return (
        f"Pobrane {int(postep.get('pobrane') or 0)}, "
        f"sprawdzone {int(postep.get('sprawdzone') or 0)}, "
        f"z procentem {int(postep.get('z_procentem') or 0)}"
    )
