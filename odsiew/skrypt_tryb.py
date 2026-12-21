"""Odsiew skryptem, kroki 2 i 3: tryb pracy sitem słów i miasto, z regułami prototypu ofert (D-2026-12-13-08).

Krok „tryb pracy”: słowa trybu w opisie (`odsiew/skrypt_tryb_slowa.py`, słowa z panelu) i pole `tryb_z_portalu`
dają jeden tryb oferty. Gdy portal podaje dokładnie jeden tryb, a opis ma słowa kilku trybów, w tym tego, decyduje portal
(D-2026-12-16-09). Pozostałe słowa kilku trybów albo słowa wyłącznie innego trybu niż w polu portalu dają „nie wiem”
(rozstrzyga model na końcu, D-2026-12-13-05, a po nim właściciel); bez słów rozstrzyga pole portalu, gdy podaje
dokładnie jeden tryb, inaczej „nie wiem”.
Tryb ze strony pracodawcy (zapisany przy szukaniu kanału) decyduje, gdy pole, opis i wcześniejsza ocena mu nie
przeczą; sprzeczność daje „nie wiem” ze sporem dla właściciela (`odsiew/skrypt_tryb_pracodawcy.py`).
Tryb z listy Profilu (`preferencje.tryb_pracy`) przechodzi, inny odpada od razu. Krok nie woła agenta trybu ani
modelu; `odsiew/tryb_pracy.py` zostaje poza odsiewem skryptem.

Krok „miasto”: Profil tylko zdalny wyłącza kryterium; oferta zdalna, puste miasto Profilu albo miasto w lokalizacji
przechodzą; nieznany tryb oferty daje „nie wiem”; inne miasto odpada przy dojeździe 0, a przy dłuższym dojeździe
daje „nie wiem” (skrypt nie zna odległości). Profil: `preferencje.miasto_pracy`, `preferencje.maks_dojazd_km`.
"""

from __future__ import annotations

from automat import slad
from automat.preferencje_trybu import TRYBY, profil
from odsiew import skrypt_tryb_pracodawcy as stp, skrypt_tryb_slowa as sl
from odsiew import ustawienia as ust
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena

KROK_TRYBU = 2
KROK_MIASTA = 3
TRYB = "tryb pracy"
MIASTO = "miasto"
ZDALNA = TRYBY[0]
LIMIT_CYTATU = 900  # znaków cytatu w ocenie, jak w prototypie


@slad.wezel("Odsiew skryptem: tryb pracy")
def tryb_pracy(
    rekord: dict,
    *,
    tryb_pracodawcy: dict | None = None,
    dowody: list | None = None,
    kandydat: dict | None = None,
    dane: dict | None = None,
) -> tuple[dict, str | None]:
    """(ocena, tryb oferty albo None): sito słów w opisie, pole portalu i tryb ze strony pracodawcy wobec Profilu.

    `kandydat` i `dane` to Profil i ustawienia konta (domyślnie wczytane w odsiewie); `dowody` to wcześniejsze oceny
    z dowodem, z którymi tryb pracodawcy nie może się kłócić bez pytania właściciela.
    """
    wartosci, reguly = sl.ustawienia(rekord, dane)
    slowa = sl.sito(rekord.get("opis") or "", wartosci)
    pole = str(rekord.get("tryb_z_portalu") or "")
    portal = sl.tryby_portalu(pole, sl.mapa_pola(wartosci[sl.POLE_PORTALU]))
    w_opisie = [t for t in TRYBY if t in slowa]
    cyt = sl.cytaty(slowa)[:LIMIT_CYTATU]
    regula = ", ".join(reguly.values())
    slad_dane = {"słowa": {t: [c["trafione"] for c in slowa[t]] for t in w_opisie}, "pole_portalu": pole,
                 "tryby_portalu": sorted(portal)}
    tryby = profil(ust.KANDYDAT if kandydat is None else kandydat)["tryby"]
    tp = tryb_pracodawcy if isinstance(tryb_pracodawcy, dict) else rekord.get(stp.KLUCZ_ZAPISU)
    if isinstance(tp, dict) and str(tp.get("tryb") or "").strip().lower() in TRYBY:
        wczesniejsze = dowody if dowody is not None else rekord.get(stp.KLUCZ_DOWODOW)
        return stp.ocen(
            tp, stp.dowody_ogloszenia(pole, portal, slowa, w_opisie, wczesniejsze), tryby_profilu=tryby,
            adres_oferty=str(rekord.get("url") or ""), regula=regula, slad_dane=slad_dane, krok=KROK_TRYBU,
        )
    decyduje_portal = len(portal) == 1 and len(w_opisie) > 1 and portal <= set(w_opisie)
    powody = []
    if len(w_opisie) > 1 and not decyduje_portal:
        powody.append("słowa kilku trybów w opisie: " + ", ".join(w_opisie))
    if portal and w_opisie and not portal & set(w_opisie):
        powody.insert(0, sl.spor(pole, slowa))  # początek powodu: rozpoznaje go `sl.zdanie_sporu`
        cyt = f"[portal] {pole} | {cyt}"[:LIMIT_CYTATU]
    if powody:
        return do_sladu(ocena(TRYB, NIE_WIEM, "; ".join(powody), cyt, krok=KROK_TRYBU), regula, **slad_dane), None
    if decyduje_portal:
        tryb = next(iter(portal))
        skad = f"pole trybu portalu „{pole}”; w opisie słowa kilku trybów: {', '.join(w_opisie)}"
        cyt = f"[portal] {pole} | {cyt}"[:LIMIT_CYTATU]
    elif w_opisie:
        tryb = w_opisie[0]
        skad = "słowa w opisie" + (f", zgodne z polem portalu „{pole}”" if pole else "")
    elif len(portal) == 1:
        tryb, skad, cyt = next(iter(portal)), f"pole trybu portalu „{pole}” (w opisie brak słów o trybie)", pole
    else:
        powod = "w opisie brak słów o trybie" + (f", pole portalu ma kilka trybów albo nieznaną wartość: „{pole}”"
                                                  if pole else ", portal trybu nie podaje")
        return do_sladu(ocena(TRYB, NIE_WIEM, powod, krok=KROK_TRYBU), regula, **slad_dane), None
    if tryb in tryby:
        o = ocena(TRYB, PRZECHODZI, f"tryb {tryb} ({skad})", cyt, krok=KROK_TRYBU)
    else:
        o = ocena(TRYB, ODPADA, f"tryb {tryb} ({skad}); w Profilu: {', '.join(tryby)}", cyt, krok=KROK_TRYBU)
    return do_sladu(o, f"{regula}, preferencje.tryb_pracy", tryb_oferty=tryb, **slad_dane), tryb


@slad.wezel("Odsiew skryptem: miasto")
def miasto(rekord: dict, tryb_oferty: str | None, kandydat: dict | None = None) -> dict:
    """Ocena miejsca pracy wobec miasta i dojazdu z Profilu; `tryb_oferty` to wynik kroku „tryb pracy”."""
    p = profil(ust.KANDYDAT if kandydat is None else kandydat)
    regula = "preferencje.tryb_pracy, preferencje.miasto_pracy, preferencje.maks_dojazd_km"
    lok = str(rekord.get("lokalizacja") or "")
    if "miasto" not in p:
        o = ocena(MIASTO, PRZECHODZI, "kryterium wyłączone: w Profilu tylko praca zdalna", krok=KROK_MIASTA)
    elif tryb_oferty == ZDALNA:
        o = ocena(MIASTO, PRZECHODZI, "oferta zdalna, miasto bez znaczenia", krok=KROK_MIASTA)
    elif not p["miasto"]:
        o = ocena(MIASTO, PRZECHODZI, "miasto pracy nie ustawione: bez ograniczenia dojazdu", krok=KROK_MIASTA)
    elif p["miasto"].casefold() in lok.casefold():
        o = ocena(MIASTO, PRZECHODZI, f"miejsce pracy w mieście {p['miasto']}", lok, krok=KROK_MIASTA)
    elif tryb_oferty is None:
        o = ocena(MIASTO, NIE_WIEM, "tryb oferty nieustalony, miasto do sprawdzenia przez model", lok, krok=KROK_MIASTA)
    elif p["maks_dojazd_km"] == 0:
        o = ocena(MIASTO, ODPADA, f"miejsce pracy: {lok}; w Profilu tylko {p['miasto']}", lok, krok=KROK_MIASTA)
    else:
        o = ocena(MIASTO, NIE_WIEM, f"miejsce pracy: {lok}; skrypt nie zna odległości od {p['miasto']}"
                  f" (dojazd do {p['maks_dojazd_km']} km)", lok, krok=KROK_MIASTA)
    return do_sladu(o, regula, tryb_oferty=tryb_oferty, profil=p)
