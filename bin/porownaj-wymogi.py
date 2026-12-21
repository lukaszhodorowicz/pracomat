#!/usr/bin/env python3
"""Porównaj zapisane wymogi i skróty zapytań NuExtract3 z krokiem 9 prototypu."""

import argparse
import importlib
import json
import sys
from collections import defaultdict, deque
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat.magazyn_sqlite import MagazynSqlite  # noqa: E402
from odsiew import wymogi_magazyn, wymogi_uruchom  # noqa: E402
from odsiew.model_pol import szablon, zapytanie  # noqa: E402
from odsiew.wymogi_wynik import (  # noqa: E402
    POLE_KLUCZOWE, POLE_MILE_WIDZIANE, hash_wejscia_tekstu, normalizuj,
)

LISTY = {POLE_KLUCZOWE: "kluczowe", POLE_MILE_WIDZIANE: "mile_widziane"}
WYJATKI = {"625/13413": "przykład w zapytaniu", "625/13405": "brak sekcji wymagań"}


def czytaj(plik):
    return json.loads(plik.read_text(encoding="utf-8"))


def czytnik_prototypu(katalog):
    poprzednie_bajty = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(katalog))
    try:
        krok = importlib.import_module("krok9_wymogi")
    finally:
        sys.path.remove(str(katalog))
        sys.dont_write_bytecode = poprzednie_bajty
    wzor = czytaj(katalog / "szablon-pelny-nuextract3-v3.json")
    rekordy = {x["rekord"]["oferta"]: x["rekord"] for x in czytaj(katalog / "wynik-krok11.json")}
    rozmowa = krok.szablon_rozmowy()

    def wiadomosc(rola, *teksty):
        return {"role": rola, "content": [{"type": "text", "text": t} for t in teksty]}

    def formatuj(wartosc):
        return json.dumps(wartosc, ensure_ascii=False, indent=4)

    przyklady = [wiadomosc("developer", krok.M.tekst_dla_modelu(rekordy[k]), formatuj(w))
                 for k, w in wzor["przyklady"].items()]

    def renderuj(rekord):
        return rozmowa.render(
            messages=[*przyklady, wiadomosc("user", krok.M.tekst_dla_modelu(rekord))],
            template=formatuj(wzor["szablon"]), instructions=None,
            enable_thinking=False, add_generation_prompt=True,
        )

    return renderuj


def porownaj_zapytania(katalog, wiersze):
    renderuj = czytnik_prototypu(katalog)
    pola, przyklady = szablon.szablon_i_przyklady_wymogow()
    for wpis in czytaj(katalog / "odsiew-k8.json")["oferty"]:
        if wpis["status"] != "w grze":
            continue
        rekord = wpis["rekord"]
        oferta = rekord["oferta"]
        tab, _ = map(int, oferta.split("/"))
        wiersz = wiersze.get(oferta)
        wzorzec = hash_wejscia_tekstu(renderuj(rekord))
        produkcja = None
        if wiersz is not None:
            tekst, _ = wymogi_uruchom._wejscie(tab, wiersz)
            produkcja = hash_wejscia_tekstu(zapytanie.zapytanie(pola, przyklady, tekst))
        yield oferta, {"produkcja": produkcja, "wzorzec": wzorzec, "zgodne": produkcja == wzorzec}


def _niezgodne(wzorzec, produkcja):
    """Dopasuj wystąpienia w obrębie jednej listy, zachowując indeksy odpowiedzi."""
    indeksy = defaultdict(deque)
    for i, tekst in enumerate(produkcja):
        indeksy[normalizuj(tekst)].append(i)
    brakujace = []
    for i, tekst in enumerate(wzorzec):
        kolejka = indeksy[normalizuj(tekst)]
        if kolejka:
            kolejka.popleft()
        else:
            brakujace.append(i)
    return brakujace, sorted(i for kolejka in indeksy.values() for i in kolejka)


def porownaj_oferte(wzorzec, wynik):
    """Policz zgodność wymogów według rodzaju i zestaw wszystkie pola odpowiedzi."""
    wynik = wynik or {}
    oferta = wzorzec["oferta"]
    roznice = []
    pewnosc_w = {p["pole"]: p for p in wzorzec.get("pola", [])}
    pewnosc_p = {p["pole"]: p for p in wynik.get("pewnosc", [])}

    def roznica(pole, wartosc_w, wartosc_p):
        wpis = {"pole": pole, "wzorzec": wartosc_w, "produkcja": wartosc_p}
        for nazwa, pewnosc, wartosc in (
            ("wzorzec", pewnosc_w, wartosc_w), ("produkcja", pewnosc_p, wartosc_p),
        ):
            token = pewnosc.get(pole, {}) if wartosc is not None else {}
            wpis[f"{nazwa}_min"] = token.get("min")
            wpis[f"{nazwa}_token"] = token.get("najslabszy_token")
        roznice.append(wpis)

    wartosci = wzorzec["wartosci"]
    wedlug_rodzaju = {}
    for pole, klucz in LISTY.items():
        w, p = wartosci.get(pole) or [], wynik.get(klucz) or []
        brak, nadmiar = _niezgodne(w, p)
        wedlug_rodzaju[klucz] = {
            "wzorzec": len(w), "produkcja": len(p), "zgodne": len(w) - len(brak),
            "zgodna_kolejnosc": list(map(normalizuj, w)) == list(map(normalizuj, p)),
        }
        for i in brak:
            roznica(f"{pole}[{i}]", w[i], None)
        for i in nadmiar:
            roznica(f"{pole}[{i}]", None, p[i])

    pola = tuple(k for k in szablon.szablon_i_przyklady_wymogow()[0] if k not in LISTY)
    nowe = wynik.get("pola", {})
    for pole in pola:
        if (pole in wartosci, wartosci.get(pole)) != (pole in nowe, nowe.get(pole)):
            roznica(pole, wartosci.get(pole), nowe.get(pole))
            roznice[-1]["obecne"] = {"wzorzec": pole in wartosci, "produkcja": pole in nowe}

    return {
        "oferta": oferta, "uwaga": WYJATKI.get(oferta), "stan": wynik.get("stan", "brak"),
        **{k: sum(rodzaj[k] for rodzaj in wedlug_rodzaju.values()) for k in ("wzorzec", "produkcja", "zgodne")},
        "wedlug_rodzaju": wedlug_rodzaju,
        "poza_tekstem": wynik.get("kontrola", {}).get("wymogi_poza_tekstem") if wynik.get("stan") == "ok" else None,
        "czas_wzorca": wzorzec.get("sekundy"), "czas_produkcji": wynik.get("czas", {}).get("sekundy"),
        "roznice": roznice, "pola_porownane": list(pola),
        "pierwsza_roznica": roznice[0] if roznice else None,
    }


def wiersze_bazy(sciezka, oferty):
    tabele = dict.fromkeys(int(o.split("/")[0]) for o in oferty)
    magazyn = MagazynSqlite(SimpleNamespace(tabele=tabele), tylko_odczyt=True, plik=str(sciezka))
    try:
        return {f"{tab}/{w['id']}": w for tab in tabele for w in magazyn.wiersze_odsiewu(tab)}
    finally:
        magazyn.zamknij()


def podsumowanie(raport):
    odbior = [r for r in raport if not r["uwaga"]]
    return {
        "zgodne_zapytania": sum(r["zapytanie"]["zgodne"] for r in raport),
        "oferty_bez_wymogow_poza_tekstem": sum(r["poza_tekstem"] == [] for r in raport),
        "zgodne": sum(r["zgodne"] for r in raport),
        "wzorzec": sum(r["wzorzec"] for r in raport),
        "zgodne_bez_ofert_oznaczonych": sum(r["zgodne"] for r in odbior),
        "wzorzec_bez_ofert_oznaczonych": sum(r["wzorzec"] for r in odbior),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prototyp", required=True, type=Path)
    parser.add_argument("--baza", required=True, type=Path)
    parser.add_argument("--tylko-zapytania", action="store_true", help="Sprawdź wejście przed biegiem modelu")
    args = parser.parse_args(argv)
    wzorzec = czytaj(args.prototyp / "wynik-krok9-wymogi.json")
    wiersze = wiersze_bazy(args.baza, [r["oferta"] for r in wzorzec])
    zapytania = dict(porownaj_zapytania(args.prototyp, wiersze))
    if set(zapytania) != {r["oferta"] for r in wzorzec}:
        parser.error("Lista ofert w grze różni się od listy wyników prototypu.")
    if args.tylko_zapytania:
        print(json.dumps(zapytania, ensure_ascii=False, indent=2))
        return int(not all(z["zgodne"] for z in zapytania.values()))
    raport = []
    for r in wzorzec:
        oferta = r["oferta"]
        wynik = wymogi_magazyn.odczytaj(wiersze.get(oferta, {}))
        raport.append({**porownaj_oferte(r, wynik), "zapytanie": zapytania[oferta]})
    print(json.dumps({"podsumowanie": podsumowanie(raport), "oferty": raport}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
