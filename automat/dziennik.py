"""Dziennik cykli i portali w stan.db: tabele `cykle` i `portale_biegi`, czyszczenie po 90 dniach i zapytania dla strony.

Pisze wyłącznie `cykl.py` (czujka i odsiew nie znają ścieżki stan.db): wiersz na krok cyklu oraz wiersz na portal
z pliku `--portale-json` czujki. `biegi-cyklu.jsonl` zostaje obok jako lustro tekstowe. Strona czyta te tabele
w oknach „dziś / 7 / 30 dni” (liczy się data z początku pola `czas`).
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import sys
import threading
import tomllib
from pathlib import Path

from automat import harmonogram

DNI_TRZYMANIA = 90
OKNA = {"dzis": 1, "7": 7, "30": 30}
SCHEMAT = """
CREATE TABLE IF NOT EXISTS cykle (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cykl TEXT NOT NULL, czas TEXT NOT NULL, krok TEXT NOT NULL,
    status TEXT NOT NULL, kod TEXT NOT NULL DEFAULT '', czas_s REAL NOT NULL DEFAULT 0,
    czas_pracy_s REAL NOT NULL DEFAULT 0, czas_czekania_s REAL NOT NULL DEFAULT 0,
    uwagi TEXT NOT NULL DEFAULT '', usd REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS cykle_czas ON cykle (czas);
CREATE TABLE IF NOT EXISTS portale_biegi (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cykl TEXT NOT NULL, czas TEXT NOT NULL, portal TEXT NOT NULL,
    tabela INTEGER NOT NULL DEFAULT 0, pobrane INTEGER NOT NULL DEFAULT 0, po_filtrach INTEGER NOT NULL DEFAULT 0,
    nowe INTEGER NOT NULL DEFAULT 0, zapytania INTEGER NOT NULL DEFAULT 0, bledy_http INTEGER NOT NULL DEFAULT 0,
    blokady INTEGER NOT NULL DEFAULT 0, przerwany INTEGER NOT NULL DEFAULT 0, wstrzymany INTEGER NOT NULL DEFAULT 0,
    bledy TEXT NOT NULL DEFAULT '[]', odrzucone TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS portale_biegi_czas ON portale_biegi (czas);
""" + harmonogram.SCHEMAT
LICZBY = ("pobrane", "po_filtrach", "nowe", "zapytania", "bledy_http", "blokady", "przerwany", "wstrzymany")


def _uzupelnij_kolumny_cykli(db: sqlite3.Connection) -> None:
    kol = {r[1] for r in db.execute("PRAGMA table_info(cykle)")}
    for nazwa in ("czas_pracy_s", "czas_czekania_s"):
        if nazwa not in kol:
            db.execute(f"ALTER TABLE cykle ADD COLUMN {nazwa} REAL NOT NULL DEFAULT 0")


def otworz(sciezka: str | Path) -> sqlite3.Connection:
    """Połączenie ze stan.db z założonymi tabelami dziennika (plik i katalog powstają, gdy ich nie ma)."""
    plik = Path(sciezka).expanduser()
    plik.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(plik), timeout=30, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMAT)
    _uzupelnij_kolumny_cykli(db)
    db.commit()
    return db


def zapisz_krok(db: sqlite3.Connection, w: dict, usd: float = 0.0) -> None:
    """Wiersz kroku cyklu; `w` ma kształt linii `biegi-cyklu.jsonl` (cykl, czas, krok, status, kod, czas_s, uwagi)."""
    _uzupelnij_kolumny_cykli(db)
    czas_s = float(w.get("czas_s", 0))
    czas_pracy_s = float(w.get("czas_pracy_s", czas_s))
    czas_czekania_s = float(w.get("czas_czekania_s", 0))
    db.execute(
        "INSERT INTO cykle (cykl, czas, krok, status, kod, czas_s, czas_pracy_s, czas_czekania_s, uwagi, usd) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (w["cykl"], w["czas"], w["krok"], w["status"], str(w.get("kod", "")),
         czas_s, czas_pracy_s, czas_czekania_s, w.get("uwagi", ""), usd),
    )
    db.commit()


def wczytaj_portale(plik: str | Path) -> list:
    """Lista portali z pliku `--portale-json` czujki; zepsuty, niepełny albo nieczytelny plik daje [] albo tylko poprawne wpisy."""
    try:
        lista = json.loads(Path(plik).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [p for p in lista if isinstance(p, dict) and p.get("portal")] if isinstance(lista, list) else []


def zapisz_portale(db: sqlite3.Connection, cykl: str, czas: str, portale: list) -> int:
    """Wiersz na portal z listy `--portale-json` czujki; zwraca liczbę zapisanych wierszy."""
    for p in portale:
        db.execute(
            "INSERT INTO portale_biegi (cykl, czas, portal, tabela, pobrane, po_filtrach, nowe, zapytania, bledy_http, blokady, "
            "przerwany, wstrzymany, bledy, odrzucone) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cykl, czas, p["portal"], int(p.get("tabela", 0)), *(int(p.get(k, 0)) for k in LICZBY),
             json.dumps(p.get("bledy", []), ensure_ascii=False), json.dumps(p.get("odrzucone", {}), ensure_ascii=False)),
        )
    db.commit()
    return len(portale)


def wyczysc(db: sqlite3.Connection, dzis: datetime.date | None = None, dni: int = DNI_TRZYMANIA) -> int:
    """Kasuje wiersze starsze niż `dni` dni (po dacie z początku `czas`); zwraca liczbę skasowanych."""
    granica = ((dzis or datetime.date.today()) - datetime.timedelta(days=dni)).isoformat()
    n = 0
    for tabela in ("cykle", "portale_biegi"):
        n += db.execute(f"DELETE FROM {tabela} WHERE substr(czas,1,10) < ?", (granica,)).rowcount
    db.commit()
    return n


def koszt_odsiewu(katalog: str | Path | None, od: str) -> float:
    """USD z ostatniej linii `koszty.jsonl` w katalogu odsiewu, jeśli wpis jest z tego cyklu (`czas` ≥ `od`); inaczej 0."""
    if not katalog:
        return 0.0
    plik = Path(katalog).expanduser() / "koszty.jsonl"
    try:
        ostatnia = [
            l for l in plik.read_text(encoding="utf-8").splitlines() if l.strip()
        ][-1]
        wpis = json.loads(ostatnia)
        return (
            float(wpis["usd"])
            if str(wpis.get("czas", "")) >= od[:19] and not wpis.get("dry_run")
            else 0.0
        )
    except (OSError, IndexError, ValueError, KeyError, TypeError):
        return 0.0


def od_daty(okno: str, dzis: datetime.date | None = None) -> str:
    """Najwcześniejsza data (RRRR-MM-DD) okna: „dzis” to dziś, „7” i „30” liczą dni wstecz razem z dzisiejszym."""
    dni = OKNA.get(okno, 1)
    return (
        (dzis or datetime.date.today()) - datetime.timedelta(days=dni - 1)
    ).isoformat()


def _gdzie(od: str) -> tuple:
    return "substr(czas,1,10) >= ?", (od,)


def portale_okno(db: sqlite3.Connection, od: str) -> list:
    """Sumy per portal od daty `od`: biegi, pobrane, nowe, zapytania, błędy HTTP, blokady, przerwane i ostatni błąd słowami."""
    gdzie, arg = _gdzie(od)
    wiersze = db.execute(
        f"SELECT portal, COUNT(*) AS biegi, SUM(pobrane) AS pobrane, SUM(po_filtrach) AS po_filtrach, SUM(nowe) AS nowe, "
        f"SUM(zapytania) AS zapytania, SUM(bledy_http) AS bledy_http, SUM(blokady) AS blokady, SUM(przerwany) AS przerwane, "
        f"SUM(wstrzymany) AS wstrzymane FROM portale_biegi WHERE {gdzie} GROUP BY portal ORDER BY SUM(nowe) DESC, portal",
        arg,
    ).fetchall()
    wynik = []
    for r in wiersze:
        d = dict(r)
        d["ostatni_blad"] = ostatni_blad(db, r["portal"], od)
        d["zlych_biegow"] = ile_zlych_biegow(db, r["portal"])
        d["slabo"] = d["zlych_biegow"] >= 3
        wynik.append(d)
    return wynik


def ostatni_blad(db: sqlite3.Connection, portal: str, od: str) -> str:
    """Pierwszy tekst błędu z najnowszego biegu portalu od daty `od`, w którym był jakikolwiek; pusty, gdy nie było."""
    for r in db.execute(
        "SELECT bledy FROM portale_biegi WHERE portal=? AND substr(czas,1,10) >= ? ORDER BY id DESC",
        (portal, od),
    ):
        try:
            lista = json.loads(r["bledy"])
        except ValueError:
            continue
        if lista:
            return str(lista[0])
    return ""


def _bieg_zly(wiersz) -> bool:
    return wiersz["pobrane"] == 0 or (
        wiersz["zapytania"] > 0 and wiersz["bledy_http"] >= wiersz["zapytania"]
    )


def ile_zlych_biegow(db: sqlite3.Connection, portal: str) -> int:
    """Ile kolejnych ostatnich biegów portalu dało 0 pobranych albo same błędy HTTP."""
    n = 0
    for r in db.execute(
        "SELECT pobrane, zapytania, bledy_http FROM portale_biegi WHERE portal=? ORDER BY id DESC",
        (portal,),
    ):
        if _bieg_zly(r):
            n += 1
        else:
            break
    return n


def zly_od_trzech_biegow(db: sqlite3.Connection, portal: str) -> bool:
    """Prawda, gdy trzy ostatnie biegi portalu dały 0 pobranych albo same błędy HTTP (podświetlenie na stronie)."""
    return ile_zlych_biegow(db, portal) >= 3


def nowe_per_portal(db: sqlite3.Connection, od: str) -> list:
    """[(portal, suma nowych)] od daty `od`, od największej; pusta lista, gdy w oknie nie było biegów."""
    gdzie, arg = _gdzie(od)
    return [
        (r["portal"], r["n"])
        for r in db.execute(
            f"SELECT portal, SUM(nowe) AS n FROM portale_biegi WHERE {gdzie} GROUP BY portal HAVING SUM(nowe) > 0 ORDER BY n DESC, portal",
            arg,
        )
    ]


def cykle_ostatnie(db: sqlite3.Connection, ile: int = 24) -> list:
    """Ostatnie `ile` cykli, każdy jako słownik: cykl, czas, kroki {nazwa: status}, błędy, nowe z uwag czujki, koszt."""
    numery = [
        r["cykl"]
        for r in db.execute(
            "SELECT cykl, MAX(id) AS m FROM cykle GROUP BY cykl ORDER BY m DESC LIMIT ?",
            (ile,),
        )
    ]
    wynik = []
    for c in numery:
        kroki = [
            dict(r)
            for r in db.execute("SELECT * FROM cykle WHERE cykl=? ORDER BY id", (c,))
        ]
        czujka = next((k for k in kroki if k["krok"] == "czujka"), None)
        wynik.append(
            {
                "cykl": c,
                "czas": kroki[0]["czas"],
                "czas_koniec": kroki[-1]["czas"],
                "kroki": {k["krok"]: k["status"] for k in kroki},
                "nowe_czujka": (czujka or {}).get("uwagi", ""),
                "usd": sum(k["usd"] for k in kroki),
                "blad_ustawien": any(k["status"] == "blad" and (
                    k["kod"] == "2" or k["uwagi"].casefold().startswith(("bladkonfiguracji:", "tomldecodeerror:", "błąd konfiguracji:"))
                ) for k in kroki),
                "bledy": [
                    f"{k['krok']}: {k['uwagi'] or k['status']}"
                    for k in kroki
                    if k["status"] == "blad" and k["krok"] != "koniec"
                ],
            }
        )
    return wynik


def ostatni_cykl(db: sqlite3.Connection) -> dict | None:
    """Najnowszy cykl (jak w `cykle_ostatnie`) albo None, gdy nic nie zapisano."""
    w = cykle_ostatnie(db, 1)
    return w[0] if w else None


class Zapis:
    """Zapis dziennika w jednym cyklu: otwiera stan.db przy pierwszym użyciu, a błąd bazy to ostrzeżenie, nie przerwanie cyklu."""

    def __init__(self, stan_db: str | Path, odsiew_toml: Path, cykl: str):
        self.stan_db, self.odsiew_toml, self.cykl = stan_db, odsiew_toml, cykl
        self._db = None
        self._zamek = threading.RLock()

    def _wykonaj(self, praca) -> None:
        with self._zamek:
            try:
                if self._db is None:
                    self._db = otworz(self.stan_db)
                praca(self._db)
            except (sqlite3.Error, OSError, KeyError, TypeError, ValueError) as e:
                print(f"UWAGA: dziennik w stan.db nie zapisany: {e}", file=sys.stderr)

    def _katalog_odsiewu(self):
        """`[sciezki] katalog` z odsiew.toml (tam leży koszty.jsonl) albo None."""
        try:
            with open(self.odsiew_toml, "rb") as f:
                return tomllib.load(f).get("sciezki", {}).get("katalog")
        except (OSError, tomllib.TOMLDecodeError):
            return None

    def krok(self, wiersz: dict) -> None:
        """Wiersz kroku; przy kroku odsiewu z kosztem z `koszty.jsonl`."""
        usd = koszt_odsiewu(self._katalog_odsiewu(), self.cykl) if wiersz["krok"] == "odsiew" else 0.0
        self._wykonaj(lambda db: zapisz_krok(db, wiersz, usd))

    def koszt_modeli(self, usd: float) -> None:
        """Uzupełnia koszt po zakończeniu wszystkich równoległych kroków modelu."""
        def zapisz(db):
            db.execute("UPDATE cykle SET usd=? WHERE cykl=? AND krok='odsiew'", (usd, self.cykl))
            db.commit()
        self._wykonaj(zapisz)

    def portale(self, czas: str, lista: list) -> None:
        self._wykonaj(lambda db: zapisz_portale(db, self.cykl, czas, lista))

    def ostatni_start(self, czas: str) -> None:
        self._wykonaj(lambda db: harmonogram.zapisz_ostatni_start_db(db, czas))

    def wyczysc(self) -> None:
        self._wykonaj(wyczysc)

    def zamknij(self) -> None:
        if self._db is not None:
            self._db.close()
