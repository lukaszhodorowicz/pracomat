"""Karty Dziennika o sprawdzaniu firm i wznowieniach po zmianie kroku kanału."""

import sqlite3
from html import escape

from automat import dziennik, migracja_kanalu, migracja_research
from automat.strona_dziennik_tabele import komorki as _komorki, tabela as _tabela, zwijana_karta


def zmiany_researchu(w, czas_wysylki) -> str:
    try:
        wpisy = w.s.w_zamku(lambda db: db.execute(
            "SELECT czas, tab, wiersz, powod FROM decyzje "
            "WHERE substr(czas,1,10) >= ? AND (akcja=? OR (akcja='przejscie' AND powod=?)) "
            "ORDER BY id DESC",
            (dziennik.od_daty(w.okno, w.dzis), migracja_research.WPIS_POMINIECIA, migracja_research.POWOD),
        ).fetchall())
    except sqlite3.OperationalError:
        return ""
    if not wpisy:
        return ""
    wiersze = [
        "<tr>" + _komorki(
            escape(czas_wysylki(r["czas"], w.dzis)),
            f'<a href="oferta/{r["tab"]}/{r["wiersz"]}">{r["tab"]}/{r["wiersz"]}</a>',
            escape(r["powod"]),
        ) + "</tr>"
        for r in wpisy
    ]
    return zwijana_karta("clock", "Sprawdzanie firm", "", _tabela(("kiedy", "oferta", "co się stało"), wiersze))


def zmiany_kanalu(w, czas_wysylki) -> str:
    try:
        wpisy = w.s.w_zamku(lambda db: db.execute(
            "SELECT czas, tab, wiersz, powod FROM decyzje "
            "WHERE substr(czas,1,10) >= ? AND (akcja=? OR (akcja='przejscie' AND powod=?)) "
            "ORDER BY id DESC",
            (dziennik.od_daty(w.okno, w.dzis), migracja_kanalu.AKCJA_POWTORKA, migracja_kanalu.POWOD),
        ).fetchall())
    except sqlite3.OperationalError:
        return ""
    if not wpisy:
        return ""
    wiersze = [
        "<tr>" + _komorki(
            escape(czas_wysylki(r["czas"], w.dzis)),
            f'<a href="oferta/{r["tab"]}/{r["wiersz"]}">{r["tab"]}/{r["wiersz"]}</a>',
            escape(r["powod"]),
        ) + "</tr>"
        for r in wpisy
    ]
    return zwijana_karta("clock", "Kanał i powtórki", "", _tabela(("kiedy", "oferta", "co się stało"), wiersze))
