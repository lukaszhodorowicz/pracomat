"""Odtwarza archiwum prototypu bez modeli i może wczytać zweryfikowany wynik."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from automat import baza_koszyki as bieg
from automat import baza_koszyki_zdania as zrodlo
from automat.baza_koszyki_podglad import rozpakuj
from model_obca_tresc import _oczysc

DATA_ZATWIERDZENIA = "2026-12-13"


class NiezgodnyWzorzec(ValueError):
    """Wejście, odpowiedź lub wynik są niespójne z archiwum."""


class Raport:
    def __init__(self):
        print(f"{'Krok':<22} | {'Liczby':<32} | Wynik")

    def sprawdz(self, krok, liczby, zgodne):
        print(f"{krok:<22} | {str(liczby):<32} | {'zgodne' if zgodne else 'niezgodne'}")
        if not zgodne:
            raise NiezgodnyWzorzec(krok)


class Archiwum:
    BladModelu = RuntimeError

    def __init__(self, wzorzec, dane, lista):
        self.wzorzec = wzorzec
        self.dane = dane
        self.lista = lista
        self.uzyte = Counter()
        self.oczyszczone = set()

    def zapytaj(self, etap, system, tresc, *args, **kwargs):
        krok, _, numer = bieg.stan(self.dane)["krok"].partition(", koszyk ")
        nr = int(numer) if numer else 0
        wejscie, plik = self.pliki(krok, nr)
        tekst = (self.wzorzec / "wejscia" / wejscie).read_bytes().decode("utf-8")
        wyslane = rozpakuj(tresc)
        if wyslane != tekst:
            if wyslane != _oczysc(tekst):
                linia = next((i for i, (a, b) in enumerate(zip(wyslane.splitlines(), tekst.splitlines()), 1)
                              if a != b), None)
                raise NiezgodnyWzorzec(f"Wejście {wejscie} (pierwsza różna linia {linia})")
            self.oczyszczone.add(wejscie)
        self.uzyte[wejscie] += 1
        if plik is None:
            odpowiedz = {"katalog": self.lista[:self.tematyczne]}
        else:
            odpowiedz = bieg.odczytaj(self.wzorzec / "wyniki" / plik)
            if krok == "K5":
                # Archiwum K5 zachowuje decyzje, bez uzasadnień wymaganych w biegu na żywo.
                odpowiedz = {"zdania": [
                    {"powod": "Archiwum prototypu nie zapisało uzasadnienia.", **d} for d in odpowiedz
                ]}
            elif krok == "K7" and plik.startswith("k7/osiagniecia-"):
                # Notatka archiwisty o poprawce, poza odpowiedzią agenta.
                odpowiedz.pop("uwaga", None)
            elif krok == "K9":
                odpowiedz = {"decyzje": odpowiedz}
        return json.dumps(odpowiedz, ensure_ascii=False), {}

    @property
    def tematyczne(self):
        return len(self.lista) - 3

    def pliki(self, krok, nr):
        if krok == "K2":
            return f"krok2-cv-{len(bieg.odczytaj(self.dane / 'koszyki/zdania.json'))}.txt", None
        if krok == "K4":
            return f"krok4-cv-pozostale-{nr:02}.txt", f"k4/koszyk-{nr:02}.json"
        if krok == "K5":
            plik, = (self.wzorzec / "wejscia").glob("krok5-zdania-*.txt")
            return plik.name, "k5.json"
        if krok == "K7":
            wejscie = f"krok6-koszyk-{nr:02}.txt"
            blad = f"k7/blad-koszyk-{nr:02}.json"
            if not self.uzyte[wejscie] and (self.wzorzec / "wyniki" / blad).exists():
                return wejscie, blad
            return wejscie, f"k7/osiagniecia-{nr:02}.json"
        if krok == "K9":
            return f"krok7-koszyk-{nr:02}.txt", f"k9/decyzje-{nr:02}.json"
        raise NiezgodnyWzorzec(f"Nieoczekiwane wywołanie {krok}")


def _porownaj(koszyk, wzorzec, etap):
    ref = bieg.odczytaj(wzorzec / etap / f"koszyk-{koszyk['nr']:02}.json")
    return koszyk["nazwa"] == ref["koszyk"] and all(
        koszyk.get(klucz) == ref.get(klucz) for klucz in ("zdania", "sekcje", "z_koszykow")
    )


def _sprawdz_przydzial(cel, wzorzec, zdania, n, raport):
    przydzial = bieg.odczytaj(cel / "wyniki/przypisanie.json")
    k4 = [nr for i in range(1, n + 1)
          for nr in bieg.odczytaj(wzorzec / f"wyniki/k4/koszyk-{i:02}.json")["zdania"]]
    pozostale = {z["nr"] for z in zdania} - set(k4)
    k5 = bieg.odczytaj(wzorzec / "wyniki/k5.json")
    raport.sprawdz("K4", f"{len(k4)} / {len(pozostale)} pozostałych",
                   przydzial["przypisane_k4"] == len(k4) and pozostale == {d["nr"] for d in k5})
    dopisane = {d["nr"] for d in k5 if d["dopisane"]}
    raport.sprawdz("K5", f"{len(dopisane)} / {len(pozostale - dopisane)} bez koszyka",
                   przydzial["dopisane_k5"] == len(dopisane)
                   and set(przydzial["bez_koszyka"]) == pozostale - dopisane)


def _sprawdz_wynik(tymczasowe, wzorzec, do_k7, zdania, n, raport):
    cel = tymczasowe / "koszyki"
    _sprawdz_przydzial(cel, wzorzec, zdania, n, raport)
    przed = bieg.odczytaj(cel / "wyniki/przed-porzadkowaniem.json")
    raport.sprawdz("K5 tematyczne", n, all(_porownaj(k, wzorzec, "przed-porzadkowaniem") for k in przed[:n]))
    praca, wyniki = przed[n:n + 2]
    raport.sprawdz("K6 Doświadczenie", f"{len(praca['zdania'])} / {len(praca['sekcje'])} sekcji",
                   _porownaj(praca, wzorzec, "przed-porzadkowaniem"))
    raport.sprawdz("K7 Osiągnięcia", len(wyniki["zdania"]), _porownaj(wyniki, wzorzec, "przed-porzadkowaniem"))
    if do_k7:
        pliki = (wzorzec / "ocena-27" / "koszyki").glob("*.json")
        ref = sorted((bieg.odczytaj(p) for p in pliki), key=lambda k: k["koszyk"])
        _, dla_oceny = bieg.dla_oceny(tymczasowe)
        raport.sprawdz("K7 do oceny", len(dla_oceny), sorted(dla_oceny, key=lambda k: k["koszyk"]) == ref)
        return
    edukacja = przed[-1]
    raport.sprawdz("K8 Wykształcenie", len(edukacja["zdania"]), _porownaj(edukacja, wzorzec, "przed-porzadkowaniem"))
    ruchy = bieg.odczytaj(cel / "przeniesienia.json")
    ref_ruchy = bieg.odczytaj(wzorzec / "przeniesienia.json")
    raport.sprawdz("K9 przeniesienia", len(ruchy), ruchy == ref_ruchy)
    wynik = bieg.odczytaj(cel / "koszyki.json")
    koszyki = wynik["koszyki"]
    tematyczne = [nr for k in koszyki[:n] for nr in k["zdania"]]
    raport.sprawdz("K9 tematyczne", f"{n} koszyków / {len(tematyczne)} zdań",
                   len(set(tematyczne)) == len(tematyczne)
                   and all(_porownaj(k, wzorzec, "koncowe") for k in koszyki))
    print("Liczby zdań wg koszyków:", ", ".join(str(len(k["zdania"])) for k in koszyki))
    print("Zdania bez koszyka:", len(wynik["bez_koszyka"]))


def _roznice(dane, zdania):
    aktualne = zrodlo.zdania(dane) if (dane / "baza-nowa").exists() else []
    baza = Counter(z["klucz"] for z in aktualne)
    wzorzec = Counter(z["klucz"] for z in zdania)
    for etykieta, klucze in (("Tylko w bazie", baza - wzorzec), ("Tylko we wzorcu", wzorzec - baza)):
        print(f"{etykieta}: {sum(klucze.values())} zdań")
        for klucz, liczba in sorted(klucze.items()):
            print(f"  {klucz} × {liczba}")


def _wczytaj(tymczasowe, dane):
    cel = dane / "koszyki"
    nazwy = ("zdania.json", "katalog.json", "koszyki.json", "stan.json")
    with bieg.blokada(cel):
        if (cel / "wyniki").exists():
            raise NiezgodnyWzorzec("W katalogu docelowym są wyniki wcześniejszego biegu.")
        for nazwa in nazwy:
            bieg.zapisz(cel / nazwa, bieg.odczytaj(tymczasowe / "koszyki" / nazwa))


def odtworz(dane, wzorzec, *, do_k7=False, zapisz_do=None):
    if do_k7 and zapisz_do is not None:
        raise ValueError("Wczytanie wymaga pełnego odtworzenia do K9.")
    zdania = [
        {**z, "nr": nr, "klucz": zrodlo.klucz(z["plik"], z["tekst"])}
        for nr, z in enumerate(bieg.odczytaj(wzorzec / "zdania.json"), 1)
    ]
    katalog = bieg.odczytaj(wzorzec / "katalog-v2.json")
    with TemporaryDirectory(prefix="koszyki-odtworzenie-") as tmp:
        tymczasowe = Path(tmp)
        raport = Raport()
        bieg.zapisz(tymczasowe / "koszyki/zdania.json", zdania)
        brama = Archiwum(wzorzec, tymczasowe, katalog)
        poczatek = bieg.bieg(None, tymczasowe, brama=brama)
        raport.sprawdz("K1", len(zdania), True)  # treść wszystkich zdań zweryfikowało wejście K2
        raport.sprawdz("K2", brama.tematyczne, poczatek["stan"] == "do zatwierdzenia")
        zatwierdzony = bieg.zatwierdz(tymczasowe, data=DATA_ZATWIERDZENIA)
        raport.sprawdz("K3", len(zatwierdzony["pozycje"]),
                       [{k: p[k] for k in ("nazwa", "opis")} for p in zatwierdzony["pozycje"]] == katalog)
        bieg.bieg(None, tymczasowe, brama=brama, do_k7=do_k7)
        wejscia = {p.name for p in (wzorzec / "wejscia").glob("*.txt")
                   if not do_k7 or not p.name.startswith("krok7-")}
        raport.sprawdz("Wejścia modelu", len(brama.uzyte), set(brama.uzyte) == wejscia)
        print("Oczyszczone znaczniki ramek:", ", ".join(sorted(brama.oczyszczone)) or "brak")
        _sprawdz_wynik(tymczasowe, wzorzec, do_k7, zdania, brama.tematyczne, raport)
        _roznice(dane, zdania)
        wynik = bieg.dla_oceny(tymczasowe)
        if zapisz_do is not None:
            if zapisz_do.resolve() != dane.resolve():
                _roznice(zapisz_do, zdania)
            _wczytaj(tymczasowe, zapisz_do)
        return wynik


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dane", type=Path, required=True)
    parser.add_argument("--wzorzec", type=Path, required=True)
    parser.add_argument("--do", choices=["k7"])
    parser.add_argument("--zapisz-do", type=Path)
    args = parser.parse_args(argv)
    try:
        odtworz(args.dane, args.wzorzec, do_k7=args.do == "k7", zapisz_do=args.zapisz_do)
    except Exception as exc:
        print(f"niezgodne: {exc}", file=sys.stderr)
        return 1
    return 0
