"""Odsiew skryptem, krok 4: wymagane miejsce pobytu kandydata według ustawień panelu.

Kolejność z prototypu (D-2026-12-13-08): pole portalu, pierwszy wymóg w opisie,
lokalizacja oferty. Kraj w Profilu włącza kryterium i rozszerza listę dopuszczeń.
"""

import re
import tomllib
from functools import lru_cache
from pathlib import Path

from automat import slad
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena
from odsiew.wzorce import wzorce_osobno, wzorzec_slow

KROK = 4
KRAJ = "kraj zamieszkania"
_DANE_DOMYSLNE = tomllib.loads(Path(__file__).with_name("skrypt_kraj_domyslne.toml").read_text(encoding="utf-8"))
DOMYSLNE = _DANE_DOMYSLNE["kraj"]
SKLADNIA = _DANE_DOMYSLNE["skladnia"]


def ustawienia(rekord):
    """Wartości i ścieżki pól użyte w decyzji, z nadpisaniem dla źródła oferty."""
    wspolne = (ust.DANE.get("odsiew_skrypt") or {}).get("kraj") or {}
    zrodlo = filtry_zrodla.portal(rekord)
    wlasne = ((ust.DANE.get("odsiew_skrypt_portali") or {}).get(zrodlo) or {}).get("kraj") or {}
    wartosci, reguly = {}, {}
    for pole, domyslna in DOMYSLNE.items():
        if wlasne.get(pole):
            wartosci[pole], reguly[pole] = wlasne[pole], f"odsiew_skrypt_portali.{zrodlo}.kraj.{pole}"
        else:
            wartosci[pole], reguly[pole] = wspolne.get(pole, domyslna), f"odsiew_skrypt.kraj.{pole}"
    return wartosci, reguly


@lru_cache(maxsize=256)
def _wymog_pobytu(zwroty, skroty):
    """Wzorce panelu z technicznym odczytem nazwy miejsca (wielkie litery jak w prototypie)."""
    czesci = []
    # Widoczny znak ␠ przechodzi przez kompilator fraz jako literał.
    wzorce = "|".join(wz.pattern.replace("␠", re.escape(" ")) for wz, _ in wzorce_osobno(zwroty))
    if wzorce:
        rodzajnik = re.escape(SKLADNIA["rodzajnik"])
        nazwa = r"[A-Z][\w.]*(?:\s+[A-Z][\w.]*)*"
        czesci.append(rf"(?:{wzorce})\s+(?:{rodzajnik}\s+)?(?P<miejsce>{nazwa})")
    if skroty:
        skroty_rx = "|".join(map(re.escape, skroty))
        przyrostek = re.escape(SKLADNIA["przyrostek_skrotu"])
        czesci.append(rf"\b(?P<skrot>{skroty_rx})[- ]{przyrostek}\b")
    return re.compile("|".join(czesci)) if czesci else None


def _ocen(rekord, profil, wartosci):
    dopuszczone = wzorzec_slow([profil, *wartosci["regiony_dopuszczone"]])
    miejscowosci = [m.casefold() for m in wartosci["miejscowosci"] if m]

    def dopuszcza(tekst):
        return (dopuszczone.search(tekst)
                or any(m in tekst.casefold() for m in miejscowosci))

    pole = rekord.get("wymagana_lokalizacja_kandydata") or ""
    if pole:
        if dopuszcza(pole):
            return PRZECHODZI, "pole portalu dopuszcza kraj albo region z ustawień", pole[:300]
        return ODPADA, "pole portalu nie zawiera kraju ani regionu z ustawień", pole[:300]

    opis = rekord.get("opis") or ""
    wymog = _wymog_pobytu(tuple(wartosci["zwroty_pobytu"]), tuple(wartosci["skroty_tylko"]))
    if wymog and (m := wymog.search(opis)):
        miejsce = m.group(m.lastgroup)
        decyzja = PRZECHODZI if dopuszcza(miejsce) else ODPADA
        return decyzja, f"opis wymaga pobytu w: {miejsce}", m.group()

    lokalizacja = rekord.get("lokalizacja") or ""
    if dopuszcza(lokalizacja):
        return PRZECHODZI, "lokalizacja oferty dopuszcza kraj albo region z ustawień", lokalizacja

    czesci = [c.strip() for c in lokalizacja.split(",") if c.strip()]
    wymagajace = wzorzec_slow(wartosci["kraje_z_jawnym_dopuszczeniem"])
    if wymagajace and czesci and all(wymagajace.search(c) for c in czesci):
        return ODPADA, "oferta tylko z krajów wymagających jawnego dopuszczenia", lokalizacja
    return NIE_WIEM, "lokalizacja bez kraju i regionu z ustawień, opis nie mówi o pobycie kandydata", lokalizacja


@slad.wezel("Odsiew skryptem: kraj zamieszkania")
def kraj(rekord):
    """Zwraca ocenę kraju zamieszkania w formacie wspólnym dla kroków odsiewu."""
    profil = (ust.KANDYDAT.get("kraj") or "").strip()
    if not profil:
        return do_sladu(ocena(KRAJ, PRZECHODZI, "kryterium wyłączone: brak kraju w Profilu", krok=KROK), "kraj")
    wartosci, reguly = ustawienia(rekord)
    decyzja, powod, cytat = _ocen(rekord, profil, wartosci)
    return do_sladu(ocena(KRAJ, decyzja, powod, cytat, krok=KROK),
                    ", ".join(("kraj", *reguly.values())), kraj_profilu=profil)
