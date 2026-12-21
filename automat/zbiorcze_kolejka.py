"""Kolejka zbiorczego uzupełniania pytań dla `/baza/pytania`: jedna lista pytań z ofert i z ocen, filtr, postęp i bieżące pytanie.

Moduł nie zna HTML ani HTTP. Pytania z `pytania.md` ofert (`baza_pytania.zbierz`) i zgrupowane pytania z ocen
(`baza_rozmowa.zbierz_pytania_oceny`) trafiają do jednej listy pozycji. Pozycja ma rodzaj `blokuje` („Wstrzymuje CV”)
albo `baza` („Dla bazy faktów”), stan (`nowe`, `propozycja`, `zapisane`, `pominiete`) i listę ofert, na które wpływa.
Pytania tylko do odczytu („flaga”) idą osobno. Nic tu się nie zapisuje.
"""

from __future__ import annotations

from automat import baza_pytania as bq
from automat import ocena_pytania as op
from automat import teczka

BLOKUJE = "blokuje"
BAZA = "baza"
WSZYSTKIE = "wszystkie"
FILTRY = (WSZYSTKIE, BLOKUJE, BAZA)
OTWARTE = ("nowe", "propozycja")
KOLEJNOSC_RODZAJU = {BLOKUJE: 0, BAZA: 1}


def filtr_z_zapytania(zapytanie: dict | None) -> str:
    """Filtr kolejki z `?filtr=` (nieznana wartość to wszystkie pytania)."""
    wartosc = ((zapytanie or {}).get("filtr") or [WSZYSTKIE])[0]
    return wartosc if wartosc in FILTRY else WSZYSTKIE


def _oferta_pozycji(o: dict) -> dict:
    return {k: o[k] for k in ("tab", "wiersz", "firma", "tytul", "stan")}


def id_pozycji_oferty(o: dict, p: dict) -> str:
    return f"o.{o['tab']}.{o['wiersz']}.{p['id']}"


def id_pozycji_grupy(g: dict) -> str:
    return f"g.{g['klucz']}"


def _z_oferty(o: dict, p: dict) -> dict:
    return {
        "id": id_pozycji_oferty(o, p),
        "zrodlo": "oferta",
        "rodzaj": BLOKUJE if p["rodzaj"] == "blokuje" else BAZA,
        "stan": p["stan"],
        "pytanie": p["pytanie"],
        "oferty": [_oferta_pozycji(o)],
        "oferta": o,
        "p": p,
    }


def _z_grupy(g: dict) -> dict:
    odpowiedz = g.get("odpowiedz")
    stan = {"tak": "zapisane", "nie": "zapisane", "pomin": "pominiete"}.get(odpowiedz, "nowe")
    oferty = [_oferta_pozycji(o) for o in g["oferty"]]
    return {
        "id": id_pozycji_grupy(g),
        "zrodlo": "ocena",
        "rodzaj": BAZA,
        "stan": stan,
        "pytanie": g["pytanie"],
        "oferty": oferty,
        "oferta": oferty[0],
        "p": {"gdzie": "granica" if odpowiedz == "nie" else "baza"},
        "g": g,
    }


def zbierz_grupy(s, wyniki, *, ukonczone: bool = False, teczki: dict | None = None) -> list[dict]:
    return [_z_grupy(g) for g in op.zbierz_zbiorczo(s, wyniki, ukonczone=ukonczone, teczki=teczki)]


def zbierz(s, wyniki, *, teczki: dict | None = None, oferty: list | None = None) -> dict:
    """Oferty, ich pytania, otwarte grupy pytań z ocen i informacje do odczytu."""
    if teczki is None:
        teczki = teczka.indeks(wyniki)
    if oferty is None:
        oferty = bq.zbierz(s, wyniki, teczki=teczki)
    pozycje = zbierz_grupy(s, wyniki, teczki=teczki)
    informacje = []
    for o in oferty:
        for p in o["pytania"]:
            if p["stan"] == "info":
                informacje.append({"oferta": o, "p": p})
            else:
                pozycje.append(_z_oferty(o, p))
    return {"oferty": oferty, "pozycje": pozycje, "informacje": informacje}


def otwarte(pozycje: list[dict], filtr: str = WSZYSTKIE) -> list[dict]:
    """Pytania czekające na odpowiedź w kolejności: najpierw propozycje do zatwierdzenia, potem wstrzymujące CV, potem reszta."""
    lista = [x for x in pozycje if x["stan"] in OTWARTE and filtr in (WSZYSTKIE, x["rodzaj"])]
    return sorted(lista, key=lambda x: (x["stan"] != "propozycja", KOLEJNOSC_RODZAJU[x["rodzaj"]]))


def ukonczone(pozycje: list[dict]) -> list[dict]:
    """Pozycje zapisane albo pominięte (pokazywane w zwiniętej liście pod kolejką)."""
    return [x for x in pozycje if x["stan"] in ("zapisane", "pominiete")]


def liczniki(pozycje: list[dict]) -> dict:
    """{wszystkie, blokuje, baza}: liczba pytań czekających w każdym filtrze."""
    return {f: len(otwarte(pozycje, f)) for f in FILTRY}


def postep(pozycje: list[dict]) -> dict:
    """{zapisane, razem, procent, pominiete}: pominięte nie liczą się do „razem”, bo nie wracają na ekran."""
    zapisane = sum(x["stan"] == "zapisane" for x in pozycje)
    razem = zapisane + len(otwarte(pozycje))
    return {
        "zapisane": zapisane,
        "razem": razem,
        "procent": round(zapisane / razem * 100) if razem else 100,
        "pominiete": sum(x["stan"] == "pominiete" for x in pozycje),
    }


def biezace(kolejka: list[dict], zadane: str = "") -> dict | None:
    """Pytanie z `?pytanie=` jeśli jest w kolejce, inaczej pierwsze z kolejki; pusta kolejka to None."""
    return next((x for x in kolejka if x["id"] == zadane), kolejka[0] if kolejka else None)

