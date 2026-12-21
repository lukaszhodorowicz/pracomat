"""Trwały zapis trwającego kroku i incydentu wymagającego reakcji."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from automat import slad_etapy
from automat import agent_zdarzenia, blokada, straznik_przerwanie

DOMYSLNY_PROG_MIN = 30
SCHEMAT = """
CREATE TABLE IF NOT EXISTS straznik_krokow (
    tab INTEGER NOT NULL,
    wiersz INTEGER NOT NULL,
    ident TEXT NOT NULL UNIQUE,
    krok TEXT NOT NULL,
    od_kiedy TEXT NOT NULL,
    aktywny INTEGER NOT NULL DEFAULT 1,
    rodzaj TEXT NOT NULL DEFAULT '',
    przyczyna TEXT NOT NULL DEFAULT '',
    czas TEXT NOT NULL DEFAULT '',
    bieg TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (tab, wiersz)
);
CREATE TABLE IF NOT EXISTS podkroki (
    ident TEXT NOT NULL,
    nazwa TEXT NOT NULL,
    od_kiedy TEXT NOT NULL,
    PRIMARY KEY (ident, nazwa)
);
CREATE TRIGGER IF NOT EXISTS usun_podkroki AFTER DELETE ON straznik_krokow
BEGIN
    DELETE FROM podkroki WHERE ident=OLD.ident;
END;
"""

def rozpocznij(stan, tab: int, wiersz: int, krok: str, od_kiedy: str, *, bieg: str = "") -> str:
    ident = uuid4().hex

    def zapisz(db):
        with db:
            db.execute("DELETE FROM podkroki WHERE ident IN (SELECT ident FROM straznik_krokow WHERE tab=? AND wiersz=?)", (tab, wiersz))
            db.execute(
                "INSERT OR REPLACE INTO straznik_krokow (tab, wiersz, ident, krok, od_kiedy, bieg) VALUES (?,?,?,?,?,?)",
                (tab, wiersz, ident, krok, od_kiedy, bieg),
            )

            agent_zdarzenia.wstaw(db, od_kiedy, "postep_oferty", tab, wiersz,
                                  {"krok": krok, "bieg_kroku": ident, "stan": "trwa", "od_kiedy": od_kiedy})
    stan.w_zamku(zapisz)
    agent_zdarzenia.powiadom()
    return ident


def _podkrok(stan, ident: str, nazwa: str, trwa: bool) -> None:
    czas = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def zapisz(db):
        with db:
            db.execute("BEGIN IMMEDIATE")
            r = db.execute("SELECT * FROM straznik_krokow WHERE ident=? AND aktywny=1", (ident,)).fetchone()
            if r is None:
                return False
            od_kiedy = czas
            if trwa:
                db.execute("INSERT OR REPLACE INTO podkroki VALUES (?,?,?)", (ident, nazwa, czas))
            else:
                pod = db.execute("SELECT od_kiedy FROM podkroki WHERE ident=? AND nazwa=?", (ident, nazwa)).fetchone()
                if not pod:
                    return False
                od_kiedy = pod["od_kiedy"]
                db.execute("DELETE FROM podkroki WHERE ident=? AND nazwa=?", (ident, nazwa))
            agent_zdarzenia.wstaw(db, czas, "postep_oferty", r["tab"], r["wiersz"], {
                "krok": r["krok"], "bieg_kroku": ident, "podkrok": nazwa,
                "stan": "trwa" if trwa else "koniec", "od_kiedy": od_kiedy,
            })
            return True

    if stan.w_zamku(zapisz):
        agent_zdarzenia.powiadom()


def podkrok(stan, ident: str, nazwa: str) -> None:
    _podkrok(stan, ident, nazwa, True)


@contextmanager
def etap(k, nazwa: str):
    ident = getattr(k, "ident_kroku", "")
    if ident:
        podkrok(k.stan, ident, nazwa)
    try:
        yield
    finally:
        if ident:
            _podkrok(k.stan, ident, nazwa, False)


def biezacy(stan, tab: int, wiersz: int) -> dict | None:
    def czytaj(db):
        try:
            r = db.execute("SELECT * FROM straznik_krokow WHERE tab=? AND wiersz=? AND aktywny=1", (tab, wiersz)).fetchone()
        except sqlite3.OperationalError:  # baza tylko do odczytu sprzed migracji strażnika
            return None
        if not r:
            return None
        ma_podkroki = db.execute("SELECT 1 FROM sqlite_master WHERE name='podkroki'").fetchone()
        pod = db.execute("SELECT nazwa, od_kiedy FROM podkroki WHERE ident=? ORDER BY rowid", (r["ident"],)) if ma_podkroki else ()
        return {**dict(r), "podkroki": [dict(p) for p in pod]}

    return stan.w_zamku(czytaj)


def aplikacje_w_pracy(stan) -> list:
    def czytaj(db):
        try:
            return [dict(r) for r in db.execute(
                "SELECT a.* FROM aplikacje a JOIN straznik_krokow k USING(tab, wiersz) WHERE k.aktywny=1"
            )]
        except sqlite3.OperationalError:
            return []

    return stan.w_zamku(czytaj)


def _dane(r) -> dict:
    tab, wiersz = r["tab"], r["wiersz"]
    return {
        "tab": tab, "wiersz": wiersz, "oferta": f"{tab}/{wiersz}",
        "krok": r["krok"], "od_kiedy": r["od_kiedy"],
        "przyczyna": r["przyczyna"], "powod": r["przyczyna"],
    }


def _zglos(db, r, rodzaj: str, przyczyna: str, *, aktywny: bool) -> bool:
    czas = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute(
        "UPDATE straznik_krokow SET rodzaj=?, przyczyna=?, aktywny=?, czas=? WHERE ident=?",
        (rodzaj, przyczyna, aktywny, r["czas"] if r["rodzaj"] == rodzaj else czas, r["ident"]),
    )
    if r["rodzaj"] == rodzaj:
        return False
    dane = _dane(dict(r, przyczyna=przyczyna))
    agent_zdarzenia.wstaw(db, czas, rodzaj, r["tab"], r["wiersz"], dane)
    return True


def _za_dlugo(r, prog_min: int, teraz: datetime) -> bool:
    poczatek = datetime.fromisoformat(r["od_kiedy"])
    return (teraz - poczatek).total_seconds() > prog_min * 60


def prog(kon) -> int:
    wartosc = kon["potok"].get("alarm_kroku_min")
    return wartosc if type(wartosc) is int and wartosc > 0 else DOMYSLNY_PROG_MIN


def opis_bledu(wynik: str, blad: BaseException | None = None) -> str:
    """Bezpieczny opis błędu kroku do API i panelu: klasa wyjątku bez surowej treści (bez sekretów)."""
    nazwa = type(blad).__name__ if blad is not None else ""
    if wynik == "czas":
        return f"przekroczony czas ({nazwa})" if nazwa else "przekroczony czas kroku"
    return nazwa or "nieoczekiwany błąd podczas wykonywania kroku"


def zakoncz(
    stan, ident: str, *, wynik: str = "ok", prog_min: int | None = None, blad: BaseException | None = None,
    zapis_kroku: tuple[int, int, dict] | None = None,
) -> None:
    def zapisz(db):
        with db:
            db.execute("BEGIN IMMEDIATE")
            if zapis_kroku:
                stan.zapisz_krok(*zapis_kroku, zatwierdz=False)
            r = db.execute("SELECT * FROM straznik_krokow WHERE ident=?", (ident,)).fetchone()
            if r is None:
                return False
            db.execute("DELETE FROM podkroki WHERE ident=?", (ident,))
            if r["aktywny"] and not r["rodzaj"] and prog_min is not None:
                if _za_dlugo(r, prog_min, datetime.now(timezone.utc)):
                    _zglos(db, r, "oferta_utknela", "za długo", aktywny=True)
            agent_zdarzenia.wstaw(db, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "postep_oferty", r["tab"], r["wiersz"], {
                                      "krok": r["krok"], "bieg_kroku": ident, "stan": "koniec",
                                      "wynik": wynik, "od_kiedy": r["od_kiedy"],
                                  })
            if wynik in ("blad", "czas"):
                # Tekst wyjątku może zawierać nagłówki, tokeny lub treść zapytania.
                _zglos(db, r, "krok_blad", opis_bledu(wynik, blad), aktywny=False)
                return True
            db.execute("DELETE FROM straznik_krokow WHERE ident=?", (ident,))
            return True

    if stan.w_zamku(zapisz):
        agent_zdarzenia.powiadom()


def sprawdz(kon, stan, *, po_przejeciu_blokady: bool = False) -> None:
    """Sprawdza kroki także przy braku obserwatorów SSE. Potok wywołuje po przejęciu zamka po poprzedniku."""
    if stan.tylko_odczyt:
        return
    if stan.w_zamku(lambda db: _sprawdz_db(kon, db, po_przejeciu_blokady)):
        agent_zdarzenia.powiadom()


def _sprawdz_db(kon, db, po_przejeciu_blokady: bool = False) -> bool:
    if not db.execute("SELECT 1 FROM straznik_krokow WHERE aktywny=1 LIMIT 1").fetchone():
        return False
    plik = Path(kon["sciezki.stan_db"]).expanduser().with_name("potok.lock")
    prog_min = prog(kon)
    with db:
        db.execute("BEGIN IMMEDIATE")
        wiersze = db.execute("SELECT * FROM straznik_krokow WHERE aktywny=1").fetchall()
        osierocony = po_przejeciu_blokady or not blokada.zajeta(plik)
        teraz = datetime.now(timezone.utc)
        zmiana = False
        for r in wiersze:
            if osierocony:
                straznik_przerwanie.zapisz(db, r, teraz)
                zmiana |= _zglos(db, r, "oferta_utknela", "proces padł", aktywny=False)
            elif not r["rodzaj"] and _za_dlugo(r, prog_min, teraz):
                zmiana |= _zglos(db, r, "oferta_utknela", "za długo", aktywny=True)
        return zmiana


def _osierocone_db(db) -> list:
    return db.execute(
        "SELECT k.tab, k.wiersz, k.krok FROM straznik_krokow k JOIN aplikacje a USING(tab, wiersz) "
        "WHERE k.przyczyna='proces padł' AND a.stan IN ('ZWIAD', 'CV_W_TOKU')"
    ).fetchall()


def osierocone(stan) -> dict[tuple[int, int], str]:
    return {(r["tab"], r["wiersz"]): r["krok"] for r in stan.w_zamku(_osierocone_db)}


def _zatrzymaj_osierocone(kon, plik: Path) -> None:
    from automat import stan as st  # Stan korzysta ze schematu strażnika.

    uchwyt = blokada.zajmij(plik.with_name("potok.lock"))
    if uchwyt is None:
        return
    with uchwyt:
        stan = st.Stan(plik, kon.poziom)
        try:
            for (tab, wiersz), krok in osierocone(stan).items():
                try:
                    powod = f"bieg przerwany na kroku {krok}"
                    stan.przejdz(tab, wiersz, st.ZATRZYMANA, "automat", powod)
                    slad_etapy.przerwany(kon, tab, wiersz, powod)
                except st.PrzejscieZabronione:
                    # Właściciel mógł już odrzucić ofertę.
                    continue
        finally:
            stan.zamknij()


def sprawdz_plik(kon) -> None:
    """Lekka kontrola serwera panelu, bez powtarzania migracji przy każdym sprawdzeniu."""
    plik = Path(kon["sciezki.stan_db"]).expanduser().absolute()
    if not plik.is_file():
        return
    try:
        db = sqlite3.connect(plik.as_uri() + "?mode=rw", uri=True, timeout=0.1)
        try:
            db.row_factory = sqlite3.Row
            zmiana = _sprawdz_db(kon, db)
            sa_osierocone = bool(_osierocone_db(db))
        finally:
            db.close()
        if sa_osierocone:
            _zatrzymaj_osierocone(kon, plik)
    except (sqlite3.OperationalError, OSError):
        # Baza może być jeszcze przed migracją albo zajęta przez zapis potoku.
        return
    if zmiana:
        agent_zdarzenia.powiadom()


def pozycje(stan) -> list[dict]:
    def czytaj(db):
        try:
            wiersze = db.execute(
                "SELECT k.*, a.firma, a.tytul, a.stan FROM straznik_krokow k JOIN aplikacje a USING(tab, wiersz) "
                "WHERE k.rodzaj<>'' ORDER BY k.czas DESC",
            ).fetchall()
        except sqlite3.OperationalError:
            return []
        return [
            {**_dane(r), "id": f'{r["rodzaj"]}:{r["ident"]}', "rodzaj": r["rodzaj"],
             "czas": r["czas"], "firma": r["firma"], "tytul": r["tytul"], "stan": r["stan"],
             "wstrzymuje": not r["aktywny"], "rozstrzygniecie_id": ""}
            for r in wiersze
        ]

    return stan.w_zamku(czytaj)
