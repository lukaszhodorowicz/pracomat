"""Kontekst śledzenia etapu oraz obserwacje ofert, niezależne od dostawcy eksportu."""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date, time
from functools import wraps
from inspect import signature
import logging
from pathlib import Path
from time import time_ns
import tomllib

_BIEG = ContextVar("slad_bieg", default=None)
_RODZICE = ContextVar("slad_rodzice", default=())


def migawka(dane):
    """Utrwala dane w chwili obserwacji, bez przechodzenia po połączeniach i usługach."""
    if isinstance(dane, dict):
        return {str(k): migawka(v) for k, v in dane.items()}
    if isinstance(dane, (list, tuple, set, frozenset)):
        return [migawka(v) for v in dane]
    if is_dataclass(dane) and not isinstance(dane, type):
        return {p.name: migawka(getattr(dane, p.name)) for p in fields(dane)}
    if dane is None or isinstance(dane, (str, bool, int, float)):
        return dane
    if isinstance(dane, (date, time)):
        return dane.isoformat()
    if isinstance(dane, Path):
        return str(dane)
    if hasattr(dane, "pattern"):
        return dane.pattern
    if hasattr(dane, "group"):
        return dane.group()
    return type(dane).__name__


@dataclass
class Wezel:
    nazwa: str
    wejscie: object
    typ: str = "span"
    wyjscie: object = None
    dzieci: list = field(default_factory=list)
    start: int = field(default_factory=time_ns)
    koniec: int = 0
    blad: bool = False
    poziom: str = ""  # poziom Langfuse bez wyjątku, np. "WARNING" (ustawia `ostrzezenie`)
    model: str | None = None
    tokeny: dict = field(default_factory=dict)
    koszt_usd: float = 0.0


def ostrzez(e):
    logging.getLogger(__name__).warning("Langfuse: błąd śledzenia (%s)", type(e).__name__)


@contextmanager
def bieg(etap, *, plik=None, ustawienia=None, eksportuj=None):
    """Kolekcjonuje obserwacje w granicach jednego biegu i eksportuje je również przy wyjątku."""
    if eksportuj is None:
        try:
            if ustawienia is None and plik and Path(plik).is_file():
                with Path(plik).open("rb") as f:
                    ustawienia = tomllib.load(f).get("langfuse")
            if ustawienia and all(ustawienia.get(k) for k in ("adres", "klucz_publiczny", "klucz_tajny")):
                from automat.slad_langfuse import Eksporter

                eksportuj = Eksporter(ustawienia)
        except Exception as e:
            ostrzez(e)
    slady = {}
    ident = _BIEG.set(slady if eksportuj else None)
    rodzice = _RODZICE.set(())
    try:
        yield
    finally:
        _RODZICE.reset(rodzice)
        _BIEG.reset(ident)
        if eksportuj:
            for (tab, wiersz), (firma, wezly) in slady.items():
                if wezly:
                    sesja = f"{tab}/{wiersz}"
                    try:
                        eksportuj(sesja, f"{sesja} {firma} — {etap}", etap, wezly)
                    except Exception as e:
                        ostrzez(e)
            try:
                if hasattr(eksportuj, "flush"):
                    eksportuj.flush()
            except Exception as e:
                ostrzez(e)


def wlaczony():
    return _BIEG.get() is not None


def aktywny():
    return bool(_RODZICE.get())


def przypisz_wiersz(tab, klucz, wiersz):
    slady = _BIEG.get()
    if slady is not None and (tab, klucz) in slady and klucz != wiersz:
        firma, wezly = slady.pop((tab, klucz))
        slady.setdefault((tab, wiersz), (firma, []))[1].extend(wezly)


@contextmanager
def oferty(cele):
    """Podłącza wspólną obserwację paczki do śladów wszystkich ocenianych ofert."""
    slady = _BIEG.get()
    if slady is None:
        yield
        return
    rodzice = [slady.setdefault((tab, wiersz), (firma, []))[1] for tab, wiersz, firma in cele]
    token = _RODZICE.set(rodzice)
    try:
        yield
    finally:
        _RODZICE.reset(token)


def oferta(tab, wiersz, firma=""):
    return oferty([(tab, wiersz, firma)]) if wlaczony() else nullcontext()


_AKTUALNY = ContextVar("slad_wezel", default=None)


@contextmanager
def obserwacja(nazwa, wejscie=None, *, typ="span"):
    rodzice = _RODZICE.get()
    if not rodzice:
        yield None
        return
    try:
        wezel = Wezel(nazwa, migawka(wejscie), typ)
    except Exception as e:
        ostrzez(e)
        yield None
        return
    for lista in rodzice:
        lista.append(wezel)
    token = _RODZICE.set((wezel.dzieci,))
    aktualny = _AKTUALNY.set(wezel)
    try:
        yield wezel
    except BaseException as e:
        wezel.wyjscie = {**(wezel.wyjscie if isinstance(wezel.wyjscie, dict) else {}),
                         "wyjątek": type(e).__name__, "treść": str(e)}
        wezel.blad = True
        raise
    finally:
        wezel.koniec = time_ns()
        _AKTUALNY.reset(aktualny)
        _RODZICE.reset(token)


def dane(wyjscie, *, wejscie=None):
    """Uzupełnia bieżącą obserwację o dane niedostępne w argumentach i wyniku funkcji."""
    w = _AKTUALNY.get()
    if w:
        try:
            w.wyjscie = migawka(wyjscie)
            if wejscie is not None:
                w.wejscie = migawka(wejscie)
        except Exception as e:
            ostrzez(e)


def ostrzezenie():
    """Oznacza bieżącą obserwację poziomem ostrzeżenia (krok skończył się zapisem zastępczym, bez wyjątku)."""
    w = _AKTUALNY.get()
    if w:
        w.poziom = "WARNING"


def zestawienie(lista):
    """Przechowuje tabelę budowaną z utrwalonych wierszy w ramach jednej obserwacji."""
    w = _AKTUALNY.get()
    if w:
        w.wyjscie = lista


def wejscie_modelu(wejscie):
    w = _AKTUALNY.get()
    if w and w.typ == "generation":
        try:
            w.wejscie = migawka(wejscie)
        except Exception as e:
            ostrzez(e)


def model(nazwa, zuzycie=None):
    w = _AKTUALNY.get()
    if w and w.typ == "generation":
        if nazwa:
            w.model = nazwa
        for klucz, liczba in (zuzycie.items() if isinstance(zuzycie, dict) else ()):
            if isinstance(liczba, int):
                w.tokeny[klucz] = w.tokeny.get(klucz, 0) + liczba


def koszt_modelu(usd):
    """Przypisuje znany koszt do bieżącej obserwacji w śladzie oferty."""
    w = _AKTUALNY.get()
    if w:
        w.koszt_usd += usd


def wezel(nazwa, *, typ="span", pomin=()):
    """Dekorator dla decyzji i odczytów. Przy wyłączonym śladzie wywołuje funkcję bez serializacji."""
    def dekoruj(f):
        sygnatura = signature(f)

        @wraps(f)
        def opakowana(*args, **kwargs):
            if not aktywny():
                return f(*args, **kwargs)
            argumenty = sygnatura.bind(*args, **kwargs)
            argumenty.apply_defaults()
            wejscie = {k: v for k, v in argumenty.arguments.items() if k not in ("self", *pomin)}
            with obserwacja(nazwa, wejscie, typ=typ) as w:
                wynik = f(*args, **kwargs)
                if w and w.wyjscie is None:
                    try:
                        w.wyjscie = migawka(wynik)
                        if wynik is None:
                            po = migawka(wejscie)
                            zmiany = {k: {"przed": v, "po": po[k]} for k, v in w.wejscie.items() if po[k] != v}
                            w.wyjscie = {"zmiany": zmiany}
                    except Exception as e:
                        ostrzez(e)
                return wynik

        opakowana.__slad__ = nazwa
        return opakowana

    return dekoruj


def wejscie(wejscie):
    """Uzupełnia wejście o dane odczytane wewnątrz obserwowanej funkcji."""
    w = _AKTUALNY.get()
    if w:
        try:
            w.wejscie = migawka(wejscie)
        except Exception as e:
            ostrzez(e)


def biezacy_wezel():
    return _AKTUALNY.get()
