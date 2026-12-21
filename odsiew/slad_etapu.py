"""Powiązanie decyzji i zapisów odsiewu z wierszami ofert."""
from contextlib import contextmanager
from functools import wraps

from automat import slad
from automat.magazyn_wspolne import KOLUMNY_ODSIEWU_SKRYPT, POLA_WSZYSTKIE, POLE_STATUSU
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.bramki import firmy_z_listy
from odsiew.wzorce import czysc


def klucz(tab, r):
    return tab, r["id"], r.get("Company") or r.get("company") or ""


def sledz(tab, r):
    return slad.oferta(*klucz(tab, r))


def dupel(tab, r, wyslane, decyzja):
    with sledz(tab, r):
        return decyzja(r, wyslane)


@slad.wezel("Odsiew: czarna lista pracodawców")
def czarna_lista(r, domyslne):
    lista = filtry_zrodla.wzorce(r).get("firmy_blokowane")
    firmy = domyslne if lista is None else firmy_z_listy(lista)
    trafienie = next(((nazwa, powod) for rx, nazwa, powod in firmy
                      if rx.search(str(r.get("Company") or ""))), None)
    if slad.aktywny():
        slad.dane({"reguła": "firmy_blokowane", "trafienie": trafienie})
    return trafienie


@slad.wezel("Odsiew: próg długości opisu")
def _opis_powyzej_progu(r):
    dlugosc = len(czysc(r.get("Job Description")))
    prog = filtry_zrodla.prog(r, "prog_opisu_znakow", ust.PROG_OPISU)
    wynik = dlugosc > prog
    if slad.aktywny():
        slad.dane({"reguła": "prog_opisu_znakow", "próg": prog, "długość": dlugosc, "powyżej": wynik})
    return wynik


def prog_opisu(tab, pula):
    dlugie, krotkie = [], []
    for r in pula:
        with sledz(tab, r):
            (dlugie if _opis_powyzej_progu(r) else krotkie).append(r)
    return dlugie, krotkie


def _odczyt(magazyn, tab, items):
    wiersze = {}
    if magazyn is None:
        return wiersze
    for wpis in items:
        id_ = wpis["id"]
        try:
            r = magazyn.wiersz(tab, id_)
            wiersze[id_] = {kolumna: r[k] for k, kolumna in POLA_WSZYSTKIE.items() if k in r}
            wiersze[id_].update({k: r[k] for k in KOLUMNY_ODSIEWU_SKRYPT if k in r})
            if "status" in r:
                wiersze[id_][POLE_STATUSU] = r["status"]
        except Exception as e:
            slad.ostrzez(e)
    return wiersze


def zapis_odsiewu(f):
    @wraps(f)
    def opakowana(table, items, etap="pula"):
        if not slad.wlaczony():
            return f(table, items, etap)
        from odsiew import wiersze

        przed = _odczyt(wiersze.MAG, table, items)
        awaria = None
        try:
            return f(table, items, etap)
        except Exception as e:
            awaria = str(e)
            raise
        finally:
            po = {} if wiersze.NA_SUCHO else _odczyt(wiersze.MAG, table, items)
            for wpis in items:
                id_ = wpis["id"]
                stary = przed.get(id_, {})
                nowy = po.get(id_, {})
                with slad.oferta(table, id_, stary.get("Company", "")), slad.obserwacja(
                    "Odsiew: zapis do bazy ofert", {"etap": etap, "wpis": wpis}
                ) as wezel:
                    if wezel:
                        wezel.blad = awaria is not None
                    slad.dane({"na sucho": wiersze.NA_SUCHO, "błąd": awaria, "zmiany": {
                        k: {"przed": stary.get(k), "po": nowy.get(k)}
                        for k in wpis if k != "id" and k in nowy and stary.get(k) != nowy[k]
                    }})
    return opakowana


@contextmanager
def przebieg_tabeli(tab, pula, wpisy):
    """Zapisuje wynik zwykłego przebiegu osobno dla każdego rozpatrzonego wiersza."""
    if not slad.wlaczony():
        yield
        return

    from time import time_ns

    start = time_ns()
    poczatek = len(wpisy)
    blad = None
    try:
        yield
    except BaseException as e:
        blad = type(e).__name__
        raise
    finally:
        wyniki = {w["id"]: w for w in wpisy[poczatek:]}
        for r in pula:
            with sledz(tab, r), slad.obserwacja("Odsiew: przebieg tabeli", {"tabela": tab, "oferta": r}) as w:
                if w:
                    w.start = start
                    w.blad = blad is not None
                    slad.dane({"wpis": wyniki.get(r["id"]), "błąd przebiegu": blad})
