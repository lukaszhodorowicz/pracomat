"""Korekta dawnych wysyłek uznanych za WYSLANA tylko na podstawie strony Pracuj.pl z `ex=1` (np. 624/77 z 20.11.2026).

Strona `dziekujemy.pracuj.pl/...?ex=1` pojawia się po „Kontynuuj aplikowanie” na ekranie formularza pracodawcy:
Pracuj.pl zapisuje samo przejście, CV nie idzie. Takie zadanie i jego oferta dostają WYSLANA_NIEPOTWIERDZONA
z wpisem w dzienniku. Zadania z potwierdzeniem z poczty zostają bez zmian. Domyślnie tylko wypisuje.
Uruchomienie: `python3 bin/popraw-potwierdzenia-pracuj.py --config <automat.toml> [--zapisz]`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from automat import konfiguracja
from automat import pracuj_aplikacja as pa
from automat import stan as st

AKCJA_DZIENNIKA = "korekta-potwierdzenia"
DOPISEK = "korekta: strona Pracuj.pl z ex=1 to przejście do formularza pracodawcy, nie potwierdzenie wysłania"
_ADRES = re.compile(r"https?://\S+")


def _adresy_potwierdzenia(dowod: dict) -> list[str]:
    """Adresy, na których kod oparł potwierdzenie: cytat „adres: …” i adres końcowy biegu."""
    cytat = str((dowod.get("potwierdzenie") or {}).get("cytat") or "")
    adresy = _ADRES.findall(cytat) if cytat.startswith("adres:") else []
    return adresy + ([str(dowod["adres_koniec"])] if dowod.get("adres_koniec") else [])


def do_korekty(s: st.Stan) -> list[dict]:
    """Zadania z wynikiem WYSLANA, których potwierdzeniem była wyłącznie strona Pracuj.pl z `ex=1`."""
    wiersze = s.w_zamku(lambda db: [dict(r) for r in db.execute(
        "SELECT * FROM wysylki WHERE wynik=? AND potwierdzenie='' ORDER BY id", (st.WYSLANA,))])
    wynik = []
    for z in wiersze:
        try:
            dowod = json.loads(z["dowod"]) if z["dowod"] else {}
        except ValueError:
            continue
        adresy = _adresy_potwierdzenia(dowod)
        cytat = str((dowod.get("potwierdzenie") or {}).get("cytat") or "")
        if adresy and cytat.startswith("adres:") and all(pa.przejscie_bez_wyslania(a) for a in adresy):
            wynik.append({**z, "adres": adresy[0], "stan_oferty": s.stan_wiersza(z["tab"], z["wiersz"])})
    return wynik


def popraw(s: st.Stan, lista: list[dict], zrodlo: str = "automat") -> None:
    """Zmienia wynik zadań i stan ofert (tylko z WYSLANA) na WYSLANA_NIEPOTWIERDZONA; wpis w dzienniku przy każdej."""

    def _zapis(db):
        for z in lista:
            powod = f"{z['powod']}; {DOPISEK}" if z["powod"] else DOPISEK
            db.execute("UPDATE wysylki SET wynik=?, powod=? WHERE id=? AND wynik=?",
                       (st.WYSLANA_NIEPOTW, powod, z["id"], st.WYSLANA))
            db.execute("UPDATE aplikacje SET stan=?, powod=?, zmieniono=? WHERE tab=? AND wiersz=? AND stan=?",
                       (st.WYSLANA_NIEPOTW, powod, st.teraz(), z["tab"], z["wiersz"], st.WYSLANA))
        db.commit()

    s.w_zamku(_zapis)
    for z in lista:
        s.dziennik(AKCJA_DZIENNIKA, z["tab"], z["wiersz"], st.WYSLANA, st.WYSLANA_NIEPOTW, DOPISEK, zrodlo)


def main(argv: list[str] | None = None) -> int:
    """Wypisuje zadania do korekty; `--zapisz` je poprawia. Kod 2 przy błędzie konfiguracji."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="plik automat.toml (albo zmienna CV_MATCH_CONFIG)")
    ap.add_argument("--zapisz", action="store_true", help="zapisz stan „niepotwierdzone” w stan.db")
    a = ap.parse_args(argv)
    try:
        kon = konfiguracja.wczytaj(str(konfiguracja.sciezka_pliku(a.config)))
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    s = st.Stan(kon["sciezki.stan_db"], kon.poziom, tylko_odczyt=not a.zapisz)
    try:
        lista = do_korekty(s)
        for z in lista:
            print(f"{z['tab']}/{z['wiersz']} | zadanie {z['id']} | stan oferty {z['stan_oferty']} | {z['adres'][:120]}")
        print(f"Do korekty: {len(lista)}.")
        if a.zapisz and lista:
            popraw(s, lista)
        print("Zapisano." if a.zapisz else "To był podgląd. Zapis: --zapisz.")
    finally:
        s.zamknij()
    return 0
