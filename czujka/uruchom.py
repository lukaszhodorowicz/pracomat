"""Jedno polecenie czujki: zbiera oferty z włączonych portali, pomija znane magazynowi i dopisuje nowe.

    python3 -m czujka.uruchom --config czujka.toml --na-sucho     # wypisuje pobrane i nowe per portal, niczego nie zapisuje
    python3 -m czujka.uruchom --config czujka.toml                # zapis nowych do magazynu, stan, powiadomienie
    python3 -m czujka.uruchom --config czujka.toml --portal pracuj --portal himalayas

LinkedIn idzie w jednym wątku (w nim `zapytan_naraz` wątków puli zapytań, kolejność rund), a pozostałe portale w drugim (jeden po drugim);
każdy wątek ma własnego klienta `Http`, limit czasu i pośrednika. Zapis do magazynu następuje na bieżąco po każdym
portalu i po każdej grupie fraz LinkedIna (po przejściu bezpiecznika grupy), a znacznik frazy w `czujka-stan.json` dopiero po
udanym zapisie jej ofert.
Kody wyjścia: 0 bieg pełny, 1 błąd konfiguracji lub magazynu, 2 blokada albo błąd zapytań w którymś portalu, 3 bezpiecznik
parsera (zapis tej grupy wstrzymany). Wspólny filtr agregatorów liczy dedup (tytuł + firma) w kolejności z konfiguracji.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import tomllib
from pathlib import Path

from automat import slad, slownik_portali_cykl
from automat.magazyn import BladMagazynu, Magazyn
from automat.polityka_oceny import wczytaj_dane_konta
from automat.polityka_stawki import normalizacja
from czujka import bieg_rownolegly, powiadomienie, stan as modul_stanu, zapis
from czujka.bieg_rownolegly import budzet_biegu
from czujka.http import Http
from czujka.konfiguracja import BladKonfiguracji, sciezka_pliku, wczytaj
from czujka.kontekst import Kontekst
from czujka.oferta import klucz
from czujka.zrodla import AGREGATORY, PORTALE
from odsiew.wycofane_progi import pomin_limity_tekstu


def zbierz_portale(
    ust,
    znane,
    stan: dict,
    teraz: dt.datetime,
    http: Http,
    *,
    limit_linkedin_s: float | None = None,
    limit_calosci_s: float | None = None,
    sesja: zapis.SesjaZapisu | None = None,
    fabryka_http=None,
) -> list:
    """Uruchamia LinkedIn w jednym wątku i pozostałe portale w drugim; korzysta z bieżącej mapy `PORTALE`."""
    return bieg_rownolegly.zbierz_portale(
        ust, znane, stan, teraz, http,
        portale=PORTALE,
        kolejnosc_zrodel=ust.kolejnosc_zrodel,
        klucze_duplikatu=ust.klucze_duplikatu,
        limit_linkedin_s=limit_linkedin_s,
        limit_calosci_s=limit_calosci_s,
        sesja=sesja,
        fabryka_http=fabryka_http,
    )


def otworz_magazyn(ust, tylko_odczyt: bool):
    """Magazyn i znane klucze; brak pliku SQLite przy pierwszym biegu to pusty zbiór (zapis założy plik)."""
    magazyn = Magazyn(ust.kon_magazynu(), tylko_odczyt=tylko_odczyt)
    if ust.magazyn["typ"] == "sqlite" and not Path(ust.magazyn["plik"]).expanduser().is_file():
        print(f"UWAGA: brak pliku magazynu {ust.magazyn['plik']}: traktuję jako pusty (import z Baserow: bin/import-z-baserow.py)")
        return magazyn, set()
    return magazyn, set(magazyn.znane_klucze())


def wypisz(wyniki: list, http: Http) -> None:
    for w in wyniki:
        odrzucone = ", ".join(f"{p}={n}" for p, n in sorted(w.odrzucone.items(), key=lambda x: -x[1])[:6])
        print(f"{w.portal:17} pobrane={w.pobrane:4} po_filtrach={len(w.oferty):4} nowe={len(w.nowe):3}"
              + ("  PRZERWANY" if w.przerwany else "") + ("  WSTRZYMANY" if w.wstrzymany else ""))
        if getattr(w, "podsumowanie", ""):
            print(f"{'':17} {w.podsumowanie}")
        if odrzucone:
            print(f"{'':17} odrzucone: {odrzucone}")
        for b in w.bledy[:3]:
            print(f"{'':17} BŁĄD: {b}")
        for o in w.nowe[:5]:
            print(f"{'':17} + {o['tytul'][:60]} | {o['firma'][:30]} | {o['job_id'] or o['url'][-40:]}")
    razem = sum(len(w.nowe) for w in wyniki)
    print(f"RAZEM nowych: {razem}  zapytań={http.licznik['zapytania']} błędów_http={http.licznik['bledy_http']} blokad={http.licznik['blokady']}")


def liczby_portali(wyniki: list) -> list:
    """Liczby każdego portalu w biegu do `--portale-json`; kolejność jak w konfiguracji."""
    return [
        {"portal": w.portal, "tabela": w.tabela, "pobrane": w.pobrane, "po_filtrach": len(w.oferty), "nowe": len(w.nowe),
         "zapytania": w.zapytania, "bledy_http": w.bledy_http, "blokady": w.blokady, "przerwany": bool(w.przerwany),
         "wstrzymany": bool(w.wstrzymany), "bledy": [str(b)[:200] for b in w.bledy[:3]], "odrzucone": dict(w.odrzucone),
         "podsumowanie": getattr(w, "podsumowanie", ""), "zatrzymany": getattr(w, "zatrzymany", "")}
        for w in wyniki
    ]


def main(argv=None, teraz: dt.datetime | None = None, http: Http | None = None, *, fabryka_http=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="czujka.toml (albo zmienna CV_CZUJKA_CONFIG)")
    ap.add_argument("--na-sucho", action="store_true", help="nic nie zapisuj (magazyn otwarty tylko do odczytu, bez stanu)")
    ap.add_argument("--portal", action="append", default=[], help="tylko ten portal (można powtórzyć)")
    ap.add_argument("--wynik-json", help="zapisz nowe oferty biegu do pliku JSON")
    ap.add_argument("--portale-json", help="zapisz liczby każdego portalu (pobrane, nowe, zapytania, błędy HTTP, blokady) do pliku JSON")
    ap.add_argument("--limit-linkedin-s", type=float, default=None, help="limit czasu LinkedIna w biegu (s); brak = bez limitu")
    ap.add_argument("--limit-calosci-s", type=float, default=None, help="limit czasu całego pobierania (s); brak = bez limitu")
    a = ap.parse_args(argv)
    try:
        for flaga, wart in (("--limit-linkedin-s", a.limit_linkedin_s), ("--limit-calosci-s", a.limit_calosci_s)):
            if wart is not None and (not math.isfinite(wart) or wart < 0):
                raise BladKonfiguracji(f"{flaga} musi być liczbą sekund >= 0, jest: {wart!r}")
        plik = sciezka_pliku(a.config)
        ust = wczytaj(plik)
        dane_konta = wczytaj_dane_konta(obok_czujki=plik)
        pomin_limity_tekstu(dane_konta)
        if "linkedin" in ust.portale:
            ust.portale["linkedin"]["normalizacja_stawki"] = normalizacja(dane_konta)
        for p in a.portal:
            if p not in ust.portale:
                raise BladKonfiguracji(f"portal {p!r} jest wyłączony albo nieznany; włączone: {', '.join(ust.portale)}")
        if a.portal:
            ust.portale = {n: u for n, u in ust.portale.items() if n in a.portal}
        magazyn, znane = otworz_magazyn(ust, tylko_odczyt=a.na_sucho)
    except (BladKonfiguracji, BladMagazynu, OSError, tomllib.TOMLDecodeError) as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 1
    config = os.environ.get("CV_MATCH_CONFIG") or plik.with_name("automat.toml")
    with slad.bieg("czujka", plik=config):
        return _wykonaj(a, ust, magazyn, znane, teraz, http, fabryka_http=fabryka_http)


def _wykonaj(a, ust, magazyn, znane, teraz, http, *, fabryka_http=None):
    teraz = teraz or dt.datetime.now(dt.timezone.utc)
    http = http or Http(odstep_s=ust.odstep_s)
    stan = modul_stanu.wczytaj(ust.plik_stanu)
    znane_chronione = zapis.ZnaneKlucze(znane)
    sesja = None if a.na_sucho else zapis.SesjaZapisu(magazyn, znane_chronione, stan, ust.plik_stanu)
    try:
        wyniki = zbierz_portale(
            ust, znane_chronione, stan, teraz, http,
            limit_linkedin_s=a.limit_linkedin_s,
            limit_calosci_s=a.limit_calosci_s,
            sesja=sesja,
            fabryka_http=fabryka_http,
        )
    except BladMagazynu as e:  # awaria poza zapisem portalu (zapis portalu zgłasza ją w `Wynik.blad_magazynu`)
        print(f"BŁĄD zapisu do magazynu: {e}", file=sys.stderr)
        return 1
    if a.na_sucho:
        zapis.wybierz_nowe(wyniki, znane)
    wypisz(wyniki, http)
    alarmy = [t for w in wyniki for t in w.alarmy]
    for t in alarmy:
        print(f"ALARM: {t}", file=sys.stderr)
    if a.wynik_json:
        Path(a.wynik_json).write_text(json.dumps(
            [{"portal": o["portal"], "klucz": klucz(o), "tytul": o["tytul"], "firma": o["firma"], "url": o["url"], "posted": o["posted"]}
             for w in wyniki for o in w.nowe], ensure_ascii=False, indent=1), encoding="utf-8")
    if a.portale_json:
        Path(a.portale_json).write_text(json.dumps(liczby_portali(wyniki), ensure_ascii=False, indent=1), encoding="utf-8")
    if not a.na_sucho:
        modul_stanu.zapisz(ust.plik_stanu, stan)
        dopisane = {w.portal: sesja.dopisane[w.portal] for w in wyniki if w.portal in sesja.dopisane}
        print(f"ZAPISANO: {dopisane or 'nic'}")
        powiadomienie.wyslij(ust.powiadomienie, powiadomienie.raport_biegu(wyniki, False, int(ust.powiadomienie["max_ofert"])))
        for t in alarmy:
            powiadomienie.wyslij(ust.powiadomienie, t)
        if ust.magazyn["typ"] == "sqlite":  # tylko próbki ofert; pełne listy portali pobiera raz w tygodniu krok czujki cyklu
            print(slownik_portali_cykl.po_biegu_czujki(ust.magazyn["plik"], wyniki, teraz=teraz, ustawienia=ust.portale, magazyn_sqlite=True))
    for w in wyniki:
        if w.blad_magazynu:
            print(f"BŁĄD zapisu do magazynu ({w.portal}): {w.bledy[-1] if w.bledy else ''}", file=sys.stderr)
    return kod_wyjscia(wyniki)


def kod_wyjscia(wyniki: list) -> int:
    """1 błąd magazynu w którymś portalu, 3 bezpiecznik parsera, 2 blokada albo błąd zapytań, 0 bieg pełny."""
    if any(w.blad_magazynu for w in wyniki):
        return 1
    if any(w.wstrzymany for w in wyniki):
        return 3
    return 2 if any(w.przerwany or w.bledy for w in wyniki) else 0


if __name__ == "__main__":
    sys.exit(main())
