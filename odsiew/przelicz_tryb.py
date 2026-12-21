"""Przeliczenie kryterium trybu dla ofert w grze bez wołania modelu (D-2026-12-16-09, `bin/przelicz-tryb-ofert.py`).

Dla każdej oferty ze stanem „w grze” liczy od nowa kroki „tryb pracy” i zależne od niego „miasto” tym samym kodem co odsiew.
Gdy kryterium zostaje otwarte, używa wartości modelu zapisanych przy ofercie wcześniej (zasada dowodu `model_dowod`).
Oceny pozostałych kryteriów zostają bez zmian. Domyślnie tylko wypisuje wynik (numery ofert, bez nazw firm); z `--zapisz`
zapisuje przez `odsiew.wiersze.zapisz`, tą samą drogą co odsiew: odrzucenie z powodem i cytatem albo nowy `Triaż`,
powód i kryteria. Zapis czeka na wolną blokadę cyklu i pomija oferty, które właściciel albo potok już prowadzi.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from pathlib import Path

from automat import blokada, konfiguracja, kryteria, polityka_oceny, stan as st
from automat.polityka_stawki import ustawienia_mapy
from odsiew import po_odsiewie, skrypt_tryb, skrypt_tryb_pracodawcy as stp, skrypt_zapis, ustawienia as ust, wiersze
from odsiew import tryb_pracodawcy_zapis as tpz
from odsiew.model_krok import OTWARTE, ocena_z_pewnoscia
from odsiew.oferta_rekord import rekord_ujednolicony
from odsiew.opisy import pakiet
from odsiew.skrypt_ocena import ODPADA, wynik_kroku
from odsiew.skrypt_przebieg import W_GRZE, lista_weryfikacji, stan_po_kroku, weryfikuj
from odsiew.werdykt import DP_KRYTERIUM

KRYTERIA = (skrypt_tryb.TRYB, skrypt_tryb.MIASTO)
WOLNE_STANY = (st.NOWA, st.POMINIETA)  # w pozostałych stanach ofertę prowadzi właściciel albo potok


def _z_modelem(o, zapis, rekord):
    """[ocena skryptu] albo [ocena skryptu, ocena z zapisanych wartości modelu], gdy kryterium zostało otwarte."""
    model = zapis.get("model") or {}
    if o["decyzja"] not in OTWARTE or not model.get("wartosci") or o.get(stp.KLUCZ_SPORU):  # spór: pyta właściciel
        return [o]
    m = ocena_z_pewnoscia(o["kryterium"], model["wartosci"], rekord, model.get("pewnosc") or {})
    return [o, {**m, "krok": skrypt_zapis.KROK_MODELU}]


def nowe_oceny(tab, wiersz):
    """(oceny trybu i miasta policzone od nowa, tryb oferty ze skryptu, rekord); odrzucenie przez tryb kończy na trybie."""
    zapis, rekord = skrypt_zapis.odczytaj(wiersz), rekord_ujednolicony(wiersz, tab)
    tp = zapis.get(stp.KLUCZ_ZAPISU)
    dowody = tpz.dowody_wczesniejsze(wiersz, zapis) if tp else None
    o, tryb = skrypt_tryb.tryb_pracy(rekord, tryb_pracodawcy=tp, dowody=dowody)
    oceny = _z_modelem(*weryfikuj([o], lista_weryfikacji()), zapis, rekord)
    if oceny[-1]["decyzja"] != ODPADA:
        oceny += _z_modelem(skrypt_tryb.miasto(rekord, tryb), zapis, rekord)
    return oceny, tryb, rekord


def _wpis_w_grze(wiersz, zapis, wpis):
    """Uzupełnia wpis o `Triaż`, powód i kryteria; dopiski po powodzie (kanał, dubel) zostają."""
    if str(wiersz.get("Triaż") or "").strip() not in ("KANDYDAT", DP_KRYTERIUM):
        return wpis  # oferta nieoceniona wraca do modelu w następnym cyklu
    stary, powod = str(wiersz.get("Powód odsiewu") or ""), po_odsiewie.powod_odsiewu(zapis)
    poprzedni = po_odsiewie.powod_odsiewu(skrypt_zapis.odczytaj(wiersz))
    dopisek = stary[len(poprzedni):] if stary.startswith(poprzedni) else ""
    o = {**pakiet(wiersz), skrypt_zapis.POLE: wpis[skrypt_zapis.POLE]}
    lista = kryteria.zloz(
        o, ust.KANDYDAT, kryteria.parsuj_json(wiersz.get("Kryteria") or ""),
        mapa=polityka_oceny.ustawienia(ust.DANE)["kryteria_mapy"],
        stawka=ustawienia_mapy(o, ust.DANE, ust.DANE_CZUJKI),
    )
    wpis = {**wpis, "Triaż": po_odsiewie.triaz_po_odsiewie(zapis), "Powód odsiewu": powod + dopisek}
    return {**wpis, "Kryteria": kryteria.zapisz_json(lista)} if lista else wpis


def przelicz_wiersz(tab, wiersz):
    """Wynik przeliczenia oferty w grze: {id, przed, po, powod, portal, wpis}; `wpis` = None, gdy nic się nie zmienia."""
    if not skrypt_zapis.w_grze(wiersz):
        return None
    zapis = skrypt_zapis.odczytaj(wiersz)
    stare = zapis.get("odsiew", [])
    przed = skrypt_zapis.ocena_trybu(wiersz).get("decyzja", "")
    oceny, tryb, rekord = nowe_oceny(tab, wiersz)
    miejsce = next((i for i, o in enumerate(stare) if o["kryterium"] in KRYTERIA), len(stare))
    reszta = [o for o in stare[miejsce:] if o["kryterium"] not in KRYTERIA]
    nowy = {**zapis, "odsiew": [*stare[:miejsce], *oceny, *reszta], "tryb_oferty": tryb}
    if zapis.get(stp.KLUCZ_ZAPISU):
        nowy[stp.KLUCZ_DOWODOW] = tpz.dowody_wczesniejsze(wiersz, zapis)
    ostatnie = {o["kryterium"]: o for o in oceny}
    decyzja = wynik_kroku(ostatnie.values())
    ocena = ostatnie[skrypt_tryb.TRYB]
    wynik = {"id": wiersz["id"], "przed": przed, "po": ocena["decyzja"], "powod": ocena["powod"],
             "portal": rekord["tryb_z_portalu"], "wpis": None, "odpada": decyzja == ODPADA}
    if decyzja == ODPADA:
        odrzut = next(o for o in ostatnie.values() if o["decyzja"] == ODPADA)
        z_modelu = odrzut["krok"] == skrypt_zapis.KROK_MODELU
        nowy["status"] = stan_po_kroku(skrypt_zapis.NR_KROKU_MODELU if z_modelu else odrzut["krok"], ODPADA)
        wpis = skrypt_zapis.wpis_wyniku(wiersz, nowy)
        wynik["wpis"] = skrypt_zapis.odrzucenie(
            wpis, [odrzut], ust.DZIS, zrodlo="odsiew modelem" if z_modelu else "odsiew skryptem")
    elif _tresc(nowy["odsiew"]) != _tresc(stare):
        nowy["status"] = W_GRZE
        wynik["wpis"] = _wpis_w_grze(wiersz, nowy, skrypt_zapis.wpis_wyniku(wiersz, nowy))
    return wynik


def _tresc(oceny):
    """Ostatnia decyzja i powód trybu i miasta: tylko ich zmiana wymaga zapisu."""
    return {o["kryterium"]: (o["decyzja"], o["powod"]) for o in oceny if o["kryterium"] in KRYTERIA}


def zajete(kon):
    """Oferty prowadzone przez właściciela albo potok: {(tabela, wiersz)} ze stanem innym niż nowa i pominięta."""
    if not Path(kon["sciezki.stan_db"]).expanduser().is_file():
        return set()
    stan = st.Stan(kon["sciezki.stan_db"], tylko_odczyt=True)
    try:
        return {(tab, wiersz) for tab, wiersz, s in stan.db.execute("SELECT tab, wiersz, stan FROM aplikacje")
                if s not in WOLNE_STANY}
    finally:
        stan.zamknij()


def przelicz(pomijane=(), *, pisz=print):
    """Przelicza oferty w grze ze wszystkich tabel i zapisuje je przez `wiersze.zapisz`; zwraca wyniki z numerem tabeli."""
    wyniki, pominiete = [], 0
    for tab in ust.TABELE:
        zmiany = []
        for wiersz in wiersze.pobierz_pule(tab):
            if not (w := przelicz_wiersz(tab, wiersz)):
                continue
            if (tab, wiersz["id"]) in pomijane:
                pominiete += 1
                pisz(f"{tab}/{wiersz['id']} | pominięta: oferta jest już w pracy | {w['przed']} → {w['po']}")
                continue
            wyniki.append({**w, "tab": tab})
            if w["wpis"]:
                zmiany.append(w["wpis"])
            if w["przed"] != w["po"] or w["odpada"] or w["po"] in OTWARTE:
                pisz(f"{tab}/{w['id']} | portal: {w['portal'] or '—'} | {w['przed']} → {w['po']} | {w['powod']}")
        if zmiany:
            wiersze.zapisz(tab, zmiany, etap="tryb")
    pisz(f"\nOferty w grze: {len(wyniki)}, pominięte w pracy: {pominiete}, do zapisu: {sum(bool(w['wpis']) for w in wyniki)}")
    for (przed, po), ile in sorted(Counter((w["przed"], w["po"]) for w in wyniki).items()):
        pisz(f"  {przed} → {po}: {ile}")
    return wyniki


def main(argv=None) -> int:
    """Wejście z wiersza poleceń; kod 1, gdy przy zapisie trwa cykl."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="plik automat.toml (albo zmienna CV_MATCH_CONFIG)")
    ap.add_argument("--odsiew", help="plik odsiew.toml (domyślnie ze ścieżek konta)")
    ap.add_argument("--zapisz", action="store_true", help="zapisz wyniki do magazynu ofert")
    a = ap.parse_args(argv)
    kon = konfiguracja.wczytaj(a.config)
    plik = a.odsiew or os.environ.get(ust.ZMIENNA) or kon.dane.get("sciezki", {}).get("odsiew") or str(kon.katalog / "odsiew.toml")
    ust.wczytaj(plik, sciezka_automatu=a.config or os.environ.get("CV_MATCH_CONFIG"))
    zamek = None
    if a.zapisz:
        zamek = blokada.zajmij(Path(kon["sciezki.stan_db"]).expanduser().parent / "cykl.lock")
        if zamek is None:
            print("Trwa cykl. Uruchom zapis po jego zakończeniu.", file=sys.stderr)
            return 1
    try:
        wiersze.wyzeruj()
        wiersze.otworz(na_sucho=not a.zapisz)
        przelicz(zajete(kon))
        print("Zapisano." if a.zapisz else "To był podgląd. Zapis: --zapisz.")
        return 0
    finally:
        wiersze.wyzeruj()
        if zamek is not None:
            zamek.close()
