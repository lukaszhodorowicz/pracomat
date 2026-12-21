"""Gotowość bazy faktów kandydata: dwa światła (Rdzeń, Granice) liczone kodem z plików bazy, bez modelu.

Rdzeń jest zielony, gdy każda rola w doświadczeniu ma daty i choć jedną linię zakresu, a profil, języki,
wykształcenie i forma zatrudnienia mają po fakcie. Granice są zielone, gdy są co najmniej trzy linie
`⛔`/`⚠`, w tym jedna o stanowisku albo branży i jedna o AI albo języku. Przy czerwonym świetle jest powód
w jednym zdaniu; `blokada` to te zdania razem i tego samego tekstu używa pasek na pulpicie oraz odmowa
zapisu poziomu 2. Informacyjnie: liczba faktów, faktów z liczbą i sprzeczności (fakt i zaprzeczający mu wpis `⛔` pod tą samą nazwą).

Użycie: python3 -m automat.baza_gotowosc <katalog danych>
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from automat import baza_czytaj as bc
from automat import baza_wyciag as bw
from automat.baza_sprzecznosci import sprzecznosci
from automat import dane as katalog
from automat import dane_formularzy as df

PROG_GRANIC = 3
PLIKI = {
    "doswiadczenie": "00-rdzen/doswiadczenie.md",
    "profil": "00-rdzen/profil.md",
    "jezyki": "00-rdzen/jezyki.md",
    "edukacja": "00-rdzen/edukacja-certyfikaty.md",
    "deklaracje": "00-rdzen/deklaracje-ogolne.md",
}
RX_ROK = re.compile(r"\b(?:19|20)\d{2}\b")
RX_TRWA = re.compile(r"\b(?:obecnie|present)\b", re.IGNORECASE)
# Nagłówki `##` w doświadczeniu, które są sekcją faktów wspólnych, a nie rolą (po normalizacji `bw.normalizuj`).
SEKCJE_WSPOLNE = ("przekrojowe",)
RX_FORMA = re.compile(r"umow|b2b|etat|zlecen|kontrakt|freelanc|samozatrudn")
RX_AI = re.compile(r"\bai\b|sztuczn|chatgpt|\bllm\b")
JEZYK = ("jezyk", "angiel", "niemiec", "francus", "hiszpan", "biegl", "poziom ")
STANOWISKO_BRANZA = ("stanowisk", "branz")


def _lista(braki: list[str]) -> str:
    """„a, b i c”."""
    return braki[0] if len(braki) == 1 else ", ".join(braki[:-1]) + " i " + braki[-1]


def _fakty(plik: dict | None) -> list[dict]:
    return [w for w in plik["wpisy"] if not w["znacznik"]] if plik else []


def _role(plik: dict | None) -> list[dict]:
    """Role z doświadczenia: {nazwa, daty, zakres, sekcja}.

    Rolą jest każdy nagłówek `##` (wyciąg zapisuje rolę bez dat jako samą nazwę firmy), z jednym wyjątkiem:
    nagłówek o nazwie z `SEKCJE_WSPOLNE` (np. „Przekrojowe”) to sekcja faktów wspólnych, bez wymogu dat i zakresu.
    Zakres to fakty poza „Stanowisko” (fakt „Rola” zwykle niesie opis pracy, więc się liczy).
    """
    role: list[dict] = []
    for linia in plik["linie"] if plik else []:
        if linia.startswith("## "):
            naglowek = linia[3:].strip()
            role.append(
                {
                    "nazwa": naglowek.split("·")[0].strip() or naglowek,
                    "daty": bool(RX_ROK.search(naglowek) or RX_TRWA.search(naglowek)),
                    "zakres": 0,
                    "sekcja": "·" not in naglowek and bw.normalizuj(naglowek) in SEKCJE_WSPOLNE,
                }
            )
            continue
        w = bc.czytaj_linie(linia)
        if w and role and not w["znacznik"] and bw.normalizuj(w["nazwa"]) != "stanowisko":
            role[-1]["zakres"] += 1
    return role


def rdzen(pliki: dict) -> dict:
    """{ok, braki: [..]} dla światła Rdzeń."""
    braki = []
    wszystkie = _role(pliki.get(PLIKI["doswiadczenie"]))
    role = [r for r in wszystkie if not r.get("sekcja")]
    if not role:
        braki.append("choć jedna rola w doświadczeniu")
    for r in role:
        if not r["daty"]:
            braki.append(f"daty przy roli „{r['nazwa']}”")
        if not r["zakres"]:
            braki.append(f"zakres pracy w roli „{r['nazwa']}”")
    for klucz, nazwa in (
        ("profil", "profil"),
        ("jezyki", "język"),
        ("edukacja", "wykształcenie"),
    ):
        if not _fakty(pliki.get(PLIKI[klucz])):
            braki.append(nazwa)
    if not any(
        bw.normalizuj(w["sekcja"]).startswith("forma zatrudnienia")
        or RX_FORMA.search(bw.normalizuj(w["tresc"]))
        for w in _fakty(pliki.get(PLIKI["deklaracje"]))
    ):
        braki.append("forma zatrudnienia")
    return {"ok": not braki, "braki": braki}


def _tekst_granicy(w: dict) -> str:
    return bw.normalizuj(f"{w['sekcja']} {w['tresc']}") + " "


def _o_stanowisku_lub_branzy(w: dict) -> bool:
    return any(k in _tekst_granicy(w) for k in STANOWISKO_BRANZA)


def _o_ai_lub_jezyku(w: dict) -> bool:
    t = _tekst_granicy(w)
    return (
        w["plik"] == PLIKI["jezyki"]
        or bool(RX_AI.search(t))
        or any(k in t for k in JEZYK)
    )


def granice(wpisy: list[dict]) -> dict:
    """{ok, braki: [..], ile} dla światła Granice."""
    znaczone = [w for w in wpisy if w["znacznik"]]
    braki = []
    if len(znaczone) < PROG_GRANIC:
        braki.append("mniej niż trzy granice")
    if not any(_o_stanowisku_lub_branzy(w) for w in znaczone):
        braki.append("brak granicy o stanowisku albo branży")
    if not any(_o_ai_lub_jezyku(w) for w in znaczone):
        braki.append("brak granicy o AI albo języku")
    return {"ok": not braki, "braki": braki, "ile": len(znaczone)}


def z_liczba(tresc: str) -> bool:
    """Czy treść ma liczbę inną niż sam rok."""
    return any(not RX_ROK.fullmatch(x) for x in bw.RX_LICZBA.findall(tresc))


def _bez_bazy(zdanie: str) -> dict:
    """Stan, gdy bazy nie ma albo nie da się jej odczytać: oba światła czerwone, powód w `blokada`."""
    pusty = {"ok": False, "braki": []}
    return {
        "baza": False,
        "rdzen": pusty,
        "granice": {**pusty, "ile": 0},
        "fakty": 0,
        "z_liczba": 0,
        "sprzecznosci": [],
        "blokada": zdanie,
    }


def gotowosc(dane: str | Path) -> dict:
    """Pełny stan bazy: {baza, rdzen, granice, fakty, z_liczba, sprzecznosci, blokada}.

    `blokada` to zdania, dlaczego poziom 2 jest zamknięty; pusty napis = Rdzeń i Granice zielone.
    """
    try:
        pliki = {p["plik"]: p for p in bc.czytaj(dane)}
    except bc.BladBazy:
        return _bez_bazy("Baza faktów jest jeszcze pusta.")
    except (OSError, UnicodeDecodeError):
        return _bez_bazy("Nie mogę odczytać bazy faktów: któryś z jej plików jest uszkodzony.")
    wpisy = [w for p in pliki.values() for w in p["wpisy"] if not df.pole_kontaktu(w)]
    r, g = rdzen(pliki), granice(wpisy)
    fakty = [w for w in wpisy if not w["znacznik"]]
    zdania = (
        f"W rdzeniu bazy brakuje: {_lista(r['braki'])}." if r["braki"] else "",
        f"W granicach: {'; '.join(g['braki'])}." if g["braki"] else "",
    )
    return {
        "baza": True,
        "rdzen": r,
        "granice": g,
        "fakty": len(fakty),
        "z_liczba": sum(z_liczba(w["tresc"]) for w in fakty),
        "sprzecznosci": sprzecznosci(wpisy),
        "blokada": " ".join(z for z in zdania if z),
    }


def dane_z_konfiguracji(kon) -> Path:
    """Katalog danych kandydata z konfiguracji: `[sciezki] dane`, względny liczy się od repozytorium."""
    sciezki = kon["sciezki"]
    return katalog.katalog(sciezki, sciezki["repo"])


def blokada_poziomu_2(kon) -> str:
    """Zdanie, dlaczego poziom 2 jest zamknięty dla bazy z konfiguracji; pusty napis, gdy Rdzeń i Granice są zielone."""
    return gotowosc(dane_z_konfiguracji(kon))["blokada"]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Gotowość bazy faktów kandydata (Rdzeń, Granice, sprzeczności)."
    )
    p.add_argument("dane", help="katalog danych z podkatalogiem baza-nowa/")
    g = gotowosc(p.parse_args(argv).dane)
    slowo = {True: "zielone", False: "czerwone"}
    print(f"rdzeń: {slowo[g['rdzen']['ok']]}; granice: {slowo[g['granice']['ok']]}")
    print(
        f"fakty={g['fakty']} z_liczba={g['z_liczba']} sprzecznosci={len(g['sprzecznosci'])}"
    )
    if g["blokada"]:
        print(g["blokada"], file=sys.stderr)
    return 0 if not g["blokada"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
