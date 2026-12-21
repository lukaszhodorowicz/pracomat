"""Tabela śladu reguł trybu pracy z frazami pochodzącymi z aktywnych ustawień."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from automat import slad
from odsiew.wzorce import fraza_dopasowania

_TRAFIONE = ContextVar("slad_frazy_zdania", default=None)


def tabela(f):
    """Łączy tabelę i wynik rozpoznania w jednej obserwacji."""
    @wraps(f)
    def opakowana(zdania, nadpisane, **opcje):
        if not slad.aktywny():
            return f(zdania, nadpisane, **opcje)
        with slad.obserwacja("Tryb pracy: tabela zdań", {"zdania": zdania, **opcje}) as w:
            wynik = f(zdania, nadpisane, **opcje)
            if w:
                slad.dane({"zdania": w.wyjscie or [], "wynik": wynik})
            return wynik
    return opakowana


@contextmanager
def zdanie(zestawienie):
    token = _TRAFIONE.set([] if zestawienie is not None else None)
    try:
        yield
    finally:
        _TRAFIONE.reset(token)


def trafienie(klucz, slowa, m):
    """Zapisuje frazę dopasowaną przez regułę, z zachowaniem jej kontekstu i położenia."""
    kolekcja = _TRAFIONE.get()
    if kolekcja is not None and m:
        try:
            fraza = fraza_dopasowania(klucz, slowa, m)
            wpis = {"lista": klucz, "fraza": fraza, "cytat": m.group()}
            if fraza is not None and wpis not in kolekcja:
                kolekcja.append(wpis)
        except Exception as e:
            slad.ostrzez(e)
    return m


def wiersz(zestawienie, tekst, za, przeciw):
    if zestawienie is not None:
        zestawienie.append({"zdanie": tekst, "ZA": slad.migawka(za), "PRZECIW": slad.migawka(przeciw),
                            "trafione frazy": _TRAFIONE.get()})
        slad.zestawienie(zestawienie)
