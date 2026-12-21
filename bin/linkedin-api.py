#!/usr/bin/env python3
"""Czujka LinkedIn z wiersza poleceń: cienka powłoka nad pakietem `czujka/` (gościnny endpoint LinkedIna, bez logowania).

Cała logika (listing, filtry, strony ogłoszeń, okna świeżości, bezpieczniki) leży w `czujka/zrodla/linkedin*.py`; ten plik
tylko czyta ustawienia i wypisuje wynik jednym z trzech sposobów. Zapis do bazy, powiadomienia i ścieżki plików nie są
tu wpisane na stałe:
  - magazyn (SQLite albo Baserow) i powiadomienia z `--config czujka.toml` (sekcje [magazyn] i [powiadomienie]);
  - plik stanu z `[stan] plik` albo z pola `plik_stanu` w YAML;
  - dedup względem znanych ofert tylko z magazynu z `--config` (bez niego wszystkie świeże oferty dociągają stronę
    ogłoszenia, a duble odsiewa dalej odbiorca pliku).

Użycie:
    python3 bin/linkedin-api.py --config czujka.toml --zapisz            # nowe oferty do magazynu
    python3 bin/linkedin-api.py --config czujka.toml --do-pliku wynik.json   # lista ofert do pliku (kolumny jak w Baserow)
    python3 bin/linkedin-api.py --cien cien.jsonl --grupa marketing      # dopisz do JSONL, bez magazynu
    python3 bin/linkedin-api.py --test-parsera KATALOG                   # parser na zapisanych stronach
    python3 bin/linkedin-api.py --porownanie plik.json --okno-s 86400    # same numery ofert po filtrze tytułów
Kody wyjścia: 0 pełny bieg, 2 blokada przerwała bieg, 3 bezpiecznik parsera (zapis wstrzymany).
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import yaml  # noqa: E402

from czujka import powiadomienie, stan as modul_stanu  # noqa: E402
from czujka.http import Http  # noqa: E402
from czujka.konfiguracja import DOMYSLNE, STAN_DOMYSLNY, filtry_portalu, wczytaj  # noqa: E402
from czujka.kontekst import Kontekst  # noqa: E402
from czujka.posrednik import posrednik_dla_adresu  # noqa: E402
from czujka.pula_linkedin import pomin_wycofane  # noqa: E402
from czujka.uruchom import otworz_magazyn  # noqa: E402
from czujka.zrodla import linkedin  # noqa: E402
from czujka.zrodla.linkedin_parser import parsuj_liste, parsuj_oferte  # noqa: E402

TU = pathlib.Path(__file__).resolve().parent
DOMYSLNY_YAML = next((p for p in (TU / "linkedin-czujka.yaml", TU.parent / "vps" / "linkedin-czujka.yaml") if p.is_file()), TU / "linkedin-czujka.yaml")


def wiersz_kolumn(o: dict) -> dict:
    """Oferta czujki pod nazwami kolumn tabeli 625 (13 pól + User Id), jak ją czytał węzeł n8n „Normalizuj LinkedIn”."""
    return {
        "Job Title": o["tytul"], "Company": o["firma"], "Location": o["lokalizacja"], "Salary": o["salary"],
        "Seniority Level": o["seniority"], "Employment Type": o["employment_type"], "Posted": o["posted"],
        "Job URL": o["url"], "Job ID": o["job_id"], "Job Description": o["opis"], "Applicants": o["applicants"],
        "Job Function": o["job_function"], "Industry type": o["industry"], "Stawka od": int(o["stawka_od"]) if o["stawka_od"] else None,
        "Stawka do": int(o["stawka_do"]) if o["stawka_do"] else None, "User Id": "6",
    }  # fmt: skip


def ustawienia_linkedina(a) -> tuple:
    """(ustawienia portalu, plik stanu, ustawienia powiadomień, ustawienia czujki lub None)."""
    ust = pomin_wycofane({**DOMYSLNE["linkedin"], **yaml.safe_load(open(a.konfig, encoding="utf-8"))}, "linkedin-czujka.yaml")
    plik_stanu = ust.pop("plik_stanu", "") or STAN_DOMYSLNY
    pow_ust, gl = {}, None
    if a.config:
        gl = wczytaj(a.config)
        plik_stanu, pow_ust = str(gl.plik_stanu), gl.powiadomienie
        ust["filtry"] = (gl.portale.get("linkedin") or {}).get("filtry") or filtry_portalu("linkedin", gl.filtry)
    if a.grupa:
        if a.grupa not in ust["grupy"]:
            raise SystemExit(
                f"nieznana grupa {a.grupa!r}; dostępne: {', '.join(ust['grupy'])}"
            )
        ust["kolejnosc"] = [a.grupa]
    if a.okno_s:
        ust["okno_podloga_s"] = ust["okno_sufit_s"] = a.okno_s
    return ust, pathlib.Path(plik_stanu).expanduser(), pow_ust, gl


def test_parsera(katalog: str) -> int:
    """Parser na zapisanych stronach: `listing-*.html` i `oferta-*.html`."""
    kat, blad = pathlib.Path(katalog), 0
    for p in sorted(kat.glob("listing-*.html")):
        karty = parsuj_liste(p.read_text())
        pelne = [x for x in karty if x["job_id"] and x["tytul"] and x["firma"]]
        print(
            f"{p.name}: kart={len(karty)} pełnych(id+tytuł+firma)={len(pelne)} z datą={sum(1 for x in karty if x['data'])}"
        )
        blad += not karty or len(pelne) < len(karty) * 0.9
    for p in sorted(kat.glob("oferta-*.html")):
        o = parsuj_oferte(p.read_text())
        print(
            f"{p.name}: opis={len(o['opis'])}zn seniority={bool(o['seniority'])} typ={bool(o['typ_zatrudnienia'])} "
            f"funkcja={bool(o['funkcja'])} branża={bool(o['branza'])} aplikujący={o['aplikujacy'] or '-'}"
        )
        blad += not o["opis"] or not o["seniority"]
    print(f"\n{'PARSER OK' if not blad else f'PARSER: {blad} plików poniżej progu'}")
    return 1 if blad else 0


def zaciag_porownawczy(k, tpr: int, plik: str) -> None:
    """Wszystkie grupy w jednym oknie, bez dedupu i stron ogłoszeń: tylko numery po filtrze tytułów (do porównań)."""
    wynik, w = {}, linkedin.Wynik("linkedin")
    widziane: set = set()
    for grupa in k.ust["kolejnosc"]:
        karty, _, _ = linkedin.lista_grupy(k, w, grupa, tpr, k.ust["grupy"][grupa], widziane)
        wynik[grupa] = {c["job_id"]: c["tytul"] for c in karty if c["tytul"].strip()}
        print(f"porównanie: {grupa} = {len(wynik[grupa])} ofert po filtrze", flush=True)
    pathlib.Path(plik).write_text(
        json.dumps(wynik, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"zapisane: {plik}; razem unikalnych: {len(set().union(*[set(v) for v in wynik.values()]))}"
    )


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--konfig",
        default=str(DOMYSLNY_YAML),
        help="grupy fraz i parametry biegu (YAML)",
    )
    ap.add_argument("--config", help="czujka.toml: magazyn, stan, powiadomienia, czarna lista firm")
    ap.add_argument("--grupa", help="tylko ta grupa (domyślnie wszystkie z `kolejnosc`)")
    ap.add_argument(
        "--cien",
        metavar="PLIK_JSONL",
        help="dopisz nowe oferty do tego JSONL, zero zapisu do magazynu",
    )
    ap.add_argument(
        "--zapisz",
        action="store_true",
        help="zapis nowych ofert do magazynu z --config",
    )
    ap.add_argument("--do-pliku", metavar="PLIK_JSON", help="oferty do pliku JSON (kolumny jak w Baserow)")
    ap.add_argument("--bez-stanu", action="store_true", help="nie dotykaj pliku stanu (testy)")
    ap.add_argument(
        "--test-parsera",
        metavar="KATALOG",
        help="parser na zapisanych stronach i wyjście",
    )
    ap.add_argument(
        "--porownanie",
        metavar="PLIK_JSON",
        help="zaciąg wszystkich grup bez dedupu: same numery ofert",
    )
    ap.add_argument("--okno-s", type=int, help="wymuś okno f_TPR w sekundach (np. 86400)")
    a = ap.parse_args()
    if a.test_parsera:
        sys.exit(test_parsera(a.test_parsera))
    if not (a.cien or a.zapisz or a.do_pliku or a.porownanie):
        ap.error("wybierz --cien, --zapisz, --do-pliku albo --porownanie")
    if a.zapisz and not a.config:
        ap.error("--zapisz wymaga --config czujka.toml z sekcją [magazyn]")

    ust, plik_stanu, pow_ust, gl = ustawienia_linkedina(a)
    magazyn, znane = (
        otworz_magazyn(gl, tylko_odczyt=not a.zapisz) if gl else (None, set())
    )
    if a.cien and pathlib.Path(a.cien).exists():
        for linia in open(a.cien, encoding="utf-8"):
            try:
                znane.add(str(json.loads(linia).get("Job ID", "")))
            except ValueError:
                pass
    http = Http(odstep_s=0)
    if hasattr(http, "ustaw_posrednika"):  # `[portale.linkedin] posrednik` z czujka.toml (atrapy klienta w testach go nie mają)
        http.ustaw_posrednika(posrednik_dla_adresu(linkedin.BAZA_LISTING, a.config))
    k = Kontekst(
        http=http,
        ust=ust,
        znane=znane,
        stan=modul_stanu.wczytaj(plik_stanu),
    )
    if a.porownanie:
        zaciag_porownawczy(k, a.okno_s or int(ust["okno_sufit_s"]), a.porownanie)
        return
    start = time.time()
    w = linkedin.zbierz(k)
    wiersze = [wiersz_kolumn(o) for o in w.oferty]
    for t in w.alarmy:
        print(f"ALARM: {t}", file=sys.stderr)
        powiadomienie.wyslij(pow_ust, t)
    if a.cien and wiersze:
        with open(a.cien, "a", encoding="utf-8") as f:
            kiedy = datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec="seconds"
            )
            f.writelines(
                json.dumps({**r, "_kiedy": kiedy}, ensure_ascii=False) + "\n"
                for r in wiersze
            )
        print(f"cień: dopisano {len(wiersze)} do {a.cien}")
    if a.zapisz and w.oferty and not w.wstrzymany:
        print(
            f"magazyn: zapisano {magazyn.dodaj_oferty([{**o, 'zrodlo': 'czujka:linkedin'} for o in w.oferty], tab=w.tabela)} ofert"
        )
    if a.do_pliku:  # plik powstaje zawsze, także po przerwanym biegu: odbiorca zapisze to, co się zebrało
        pathlib.Path(a.do_pliku).write_text(
            json.dumps(wiersze, ensure_ascii=False), encoding="utf-8"
        )
        print(f"plik wyniku: {a.do_pliku} ({len(wiersze)} ofert)", flush=True)
    if not a.bez_stanu and not w.wstrzymany:
        modul_stanu.zapisz(plik_stanu, k.stan)
    print(
        f"KONIEC grupy={','.join(ust['kolejnosc'])} nowych={len(wiersze)} zapytań={http.licznik['zapytania']} "
        f"błędów HTTP={http.licznik['bledy_http']} authwalli={http.licznik['blokady']} czas={int(time.time() - start)}s "
        f"{'OK' if not w.przerwany and not w.wstrzymany else 'PRZERWANY'}"
    )
    sys.exit(3 if w.wstrzymany else 2 if w.przerwany else 0)


if __name__ == "__main__":
    main()
