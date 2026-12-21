"""Pokazuje pełne zapytania biegu na sucho, z przykładowymi odpowiedziami bez modelu."""

import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from automat import baza_koszyki as bieg
from automat import baza_koszyki_zdania as zrodlo
from automat import obca_tresc


def rozpakuj(tresc):
    """Zdejmuje ramkę bez zmiany białych znaków w treści."""
    naglowek, separator, dane = tresc.partition("\n---\n")
    znacznik = re.fullmatch(r'<<<OBCA_TRESC zrodlo="[^"\n]*" id="([^"\n]+)">>>\n.*', naglowek)
    if not separator or not znacznik:
        raise ValueError("Brak nagłówka ramki obcej treści")
    stopka = f'\n{obca_tresc.KONIEC} id="{znacznik[1]}">>>'
    if not dane.endswith(stopka):
        raise ValueError("Brak końca ramki obcej treści")
    return dane[:-len(stopka)]


def _nazwa(system):
    wartosc = system.split('Zwróć tylko JSON: {"koszyk": ', 1)[1]
    return json.JSONDecoder().raw_decode(wartosc)[0]


class Podglad:
    BladModelu = RuntimeError

    def __init__(self, dane):
        self.dane = dane

    def zapytaj(self, etap, system, tresc, *args, **kwargs):
        krok = bieg.stan(self.dane)["krok"]
        print(f"\n=== {krok} ===\n{system}\n\n{tresc}")
        numery = [int(n) for n in re.findall(r"^(\d+)\. ", rozpakuj(tresc), re.MULTILINE)]
        return json.dumps(self.odpowiedz(krok, system, numery), ensure_ascii=False), {}

    def odpowiedz(self, krok, system, numery):
        if krok == "K2":
            return {"katalog": [
                {"nazwa": "Przykładowe kompetencje", "opis": "Koszyk do podglądu kolejnych zapytań."}
            ]}
        if krok.startswith(("K4,", "K7,")):
            return {"koszyk": _nazwa(system), "zdania": numery[:1]}
        if krok == "K5":
            return {"zdania": [
                {"nr": n, "najlepszy_koszyk": 1, "pewnosc": 1, "dopisane": False, "powod": "Podgląd"}
                for n in numery
            ]}
        nr = int(krok.rsplit(" ", 1)[1])
        return {"decyzje": [{"nr": n, "koszyk": nr} for n in numery]}


def pokaz(dane):
    """Renderuje pełne zapytania pozostałych kroków na kopii danych biegu."""
    if bieg.stan(dane)["stan"] == "gotowe":
        print("Bieg koszyków jest zakończony (stan „gotowe”): następny bieg wykona 0 wywołań modelu.")
        return
    with TemporaryDirectory(prefix="koszyki-podglad-") as tmp:
        kopia = Path(tmp)
        cel = kopia / "koszyki"
        oryginal = Path(dane) / "koszyki"
        if oryginal.exists():
            shutil.copytree(oryginal, cel, ignore=shutil.ignore_patterns("*.lock", "*.tmp", "stan.json"))
        if not (cel / "zdania.json").exists():
            bieg.zapisz(cel / "zdania.json", zrodlo.zdania(dane))
        print("Podgląd z przykładowymi odpowiedziami. Dalsze wejścia zależą od odpowiedzi modelu.")
        brama = Podglad(kopia)
        if bieg.bieg(None, kopia, brama=brama)["stan"] == "do zatwierdzenia":
            bieg.zatwierdz(kopia)
            bieg.bieg(None, kopia, brama=brama)
