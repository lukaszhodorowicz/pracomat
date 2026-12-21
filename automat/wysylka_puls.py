"""Puls programu wysyłki i zlecenia, których nikt nie przyjął (stan.db, tabela `wysylka_puls`).

Program wysyłki (`automat.wysylka_mac`, na serwerze z timera co 5 minut) przy każdym biegu pyta serwer o zadania
(`GET api/wysylki`); serwer zapisuje wtedy puls. Program „działa na tym serwerze”, gdy ostatni puls jest
młodszy niż `PULS_WAZNY_MIN`. Zlecenie bez przyjęcia dłużej niż `NIEPRZYJETE_MIN` to „Nikt nie przyjął wysyłki”.
"""

from __future__ import annotations

import datetime
import sqlite3

from automat import stan as st

PULS_WAZNY_MIN = 10  # dwa biegi timera co 5 minut
NIEPRZYJETE_MIN = 10
POWOD_NIEPRZYJETE = "nikt nie przyjął wysyłki"  # powód zamknięcia zlecenia przyciskiem „Wyślę sam”
NIKT_NIE_PRZYJAL = "Nikt nie przyjął wysyłki"  # napis stanu zamiast „Czeka na wysyłkę” po NIEPRZYJETE_MIN
ZDANIE_NIEPRZYJETE = f"Zlecenie czeka dłużej niż {NIEPRZYJETE_MIN} minut i żaden program wysyłki go nie przyjął."
SCHEMAT = "CREATE TABLE IF NOT EXISTS wysylka_puls (kto TEXT PRIMARY KEY, czas TEXT NOT NULL);"


def _czas(tekst) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(str(tekst or ""))
    except ValueError:
        return None


def _teraz(teraz: datetime.datetime | None) -> datetime.datetime:
    return teraz or datetime.datetime.now().astimezone()


def zapisz_puls(s: st.Stan, kto: str = "program wysyłki") -> None:
    """Zapisuje chwilę zapytania programu wysyłki o zadania; baza tylko do odczytu niczego nie zapisuje."""

    def _zapis(db):
        db.executescript(SCHEMAT)
        db.execute(
            "INSERT INTO wysylka_puls (kto, czas) VALUES (?, ?) ON CONFLICT(kto) DO UPDATE SET czas=excluded.czas",
            (str(kto)[:40], st.teraz()),
        )
        db.commit()

    try:
        s.w_zamku(_zapis)
    except sqlite3.OperationalError:
        pass


def ostatni_puls(s: st.Stan) -> datetime.datetime | None:
    """Chwila ostatniego zapytania programu wysyłki o zadania; None, gdy program nigdy nie pytał."""
    try:
        r = s.w_zamku(lambda db: db.execute("SELECT max(czas) AS czas FROM wysylka_puls").fetchone())
    except sqlite3.OperationalError:
        return None
    return _czas(r["czas"]) if r else None


def program_dziala(s: st.Stan, teraz: datetime.datetime | None = None) -> bool:
    """Czy program wysyłki pytał o zadania w ostatnich `PULS_WAZNY_MIN` minutach."""
    puls = ostatni_puls(s)
    return puls is not None and (_teraz(teraz) - puls).total_seconds() <= PULS_WAZNY_MIN * 60


def puls_po(s: st.Stan, chwila: str) -> bool:
    """Czy program wysyłki pytał o zadania po podanej chwili (np. po zamknięciu nieprzyjętego zlecenia)."""
    puls, od = ostatni_puls(s), _czas(chwila)
    return puls is not None and od is not None and puls > od


def nieprzyjete(z: dict | None, teraz: datetime.datetime | None = None) -> bool:
    """Czy zlecenie czeka bez przyjęcia dłużej niż `NIEPRZYJETE_MIN` minut."""
    if not z or z.get("przyjeto") or z.get("zakonczono"):
        return False
    zlecono = _czas(z.get("zlecono"))
    return zlecono is not None and (_teraz(teraz) - zlecono).total_seconds() > NIEPRZYJETE_MIN * 60


def zamkniete_jako_nieprzyjete(z: dict | None) -> bool:
    """Czy ostatnie zlecenie oferty zamknął przycisk „Wyślę sam” po tym, jak nikt go nie przyjął."""
    return bool(z) and z.get("wynik") == "ANULOWANE" and z.get("powod") == POWOD_NIEPRZYJETE
