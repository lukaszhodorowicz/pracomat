"""Uruchamia i wznawia biegi koszyków poza wątkiem żądania panelu."""

from contextlib import ExitStack
from datetime import datetime
from hashlib import sha256
import json
import logging
import shutil
from threading import Thread

from automat import baza_czytaj
from automat import baza_koszyki as bieg
from automat import baza_koszyki_katalog as katalog
from automat import baza_koszyki_nowe as nowe
from automat import baza_koszyki_zdania as zrodlo
from automat.baza_akcje import dane_kandydata

LOG = logging.getLogger(__name__)


def _wiek(wynik, teraz):
    try:
        return max(0, (datetime.fromisoformat(teraz) -
                       datetime.fromisoformat(wynik["poczatek"])).total_seconds())
    except (KeyError, TypeError, ValueError):
        return 0


def _przerwany(wynik, teraz, wiek):
    return {**wynik, "stan": "zatrzymane", "blad": "przerwane: bieg koszyków nie został zakończony",
            "koniec": teraz, "aktualizacja": teraz, "czas_s": wiek}


def _odczytaj(dane, *, pod_blokada=False):
    wynik = bieg.stan(dane)
    if wynik["stan"] != "w toku":
        return wynik
    teraz = bieg.dziennik.teraz()
    wiek = _wiek(wynik, teraz)
    if pod_blokada:
        wynik = _przerwany(wynik, teraz, wiek)
        bieg.zapisz(dane / "koszyki/stan.json", wynik)
        return wynik
    try:
        with bieg.blokada(dane / "koszyki"):
            # Po uzyskaniu blokady poprzedni proces mógł już zapisać końcowy stan.
            return _odczytaj(dane, pod_blokada=True)
    except bieg.BiegJuzTrwa:
        return wynik


def stan(kon):
    """Odczytuje stan z dysku i rozpoznaje przerwany bieg przez blokadę plikową."""
    return _odczytaj(dane_kandydata(kon))


def _wykonaj(kon, dane, zadanie, blokada):
    with blokada:
        try:
            wynik = zadanie(kon, dane, _pod_blokada=True)
        except Exception as exc:
            if bieg.stan(dane)["stan"] not in ("błąd", "zatrzymane"):
                LOG.exception("Bieg koszyków zatrzymał się przed zapisaniem wyniku")
                bieg.Postep(dane / "koszyki").zapisz("błąd", blad=exc)
            return
    if wynik["stan"] == "gotowe":
        # Ponowny odczyt po zwolnieniu blokady domyka także zapisy z czasu synchronizacji.
        po_zmianie_bazy(kon)


def _oznacz_start(dane, zadanie):
    cel = dane / "koszyki"
    if zadanie is nowe.synchronizuj:
        ile = len(nowe.roznice(dane)["nowe"])
        nowe.Postep(cel, ile).zapisz("w toku", krok=nowe.KROK)
        return
    plik_kat = cel / "katalog.json"
    lista = bieg.odczytaj(plik_kat) if plik_kat.exists() else None
    postep = bieg.Postep(cel)
    if lista is not None and katalog.zatwierdzony(lista):
        postep.razem = bieg._liczba_wywolan(lista, False)
        postep.zapisz("w toku", krok="K4")
    else:
        postep.zapisz("w toku", krok="K2")


def _wyczysc_po_k1(cel):
    for nazwa in ("katalog.json", "koszyki.json", "przeniesienia.json",
                  bieg.TRANSAKCJA_SYNCHRONIZACJI, "stan.json"):
        (cel / nazwa).unlink(missing_ok=True)
    shutil.rmtree(cel / "wyniki", ignore_errors=True)


def _start(kon, wybierz):
    dane = dane_kandydata(kon)
    cel = dane / "koszyki"
    with ExitStack() as stos:
        try:
            stos.enter_context(bieg.blokada(cel))
        except bieg.BiegJuzTrwa:
            return False
        wynik = _odczytaj(dane, pod_blokada=True)
        zadanie = wybierz(dane, wynik)
        if zadanie is None:
            return False
        _oznacz_start(dane, zadanie)
        blokada = stos.pop_all()
        try:
            Thread(target=_wykonaj, args=(kon, dane, zadanie, blokada),
                   name="koszyki", daemon=True).start()
        except BaseException:
            blokada.close()
            raise
        return True


def po_imporcie(kon):
    """Startuje K1–K2 po pierwszym imporcie zawierającym fakty kwalifikujące się do K1."""
    def wybierz(dane, wynik):
        if wynik["stan"] == "nierozpoczęty" and zrodlo.zdania(dane):
            return bieg.bieg
        return None

    try:
        if (dane_kandydata(kon) / "koszyki/koszyki.json").exists():
            return False
        return _start(kon, wybierz)
    except (OSError, ValueError, RuntimeError, baza_czytaj.BladBazy):
        LOG.exception("Nie udało się uruchomić koszyków po imporcie CV")
        return False


def wersja_katalogu(lista):
    """Odcisk treści katalogu odczytanego do przeglądu."""
    tresc = json.dumps(lista, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return sha256(tresc).hexdigest()


def _katalog_do_przegladu(dane, wynik, wersja):
    if wynik["stan"] != "do zatwierdzenia":
        return False
    if wersja is None:  # Bez formularza, przy wywołaniu bezpośrednim.
        return True
    try:
        lista = bieg.odczytaj(dane / "koszyki/katalog.json")
    except (OSError, ValueError):
        return False
    return wersja == wersja_katalogu(lista)


def zatwierdz(kon, *, wersja=None):
    """Zapisuje zatwierdzenie katalogu i uruchamia K4–K9."""
    def wybierz(dane, wynik):
        if _katalog_do_przegladu(dane, wynik, wersja):
            bieg.zatwierdz(dane, _pod_blokada=True)
            return bieg.bieg
        return None

    return _start(kon, wybierz)


def uloz_katalog_od_nowa(kon, *, wersja=None):
    """Kasuje katalog oraz wyniki kroków po K2 i uruchamia K2 od nowa."""
    def wybierz(dane, wynik):
        if _katalog_do_przegladu(dane, wynik, wersja):
            _wyczysc_po_k1(dane / "koszyki")
            return bieg.bieg
        return None

    return _start(kon, wybierz)


def _synchronizacja(dane, wynik):
    if wynik["stan"] == "gotowe" and any(nowe.roznice(dane).values()):
        return nowe.synchronizuj
    return None


def po_zmianie_bazy(kon):
    """Porównuje fakty bez modelu i zleca dopisanie różnic w tle."""
    try:
        if stan(kon)["stan"] == "gotowe":
            return _start(kon, _synchronizacja)
    except (OSError, ValueError, RuntimeError, baza_czytaj.BladBazy):
        LOG.exception("Nie udało się sprawdzić zmian bazy na potrzeby koszyków")
    return False


def uruchom_reczne(kon):
    """Rozpoczyna układanie koszyków lub wznawia bieg po zatrzymaniu."""
    def wybierz(dane, wynik):
        cel = dane / "koszyki"
        if wynik["stan"] == "do zatwierdzenia":
            lista = bieg.odczytaj(cel / "katalog.json")
            return bieg.bieg if katalog.zatwierdzony(lista) else None
        if (cel / "koszyki.json").exists():
            if wynik["stan"] in ("błąd", "zatrzymane"):
                return (nowe.synchronizuj if wynik.get("krok", "").startswith(nowe.KROK)
                        else bieg.bieg)
            return None
        if wynik["stan"] != "nierozpoczęty" or zrodlo.zdania(dane):
            return bieg.bieg
        return None

    return _start(kon, wybierz)
