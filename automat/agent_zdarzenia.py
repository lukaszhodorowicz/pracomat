"""Strumień zdarzeń SSE (`zdarzenia`) oraz lista pytań zostawionych właścicielowi (`agent_pominiete`) w `stan.db`.

Zdarzenia mają rosnący numer `id` w tabeli `agent_zdarzenia`, więc ponowne połączenie z nagłówkiem `Last-Event-ID`
dostaje wszystkie przegapione zdarzenia (także po restarcie procesu albo zapisie przez osobny proces potoku).
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import threading

CO_PODTRZYMANIE_S = 30.0
CO_ODPYTANIE_S = 0.25
MAKS_ZDARZEN = 2000

_SYGNAL = threading.Condition()

SCHEMAT = """
CREATE TABLE IF NOT EXISTS agent_zdarzenia (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    czas TEXT NOT NULL,
    rodzaj TEXT NOT NULL,
    tab INTEGER,
    wiersz INTEGER,
    dane TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS agent_zgloszone_wyboru (
    tab INTEGER NOT NULL,
    wiersz INTEGER NOT NULL,
    czas TEXT NOT NULL,
    PRIMARY KEY (tab, wiersz)
);
CREATE TABLE IF NOT EXISTS agent_pominiete (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    czas TEXT NOT NULL,
    agent TEXT NOT NULL,
    tab INTEGER NOT NULL,
    wiersz INTEGER NOT NULL,
    rozstrzygniecie_id TEXT NOT NULL DEFAULT '',
    uzasadnienie TEXT NOT NULL DEFAULT '',
    UNIQUE (agent, tab, wiersz, rozstrzygniecie_id)
);
"""


def _teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def powiadom() -> None:
    """Budzi otwarte wątki SSE w tym samym procesie natychmiast po zapisaniu nowego zdarzenia."""
    with _SYGNAL:
        _SYGNAL.notify_all()


def _wiersz_zdarzenia(r) -> dict:
    try:
        dodatkowe = json.loads(r["dane"] or "{}")
    except (TypeError, ValueError):
        dodatkowe = {}
    if not isinstance(dodatkowe, dict):
        dodatkowe = {}
    return {
        "id": int(r["id"]),
        "czas": str(r["czas"]),
        "rodzaj": str(r["rodzaj"]),
        "tab": int(r["tab"]) if r["tab"] is not None else None,
        "wiersz": int(r["wiersz"]) if r["wiersz"] is not None else None,
        **dodatkowe,
    }


def _przytnij(db, maks: int | None = None) -> None:
    """Ogranicza liczbę wierszy w `agent_zdarzenia` do `MAKS_ZDARZEN`, zachowując rosnące `id` (AUTOINCREMENT)."""
    limit = MAKS_ZDARZEN if maks is None else int(maks)
    if limit <= 0:
        return
    prog = db.execute("SELECT id FROM agent_zdarzenia ORDER BY id DESC LIMIT 1 OFFSET ?", (limit,)).fetchone()
    if prog is not None:
        db.execute("DELETE FROM agent_zdarzenia WHERE id <= ?", (int(prog["id"]),))


def wstaw(db, czas: str, rodzaj: str, tab: int | None, wiersz: int | None, dane: dict | None) -> int:
    """Dopisuje zdarzenie w transakcji wywołującego."""
    payload = json.dumps(dane or {}, ensure_ascii=False)
    cur = db.execute(
        "INSERT INTO agent_zdarzenia (czas, rodzaj, tab, wiersz, dane) VALUES (?,?,?,?,?)",
        (czas, rodzaj, tab, wiersz, payload),
    )
    _przytnij(db)
    return int(cur.lastrowid)


def dopisz(stan, rodzaj: str, tab: int | None = None, wiersz: int | None = None, dane: dict | None = None) -> int:
    """Zapisuje zdarzenie do `agent_zdarzenia` i budzi otwarte połączenia SSE; zwraca numer zdarzenia."""

    def _wstaw(db):
        try:
            with db:
                return wstaw(db, _teraz(), rodzaj, tab, wiersz, dane)
        except sqlite3.OperationalError:
            return 0

    nowe_id = stan.w_zamku(_wstaw)
    if nowe_id:
        powiadom()
    return nowe_id


def od_id(stan, ostatnie_id: int) -> list[dict]:
    """Zdarzenia o numerze większym od `ostatnie_id`, w kolejności rosnącej."""

    def _czytaj(db):
        try:
            return [_wiersz_zdarzenia(r) for r in db.execute("SELECT * FROM agent_zdarzenia WHERE id > ? ORDER BY id", (int(ostatnie_id),))]
        except sqlite3.OperationalError:
            return []

    return stan.w_zamku(_czytaj)


def ostatnie_id(stan) -> int:
    """Najwyższy numer zdarzenia w `agent_zdarzenia` (0, gdy brak zdarzeń)."""

    def _pobierz(db):
        try:
            r = db.execute("SELECT COALESCE(MAX(id), 0) AS m FROM agent_zdarzenia").fetchone()
            return int(r["m"]) if r else 0
        except sqlite3.OperationalError:
            return 0

    return stan.w_zamku(_pobierz)


def zostaw_wlascicielowi(stan, agent_nazwa: str, tab: int, wiersz: int, rozstrzygniecie_id: str = "", uzasadnienie: str = "") -> dict:
    """Oznacza pytanie lub ofertę jako zostawione właścicielowi przez tego agenta (znika z jego `czeka`)."""
    czas, rid, uzas = _teraz(), str(rozstrzygniecie_id or "").strip(), " ".join(str(uzasadnienie or "").split())

    def _zapisz(db):
        db.execute(
            "INSERT INTO agent_pominiete (czas, agent, tab, wiersz, rozstrzygniecie_id, uzasadnienie) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(agent, tab, wiersz, rozstrzygniecie_id) DO UPDATE SET czas=excluded.czas, uzasadnienie=excluded.uzasadnienie",
            (czas, str(agent_nazwa), int(tab), int(wiersz), rid, uzas),
        )
        db.commit()

    stan.w_zamku(_zapisz)
    return {"agent": str(agent_nazwa), "tab": int(tab), "wiersz": int(wiersz), "rozstrzygniecie_id": rid, "uzasadnienie": uzas, "czas": czas}


def pominiete_przez(stan, agent_nazwa: str) -> set[tuple[int, int, str]]:
    """Zbiór `(tab, wiersz, rozstrzygniecie_id)` zostawionych właścicielowi przez podanego agenta."""

    def _czytaj(db):
        try:
            return {(int(r["tab"]), int(r["wiersz"]), str(r["rozstrzygniecie_id"])) for r in db.execute("SELECT tab, wiersz, rozstrzygniecie_id FROM agent_pominiete WHERE agent=?", (str(agent_nazwa),))}
        except sqlite3.OperationalError:
            return set()

    return stan.w_zamku(_czytaj)


def strumien_sse(*a, **kw) -> None:
    """Deleguje połączenie Server-Sent Events do `agent_sse.strumien_sse`."""
    from automat import agent_sse  # noqa: PLC0415

    return agent_sse.strumien_sse(*a, **kw)


def przygotuj_baze(surowe) -> None:
    """Tworzy tabele API agenta oraz bezpiecznie dokłada kolumnę `decyzje.uzasadnienie`."""
    from automat import agent_propozycje, agent_tokeny, api_agenta_cykl  # noqa: PLC0415

    surowe.executescript(agent_tokeny.SCHEMAT + SCHEMAT + agent_propozycje.SCHEMAT + api_agenta_cykl.SCHEMAT)
    kolumny = {r[1] for r in surowe.execute("PRAGMA table_info(decyzje)")}
    if "uzasadnienie" not in kolumny:
        surowe.execute("ALTER TABLE decyzje ADD COLUMN uzasadnienie TEXT NOT NULL DEFAULT ''")
        surowe.commit()


def emituj_stan(stan, tab: int, wiersz: int, do: str, powod: str) -> None:
    """Emituje zdarzenie SSE przy przejściu stanu oraz zamyka nieaktualne propozycje oferty."""
    if do in ("WYBRANA", "ZWIAD", "CV_W_TOKU", "DO_WYSYLKI", "W_WYSYLCE", "ODRZUCONA", "WYSLANA", "WYSLANA_NIEPOTWIERDZONA"):
        from automat import agent_propozycje  # noqa: PLC0415

        agent_propozycje.zamknij_dla_oferty(stan, tab, wiersz, z_pytaniami=do in ("ODRZUCONA", "WYSLANA", "WYSLANA_NIEPOTWIERDZONA"))
    rodzaje = {
        "DECYZJA": "oferta_decyzja",
        "ZATRZYMANA": "oferta_zatrzymana",
        "CV_GOTOWE": "cv_gotowe",
        "CZEKA_NA_ODPOWIEDZI": "oferta_czeka",
    }
    rodzaj = rodzaje.get(do)
    if not rodzaj:
        return
    dane = {"oferta": f"{tab}/{wiersz}", "stan": do, "powod": powod, "rozstrzygniecia_ids": []}
    if do == "DECYZJA" and getattr(stan, "wyniki", None) is not None:
        from automat import rozstrzygniecia as roz, teczka  # noqa: PLC0415

        kat = teczka.znajdz(stan.wyniki, tab, wiersz)
        otw = roz.otwarte(kat, wstrzymuje=True) if kat else []
        dane["rozstrzygniecia_ids"] = [str(r["id"]) for r in otw]
        if otw:
            dane["krok"] = str(otw[0].get("krok") or "")
    dopisz(stan, rodzaj, tab, wiersz, dane)


def emituj_bieg(stan, wynik) -> None:
    """Emituje zdarzenia `oferta_do_wyboru` wyłącznie dla ofert, których jeszcze nie zgłoszono."""
    if not isinstance(wynik, dict):
        return
    kandydaci = []
    for kl in ("kolejka", "do_potwierdzenia"):
        for o in wynik.get(kl) or ():
            if isinstance(o, dict) and o.get("tab") is not None and o.get("id") is not None:
                tab_i, wid_i = int(o["tab"]), int(o["id"])
                kandydaci.append(
                    (
                        tab_i,
                        wid_i,
                        {"oferta": f"{tab_i}/{wid_i}", "firma": str(o.get("firma") or ""), "tytul": str(o.get("tytul") or ""), "rozstrzygniecia_ids": []},
                    )
                )
    if not kandydaci:
        return
    czas = _teraz()

    def _wstaw(db):
        dodano = 0
        try:
            for tab_i, wid_i, dane in kandydaci:
                cur = db.execute(
                    "INSERT OR IGNORE INTO agent_zgloszone_wyboru (tab, wiersz, czas) VALUES (?,?,?)",
                    (tab_i, wid_i, czas),
                )
                if cur.rowcount == 0:
                    continue
                if db.execute(
                    "SELECT 1 FROM agent_zdarzenia WHERE rodzaj='oferta_do_wyboru' AND tab=? AND wiersz=? LIMIT 1",
                    (tab_i, wid_i),
                ).fetchone():
                    continue
                db.execute(
                    "INSERT INTO agent_zdarzenia (czas, rodzaj, tab, wiersz, dane) VALUES (?,?,?,?,?)",
                    (czas, "oferta_do_wyboru", tab_i, wid_i, json.dumps(dane, ensure_ascii=False)),
                )
                dodano += 1
            if dodano:
                _przytnij(db)
            db.commit()
            return dodano
        except sqlite3.OperationalError:
            return 0

    if stan.w_zamku(_wstaw):
        powiadom()


def emituj_luki(stan, oferta: dict | None, krok: str, nowe: list[dict]) -> None:
    """Emituje zdarzenie `nowe_rozstrzygniecie` dla nieblokujących pytań z oceny."""
    if not (stan and nowe and isinstance(oferta, dict)):
        return
    tab_i = oferta.get("tab")
    wid_i = oferta.get("id") if oferta.get("id") is not None else oferta.get("wiersz")
    if tab_i is not None and wid_i is not None:
        dopisz(
            stan, "nowe_rozstrzygniecie", int(tab_i), int(wid_i),
            {"oferta": f"{int(tab_i)}/{int(wid_i)}", "wstrzymuje": False, "krok": krok, "rozstrzygniecia_ids": [str(r["id"]) for r in nowe]},
        )


def emituj_cykl_koniec(*a, **kw) -> int:
    """Deleguje emisję zdarzenia `cykl_koniec` (z deduplikacją po `bieg_id`) do `agent_sse.emituj_cykl_koniec`."""
    from automat import agent_sse  # noqa: PLC0415

    return agent_sse.emituj_cykl_koniec(*a, **kw)
