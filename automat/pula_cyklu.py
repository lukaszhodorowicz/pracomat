"""Pule cyklu: oferty bez triażu, ponowienia z okna `okno_dni` oraz oferty do kroku wymogów."""

from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path

from automat import ponow_triaz_wynik as wynik_mod, stan as st, wybor
from automat.magazyn import Magazyn
from odsiew import okno, tryb_pracy
from odsiew.nieocenione import nieoceniona
from odsiew.tryb_zapis import wymaga_ponowienia
from odsiew.wiersze import dawniej_uciety_opis


def _brak_sqlite(kon) -> bool:
    return (
        kon.dane["magazyn"] == "sqlite"
        and not Path(kon.dane["sqlite"]["plik"]).expanduser().is_file()
    )


def sa_dawniej_uciete_opisy(kon) -> bool:
    if _brak_sqlite(kon):
        return False
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        return any(dawniej_uciety_opis(r) for tab in kon.tabele for r in magazyn.wiersze_odsiewu(tab))
    finally:
        getattr(magazyn, "zamknij", lambda: None)()


def pula_do_triazu(kon, godziny: int) -> dict:
    """{tabela: {id}} ofert bez statusu aplikacji i bez triażu, pobranych w ostatnich `godziny` godzinach (okno „nowych”)."""
    if _brak_sqlite(kon):
        return {}
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        return {
            t: {
                r["id"]
                for r in magazyn.wiersze_odsiewu(t)
                if not (r.get("Triaż") or "").strip() and okno.w_oknie(r.get("Pobrano"), godziny)
            }
            for t in kon.tabele
        }
    finally:
        getattr(magazyn, "zamknij", lambda: None)()


def pula_pustego_triazu(kon, dni: int, godziny: int = 0, dzis: datetime.date | None = None) -> dict:
    """{tabela: {id}} ofert bez statusu aplikacji z pustym polem Triaż z okna `okno_dni` (spoza okna `godziny`)."""
    if dni <= 0 or _brak_sqlite(kon):
        return {}
    dzis = dzis or datetime.date.today()
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        return {
            t: {
                r["id"]
                for r in magazyn.wiersze_odsiewu(t)
                if not (r.get("Triaż") or "").strip()
                and (not godziny or not okno.w_oknie(r.get("Pobrano"), godziny))
                and wybor.w_oknie({"posted": r.get("Posted"), "pobrano": r.get("Pobrano")}, dni, dzis)
            }
            for t in kon.tabele
        }
    finally:
        getattr(magazyn, "zamknij", lambda: None)()


def pula_ponowien(kon, dni: int, limit: int, dzis: datetime.date | None = None) -> dict:
    """{tabela: {id}} ofert nieocenionych (bez werdyktu modelu) bez statusu aplikacji, z okna `okno_dni`, najnowsze pierwsze."""
    if limit <= 0 or _brak_sqlite(kon):
        return {}
    dzis = dzis or datetime.date.today()
    from automat.potok import wczytaj_kandydata

    kandydat = wczytaj_kandydata(kon) if hasattr(kon, "katalog") else {}
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        kandydaci = [
            (t, r)
            for t in kon.tabele
            for r in magazyn.wiersze_odsiewu(t)
            if wymaga_ponowienia(r, kandydat, ponow_nieocenione=True)
            and wybor.w_oknie(
                {"posted": r.get("Posted"), "pobrano": r.get("Pobrano")}, dni, dzis
            )
        ]
    finally:
        getattr(magazyn, "zamknij", lambda: None)()
    kandydaci.sort(
        key=lambda tr: wybor.klucz_sortu(
            {"posted": tr[1].get("Posted"), "pobrano": tr[1].get("Pobrano")}
        ),
        reverse=True,
    )
    wynik: dict = {t: set() for t in kon.tabele}
    for t, r in kandydaci[:limit]:
        wynik[t].add(r["id"])
    return wynik


def _przywrocone_przez_tryb(kon) -> set:
    """{(tabela, id)} ofert, którym ocena trybu przywróciła ocenę (stan NOWA z przeliczenia pytań o tryb)."""
    sciezka = Path(kon["sciezki.stan_db"]).expanduser()
    if not sciezka.is_file():
        return set()
    stan = st.Stan(sciezka, kon.poziom, tylko_odczyt=True)
    try:
        return {
            (a["tab"], a["wiersz"]) for a in stan.aplikacje(st.NOWA)
            if a["zrodlo"] == st.ZRODLO_PRZELICZENIA_TRYBU
        }
    except sqlite3.OperationalError as e:  # stan.db bez schematu (pierwszy bieg: na razie tylko dziennik cyklu)
        if "no such table" not in str(e):
            raise
        return set()
    finally:
        stan.zamknij()


def pula_wymogow_podzial(
    kon,
    godziny: int,
    dni: int | None = None,
    *,
    ponowione: dict | None = None,
    dzis: datetime.date | None = None,
) -> tuple[dict, dict]:
    """Zwraca `(nowe, wrocily)` dla kroku wymogów: okno 24 h oraz oferty z `okno_dni` bez procentu po odsiewie."""
    if _brak_sqlite(kon):
        return {}, {}
    okno_dni = int(kon.dane.get("okno_dni", 7)) if dni is None else int(dni)
    dzis = dzis or datetime.date.today()
    przywrocone = _przywrocone_przez_tryb(kon)
    nowe: dict = {t: set() for t in kon.tabele}
    wrocily: dict = {t: set() for t in kon.tabele}
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        for t in kon.tabele:
            pon_tab = (ponowione or {}).get(t) or ()
            for r in magazyn.wiersze_odsiewu(t):
                rid = r["id"]
                if okno.w_oknie(r.get("Pobrano"), godziny):
                    nowe[t].add(rid)
                elif (t, rid) in przywrocone:
                    wrocily[t].add(rid)
                elif (
                    okno_dni > 0
                    and wybor.w_oknie({"posted": r.get("Posted"), "pobrano": r.get("Pobrano")}, okno_dni, dzis)
                    and wynik_mod.gotowa_do_wymogow(r)
                    and (rid in pon_tab or True)
                ):
                    wrocily[t].add(rid)
    finally:
        getattr(magazyn, "zamknij", lambda: None)()
    return nowe, wrocily


def pula_wymogow(
    kon,
    godziny: int,
    dni: int | None = None,
    *,
    ponowione: dict | None = None,
    dzis: datetime.date | None = None,
) -> dict:
    """{tabela: {id}} ofert do kroku wymogów: okno „nowych”, przywrócone przez tryb i oferty z `okno_dni` bez procentu."""
    nowe, wrocily = pula_wymogow_podzial(kon, godziny, dni, ponowione=ponowione, dzis=dzis)
    if not nowe and not wrocily:
        return {}
    return {t: nowe.get(t, set()) | wrocily.get(t, set()) for t in kon.tabele}


def pula_po_pytaniu_o_tryb(tabele, stan, magazyn, tylko: set | None = None) -> dict:
    """Oferty przywrócone przez ocenę trybu, które nadal wymagają triażu profilowego (`tylko`: zbiór (tab, id) puli)."""
    przywrocone = {
        (a["tab"], a["wiersz"]) for a in stan.aplikacje(st.NOWA)
        if a["zrodlo"] == st.ZRODLO_PRZELICZENIA_TRYBU and (tylko is None or (a["tab"], a["wiersz"]) in tylko)
    }
    wynik = {}
    for tab in {tab for tab, _ in przywrocone} & set(tabele):
        for r in magazyn.wiersze_odsiewu(tab):
            if (
                (tab, r["id"]) in przywrocone
                and (not r.get("Triaż") or nieoceniona(r.get("Triaż"), r.get("Powód odsiewu")))
                and tryb_pracy.odczytaj(r).get("werdykt") == tryb_pracy.PASUJE
            ):
                wynik.setdefault(tab, []).append(r["id"])
    return wynik
