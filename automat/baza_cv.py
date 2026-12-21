"""Składa bazowe CV (`<dane>/cv-bazowe.md`) z bazy faktów: profil, doświadczenie, umiejętności, wykształcenie, języki.

Plik zawiera fakty bez adnotacji źródła, zakazów, granic (⛔/⚠) i wpisów z `20-bank/`.
Pierwsza linia zawiera komentarz z czasem złożenia. Plik zapisuje `baza_zapis.zloz_cv`.

Użycie: python3 -m automat.baza_cv <katalog danych> [--pokaz]
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from automat import baza_czytaj as bc

NAZWA_PLIKU = "cv-bazowe.md"
NAGLOWEK = "<!-- złożone z bazy faktów {czas}; nie edytuj ręcznie, zmień fakt -->"
POLE_IMIE = "Imię i nazwisko"


def _fakty(plik: dict | None) -> list[dict]:
    """Wpisy pliku bez zakazów i granic."""
    return [w for w in (plik or {}).get("wpisy", []) if not w["znacznik"]]


def _po_myslniku(tresc: str) -> str:
    """`**Imię i nazwisko** — Anna Wzorcowa (…).` → `Anna Wzorcowa (…)`."""
    return tresc.split("—", 1)[-1].strip().rstrip(".")


def _imie(pliki: dict) -> str:
    for nazwa in ("00-rdzen/profil.md", "00-rdzen/dane-kontaktowe.md"):
        for w in _fakty(pliki.get(nazwa)):
            if w["nazwa"] == POLE_IMIE:
                return _po_myslniku(w["tresc"])
    return ""


def _nazwa_umiejetnosci(w: dict) -> str:
    """Nazwa z faktu: pogrubiona nazwa, potem tekst przed dwukropkiem (krótki), na końcu nagłówek sekcji."""
    if w["nazwa"]:
        return w["nazwa"]
    przed, dwukropek, _ = w["tresc"].partition(":")
    if dwukropek and 0 < len(przed) <= 40:
        return przed.strip()
    return w["sekcja"] or w["tresc"]


def _umiejetnosci(plik: dict) -> str:
    """Jedna linia tematu: nazwy z faktów tematu (bez powtórzeń)."""
    nazwy = list(dict.fromkeys(n for n in map(_nazwa_umiejetnosci, _fakty(plik)) if n))
    if not nazwy:
        return ""
    return f"- {plik['nazwa']}: {', '.join(nazwy)}"


def zloz_tekst(dane: str | Path, czas: str | None = None) -> str:
    """Treść `cv-bazowe.md` złożona z bazy; `czas` w nagłówku (domyślnie teraz, do minuty)."""
    czas = czas or datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    pliki = {p["plik"]: p for p in bc.czytaj(dane)}
    imie = _imie(pliki)
    out = [
        NAGLOWEK.format(czas=czas),
        "",
        f"# {imie} — bazowe CV" if imie else "# Bazowe CV",
    ]

    profil = [
        w for w in _fakty(pliki.get("00-rdzen/profil.md")) if w["nazwa"] != POLE_IMIE
    ]
    if profil:
        out += ["", "## Profil", ""] + [f"- {w['tresc']}" for w in profil]

    dosw = _fakty(pliki.get("00-rdzen/doswiadczenie.md"))
    if dosw:
        out += ["", "## Doświadczenie"]
        sekcja = None
        for w in dosw:
            if w["sekcja"] != sekcja:
                sekcja = w["sekcja"]
                out += ["", f"### {sekcja}" if sekcja else "### (bez nazwy firmy)", ""]
            out.append(f"- {w['tresc']}")

    tematy = [p for n, p in pliki.items() if n.startswith("10-umiejetnosci/")]
    linie = [x for x in (_umiejetnosci(p) for p in tematy) if x]
    if linie:
        out += ["", "## Umiejętności", ""] + linie

    for tytul, nazwa in (
        ("Wykształcenie", "edukacja-certyfikaty"),
        ("Języki", "jezyki"),
    ):
        fakty = _fakty(pliki.get(f"00-rdzen/{nazwa}.md"))
        if fakty:
            out += ["", f"## {tytul}", ""] + [f"- {w['tresc']}" for w in fakty]
    return "\n".join(out) + "\n"


def bez_naglowka(tekst: str) -> str:
    """Treść pliku bez pierwszej linii z czasem złożenia (do porównań)."""
    pierwsza, _, reszta = tekst.partition("\n")
    return reszta if pierwsza.startswith("<!-- złożone z bazy faktów") else tekst


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Składa bazowe CV z bazy faktów.")
    p.add_argument("dane", help="katalog danych z podkatalogiem baza-nowa/")
    p.add_argument("--pokaz", action="store_true", help="tylko wypisz, nie zapisuj")
    a = p.parse_args(argv)
    try:
        if a.pokaz:
            print(zloz_tekst(a.dane), end="")
            return 0
        from automat import (
            baza_zapis,  # baza_zapis importuje ten moduł, więc import dopiero tutaj
        )

        print(baza_zapis.zloz_cv(a.dane))
    except bc.BladBazy as e:
        print(f"błąd: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
