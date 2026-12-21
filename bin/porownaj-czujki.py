#!/usr/bin/env python3
"""Porównuje Job ID z biegu czujki z wierszami, które n8n dopisał do Baserow (tabele 625 i 624) w tym samym oknie czasu.

Po co: czujka w Pythonie ma zastąpić zbieranie ofert w n8n; zanim n8n zostanie wyłączony, trzeba pokazać, że znajduje to
samo. Czujka zapisuje `--wynik-json` (lista nowych ofert biegu względem magazynu z importu). Skrypt czyta z Baserow TYLKO
do odczytu najnowsze wiersze (`order_by=-Pobrano`, aż do pola `Pobrano` starszego niż początek okna) i porównuje klucze:
Job ID dla tabeli 625, adres oferty dla tabeli 624. Okno to `--od` (koniec importu z Baserow) do `--do` (początek biegu
czujki); wiersze n8n dopisane po biegu czujki nie liczą się jako braki. Remote Rocketship (`rr_`) pomijamy po obu stronach:
zbiera je osobny skrypt na Macu, nie n8n.

Wypisuje per portal: wiersze n8n w oknie, nowe czujki, wspólne, tylko n8n (braki), tylko czujka (nadmiar). Zgodność to
pokrycie wierszy n8n przez czujkę (wspólne / n8n); kod wyjścia 0 przy pokryciu co najmniej `--prog` (domyślnie 0,9).

Przykład: porownaj-czujki.py --wynik-json bieg.json --url https://baserow.example.com --tabele 625,624 \\
  --token-keychain nazwa-wpisu --od 2026-11-06T13:58:57Z --do 2026-11-06T14:30:00Z
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat.magazyn_baserow import MagazynBaserow, _tekst  # noqa: E402
from automat.magazyn_wspolne import BladMagazynu, klucz_oferty  # noqa: E402
from czujka.oferta import do_ms  # noqa: E402

PREFIKSY = {
    "himalayas_": "himalayas", "jobicy_": "jobicy", "remoteok_": "remoteok", "nofluff_": "nofluffjobs",
    "justjoin_": "justjoin", "rocketjobs_": "rocketjobs", "wwr_": "weworkremotely", "wnomads_": "workingnomads",
    "n8njobs_": "n8n_zlecenia", "eurj_": "euremotejobs",
}  # fmt: skip


def portal_klucza(klucz: str) -> str:
    """Portal rozpoznany po kluczu: numer = LinkedIn, adres pracuj.pl, prefiks agregatora; reszta „inne”."""
    if klucz.startswith("rr_"):
        return "remoterocketship"
    if re.fullmatch(r"\d+", klucz):
        return "linkedin"
    if "pracuj.pl" in klucz:
        return "pracuj"
    return next((p for pref, p in PREFIKSY.items() if klucz.startswith(pref)), "inne")


def klucze_czujki(wynik: list) -> dict:
    """{portal: zbiór kluczy} z listy `--wynik-json`, bez Remote Rocketship."""
    wynik_po_portalach: dict = {}
    for o in wynik:
        p = portal_klucza(o["klucz"])
        if p != "remoterocketship":
            wynik_po_portalach.setdefault(p, set()).add(o["klucz"])
    return wynik_po_portalach


def klucze_n8n(zrodlo, tabele: list, od: str, do: str) -> dict:
    """{portal: zbiór kluczy} wierszy z `Pobrano` w oknie [od, do]; czyta od najnowszych aż do wiersza starszego niż `od`."""
    wynik: dict = {}
    od_ms, do_ms_ = do_ms(od), do_ms(do)
    if od_ms is None or do_ms_ is None:
        raise BladMagazynu(f"--od i --do muszą być datami ISO (np. 2026-11-06T13:58:57Z), jest: {od!r}, {do!r}")
    for tab in tabele:
        koniec = False
        for strona in zrodlo.strony(tab, "order_by=-Pobrano"):
            for w in strona["results"]:
                pobrano = do_ms(_tekst(w.get("Pobrano")))  # porównanie jako czas, nie tekst: Baserow dopisuje ułamki sekund
                if pobrano is not None and pobrano < od_ms:
                    koniec = True
                    continue
                if pobrano is None or pobrano > do_ms_:
                    continue
                k = klucz_oferty({"job_id": _tekst(w.get("Job ID")), "url": _tekst(w.get("Job URL"))})
                p = portal_klucza(k)
                if k and p != "remoterocketship":
                    wynik.setdefault(p, set()).add(k)
            if koniec:
                break
    return wynik


def porownaj(czujka: dict, n8n: dict) -> tuple:
    """Zwraca (wiersze tabeli per portal, suma n8n, suma wspólnych, pokrycie 0-1 albo None bez wierszy n8n)."""
    wiersze, razem_n8n, razem_wspolne = [], 0, 0
    for p in sorted(set(czujka) | set(n8n)):
        a, b = czujka.get(p, set()), n8n.get(p, set())
        wspolne = a & b
        wiersze.append((p, len(b), len(a), len(wspolne), sorted(b - a), sorted(a - b)))
        razem_n8n += len(b)
        razem_wspolne += len(wspolne)
    return wiersze, razem_n8n, razem_wspolne, (razem_wspolne / razem_n8n if razem_n8n else None)


def wypisz(wiersze: list, razem_n8n: int, razem_wspolne: int, pokrycie, prog: float) -> None:
    print(f"{'portal':17} {'n8n':>5} {'czujka':>7} {'wspólne':>8} {'tylko n8n':>10} {'tylko czujka':>13}")
    for p, n, c, w, braki, nadmiar in wiersze:
        print(f"{p:17} {n:5} {c:7} {w:8} {len(braki):10} {len(nadmiar):13}")
    razem_czujka = sum(r[2] for r in wiersze)
    print(f"{'RAZEM':17} {razem_n8n:5} {razem_czujka:7} {razem_wspolne:8} {razem_n8n - razem_wspolne:10} {razem_czujka - razem_wspolne:13}")
    for p, n, c, w, braki, nadmiar in wiersze:
        for k in braki[:5]:
            print(f"  brak w czujce [{p}]: {k[:90]}")
        for k in nadmiar[:5]:
            print(f"  nadmiar czujki [{p}]: {k[:90]}")
    if pokrycie is None:
        print("ZGODNOŚĆ: brak wierszy n8n w oknie, nie ma z czym porównać")
    else:
        print(f"ZGODNOŚĆ: czujka pokrywa {pokrycie:.1%} wierszy n8n z okna (próg {prog:.0%}) -> {'OK' if pokrycie >= prog else 'PONIŻEJ PROGU'}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wynik-json", required=True, help="plik z `czujka.uruchom --wynik-json`")
    ap.add_argument("--url", required=True, help="adres instancji Baserow")
    ap.add_argument("--tabele", default="625,624", help="numery tabel po przecinku")
    ap.add_argument("--token-plik", help="plik z samym tokenem API")
    ap.add_argument("--token-keychain", help="nazwa wpisu w Keychain z tokenem (Mac)")
    ap.add_argument("--od", required=True, help="początek okna (UTC, np. 2026-11-06T13:58:57Z): koniec importu z Baserow")
    ap.add_argument("--do", required=True, help="koniec okna (UTC): początek biegu czujki")
    ap.add_argument("--prog", type=float, default=0.9, help="najmniejsze pokrycie wierszy n8n (domyślnie 0,9)")
    ap.add_argument("--portal", action="append", default=[], help="porównaj tylko te portale (można powtórzyć), np. linkedin")
    a = ap.parse_args(argv)
    tabele = [int(x) for x in a.tabele.split(",") if x.strip()]
    baserow = {"url": a.url, "tabele": tabele, "token_plik": a.token_plik, "token_keychain": a.token_keychain}
    zrodlo = MagazynBaserow(SimpleNamespace(dane={"baserow": baserow}, tabele=tabele), tylko_odczyt=True)
    try:
        n8n = klucze_n8n(zrodlo, tabele, a.od, a.do)
    except BladMagazynu as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 1
    czujka = klucze_czujki(json.loads(Path(a.wynik_json).read_text(encoding="utf-8")))
    if a.portal:
        n8n = {p: v for p, v in n8n.items() if p in a.portal}
        czujka = {p: v for p, v in czujka.items() if p in a.portal}
    wiersze, razem_n8n, razem_wspolne, pokrycie = porownaj(czujka, n8n)
    wypisz(wiersze, razem_n8n, razem_wspolne, pokrycie, a.prog)
    if pokrycie is None:
        print("BŁĄD: brak wierszy n8n w oknie (zły zakres --od/--do, zły portal albo pusta odpowiedź Baserow): porównanie nic nie dowodzi", file=sys.stderr)
        return 1
    return 0 if pokrycie >= a.prog else 1


if __name__ == "__main__":
    sys.exit(main())
