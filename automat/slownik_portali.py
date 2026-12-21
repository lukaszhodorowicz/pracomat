"""Słownik portali w pliku magazynu SQLite: jak szuka każdy portal, jego podziały i nazwy stanowisk z ofert.

Trzy tabele obok `oferty`: `slownik_portale` (opis z `OPIS` modułu źródła, daty odświeżeń i ostatni błąd listy),
`slownik_podzialy` (podziały z ofert albo z portalu, każdy z datą sprawdzenia) oraz `slownik_wystapienia`
(klucz oferty przy tytule albo podziale; liczba i ostatnie wystąpienie liczą się z okna `OKNO_DNI`).
Odświeżanie z ofert (`dopisz_z_ofert`) idzie po każdym biegu czujki, pełne listy z portali raz w tygodniu
(`automat/slownik_portali_tydzien.py`). Błąd pobrania listy zostawia poprzednią listę z jej datą.
Odczyt (`odczyt`) jest wspólny dla API agenta i widoku w Ustawieniach.
"""

from __future__ import annotations

import datetime
import re
import sqlite3
from pathlib import Path

OKNO_DNI = 30
Z_OFERT, Z_PORTALU = "oferty", "portal"
BEZ_LISTY = "Portal nie udostępnia listy podziałów: podziały pochodzą tylko z pobranych ofert."
SCHEMAT = """
CREATE TABLE IF NOT EXISTS slownik_portale (
    portal TEXT PRIMARY KEY, sposob TEXT NOT NULL DEFAULT '', jezyk TEXT NOT NULL DEFAULT '',
    zdalna INTEGER NOT NULL DEFAULT 0, opis TEXT NOT NULL DEFAULT '', lista_podzialow TEXT NOT NULL DEFAULT '',
    odswiezono_z_ofert TEXT NOT NULL DEFAULT '', odswiezono_z_portalu TEXT NOT NULL DEFAULT '',
    proba_z_portalu TEXT NOT NULL DEFAULT '', blad_z_portalu TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS slownik_podzialy (
    portal TEXT NOT NULL, zrodlo TEXT NOT NULL, nazwa TEXT NOT NULL, kod TEXT NOT NULL DEFAULT '',
    nadrzedny TEXT NOT NULL DEFAULT '', sprawdzono TEXT NOT NULL, PRIMARY KEY (portal, zrodlo, nazwa, nadrzedny));
CREATE TABLE IF NOT EXISTS slownik_wystapienia (
    portal TEXT NOT NULL, rodzaj TEXT NOT NULL, nazwa TEXT NOT NULL, klucz TEXT NOT NULL, czas TEXT NOT NULL,
    PRIMARY KEY (portal, rodzaj, nazwa, klucz));
CREATE INDEX IF NOT EXISTS slownik_wystapienia_czas ON slownik_wystapienia (czas);
"""


def teraz_iso(teraz: datetime.datetime | None = None) -> str:
    """Czas w UTC (ISO, sekundy): porównania okna idą na tekście, więc wszystkie wpisy mają tę samą strefę."""
    t = teraz or datetime.datetime.now(datetime.timezone.utc)
    t = t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)
    return t.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def plik_slownika(dane: dict) -> Path | None:
    """Plik bazy programu tej instalacji: magazyn SQLite z `automat.toml`, a przy innym magazynie stan.db."""
    if dane.get("magazyn", "sqlite") == "sqlite" and (dane.get("sqlite") or {}).get("plik"):
        return Path(dane["sqlite"]["plik"]).expanduser()
    plik = (dane.get("sciezki") or {}).get("stan_db")
    return Path(plik).expanduser() if plik else None


def magazyn_w_pliku(dane: dict) -> bool:
    """Czy `plik_slownika` to plik magazynu ofert SQLite (a nie stan.db przy innym magazynie)."""
    return dane.get("magazyn", "sqlite") == "sqlite" and bool((dane.get("sqlite") or {}).get("plik"))


def otworz(plik: str | Path) -> sqlite3.Connection:
    """Połączenie z założonymi tabelami słownika (plik powstaje, gdy go brak)."""
    sciezka = Path(plik).expanduser()
    if str(plik) != ":memory:":
        sciezka.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(plik) if str(plik) == ":memory:" else str(sciezka), timeout=30, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMAT)
    db.commit()
    return db


def otworz_do_odczytu(plik: str | Path) -> sqlite3.Connection | None:
    """Połączenie tylko do odczytu; None, gdy pliku albo tabel słownika jeszcze nie ma."""
    sciezka = Path(plik).expanduser()
    if not sciezka.is_file():
        return None
    db = sqlite3.connect(f"file:{sciezka}?mode=ro", uri=True, timeout=30, check_same_thread=False)
    db.row_factory = sqlite3.Row
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='slownik_portale'").fetchone():
        db.close()
        return None
    return db


def zapisz_opisy(db: sqlite3.Connection, opisy: dict) -> None:
    """Opis każdego portalu z `OPIS` modułu źródła (nadpisuje opis, zostawia daty odświeżeń).

    `zdalna` równe None (zależy od ustawień portalu, których ten bieg nie zna) zostawia zapisaną wartość.
    """
    for portal, o in opisy.items():
        zdalna = None if o.get("zdalna") is None else int(bool(o.get("zdalna")))
        db.execute(
            "INSERT INTO slownik_portale (portal, sposob, jezyk, zdalna, opis, lista_podzialow) VALUES (?,?,?,COALESCE(?, 0),?,?) "
            "ON CONFLICT(portal) DO UPDATE SET sposob=excluded.sposob, jezyk=excluded.jezyk, "
            "zdalna=CASE WHEN ? IS NULL THEN slownik_portale.zdalna ELSE excluded.zdalna END, "
            "opis=excluded.opis, lista_podzialow=excluded.lista_podzialow",
            (portal, o.get("sposob", ""), o.get("jezyk", ""), zdalna, o.get("opis", ""), o.get("lista_podzialow", ""), zdalna),
        )
    db.commit()


def dopisz_z_ofert(db: sqlite3.Connection, probki: dict, teraz: datetime.datetime | None = None) -> int:
    """Tytuły i podziały pobranych ofert: `probki` to {portal: [(klucz, tytuł, [podziały])]}; zwraca liczbę ofert.

    Podział to nazwa albo para (nazwa, nadrzędny podział), np. kategoria Himalayas z jej kategorią nadrzędną.

    To samo ogłoszenie widziane w kolejnych biegach przesuwa tylko datę ostatniego wystąpienia (liczba to liczba ofert
    z okna `OKNO_DNI`, nie liczba biegów). Wystąpienia starsze niż okno wypadają.
    """
    czas = teraz_iso(teraz)
    ile = 0
    for portal, lista in probki.items():
        for klucz, tytul, podzialy in lista:
            ile += 1
            podzialy = [(p, "") if isinstance(p, str) else (str(p[0]), str(p[1] or "")) for p in podzialy]
            wpisy = ([("tytul", tytul)] if tytul else []) + [("podzial", p) for p in dict.fromkeys(n for n, _ in podzialy)]
            for rodzaj, nazwa in wpisy:
                db.execute(
                    "INSERT INTO slownik_wystapienia VALUES (?,?,?,?,?) "
                    "ON CONFLICT(portal, rodzaj, nazwa, klucz) DO UPDATE SET czas=excluded.czas",
                    (portal, rodzaj, nazwa, klucz, czas),
                )
            for p, nadrzedny in podzialy:
                db.execute(
                    "INSERT INTO slownik_podzialy (portal, zrodlo, nazwa, nadrzedny, sprawdzono) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(portal, zrodlo, nazwa, nadrzedny) DO UPDATE SET sprawdzono=excluded.sprawdzono",
                    (portal, Z_OFERT, p, nadrzedny, czas),
                )
        db.execute(
            "INSERT INTO slownik_portale (portal, odswiezono_z_ofert) VALUES (?, ?) "
            "ON CONFLICT(portal) DO UPDATE SET odswiezono_z_ofert=excluded.odswiezono_z_ofert",
            (portal, czas),
        )
    db.execute("DELETE FROM slownik_wystapienia WHERE czas < ?", (_granica(teraz),))
    db.commit()
    return ile


def zapisz_liste_portalu(db: sqlite3.Connection, portal: str, lista: list[dict], teraz: datetime.datetime | None = None) -> None:
    """Pełna lista podziałów z portalu zastępuje poprzednią w jednej transakcji (`nazwa`, opcjonalnie `kod`, `nadrzedny`)."""
    czas = teraz_iso(teraz)
    with db:
        db.execute("DELETE FROM slownik_podzialy WHERE portal=? AND zrodlo=?", (portal, Z_PORTALU))
        for p in lista:
            db.execute(
                "INSERT OR REPLACE INTO slownik_podzialy VALUES (?,?,?,?,?,?)",
                (portal, Z_PORTALU, p["nazwa"], p.get("kod", ""), p.get("nadrzedny", ""), czas),
            )
        db.execute(
            "INSERT INTO slownik_portale (portal, odswiezono_z_portalu, proba_z_portalu, blad_z_portalu) VALUES (?,?,?,'') "
            "ON CONFLICT(portal) DO UPDATE SET odswiezono_z_portalu=excluded.odswiezono_z_portalu, "
            "proba_z_portalu=excluded.proba_z_portalu, blad_z_portalu=''",
            (portal, czas, czas),
        )


def zapisz_blad_portalu(db: sqlite3.Connection, portal: str, blad: str, teraz: datetime.datetime | None = None) -> None:
    """Nieudane pobranie listy: zostaje poprzednia lista z jej datą, a przy portalu zapisuje się błąd i czas próby."""
    czas = teraz_iso(teraz)
    db.execute(
        "INSERT INTO slownik_portale (portal, proba_z_portalu, blad_z_portalu) VALUES (?,?,?) "
        "ON CONFLICT(portal) DO UPDATE SET proba_z_portalu=excluded.proba_z_portalu, blad_z_portalu=excluded.blad_z_portalu",
        (portal, czas, str(blad)[:300]),
    )
    db.commit()


def proba_z_portalu(db: sqlite3.Connection, portal: str) -> str:
    """Czas ostatniej próby pobrania listy z portalu (udanej albo nie); pusty, gdy jeszcze jej nie było."""
    r = db.execute("SELECT proba_z_portalu FROM slownik_portale WHERE portal=?", (portal,)).fetchone()
    return str(r[0] or "") if r else ""


def _klucz(nazwa: str) -> str:
    """Nazwa albo kod podziału bez wielkości liter i znaków rozdzielających („artificialIntelligence” = „artificial-intelligence”)."""
    return re.sub(r"[\W_]+", "", str(nazwa or "").casefold())


def _granica(teraz: datetime.datetime | None) -> str:
    return teraz_iso((teraz or datetime.datetime.now(datetime.timezone.utc)) - datetime.timedelta(days=OKNO_DNI))


def _liczby(db: sqlite3.Connection, portal: str, rodzaj: str, granica: str) -> list[dict]:
    return [
        {"nazwa": r["nazwa"], "liczba": int(r["n"]), "ostatnio": r["ost"]}
        for r in db.execute(
            "SELECT nazwa, COUNT(*) AS n, MAX(czas) AS ost FROM slownik_wystapienia WHERE portal=? AND rodzaj=? AND czas >= ? "
            "GROUP BY nazwa ORDER BY n DESC, nazwa",
            (portal, rodzaj, granica),
        )
    ]


def odczyt(db: sqlite3.Connection | None, *, teraz: datetime.datetime | None = None, stanowisk: int = 100) -> dict:
    """Cały słownik: data ostatniego odświeżenia i wpis na portal (opis, podziały z liczbą ofert, najczęstsze stanowiska)."""
    if db is None:
        return {"odswiezono": "", "okno_dni": OKNO_DNI, "portale": []}
    granica = _granica(teraz)
    portale = []
    for r in db.execute("SELECT * FROM slownik_portale ORDER BY portal"):
        p = r["portal"]
        z_ofert = {_klucz(d["nazwa"]): d for d in _liczby(db, p, "podzial", granica)}
        podzialy = []
        for d in db.execute("SELECT * FROM slownik_podzialy WHERE portal=? ORDER BY zrodlo DESC, nadrzedny, nazwa", (p,)):
            licz = z_ofert.get(_klucz(d["nazwa"])) or z_ofert.get(_klucz(d["kod"])) or {}
            podzialy.append({
                "nazwa": d["nazwa"], "kod": d["kod"], "nadrzedny": d["nadrzedny"], "zrodlo": d["zrodlo"],
                "sprawdzono": d["sprawdzono"], "liczba_ofert": int(licz.get("liczba", 0)),
            })
        stanowiska = _liczby(db, p, "tytul", granica)
        portale.append({
            "portal": p, "sposob": r["sposob"], "jezyk": r["jezyk"], "sam_filtruje_zdalna": bool(r["zdalna"]),
            "opis": r["opis"], "lista_podzialow": r["lista_podzialow"] or "", "uwaga": "" if r["lista_podzialow"] else BEZ_LISTY,
            "odswiezono_z_ofert": r["odswiezono_z_ofert"], "odswiezono_z_portalu": r["odswiezono_z_portalu"],
            "blad_z_portalu": r["blad_z_portalu"], "podzialy": podzialy,
            "stanowiska": stanowiska[: max(0, int(stanowisk))], "stanowisk_razem": len(stanowiska),
        })
    daty = [d for p in portale for d in (p["odswiezono_z_ofert"], p["odswiezono_z_portalu"]) if d]
    return {"odswiezono": max(daty, default=""), "okno_dni": OKNO_DNI, "portale": portale}


def odczyt_z_pliku(plik: str | Path | None, **kw) -> dict:
    """`odczyt` z pliku bazy otwartego tylko do odczytu (brak pliku albo tabel = pusty słownik)."""
    db = otworz_do_odczytu(plik) if plik else None
    try:
        return odczyt(db, **kw)
    finally:
        if db is not None:
            db.close()
