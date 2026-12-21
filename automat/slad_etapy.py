"""Migawki zmian i granice śladów etapów po odsiewie."""
from contextlib import contextmanager, nullcontext
from functools import wraps
from hashlib import sha256
import json
from os import walk
from pathlib import Path

from automat import slad, teczka


def bieg(kon, etap):
    if slad.wlaczony():
        return nullcontext()
    ustawienia = getattr(kon, "dane", {}).get("langfuse")
    plik = Path(kon.katalog) / "automat.toml" if not ustawienia and getattr(kon, "katalog", None) else None
    return slad.bieg(etap, plik=plik, ustawienia=ustawienia)


@contextmanager
def sesja_oferty(kon, etap, tab, wiersz, firma=""):
    with bieg(kon, etap), (nullcontext() if slad.aktywny() else slad.oferta(tab, wiersz, firma)):
        yield


def _pliki(kat):
    pliki = {}
    if kat is not None:
        for folder, _, nazwy in walk(kat):
            for nazwa in nazwy:
                p = Path(folder) / nazwa
                if p.is_symlink() or not p.is_file():
                    continue
                try:
                    dane = p.read_bytes()
                except OSError as e:
                    slad.ostrzez(e)
                    continue
                try:
                    tresc = dane.decode("utf-8")
                    if "\0" in tresc:
                        raise ValueError("plik binarny")
                except ValueError:
                    tresc = {"sha256": sha256(dane).hexdigest(), "bajty": len(dane)}
                if p.suffix == ".json" and isinstance(tresc, str):
                    try:
                        tresc = json.loads(tresc)
                    except ValueError:
                        pass
                pliki[str(p.relative_to(kat))] = tresc
    return pliki


def _zmiany(przed, po):
    return {p: {"przed": przed.get(p), "po": po.get(p)}
            for p in sorted(przed.keys() | po.keys())
            if (p in przed) != (p in po) or przed.get(p) != po.get(p)}


def _migawka(odczyt):
    try:
        return slad.migawka(odczyt())
    except Exception as e:
        slad.ostrzez(e)
        return {}


@contextmanager
def _zmiana(nazwa, wejscie, odczyt):
    przed = _migawka(odczyt)
    w = None
    try:
        with slad.obserwacja(nazwa, {**wejscie, **przed}) as w:
            yield w
    finally:
        if w:
            po = _migawka(odczyt)
            wynik = w.wyjscie if isinstance(w.wyjscie, dict) else {"wynik": w.wyjscie}
            w.wyjscie = {**wynik, **{p: _zmiany(v, po.get(p, {})) for p, v in przed.items()}}


def krok(wykonaj):
    @wraps(wykonaj)
    def sledzony(self, k, bieg, nazwa, funkcja):
        if not slad.aktywny():
            return wykonaj(self, k, bieg, nazwa, funkcja)
        with _zmiana(f"Potok: {nazwa}", {"oferta": k.oferta, "bieg": bieg},
                     lambda: {"dane_biegu": k.dane, "pliki": _pliki(k.kat)}):
            return wykonaj(self, k, bieg, nazwa, funkcja)
    return sledzony


def kontekst(nazwa):
    """Funkcje modyfikujące kontekst kroku, także gdy kończą się wyjątkiem."""
    def dekoruj(f):
        @wraps(f)
        def sledzona(k, *args, **kwargs):
            if not slad.aktywny():
                return f(k, *args, **kwargs)
            with _zmiana(nazwa, {"oferta": k.oferta, "argumenty": args, "opcje": kwargs},
                         lambda: {"dane_biegu": k.dane, "pliki": _pliki(k.kat)}):
                wynik = f(k, *args, **kwargs)
                slad.dane({"wynik": wynik})
                return wynik
        return sledzona
    return dekoruj


def potok(f):
    @wraps(f)
    def sledzony(self, tab, wiersz):
        with sesja_oferty(self.kon, "Potok", tab, wiersz):
            if not slad.aktywny():
                return f(self, tab, wiersz)
            with slad.obserwacja("Potok oferty", _migawka(lambda: self.stan.aplikacja(tab, wiersz))):
                wynik = f(self, tab, wiersz)
                slad.dane({"wynik": wynik, "oferta": _migawka(lambda: self.stan.aplikacja(tab, wiersz))})
                return wynik
    return sledzony


def _sledz_klik(kon, stan, pola, trasa, wykonaj, *, domyslna=""):
    try:
        tab, wiersz = int(pola.get("tab", "")), int(pola.get("wiersz", ""))
    except (ValueError, TypeError):
        return wykonaj()
    with sesja_oferty(kon, "Panel", tab, wiersz):
        if not slad.aktywny():
            return wykonaj()

        def odczyt():
            kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
            return {"stan": stan.aplikacja(tab, wiersz) or {}, "pliki": _pliki(kat)}

        wejscie = {"pola": {k: v for k, v in pola.items() if k != "znacznik"}, "trasa": trasa}
        with _zmiana(f"Panel: {pola.get('akcja') or domyslna}", wejscie, odczyt):
            wynik = wykonaj()
            slad.dane({"kod": wynik[0], "komunikat": wynik[1], "przekierowanie": wynik[2:]})
            return wynik


def klik(f):
    @wraps(f)
    def sledzony(kon, magazyn, stan, pola, dzis=None, **kwargs):
        return _sledz_klik(kon, stan, pola, "/klik", lambda: f(kon, magazyn, stan, pola, dzis, **kwargs))
    return sledzony


def klik_pytania(f):
    @wraps(f)
    def sledzony(kon, stan, pola, *args, **kwargs):
        return _sledz_klik(kon, stan, pola, "/baza/pytania", lambda: f(kon, stan, pola, *args, **kwargs))
    return sledzony


def klik_wyslane(f):
    @wraps(f)
    def sledzony(kon, stan, pola, *args, **kwargs):
        return _sledz_klik(
            kon, stan, pola, "/wyslane/stan", lambda: f(kon, stan, pola, *args, **kwargs), domyslna="stan_odpowiedzi"
        )
    return sledzony


def wysylka(f):
    @wraps(f)
    def sledzona(self):
        z = self.z
        with sesja_oferty(self.kon, "Wysyłka", z["tab"], z["wiersz"], z.get("firma", "")):
            with slad.obserwacja("Przebieg wysyłki", z):
                wynik = f(self)
                slad.dane(wynik)
                return wynik
    return sledzona


def stop(powod):
    with slad.obserwacja("Potok: zatrzymanie", {"powód": powod}):
        slad.dane({"powód": powod})


def decyzja(wynik, powod, **szczegoly):
    slad.dane({"wynik": wynik, "powód": powod, **szczegoly})
    return wynik


def kolejka(f):
    @wraps(f)
    def sledzona(oferty, wyslane, katalogi, kon, *args, **kwargs):
        with bieg(kon, "Wybór"):
            return f(oferty, wyslane, katalogi, kon, *args, **kwargs)
    sledzona.bez_sladu = f
    return sledzona


def przejscie(f):
    @wraps(f)
    def sledzone(self, tab, wiersz, do, powod, oferta=None):
        with sesja_oferty(self.kon, "Potok", tab, wiersz):
            with slad.obserwacja("Potok: przejście stanu",
                                 {"stan": do, "powód": powod, "oferta": oferta}):
                wynik = f(self, tab, wiersz, do, powod, oferta)
                if slad.aktywny():
                    slad.dane(_migawka(lambda: self.stan.aplikacja(tab, wiersz)) or {})
                return wynik
    return sledzone



def blokada_trybu(f):
    @wraps(f)
    def sledzona(kon, magazyn, stan, wyniki, oferta, kto, **kwargs):
        with sesja_oferty(kon, "Wybór", oferta["tab"], oferta["id"], oferta.get("firma", "")):
            with slad.obserwacja("Wybór: dopuszczenie do pisania", {"oferta": oferta, "kto": kto,
                                                                 "opcje": kwargs}):
                wynik = f(kon, magazyn, stan, wyniki, oferta, kto, **kwargs)
                slad.dane({"powód": wynik or "Tryb pracy nie wstrzymał wyboru", "wynik": wynik})
                return wynik
    return sledzona


def przerwany(kon, tab, wiersz, powod):
    with sesja_oferty(kon, "Potok", tab, wiersz):
        stop(powod)
