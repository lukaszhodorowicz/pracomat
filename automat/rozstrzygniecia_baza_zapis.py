"""Zastosowanie rozstrzygnięć sprzeczności bazy (`baza-nowa/`) wyłącznie przez `baza_zapis.py`."""

from __future__ import annotations

from pathlib import Path

from automat import rozstrzygniecia_rejestr_zapis as rejestr, rozstrzygniecia_wybor_ab as wybor
from automat import baza_czytaj as bc
from automat import baza_zapis as bz
from automat import rozstrzygniecia_kopie as kopie
from automat import rozstrzygniecia as roz, rozstrzygniecia_podobne as podobne_wpisy
from automat import teczka
from automat.kroki_modelu import katalog_danych
from automat.magazyn import ZRODLO_STRONA
from automat.rozstrzygniecia_baza import (
    _czy_brak_wpisu,
    _znajdz_plik,
    znajdz_wpis_bazy,
)
from automat.rozstrzygniecia_baza_cytaty import _rozdziel_znacznik_i_tresc, _slowa, pelny_cytat_pasuje
from automat.rozstrzygniecia_baza_rejestr import zapisz_bez_zmiany_pliku
from automat.rozstrzygniecia_baza_zalegle import FILTR_FAKTOW, odzyskaj_pozycje_raportu, wpisy_z_pozycji


def _wskazany_wpis(dane: Path, wpis: dict, *, po_tresci=False) -> dict | None:
    # Starsze rozstrzygnięcia mogły zawierać wyłącznie treść dobraną przez automat.
    if not wpis.get("plik_filtra") or not wpis.get("linia_filtra"):
        return None
    if po_tresci and (plik := _znajdz_plik(dane, wpis["plik_filtra"])):
        znak, cytat = kopie.rozdziel(wpis.get("cytat_filtra", ""))
        for w in bc.wpisy(dane):
            if w["plik"] == plik and (not wpis.get("skrot") or w["skrot"] == wpis["skrot"]):
                if (w.get("znacznik") or "") == znak and pelny_cytat_pasuje(w["tresc"], cytat):
                    return w
    return znajdz_wpis_bazy(
        dane, wpis.get("plik_filtra", ""), wpis.get("linia_filtra"),
        wpis.get("cytat_filtra", ""), skrot=wpis.get("skrot", ""),
        surowy_fragment=wpis.get("surowy_fragment_filtra", ""),
    )


def _brak_wpisu_w_raporcie(wpis: dict) -> bool:
    cytat = wpis.get("cytat_filtra") or ""
    return _czy_brak_wpisu(cytat) and _slowa(wpis.get("surowy_fragment_filtra") or "") <= _slowa(cytat)


def _sprawdz_wpis(dane: Path, wpis: dict) -> None:
    if _brak_wpisu_w_raporcie(wpis) or _wskazany_wpis(dane, wpis):
        return
    raise bz.BrakWpisu("brak wskazanej linii wpisu w bazie")


def _id_oferty(k) -> str:
    oferta = getattr(k, "oferta", None) or {}
    tab = oferta.get("tab")
    wiersz = oferta.get("id") if oferta.get("id") is not None else oferta.get("wiersz")
    if tab is not None and wiersz is not None:
        return f"{tab}/{wiersz}"
    znak = teczka.czytaj_znacznik(k.kat) if getattr(k, "kat", None) else {}
    if znak.get("tab") is not None and znak.get("wiersz") is not None:
        return f"{znak['tab']}/{znak['wiersz']}"
    return ""


def _zastosuj_wybor_ab(dane, pary, *, meta, podobne):
    return wybor.zastosuj(
        dane, pary, nowy_wpis=lambda d, w: _wskazany_wpis(d, w, po_tresci=True),
        brak_wpisu=_brak_wpisu_w_raporcie, meta=meta, podobne=podobne,
    )


def _wpisy(r):
    if r.get("surowa_pozycja_filtra"):
        raise bz.BrakWpisu("powtórzony separator A lub B w raporcie filtra")
    wa, wb = wpisy_z_pozycji(r) if r.get("zrodlo") == FILTR_FAKTOW else (r.get("wpis_a") or {}, r.get("wpis_b") or {})
    if wa.get("niepewny_cytat") or wb.get("niepewny_cytat"):
        raise bz.BrakWpisu("niepewna granica cytatu filtra")
    return wa, wb


def _zastosuj_nowe_brzmienie(dane: Path, r: dict, wa: dict, wb: dict, zrodlo: str, *, kto: str, uzas: str, decyzja_id: str, oferta_id: str, grupa_id: str) -> tuple[str, str]:
    znak, czysta = _rozdziel_znacznik_i_tresc(str(r.get("wlasne_brzmienie") or "").strip())
    if not czysta:
        return "", "baza: brak nowego brzmienia spornej linii"
    cel_skrot, cel_linii = str(r.get("cel_skrot") or "").strip(), str(r.get("cel_linii") or "").strip().lower()
    kandydaci = (wb,) if cel_linii == "b" else (wa,) if cel_linii == "a" else (wa, wb)
    trafione = [
        wpis for kandydat in kandydaci if (wpis := _wskazany_wpis(dane, kandydat))
        and (not cel_skrot or wpis["skrot"] == cel_skrot)
    ]
    cel = trafione[0] if len(trafione) == 1 else None
    if not cel:
        raise bz.BrakWpisu("brak spornej linii w nowej bazie do zastąpienia")
    znacznik_arg = r.get("cel_znacznik") if "cel_znacznik" in r else (znak or None)
    try:
        nowy_skrot = bz.zastap(dane, cel["skrot"], czysta, znacznik=znacznik_arg, miejsce=(cel["plik"], cel["nr"]), zrodlo=zrodlo, kto=kto, uzasadnienie=uzas, decyzja_id=decyzja_id, oferta=oferta_id, grupa_id=grupa_id)
    except bz.BrakWpisu:
        raise
    except (bz.KonfliktZapisu, bz.BladZapisu, bc.BladBazy) as e:
        return "", f"baza: nie udało się zastąpić spornej linii ({e})"
    if nowy_skrot == cel["skrot"]:
        raise bz.BrakWpisu("nowe brzmienie jest identyczne z aktualnym wpisem")
    return f"baza: zastąpiono sporną linię nowym brzmieniem ({cel['plik']})", ""


def zastosuj_sprzecznosci_bazy(k, lista: list[dict]) -> tuple[list[str], list[str]]:
    """Stosuje decyzje w plikach bazy lub zapisuje je w dzienniku przy braku linii."""
    dane = katalog_danych(k)
    firma = str(k.oferta.get("firma") or "").strip() or "oferta"
    stanowisko = str(k.oferta.get("tytul") or "").strip() or "stanowisko"
    oferta_id = _id_oferty(k)
    zastosowane_ids, reczne_ids, podsumowanie, bledy = [], [], [], []
    nowe = []
    for r in lista:
        if not r.get("odpowiedz") or r.get("zastosowano") or r.get("do_recznej_poprawki"):
            continue
        if r.get("rodzaj") == podobne_wpisy.RODZAJ:
            komunikaty, ponow = podobne_wpisy.zastosuj(dane, r)
            podsumowanie.extend(komunikaty)
            if ponow:
                historia = roz.wczytaj(k.kat) + nowe
                nowe.append(podobne_wpisy.ponow_karte(r, ponow, historia))
            zastosowane_ids.append(r["id"])
            continue
        if r.get("rodzaj") != "sprzecznosc_bazy":
            continue
        r = odzyskaj_pozycje_raportu(k.kat, r)
        dz = r["odpowiedz"]
        data = str(r.get("kiedy") or "")[:10] or bz.dzis()
        zrodlo = f"decyzja w panelu: {firma}, {stanowisko}, {data}"
        kto = str(r.get("kto") or "").strip() or ZRODLO_STRONA
        decyzja_id = str(r.get("id") or "").strip()
        sporna = " ".join(str(r.get("sporna_rzecz") or "").split())[:160]
        uzas_wlasne = str(r.get("uzasadnienie") or "").strip()
        wa, wb = r.get("wpis_a") or {}, r.get("wpis_b") or {}
        grupa_id = rejestr.grupa(oferta_id, r)
        podobne = []
        try:
            wa, wb = _wpisy(r)
            if not (dane / bc.BAZA).is_dir():
                raise bz.BrakWpisu("brak katalogu baza-nowa")
            if dz in ("prawdziwy_a", "prawdziwy_b"):
                wa, wb = dict(wa), dict(wb)
                powiazane = [(dict(a), dict(b)) for a, b in (_wpisy(p) for p in r.get("powiazane_pary", ()))]
                pary = [(wa, wb), *powiazane]
                if dz == "prawdziwy_a":
                    pary = [(b, a) for a, b in pary]
                uzas = uzas_wlasne or f"rozstrzygnięcie A/B ({dz}): {sporna}".strip(": ")
                with bz._ZAMEK_TEMATU:
                    meta = dict(kto=kto, uzasadnienie=uzas, decyzja_id=decyzja_id, oferta=oferta_id, grupa_id=grupa_id)
                    komunikaty_r = _zastosuj_wybor_ab(dane, pary, meta=meta, podobne=podobne)
                podsumowanie.extend(komunikaty_r)
                r = dict(r, powiazane_pary=[{"wpis_a": a, "wpis_b": b} for a, b in powiazane])
            elif dz == "oba_prawdziwe":
                znak, czysta = _rozdziel_znacznik_i_tresc(str(r.get("wlasne_brzmienie") or "").strip())
                if not czysta:
                    bledy.append("baza: brak wyjaśnienia dla decyzji „Oba prawdziwe”")
                    continue
                cel_plik = _znajdz_plik(dane, wa.get("plik", "")) or _znajdz_plik(dane, wb.get("plik", "")) or "00-rdzen/doswiadczenie.md"
                uzas = uzas_wlasne or f"rozstrzygnięcie A/B (oba prawdziwe): {sporna}".strip(": ")
                try:
                    with bz._ZAMEK_TEMATU:
                        _sprawdz_wpis(dane, wa)
                        _sprawdz_wpis(dane, wb)
                        bz.dodaj(dane, cel_plik, czysta, znacznik=znak, zrodlo=zrodlo, kto=kto, uzasadnienie=uzas, decyzja_id=decyzja_id, oferta=oferta_id, grupa_id=grupa_id)
                    podsumowanie.append(f"baza: zostawiono oba wpisy i dopisano wyjaśnienie do {cel_plik}")
                except bz.BrakWpisu:
                    raise
                except (bz.BladZapisu, bc.BladBazy) as e:
                    bledy.append(f"baza: nie udało się dopisać wyjaśnienia ({e})")
                    continue
            elif dz == "nowe_brzmienie":
                uzas = uzas_wlasne or f"rozstrzygnięcie sprzeczności bazy (nowe brzmienie): {sporna}".strip(": ")
                with bz._ZAMEK_TEMATU:
                    _sprawdz_wpis(dane, wa)
                    _sprawdz_wpis(dane, wb)
                    kom_n, bl_n = _zastosuj_nowe_brzmienie(dane, r, wa, wb, zrodlo, kto=kto, uzas=uzas, decyzja_id=decyzja_id, oferta_id=oferta_id, grupa_id=grupa_id)
                if bl_n:
                    bledy.append(bl_n)
                    continue
                podsumowanie.append(kom_n)
            else:
                continue
        except bz.BrakWpisu as e:
            zapisz_bez_zmiany_pliku(k, dane, r, str(e), kto=kto, oferta=oferta_id)
            rejestr.zapisz(dane, r, wa, wb, data=data, kto=kto, oferta=oferta_id, grupa_id=grupa_id, reczna=True)
            reczne_ids.append(r["id"])
            continue
        reg = rejestr.zapisz(dane, r, wa, wb, data=data, kto=kto, oferta=oferta_id, grupa_id=grupa_id)
        podobne_wpisy.zglos(dane, r, reg, podobne, lista, nowe)
        zastosowane_ids.append(r["id"])
    if zastosowane_ids or reczne_ids or nowe:
        historia = roz.wczytaj(k.kat)
        pola = {rid: "zastosowano" for rid in zastosowane_ids}
        pola.update({rid: "do_recznej_poprawki" for rid in reczne_ids})
        for r in historia:
            if pole := pola.get(r["id"]):
                r[pole] = True
        roz.zapisz(k.kat, historia + nowe)
    return podsumowanie, bledy
