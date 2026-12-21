#!/usr/bin/env python3
"""Bramka żywotności ogłoszenia (krok 0.6 skilla `dopasuj-cv`, D-2026-07-29-10).

Kod HTTP 200 NIE dowodzi, że oferta żyje — agregatory (RocketJobs, justjoin, pracuj)
trzymają wygasłe ogłoszenia pod tym samym adresem i serwują stronę archiwum z kodem 200.
Bez tej kontroli automat może przygotować dokumenty dla ogłoszenia, którego nie da się już wysłać.

Metoda: pobierz stronę, WYTNIJ <script> i <style> (tam siedzą słowniki tłumaczeń
z frazami „wygasa za {count} dni" — źródło fałszywych alarmów), dopiero w widocznym
tekście szukaj znaczników wygaśnięcia. Osobno sprawdź obecność przycisku aplikowania lub pól formularza.

Użycie:
    python3 bin/sprawdz-zywotnosc.py <url> [<url> ...]
    python3 bin/sprawdz-zywotnosc.py --json wiersze.json     # lista obiektów z polami id + url
    python3 bin/sprawdz-zywotnosc.py --tab 625 --ids 4060,3980

Werdykty:
    ZYWA      — brak znaczników wygaśnięcia, znaleziono przycisk aplikowania lub formularz
    MARTWA    — znacznik wygaśnięcia w widocznej treści → STOP, status ODRZUCONE (auto: rola wygasła)
    NIEPEWNA  — brak znaczników, brak przycisku i formularza → sprawdź przy wysyłce
    BLAD      — strona nie odpowiedziała
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Znaczniki, wzorzec przycisku, pobranie strony i werdykt leżą w jednym module (używa ich też bieg wysyłki).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automat.zywotnosc_ogloszenia import (  # noqa: E402,F401 — ponowny eksport: bramka 0.6 woła `sprawdz`
    NAGLOWKI,
    PRZYCISK,
    ZNACZNIKI,
    sprawdz,
    widoczny_tekst,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="Bramka żywotności ogłoszenia (krok 0.6 dopasuj-cv)")
    ap.add_argument("urls", nargs="*", help="adresy ogłoszeń")
    ap.add_argument("--json", help="plik JSON: lista obiektów z polami id i url")
    ap.add_argument("--zapisz", help="zapisz wynik do pliku JSON")
    args = ap.parse_args()

    zadania = [{"id": None, "url": u} for u in args.urls]
    if args.json:
        with open(args.json, encoding="utf-8") as fh:
            dane = json.load(fh)
        zadania += [{"id": r.get("id"), "url": r.get("url")} for r in dane if r.get("url")]

    if not zadania:
        ap.error("podaj adresy albo --json")

    wyniki = []
    for z in zadania:
        w = sprawdz(z["url"])
        w["id"] = z["id"]
        wyniki.append(w)
        etykieta = f"[{z['id']}] " if z["id"] else ""
        linia = f"{etykieta}{w['werdykt']:9} http={w.get('http', '-')}"
        if w["werdykt"] == "MARTWA":
            linia += f'  ← "{w["cytat"][:80]}"'
        elif w.get("szczegol"):
            linia += f"  {w['szczegol']}"
        print(linia)
        print(f"   {z['url']}")

    zywe = sum(1 for w in wyniki if w["werdykt"] == "ZYWA")
    martwe = sum(1 for w in wyniki if w["werdykt"] == "MARTWA")
    niepewne = sum(1 for w in wyniki if w["werdykt"] == "NIEPEWNA")
    print(f"\nŻYWE: {zywe} · MARTWE: {martwe} · NIEPEWNE: {niepewne} · z {len(wyniki)}")

    if args.zapisz:
        with open(args.zapisz, "w", encoding="utf-8") as fh:
            json.dump(wyniki, fh, ensure_ascii=False, indent=1)
        print(f"Zapisano: {args.zapisz}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
