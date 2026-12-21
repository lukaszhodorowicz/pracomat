"""Tekst dla modelu pól: pola, które portal podaje wprost, jako nagłówek, potem cały opis oferty (bez ucinania, D-2026-12-11-05).

Model dostaje te same dane co skrypt odsiewu (uwaga właściciela z 12.12.2026). Wynik jest identyczny znak w znak z funkcją
prototypu `etap6_nuextract.tekst_dla_modelu` (D-2026-12-13-08) dla rekordu w jednym formacie pól (`oferta_rekord.rekord_ujednolicony`).
Etykiety pól, ich kolejność, pomijana lista wyboru krajów i warunki źródeł adresów leżą w pliku danych `pola_portalu.json`.
Funkcje czyste: bez sieci, bez zapisu i bez śladu (ślad zapytania robią klient modelu i krok odsiewu).
"""

import html
import json
import re
from functools import lru_cache
from pathlib import Path

PLIK_POL = Path(__file__).with_name("pola_portalu.json")
# Technika formatu: widełki z samej liczby (cyfry, spacje, kropki, przecinki) dostają „od”/„do”, napis portalu zostaje jak jest.
RX_LICZBA = re.compile(r"[\d\s.,]+")
ENCJE_RAZY = 3  # encje bywają podwójne (np. „&amp;#8211;” w tytułach z jobicy), jak w prototypie


@lru_cache(maxsize=1)
def pola_portalu() -> dict:
    """Opis nagłówka z `pola_portalu.json` (pola z etykietami, wynagrodzenie, pomijane wartości, adresy)."""
    return json.loads(PLIK_POL.read_text(encoding="utf-8"))


def bez_encji(t) -> str:
    """Tekst bez encji HTML (do trzech warstw) ze zwiniętymi białymi znakami."""
    t = str(t or "")
    for _ in range(ENCJE_RAZY):
        t2 = html.unescape(t)
        if t2 == t:
            break
        t = t2
    return " ".join(t.split())


def widelki_portalu(r: dict) -> str:
    """Widełki z pól portalu jednym napisem: „6000–10000 PLN MONTH”, „od 15000 PLN Month”, „17,621 PLN gross monthly”."""
    w = pola_portalu()["wynagrodzenie"]
    od, do = bez_encji(r.get(w["od"])), bez_encji(r.get(w["do"]))
    if not od and not do:
        return ""
    if od and do:
        kw = f"{od}–{do}"
    elif od:
        kw = f"od {od}" if RX_LICZBA.fullmatch(od) else od
    else:
        kw = f"do {do}" if RX_LICZBA.fullmatch(do) else do
    return " ".join([kw] + [bez_encji(r.get(x)) for x in w["dopiski"] if bez_encji(r.get(x))])


def tekst_dla_modelu(r: dict) -> str:
    """Nagłówek „<etykieta> (portal): <wartość>” z pól portalu, pusta linia i cały opis; bez pól portalu sam opis."""
    opis_pol = pola_portalu()
    dopisek, pomijane, wyn = opis_pol["dopisek"], opis_pol["pomijane_z"], opis_pol["wynagrodzenie"]
    pola = []
    for klucz, etykieta in opis_pol["pola"]:
        wartosc = bez_encji(r.get(klucz))
        if klucz in pomijane and pomijane[klucz] in wartosc:
            wartosc = ""
        if wartosc:
            pola.append(f"{etykieta}{dopisek}: {wartosc}")
        if klucz == wyn["po"] and (w := widelki_portalu(r)):
            pola.append(f"{wyn['etykieta']}{dopisek}: {w}")
    for a in opis_pol["adresy"]:
        if r.get(a["klucz"]) and str(r.get(a["zrodlo"]) or "").startswith(a["zrodlo_od"]):
            pola.append(f"{a['etykieta']}{dopisek}: {bez_encji(r[a['klucz']])}")
    return ("\n".join(pola) + "\n\n" if pola else "") + (r.get("opis") or "")
