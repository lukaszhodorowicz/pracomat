"""Odsiew skryptem, krok 5: wymagana biegłość w języku spoza listy akceptowanych (D-2026-12-13-08).

Reguła prototypu ofert: zwrot z panelu przed nazwą języka w tytule („with German”, „z j. niemieckim”)
albo przyrostek po niej („German-speaking”) daje „odpada”. W opisie słowo poziomu blisko nazwy języka
(w obrębie jednego zdania) daje „odpada”, chyba że w otoczeniu stoi zwrot o nieobowiązkowym języku
albo miejsce leży w sekcji „mile widziane” (ostatni nagłówek przed nim to nagłówek mile widzianych).
Słowa pochodzą z panelu (`odsiew_skrypt.jezyk.*`, z nadpisaniem dla źródła), lista języków akceptowanych
i włącznik kroku z grupy „Odsiew skryptem: język” (`triaz.jezyk.dopuszczone`, `triaz.jezyk.blokuj_wymagany_poza_lista`).
"""

import re
import tomllib
from functools import lru_cache
from pathlib import Path

from automat import slad
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.skrypt_ocena import ODPADA, PRZECHODZI, do_sladu, ocena

KROK = 5
JEZYK = "język"
_DANE_DOMYSLNE = tomllib.loads(Path(__file__).with_name("skrypt_jezyk_domyslne.toml").read_text(encoding="utf-8"))
DOMYSLNE = _DANE_DOMYSLNE["jezyk"]
POLITYKA_DOMYSLNA = _DANE_DOMYSLNE["polityka"]
SKLADNIA = _DANE_DOMYSLNE["skladnia"]


def ustawienia(rekord):
    """Wartości i ścieżki pól użyte w decyzji, z nadpisaniem dla źródła oferty."""
    wspolne = (ust.DANE.get("odsiew_skrypt") or {}).get("jezyk") or {}
    zrodlo = filtry_zrodla.portal(rekord)
    wlasne = ((ust.DANE.get("odsiew_skrypt_portali") or {}).get(zrodlo) or {}).get("jezyk") or {}
    wartosci, reguly = {}, {}
    for pole, domyslna in DOMYSLNE.items():
        nadpisanie = wlasne.get(pole)
        if nadpisanie is not None and (isinstance(domyslna, int) or nadpisanie):
            wartosci[pole], reguly[pole] = nadpisanie, f"odsiew_skrypt_portali.{zrodlo}.jezyk.{pole}"
        else:
            wartosci[pole], reguly[pole] = wspolne.get(pole, domyslna), f"odsiew_skrypt.jezyk.{pole}"
    return wartosci, reguly


def polityka():
    """Języki akceptowane i włącznik kroku z grupy „Odsiew skryptem: język” w panelu."""
    jezyk = (ust.DANE.get("triaz") or {}).get("jezyk") or {}
    dopuszczone = jezyk.get("dopuszczone", POLITYKA_DOMYSLNA["dopuszczone"])
    blokuj = jezyk.get("blokuj_wymagany_poza_lista", POLITYKA_DOMYSLNA["blokuj_wymagany_poza_lista"])
    return list(dopuszczone or ()), bool(blokuj)


def katalog(wpisy):
    """Pary (nazwa języka, formy) z wpisów „nazwa: forma, forma”; wpis bez dwukropka jest swoją jedyną formą."""
    wynik = []
    for wpis in wpisy or ():
        nazwa, _, formy = str(wpis).partition(":")
        nazwa = nazwa.strip()
        formy = [f.strip() for f in formy.split(",") if f.strip()] if formy.strip() else [nazwa]
        if nazwa:
            wynik.append((nazwa, tuple(formy)))
    return wynik


def _fragment(wpis, odstep=" "):
    """Literał z listy panelu. Gwiazdka dopuszcza końcówkę słowa."""
    return r"\w*".join(odstep.join(re.escape(s) for s in czesc.split(" ")) for czesc in wpis.split("*"))


def _poziom(wpis):
    """Kod poziomu ma granice słowa, także w wariancie z plusem."""
    kod = wpis.removesuffix("+")
    if len(kod) == 2 and kod[0].isalpha() and kod[1].isdigit():
        return rf"\b{re.escape(kod)}\b{re.escape(wpis[len(kod):])}"
    return _fragment(wpis)


def _alternatywy(fragmenty):
    return "(?:" + "|".join(fragmenty) + ")" if fragmenty else r"(?!)"


@lru_cache(maxsize=512)
def _wzorce(formy, poziomy, zwroty, przed_jezykiem, po_jezyku):
    """Wzorce tytułu i opisu dla jednego języka oraz aktualnych odległości."""
    jez = _alternatywy([_fragment(f) for f in formy])
    znak = SKLADNIA["znak_przyrostka"]
    tytul = []
    for zwrot in zwroty:
        if zwrot.startswith(znak):
            tytul.append(rf"{jez}[- ]{_fragment(zwrot[len(znak):])}")
        elif zwrot:
            fraza = _fragment(zwrot, r"\s+")
            if len(zwrot) == 1:
                tytul.append(rf"(?<!\w){fraza}\s+{jez}")
            else:
                tytul.append(rf"{fraza}\s+(?:\w+\s+)?{jez}")

    poziom = _alternatywy([_poziom(p) for p in poziomy if p])
    zdanie = f"[^{re.escape(SKLADNIA['koniec_zdania'])}]"
    opis = (rf"{poziom}{zdanie}{{0,{przed_jezykiem}}}?\b{jez}"
            rf"|\b{jez}\b{zdanie}{{0,{po_jezyku}}}?{poziom}")
    return re.compile(_alternatywy(tytul), re.I), re.compile(opis, re.I)


@lru_cache(maxsize=512)
def _wzorzec_fraz(wpisy):
    return re.compile(_alternatywy([_fragment(w) for w in wpisy if w]), re.I)


def _otoczenie(tekst, poczatek, koniec, okno):
    """Zapis z otoczeniem w jednej linii, jak cytat prototypu."""
    a, b = max(0, poczatek - okno), min(len(tekst), koniec + okno)
    return ("…" if a else "") + " ".join(tekst[a:b].split()) + ("…" if b < len(tekst) else "")


def _w_sekcji_mile(opis, poz, wartosci):
    """Czy ostatni nagłówek przed miejscem (w oknie znaków) to nagłówek mile widzianych, nie wymogów."""
    przed = opis[max(0, poz - wartosci["znakow_naglowka"]):poz]
    mile_rx = _wzorzec_fraz(tuple(wartosci["naglowki_mile"]))
    wymogi_rx = _wzorzec_fraz(tuple(wartosci["naglowki_wymogi"]))
    mile = [m.start() for m in mile_rx.finditer(przed)]
    wymogi = [m.start() for m in wymogi_rx.finditer(przed)]
    return bool(mile) and (not wymogi or mile[-1] > wymogi[-1])


def _ocen(rekord, dopuszczone, wartosci):
    akceptowane = {j.strip().casefold() for j in dopuszczone}
    tytul, opis = rekord.get("tytul") or "", rekord.get("opis") or ""
    nieobowiazkowe = _wzorzec_fraz(tuple(wartosci["nieobowiazkowe"]))
    for nazwa, formy in katalog(wartosci["katalog"]):
        if nazwa.casefold() in akceptowane:
            continue
        w_tytule, w_opisie = _wzorce(
            formy, tuple(wartosci["poziomy"]), tuple(wartosci["zwroty_w_tytule"]),
            wartosci["znakow_poziom_przed"], wartosci["znakow_poziom_po"],
        )
        if w_tytule.search(tytul):
            return ODPADA, f"tytuł wymaga języka: {nazwa}", tytul
        for m in w_opisie.finditer(opis):
            cytat = _otoczenie(opis, m.start(), m.end(), wartosci["znakow_otoczenia"])
            if not nieobowiazkowe.search(cytat) and not _w_sekcji_mile(opis, m.start(), wartosci):
                return ODPADA, f"opis wymaga języka: {nazwa}", cytat
    return PRZECHODZI, "brak wymogu języka spoza ustawień (" + ", ".join(dopuszczone) + ")", ""


@slad.wezel("Odsiew skryptem: język")
def jezyk(rekord):
    """Zwraca ocenę wymaganego języka w formacie wspólnym dla kroków odsiewu."""
    dopuszczone, blokuj = polityka()
    if not blokuj:
        return do_sladu(ocena(JEZYK, PRZECHODZI, "kryterium wyłączone: blokada języka spoza listy wyłączona w panelu",
                              krok=KROK), "triaz.jezyk.blokuj_wymagany_poza_lista")
    wartosci, reguly = ustawienia(rekord)
    decyzja, powod, cytat = _ocen(rekord, dopuszczone, wartosci)
    return do_sladu(ocena(JEZYK, decyzja, powod, cytat, krok=KROK),
                    ", ".join(("triaz.jezyk.dopuszczone", *reguly.values())))
