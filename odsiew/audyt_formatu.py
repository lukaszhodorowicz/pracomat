"""Audyt wspólnego formatu oferty: co portal podał na liście, a co zostało zgubione w rekordzie odsiewu.

Czyta wyłącznie bazę SQLite w trybie tylko do odczytu (`mode=ro`), bez sieci i bez zmian w bazie.
Dla każdej oferty porównuje kolumny z listy ofert (`work_mode`, `employment_type`, `salary`, `stawka_od`,
`stawka_do`, `seniority`, `industry`, `lokalizacja`) z polami rekordu z `rekord_ujednolicony`. Pensję uznaje za
zachowaną, gdy kryterium pensji widzi grupę widełek z oboma końcami zakresu listy i jej walutą (`pensja_zachowana`);
napis bez kwoty z walutą musi zostać w rekordzie jako tekst.
Zgubione pole używane przez włączone kryterium z Profilu (`kandydat.toml`) daje ostrzeżenie.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

from automat import konfiguracja, kryteria, preferencje_trybu
from odsiew.oferta_pensja import OKRES_STAWKI, POLE as POLE_PENSJI, WALUTA_STAWKI, liczba
from odsiew.oferta_rekord import rekord_ujednolicony, zrodlo_wiersza
from odsiew.skrypt_widelki import sparsuj_widelki, widelki

KOD_OSTRZEZENIA = 3
LIMIT_PRZYKLADOW = 3

# Kolumna listy w bazie -> (pola rekordu, z których choć jedno musi być niepuste, klucz kryterium albo None);
# pensję sprawdza `pensja_zachowana` (oba końce zakresu i waluta), a nie sama niepustość.
POLA_AUDYTU: dict[str, tuple[tuple[str, ...], str | None]] = {
    "work_mode": (("tryb_z_portalu",), "tryb_pracy"),
    "employment_type": (("rodzaj_umowy",), "forma_umowy"),
    "salary": (("widelki_od", "widelki_do", POLE_PENSJI), "stawka"),
    "stawka_od": (("widelki_od", "widelki_do", POLE_PENSJI), "stawka"),
    "stawka_do": (("widelki_do", "widelki_od", POLE_PENSJI), "stawka"),
    "seniority": (("poziom",), None),
    "industry": (("branza",), None),
    "lokalizacja": (("lokalizacja",), "lokalizacja"),
}


def wlaczone_kryteria(kandydat: dict | None) -> set[str]:
    """Klucze kryteriów włączonych w Profilu (`kandydat.toml`), dla których zgubienie pola daje ostrzeżenie."""
    kand = kandydat if isinstance(kandydat, dict) else {}
    akt = kryteria.aktywne(kand)
    p = preferencje_trybu.profil(kand)
    wynik: set[str] = set()
    if len(p["tryby"]) < len(preferencje_trybu.TRYBY) or ("miasto" in p and p["miasto"]):
        wynik.add("tryb_pracy")
    if "forma_umowy" in akt:
        wynik.add("forma_umowy")
    if "stawka" in akt:
        wynik.add("stawka")
    if (kand.get("kraj") or "").strip() or ("miasto" in p and p["miasto"]):
        wynik.add("lokalizacja")
    return wynik


def _niepuste(wartosc) -> bool:
    return bool(str("" if wartosc is None else wartosc).strip())


def _jest_grupa(grupy, od, do, waluta, okres) -> bool:
    return any(abs(g["od"] - float(od)) < 0.01 and abs(g["do"] - float(do)) < 0.01 and g["waluta"] == waluta
               and (not okres or g["okres"] == okres) for g in grupy)


def pensja_zachowana(kolumna: str, wiersz: dict, rekord: dict) -> bool:
    """Czy pensja z kolumny listy (`salary`, `stawka_od`, `stawka_do`) dochodzi do kryterium z oboma końcami zakresu."""
    grupy = widelki(rekord, [])[0]
    if kolumna == "salary":
        salary = str(wiersz.get("salary") or "").strip()
        spars = sparsuj_widelki(salary)
        if spars is None:
            teksty = [str(rekord.get("widelki_od") or ""), *(str(g.get("tekst") or "") for g in rekord.get(POLE_PENSJI) or ())]
            return salary in teksty
        od, do, waluta, okres = spars
        return _jest_grupa(grupy, od, do if do != "" else od, waluta, okres)
    od, do = liczba(wiersz.get("stawka_od")), liczba(wiersz.get("stawka_do"))
    od, do = (od if od is not None else do), (do if do is not None else od)
    return od is None or _jest_grupa(grupy, od, do, WALUTA_STAWKI, OKRES_STAWKI)


def _zachowane(kolumna: str, wiersz: dict, rekord: dict) -> bool:
    if POLA_AUDYTU[kolumna][1] == "stawka":
        return pensja_zachowana(kolumna, wiersz, rekord)
    return any(_niepuste(rekord.get(p)) for p in POLA_AUDYTU[kolumna][0])


def audytuj_wiersze(wiersze, *, kandydat: dict | None = None) -> dict:
    """Liczy podane i zgubione pola według źródła i pola oraz ostrzeżenia dla włączonych kryteriów."""
    wlaczone = wlaczone_kryteria(kandydat)
    ofert_na_zrodlo: collections.Counter[str] = collections.Counter()
    liczniki: dict[str, dict[str, dict]] = {}
    bledy: list[str] = []

    for wiersz in wiersze:
        w = dict(wiersz)
        tab = w.get("tab", "")
        nr = f"{tab}/{w.get('id', '')}" if tab != "" else str(w.get("id", ""))
        try:
            rekord = rekord_ujednolicony(w, tab if tab != "" else None)
        except Exception as e:  # noqa: BLE001 — audyt zbiera błędy i sprawdza resztę bazy
            bledy.append(f"{nr}: {type(e).__name__}: {e}")
            continue
        zrodlo = zrodlo_wiersza(w) or "nieznane"
        ofert_na_zrodlo[zrodlo] += 1
        pola_zrodla = liczniki.setdefault(zrodlo, {})
        for kolumna in POLA_AUDYTU:
            if not _niepuste(w.get(kolumna)):
                continue
            stat = pola_zrodla.setdefault(kolumna, {"podane": 0, "zgubione": 0, "przyklady": []})
            stat["podane"] += 1
            if not _zachowane(kolumna, w, rekord):
                stat["zgubione"] += 1
                if len(stat["przyklady"]) < LIMIT_PRZYKLADOW:
                    stat["przyklady"].append(nr)

    ostrzezenia = []
    zgubione_razem = 0
    for zrodlo, pola in sorted(liczniki.items()):
        for kolumna, stat in sorted(pola.items()):
            zg = stat["zgubione"]
            zgubione_razem += zg
            kryt = POLA_AUDYTU[kolumna][1]
            if zg and kryt in wlaczone:
                ostrzezenia.append({
                    "zrodlo": zrodlo,
                    "pole": kolumna,
                    "kryterium": kryt,
                    "podane": stat["podane"],
                    "zgubione": zg,
                    "przyklady": list(stat["przyklady"]),
                })

    return {
        "ofert": sum(ofert_na_zrodlo.values()),
        "ofert_na_zrodlo": dict(sorted(ofert_na_zrodlo.items())),
        "po_zrodle_i_polu": {z: dict(sorted(p.items())) for z, p in sorted(liczniki.items())},
        "zgubione_razem": zgubione_razem,
        "wlaczone_kryteria": sorted(wlaczone),
        "ostrzezenia": ostrzezenia,
        "bledy": bledy,
    }


def audytuj_baze(
    sciezka: str | Path,
    *,
    tabele=None,
    od: str = "",
    kandydat: dict | None = None,
) -> dict:
    """Otwiera bazę ofert wyłącznie do odczytu (`mode=ro`) i uruchamia `audytuj_wiersze`."""
    plik = Path(sciezka).expanduser()
    db = sqlite3.connect(f"{plik.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        warunki, arg = [], []
        if tabele:
            tab_lista = [int(t) for t in tabele]
            warunki.append(f"tab IN ({', '.join('?' * len(tab_lista))})")
            arg.extend(tab_lista)
        if od:
            warunki.append("pobrano >= ?")
            arg.append(od)
        sql = "SELECT * FROM oferty" + (" WHERE " + " AND ".join(warunki) if warunki else "") + " ORDER BY tab, id"
        wiersze = db.execute(sql, arg).fetchall()
    finally:
        db.close()
    return audytuj_wiersze(wiersze, kandydat=kandydat)


def podsumowanie_linia(wynik: dict) -> str:
    """Krótkie jednozdaniowe podsumowanie do Dziennika cyklu (bez nazw firm)."""
    ofert = wynik["ofert"]
    zg = wynik["zgubione_razem"]
    ost = wynik["ostrzezenia"]
    if ost:
        szczegoly = ", ".join(f"{o['zrodlo']}: {o['pole']} {o['zgubione']}/{o['podane']}" for o in ost[:5])
        if len(ost) > 5:
            szczegoly += f" (+{len(ost) - 5})"
        return f"ofert: {ofert}, zgubionych pól w włączonych kryteriach: {sum(o['zgubione'] for o in ost)} ({szczegoly})"
    if zg:
        poz = [
            f"{z}: {p} {s['zgubione']}/{s['podane']}"
            for z, pola in wynik["po_zrodle_i_polu"].items()
            for p, s in pola.items()
            if s["zgubione"]
        ]
        opis = ", ".join(poz[:5]) + (f" (+{len(poz) - 5})" if len(poz) > 5 else "")
        return f"ofert: {ofert}, zgubionych pól: {zg} (poza włączonymi kryteriami: {opis})"
    return f"ofert: {ofert}, zgubionych pól: 0"


def formatuj_raport(wynik: dict) -> str:
    """Czytelny wydruk tabeli (źródło, pole, podane, zgubione, status) bez nazw firm."""
    ost_klucze = {(o["zrodlo"], o["pole"]) for o in wynik["ostrzezenia"]}
    linie = [
        f"Audyt wspólnego formatu ofert — {podsumowanie_linia(wynik)}",
        f"Włączone kryteria: {', '.join(wynik['wlaczone_kryteria']) or 'brak'}",
        "",
        f"{'źródło':<18} {'pole':<16} {'podane':>7} {'zgubione':>9}  uwagi",
        "-" * 72,
    ]
    wiersze_tabeli = []
    for zrodlo, pola in wynik["po_zrodle_i_polu"].items():
        for pole, stat in pola.items():
            uwaga = ""
            if (zrodlo, pole) in ost_klucze:
                uwaga = f"OSTRZEŻENIE ({POLA_AUDYTU[pole][1]})"
            if stat["przyklady"]:
                przyk = ", ".join(stat["przyklady"])
                uwaga = f"{uwaga} [{przyk}]".strip()
            wiersze_tabeli.append((
                0 if (zrodlo, pole) in ost_klucze else (1 if stat["zgubione"] else 2),
                -stat["zgubione"],
                zrodlo,
                pole,
                f"{zrodlo:<18} {pole:<16} {stat['podane']:>7} {stat['zgubione']:>9}  {uwaga}".rstrip(),
            ))
    for _, _, _, _, linia in sorted(wiersze_tabeli):
        linie.append(linia)
    if not wiersze_tabeli:
        linie.append("(brak ofert w zakresie)")
    if wynik["bledy"]:
        linie += ["", f"Błędy odczytu rekordu: {len(wynik['bledy'])}", *(f"  {b}" for b in wynik["bledy"][:10])]
    return "\n".join(linie)


def _rozstrzygnij_sciezki(args) -> tuple[Path, list[int] | None, Path | None]:
    baza = Path(args.baza).expanduser() if args.baza else None
    tabele = None
    kandydat = Path(args.kandydat).expanduser() if args.kandydat else None
    if baza is None or (kandydat is None and args.config):
        cfg = konfiguracja.sciezka_pliku(args.config)
        kon = konfiguracja.wczytaj(str(cfg))
        if baza is None:
            if kon.dane.get("magazyn") != "sqlite":
                raise konfiguracja.BladKonfiguracji("audyt wymaga magazynu sqlite (albo --baza)")
            baza = Path(kon.dane["sqlite"]["plik"]).expanduser()
        tabele = list(kon.tabele)
        if kandydat is None:
            k_sc = (kon.dane.get("sciezki") or {}).get("kandydat")
            kandydat = Path(k_sc).expanduser() if k_sc else Path(cfg).expanduser().parent / "kandydat.toml"
    return baza, tabele, kandydat


def main(argv=None) -> int:
    """Wejście polecenia `bin/audyt-formatu-ofert.py`: kod 0 bez ostrzeżeń, 3 przy ostrzeżeniu, 2 przy błędzie."""
    ap = argparse.ArgumentParser(description="Audyt wspólnego formatu ofert w bazie SQLite (tylko odczyt).")
    ap.add_argument("--config", help=f"automat.toml (albo zmienna {konfiguracja.ZMIENNA})")
    ap.add_argument("--baza", help="plik bazy ofert SQLite (zamiast ścieżki z automat.toml)")
    ap.add_argument("--kandydat", help="plik kandydat.toml (domyślnie obok automat.toml)")
    ap.add_argument("--od", default="", help="tylko oferty pobrane od chwili ISO, np. 2026-12-14")
    ap.add_argument("--dni", type=int, help="tylko oferty z ostatnich N dni (UTC)")
    ap.add_argument("--json", action="store_true", help="wypisz wynik jako JSON")
    a = ap.parse_args(argv)
    try:
        baza, tabele, kand_sc = _rozstrzygnij_sciezki(a)
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    if not baza.is_file():
        print(f"BŁĄD: brak pliku bazy ofert: {baza}", file=sys.stderr)
        return 2
    od = a.od
    if not od and a.dni is not None:
        od = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.dni)).strftime("%Y-%m-%dT%H:%M:%SZ")
    kand = kryteria.wczytaj_kandydata(kand_sc)
    wynik = audytuj_baze(baza, tabele=tabele, od=od, kandydat=kand)
    if a.json:
        print(json.dumps(wynik, ensure_ascii=False, indent=2))
    else:
        print(formatuj_raport(wynik))
    return KOD_OSTRZEZENIA if wynik["ostrzezenia"] else 0
