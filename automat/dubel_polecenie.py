"""Polecenie diagnostyczne reguły dubli (tylko odczyt): `python3 -m automat.dubel --config automat.toml ...`.

Trzy tryby: `TAB/WIERSZ` (czy do tej oferty ze stan.db jest dubel), `--porownaj T/W T/W` (czy to ta sama oferta),
`--firma F --tytul T` (dubel dla oferty spoza stan.db). Każdy tryb wypisuje jedną linię.
"""

from __future__ import annotations

import argparse
import sys

from automat import dubel, konfiguracja
from automat import stan as st


def _wiersz(stan, napis: str) -> dict | None:
    try:
        tab, wiersz = (int(x) for x in napis.split("/"))
    except ValueError:
        return None
    a = stan.aplikacja(tab, wiersz)
    return {**a, "id": wiersz} if a else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "oferta_cel", nargs="?", metavar="TAB/WIERSZ", help="oferta ze stan.db"
    )
    ap.add_argument(
        "--porownaj",
        nargs=2,
        metavar=("T/W", "T/W"),
        help="czy to ta sama oferta (wspólny klucz)",
    )
    ap.add_argument("--firma", help="firma oferty bez wiersza w stan.db")
    ap.add_argument("--tytul", help="tytuł oferty bez wiersza w stan.db")
    ap.add_argument("--config", help="ścieżka do automat.toml")
    a = ap.parse_args(argv)
    try:
        kon = konfiguracja.wczytaj(a.config)
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    stan = st.Stan(kon["sciezki.stan_db"], kon.poziom, tylko_odczyt=True)
    try:
        if a.porownaj:
            w = [_wiersz(stan, n) for n in a.porownaj]
            if not all(w):
                print("brak wiersza w stan.db dla podanych numerów", file=sys.stderr)
                return 1
            wspolne = sorted(dubel.klucze_oferty(w[0]) & dubel.klucze_oferty(w[1]))
            print(
                f"ta sama oferta (wspólny klucz: {wspolne[0]})"
                if wspolne
                else "inne oferty (brak wspólnego klucza)"
            )
            return 0
        if a.firma and a.tytul:
            oferta = {"firma": a.firma, "tytul": a.tytul}
        elif a.oferta_cel:
            oferta = _wiersz(stan, a.oferta_cel)
            if not oferta:
                print(
                    f"brak wiersza {a.oferta_cel} w stan.db: podaj --firma i --tytul",
                    file=sys.stderr,
                )
                return 1
        else:
            ap.error("podaj TAB/WIERSZ, --porownaj albo --firma z --tytul")
        t = dubel.rejestr_z_konfiguracji(stan, kon, dubel.dzis()).szukaj(oferta)
        print(t.powod if t else "brak dubla")
        return 0
    finally:
        stan.zamknij()
