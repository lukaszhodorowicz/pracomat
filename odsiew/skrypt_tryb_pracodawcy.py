"""Tryb ze strony pracodawcy wobec pola portalu, opisu ogłoszenia i wcześniejszej oceny z dowodem (D-2026-12-16-09).

Tryb pracodawcy decyduje tą samą regułą Profilu co odsiew skryptem, gdy żadne źródło ogłoszenia mu nie przeczy.
Gdy pole portalu, słowa w opisie albo wcześniejsza ocena z dowodem (np. cytat potwierdzony przez model) wskazują
inny tryb, ocena to „nie wiem” ze sporem: oba cytaty i oba adresy pod kluczem `spor_pracodawcy`. Spór rozstrzyga
właściciel (rozstrzygnięcie z przyciskami, `automat/tryb_spor.py`); model go nie dostaje (`model_krok.otwarte`).
"""

from __future__ import annotations

from automat.preferencje_trybu import TRYBY
from odsiew import skrypt_tryb_slowa as sl
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena

ZRODLO = "strona pracodawcy"
KLUCZ_SPORU = "spor_pracodawcy"
KLUCZ_ZAPISU = "tryb_pracodawcy"  # {tryb, zrodlo, cytat, adres} w `odsiew_skryptem` i w rekordzie oferty
KLUCZ_DOWODOW = "dowody_trybu"  # wcześniejsze oceny z dowodem, utrwalone przy pierwszym odczycie pracodawcy
LIMIT_CYTATU = 900
ODRZUT_TRYBU = "tryb pracodawcy"  # etykieta kanału, gdy oferta odpadła przez tryb ze strony pracodawcy


def _krotki_cytat_opisu(slowa: dict[str, list[dict]]) -> str:
    krotkie = [" ".join([*c["przed"].split()[-sl.OKNO_SPORU:], c["trafione"], *c["po"].split()[:sl.OKNO_SPORU]])
               for t in TRYBY for c in slowa.get(t, [])[:1]]
    return " … ".join(krotkie)


def dowody_ogloszenia(pole: str, portal: set[str], slowa: dict, w_opisie: list[str], wczesniejsze=()) -> list[dict]:
    """Źródła ogłoszenia z trybem: pole portalu, słowa w opisie i wcześniejsze oceny z dowodem ({skad, tryby, cytat})."""
    dowody = []
    if portal:
        dowody.append({"skad": "pole trybu portalu", "tryby": sorted(portal), "cytat": ", ".join(sl.wartosci_pola(pole))})
    if w_opisie:
        dowody.append({"skad": "opis ogłoszenia", "tryby": list(w_opisie), "cytat": _krotki_cytat_opisu(slowa)})
    for d in wczesniejsze or ():
        if isinstance(d, dict) and d.get("tryby"):
            dowody.append({"skad": str(d.get("skad") or "wcześniejsza ocena"), "tryby": list(d["tryby"]),
                           "cytat": " ".join(str(d.get("cytat") or "").split())})
    return dowody


def ocen(tp: dict, dowody: list[dict], *, tryby_profilu, adres_oferty: str, regula: str, slad_dane: dict, krok: int):
    """(ocena kryterium „tryb pracy”, tryb oferty albo None) z trybu pracodawcy `tp` i źródeł ogłoszenia `dowody`."""
    tp_tryb = str(tp.get("tryb") or "").strip().lower()
    tp_cyt = " ".join(str(tp.get("cytat") or "").split()) or tp_tryb
    adres = str(tp.get("adres") or "").strip()
    dane = {**slad_dane, "tryb_pracodawcy": tp_tryb, "cytat_pracodawcy": tp_cyt, "adres_pracodawcy": adres}
    sprzeczne = [d for d in dowody if tp_tryb not in d["tryby"]]
    if sprzeczne:
        portal = "; ".join(f"{d['skad']} podaje „{d['cytat'] or ', '.join(d['tryby'])}”" for d in sprzeczne)
        powod = f"{portal}, a {ZRODLO} podaje „{tp_cyt}” ({tp_tryb})"
        cyt = " | ".join([*(f"[{d['skad']}] {d['cytat']}" for d in sprzeczne), f"[{ZRODLO}] {tp_cyt}"])[:LIMIT_CYTATU]
        spor = {
            "ogloszenie": [{**d, "adres": adres_oferty} for d in sprzeczne],
            "pracodawca": {"tryb": tp_tryb, "cytat": tp_cyt, "adres": adres},
        }
        o = {**ocena("tryb pracy", NIE_WIEM, powod, cyt, krok=krok), KLUCZ_SPORU: spor}
        return do_sladu(o, regula, spor=spor, **dane), None
    skad = f"{ZRODLO}: „{tp_cyt}”"
    cyt = f"[{ZRODLO}] {tp_cyt}"[:LIMIT_CYTATU]
    if tp_tryb in tryby_profilu:
        o = ocena("tryb pracy", PRZECHODZI, f"{tp_tryb} ({skad})", cyt, krok=krok)
    else:
        o = ocena("tryb pracy", ODPADA, f"{tp_tryb} ({skad}); w Profilu: {', '.join(tryby_profilu)}", cyt, krok=krok)
    return do_sladu(o, f"{regula}, preferencje.tryb_pracy", tryb_oferty=tp_tryb, **dane), tp_tryb


def spor_oceny(o: dict | None) -> dict | None:
    """Spór portal kontra pracodawca zapisany w otwartej ocenie trybu albo None."""
    if not isinstance(o, dict) or o.get("decyzja") != NIE_WIEM:
        return None
    spor = o.get(KLUCZ_SPORU)
    return spor if isinstance(spor, dict) and spor.get("pracodawca") else None
