"""Przekazuje odczyty stron z lokalnego narzędzia agenta do śladu procesu nadrzędnego."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import time_ns

from automat import slad

_ZMIENNA = "CVM_SLAD_STRON"
_NARZEDZIA = "CVM_SLAD_NARZEDZIA"


@contextmanager
def odbierz(env, *, narzedzia=False):
    if not slad.aktywny():
        yield env
        return
    try:
        schowek = TemporaryDirectory(prefix="cvm-slad-", ignore_cleanup_errors=True)
    except OSError as e:
        slad.ostrzez(e)
        yield env
        return
    rodzic = slad.biezacy_wezel()
    with schowek as katalog:
        try:
            yield {**(env or {}), _ZMIENNA: katalog, _NARZEDZIA: katalog if narzedzia else ""}
        finally:
            try:
                for p in sorted(Path(katalog).glob("*.json")):
                    zdarzenie = json.loads(p.read_bytes())
                    with slad.obserwacja(zdarzenie["nazwa"], zdarzenie["wejscie"], typ=zdarzenie["typ"]) as w:
                        slad.dane(zdarzenie["wyjscie"])
                    if w and "start" in zdarzenie:
                        w.start, w.koniec = zdarzenie["start"], zdarzenie["koniec"]
                        generacja = next((d for d in reversed(rodzic.dzieci) if d.typ == "generation"), None) if rodzic else None
                        if generacja:
                            rodzic.dzieci.remove(w)
                            generacja.dzieci.append(w)
            except Exception as e:
                slad.ostrzez(e)


def strona(dane):
    if slad.aktywny():
        slad.dane(dane)
    else:
        _zapisz(os.environ.get(_ZMIENNA), "Czytnik stron (Crawl4AI albo zwykłe pobranie)",
                "span", {"url": dane["adres"]}, dane)


def narzedzie(env, nazwa, argumenty, odpowiedz):
    _zapisz(env.get(_NARZEDZIA), nazwa or "MCP", "tool", argumenty, odpowiedz)


def _zapisz(katalog, nazwa, typ, wejscie, wyjscie, **czas):
    if katalog:
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", prefix=f"{czas.get('start', time_ns())}-",
                                    suffix=".json", dir=katalog, delete=False) as f:
                json.dump({"nazwa": nazwa, "typ": typ, "wejscie": wejscie, "wyjscie": wyjscie, **czas},
                          f, ensure_ascii=False)
        except Exception as e:
            slad.ostrzez(e)


@contextmanager
def polecenie_formularza(polecenie, argumenty):
    start = time_ns()
    wejscie = {"polecenie": polecenie, "argumenty": argumenty}

    def zapisz(wynik):
        _zapisz(os.environ.get(_ZMIENNA), f"Formularz: {polecenie}", "tool", wejscie, wynik, start=start, koniec=time_ns())

    try:
        yield zapisz
    except Exception as e:
        zapisz({"wyjątek": type(e).__name__, "treść": str(e)})
        raise
