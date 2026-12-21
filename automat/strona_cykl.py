"""Wskaźnik cyklu w pasku górnym panelu: „Pobrane X, sprawdzone Y, z procentem Z, od HH:MM” albo „Gotowe o HH:MM, znalazłem N ofert”.

Cykl trwa, gdy w `cykl.lock` (obok stan.db) stoi PID żywego procesu i numer cyklu (`blokada.opis`); liczby bieżące
pochodzą z `cykl-postep.json` (zapisywanego przez równoległy cykl), a awaryjnie z wierszy tabeli `cykle`.
Gdy cykl nie trwa, pokazuje ostatni cykl z wierszem `koniec`. Brak danych daje None (pasek nic nie dopisuje).
"""

from __future__ import annotations

import datetime
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from automat import blokada, cykl_postep
from automat.cykl import KROKI
from automat.strona_szablon import liczebnik
from odsiew.model_krok_stan import aktywny_podkrok

try:
    from zoneinfo import ZoneInfo

    STREFA = ZoneInfo("Europe/Warsaw")
except Exception:  # noqa: BLE001 — brak bazy stref (np. Windows bez tzdata): godzina z zapisu
    STREFA = None


@dataclass
class Wskaznik:
    """Tekst do paska i informacja, czy cykl trwa (wtedy strona sama się odświeża)."""

    tekst: str
    trwa: bool


MIESIACE_SKROT = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")


def godzina(iso: str) -> str:
    """HH:MM w strefie Europe/Warsaw z czasu ISO zapisanego przez cykl; zepsuty zapis daje pusty tekst."""
    try:
        t = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if STREFA is not None and t.tzinfo is not None:
        t = t.astimezone(STREFA)
    return t.strftime("%H:%M")


def skrot_czasu(iso: str) -> str:
    """Zwięzły czas jak w makietach („6 gru, 05:30”) w strefie Europe/Warsaw."""
    try:
        t = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if STREFA is not None and t.tzinfo is not None:
        t = t.astimezone(STREFA)
    return f"{t.day} {MIESIACE_SKROT[t.month - 1]}, {t:%H:%M}"


def _skonczony(db: sqlite3.Connection, cykl: str) -> bool:
    return db.execute("SELECT 1 FROM cykle WHERE cykl=? AND krok='koniec'", (cykl,)).fetchone() is not None


def _krok(db: sqlite3.Connection, cykl: str) -> int:
    ile = db.execute(
        f"SELECT COUNT(*) FROM cykle WHERE cykl=? AND krok IN ({','.join('?' * len(KROKI))})",
        (cykl, *KROKI),
    ).fetchone()[0]
    return min(ile + 1, len(KROKI))


def _gotowe(db: sqlite3.Connection) -> Wskaznik | None:
    r = db.execute(
        "SELECT cykl, czas FROM cykle WHERE krok='koniec' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not r or not godzina(r["czas"]):
        return None
    c = db.execute(
        "SELECT uwagi FROM cykle WHERE cykl=? AND krok='czujka' ORDER BY id DESC LIMIT 1",
        (r["cykl"],),
    ).fetchone()
    m = re.search(r"nowych ofert: (\d+)", c["uwagi"]) if c else None
    znalezione = ""
    if m:
        n = int(m.group(1))
        znalezione = f", znalazłem {n} {liczebnik(n, 'ofertę', 'oferty', 'ofert')}"
    return Wskaznik(f"Gotowe o {godzina(r['czas'])}{znalezione}", False)


def _liczba_z_uwag(uwagi: str, wzor: str) -> int:
    m = re.search(wzor, uwagi or "")
    return int(m.group(1)) if m else 0


def _postep_biezacy(katalog: str | Path, cykl_id: str, wiersze) -> tuple[dict, bool]:
    zywy = cykl_postep.odczytaj(katalog, cykl_id)
    if zywy is not None:
        return zywy, True
    po_kroku = {r["krok"]: str(r["uwagi"] or "") for r in wiersze}
    pobrane = _liczba_z_uwag(po_kroku.get("czujka", ""), r"nowych ofert:\s*(\d+)")
    sprawdzone = _liczba_z_uwag(po_kroku.get("odsiew", ""), r"(?:sprawdzone|wierszy do triażu):\s*(\d+)")
    z_procentem = _liczba_z_uwag(po_kroku.get("ocena", ""), r"oceniono:\s*(\d+)")
    return {
        "cykl": cykl_id,
        "pobrane": pobrane,
        "sprawdzone": sprawdzone,
        "z_procentem": z_procentem,
        "aktywne_kroki": [],
        "kroki": {},
    }, False


def aktywny(db: sqlite3.Connection, katalog: str | Path) -> dict | None:
    """Stan trwającego cyklu dla ekranu Automat (`cykl`, `krok_nr`, `krok_klucz`, `postep`, `opis_liczb`, `aktywne_kroki`, `kroki`, `od`)."""
    try:
        w = blokada.opis(Path(katalog).expanduser() / "cykl.lock")
        if not w or _skonczony(db, w[1]):
            return None
        cykl_id = w[1]
        wiersze = db.execute(
            "SELECT krok, status, uwagi FROM cykle WHERE cykl=? ORDER BY id",
            (cykl_id,),
        ).fetchall()
        nr = _krok(db, cykl_id)
        krok_klucz = KROKI[nr - 1]
        postep, zywy = _postep_biezacy(katalog, cykl_id, wiersze)
        kroki_stan = {
            k: str(v["stan"])
            for k, v in (postep.get("kroki") or {}).items()
            if isinstance(v, dict) and v.get("stan") and v.get("stan") != "trwa"
        }
        kroki_stan.update({r["krok"]: r["status"] for r in wiersze})
        wynik = {
            "cykl": cykl_id,
            "krok_nr": nr,
            "krok_klucz": krok_klucz,
            "kroki": kroki_stan,
            "uwagi": {r["krok"]: r["uwagi"] for r in wiersze},
            "od": godzina(cykl_id),
            "postep": postep,
            "opis_liczb": cykl_postep.opis_liczb(postep),
            "aktywne_kroki": postep["aktywne_kroki"] or [krok_klucz],
            "zywy_postep": zywy,
        }
        if ("odsiew" in wynik["aktywne_kroki"] or krok_klucz == "odsiew") and (podkrok := aktywny_podkrok(katalog)):
            wynik["podkrok"] = podkrok
        return wynik
    except (sqlite3.Error, OSError):
        return None


def wskaznik(db: sqlite3.Connection, katalog: str | Path) -> Wskaznik | None:
    """Wskaźnik dla paska; `katalog` to katalog stan.db (tam leży `cykl.lock`). Błąd bazy to brak wskaźnika."""
    try:
        w = blokada.opis(Path(katalog).expanduser() / "cykl.lock")
        if w and not _skonczony(db, w[1]):  # wpis po zabitym cyklu, PID wzięty już przez inny proces
            od = godzina(w[1])
            wiersze = db.execute("SELECT krok, uwagi FROM cykle WHERE cykl=? ORDER BY id", (w[1],)).fetchall()
            postep, _ = _postep_biezacy(katalog, w[1], wiersze)
            opis = cykl_postep.opis_liczb(postep)
            return Wskaznik(opis + (f", od {od}" if od else ""), True)
        return _gotowe(db)
    except (sqlite3.Error, OSError):
        return None
