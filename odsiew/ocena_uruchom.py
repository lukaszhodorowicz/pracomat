"""Osobny, wznawialny bieg oceny wymogów ofert, które przeszły odsiew."""

import argparse
import datetime
import json
import os
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

from automat import baza_koszyki, baza_koszyki_katalog, bezpiecznik, konfiguracja, polityka_oceny, pula_cyklu, slad, wybor
from automat.baza_akcje import dane_kandydata
from automat.dopasowanie_wymogow import BladOceny
from automat.magazyn import BladMagazynu, Magazyn
from automat.ocena_wymogow_zadanie import zapisz_koszyki
from automat.ustawienia_schemat import sciezki_plikow
from odsiew import dopasowanie_magazyn as zapis, kopie, kopie_wyniki, log, okno
from odsiew import duble, ocena_koszyki_sync as koszyki_sync, ocena_uruchom_ponowne as ponowne_mod, ocena_wymogow, wymogi_magazyn
from odsiew.ocena_wymogow_drugie import indeks_zdan_z_katalogu
from odsiew.ustawienia import brama_modelu
from odsiew.wymogi_wynik import jako_lista

BladModelu = brama_modelu.BladModelu


def _konfiguracja(a):
    odsiew = a.config or os.environ.get("CV_MATCH_ODSIEW")
    automat = a.config_automatu or os.environ.get("CV_MATCH_CONFIG")
    if not automat and odsiew:
        automat = str(Path(odsiew).expanduser().with_name("automat.toml"))
    kon = konfiguracja.wczytaj(automat)
    plik = Path(odsiew).expanduser() if odsiew else sciezki_plikow(kon)["O"]
    with plik.open("rb") as f:
        dane = tomllib.load(f)
    return kon, dane_kandydata(kon), dane, plik


def _koszyki(dane, katalog):
    zatwierdzenie = baza_koszyki.odczytaj(dane / "koszyki" / "katalog.json")
    if not baza_koszyki_katalog.zatwierdzony(zatwierdzenie):
        raise ValueError("katalog.json: katalog koszyków czeka na zatwierdzenie")
    zapisane, _ = baza_koszyki.migawka(dane / "koszyki")
    klucze_zdan = {int(z["nr"]): str(z.get("klucz") or z["nr"]) for z in zapisane}
    spis, koszyki, wersja = baza_koszyki.dla_oceny(dane, z_wersja=True)
    if not koszyki:
        raise ValueError("koszyki.json: brak koszyków do oceny")
    mapa = {k["koszyk"]: k["zdania"] for k in koszyki}
    return zapisz_koszyki(katalog, {"katalog": spis, "koszyki": mapa}, skrot_zdan=wersja), wersja, klucze_zdan


def _klucze(w):
    return {"firma": w.get("Company"), "tytul": w.get("Job Title"),
            "job_id": w.get("Job ID"), "url": w.get("Job URL"), "opis": w.get("Job Description")}


def _ma_dopisek(w):
    return duble.DOPISEK_DUBLA in str(w.get("Ocena wstępna") or "")


def _policz(
    tab, w, wzorce, katalog, koszyki, wersja, model, brama, punktacja, *,
    klucze_zdan=None, drugie=True, hash_ustawien_oceny="",
):
    wymogi = jako_lista(wymogi_magazyn.odczytaj(w))
    if not wymogi:
        wynik = zapis.wynik_oceny(wymogi, {}, wersja, model, hash_ustawien_oceny=hash_ustawien_oceny)
        return wynik, zapis.tekst_oceny(wynik), ""
    wzorzec = (
        wzorce.znajdz(
            tab, w["id"], **_klucze(w), hash_wymogow=zapis.skrot(wymogi),
            wersja_koszykow=wersja, model=model, hash_ustawien_oceny=hash_ustawien_oceny,
        )
        if wzorce is not None else None
    )
    if wzorzec:
        zrodlo_nr = str((wzorzec.dopasowanie or {}).get("skopiowano_z") or wzorzec.napis)
        wynik = {**wzorzec.dopasowanie, "skopiowano_z": zrodlo_nr}
        return wynik, zapis.tekst_oceny(wynik, zrodlo_nr), zrodlo_nr
    try:
        ocena = ocena_wymogow.ocen(
            wymogi, koszyki, katalog, model,
            klucze_zdan=klucze_zdan, drugie_sprawdzenie=drugie,
            brama=brama, **punktacja)
        wynik = zapis.wynik_oceny(wymogi, ocena, wersja, model, hash_ustawien_oceny=hash_ustawien_oceny)
    except BladOceny as e:
        wynik = zapis.wynik_oceny(wymogi, {}, wersja, model, blad=e, hash_ustawien_oceny=hash_ustawien_oceny)
    return wynik, zapis.tekst_oceny(wynik), ""


def _wykonaj(
    mag, cele, wzorce, kon, katalog, koszyki, wersja, model, brama, punktacja, *,
    klucze_zdan=None, drugie=True, stan_db=None,
):
    liczby = {"zapisane": 0, "ocenione": 0, "bez_procentu": 0, "bledy_oceny": 0, "duble": 0}
    z_kopii: list[str] = []
    hash_ust = kopie.sygnatura_oceny(wersja, model, punktacja, drugie=drugie)["hash_ustawien_oceny"]
    for i, (tab, w) in enumerate(cele):
        powod = bezpiecznik.sprawdz(kon.dane.get("potok", konfiguracja.POTOK_DOMYSLNE))
        if powod:
            return dict(liczby, status="pominiety", pozostalo=len(cele) - i, powod=powod, z_kopii_zrodla=z_kopii)
        kl = kopie.klucz_kopii(w) if wzorce is not None else ""
        with kopie.KOORDYNATOR.rezerwuj("ocena", kl):
            try:
                with slad.oferta(tab, w["id"], w.get("Company", "")):
                    wynik, tekst, zrodlo_k = _policz(
                        tab, w, wzorce, katalog, koszyki, wersja, model, brama, punktacja,
                        klucze_zdan=klucze_zdan, drugie=drugie, hash_ustawien_oceny=hash_ust,
                    )
            except BladModelu as e:
                return dict(liczby, status="blad", pozostalo=len(cele) - i, powod=str(e), z_kopii_zrodla=z_kopii)
            powod_w = kopie.dopisz_komunikat_kopii(w.get("Powód odsiewu") or "", zrodlo_k) if zrodlo_k else (
                kopie.usun_komunikat_kopii(w.get("Powód odsiewu") or "")
                if (wzorce is None and not kopie.ma_skopiowany_odsiew(w))
                else w.get("Powód odsiewu")
            )
            wpis = {"id": w["id"], **zapis.wpis(wynik, tekst, powod_w)}
            if mag.zapisz_odsiew(tab, [wpis]):
                continue
            liczby["zapisane"] += 1
            liczby["ocenione"] += int(wynik["stan"] == "ok")
            liczby["bez_procentu"] += int(wynik["stan"] != "ok")
            liczby["bledy_oceny"] += int(wynik["stan"] == "blad_oceny")
            if zrodlo_k:
                liczby["duble"] += 1
                z_kopii.append(zrodlo_k)
                log(f"[ocena] {kopie.numer_oferty(tab, w['id'])} — {kopie.komunikat_kopii(zrodlo_k)}")
                kopie_wyniki.zapisz_historie_kopii(stan_db, tab, w["id"], zrodlo_k, "ocena")
            elif wzorce is not None and wynik["stan"] in ("ok", "brak_procentu"):
                wzorce.dodaj(tab, w["id"], ocena_txt=tekst, dopasowanie=wynik, **_klucze(w))
    return dict(liczby, status="ok", z_kopii_zrodla=z_kopii)


def _wskazane(a):
    if not a.tylko_id:
        return None
    with a.tylko_id.open(encoding="utf-8") as f:
        return {int(tab): {int(i) for i in ids} for tab, ids in json.load(f).items()}


def _cele(wiersze, wskazane, *, okno_dni=0, godziny=24, przywrocone=(), dzis=None, bez_kopii: bool = False):
    dzis = dzis or datetime.date.today()
    wynik = []
    for tab, rekordy in wiersze.items():
        for w in zapis.do_oceny(rekordy, bez_kopii=bez_kopii):
            if wskazane is not None:
                if w["id"] not in wskazane.get(tab, ()):
                    continue
            elif okno_dni > 0:
                if not (
                    okno.w_oknie(w.get("Pobrano"), godziny)
                    or (tab, w["id"]) in przywrocone
                    or wybor.w_oknie({"posted": w.get("Posted"), "pobrano": w.get("Pobrano")}, okno_dni, dzis)
                ):
                    continue
            wynik.append((tab, w))
    return wynik


def _bieg(a, kon, dane, ustawienia, plik, brama, *, brama_koszyki=None):
    # Odczyt puli nie uruchamia migracji. SQLite dokłada kolumnę przy pierwszym zapisie.
    mag = Magazyn(kon, tylko_odczyt=True)
    try:
        wiersze = {tab: mag.wiersze_odsiewu(tab) for tab in kon.tabele}
        wiersze_wzorcow = {tab: kopie_wyniki.wiersze_tabeli_kopii(mag, tab) for tab in kon.tabele}
    finally:
        if hasattr(mag, "zamknij"):
            mag.zamknij()
    wskazane = _wskazane(a)
    okno_dni = getattr(a, "okno_dni", 0) or 0
    okno_godzin = getattr(a, "okno_godzin", 24) or 24
    przywrocone = pula_cyklu._przywrocone_przez_tryb(kon) if (okno_dni > 0 and wskazane is None) else ()
    bez_kopii = bool(getattr(a, "bez_kopii", False))
    cele = _cele(wiersze, wskazane, okno_dni=okno_dni, godziny=okno_godzin, przywrocone=przywrocone, bez_kopii=bez_kopii)
    uzywaj_dubli = (not bez_kopii) and polityka_oceny.ustawienia(ustawienia)["uzyj_oceny_dubla"]
    if uzywaj_dubli:
        # Najpierw oceń potencjalne wzorce, żeby istniejący dopisek mógł dostać kopię już w tym biegu.
        cele.sort(key=lambda t: _ma_dopisek(t[1]))
    cele = cele[:a.limit or None]
    podzial = {}
    if okno_dni > 0 and wskazane is None:
        ile_nowych = sum(1 for _, w in cele if okno.w_oknie(w.get("Pobrano"), okno_godzin))
        podzial = {"nowe": ile_nowych, "wrocily": len(cele) - ile_nowych}
    if a.na_sucho:
        zdania_do_dopisania, oferty_do_ponowienia = koszyki_sync.podglad_na_sucho(
            dane, wiersze, kon,
            wskazane=wskazane, limit=a.limit, bez_drugiego=a.bez_drugiego, liczba_celow=len(cele),
        )
        for tab, w in cele:
            print(f"{tab}/{w['id']}  {w.get('Job Title') or ''}")
        print(f"Oferty do oceny: {len(cele)}")
        print(f"Zdania czekające na dopisanie do koszyków: {zdania_do_dopisania}")
        print(f"Oferty do drugiego sprawdzenia: {oferty_do_ponowienia}")
        return {
            "status": "na_sucho",
            "oferty": len(cele),
            "zdania_do_dopisania": zdania_do_dopisania,
            "oferty_do_ponowienia": oferty_do_ponowienia,
            **podzial,
        }

    pola_sync = koszyki_sync.pola_wyniku(koszyki_sync.wyrownaj(kon, dane, brama=brama_koszyki))
    with TemporaryDirectory(prefix="koszyki-oceny-") as katalog:
        koszyki, wersja, klucze_zdan = _koszyki(dane, katalog)
        drugie = not a.bez_drugiego
        ponowne = (
            []
            if not drugie
            else ponowne_mod.do_ponowienia(wiersze, wersja, kon, wskazane=wskazane)
        )
        if a.limit:
            ponowne = ponowne[: max(0, a.limit - len(cele))]
        puste = {
            "status": "ok", "zapisane": 0, "ocenione": 0, "bez_procentu": 0, "bledy_oceny": 0, "duble": 0,
            "ponowione_oferty": 0, "poprawione_oferty": 0, "poprawione_wymogi": 0, **podzial, **pola_sync,
        }
        if not cele and not ponowne:
            return puste
        brama_modelu.skonfiguruj_z_plikow(ustawienia, plik.parent, sciezka_automatu=kon.plik)
        model = brama_modelu.USTAWIENIA["ocena_wymogow"]
        wzorce = duble.wczytaj(wiersze_wzorcow, wiersze_wzorcow.__getitem__, dane=ustawienia) if uzywaj_dubli else None
        mag = Magazyn(kon)
        try:
            with slad.bieg("ocena_wymogow", ustawienia=kon.dane.get("langfuse")):
                punktacja = polityka_oceny.punktacja_wymogow(ustawienia)
                wynik = _wykonaj(
                    mag, cele, wzorce, kon, katalog, koszyki, wersja, model, brama, punktacja,
                    klucze_zdan=klucze_zdan, drugie=drugie, stan_db=kopie_wyniki.sciezka_stan_db(kon),
                )
                wynik.update(podzial)
                wynik.update(pola_sync)
                wynik.setdefault("ponowione_oferty", 0)
                wynik.setdefault("poprawione_oferty", 0)
                wynik.setdefault("poprawione_wymogi", 0)
                if wynik["status"] == "ok" and ponowne:
                    indeks_zdan = indeks_zdan_z_katalogu(koszyki, katalog, klucze_zdan=klucze_zdan)
                    wyn_pon = ponowne_mod.wykonaj_ponowne(
                        mag, ponowne, kon, indeks_zdan, wersja, model, brama, punktacja
                    )
                    wynik.update(
                        ponowione_oferty=wyn_pon["ponowione_oferty"],
                        poprawione_oferty=wyn_pon["poprawione_oferty"],
                        poprawione_wymogi=wyn_pon["poprawione_wymogi"],
                    )
                    if wyn_pon["status"] != "ok":
                        wynik["status"] = wyn_pon["status"]
                        wynik["powod"] = wyn_pon.get("powod", "")
                        wynik["pozostalo"] = wyn_pon.get("pozostalo", 0)
                return wynik
        finally:
            if hasattr(mag, "zamknij"):
                mag.zamknij()


def uruchom(argumenty=None, *, brama=None, brama_koszyki=None):
    """Przetwarza argumenty CLI i zwraca status biegu wraz z licznikami."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config")
    parser.add_argument("--config-automatu")
    parser.add_argument("--tylko-id", type=Path)
    parser.add_argument("--na-sucho", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--okno-dni", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--okno-godzin", type=int, default=24, help=argparse.SUPPRESS)
    parser.add_argument("--bez-drugiego", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--bez-kopii", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--wynik-json", type=Path, help=argparse.SUPPRESS)
    a = parser.parse_args(argumenty)
    if a.limit < 0:
        parser.error("--limit musi być nieujemny")
    try:
        wynik = _bieg(a, *_konfiguracja(a), brama, brama_koszyki=brama_koszyki)
    except (OSError, ValueError, KeyError, konfiguracja.BladKonfiguracji, BladMagazynu, SystemExit) as e:
        wynik = {"status": "blad", "powod": str(e)}
    if a.wynik_json:
        a.wynik_json.write_text(json.dumps(wynik, ensure_ascii=False), encoding="utf-8")
    return wynik


def main(argv=None):
    wynik = uruchom(argv)
    print(json.dumps(wynik, ensure_ascii=False))
    return 1 if wynik["status"] == "blad" else 3 if wynik["status"] == "ostrzezenie" else 0


if __name__ == "__main__":
    sys.exit(main())
