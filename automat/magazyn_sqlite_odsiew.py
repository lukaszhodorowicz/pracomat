"""Odczyt i zapis nocnego odsiewu w magazynie SQLite: wiersze z nazwami kolumn jak w Baserow, zapis wpisów odsiewu.

Odsiew (pakiet odsiew/) operuje na wierszach z kluczami jak kolumny Baserow („Job Title”, „Triaż”…),
więc SQLite oddaje mu wiersz w tym samym kształcie oraz `tab` i `Oferta pola` (napis: pusty dla nowej
oferty przed ujednoliceniem, `stary` dla ofert sprzed migracji albo napis JSON z polami etapu 1; klucz
jest pomijany dla bazy otwartej tylko do odczytu sprzed migracji). Zapis idzie w transakcji wejścia
SQLite; wpis trafia tylko do wiersza, który nadal ma pusty status aplikacji (bramka treści statusu jest
w magazyn_wspolne.py), a znacznik `stary` w `oferta_pola` nie jest nadpisywany.
"""

from __future__ import annotations

import json

from automat.magazyn_sqlite_schemat import KLUCZ_OFERTA_POLA, ZNACZNIK_STARY, identyfikator
from automat.magazyn_wspolne import KOLUMNY_ODSIEWU_SKRYPT, POLA_WSZYSTKIE, POLE_STATUSU, ZRODLO_ODSIEWU
from odsiew.oferta_rekord import POLE_OFERTA_POLA

KLUCZ_KOLUMNY = {
    **{v: k for k, v in POLA_WSZYSTKIE.items()},
    POLE_OFERTA_POLA: KLUCZ_OFERTA_POLA,
    **{k: k for k in KOLUMNY_ODSIEWU_SKRYPT},
}  # kolumna Baserow / odsiewu -> klucz automatu
WARUNEK = {
    False: "TRIM(status_aplikacji) = ''",
    True: "SUBSTR(TRIM(status_aplikacji), 1, 3) = 'WYS' COLLATE NOCASE",
}


def zapytanie(tab: int, wyslane: bool) -> tuple:
    """SQL i parametry: wiersze tabeli z pustym statusem albo (wyslane) ze statusem WYSŁANE."""
    return f"SELECT * FROM oferty WHERE tab = ? AND {WARUNEK[wyslane]} ORDER BY id", (tab,)


def wiersz(w, kol) -> dict:
    """Wiersz SQLite jako słownik z nazwami kolumn Baserow, `id`, `tab`, `Status aplikacji` i `Oferta pola` (napis JSON albo znacznik)."""
    klucze = set(w.keys())
    r = {nazwa: str(w[kol(k)] or "") if kol(k) in klucze else "" for nazwa, k in KLUCZ_KOLUMNY.items()}
    if kol(KLUCZ_OFERTA_POLA) not in klucze:
        del r[POLE_OFERTA_POLA]
    for k in KOLUMNY_ODSIEWU_SKRYPT - klucze:
        del r[k]
    r["id"] = int(w["id"])
    if "tab" in klucze:
        r["tab"] = int(w["tab"])
    r[POLE_STATUSU] = str(w["status_aplikacji"] or "")
    r["zrodlo"] = str(w["zrodlo"] or "") if "zrodlo" in klucze else ""
    return r


def _wartosc_zapisu(klucz: str, wartosc) -> str:
    if klucz == POLE_OFERTA_POLA and isinstance(wartosc, dict):
        return json.dumps(wartosc, ensure_ascii=False)
    return str(wartosc or "")


def zapisz(db, tab: int, wpisy: list, kol) -> int:
    """Wpisy `{"id", <kolumna Baserow>: wartość}` w otwartej transakcji; wiersz z niepustym statusem pomija. Zwraca liczbę pominiętych."""
    pominiete = 0
    for w in wpisy:
        obecny = db.execute(
            "SELECT TRIM(status_aplikacji), oferta_pola FROM oferty WHERE tab = ? AND id = ?",
            (tab, int(w["id"])),
        ).fetchone()
        if obecny is None or obecny[0]:
            pominiete += 1
            continue
        pola = {
            kol(KLUCZ_KOLUMNY[k]): _wartosc_zapisu(k, v)
            for k, v in w.items()
            if k not in ("id", POLE_STATUSU)
        }
        if obecny[1] == ZNACZNIK_STARY:
            pola.pop(KLUCZ_OFERTA_POLA, None)
        if POLE_STATUSU in w:
            pola["status_aplikacji"] = str(w[POLE_STATUSU])
            pola["status_zrodlo"] = ZRODLO_ODSIEWU
        if pola:
            ustaw = ", ".join(f"{identyfikator(k)} = ?" for k in pola)
            db.execute(
                f"UPDATE oferty SET {ustaw} WHERE tab = ? AND id = ? AND TRIM(status_aplikacji) = ''",
                (*pola.values(), tab, int(w["id"])),
            )
    return pominiete
