"""Tokeny dostępu zewnętrznego agenta (nazwa, zakresy: odczyt/decyzje/baza, stan aktywności) w `stan.db`.

Surowy token jest generowany raz (`cvm_agent_…`) i nigdy nie jest zapisywany w bazie — w tabeli `agent_tokeny`
leży wyłącznie jego skrót SHA-256. W jednym panelu może działać kilku agentów naraz, a każdy token można wyłączyć.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import re
import secrets
import sqlite3

from automat.zapisy_wlasciciela import ZRODLO_WLASCICIELA, zrodlo_wlasciciela
from automat.magazyn_wspolne import NAZWY_AGENTA_WYSYLKI, czy_zrodlo_agenta_decyzji

ZAKRESY = ("odczyt", "decyzje", "baza")
PREFIKS_TOKENA = "cvm_agent_"
_RX_NAZWA = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")

SCHEMAT = """
CREATE TABLE IF NOT EXISTS agent_tokeny (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nazwa TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    zakresy TEXT NOT NULL,
    aktywny INTEGER NOT NULL DEFAULT 1,
    utworzono TEXT NOT NULL,
    wylaczono TEXT NOT NULL DEFAULT ''
);
"""


class BladTokena(ValueError):
    """Niepoprawna nazwa lub zakres tokena agenta."""


def _teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def skrot(surowy: str) -> str:
    """Skrót SHA-256 surowego tokena agenta."""
    return hashlib.sha256(str(surowy).encode("utf-8")).hexdigest()


def sprawdz_nazwe(nazwa: str) -> str:
    """Czyści i sprawdza nazwę agenta używaną później jako `agent:<nazwa>`."""
    czysta = " ".join(str(nazwa or "").split()).strip()
    if not _RX_NAZWA.fullmatch(czysta):
        raise BladTokena(
            "Nazwa agenta musi mieć 1–40 znaków (litery, cyfry, kropka, myślnik, podkreślenie) i zaczynać się od litery lub cyfry."
        )
    if czysta.casefold() in NAZWY_AGENTA_WYSYLKI:
        raise BladTokena(
            f"Nazwa {czysta!r} jest zarezerwowana dla agenta wysyłki; wybierz inną nazwę agenta."
        )
    return czysta


def sprawdz_zakresy(zakresy) -> list[str]:
    """Zwraca znormalizowaną listę zakresów z (`odczyt`, `decyzje`, `baza`); pusta lista to błąd."""
    wynik = []
    for z in zakresy or ():
        s = str(z or "").strip().lower()
        if s not in ZAKRESY:
            raise BladTokena(f"Nieznany zakres tokena: {s!r}")
        if s not in wynik:
            wynik.append(s)
    if not wynik:
        raise BladTokena("Wybierz co najmniej jeden zakres uprawnień (odczyt, decyzje, baza).")
    return wynik


def _wiersz_do_slownika(r) -> dict:
    try:
        zakresy = json.loads(r["zakresy"])
    except (TypeError, ValueError):
        zakresy = []
    return {
        "id": int(r["id"]),
        "nazwa": str(r["nazwa"]),
        "zakresy": list(zakresy) if isinstance(zakresy, list) else [],
        "aktywny": bool(r["aktywny"]),
        "utworzono": str(r["utworzono"]),
        "wylaczono": str(r["wylaczono"]),
    }


def utworz(stan, nazwa: str, zakresy) -> tuple[dict, str]:
    """Tworzy nowy token agenta; zwraca `(wpis_bez_sekretu, surowy_token_do_pokazania_raz)`."""
    czysta = sprawdz_nazwe(nazwa)
    lista_zakr = sprawdz_zakresy(zakresy)
    surowy = PREFIKS_TOKENA + secrets.token_urlsafe(32)
    h = skrot(surowy)
    teraz = _teraz()

    def _zapisz(db):
        cur = db.execute(
            "INSERT INTO agent_tokeny (nazwa, token_hash, zakresy, aktywny, utworzono, wylaczono) "
            "VALUES (?,?,?,1,?,'')",
            (czysta, h, json.dumps(lista_zakr, ensure_ascii=False), teraz),
        )
        db.commit()
        r = db.execute("SELECT * FROM agent_tokeny WHERE id=?", (cur.lastrowid,)).fetchone()
        return _wiersz_do_slownika(r)

    return stan.w_zamku(_zapisz), surowy


def wylacz(stan, token_id: int) -> bool:
    """Wyłącza token o podanym `id` i budzi otwarte strumienie SSE, żeby natychmiast zamknęły połączenie."""
    teraz = _teraz()

    def _zmien(db):
        cur = db.execute(
            "UPDATE agent_tokeny SET aktywny=0, wylaczono=? WHERE id=? AND aktywny=1",
            (teraz, int(token_id)),
        )
        db.commit()
        return cur.rowcount > 0

    wylaczono = stan.w_zamku(_zmien)
    if wylaczono:
        from automat import agent_zdarzenia  # noqa: PLC0415

        agent_zdarzenia.powiadom()
    return wylaczono


def lista(stan) -> list[dict]:
    """Wszystkie tokeny agentów (najnowsze pierwsze), bez sekretów."""

    def _pobierz(db):
        try:
            wiersze = db.execute("SELECT * FROM agent_tokeny ORDER BY id DESC").fetchall()
        except sqlite3.OperationalError:
            return []
        return [_wiersz_do_slownika(r) for r in wiersze]

    return stan.w_zamku(_pobierz)


def sprawdz_token(stan, naglowki) -> dict | None:
    """Weryfikuje `Authorization: Bearer <token>`; zwraca wpis aktywnego tokena albo None."""
    nag = str((naglowki.get("Authorization") if naglowki else "") or "").strip()
    if not nag.startswith("Bearer "):
        return None
    podany = nag[7:].strip()
    if not podany:
        return None
    h = skrot(podany)

    def _znajdz(db):
        try:
            wiersze = db.execute("SELECT * FROM agent_tokeny WHERE aktywny=1").fetchall()
        except sqlite3.OperationalError:
            return None
        for r in wiersze:
            if hmac.compare_digest(str(r["token_hash"]), h):
                return _wiersz_do_slownika(r)
        return None

    return stan.w_zamku(_znajdz)


def ma_zakres(token_info: dict | None, zakres: str) -> bool:
    """Czy sprawdzony token posiada wymagany zakres (`odczyt`, `decyzje`, `baza`)."""
    return bool(token_info and zakres in (token_info.get("zakresy") or ()))


def autor(token_info: dict) -> str:
    """Identyfikator autora decyzji i zmian w bazie: `agent:<nazwa>`."""
    return f"agent:{token_info['nazwa']}"


def nazwy_agentow(stan) -> frozenset[str]:
    """Nazwy agentów z tabeli `agent_tokeny` (bez nazw zarezerwowanych dla agenta wysyłki)."""
    if stan is None or not hasattr(stan, "w_zamku"):
        return frozenset()

    def _pobierz(db):
        try:
            wiersze = db.execute("SELECT DISTINCT nazwa FROM agent_tokeny").fetchall()
        except sqlite3.OperationalError:
            return frozenset()
        return frozenset(
            n for r in wiersze
            if (n := str(r["nazwa"] or "").strip()) and n.casefold() not in NAZWY_AGENTA_WYSYLKI
        )

    return stan.w_zamku(_pobierz)


def czy_decyzja_wlasciciela(
    zrodlo: str,
    stan=None,
    *,
    agenty: set[str] | frozenset[str] | None = None,
) -> bool:
    """Czy źródło należy do właściciela („właściciel…”) albo agenta właściciela z tabeli `agent_tokeny`."""
    s = str(zrodlo or "").strip()
    if zrodlo_wlasciciela(s).startswith(ZRODLO_WLASCICIELA):
        return True
    if not czy_zrodlo_agenta_decyzji(s):
        return False
    nazwa = s[len("agent:") :].strip()
    znane = nazwy_agentow(stan) if agenty is None else agenty
    return nazwa in znane
