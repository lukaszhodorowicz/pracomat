"""Plan usunięcia kopii na podstawie zweryfikowanej pełnej treści wpisu."""

import re
from decimal import Decimal

from automat import baza_czytaj as bc, baza_zapis as bz
from automat import fakty_cechy as fc
from automat.rozstrzygniecia_nazwy import bez_liczb_nazw
from automat.rozstrzygniecia_baza_cytaty import _rozdziel_znacznik_i_tresc as rozdziel

_TYSIACE_K = re.compile(r"\b(\d+(?:[.,]\d+)?)k\b")
# Łączniki i pauzy bywają używane jako minus, także ze spacją przed liczbą.
_MINUS_PRZED_LICZBA = re.compile(r"(?<!\w)[–—-]\s*(?=\d)")
_ODSTEP_LUB_INTERPUNKCJA = re.compile(r"""[\s.,;:!?"'„”«»()\[\]…–—-]+""")
_TOKEN_TRESCI = re.compile(r"[^\W_]+|\S")
_LICZBA = re.compile(r"\d+(?:[.,]\d+)?")
_SLOWO_TRESCI = re.compile(r"[^\W\d_]{4,}")


def _polacz_cyfry(tekst):
    while fc._RX_TYS.search(tekst):
        tekst = fc._RX_TYS.sub(r"\1\2", tekst)
    return tekst


def _zapis_liczb(tekst):
    tekst = _TYSIACE_K.sub(r"\1 tys.", _polacz_cyfry(tekst))
    return fc._RX_MNOZNIK.sub(
        lambda m: format((Decimal(m[1].replace(",", ".")) * 1000).normalize(), "f"),
        tekst,
    )


def _tokeny_tresci(tekst):
    # Zachowaj wszystkie pozostałe znaki i granice słów.
    tekst = _MINUS_PRZED_LICZBA.sub("−", tekst)
    return tuple(_TOKEN_TRESCI.findall(_ODSTEP_LUB_INTERPUNKCJA.sub(" ", tekst)))


def pelna_tresc(tekst):
    return _tokeny_tresci(_polacz_cyfry(tekst.casefold()))


def kopia(wpis: dict, odrzucony: dict) -> bool:
    if (wpis.get("znacznik") or "") != (odrzucony.get("znacznik") or ""):
        return False
    a, b = (w.get("tresc") or "" for w in (wpis, odrzucony))
    return caly_tekst(a, b)


def caly_tekst(a, b) -> bool:
    """Reguła (A): cały tekst po normalizacji zapisu jest równy, bez dzielenia na części."""
    pelna = pelna_tresc(a or "")
    return bool(pelna and pelna == pelna_tresc(b or ""))


def _cechy(tekst):
    # Liczba z nazwy produktu („Office 365”) nie jest liczbą faktu, a słowa nazwy nie liczą się do pokrycia.
    tekst, nazwy, niepewne = bez_liczb_nazw(tekst)
    tekst = tekst.casefold()
    zapis = _zapis_liczb(tekst)
    liczby = {Decimal(m[0].replace(",", ".")) for m in _LICZBA.finditer(zapis)}
    return liczby, set(_SLOWO_TRESCI.findall(tekst)) - nazwy, niepewne


def _podobny(cechy_wpisu, cechy_faktu):
    """Reguła (B): wspólna liczba albo pokrycie słów faktu bez liczby (bez słów nazw produktów)."""
    liczby_wpisu, slowa_wpisu, niepewne_wpisu = cechy_wpisu
    liczby_faktu, slowa_faktu, niepewne_faktu = cechy_faktu
    if liczby_faktu:
        return bool(liczby_wpisu & liczby_faktu)
    # Słowo, które po obu stronach stoi na początku nazwy, uznajemy za jej część.
    slowa_faktu = slowa_faktu - (niepewne_wpisu & niepewne_faktu)
    return bool(slowa_faktu) and 5 * len(slowa_wpisu & slowa_faktu) >= 3 * len(slowa_faktu)


def warunek_podobienstwa(odrzucone, zachowane):
    teksty = [w.get("tresc") or "" for w in (*odrzucone, *zachowane)]
    cechy = [_cechy(t) for t in teksty if t and not fc.czy_brak_wpisu(t)]

    def pasuje(w):
        cechy_wpisu = _cechy(w["tresc"])
        return any(_podobny(cechy_wpisu, c) for c in cechy)

    return pasuje


def usun(dane, odrzucone, zachowane, *, meta, podobne, do_sprawdzenia=()):
    """Usuwa pełne kopie w bazie faktów i grupuje ich wpisy w dzienniku."""
    podobny = warunek_podobienstwa(odrzucone, zachowane)

    def klasyfikuj(w):
        if any(kopia(w, z) for z in zachowane):
            return False
        odrzucony = any(kopia(w, u) for u in odrzucone)
        if odrzucony:
            return True
        if odrzucony or any(kopia(w, u) for u in do_sprawdzenia) or podobny(w):
            podobne.append({k: w[k] for k in ("plik", "nr", "tresc", "znacznik", "skrot") if k in w})
        return False

    nowe = [w for w in bc.wpisy(dane) if klasyfikuj(w)]
    komunikaty = []
    for w in reversed(nowe):
        bz.usun(dane, w["skrot"], miejsce=(w["plik"], w["nr"]), zloz=False, **meta)
        komunikaty.append(f"baza: usunięto kopię ({w['plik']})")
    if nowe:
        bz.zloz_cv(dane)
    return komunikaty
