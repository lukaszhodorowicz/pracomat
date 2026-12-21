"""Prowadzi wznawialny bieg koszyków kompetencji i udostępnia jego wynik ocenie wymogów."""

from __future__ import annotations

import argparse
import fcntl
import json
import sys
from contextlib import contextmanager, nullcontext
from hashlib import sha1
from pathlib import Path
from time import monotonic

from automat import baza_koszyki_katalog as katalog
from automat import baza_koszyki_pochodne as pochodne
from automat import baza_koszyki_porzadek as porzadek
from automat import baza_koszyki_przypisanie as przypisanie
from automat import baza_koszyki_zdania as zrodlo
from automat import baza_model, konfiguracja
from automat import stan as dziennik
from automat.baza_akcje import dane_kandydata
from automat.baza_rozmowa_akcje import brama_etapu
from automat.baza_koszyki_proby import BramaProb, Proby
from automat.baza_zapis import dzis


class BiegJuzTrwa(RuntimeError):
    """Katalog koszyków jest zajęty przez inny bieg lub zapis."""


TRANSAKCJA_SYNCHRONIZACJI = ".synchronizacja.json"


@contextmanager
def blokada(cel):
    cel.mkdir(parents=True, exist_ok=True)
    with (cel / ".bieg.lock").open("a") as plik:
        try:
            fcntl.flock(plik, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BiegJuzTrwa("Trwa już zapis lub bieg koszyków.") from exc
        yield


def odczytaj(plik):
    return json.loads(plik.read_text(encoding="utf-8"))


def zapisz(plik, dane):
    zrodlo.zapisz_atomowo(plik, json.dumps(dane, ensure_ascii=False, indent=2) + "\n")


def stan(dane):
    plik = Path(dane) / "koszyki" / "stan.json"
    try:
        return odczytaj(plik)
    except FileNotFoundError:
        return {"stan": "nierozpoczęty"}


def zatwierdz(dane, *, data=None, _pod_blokada=False):
    """Zatwierdza istniejący katalog i dopisuje koszyki stałe w jednym zapisie, tylko raz."""
    data = data or dzis()
    if not katalog.zatwierdzony({"zatwierdzony": data}):
        raise ValueError(f"Nieprawidłowa data zatwierdzenia: {data!r}")
    cel = Path(dane) / "koszyki"
    with nullcontext() if _pod_blokada else blokada(cel):
        plik = cel / "katalog.json"
        wynik = odczytaj(plik)
        if not katalog.zatwierdzony(wynik):
            pozycje = wynik["pozycje"]
            if all(k["rodzaj"] == "tematyczny" for k in pozycje):
                pozycje = katalog.dopisz_stale(pozycje)
            wynik.update(pozycje=pozycje, zatwierdzony=data)
            zapisz(plik, wynik)
        return wynik


def bez_koszyka(zdania, koszyki):
    """Zwraca numery zdań nieobecnych w żadnym koszyku, w kolejności listy zdań."""
    uzyte = {nr for k in koszyki for nr in k["zdania"]}
    return [z["nr"] for z in zdania if z["nr"] not in uzyte]


def odcisk(koszyki):
    """SHA-1 przydziałów zdań i ich podziału na sekcje."""
    zawartosc = [
        [k["nr"], k["zdania"], k.get("sekcje", []), k.get("z_koszykow", {})]
        for k in sorted(koszyki["koszyki"], key=lambda k: k["nr"])
    ]
    tekst = json.dumps([zawartosc, koszyki.get("bez_koszyka", [])],
                       ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha1(tekst.encode("utf-8")).hexdigest()


def transakcja_synchronizacji(cel):
    """Zwraca spójną migawkę oczekującą na podmianę plików wynikowych."""
    try:
        return odczytaj(cel / TRANSAKCJA_SYNCHRONIZACJI)
    except FileNotFoundError:
        return None


def migawka(cel):
    """Czyta oba wyniki również w trakcie publikowania nowej migawki."""
    while True:
        zapis = transakcja_synchronizacji(cel)
        if zapis is not None:
            return zapis["zdania"], zapis["koszyki"]
        wynik = odczytaj(cel / "koszyki.json")
        zdania = odczytaj(cel / "zdania.json")
        if transakcja_synchronizacji(cel) is None and wynik == odczytaj(cel / "koszyki.json"):
            return zdania, wynik


def dla_oceny(dane, *, z_wersja=False):
    """Zwraca katalog i rekordy do oceny, opcjonalnie ze skrótem tej samej migawki."""
    cel = Path(dane) / "koszyki"
    zapisane, wynik = migawka(cel)
    zdania = {z["nr"]: z["tekst"].replace("**", "") for z in zapisane}
    koszyki = wynik["koszyki"]
    linie = "\n".join(f"{k['nr']}. {k['nazwa']}: {k['opis']}" for k in koszyki)
    pliki = []
    for k in koszyki:
        sekcje = {nr: f"[{s['naglowek']}] " for s in k.get("sekcje", []) for nr in s["zdania"]}
        pliki.append({"koszyk": k["nazwa"], "zdania": {
            str(nr): sekcje.get(nr, "") + zdania[nr] for nr in k["zdania"]
        }})
    return (linie, pliki, wynik["skrot_zdan"]) if z_wersja else (linie, pliki)


class Postep:
    """Liczy zapisane odpowiedzi i mierzy czas od pierwszego pod-kroku."""

    def __init__(self, cel):
        self.cel = cel
        self.proby, self.razem, self.krok = None, 1, "K1"
        self.poczatek = self.poczatek_kroku = dziennik.teraz()
        self.start = self.start_kroku = monotonic()

    def __call__(self, krok):
        self.zapisz("w toku", krok=krok)

    def wykonane(self):
        wykonane = sum(1 for _ in (self.cel / "wyniki").glob("k[24579]*.json"))
        if (self.cel / "katalog.json").exists() and not (self.cel / "wyniki/k2.json").exists():
            wykonane += 1
        return wykonane

    def zapisz(self, status, *, krok=None, blad=None):
        teraz = dziennik.teraz()
        zegar = monotonic()
        if krok and krok.split(",")[0] != self.krok.split(",")[0]:
            self.poczatek_kroku, self.start_kroku = teraz, zegar
        self.krok = krok or self.krok
        wynik = {
            "stan": status, "krok": self.krok, "postep": f"{self.wykonane()} z {self.razem}",
            "poczatek": self.poczatek, "poczatek_kroku": self.poczatek_kroku, "aktualizacja": teraz,
            "czas_s": zegar - self.start, "czas_kroku_s": zegar - self.start_kroku,
        }
        if status != "w toku":
            wynik["koniec"] = teraz
        if blad is not None:
            wynik["blad"] = str(blad) or type(blad).__name__
        zapisz(self.cel / "stan.json", wynik)
        return wynik


def _liczba_wywolan(lista, do_k7):
    n = sum(k["rodzaj"] == "tematyczny" for k in lista["pozycje"])
    return 2 * n + 3 if do_k7 else 3 * n + 4


def _bieg(kon, dane, postep, opcje, do_k7):
    cel = postep.cel
    plik_katalogu = cel / "katalog.json"
    lista = odczytaj(plik_katalogu) if plik_katalogu.exists() else None
    postep.razem = _liczba_wywolan(lista, do_k7) if lista is not None else 1
    postep("K1")
    plik_zdan = cel / "zdania.json"
    if not plik_zdan.exists():
        zapisz(plik_zdan, zrodlo.zdania(dane))
    zdania = odczytaj(plik_zdan)
    postep("K2")
    if lista is None:
        lista = katalog.zbuduj(kon, zdania, **opcje)
        postep.razem = _liczba_wywolan(lista, do_k7)
    if not katalog.zatwierdzony(lista):
        return postep.zapisz("do zatwierdzenia", krok="K3")

    tematyczne = [k for k in lista["pozycje"] if k["rodzaj"] == "tematyczny"]
    postep("K4")
    przydzial = przypisanie.przypisz(kon, zdania, lista, **opcje)
    zapisz(cel / "wyniki" / "przypisanie.json", przydzial)
    koszyki = [{**k, "zdania": sorted(przydzial["koszyki"][k["nr"]])} for k in tematyczne]
    koszyki += pochodne.zbuduj(kon, zdania, lista, przydzial["koszyki"], do_k7=do_k7, **opcje)
    zapisz(cel / "wyniki" / "przed-porzadkowaniem.json", koszyki)
    if not do_k7:
        postep("K9")
        koszyki = porzadek.uporzadkuj(kon, zdania, koszyki, puste=True, **opcje)["koszyki"]
    wynik = {
        "koszyki": koszyki, "bez_koszyka": bez_koszyka(zdania, koszyki),
        "maks_nr": max((z["nr"] for z in zdania), default=0), "zbudowano": dziennik.teraz(),
    }
    wynik["skrot_zdan"] = odcisk(wynik)
    zapisz(cel / "koszyki.json", wynik)
    return postep.zapisz("gotowe", krok="K7" if do_k7 else "K9")


@contextmanager
def _dziennik(kon, dane, podany):
    if podany is not None:
        yield podany
    else:
        db = dziennik.Stan(kon["sciezki"]["stan_db"] if kon is not None else dane / "stan.db")
        try:
            yield db
        finally:
            db.zamknij()


def bieg(kon, dane, *, brama=None, stan_db=None, modele=None, do_k7=False, _pod_blokada=False):
    """Wykonuje lub wznawia K1–K9. Wariant do K7 służy odtworzeniu prototypu."""
    dane = Path(dane).expanduser()
    cel = dane / "koszyki"
    with nullcontext() if _pod_blokada else blokada(cel):
        poprzedni = stan(dane)
        if poprzedni["stan"] == "gotowe":
            return poprzedni
        postep = Postep(cel)
        try:
            bramy = {}

            def fabryka(kon, etap):
                if etap not in bramy:
                    wybrana, model, wysilek = (
                        baza_model.brama_z_pliku(modele, etap, kon=kon)
                        if modele or kon is None else brama_etapu(kon, etap)
                    )
                    bramy[etap] = BramaProb(wybrana, proby), model, wysilek
                return bramy[etap]

            kontekst = _dziennik(kon, dane, stan_db) if brama is None else nullcontext(stan_db)
            with kontekst as db:
                proby = postep.proby = Proby(postep, db, zapisz)
                opcje = {"brama": BramaProb(brama, proby) if brama is not None else None,
                         "stan": proby, "dane": dane, "postep": postep, "fabryka": fabryka}
                return _bieg(kon, dane, postep, opcje, do_k7)
        except (Exception, KeyboardInterrupt, SystemExit) as exc:
            postep.zapisz("błąd", blad=exc)
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("polecenie", choices=("bieg", "zatwierdz", "stan", "na-sucho"))
    parser.add_argument("--config")
    parser.add_argument("--dane", type=Path)
    parser.add_argument("--modele")
    args = parser.parse_args(argv)
    if not (args.config or args.dane):
        parser.error("podaj --config albo --dane")
    try:
        kon = konfiguracja.wczytaj(args.config) if args.config else None
        dane = args.dane.expanduser() if args.dane else dane_kandydata(kon)
        if args.polecenie == "na-sucho":
            from automat.baza_koszyki_podglad import pokaz

            pokaz(dane)
            return 0
        if args.polecenie == "bieg":
            wynik = bieg(kon, dane, modele=args.modele)
        elif args.polecenie == "zatwierdz":
            wynik = zatwierdz(dane)
        else:
            wynik = stan(dane)
    except Exception as exc:
        print(f"błąd: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(wynik, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
