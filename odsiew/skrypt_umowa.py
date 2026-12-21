"""Odsiew skryptem, krok 6: formy umowy rozpoznane w polu portalu i opisie oferty."""

import re
import tomllib
from functools import lru_cache
from pathlib import Path

from automat import kryteria, slad
from automat.ustawienia_klucze_profil import FORMY_UMOWY
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena

KROK = 6
UMOWA = "forma umowy"
PROFIL = "preferencje.forma_umowy"
DOMYSLNE = tomllib.loads(Path(__file__).with_name("skrypt_umowa_domyslne.toml").read_text(encoding="utf-8"))["umowa"]
# Składnia edytowalnych fraz. Pozostałe znaki są literałami.
_TOKEN = re.compile(r"(\\b|\*|~|␠|…[0-9]{1,3}| +)")
_TOKENY = {r"\b": r"\b", "*": r"\w*", "~": r"\s*", "␠": " "}
_KODY = {forma.lower(): forma for forma, _ in FORMY_UMOWY}
OKNO_CYTATU = 50
LIMIT_CYTATU = 900


def ustawienia(rekord):
    """Listy wspólne i ich nadpisania dla źródła, ze ścieżkami do zapisu w śladzie."""
    wspolne = (ust.DANE.get("odsiew_skrypt") or {}).get("umowa") or {}
    zrodlo = filtry_zrodla.portal(rekord)
    wlasne = ((ust.DANE.get("odsiew_skrypt_portali") or {}).get(zrodlo) or {}).get("umowa") or {}
    wartosci, reguly = {}, {}
    for pole, domyslna in DOMYSLNE.items():
        if wlasne.get(pole):
            wartosci[pole], reguly[pole] = wlasne[pole], f"odsiew_skrypt_portali.{zrodlo}.umowa.{pole}"
        else:
            wartosci[pole], reguly[pole] = wspolne.get(pole, domyslna), f"odsiew_skrypt.umowa.{pole}"
    wartosci["wartosci_pola"] = z_poczatkowymi(wartosci["wartosci_pola"])
    return wartosci, reguly


def _fragment(czesc):
    if czesc.isspace():
        return r"\s+"
    if czesc.startswith("…") and czesc[1:].isascii() and czesc[1:].isdecimal():
        return rf"[^.\n]{{0,{int(czesc[1:])}}}"
    return _TOKENY.get(czesc, re.escape(czesc))


@lru_cache(maxsize=256)
def _wzorzec(frazy):
    wzorce = ["".join(map(_fragment, _TOKEN.split(fraza.strip()))) for fraza in frazy if fraza.strip()]
    return re.compile("|".join(wzorce), re.I) if wzorce else None


def _klucz(wartosc):
    """Wartość pola porównywana bez wielkości liter i z jednolitymi odstępami („any/full_time” = „any / full_time”)."""
    return " ".join(re.sub(r"\s*/\s*", " / ", str(wartosc)).split()).lower()


def _mapa_pola(wpisy):
    """(wartość pola -> formy, wartości wyłączone wpisem „wartość=”); późniejszy wpis nie cofa wyłączenia."""
    mapa = {}
    wylaczone = set()
    for wpis in wpisy or ():
        wartosc, sep, kod = str(wpis).rpartition("=")
        klucz = _klucz(wartosc)
        if not sep or not klucz:
            continue
        if not kod.strip():
            wylaczone.add(klucz)
            mapa.pop(klucz, None)
        elif (forma := _KODY.get(kod.strip().lower())) and klucz not in wylaczone:
            mapa.setdefault(klucz, set()).add(forma)
    return mapa, wylaczone


def _czesci_pola(pole, mapa, wylaczone):
    """Fragmenty pola portalu z ich formami: najpierw pełny wpis z panelu (mapowanie albo wyłączenie całej wartości),
    dopiero potem części rozcięte ukośnikiem („b2b / permanent”)."""
    for czesc in re.split(r"[,\n]", pole):
        czesc = czesc.strip()
        klucz = _klucz(czesc)
        if not klucz or klucz in wylaczone:
            continue
        if klucz in mapa:
            yield czesc, mapa[klucz]
            continue
        for kawalek in (k.strip() for k in czesc.split("/")):
            if (k := _klucz(kawalek)) in mapa and k not in wylaczone:
                yield kawalek, mapa[k]


def z_poczatkowymi(wpisy):
    """Wpisy konta i po nich wartości początkowe, których konto nie opisało; pusta lista zostaje pusta."""
    if not wpisy:
        return []
    opisane = {_klucz(str(w).rpartition("=")[0]) for w in wpisy if "=" in str(w)}
    return [*wpisy, *(d for d in DOMYSLNE["wartosci_pola"] if _klucz(d.rpartition("=")[0]) not in opisane)]


def formy(rekord):
    """Zwraca zbiór rozpoznanych form i listę cytatów, niezależnie od preferencji Profilu."""
    wartosci, _ = ustawienia(rekord)
    return _formy(rekord, wartosci)


def _formy(rekord, wartosci):
    znalezione, cytaty = set(), []
    mapa, wylaczone = _mapa_pola(wartosci["wartosci_pola"])
    for czesc, dopasowane in _czesci_pola(str(rekord.get("rodzaj_umowy") or ""), mapa, wylaczone):
        znalezione.update(dopasowane)
        cytaty.append(f"pole portalu: {czesc}")

    opis = rekord.get("opis") or ""
    zwroty = (
        ("UoP", wartosci["zwroty_uop"]),
        ("UZ", wartosci["zwroty_uz"]),
        ("B2B", wartosci["zwroty_b2b"]),
    )
    for forma, frazy in zwroty:
        wzorzec = _wzorzec(tuple(frazy))
        if wzorzec and (m := wzorzec.search(opis)):
            znalezione.add(forma)
            okolica = opis[max(0, m.start() - OKNO_CYTATU):m.end() + OKNO_CYTATU]
            cytaty.append(" ".join(okolica.split()))
    return znalezione, cytaty


@slad.wezel("Odsiew skryptem: forma umowy")
def umowa(rekord):
    """Ocena formy umowy; odrzucenie zamienia na „do weryfikacji” przebieg (`odsiew/skrypt_przebieg.py`) według panelu."""
    profil = kryteria.aktywne(ust.KANDYDAT).get("forma_umowy")
    if not profil:
        return do_sladu(ocena(UMOWA, PRZECHODZI, "kryterium wyłączone: lista form umowy pusta", krok=KROK), PROFIL)

    wartosci, reguly = ustawienia(rekord)
    znalezione, cytaty = _formy(rekord, wartosci)
    regula = ", ".join((PROFIL, *reguly.values()))
    if not znalezione:
        return do_sladu(ocena(UMOWA, NIE_WIEM, "pole portalu i opis nie podają formy umowy",
                              str(rekord.get("rodzaj_umowy") or ""), krok=KROK), regula)

    akceptowane = profil["wartosc"]
    powod = f"forma umowy: {', '.join(sorted(znalezione))}; w Profilu: {', '.join(akceptowane)}"
    cytat = " | ".join(cytaty)[:LIMIT_CYTATU]
    decyzja = PRZECHODZI if znalezione.intersection(akceptowane) else ODPADA
    return do_sladu(ocena(UMOWA, decyzja, powod, cytat, krok=KROK), regula)
