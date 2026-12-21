#!/usr/bin/env python3
"""Szuka pokrycia dla twierdzenia z CV/listu: w bazie faktów.

Powod istnienia: filtr faktow orzekal "brak pokrycia" po jednym chybionym slowie
(np. szukal "kursow", a baza ma "kursow online" w innej odmianie). Skrypt szuka
po liczbach i rdzeniach słów naraz i ZAWSZE wypisuje, czego szukal - dzieki temu werdykt
"brak pokrycia" jest sprawdzalny, a nie deklarowany.

Uzycie:
    python3 skills/cv-zweryfikuj/bin/szukaj-fakt.py "over 800 participants"
    python3 ... --json          # wynik maszynowy
    python3 ... --repo <sciezka>
"""

import argparse
import json
import os
import pathlib
import re
import sys

from szukaj_fakt_baza import czytaj_baze
from szukaj_fakt_slownik import EN_PL, STOP


def bez_ogonkow(t):
    tab = str.maketrans("ąćęłńóśżźĄĆĘŁŃÓŚŻŹ", "acelnoszzACELNOSZZ")
    return t.translate(tab)


# Koncowki od najdluzszej: "ych" musi isc przed "ch" i przed "y".
# "ow" (dopelniacz mnogi) bylo na liscie, ale prog reszty 4 znakow blokowal je
# przy krotkich rzeczownikach: "kodow" i "kody" nie schodzily do "kod".
KONCOWKI = (
    "ami",
    "ach",
    "ych",
    "ymi",
    "ego",
    "emu",
    "owi",
    "iem",
    "ow",
    "ie",
    "ia",
    "em",
    "om",
    "ej",
    "y",
    "i",
    "a",
    "e",
    "u",
)


def rdzen(slowo):
    """Prymitywny rdzen: ucina polskie koncowki fleksyjne."""
    s = bez_ogonkow(slowo.lower())
    for k in KONCOWKI:
        # Reszta ma miec co najmniej 3 znaki. Przy progu 4 „kody” i „kodow”
        # zostawaly nietkniete i nie trafialy w siebie nawzajem.
        if len(s) - len(k) >= 3 and s.endswith(k):
            return s[: -len(k)]
    return s


def liczby_z(tekst):
    """Wyciaga liczby i zwraca ich warianty zapisu: 5000, 5 000, 5,000, 5.000."""
    warianty = set()
    for surowa in re.findall(r"\d[\d\s.,]*\d|\d", tekst):
        cyfry = re.sub(r"[^\d]", "", surowa)
        if not cyfry or len(cyfry) > 12:
            continue
        n = int(cyfry)
        warianty.add(str(n))
        if n >= 1000:
            s = str(n)
            for sep in (" ", ",", ".", " "):
                warianty.add(f"{s[:-3]}{sep}{s[-3:]}")
    return sorted(warianty)


def rdzenie_z(tekst):
    slowa = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŻŹąćęłńóśżź]{3,}", tekst)
    out = []
    for w in slowa:
        low = w.lower()
        if bez_ogonkow(low) in STOP:
            continue
        out.append(EN_PL.get(low, rdzen(w)))
    # unikalne, zachowana kolejnosc
    widziane, wynik = set(), []
    for r in out:
        # Prog 3, nie 4: inaczej wypadaja skroty ("RPA", "SEO") i krotkie
        # rdzenie ("kod"), czyli dokladnie te, ktore niosa sens twierdzenia.
        if r not in widziane and len(r) >= 3:
            widziane.add(r)
            wynik.append(r)
    return wynik


def prog_rdzeni(rdz):
    """Ile rdzeni musi trafic w linie, zeby uznac ja za kandydata.

    Dawny prog max(2, len//3) skazywal krotkie twierdzenia na porazke:
    „agent RPA” ma dwa rdzenie i musial trafic oba, a jednowyrazowe pojecie
    nie mialo szans w ogole. Przy jednym albo dwoch rdzeniach wymagamy
    kompletu — to nadal ostro, ale wykonalne. Dluzsze twierdzenia zostaja
    przy starej regule, zeby nie poluzowac bramki tam, gdzie dzialala.
    """
    if not rdz:
        return 0
    if len(rdz) <= 2:
        return len(rdz)
    return max(2, len(rdz) // 3)


def szukaj(repo, twierdzenie, limit=8):
    linie = czytaj_baze(repo)
    liczby = liczby_z(twierdzenie)
    rdz = rdzenie_z(twierdzenie)

    wynik = {
        "twierdzenie": twierdzenie,
        "zapytania": {"liczby": liczby, "rdzenie": rdz},
        "trafienia_liczby": [],
        "trafienia_rdzenie": [],
    }

    # 1. liczby - najtansza kotwica, odporna na jezyk i odmiane.
    # Granica liczby jest konieczna: bez niej "20" trafia w daty (2026) i telefony.
    wzorce = [re.compile(r"(?<![\d.,])" + re.escape(w) + r"(?![\d.,])") for w in liczby]
    for zrodlo, i, linia in linie:
        if len(wynik["trafienia_liczby"]) >= limit:
            break
        for w, wzor in zip(liczby, wzorce):
            if wzor.search(linia):
                wynik["trafienia_liczby"].append(
                    {
                        "zrodlo": zrodlo,
                        "linia": i,
                        "tekst": linia.strip()[:300],
                        "wzorzec": w,
                    }
                )
                break

    # 2. rdzenie slow - odporne na przypadki gramatyczne
    # Rdzen musi stac na POCZATKU slowa, nie gdziekolwiek w linii. Bez tego
    # trzyznakowy rdzen trafialby w srodek przypadkowego wyrazu i bramka
    # wpuszczalaby smiec - a falszywe trafienie jest grozniejsze od luki.
    wzorce_rdzeni = [(r, re.compile(r"\b" + re.escape(r))) for r in rdz]
    prog = prog_rdzeni(rdz)
    punkty = []
    for zrodlo, i, linia in linie:
        plaska = bez_ogonkow(linia).lower()
        trafione = [r for r, wzor in wzorce_rdzeni if wzor.search(plaska)]
        if prog and len(trafione) >= prog:
            punkty.append(
                (len(trafione), i, linia.strip()[:300], trafione, zrodlo)
            )
    punkty.sort(key=lambda x: (-x[0], -x[1]))
    for ile, i, tekst, trafione, zrodlo in punkty[:limit]:
        wynik["trafienia_rdzenie"].append(
            {
                "zrodlo": zrodlo,
                "linia": i,
                "tekst": tekst,
                "pasujace_rdzenie": trafione,
            }
        )

    return wynik


def wypisz(w):
    print(f"TWIERDZENIE: {w['twierdzenie']}")
    print()
    print("ZAPYTANIA WYKONANE (wklej to do werdyktu):")
    print(
        f"  liczby:   {', '.join(w['zapytania']['liczby']) or 'brak liczb w twierdzeniu'}"
    )
    print(f"  rdzenie:  {', '.join(w['zapytania']['rdzenie']) or 'brak'}")
    print()

    ile_trafien = 0
    for tytul, klucz in (
        ("TRAFIENIA PO LICZBIE", "trafienia_liczby"),
        ("TRAFIENIA PO RDZENIU SLOWA", "trafienia_rdzenie"),
    ):
        trafienia = w[klucz]
        ile_trafien += len(trafienia)
        print(f"  {tytul} ({len(trafienia)}):")
        if not trafienia:
            print("    brak")
        for t in trafienia:
            print(f"    {t['zrodlo']}:{t['linia']}  {t['tekst']}")
    if ile_trafien == 0:
        print(
            f"  WERDYKT: brak kandydatow. 'BRAK POKRYCIA' dopuszczalny."
        )
    else:
        print(
            f"  WERDYKT: {ile_trafien} kandydatow. 'BRAK POKRYCIA' wymaga"
        )
        print("    wypisania, ktorego kandydata odrzucasz i dlaczego.")
    print()



def main():
    ap = argparse.ArgumentParser(
        description="Szukanie pokrycia twierdzenia w bazie i rejestrze"
    )
    ap.add_argument("twierdzenie", help="zdanie z CV albo listu do sprawdzenia")
    ap.add_argument(
        "--repo",
        default=None,
        help="katalog repozytorium cv-match (baza w <repo>/dane); bez tego wymagana jest zmienna CV_MATCH_DANE",
    )
    ap.add_argument("--limit", type=int, default=8, help="ile trafien na kategorie")
    ap.add_argument("--json", action="store_true", help="wynik jako JSON")
    a = ap.parse_args()
    repo_domyslne = pathlib.Path(__file__).resolve().parents[3]
    if a.repo and pathlib.Path(a.repo).expanduser().resolve() != repo_domyslne:
        sys.exit(f"BLAD: niedozwolona sciezka --repo spoza repozytorium: {a.repo}")
    if not a.repo and not os.environ.get("CV_MATCH_DANE"):
        sys.exit("BLAD: ustaw zmienna CV_MATCH_DANE (katalog bazy faktow) albo podaj --repo")
    w = szukaj(repo_domyslne, a.twierdzenie, a.limit)
    if a.json:
        print(json.dumps(w, ensure_ascii=False, indent=1))
    else:
        wypisz(w)


if __name__ == "__main__":
    main()
