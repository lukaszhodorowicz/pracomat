"""Punkt wejścia automatu: polecenia `wybierz`, `strona`, `serwuj`, `potok`, `napisz` oraz opcja `--na-sucho`.

`potok [--oferta tab/wiersz]` prowadzi oferty WYBRANA przez potok CV (poziom 2 i wyżej, jeden bieg
naraz); `napisz tab/wiersz [--zrodlo …]` ustawia ofertę na WYBRANA (także ponowienie po ZATRZYMANA).

`--na-sucho`: magazyn tylko do odczytu, stan.db bez zapisu, wynik na ekran (strona: plik HTML).
Użycie: python3 automat/uruchom.py wybierz --config automat.toml [--na-sucho]
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):  # uruchomienie jako skrypt: python3 automat/uruchom.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automat import dane as dane_mod, dubel, konfiguracja, limit_konta, odlozone, strona, teczka, wybor, wybor_trybu, wybor_wziete
from automat import stan as st
from automat.magazyn import BladMagazynu, Magazyn


def wejscie(kon, magazyn, stan: st.Stan, dzien: datetime.date, wziete: dict | None = None) -> tuple[list, dict]:
    """(oferty, pozostałe argumenty) `wybor.wybierz` z magazynu ofert, stan.db i teczek. `wziete` to oferty przekazane do pisania w tym cyklu.

    Wybór widzi je tak, jakby pisanie jeszcze nie ruszyło, więc reszta ofert dostaje te same powody co w biegu po kolei.
    """
    wziete = wziete or {}
    oferty, wyslane = wybor_wziete.dolacz(magazyn.kandydaci(), wziete), magazyn.wyslane()
    spis = teczka.spis(Path(kon["sciezki.wyniki"]).expanduser())
    if wziete:
        stan = wybor_wziete.StanSprzedPisania(stan, wziete)
        spis = {kat: znak for kat, znak in spis.items() if (znak.get("tab"), znak.get("wiersz")) not in wziete}
    rejestr = dubel.rejestr_z_konfiguracji(stan, kon, spis=spis)
    teczki_powtorek = {kat for kat, znak in spis.items() if rejestr.teczka_powtorki_przed_kanalem(kat, znak)}
    powtorki = {(spis[kat]["tab"], spis[kat]["wiersz"]) for kat in teczki_powtorek}
    katalogi = sorted(
        kat.name for kat in spis
        if not kat.name.startswith(".")
        and not wybor_trybu.teczka_pytania(kat)
        and kat not in teczki_powtorek
    )
    zuzyte = wybor.ile_dzis(wyslane, katalogi, stan.wziete_dzis(dzien.isoformat(), pomin=powtorki), dzien)
    odlozone_klucze = {klucz for klucz, odlozona in odlozone.wpisy(stan).items() if odlozona}
    oferty = [o for o in oferty if (o["tab"], o["id"]) not in odlozone_klucze]
    return oferty, {
        "wyslane": wyslane, "katalogi": katalogi, "kon": kon, "stany": stan.stany(), "dzis": dzien,
        "zuzyte_dzis": zuzyte, "rejestr": rejestr, "wziete": frozenset(wziete),
    }


def policz(kon, magazyn, stan: st.Stan, dzien: datetime.date, wziete: dict | None = None) -> dict:
    """Czyta magazyn ofert i katalogi, składa wynik wyboru na dzień kolejki `dzien`."""
    oferty, reszta = wejscie(kon, magazyn, stan, dzien, wziete)
    return wybor.wybierz(oferty, **reszta)


def zapisz_wynik(stan: st.Stan, wynik: dict, *, kon=None, magazyn=None, wziete=()) -> None:
    """Zapisuje kolejkę jako NOWA, pominięte jako POMINIETA_AUTOMAT (z powodem) i cały bieg dla strony.

    Oferty z `wziete` mają już stan z pisania w trakcie cyklu i zostają przy nim.
    """
    kolejka = [o for o in wynik["kolejka"] if (o["tab"], o["id"]) not in wziete]
    for o in kolejka:
        stan.przejdz(o["tab"], o["id"], st.NOWA, "automat", "", o)
    for o in wynik["pominiete"]:
        tab, wiersz = o["tab"], o["id"]
        if stan.stan_wiersza(tab, wiersz) in (st.NOWA, st.POMINIETA):
            stan.przejdz(tab, wiersz, st.POMINIETA, "automat", o["powod"], o)
    if stan.poziom >= 2:
        _wybor_automatu(stan, {**wynik, "kolejka": kolejka}, kon, magazyn)
    stan.zapisz_bieg(wynik)
    stan.dziennik(
        "bieg", powod=json.dumps(wynik["liczby"], ensure_ascii=False), zrodlo="automat"
    )


def _wybor_automatu(stan: st.Stan, wynik: dict, kon, magazyn) -> None:
    dzis = datetime.date.fromisoformat(wynik["data"])
    wyniki = getattr(stan, "wyniki", None)
    odlozone_oferty = odlozone.wpisy(stan)
    if wyniki:
        for o in wynik["do_potwierdzenia"]:
            if odlozone_oferty.get((o["tab"], o["id"])):
                continue
            if wybor_trybu.pyta_automat(o) and not o.get("status") and stan.stan_wiersza(o["tab"], o["id"]) in (st.NOWA, st.POMINIETA):
                wybor_trybu.zatrzymaj(kon, magazyn, stan, wyniki, o, "automat", dzis=dzis)
    for o in wynik["kolejka"]:
        tab, wiersz = o["tab"], o["id"]
        if odlozone_oferty.get((tab, wiersz)) or not stan.mozna(tab, wiersz, st.WYBRANA):
            continue
        if wyniki and wybor_trybu.zatrzymaj(kon, magazyn, stan, wyniki, o, "automat", dzis=dzis):
            continue
        if o.get("triaz") != wybor_trybu.TRIAZ:
            stan.przejdz(tab, wiersz, st.WYBRANA, "automat", f"kolejka dnia (poziom {stan.poziom})", o)


def wypisz(wynik: dict) -> None:
    """Wydruk kolejki i liczb kontrolnych: suma kolejki i pominiętych równa się liczbie wierszy w oknie."""
    l = wynik["liczby"]
    print(f"=== KOLEJKA NA DZIEŃ {wynik['data']} ({len(wynik['kolejka'])}) ===")
    for nr, o in enumerate(wynik["kolejka"], 1):
        print(
            f"{nr:>3}. [{o['tab']}/{o['id']}] {o['ocena']:>3.0f}% | {o['data']} | {o['tytul'][:50]:<50} | "
            f"{o['firma'][:24]:<24} | {o['grupa']} | {o['etykieta']}"
        )
    print(f"\n=== POMINIĘTE ({len(wynik['pominiete'])}), po jednym powodzie ===")
    for powod, n in Counter(
        re_powod(p["powod"]) for p in wynik["pominiete"]
    ).most_common():
        print(f"  {n:>4}  {powod}")
    for m in wynik["masowi"]:
        print(f"  masowy nadawca: {m['firma']} ({m['liczba']} ofert w oknie)")
    print(f"\n=== LICZBY ===\n  wierszy bez statusu: {l['bez_statusu']}")
    print(
        f"  kandydaci w oknie {wynik['liczby']['kandydaci_w_oknie']} = kolejka {l['kolejka']} + pominięte {l['pominiete']}"
        f" -> {'ZGODNE' if l['kolejka'] + l['pominiete'] == l['kandydaci_w_oknie'] else 'ROZJAZD'}"
    )
    print(
        f"  kandydaci poza oknem: {l['kandydaci_poza_oknem']} | DO_POTWIERDZENIA w oknie: "
        f"{l['do_potwierdzenia_w_oknie']}, poza oknem: {l['do_potwierdzenia_poza_oknem']} | inne triaże: {l['inne_triaze']}"
    )


def re_powod(powod: str) -> str:
    """Powód bez zmiennej części (nazwa firmy, liczby po dwukropku), do zliczania."""
    return powod.split("(")[0].strip().rstrip(":")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("polecenie", choices=["wybierz", "strona", "serwuj", "potok", "napisz"])
    ap.add_argument("oferta_cel", nargs="?", metavar="TAB/WIERSZ", help="oferta dla `napisz`")
    ap.add_argument("--oferta", metavar="TAB/WIERSZ", help="potok tylko dla tej oferty")
    ap.add_argument("--czekaj", type=int, default=0, metavar="SEKUNDY",
                    help="potok: tyle sekund czekaj na zwolnienie blokady, gdy trwa inny bieg (domyślnie 0)")
    ap.add_argument("--zrodlo", default="polecenie", help="źródło wpisu dla `napisz` (do dziennika)")
    ap.add_argument(
        "--config",
        help=f"ścieżka do automat.toml (albo zmienna {konfiguracja.ZMIENNA})",
    )
    ap.add_argument(
        "--na-sucho", action="store_true", help="bez zapisu do magazynu ofert i stan.db"
    )
    ap.add_argument("--wyjscie", help="plik HTML dla polecenia `strona`")
    ap.add_argument(
        "--na-dzien",
        type=datetime.date.fromisoformat,
        metavar="RRRR-MM-DD",
        help="dzień kolejki (domyślnie: dziś przed `przelom_dnia`, jutro od tej godziny)",
    )
    ap.add_argument("--wziete-w-cyklu", metavar="PLIK", help=argparse.SUPPRESS)  # podaje cykl: oferty oddane do pisania przed końcem ocen
    a = ap.parse_args(argv)
    try:
        kon = konfiguracja.wczytaj(a.config)
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    limit_konta.ustaw_baze(kon)  # termin limitu konta modelu z cyklu obowiązuje też potok i „Pisz CV”
    dzien = wybor.dzien_kolejki(kon, na_dzien=a.na_dzien)
    magazyn = Magazyn(kon, tylko_odczyt=a.na_sucho)
    stan = st.Stan(
        kon["sciezki.stan_db"],
        kon.poziom,
        tylko_odczyt=a.na_sucho,
        wyniki=kon["sciezki.wyniki"],
        dane=dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"]),
    )
    powody = kon.dane.get("powody_odrzutu") or strona.POWODY_ODRZUTU
    try:
        if a.polecenie in ("potok", "napisz"):
            from automat.uruchom_potok import polecenie  # noqa: PLC0415 — ładuje bramę modelu tylko tutaj

            return polecenie(a, kon, magazyn, stan)
        if a.polecenie == "serwuj":
            from automat.serwer_strony import zrob_serwer

            print(f"strona słucha na {kon['strona.bind']}:{kon['strona.port']}")
            zrob_serwer(kon, magazyn, a.na_sucho).serve_forever()
            return 0
        if a.polecenie == "wybierz" or a.na_sucho:
            if not a.na_sucho:
                from automat.strona_widok import Widok

                odlozone.automatycznie(Widok(kon, stan, ""))
            wziete = wybor_wziete.odczytaj(a.wziete_w_cyklu)
            wynik = policz(kon, magazyn, stan, dzien, wziete)
            if a.polecenie == "wybierz":
                wypisz(wynik)
                if not a.na_sucho:
                    zapisz_wynik(stan, wynik, kon=kon, magazyn=magazyn, wziete=wziete)
                return 0
            bieg = {
                "czas": st.teraz(),
                "poziom": kon.poziom,
                "wynik": wynik,
                "bledy": "",
            }
        else:
            bieg = stan.ostatni_bieg()
        from automat import strona_teczki  # noqa: PLC0415

        zn = strona.znacznik(kon["strona.token"])
        html = strona.zloz(
            bieg,
            stan.stany(),
            stan.aplikacje(st.WYBRANA),
            zn,
            aktywna=not a.na_sucho,
            powody_odrzutu=powody,
            fazy2=strona_teczki.zloz(stan, kon["sciezki.wyniki"], zn, not a.na_sucho, powody, kon.poziom),
        )
        domyslny = (
            Path(tempfile.gettempdir())
            if a.na_sucho
            else Path(kon["sciezki.stan_db"]).expanduser().parent
        )
        plik = Path(a.wyjscie) if a.wyjscie else domyslny / "strona.html"
        plik.parent.mkdir(parents=True, exist_ok=True)
        plik.write_text(html, encoding="utf-8")
        print(f"strona zapisana: {plik} ({os.path.getsize(plik)} bajtów)")
        return 0
    except BladMagazynu as e:
        print(f"BŁĄD MAGAZYNU: {e}", file=sys.stderr)
        if not a.na_sucho:
            ostatni = stan.ostatni_bieg()
            stan.zapisz_bieg(
                ostatni["wynik"]
                if ostatni
                else {
                    "kolejka": [],
                    "pominiete": [],
                    "do_potwierdzenia": [],
                    "data": "",
                    "liczby": {"powody": {}},
                },
                bledy=str(e),
            )
        return 1
    finally:
        stan.zamknij()


if __name__ == "__main__":
    sys.exit(main())
