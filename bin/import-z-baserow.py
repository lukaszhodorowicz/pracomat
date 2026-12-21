#!/usr/bin/env python3
"""Jednorazowe przeniesienie tabel ofert z Baserow (np. 625 i 624) do pliku SQLite magazynu automatu.

Z Baserow tylko czyta (stronicowanie po 200). `--na-sucho` niczego nie zapisuje: liczy wiersze każdej
tabeli (liczba z serwera i liczba faktycznie odczytanych stron) i wypisuje sumę. Bez niego zapisuje
plik SQLite, zachowując numery wierszy (tab, id) i statusy, a na końcu porównuje liczby w pliku z liczbami
z Baserow. Istniejący niepusty plik to odmowa (żeby nie dopisać drugi raz): podaj nowy plik.

Przykład: import-z-baserow.py --url https://baserow.example.com --tabele 625,624 \\
  --token-keychain nazwa-wpisu --plik ~/.local/state/cv-automat/oferty.db [--na-sucho]
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat.magazyn_baserow import MagazynBaserow, _tekst  # noqa: E402
from automat.magazyn_sqlite import MagazynSqlite  # noqa: E402
from automat.magazyn_wspolne import POLA_WSZYSTKIE, POLE_STATUSU, BladMagazynu  # noqa: E402

PLIK_DOMYSLNY = "~/.local/state/cv-automat/oferty.db"


def ustawienia(a: argparse.Namespace) -> dict:
    """Adres, tabele i token z `--config` (sekcja [baserow]) nadpisane argumentami; brak adresu albo tabel to błąd."""
    b = {}
    if a.config:
        with open(Path(a.config).expanduser(), "rb") as f:
            b = dict(tomllib.load(f).get("baserow") or {})
    if a.url:
        b["url"] = a.url
    if a.tabele:
        b["tabele"] = [int(x) for x in a.tabele.split(",") if x.strip()]
    if a.token_plik:
        b["token_plik"] = a.token_plik
    if a.token_keychain:
        b["token_keychain"] = a.token_keychain
    if not b.get("url") or not b.get("tabele"):
        raise SystemExit(
            "podaj --url i --tabele albo --config z sekcją [baserow] (url, tabele)"
        )
    return b


def oferta(tab: int, w: dict) -> dict:
    """Wiersz Baserow jako oferta magazynu: pola z mapy, status i numer wiersza; `zrodlo` pamięta skąd przyszła."""
    o = {k: _tekst(w.get(nazwa)) for k, nazwa in POLA_WSZYSTKIE.items()}
    o.update(
        id=int(w["id"]),
        status=_tekst(w.get(POLE_STATUSU)),
        zrodlo=f"import:baserow:{tab}",
    )
    return o


def na_sucho(zrodlo: MagazynBaserow, tabele: list) -> int:
    """Liczy wiersze każdej tabeli dwa razy (liczba z serwera i odczytane strony); zwraca kod wyjścia."""
    suma, zgodne = 0, True
    for tab in tabele:
        raportowane = odczytane = 0
        for d in zrodlo.strony(tab, "include=" + "Job+URL"):
            raportowane = d["count"]
            odczytane += len(d["results"])
        print(f"tabela {tab}: serwer podaje {raportowane}, odczytano {odczytane}")
        suma += odczytane
        zgodne = zgodne and raportowane == odczytane
    print(
        f"SUMA wierszy do przeniesienia: {suma}"
        + ("" if zgodne else "  (UWAGA: liczby z serwera i odczytu się różnią)")
    )
    return 0 if zgodne else 1


def importuj(zrodlo: MagazynBaserow, tabele: list, plik: Path) -> int:
    """Przenosi wszystkie wiersze do nowego pliku SQLite i sprawdza liczby; zwraca kod wyjścia."""
    if plik.is_file() and plik.stat().st_size > 0:
        with sqlite3.connect(plik) as db:
            istnieje = db.execute(
                "SELECT name FROM sqlite_master WHERE name = 'oferty'"
            ).fetchone()
            niepusty = (
                istnieje and db.execute("SELECT 1 FROM oferty LIMIT 1").fetchone()
            )
        if niepusty:
            raise SystemExit(
                f"plik {plik} już ma oferty: podaj nowy plik (import robi się raz)"
            )
    cel = MagazynSqlite(
        SimpleNamespace(dane={"sqlite": {"plik": str(plik)}}, tabele=tabele),
        plik=str(plik),
    )
    oczekiwane, razem = {}, 0
    for tab in tabele:
        for nr, d in enumerate(zrodlo.strony(tab), 1):
            oczekiwane[tab] = d["count"]
            razem += cel.wstaw(
                tab, [oferta(tab, w) for w in d["results"]], zachowaj_id=True
            )
            if nr % 20 == 0:
                print(f"  tabela {tab}: {razem} wierszy razem", flush=True)
    wynik = {
        r["tab"]: r["n"]
        for r in cel._zapytanie("SELECT tab, COUNT(*) AS n FROM oferty GROUP BY tab")
    }
    cel.zamknij()
    zgodne = True
    for tab in tabele:
        print(
            f"tabela {tab}: Baserow {oczekiwane.get(tab, 0)}, plik {wynik.get(tab, 0)}"
        )
        zgodne = zgodne and oczekiwane.get(tab, 0) == wynik.get(tab, 0)
    print(
        f"SUMA: Baserow {sum(oczekiwane.values())}, plik {sum(wynik.values())} -> {'ZGODNE' if zgodne else 'ROZJAZD'}"
    )
    return 0 if zgodne else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--config",
        help="automat.toml z sekcją [baserow] (url, tabele, token_plik / token_keychain)",
    )
    ap.add_argument("--url", help="adres instancji Baserow")
    ap.add_argument("--tabele", help="numery tabel po przecinku, np. 625,624")
    ap.add_argument("--token-plik", help="plik z samym tokenem API")
    ap.add_argument("--token-keychain", help="nazwa wpisu w Keychain z tokenem (Mac)")
    ap.add_argument(
        "--plik",
        default=PLIK_DOMYSLNY,
        help=f"docelowy plik SQLite (domyślnie {PLIK_DOMYSLNY})",
    )
    ap.add_argument(
        "--na-sucho", action="store_true", help="tylko policz wiersze, nic nie zapisuj"
    )
    a = ap.parse_args(argv)
    b = ustawienia(a)
    zrodlo = MagazynBaserow(
        SimpleNamespace(dane={"baserow": b}, tabele=b["tabele"]), tylko_odczyt=True
    )
    try:
        if a.na_sucho:
            return na_sucho(zrodlo, b["tabele"])
        return importuj(zrodlo, b["tabele"], Path(a.plik).expanduser())
    except BladMagazynu as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
