"""Sito słów trybu pracy dla odsiewu skryptem (D-2026-12-13-08): słowa i mapa pola portalu z panelu, cytat wokół trafienia.

Ustawienia leżą w zakładce „Wzorce odsiewu”, grupa „Odsiew skryptem: tryb pracy”: `odsiew_skrypt.tryb.slowa_<tryb>`
(słowa w opisie dla trybów zdalna, hybrydowa, stacjonarna) i `odsiew_skrypt.tryb.wartosci_pola_portalu` (wpisy
„wartość pola=tryb”) oraz `odsiew_skrypt.tryb.slowa_zdalnosci` (słowa zdalności w cytacie modelu dla zasady dowodu,
`odsiew/model_dowod.py`). Każde z nich można nadpisać dla źródła w `odsiew_skrypt_portali.<źródło>.tryb.<pole>`;
pusta lista źródła używa wartości wspólnej. Wartości początkowe są w `skrypt_tryb_domyslne.toml`. Zapisana w panelu
mapa pola portalu uzupełnia wartości początkowe i ma przed nimi pierwszeństwo, więc konto z własną listą rozpoznaje
też wartości dodane później; wpis „wartość=” wyłącza wartość, a pusta lista wspólna wyłącza całe pole. Słowa mają składnię list panelu (`odsiew/wzorce.py`), porównanie bez wielkości liter.
Cytat to techniczne okno `OKNO_CYTATU` wyrazów przed i po trafieniu, jak w prototypie.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from automat.preferencje_trybu import TRYBY
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.wzorce import wzorce_osobno

OKNO_SPORU = 3  # wyrazów przed i po trafieniu w krótkim cytacie powodu (panel pokazuje początek powodu)
POCZATEK_SPORU = "portal podaje „"  # po nim wybór oferty rozpoznaje zapisany spór portalu z opisem
PO_SPORZE_MODEL = "; model: "  # dalszy ciąg powodu ze sporem: odczyt modelu
PO_SPORZE_SLOWA = "; słowa kilku trybów"  # dalszy ciąg powodu ze sporem: druga uwaga skryptu
OKNO_CYTATU = 10  # wyrazów przed i po trafieniu (techniczne okno cytatu z prototypu)
POLE_PORTALU = "wartosci_pola_portalu"
POLE_ZDALNOSCI = "slowa_zdalnosci"  # słowa zdalności dla zasady dowodu decyzji modelu (odsiew/model_dowod.py)
DOMYSLNE: dict = tomllib.loads(Path(__file__).with_name("skrypt_tryb_domyslne.toml").read_text(encoding="utf-8"))["tryb"]


def pole_slow(tryb: str) -> str:
    """Nazwa pola panelu ze słowami jednego trybu."""
    return f"slowa_{tryb}"


def pola() -> tuple[str, ...]:
    """Pola sekcji `odsiew_skrypt.tryb`: słowa każdego z trzech trybów pracy, mapa pola portalu i słowa zdalności."""
    return (*map(pole_slow, TRYBY), POLE_PORTALU, POLE_ZDALNOSCI)


def ustawienia(rekord: dict, dane: dict | None = None) -> tuple[dict, dict]:
    """(wartości pól, reguła każdego pola): wspólne `odsiew_skrypt.tryb` z nadpisaniem dla źródła oferty.

    `dane` to ustawienia konta (`odsiew.toml`); domyślnie ustawienia wczytane w bieżącym biegu odsiewu."""
    dane = ust.DANE if dane is None else dane
    wspolne = (dane.get("odsiew_skrypt") or {}).get("tryb") or {}
    zrodlo = filtry_zrodla.portal(rekord)
    wlasne = ((dane.get("odsiew_skrypt_portali") or {}).get(zrodlo) or {}).get("tryb") or {}
    wartosci, reguly = {}, {}
    for pole in pola():
        if wlasne.get(pole):
            wartosci[pole], reguly[pole] = list(wlasne[pole]), f"odsiew_skrypt_portali.{zrodlo}.tryb.{pole}"
        else:
            wartosci[pole] = list(wspolne.get(pole, DOMYSLNE[pole]))
            reguly[pole] = f"odsiew_skrypt.tryb.{pole}"
    wartosci[POLE_PORTALU] = z_poczatkowymi(wartosci[POLE_PORTALU])
    return wartosci, reguly


def mapa_pola(wpisy) -> dict[str, str]:
    """{wartość pola portalu: tryb} z wpisów „wartość=tryb”; „wartość=” daje pusty tryb (wartość wyłączona), a wpis
    bez „=” albo z nieznanym trybem jest pomijany."""
    mapa = {}
    for wpis in wpisy or ():
        wartosc, _, tryb = str(wpis).rpartition("=")
        if wartosc.strip() and tryb.strip().lower() in (*TRYBY, ""):
            mapa[wartosc.strip().lower()] = tryb.strip().lower()
    return mapa


def tryb_wartosci(wartosc: str, mapa: dict[str, str]) -> str | None:
    """Tryb jednej wartości pola: najpierw dokładny wpis, potem pierwszy z gwiazdką na końcu; None bez wpisu w mapie."""
    w = wartosc.strip().lower()
    if w in mapa:
        return mapa[w]
    return next((t for k, t in mapa.items() if k.endswith("*") and w.startswith(k[:-1])), None)


def z_poczatkowymi(wpisy) -> list[str]:
    """Wpisy konta i po nich wartości początkowe, których konto nie opisało; pusta lista zostaje pusta."""
    wlasne = mapa_pola(wpisy)
    return [*wpisy, *(d for d in DOMYSLNE[POLE_PORTALU]
                      if tryb_wartosci(d.rpartition("=")[0], wlasne) is None)] if wpisy else []


def wartosci_pola(pole: str) -> list[str]:
    """Pojedyncze wartości pola trybu: portale rozdzielają je przecinkiem, a LinkedIn nowym wierszem."""
    return [x.strip() for x in re.split(r"[,\n]", pole or "") if x.strip()]


def tryby_portalu(pole: str, mapa: dict[str, str]) -> set[str]:
    """Tryby z pola trybu portalu (jedna albo kilka wartości); pusty zbiór, gdy żadnej wartości nie ma w mapie."""
    return {t for x in wartosci_pola(pole) if (t := tryb_wartosci(x, mapa))}


def cytat(tekst: str, m: re.Match) -> tuple[str, str, str]:
    """(przed, trafione wyrazy, po): po `OKNO_CYTATU` wyrazów z każdej strony trafienia."""
    wyrazy = list(re.finditer(r"\S+", tekst))
    w = [i for i, x in enumerate(wyrazy) if x.start() < m.end() and x.end() > m.start()]
    od, do = w[0], w[-1]
    return (" ".join(x.group() for x in wyrazy[max(0, od - OKNO_CYTATU):od]),
            " ".join(x.group() for x in wyrazy[od:do + 1]),
            " ".join(x.group() for x in wyrazy[do + 1:do + 1 + OKNO_CYTATU]))


def sito(opis: str, wartosci: dict) -> dict[str, list[dict]]:
    """{tryb: [{wzorzec, przed, trafione, po}]} dla trybów, których słowa są w opisie (kolejność trafień w opisie)."""
    wynik = {}
    for tryb in TRYBY:
        trafienia = sorted(((slowo, m) for wz, slowo in wzorce_osobno(wartosci[pole_slow(tryb)])
                            for m in wz.finditer(opis or "")), key=lambda x: x[1].start())
        if trafienia:
            wynik[tryb] = [dict(zip(("wzorzec", "przed", "trafione", "po"), (slowo, *cytat(opis, m))))
                           for slowo, m in trafienia]
    return wynik


def cytaty(slowa: dict[str, list[dict]]) -> str:
    """Cytaty trafień w jednym napisie: „[tryb] …przed trafione po…” rozdzielone „ | ”."""
    return " | ".join(f"[{t}] …{c['przed']} {c['trafione']} {c['po']}…" for t in TRYBY for c in slowa.get(t, []))


def spor(pole: str, slowa: dict[str, list[dict]], cytat_modelu: str = "") -> str:
    """Zdanie z oboma cytatami: wartość z portalu i słowa w opisie (pierwsze trafienie każdego trybu z `slowa`)."""
    krotkie = [" ".join([*c["przed"].split()[-OKNO_SPORU:], c["trafione"], *c["po"].split()[:OKNO_SPORU]])
               for t in TRYBY for c in slowa.get(t, [])[:1]]
    cytat_modelu = " ".join(cytat_modelu.split())
    w_opisie = " i ".join(f"„{c}”" for c in krotkie)
    portal = f"{POCZATEK_SPORU}{', '.join(wartosci_pola(pole))}”"
    if w_opisie:
        return f"{portal}, a w opisie stoi {w_opisie}"
    return f"{portal}, a model cytuje „{cytat_modelu}”" if cytat_modelu else portal


def zdanie_sporu(powod: str) -> str:
    """Spór z zapisanego powodu oceny zdaniami dla właściciela: oba cytaty i odczyt modelu; pusty tekst bez sporu."""
    if not powod.startswith(POCZATEK_SPORU):
        return ""
    cytaty_sporu, _, model = powod.partition(PO_SPORZE_MODEL)
    zdanie = cytaty_sporu.partition(PO_SPORZE_SLOWA)[0]
    return f"{zdanie[0].upper()}{zdanie[1:]}." + (f" Odczyt modelu: {model.partition(' → ')[0]}." if model else "")
