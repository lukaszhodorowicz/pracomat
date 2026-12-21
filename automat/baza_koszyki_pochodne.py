"""Buduje trzy koszyki stałe z faktów i zweryfikowanych odpowiedzi K7."""

from __future__ import annotations

import fcntl
import json
from pathlib import Path

from automat import baza_koszyki_katalog, baza_koszyki_zdania, baza_model
from automat.baza_akcje import dane_kandydata
from automat.baza_koszyki_kontrola import sprawdz_wybor
from automat.baza_rozmowa_akcje import brama_etapu
from automat.baza_koszyki_przypisanie import odpowiedz_kroku

ETAP = "baza_koszyki"
PROMPT = "koszyki-osiagniecia.md"


def doswiadczenie(zdania):
    """Zwraca numery wszystkich zdań doświadczenia oraz ich podział na sekcje."""
    numery = []
    sekcje = {}
    for zdanie in zdania:
        if zdanie["plik"] == "00-rdzen/doswiadczenie.md":
            nr = zdanie["nr"]
            numery.append(nr)
            sekcje.setdefault(zdanie["sekcja"], []).append(nr)
    return {
        "zdania": numery,
        "sekcje": [{"naglowek": naglowek, "zdania": numery_sekcji}
                   for naglowek, numery_sekcji in sekcje.items()],
    }


def wyksztalcenie(zdania, tematyczne):
    """Zwraca zdania edukacyjne pominięte w przydziałach tematycznych po K5."""
    przypisane = {nr for numery in tematyczne.values() for nr in numery}
    return {"zdania": [
        z["nr"] for z in zdania
        if z["plik"] == "00-rdzen/edukacja-certyfikaty.md" and z["nr"] not in przypisane
    ]}


def pola_osiagniec(nazwa):
    return {"nazwa": nazwa, "nazwa_json": json.dumps(nazwa, ensure_ascii=False)}


def _odpowiedz(kon, nazwa, zdania, *, plik=None, krok=None, stan=None, brama=None,
               model="", wysilek="", postep=None, fabryka=None):
    """Wybiera osiągnięcia z jednego koszyka, korzystając z zapisanego wyniku K7."""
    teksty = {z["nr"]: z["tekst"] for z in sorted(zdania, key=lambda z: z["nr"])}
    krok = krok or f"K7, koszyk „{nazwa}”"

    def zapytaj(prompt, tresc, **opcje):
        nonlocal brama, model, wysilek
        if brama is None:
            brama, model, wysilek = (fabryka or brama_etapu)(kon, ETAP)
        odpowiedz, _ = baza_model.wywolaj(brama, ETAP, prompt, tresc, model, stan, wysilek, **opcje)
        return odpowiedz

    return odpowiedz_kroku(
        plik, krok, PROMPT, pola_osiagniec(nazwa),
        teksty, lambda odp: sprawdz_wybor(odp, teksty, nazwa, krok), zapytaj, postep,
    )


def osiagniecia_koszyka(kon, nazwa, zdania, **opcje):
    return _odpowiedz(kon, nazwa, zdania, **opcje)


def osiagniecia(kon, koszyki, *, dane=None, postep=None, **opcje):
    """Odpytuje kolejno koszyki z rekordami zdań i zapisuje pochodzenie osiągnięć."""
    cel = Path(dane).expanduser() if dane is not None else dane_kandydata(kon)
    wyniki = cel / "koszyki" / "wyniki"
    wyniki.mkdir(parents=True, exist_ok=True)
    pochodzenie = {}
    with (wyniki / ".osiagniecia.lock").open("a") as blokada:
        fcntl.flock(blokada, fcntl.LOCK_EX)
        for koszyk in koszyki:
            nr = koszyk["nr"]
            plik = wyniki / f"k7-{nr:02}.json"
            odpowiedz = _odpowiedz(
                kon, koszyk["nazwa"], koszyk["zdania"],
                plik=plik if postep else None, krok=f"K7, koszyk {nr}", postep=postep, **opcje,
            )
            if not postep:
                baza_koszyki_zdania.zapisz_atomowo(
                    plik, json.dumps(odpowiedz, ensure_ascii=False, indent=2) + "\n"
                )
            for zdanie in odpowiedz["zdania"]:
                pochodzenie.setdefault(zdanie, []).append(nr)
    numery = sorted(pochodzenie)
    return {"zdania": numery, "z_koszykow": {str(nr): pochodzenie[nr] for nr in numery}}


def zbuduj(kon, zdania, katalog, tematyczne, *, do_k7=False, postep=None, **opcje):
    """Zwraca trzy koszyki stałe po K5, z numerami następującymi po tematycznych."""
    pozycje = [k for k in katalog["pozycje"] if k["rodzaj"] == "tematyczny"]
    stale = [k.copy() for k in katalog["pozycje"] if k["rodzaj"] != "tematyczny"]
    if not stale:
        stale = baza_koszyki_katalog.dopisz_stale(pozycje)[len(pozycje):]
    praca, wyniki, edukacja = stale
    if postep:
        postep("K6")
    praca.update(doswiadczenie(zdania))
    indeks = {z["nr"]: z for z in zdania}
    wejscia = [
        {**k, "zdania": [indeks[nr] for nr in tematyczne[k["nr"]]]} for k in pozycje
    ]
    wejscia.append({**praca, "zdania": [indeks[nr] for nr in praca["zdania"]]})
    wyniki.update(osiagniecia(kon, wejscia, postep=postep, **opcje))
    if do_k7:
        return [praca, wyniki]
    if postep:
        postep("K8")
    edukacja.update(wyksztalcenie(zdania, tematyczne))
    return [praca, wyniki, edukacja]
