"""Adresy www w danych oferty, bez zgadywania i bez pobierania: lista {adres, skad, kontekst} bez powtórzeń adresu.

Źródła (jak w prototypie etapu 1, `adresy_www.py`): strona firmy z bloku danych ogłoszenia
(`hiringOrganization.sameAs` i `.url`), `apply_url` z API Working Nomads, linki w opisie i domeny e-maili w opisie.
Surowe dane źródła przychodzą w pamięci z kroku pobrania oferty (bez odczytu śladu). Adresy portali i dostawców
poczty ogólnej pomija według list z ustawień (`odsiew/oferta_adresy_ustawienia.py`).
"""

from __future__ import annotations

import re

from automat import slad
from odsiew.oferta_adresy_ustawienia import ListyAdresow, listy

ZRODLA = "hiringOrganization sameAs/url, apply_url z API, linki w opisie, domeny e-maili w opisie"
SKAD_BLOK = "blok danych ogłoszenia: hiringOrganization."
SKAD_API = "API Working Nomads: apply_url (adres aplikowania)"
SKAD_LINK = "link w opisie"
SKAD_MAIL = "domena e-maila w opisie"
UWAGA_BEZ_SUROWYCH = "brak surowych danych źródła; przeszukany tylko opis"
SLOW_KONTEKSTU = 8
_MAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")


def kontekst(tekst: str, start: int, koniec: int, slow: int = SLOW_KONTEKSTU) -> str:
    """Do `slow` wyrazów przed adresem, sam adres i do `slow` wyrazów po nim, rozdzielone spacją."""
    przed = tekst[:start].split()[-slow:] if slow else []
    po = tekst[koniec:].split()[:slow]
    return " ".join(przed + [tekst[start:koniec]] + po)


def _linki(opis: str):
    # Techniczny wzorzec adresu internetowego (schemat http albo https), nie słowo decydujące o ofercie.
    # Nawias hosta IPv6 należy do adresu, w odróżnieniu od nawiasu otaczającego link w tekście.
    return re.finditer(r"https?://(?:\[[^\s\"'<>)\[\]]+\])?[^\s\"'<>)\]]*", opis, re.I)


def _z_bloku(surowe: dict, ust: ListyAdresow) -> list[dict]:
    jp = surowe.get("jobposting") or {}
    org = jp.get("hiringOrganization") if isinstance(jp, dict) else None
    wynik = []
    if isinstance(org, dict):
        for k in ("sameAs", "url"):
            for v in org.get(k) if isinstance(org.get(k), list) else [org.get(k)]:
                if v and not ust.portal(str(v)):
                    wynik.append({"adres": str(v), "skad": f"{SKAD_BLOK}{k}", "kontekst": ""})
    return wynik


def _z_api(surowe: dict) -> list[dict]:
    wn = surowe.get("workingnomads") or {}
    adres = wn.get("apply_url") if isinstance(wn, dict) else None
    if not isinstance(adres, str) or not adres.strip():
        return []
    return [{"adres": adres, "skad": SKAD_API, "kontekst": f"apply_option: {wn.get('apply_option', '')}"}]


def _z_opisu(opis: str, ust: ListyAdresow) -> list[dict]:
    wynik = []
    for m in _linki(opis):
        u = m.group().rstrip(".,;:")
        if not ust.portal(u):
            wynik.append({"adres": u, "skad": SKAD_LINK, "kontekst": kontekst(opis, m.start(), m.end())})
    for m in _MAIL.finditer(opis):
        dom = m.group(1).strip(".").lower()
        if not ust.poczta_ogolna(dom) and not ust.portal(dom):
            wynik.append({"adres": "https://" + dom, "skad": f"{SKAD_MAIL} ({m.group().strip('.')})",
                          "kontekst": kontekst(opis, m.start(), m.end())})
    return wynik


def bez_powtorzen(adresy: list[dict]) -> list[dict]:
    """Pierwsze wystąpienie każdego adresu (bez wielkości liter i końcowego ukośnika)."""
    widziane, unikalne = set(), []
    for a in adresy:
        klucz = a["adres"].lower().rstrip("/")
        if klucz not in widziane:
            widziane.add(klucz)
            unikalne.append(a)
    return unikalne


@slad.wezel("Oferta: adresy www w danych", pomin=("rekord", "surowe", "ustawienia"))
def adresy_w_danych(rekord: dict, surowe: dict | None, ustawienia: ListyAdresow | None = None) -> tuple[list[dict], str]:
    """(adresy, uwaga) z surowych danych źródła i opisu zunifikowanej oferty (`rekord["opis"]`).

    `surowe` None albo puste: przeszukany tylko opis, uwaga mówi o braku surowych danych.
    """
    ust = ustawienia or listy(rekord)
    zrodlo = surowe if isinstance(surowe, dict) else {}
    adresy = bez_powtorzen([*_z_bloku(zrodlo, ust), *_z_api(zrodlo), *_z_opisu(rekord.get("opis") or "", ust)])
    uwaga = "" if zrodlo else UWAGA_BEZ_SUROWYCH
    if slad.aktywny():
        slad.dane({"adresy": adresy, "uwaga": uwaga}, wejscie={"źródła": ZRODLA})
    return adresy, uwaga
