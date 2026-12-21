"""Logika uzupełniania kompetencji z tabeli wymogów oferty: podgląd zdania, ocena jednego wymogu i propagacja.

Łączy etap `baza_odpowiedz` (`automat/prompty/baza-odpowiedz.md` z kontrolą `baza_model.blad_tresci`),
operacje na bazie i koszykach (`oferta_wymogi_baza`), ocenę jednego wymogu (`odsiew.ocena_wymogu`)
oraz natychmiastową propagację poprawionego znaku na inne niewysłane oferty o tym samym brzmieniu wymogu.
"""

from __future__ import annotations

import datetime
import threading
from collections.abc import Iterable

from automat import (
    baza_akcje as ba,
    baza_koszyki_zdania as bkz,
    baza_odpowiedz as bo,
    baza_rozmowa_akcje as bra,
    ocena_pytania as op,
    oferta_wymogi_baza as owb,
    polityka_oceny,
    stan as st,
)
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, policz, znak
from automat.magazyn import ZRODLO_STRONA
from automat.oferta_wymogi_baza import (  # noqa: F401 — wspólny interfejs publiczny modułu
    Odmowa,
    cofalne_braki_oferty,
    czy_wyslana,
    klucz_wymogu,
    nazwa_koszyka,
    nazwy_koszykow,
    wykluczone_wymogi,
)
from automat.strona_szablon import liczebnik
from odsiew import dopasowanie_magazyn as zapis
from odsiew.ocena_wymogow_drugie import RANGA_ZNAKU, indeks_zdan_z_danych, zastosuj_wyniki
from odsiew.ocena_wymogu import ocen_jeden_wymog

_ZAMEK = threading.RLock()
_WYKONANE_PROBY: dict[str, dict] = {}
_MAKS_PROB = 256


def podglad_zdania(
    kon, stan: st.Stan | None, tab: int, wiersz: int, nr: int, tekst: str, *, magazyn=None, brama_fn=None,
) -> dict:
    """Wygładza własne zdanie etapem `baza_odpowiedz` z kontrolą `blad_tresci`, bez zapisu do bazy."""
    surowe = owb.czysc_zdanie(tekst)[: bo.MAKS_ODPOWIEDZ]
    if not surowe:
        raise Odmowa(400, "Wpisz krótkie zdanie o swoim doświadczeniu.")
    mag, wlasny, rekord, _, cel = owb.wczytaj_cel(kon, stan, tab, wiersz, nr, magazyn)
    try:
        dane_kat = ba.dane_kandydata(kon)
        firma = str(rekord.get("firma") or "oferta").strip()
        tytul = str(rekord.get("tytul") or "stanowisko").strip()
        pytanie = {
            "id": f"wymog-{tab}-{wiersz}-{nr}",
            "tresc": str(cel.get("wymog") or ""),
            "rodzaj": "zakres",
            "kontekst": {
                "plik": op.PLIK_FAKTOW, "sekcja": op.SEKCJA_FAKTOW,
                "temat": str(cel.get("wymog") or ""), "firma": firma, "stanowisko": tytul,
            },
        }
        fabryka = bra.brama_etapu if brama_fn is None else brama_fn
        try:
            brama, model, wysilek = fabryka(kon, bo.ETAP)
            prop = bo.zaproponuj(dane_kat, pytanie, surowe, brama, model, stan, wysilek)
        except Exception:  # noqa: BLE001 — gdy model nie działa, pokazujemy zdanie właściciela bez zmian
            return {"ok": True, "tresc": surowe, "z_modelu": False, "uwaga": ""}
        tresc_po = owb.czysc_zdanie((prop or {}).get("tresc") or "")
        if not tresc_po:
            return {"ok": True, "tresc": surowe, "z_modelu": False, "uwaga": ""}
        return {"ok": True, "tresc": tresc_po, "z_modelu": True, "uwaga": str((prop or {}).get("uwaga") or "")}
    finally:
        if wlasny and hasattr(mag, "zamknij"):
            mag.zamknij()


def _notka_innych(inne: list[int]) -> str:
    if not inne:
        return ""
    if len(inne) == 1:
        return f"Poprawiło też ofertę #{inne[0]}."
    if len(inne) <= 3:
        return f"Poprawiło też oferty {', '.join(f'#{i}' for i in inne)}."
    return f"Poprawiło też {len(inne)} {liczebnik(len(inne), 'inną ofertę', 'inne oferty', 'innych ofert')}."


def _propaguj_na_inne_oferty(
    kon, mag, tab_zrodlo: int, wiersz_zrodlo: int, wymog_tekst: str, pozycja_po: dict, indeks_zdan: dict[int, dict],
) -> list[int]:
    nowy_z = znak(pozycja_po.get("znak"))
    zdania_po = list(pozycja_po.get("zdania") or [])
    if nowy_z not in RANGA_ZNAKU or not zdania_po:
        return []
    klucz_cel = klucz_wymogu(wymog_tekst)
    punktacja = polityka_oceny.punktacja_wymogow(polityka_oceny.wczytaj_dane_konta(kon))
    zaktualizowane: list[int] = []
    for tab in kon.tabele:
        for w in mag.wiersze_odsiewu(tab, wyslane=False):
            wid = int(w["id"])
            if tab == tab_zrodlo and wid == wiersz_zrodlo:
                continue
            dop = zapis.odczytaj(w)
            if not dop or dop.get("stan") not in ("ok", "brak_procentu") or not dop.get("pozycje"):
                continue
            pasujace = [
                p for p in dop["pozycje"]
                if klucz_wymogu(p.get("wymog", "")) == klucz_cel
                and znak(p.get("znak")) in (CZESCIOWE, BRAK)
                and RANGA_ZNAKU[nowy_z] > RANGA_ZNAKU[znak(p.get("znak"))]
            ]
            if not pasujace:
                continue
            wyniki_m = {p["nr"]: {"ocena": nowy_z, "zdania": zdania_po} for p in pasujace}
            nowe_poz, podn = zastosuj_wyniki(list(dop["pozycje"]), wyniki_m, indeks_zdan, tylko_nr={p["nr"] for p in pasujace})
            if not podn:
                continue
            wyliczenie = policz(
                [{"typ": p["typ"], "tekst": p["wymog"]} for p in nowe_poz],
                [{"nr": p["nr"], "ocena": p["znak"]} for p in nowe_poz],
                **punktacja,
            )
            nowy_w = zapis.zaktualizuj_wynik(dop, nowe_poz, wyliczenie)
            wpis = {"id": wid, **zapis.wpis(nowy_w, zapis.tekst_oceny(nowy_w), w.get("Powód odsiewu"))}
            if not mag.zapisz_odsiew(tab, [wpis]):
                zaktualizowane.append(wid)
    return zaktualizowane


def _wynik_bledu(procent_przed, stary_z: str, zapisano: bool, blad: str) -> dict:
    notka = (
        "Zapisane w bazie. Model chwilowo nie odpowiedział — ocena wróci w następnym cyklu."
        if zapisano else "Model chwilowo nie odpowiedział — ocena wróci w następnym cyklu."
    )
    return {
        "ok": True, "stan": "blad_modelu", "zmieniono": False, "zapisano_w_bazie": zapisano,
        "stary_znak": stary_z, "nowy_znak": stary_z, "procent_przed": procent_przed,
        "procent_po": procent_przed, "inne_oferty": [], "notka": notka, "toast": "", "blad": str(blad),
    }


def _zapamietaj_probe(proba_id: str, wynik: dict) -> dict:
    if proba_id:
        if len(_WYKONANE_PROBY) >= _MAKS_PROB:
            _WYKONANE_PROBY.pop(next(iter(_WYKONANE_PROBY)))
        _WYKONANE_PROBY[proba_id] = dict(wynik)
    return wynik


def zapisz_i_ocen(
    kon, stan: st.Stan | None, tab: int, wiersz: int, nr: int, *,
    klucze_zdan: Iterable[str] = (), tresc: str = "", proba_id: str = "",
    magazyn=None, brama_oceny=None, brama_koszykow=None, model: str | None = None,
    dzis: datetime.date | None = None, kto: str = ZRODLO_STRONA,
) -> dict:
    """Zapisuje (gdy podano własne zdanie) fakt do bazy i koszyka, ocenia jeden wymóg i propaguje wynik."""
    klucze = [str(k).strip() for k in (klucze_zdan or ()) if str(k).strip()]
    zdanie = owb.czysc_zdanie(tresc)[: bo.MAKS_ODPOWIEDZ]
    if not klucze and not zdanie:
        raise Odmowa(400, "Zaznacz podpowiedź z bazy albo dopisz własne zdanie.")
    with _ZAMEK:
        if proba_id and proba_id in _WYKONANE_PROBY:
            return dict(_WYKONANE_PROBY[proba_id])
        mag, wlasny, rekord, dop_przed, cel = owb.wczytaj_cel(kon, stan, tab, wiersz, nr, magazyn)
        try:
            dane_kat = ba.dane_kandydata(kon)
            procent_przed, stary_z = dop_przed.get("procent"), znak(cel.get("znak"))
            zapisano, klucze_do_oceny = False, list(klucze)
            if zdanie:
                data = (dzis or datetime.date.today()).isoformat()
                firma = str(rekord.get("firma") or "oferta").strip()
                tytul = str(rekord.get("tytul") or "stanowisko").strip()
                owb.zapisz_nowy_fakt_do_bazy(dane_kat, zdanie, tab, wiersz, firma, tytul, data, kto)
                zapisano = True
                owb.oznacz_nowy_fakt_w_teczce(kon, tab, wiersz, str(cel.get("wymog") or ""), zdanie, kto)
                if blad_k := owb.synchronizuj_koszyk(kon, dane_kat, brama_koszykow):
                    return _zapamietaj_probe(proba_id, _wynik_bledu(procent_przed, stary_z, zapisano, blad_k))
                wg_nr, _, _ = indeks_zdan_z_danych(dane_kat)
                if stary_z == CZESCIOWE:
                    for nr_z in cel.get("zdania") or ():
                        if isinstance(nr_z, int) and nr_z in wg_nr:
                            klucze_do_oceny.append(wg_nr[nr_z]["klucz"])
                klucze_do_oceny.append(bkz.klucz(op.PLIK_FAKTOW, zdanie))
            klucze_do_oceny = list(dict.fromkeys(klucze_do_oceny))
            oc = ocen_jeden_wymog(
                kon, (tab, wiersz), nr, klucze_do_oceny, magazyn=mag, brama=brama_oceny, model=model, dane=dane_kat,
            )
            if oc.get("blad"):
                return _zapamietaj_probe(proba_id, _wynik_bledu(procent_przed, stary_z, zapisano, oc["blad"]))
            nowy_z, procent_po = znak(oc["pozycja"].get("znak")), oc["wynik"].get("procent")
            if oc["zmieniono"]:
                wg_nr, wg_kl, _ = indeks_zdan_z_danych(dane_kat)
                indeks_pelny = {**{z["nr"]: z for z in wg_kl.values()}, **wg_nr}
                inne = _propaguj_na_inne_oferty(kon, mag, tab, wiersz, str(cel.get("wymog") or ""), oc["pozycja"], indeks_pelny)
                dod = _notka_innych(inne)
                notka = f"Uzupełnione przed chwilą. {dod}".strip() if dod else "Uzupełnione przed chwilą."
                pref = "Wymóg spełniony." if nowy_z == MOCNE else "Wymóg częściowo spełniony."
                p_od = "Brak" if procent_przed is None else f"{round(procent_przed)}%"
                p_do = "Brak" if procent_po is None else f"{round(procent_po)}%"
                wynik = {
                    "ok": True, "stan": "ok" if nowy_z == MOCNE else "nadal", "zmieniono": True,
                    "zapisano_w_bazie": zapisano, "stary_znak": stary_z, "nowy_znak": nowy_z,
                    "procent_przed": procent_przed, "procent_po": procent_po, "inne_oferty": inne,
                    "notka": notka, "toast": f"{pref} Dopasowanie {p_od} → {p_do}.",
                }
            else:
                notka = "Zapisane w bazie, ale to nadal część wymogu." if zapisano else "Sprawdzone, ale to nadal część wymogu."
                wynik = {
                    "ok": True, "stan": "nadal", "zmieniono": False, "zapisano_w_bazie": zapisano,
                    "stary_znak": stary_z, "nowy_znak": nowy_z, "procent_przed": procent_przed,
                    "procent_po": procent_po, "inne_oferty": [], "notka": notka, "toast": "",
                }
            return _zapamietaj_probe(proba_id, wynik)
        finally:
            if wlasny and hasattr(mag, "zamknij"):
                mag.zamknij()


def zapisz_nie_mam(
    kon, stan: st.Stan | None, tab: int, wiersz: int, nr: int,
    *, magazyn=None, dzis: datetime.date | None = None, kto: str = ZRODLO_STRONA,
) -> dict:
    """Zapisuje granicę „Nie mam tego” pod wspólną blokadą."""
    with _ZAMEK:
        return owb.zapisz_granice_nie_mam(kon, stan, tab, wiersz, nr, magazyn=magazyn, dzis=dzis, kto=kto)


def cofnij_nie_mam(kon, zmiana_id: str, *, kto: str = ZRODLO_STRONA) -> dict:
    """Cofa zapis „Nie mam tego” pod wspólną blokadą."""
    with _ZAMEK:
        return owb.cofnij_granice_nie_mam(kon, zmiana_id, kto=kto)
