"""Zapis trybu ze strony pracodawcy na karcie oferty i przeliczenie kryterium „tryb pracy” regułą skryptu (D-2026-12-16-09).

Bez modelu: ta sama reguła co w odsiewie (`odsiew/skrypt_tryb.py`) z Profilem i ustawieniami konta podanymi
jawnie. Zapis w `odsiew_skryptem`: `tryb_pracodawcy` {tryb, zrodlo, cytat, adres} i `dowody_trybu`, czyli
wcześniejsze oceny z dowodem utrwalone przy pierwszym odczycie (np. cytat potwierdzony przez model), żeby
kolejny odczyt nie rozstrzygnął po cichu sporu, który już raz wykrył. Niezgodna oferta odpada jak każda inna.
"""

from __future__ import annotations

from automat import kryteria, polityka_oceny
from automat.polityka_stawki import ustawienia_mapy
from automat.preferencje_trybu import TRYBY, profil
from odsiew import opisy, po_odsiewie, skrypt_tryb, skrypt_tryb_pracodawcy as stp, skrypt_zapis, tryb_pracy
from odsiew import ustawienia as ust
from odsiew.model_decyzje import tryb_modelu
from odsiew.oferta_rekord import rekord_ujednolicony
from odsiew.skrypt_ocena import ODPADA, PRZECHODZI
from odsiew.skrypt_przebieg import W_GRZE, stan_po_kroku
from odsiew.werdykt import DP_KRYTERIUM

KRYTERIA_TRYBU = (skrypt_tryb.TRYB, skrypt_tryb.MIASTO)


def dowody_wczesniejsze(wiersz: dict, zapis: dict, kandydat: dict | None = None) -> list[dict]:
    """Utrwalone dowody albo nowe: tryb potwierdzony przez model w opisie i werdykt oceny trybu z cytatem."""
    if isinstance(zapis.get(stp.KLUCZ_DOWODOW), list):
        return zapis[stp.KLUCZ_DOWODOW]
    dowody = []
    z_modelu = any(o.get("kryterium") == skrypt_tryb.TRYB and o.get("krok") == skrypt_zapis.KROK_MODELU
                   and o.get("decyzja") == PRZECHODZI for o in zapis.get("odsiew") or [])
    wart = (zapis.get("model") or {}).get("wartosci") or {}
    if z_modelu and (t_mod := tryb_modelu(wart)):
        cyt = str(wart.get("work_mode_quote") or "").strip() or t_mod
        dowody.append({"skad": "opis ogłoszenia (odczyt modelu)", "tryby": [t_mod], "cytat": cyt})
    stara = tryb_pracy.odczytaj(wiersz)
    if stara.get("werdykt") in (tryb_pracy.PASUJE, tryb_pracy.NIE_PASUJE) and str(stara.get("cytat") or "").strip():
        w_profilu = profil(ust.KANDYDAT if kandydat is None else kandydat)["tryby"]
        tryby = [t for t in TRYBY if (t in w_profilu) == (stara["werdykt"] == tryb_pracy.PASUJE)]
        dowody.append({"skad": "wcześniejsza ocena trybu", "tryby": tryby, "cytat": str(stara["cytat"]).strip()})
    return dowody


def _wpis_w_grze(wiersz: dict, nowy: dict, wpis: dict, kandydat: dict, dane: dict) -> dict:
    """Aktualizuje Triaż, Powód odsiewu i Kryteria po dopisaniu trybu pracodawcy, zachowując dopiski."""
    stary_triaz = str(wiersz.get("Triaż") or wiersz.get("triaz") or "").strip()
    if stary_triaz and stary_triaz not in ("KANDYDAT", DP_KRYTERIUM):
        return wpis
    stary = str(wiersz.get("Powód odsiewu") or wiersz.get("powod_odsiewu") or "")
    poprzedni = po_odsiewie.powod_odsiewu(skrypt_zapis.odczytaj(wiersz))
    dopisek = stary[len(poprzedni):] if poprzedni and stary.startswith(poprzedni) else ""
    o = {**opisy.pakiet(wiersz), skrypt_zapis.POLE: wpis[skrypt_zapis.POLE]}
    lista = kryteria.zloz(
        o, kandydat, kryteria.parsuj_json(wiersz.get("Kryteria") or wiersz.get("kryteria") or ""),
        mapa=polityka_oceny.ustawienia(dane)["kryteria_mapy"], stawka=ustawienia_mapy(o, dane, ust.DANE_CZUJKI),
    )
    triaz = po_odsiewie.triaz_po_odsiewie(nowy, dane)
    wpis = {**wpis, "Triaż": triaz, "Powód odsiewu": po_odsiewie.powod_odsiewu(nowy) + dopisek}
    return {**wpis, "Kryteria": kryteria.zapisz_json(lista)} if lista else wpis


def zastosuj_na_wierszu(wiersz: dict, tab: int, tryb_p: dict | None, *, kandydat: dict | None = None,
                        dane: dict | None = None, dzis: str | None = None, pelny_wpis: bool = True) -> dict:
    """Zapisuje tryb pracodawcy i przelicza „tryb pracy” i „miasto”: {wpis, ocena, odpada, spor}.

    `pelny_wpis` (odsiew w cyklu): także Triaż, powód, kryteria i odrzucenie ze statusem jak każde inne. Bez niego
    (potok oferty prowadzonej przez właściciela) zapisuje sam wynik odsiewu; zatrzymanie robi krok potoku.
    """
    if not isinstance(tryb_p, dict) or str(tryb_p.get("tryb") or "") not in TRYBY:
        return {"wpis": {}, "ocena": {}, "odpada": False, "spor": None}
    kandydat = ust.KANDYDAT if kandydat is None else kandydat
    dane = ust.DANE if dane is None else dane
    zapis = skrypt_zapis.odczytaj(wiersz)
    dowody = dowody_wczesniejsze(wiersz, zapis, kandydat)
    rekord = rekord_ujednolicony(wiersz, tab)
    o_tryb, tryb = skrypt_tryb.tryb_pracy(rekord, tryb_pracodawcy=tryb_p, dowody=dowody, kandydat=kandydat, dane=dane)
    oceny = [o_tryb] if o_tryb["decyzja"] == ODPADA else [o_tryb, skrypt_tryb.miasto(rekord, tryb, kandydat)]
    stare = zapis.get("odsiew") or []
    miejsce = next((i for i, o in enumerate(stare) if o.get("kryterium") in KRYTERIA_TRYBU), len(stare))
    reszta = [o for o in stare[miejsce:] if o.get("kryterium") not in KRYTERIA_TRYBU]
    nowy = {**zapis, "odsiew": [*stare[:miejsce], *oceny, *reszta], "tryb_oferty": tryb,
            stp.KLUCZ_ZAPISU: tryb_p, stp.KLUCZ_DOWODOW: dowody}
    odrzut = next((o for o in oceny if o["decyzja"] == ODPADA), None)
    nowy["status"] = stan_po_kroku(odrzut["krok"], ODPADA) if odrzut else W_GRZE
    wpis = skrypt_zapis.wpis_wyniku(wiersz, nowy)
    if tryb_pracy.odczytaj(wiersz):
        wpis[tryb_pracy.POLE] = ""  # stara ocena trybu jest już w `dowody_trybu`; nie blokuje wyboru drugi raz
    if pelny_wpis and odrzut:
        wpis = skrypt_zapis.odrzucenie(wpis, [odrzut], dzis or ust.DZIS, zrodlo="odsiew skryptem")
    elif pelny_wpis:
        wpis = _wpis_w_grze(wiersz, nowy, wpis, kandydat, dane)
    return {"wpis": wpis, "ocena": o_tryb, "odpada": bool(odrzut), "spor": stp.spor_oceny(o_tryb)}
