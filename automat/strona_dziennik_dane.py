"""Zapytania i agregacje danych dla ekranu Automat (`/dziennik`): portale, koszty, cache, cykle i wysyłki."""

from __future__ import annotations

import json
import re
import sqlite3

from automat import dziennik, stan
from automat import strona_szablon as sz
from automat.dziennik_slowa import opis_dziennika
from automat.strona_karty import NAZWY_PORTALI

ETYKIETY_ODRZUCEN = {"ban": "zakazane słowa w tytule", "WYKL_TYTUL": "wykluczony tytuł"}


def nazwa_portalu(portal: str) -> str:
    return NAZWY_PORTALI.get(portal, portal)


def opis_bledow(p: dict) -> str:
    czesci = []
    for klucz, formy in (
        ("bledy_http", ("błąd", "błędy", "błędów")),
        ("blokady", ("blokada", "blokady", "blokad")),
        ("przerwane", ("przerwane szukanie", "przerwane szukania", "przerwanych szukań")),
        ("wstrzymane", ("wstrzymane szukanie", "wstrzymane szukania", "wstrzymanych szukań")),
    ):
        if p.get(klucz):
            czesci.append(f"{p[klucz]} {sz.liczebnik(p[klucz], *formy)}")
    return ", ".join(czesci)


def _odrzucone_okno(db: sqlite3.Connection, od: str) -> dict[str, dict[str, int]]:
    wynik: dict[str, dict[str, int]] = {}
    for r in db.execute(
        "SELECT portal, odrzucone FROM portale_biegi WHERE substr(czas,1,10) >= ?",
        (od,),
    ):
        try:
            mapa = json.loads(r["odrzucone"] or "{}")
        except ValueError:
            continue
        if not isinstance(mapa, dict):
            continue
        cel = wynik.setdefault(r["portal"], {})
        for powod, ile in mapa.items():
            try:
                n = int(ile)
            except (TypeError, ValueError):
                continue
            if n > 0:
                cel[str(powod)] = cel.get(str(powod), 0) + n
    return wynik


def _ostatnie_czasy_portali(db: sqlite3.Connection, od: str) -> dict[str, str]:
    return {
        r["portal"]: str(r["ostatni"] or "")
        for r in db.execute(
            "SELECT portal, MAX(czas) AS ostatni FROM portale_biegi WHERE substr(czas,1,10) >= ? GROUP BY portal",
            (od,),
        )
    }


def _skrot_odrzucen(mapa: dict[str, int], limit: int = 3) -> str:
    if not mapa:
        return ""
    posort = sorted(mapa.items(), key=lambda x: (-x[1], x[0]))[:limit]
    return ", ".join(f"{ETYKIETY_ODRZUCEN.get(powod, opis_dziennika(powod))} ({ile})" for powod, ile in posort)


def portale_okno(db: sqlite3.Connection, od: str) -> list[dict]:
    """Dane portali z lejkiem (pobrane, po filtrach, nowe, odrzucone), statusem i powodami w oknie `od`."""
    surowe = dziennik.portale_okno(db, od)
    odrzucone_map = _odrzucone_okno(db, od)
    czasy_map = _ostatnie_czasy_portali(db, od)
    wynik = []
    for p in surowe:
        d = dict(p)
        d["nazwa"] = nazwa_portalu(d["portal"])
        d["ostatni_czas"] = czasy_map.get(d["portal"], "")
        d["odrzucone_mapa"] = odrzucone_map.get(d["portal"], {})
        d["odrzucone_suma"] = max(0, int(d["pobrane"]) - int(d["po_filtrach"]))
        d["odrzucone_tekst"] = _skrot_odrzucen(d["odrzucone_mapa"])
        bledy_opis = opis_bledow(d)
        powod = d.get("ostatni_blad", "")
        ma_blad = bool(bledy_opis or powod)
        if d.get("slabo"):
            ile = int(d.get("zlych_biegow") or 3)
            d["stan"] = "uwaga"
            d["status_etykieta"] = "Nic nie daje"
            d["alert"] = f"od {ile} szukań nic nie daje" + (f" ({bledy_opis})" if bledy_opis else "")
            d["powod_krotki"] = f"0 ofert × {ile} biegi" if int(d["pobrane"]) == 0 else f"błędy × {ile} biegi"
        elif int(d["pobrane"]) == 0:
            d["stan"] = "uwaga"
            d["status_etykieta"] = "Brak ofert"
            d["alert"] = "Brak pobranych ofert" + (f" ({bledy_opis})" if bledy_opis else "")
            d["powod_krotki"] = bledy_opis or "0 ofert"
        elif ma_blad:
            d["stan"] = "uwaga"
            d["status_etykieta"] = "Błędy HTTP" if d.get("bledy_http") else "Uwagi"
            d["alert"] = bledy_opis or "Wystąpił błąd podczas pobierania"
            d["powod_krotki"] = bledy_opis or "uwaga"
        else:
            d["stan"] = "ok"
            d["status_etykieta"] = "Działa"
            d["alert"] = ""
            d["powod_krotki"] = ""
        http = re.search(r"\b(?:HTTP\s+)?([45]\d{2})\b", powod) if d["bledy_http"] else None
        if http:
            d["powod_krotki"] = f"HTTP {http[1]}"
        elif d["bledy_http"] and not d.get("slabo"):
            d["powod_krotki"] = "Błędy HTTP"
        elif not d.get("slabo") and d["powod_krotki"] not in ("0 ofert", ""):
            d["powod_krotki"] = "Uwaga"
        d["szczegoly"] = "\n".join(filter(None, (d["alert"], _skrot_odrzucen(
            d["odrzucone_mapa"], len(d["odrzucone_mapa"])
        ), opis_dziennika(powod))))
        wynik.append(d)
    wynik.sort(key=lambda x: (0 if x["stan"] == "uwaga" else 1, -int(x["nowe"]), -int(x["pobrane"]), x["nazwa"]))
    return wynik


def cykle_podsumowanie(db: sqlite3.Connection, od: str) -> dict:
    """Liczba cykli, cykli z błędem i wysłanych aplikacji w oknie od daty `od`."""
    cykli = int(db.execute(
        "SELECT COUNT(DISTINCT cykl) FROM cykle WHERE substr(czas,1,10) >= ?", (od,)
    ).fetchone()[0] or 0)
    blednych = int(db.execute(
        "SELECT COUNT(DISTINCT cykl) FROM cykle WHERE substr(czas,1,10) >= ? AND status='blad' AND krok<>'koniec'",
        (od,),
    ).fetchone()[0] or 0)
    try:
        wyslanych = int(db.execute(
            "SELECT COUNT(*) FROM wysylki WHERE substr(zlecono,1,10) >= ? "
            "AND wynik IN ('WYSLANA', 'WYSLANA_NIEPOTWIERDZONA')",
            (od,),
        ).fetchone()[0] or 0)
        zadan_wysylki = int(db.execute(
            "SELECT COUNT(*) FROM wysylki WHERE substr(zlecono,1,10) >= ?", (od,)
        ).fetchone()[0] or 0)
    except sqlite3.OperationalError:
        wyslanych, zadan_wysylki = 0, 0
    return {"cykle": cykli, "bledne": blednych, "wyslane": wyslanych, "zadania_wysylki": zadan_wysylki}


def cykle_szczegoly(db: sqlite3.Connection, ile: int = 24) -> list[dict]:
    """Ostatnie `ile` cykli wzbogacone o uwagi poszczególnych kroków i łączny czas trwania."""
    lista = dziennik.cykle_ostatnie(db, ile)
    for c in lista:
        kroki_rows = db.execute(
            "SELECT id, krok, czas, czas_s, uwagi FROM cykle WHERE cykl=? ORDER BY id",
            (c["cykl"],),
        ).fetchall()
        c["uwagi_krokow"] = {r["krok"]: str(r["uwagi"] or "") for r in kroki_rows}
        koniec_s = next((float(r["czas_s"] or 0.0) for r in kroki_rows if r["krok"] == "koniec"), 0.0)
        c["czas_s"] = koniec_s if koniec_s > 0 else sum(float(r["czas_s"] or 0.0) for r in kroki_rows if r["krok"] != "koniec")
        c["numer"] = kroki_rows[0]["id"]
        c["podsumowanie"] = podsumowanie_cyklu(db, c, kroki_rows)
    return lista


def podsumowanie_cyklu(db, c: dict, kroki) -> dict:
    nowe = re.search(r"nowych ofert: (\d+)", c["nowe_czujka"])
    portale = db.execute(
        "SELECT COUNT(DISTINCT portal), COUNT(DISTINCT CASE "
        "WHEN bledy_http OR blokady OR przerwany OR wstrzymany OR NOT pobrane "
        "OR bledy NOT IN ('[]', '') THEN portal END) "
        "FROM portale_biegi WHERE cykl=?",
        (c["cykl"],),
    ).fetchone()
    cv = None
    poprzedni = c["cykl"]
    for k in kroki:
        if k["krok"] == "potok":
            cv = db.execute(
                "SELECT COUNT(*) FROM (SELECT DISTINCT tab, wiersz FROM decyzje "
                "WHERE akcja='przejscie' AND do_stanu=? AND zrodlo='automat' "
                "AND julianday(czas) BETWEEN julianday(?) AND julianday(?))",
                (stan.CV_GOTOWE, poprzedni, k["czas"]),
            ).fetchone()[0]
            break
        poprzedni = k["czas"]
    return dict(nowe=int(nowe[1]) if nowe else None, cv=cv, portale=portale[0], uwagi=portale[1])
