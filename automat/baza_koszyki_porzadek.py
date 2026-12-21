"""Porządkuje koszyki kompetencji (K9): każde zdanie zostaje w jednym koszyku, wskazanym przez model.

Każdy koszyk tematyczny i Wykształcenie dostaje jedno wywołanie. Wszystkie wejścia powstają ze stanu
sprzed porządkowania, a przeniesienia są stosowane dopiero po komplecie poprawnych odpowiedzi. Koszyki
Doświadczenie zawodowe i Osiągnięcia celowo powtarzają zdania, więc nie biorą udziału.
"""

from __future__ import annotations

import fcntl
import json
from hashlib import sha256
from pathlib import Path

from automat import baza_koszyki_kontrola as kontrola
from automat import baza_koszyki_zdania, baza_model
from automat.baza_akcje import dane_kandydata
from automat.baza_koszyki_przypisanie import odpowiedz_kroku
from automat.baza_rozmowa_akcje import brama_etapu
from automat.brama import BladOdpowiedzi

ETAP = "baza_koszyki_porzadek"
PROMPT = "koszyki-porzadek.md"
RODZAJE = ("tematyczny", "wyksztalcenie")


def _zapisz(plik, wynik):
    baza_koszyki_zdania.zapisz_atomowo(plik, json.dumps(wynik, ensure_ascii=False, indent=2) + "\n")


def _linia(koszyk) -> str:
    return f"{koszyk['nr']}. {koszyk['nazwa']}: {koszyk['opis']}"


def pola_polecenia(koszyk, kompetencyjne) -> dict:
    """Pola szablonu polecenia: linia własnego koszyka i lista koszyków z numerami katalogu."""
    return {"koszyk": _linia(koszyk), "lista": "\n".join(_linia(k) for k in kompetencyjne)}


def sprawdz_polecenia(kompetencyjne) -> None:
    """Polecenie każdego koszyka równa się wzorowi poza linią „Twój koszyk” (kontrola przed wysłaniem)."""
    znak = "\x00"
    lista = pola_polecenia(kompetencyjne[0], kompetencyjne)["lista"] if kompetencyjne else ""
    wzor = baza_model.system_prompt(PROMPT, pola_promptu={"koszyk": znak, "lista": lista}).split("\n")
    wlasna = next(nr for nr, linia in enumerate(wzor) if znak in linia)
    if len(lista.split("\n")) != len(kompetencyjne):
        raise BladOdpowiedzi("K9: nazwa albo opis koszyka zawiera znak nowej linii")
    for koszyk in kompetencyjne:
        pola = pola_polecenia(koszyk, kompetencyjne)
        linie = baza_model.system_prompt(PROMPT, pola_promptu=pola).split("\n")
        oczekiwane = [*wzor[:wlasna], wzor[wlasna].replace(znak, pola["koszyk"]), *wzor[wlasna + 1:]]
        if linie != oczekiwane:
            raise BladOdpowiedzi(
                f"K9, koszyk {koszyk['nr']}: polecenie różni się od wzoru poza linią „Twój koszyk”"
            )


def _sprawdz_wejscie(wyniki, kompetencyjne, teksty):
    plik = wyniki / "porzadek-wejscie.json"
    wejscie = json.dumps([kompetencyjne, sorted(teksty.items())], ensure_ascii=False, sort_keys=True)
    odcisk = sha256(wejscie.encode("utf-8")).hexdigest()
    if plik.exists():
        if json.loads(plik.read_text(encoding="utf-8")) != odcisk:
            raise BladOdpowiedzi("K9: koszyki lub zdania zmieniły się od rozpoczęcia porządkowania")
    else:
        _zapisz(plik, odcisk)


def zastosuj(kompetencyjne, odpowiedzi) -> tuple[dict, list]:
    """Zwraca nowe przydziały i listę przeniesień {nr, z, do} w kolejności koszyków i decyzji."""
    nowe = {k["nr"]: [] for k in kompetencyjne}
    przeniesienia = []
    for koszyk in kompetencyjne:
        z = koszyk["nr"]
        cele = {d["nr"]: d["koszyk"] for d in odpowiedzi.get(z, {"decyzje": []})["decyzje"]}
        for nr in koszyk["zdania"]:
            do = cele.get(nr, z)
            nowe[do].append(nr)
            if do != z:
                przeniesienia.append({"nr": nr, "z": z, "do": do})
    for numery in nowe.values():
        numery.sort()
    kontrola.sprawdz_rozlacznosc(nowe, "K9")
    return nowe, przeniesienia


def uporzadkuj(kon, zdania, koszyki, *, dane=None, stan=None, brama=None, model="", wysilek="", postep=None, puste=False, fabryka=None) -> dict:
    """Odpytuje kolejno koszyki z kompetencjami i po komplecie odpowiedzi przenosi zdania.

    `koszyki` to pełny stan: pozycje katalogu (nr, nazwa, opis, rodzaj) z listą numerów w polu „zdania”.
    Wynik: ten sam stan po przeniesieniach (koszyki stałe bez zmian) oraz lista przeniesień.
    """
    kompetencyjne = [
        {"nr": k["nr"], "nazwa": k["nazwa"], "opis": k["opis"], "zdania": list(k["zdania"])}
        for k in koszyki if k["rodzaj"] in RODZAJE
    ]
    teksty = {z["nr"]: z["tekst"].replace("**", "") for z in zdania}
    if len(teksty) != len(zdania):
        raise BladOdpowiedzi("K9: wejście zawiera powtórzony numer zdania")
    przed = kontrola.sprawdz_rozlacznosc({k["nr"]: k["zdania"] for k in kompetencyjne}, "K9, stan wejściowy")
    spoza = przed - set(teksty)
    if spoza:
        raise BladOdpowiedzi(f"K9: zdanie {min(spoza)} z koszyka nie ma treści na wejściu")
    sprawdz_polecenia(kompetencyjne)
    numery_koszykow = {k["nr"] for k in kompetencyjne}

    def zapytaj(prompt, tresc, **opcje):
        nonlocal brama, model, wysilek
        if brama is None:
            brama, model, wysilek = (fabryka or brama_etapu)(kon, ETAP)
        odpowiedz, _ = baza_model.wywolaj(brama, ETAP, prompt, tresc, model, stan, wysilek, **opcje)
        return odpowiedz

    cel = Path(dane).expanduser() if dane is not None else dane_kandydata(kon)
    wyniki = cel / "koszyki" / "wyniki"
    wyniki.mkdir(parents=True, exist_ok=True)
    with (wyniki / ".porzadek.lock").open("a") as blokada:
        fcntl.flock(blokada, fcntl.LOCK_EX)
        _sprawdz_wejscie(wyniki, kompetencyjne, {nr: teksty[nr] for nr in przed})
        odpowiedzi = {}
        for koszyk in kompetencyjne:
            if not koszyk["zdania"] and not puste:
                continue
            nr = koszyk["nr"]
            wejscie = {numer: teksty[numer] for numer in koszyk["zdania"]}
            krok = f"K9, koszyk {nr}"
            odpowiedzi[nr] = odpowiedz_kroku(
                wyniki / f"k9-{nr:02}.json", krok, PROMPT, pola_polecenia(koszyk, kompetencyjne), wejscie,
                lambda odpowiedz: kontrola.sprawdz_decyzje(odpowiedz, wejscie, numery_koszykow, krok), zapytaj, postep,
            )
        nowe, przeniesienia = zastosuj(kompetencyjne, odpowiedzi)
        _zapisz(cel / "koszyki" / "przeniesienia.json", przeniesienia)
    return {
        "koszyki": [{**k, "zdania": nowe[k["nr"]]} if k["nr"] in nowe else k for k in koszyki],
        "przeniesienia": przeniesienia,
    }
