"""Obsługa połączenia Server-Sent Events (`GET /<token>/api/agent/zdarzenia`) na pojedynczym połączeniu odczytu.

Każdy otwarty strumień trzyma jedno lekkie połączenie SQLite tylko do odczytu (`mode=ro`, bez migracji),
co cykl sprawdza aktywność tokena i natychmiast zamyka połączenie po jego wyłączeniu.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from automat import agent_zdarzenia as az


def _od_id_db(db, ostatnie_id: int) -> list[dict]:
    try:
        return [az._wiersz_zdarzenia(r) for r in db.execute("SELECT * FROM agent_zdarzenia WHERE id > ? ORDER BY id", (int(ostatnie_id),))]
    except sqlite3.OperationalError:
        return []


def _ostatnie_id_db(db) -> int:
    try:
        r = db.execute("SELECT COALESCE(MAX(id), 0) AS m FROM agent_zdarzenia").fetchone()
        return int(r["m"]) if r else 0
    except sqlite3.OperationalError:
        return 0


def _token_aktywny_db(db, token_id: int) -> bool:
    try:
        r = db.execute("SELECT aktywny FROM agent_tokeny WHERE id=?", (int(token_id),)).fetchone()
        return bool(r and r["aktywny"])
    except sqlite3.OperationalError:
        return False


def _otworz_odczyt(sciezka_db: str | Path | None, stan_fabryka):
    """Zwraca `(wykonaj, zamknij)` dla jednego lekkiego połączenia odczytu (bez migracji i BEGIN IMMEDIATE)."""
    if sciezka_db and str(sciezka_db) != ":memory:":
        plik = Path(sciezka_db).expanduser()
        if plik.is_file():
            conn = sqlite3.connect(
                plik.resolve().as_uri() + "?mode=ro",
                uri=True,
                isolation_level=None,
                timeout=5.0,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            return (lambda fn: fn(conn)), conn.close
    s = stan_fabryka()
    return s.w_zamku, s.zamknij


def _formatuj_sse(z: dict) -> bytes:
    dane = json.dumps(z, ensure_ascii=False)
    return f"id: {z['id']}\nevent: {z['rodzaj']}\ndata: {dane}\n\n".encode("utf-8")


def strumien_sse(
    handler,
    stan_fabryka,
    stop_event: threading.Event | None = None,
    *,
    last_event_id: int | None = None,
    heartbeat_s: float = az.CO_PODTRZYMANIE_S,
    poll_s: float = az.CO_ODPYTANIE_S,
    token_id: int | None = None,
    sciezka_db: str | Path | None = None,
) -> None:
    """Utrzymuje połączenie SSE na jednym połączeniu odczytu; zamyka je natychmiast po wyłączeniu tokena."""
    wykonaj, zamknij = _otworz_odczyt(sciezka_db, stan_fabryka)
    try:
        kursor = int(last_event_id) if last_event_id is not None else wykonaj(_ostatnie_id_db)
        zalegle = wykonaj(lambda d: _od_id_db(d, kursor)) if last_event_id is not None else []

        handler.send_response(200)
        for n, w in (
            ("Content-Type", "text/event-stream; charset=utf-8"),
            ("Cache-Control", "no-cache"),
            ("Connection", "keep-alive"),
            ("X-Accel-Buffering", "no"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
        ):
            handler.send_header(n, w)
        handler.end_headers()
        handler.close_connection = True

        try:
            handler.wfile.write(b": polaczono\n\n")
            if token_id is not None and not wykonaj(lambda d: _token_aktywny_db(d, token_id)):
                return
            for z in zalegle:
                handler.wfile.write(_formatuj_sse(z))
                kursor = max(kursor, int(z["id"]))
            handler.wfile.flush()

            ostatni_ping = time.monotonic()
            while not (stop_event and stop_event.is_set()):
                with az._SYGNAL:
                    az._SYGNAL.wait(timeout=poll_s)
                if stop_event and stop_event.is_set():
                    break
                if token_id is not None and not wykonaj(lambda d: _token_aktywny_db(d, token_id)):
                    break
                nowe = wykonaj(lambda d: _od_id_db(d, kursor))
                if nowe:
                    for z in nowe:
                        handler.wfile.write(_formatuj_sse(z))
                        kursor = max(kursor, int(z["id"]))
                    handler.wfile.flush()
                    ostatni_ping = time.monotonic()
                elif time.monotonic() - ostatni_ping >= heartbeat_s:
                    handler.wfile.write(b": ping\n\n")
                    handler.wfile.flush()
                    ostatni_ping = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return
    finally:
        zamknij()


def _wstaw_cykl_koniec_db(db, czas: str, bieg_id: str, payload: str) -> int:
    db.executescript(az.SCHEMAT)
    if bieg_id:
        ostatnie = db.execute(
            "SELECT dane FROM agent_zdarzenia WHERE rodzaj='cykl_koniec' ORDER BY id DESC LIMIT 20"
        ).fetchall()
        for r in ostatnie:
            try:
                d = json.loads(r["dane"] or "{}")
            except (TypeError, ValueError):
                continue
            if isinstance(d, dict) and d.get("bieg_id") == bieg_id:
                return 0
    cur = db.execute(
        "INSERT INTO agent_zdarzenia (czas, rodzaj, tab, wiersz, dane) VALUES (?,?,NULL,NULL,?)",
        (czas, "cykl_koniec", payload),
    )
    az._przytnij(db)
    db.commit()
    return int(cur.lastrowid)


def emituj_cykl_koniec(
    stan_lub_sciezka,
    *,
    bieg_id: str = "",
    cykl_id: str = "",
    kto: str = "",
    kod: int = 0,
    nowe_oferty: int = 0,
) -> int:
    """Emituje zdarzenie `cykl_koniec` po zakończeniu cyklu (z deduplikacją po `bieg_id`)."""
    czas = az._teraz()
    bid = str(bieg_id or cykl_id or "")
    dane = {
        "bieg_id": bid,
        "cykl": str(cykl_id or bid),
        "kto": str(kto or ""),
        "kod": int(kod),
        "nowe_oferty": int(nowe_oferty),
    }
    payload = json.dumps(dane, ensure_ascii=False)
    nowe_id = 0
    if hasattr(stan_lub_sciezka, "w_zamku"):
        try:
            nowe_id = stan_lub_sciezka.w_zamku(lambda db: _wstaw_cykl_koniec_db(db, czas, bid, payload))
        except sqlite3.OperationalError:
            nowe_id = 0
    elif stan_lub_sciezka and str(stan_lub_sciezka) != ":memory:":
        try:
            plik = Path(stan_lub_sciezka).expanduser()
            plik.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(plik), timeout=5.0)
            conn.row_factory = sqlite3.Row
            try:
                nowe_id = _wstaw_cykl_koniec_db(conn, czas, bid, payload)
            finally:
                conn.close()
        except (sqlite3.Error, OSError):
            nowe_id = 0
    az.powiadom()
    return nowe_id
