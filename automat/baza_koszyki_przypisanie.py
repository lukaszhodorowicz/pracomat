"""Przypisuje zdania do koszyków w kolejności katalogu i dopisuje pewne decyzje K5."""

from __future__ import annotations

import fcntl
import json
from hashlib import sha256
from pathlib import Path

from automat import baza_koszyki_kontrola as kontrola
from automat import baza_koszyki_katalog, baza_koszyki_zdania, baza_model, obca_tresc
from automat.baza_akcje import dane_kandydata
from automat.baza_rozmowa_akcje import brama_etapu
from automat.baza_koszyki_proby import z_ponowieniem
from automat.brama import BladOdpowiedzi

ETAP = "baza_koszyki"


def _zapisz(plik, wynik):
    baza_koszyki_zdania.zapisz_atomowo(plik, json.dumps(wynik, ensure_ascii=False, indent=2) + "\n")


def _odcisk_wejscia(pozycje, zdania):
    wejscie = json.dumps([pozycje, zdania], ensure_ascii=False, sort_keys=True)
    return sha256(wejscie.encode("utf-8")).hexdigest()


def _sprawdz_wejscie(wyniki, pozycje, zdania):
    plik = wyniki / "przypisanie-wejscie.json"
    odcisk = _odcisk_wejscia(pozycje, zdania)
    if plik.exists():
        if json.loads(plik.read_text(encoding="utf-8")) != odcisk:
            raise BladOdpowiedzi("K4: katalog lub zdania zmieniły się od rozpoczęcia przypisania")
    else:
        _zapisz(plik, odcisk)


def _odczytaj_odpowiedz(tekst, krok):
    try:
        odpowiedz = baza_model.odczytaj_scisly_json(tekst)
        if not isinstance(odpowiedz, dict):
            raise BladOdpowiedzi("odpowiedź nie jest obiektem JSON")
        return odpowiedz
    except BladOdpowiedzi as exc:
        raise BladOdpowiedzi(f"{krok}: {exc}") from exc


def ramka_zdan(zdania):
    tekst = "".join(f"{nr}. {tresc}\n" for nr, tresc in zdania.items())
    return obca_tresc.opakuj(tekst, "zdania z CV")


def odpowiedz_kroku(plik, krok, prompt, pola, zdania, sprawdz, zapytaj, postep=None):
    """Zwraca zapisaną odpowiedź kroku albo pyta model, ponawiając raz błędną odpowiedź.

    Przy wznowieniu bierze pod uwagę próby tego wywołania zapisane przed przerwaniem.
    """
    if plik is not None and plik.exists():
        odpowiedz = _odczytaj_odpowiedz(plik.read_text(encoding="utf-8"), krok)
        sprawdz(odpowiedz)
        return odpowiedz

    tresc = ramka_zdan(zdania)

    def odczytaj(surowa):
        odpowiedz = _odczytaj_odpowiedz(surowa, krok)
        sprawdz(odpowiedz)
        return odpowiedz

    odpowiedz = z_ponowieniem(krok, lambda: zapytaj(
        prompt, tresc, pola_promptu=pola, sprawdz=sprawdz,
        odczytaj_json=lambda surowa: _odczytaj_odpowiedz(surowa, krok),
    ), odczytaj, postep)
    if plik is not None:
        _zapisz(plik, odpowiedz)
    if postep:
        postep(krok)
    return odpowiedz


def _przypisz(wyniki, zdania, pozycje, zapytaj, postep):
    koszyki = {}
    pozostale = zdania.copy()
    for koszyk in pozycje:
        nr = koszyk["nr"]
        pola = {
            "nazwa": koszyk["nazwa"], "opis": koszyk["opis"],
            "nazwa_json": json.dumps(koszyk["nazwa"], ensure_ascii=False),
        }
        odpowiedz = odpowiedz_kroku(
            wyniki / f"k4-{nr:02}.json", f"K4, koszyk {nr}", "koszyki-przypisanie.md",
            pola, pozostale,
            lambda odpowiedz: kontrola.sprawdz_przypisanie(odpowiedz, pozostale, koszyk), zapytaj, postep,
        )
        koszyki[nr] = odpowiedz["zdania"]
        for przypisany in koszyki[nr]:
            del pozostale[przypisany]

    przypisane_k4, _ = kontrola.podsumuj(koszyki, zdania, "K4")
    katalog = "\n".join(f"{k['nr']}. {k['nazwa']}: {k['opis']}" for k in pozycje)
    odpowiedz = odpowiedz_kroku(
        wyniki / "k5.json", "K5", "koszyki-dopisanie.md",
        {"liczba_zdan": len(pozostale), "katalog": katalog}, pozostale,
        lambda odpowiedz: kontrola.sprawdz_dopisanie(odpowiedz, pozostale, len(pozycje)), zapytaj, postep,
    )
    for decyzja in odpowiedz["zdania"]:
        if decyzja["pewnosc"] > kontrola.PROG_PEWNOSCI:
            koszyki[decyzja["najlepszy_koszyk"]].append(decyzja["nr"])

    razem, bez_koszyka = kontrola.podsumuj(koszyki, zdania, "K5")
    return {"koszyki": koszyki, "przypisane_k4": przypisane_k4,
            "dopisane_k5": razem - przypisane_k4, "bez_koszyka": bez_koszyka}


def przypisz(kon, zdania, katalog, *, dane=None, stan=None, brama=None, model="", wysilek="", postep=None, fabryka=None):
    """Wznawia K4 i K5 z zapisanych odpowiedzi i zwraca przydziały oraz liczniki."""
    if not baza_koszyki_katalog.zatwierdzony(katalog):
        raise BladOdpowiedzi("K4: katalog koszyków wymaga zatwierdzenia")
    pozycje = [k for k in katalog["pozycje"] if k["rodzaj"] == "tematyczny"]
    if not pozycje or [k["nr"] for k in pozycje] != list(range(1, len(pozycje) + 1)):
        raise BladOdpowiedzi("K4: koszyki tematyczne muszą być ponumerowane kolejno od 1")
    teksty = {z["nr"]: z["tekst"] for z in zdania}
    if len(teksty) != len(zdania):
        raise BladOdpowiedzi("K4: wejście zawiera powtórzony numer zdania")

    def zapytaj(prompt, tresc, **opcje):
        nonlocal brama, model, wysilek
        if brama is None:
            brama, model, wysilek = (fabryka or brama_etapu)(kon, ETAP)
        odpowiedz, _ = baza_model.wywolaj(brama, ETAP, prompt, tresc, model, stan, wysilek, **opcje)
        return odpowiedz

    cel = Path(dane).expanduser() if dane is not None else dane_kandydata(kon)
    wyniki = cel / "koszyki" / "wyniki"
    wyniki.mkdir(parents=True, exist_ok=True)
    with (wyniki / ".przypisanie.lock").open("a") as blokada:
        fcntl.flock(blokada, fcntl.LOCK_EX)
        _sprawdz_wejscie(wyniki, pozycje, list(teksty.items()))
        return _przypisz(wyniki, teksty, pozycje, zapytaj, postep)
