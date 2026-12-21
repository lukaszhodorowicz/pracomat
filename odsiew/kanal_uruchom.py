"""Osobny krok szukania adresu wysyłki (kanału) dla ofert po odsiewie, równoległy do kroku wymogów.

Nie wstrzymuje zapisu werdyktu odsiewu; odrzucenia zwiadu (rola wygasła, blokada kraju) działają jak dotąd
i zapisują status ODRZUCONE przed wyborem kolejki i pisaniem CV.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from automat import pamiec_tablic, spor_kanalu, zwiad_pamieci
from automat import konfiguracja, logowanie_chatgpt, polityka_oceny, ponow_triaz_wynik as wynik_mod, przelicz_pytania_trybu, pula_cyklu, slad, tryb_spor, wybor
from automat.magazyn import BladMagazynu, Magazyn
from automat.magazyn_wspolne import POLE_STATUSU
from odsiew import kopie, kopie_wyniki, log, model_krok, okno, skrypt_zapis, tryb_pracodawcy, ustawienia as ust, zwiad
from odsiew.duble import DOPISEK_DUBLA
from odsiew.kanal_wpis import _swiezy_wiersz_pola, zloz_wpis_kanalu  # noqa: F401 — publiczny interfejs kroku
from odsiew.nieocenione import NIEOCENIONA, nieoceniona
from odsiew.opisy import pakiet
from odsiew.slad_etapu import sledz
from odsiew.zapis_oceny import zamek_lub_nic
from odsiew.ustawienia import brama_modelu


def wymaga_kanalu(wiersz: dict, *, bez_kopii: bool = False) -> bool:
    """Czy oferta przeszła odsiew bez statusu i nadal nie ma własnego zapisanego kanału aplikacji."""
    if str(wiersz.get(POLE_STATUSU) or "").strip():
        return False
    skopiowany_kan = bool((skrypt_zapis.odczytaj(wiersz).get("kanal") or {}).get("skopiowano_z"))
    kanal = str(wiersz.get("Kanał") or "").strip()
    # Dawny odsiew wpisywał kopii „dubel wiersza …” bez adresu: to odnośnik, a nie wynik szukania.
    if kanal and not kanal.startswith(DOPISEK_DUBLA) and not (bez_kopii and skopiowany_kan):
        return False
    triaz = str(wiersz.get("Triaż") or "").strip()
    powod = str(wiersz.get("Powód odsiewu") or "").strip()
    if not triaz or triaz.upper() == "ODRZUC" or nieoceniona(triaz, powod):
        return False
    if wynik_mod.brak_opisu_do_potwierdzenia(triaz, powod):
        return False
    return skrypt_zapis.w_grze(wiersz) and not model_krok.otwarte(wiersz)


def kandydaci_kanalu(
    magazyn, tabele, *, okno_godzin: int = 24, okno_dni: int = 7, przywrocone=(), zarezerwowane=(),
    czy_nowa=None, przetworzone=(), tylko_id: dict | None = None, dzis: datetime.date | None = None,
    bez_kopii: bool = False,
) -> list[tuple[int, dict]]:
    """Lista `(tab, wiersz)` ofert czekających na szukanie kanału; najpierw oferty z bieżącego cyklu, potem zaległe."""
    dzis = dzis or datetime.date.today()
    nowe: list[tuple[int, dict]] = []
    zalegle: list[tuple[int, dict]] = []
    for tab in tabele:
        if tylko_id is not None and not tylko_id.get(tab):
            continue
        for w in magazyn.wiersze_odsiewu(tab):
            klucz = (tab, w["id"])
            if klucz in przetworzone or klucz in zarezerwowane:
                continue
            if tylko_id is not None and w["id"] not in tylko_id[tab]:
                continue
            if not wymaga_kanalu(w, bez_kopii=bez_kopii):
                continue
            jest_nowa = bool(czy_nowa and czy_nowa(tab, w["id"]))
            if tylko_id is None and not jest_nowa:
                w_zasiegu = (
                    okno.w_oknie(w.get("Pobrano"), okno_godzin)
                    or klucz in przywrocone
                    or (okno_dni > 0 and wybor.w_oknie({"posted": w.get("Posted"), "pobrano": w.get("Pobrano")}, okno_dni, dzis))
                )
                if not w_zasiegu:
                    continue
            (nowe if jest_nowa else zalegle).append((tab, w))
    return nowe + zalegle


def szukaj_kanalu_oferty(
    magazyn, tab: int, wiersz: dict, *, zwiad_fn=None, dzis: str | None = None,
    auto_odrzut=None, na_sucho: bool = False, bez_kopii: bool = False,
    koordynator_kopii=None, tabele=None, stan_db=None,
    metryki_trybu: dict | None = None, zegar=None, po_sporze=None, metryki_kanalu: dict | None = None,
    po_sporze_kanalu=None, zamek=None, przy_ponowieniu=None,
) -> tuple[str, str]:
    """Wykonuje zwiad kanału (albo bierze gotowy wynik z kopii), czyta tryb ze strony pracodawcy i zapisuje wynik.

    `zamek` (równoległy cykl) obejmuje odczyt bieżącego wiersza i zapis, żeby nie nadpisać oceny zapisanej w tym czasie.
    `przy_ponowieniu(tab, id)` dostaje pod zamkiem, przed zapisem, ofertę z błędem zwiadu: odsiew nie bierze jej
    drugi raz w tym samym cyklu, więc NIEOCENIONA czeka na następny cykl.
    """
    o = pakiet(wiersz)
    uzywaj = (not bez_kopii) and polityka_oceny.ustawienia(ust.DANE)["uzyj_oceny_dubla"]
    sygn = kopie.sygnatura_kanalu(ust)
    kl = kopie.klucz_kopii(wiersz) if uzywaj else ""
    koord = kopie.KOORDYNATOR if koordynator_kopii is None else koordynator_kopii
    dz = ust.DZIS if dzis is None else dzis
    with koord.rezerwuj("kanal", kl):
        if uzywaj and kl:
            zrodla = kopie_wyniki.wiersze_z_magazynu(magazyn, tabele or (tab,), ze_statusem=True)
            traf = kopie_wyniki.znajdz_kanal(wiersz, tab, zrodla, sygn, z_trybem=True)
            if traf is not None:
                zrodlo_nr, pola_kan, tryb_p = traf
                log(f'[kanał] {kopie.numer_oferty(tab, o["id"])} — {kopie.komunikat_kopii(zrodlo_nr)}')
                if na_sucho:
                    return "na_sucho", zrodlo_nr
                with zamek_lub_nic(zamek):
                    powod, sw = _swiezy_wiersz_pola(magazyn, tab, o["id"], wiersz)
                    wpis = {"id": o["id"], **pola_kan, "Powód odsiewu": kopie.dopisz_komunikat_kopii(powod, zrodlo_nr)}
                    wyn_t = None
                    if tryb_p:
                        w_baz = {**wiersz, **sw, "Powód odsiewu": wpis["Powód odsiewu"]}
                        wyn_t = tryb_pracodawcy.zastosuj_na_wierszu(w_baz, tab, tryb_p, kandydat=ust.KANDYDAT, dane=ust.DANE, dzis=dz)
                        wpis.update(wyn_t["wpis"])
                        if metryki_trybu is not None:
                            tryb_pracodawcy.dodaj_metryki(metryki_trybu, {"znaleziono": 1, "odpadlo": int(wyn_t["odpada"]), "spor": int(bool(wyn_t["spor"])), "czas_s": 0.0})
                        if wyn_t["odpada"]:
                            wpis["Powód odsiewu"] = kopie.dopisz_komunikat_kopii(wpis.get("Powód odsiewu") or "", zrodlo_nr)
                    wpis.update(skrypt_zapis.zapisz_kanal_meta({**sw, **wpis}, sygn, skopiowano_z=zrodlo_nr))
                    pominiete = magazyn.zapisz_odsiew(tab, [wpis])
                if pominiete:
                    return "pominiety", zrodlo_nr
                kopie_wyniki.zapisz_historie_kopii(stan_db, tab, o["id"], zrodlo_nr, "kanal")
                if wyn_t and wyn_t["spor"] and po_sporze is not None:
                    po_sporze(tab, {**wiersz, **wpis})
                if wyn_t and wyn_t["odpada"]:
                    return "odrzut", tryb_pracodawcy.ODRZUT_TRYBU
                return "z_kopii", zrodlo_nr

        log(f'[kanał] {o["id"]} {o["title"][:40]}...')
        funkcja = zwiad.kanal_recon if zwiad_fn is None else zwiad_fn
        t_kanalu = time.monotonic()
        try:
            with sledz(tab, o), pamiec_tablic.uzyj(None if na_sucho else stan_db):
                k = funkcja(o)
        except brama_modelu.BladModelu as e:
            if metryki_kanalu is not None:
                with zamek_lub_nic(zamek):
                    zwiad_pamieci.dolicz(metryki_kanalu, None, time.monotonic() - t_kanalu)
            log(f'  [kanał] {o["id"]}: model niedostępny ({str(e)[:90]}) — zwiad czeka na ponowienie')
            if na_sucho:
                return "na_sucho", "nieoceniona"
            wpis_nieoc = {"id": o["id"], "Triaż": NIEOCENIONA, "Powód odsiewu": "Zwiad kanału czeka na ponowienie"}
            with zamek_lub_nic(zamek):
                if przy_ponowieniu is not None:
                    przy_ponowieniu(tab, o["id"])
                pominiete = magazyn.zapisz_odsiew(tab, [wpis_nieoc])
            return ("pominiety" if pominiete else "nieoceniona"), "nieoceniona"
        if metryki_kanalu is not None:
            with zamek_lub_nic(zamek):
                zwiad_pamieci.dolicz(metryki_kanalu, k, time.monotonic() - t_kanalu)
        odrzut = ust.AUTO_ODRZUT_PO_ZWIADZIE if auto_odrzut is None else auto_odrzut
        _, info = zloz_wpis_kanalu(o, k, powod="", dzis=dz, auto_odrzut=odrzut)
        odczyt, m_tryb = None, {}
        if k is not None and info not in ("WYGASŁA", "geo BLOKADA"):
            # Odczyt strony pracodawcy (sieć) poza zamkiem; przeliczenie na świeżym wierszu już pod nim.
            odczyt = tryb_pracodawcy.odczytaj_dla_kanalu(
                wiersz, tab, k, dane=ust.DANE, **({"zegar": zegar} if zegar is not None else {}),
            )
        with zamek_lub_nic(zamek):
            powod, sw = _swiezy_wiersz_pola(magazyn, tab, o["id"], wiersz)
            wpis, info = zloz_wpis_kanalu(o, k, powod=powod, dzis=dz, auto_odrzut=odrzut)
            if k is not None and info not in ("WYGASŁA", "geo BLOKADA"):
                wpis_tryb, m_tryb = tryb_pracodawcy.zastosuj_odczyt(
                    {**wiersz, **sw, "Powód odsiewu": powod}, tab, odczyt, dzis=dz, kandydat=ust.KANDYDAT, dane=ust.DANE,
                )
                wpis = {**wpis, **wpis_tryb}
                if kopie.kanal_poprawny(wpis.get("Kanał")):
                    wpis.update(skrypt_zapis.zapisz_kanal_meta({**sw, **wpis}, sygn))
                if metryki_trybu is not None:
                    tryb_pracodawcy.dodaj_metryki(metryki_trybu, m_tryb)
            if na_sucho:
                return "na_sucho", info
            pominiete = magazyn.zapisz_odsiew(tab, [wpis])
        if pominiete:
            return "pominiety", info
        if m_tryb.get("odpadlo"):
            return "odrzut", tryb_pracodawcy.ODRZUT_TRYBU
        if m_tryb.get("spor") and po_sporze is not None:
            po_sporze(tab, {**wiersz, **wpis})
        if k is not None and k.get("spor_kanalu") and po_sporze_kanalu is not None:
            po_sporze_kanalu(tab, {**wiersz, **wpis}, k["spor_kanalu"])
        return ("odrzut" if info in ("WYGASŁA", "geo BLOKADA") else "ok"), info


def bieg(
    magazyn, tabele, *, okno_godzin: int = 24, okno_dni: int = 7, przywrocone=(),
    zarezerwowane=(), tylko_id: dict | None = None, na_sucho: bool = False,
    zwiad_fn=None, bez_kopii: bool = False, stan_db=None, po_sporze=None, po_sporze_kanalu=None,
) -> dict:
    """Samodzielny bieg szukania adresu wysyłki dla wszystkich gotowych ofert."""
    cele = kandydaci_kanalu(
        magazyn, tabele, okno_godzin=okno_godzin, okno_dni=okno_dni, przywrocone=przywrocone,
        zarezerwowane=zarezerwowane, tylko_id=tylko_id, bez_kopii=bez_kopii,
    )
    if na_sucho:
        return {"status": "na_sucho", "oferty": len(cele), "zapisane": 0, "odrzucone": 0, "nieocenione": 0, "bledy": 0, "z_kopii": 0}
    if not cele:
        return {"status": "pominiety", "oferty": 0, "zapisane": 0, "odrzucone": 0, "nieocenione": 0, "bledy": 0, "z_kopii": 0, "uwagi": "brak ofert bez kanału"}
    zapisane = odrzucone = nieocenione = bledy = 0
    metryki_trybu: dict = {}
    metryki_kanalu: dict = {}
    z_kopii: list[str] = []
    pamiec_tablic.przygotuj(stan_db, magazyn, tabele)
    for tab, w in cele:
        try:
            kat, info = szukaj_kanalu_oferty(
                magazyn, tab, w, zwiad_fn=zwiad_fn, bez_kopii=bez_kopii, tabele=tabele, stan_db=stan_db,
                metryki_trybu=metryki_trybu, po_sporze=po_sporze, metryki_kanalu=metryki_kanalu,
                po_sporze_kanalu=po_sporze_kanalu,
            )
            if kat == "odrzut":
                odrzucone += 1
                zapisane += 1
            elif kat == "z_kopii":
                z_kopii.append(info)
                zapisane += 1
            elif kat == "ok":
                zapisane += 1
            elif kat == "nieoceniona":
                nieocenione += 1
        except BladMagazynu:
            raise
        except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie zatrzymuje kroku
            bledy += 1
            log(f"[kanał] tab {tab} #{w['id']} błąd oferty, idę dalej: {type(e).__name__}: {str(e)[:120]}")
    status = "ostrzezenie" if (bledy or nieocenione) else "ok"
    wynik = {
        "status": status, "oferty": len(cele), "zapisane": zapisane, "odrzucone": odrzucone,
        "nieocenione": nieocenione, "bledy": bledy, "z_kopii": len(z_kopii),
        "tryb_u_pracodawcy": metryki_trybu.get("znaleziono", 0),
        "odpadlo_przez_tryb": metryki_trybu.get("odpadlo", 0),
        "czas_czytania_trybu_s": round(metryki_trybu.get("czas_s", 0.0), 1),
        "uwagi": tryb_pracodawcy.uwagi_kanalu(
            zapisane, odrzucone, nieocenione=nieocenione, bledy=bledy, metryki=metryki_trybu,
            opis_kopii=kopie.podsumowanie_kopii(z_kopii), opis_adresow=zwiad_pamieci.opis(metryki_kanalu),
        ),
        "adresy": {g: metryki_kanalu.get(g, 0) for g in zwiad_pamieci.GRUPY},
    }
    return wynik


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="plik odsiew.toml")
    ap.add_argument("--config-automatu", help="plik automat.toml")
    ap.add_argument("--tylko-id", type=Path, help="plik JSON z identyfikatorami ofert według tabeli")
    ap.add_argument("--na-sucho", action="store_true", help="tylko policz oferty, nic nie zapisuj")
    ap.add_argument("--bez-kopii", action="store_true", help="licz wskazane oferty od nowa bez wyniku kopii")
    ap.add_argument("--okno-dni", type=int, default=7)
    ap.add_argument("--okno-godzin", type=int, default=24)
    ap.add_argument("--wynik-json", type=Path, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        kon = konfiguracja.wczytaj(a.config_automatu)
        odsiew_plik = a.config or os.environ.get(ust.ZMIENNA) or kon.dane.get("sciezki", {}).get("odsiew") or str(kon.katalog / "odsiew.toml")
        ust.wczytaj(odsiew_plik, sciezka_automatu=a.config_automatu)
        if not a.na_sucho and logowanie_chatgpt.wylogowany(ust.brama_modelu.USTAWIENIA["dostawca"]):
            wynik = {"status": "pominiety", "oferty": 0, "zapisane": 0, "odrzucone": 0, "bledy": 0, "uwagi": logowanie_chatgpt.BLOKADA}
        else:
            tylko_id = (
                {int(t): {int(i) for i in ids} for t, ids in json.loads(a.tylko_id.read_text(encoding="utf-8")).items()}
                if a.tylko_id else None
            )
            przywrocone = pula_cyklu._przywrocone_przez_tryb(kon) if tylko_id is None else ()
            zarezerwowane = przelicz_pytania_trybu.odczytaj_zarezerwowane(kon) if tylko_id is None else ()
            mag = Magazyn(kon, tylko_odczyt=a.na_sucho)
            try:
                with slad.bieg("kanal", ustawienia=kon.dane.get("langfuse")):
                    wynik = bieg(mag, kon.tabele, okno_godzin=a.okno_godzin, okno_dni=a.okno_dni,
                                 przywrocone=przywrocone, zarezerwowane=zarezerwowane,
                                 tylko_id=tylko_id, na_sucho=a.na_sucho, bez_kopii=a.bez_kopii,
                                 stan_db=None if a.na_sucho else kopie_wyniki.sciezka_stan_db(kon),
                                 po_sporze=lambda t, w: tryb_spor.zglos_z_cyklu(kon, t, w),
                                 po_sporze_kanalu=lambda t, w, d: spor_kanalu.zglos_z_cyklu(kon, t, w, d))
            finally:
                getattr(mag, "zamknij", lambda: None)()
    except (BladMagazynu, sqlite3.Error, OSError, ValueError, konfiguracja.BladKonfiguracji, SystemExit) as e:
        wynik = {"status": "blad", "powod": str(e)}
    if a.wynik_json:
        a.wynik_json.write_text(json.dumps(wynik, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(wynik, ensure_ascii=False), flush=True)
    return 1 if wynik["status"] == "blad" else 3 if wynik["status"] == "ostrzezenie" else 0


if __name__ == "__main__":
    sys.exit(main())
