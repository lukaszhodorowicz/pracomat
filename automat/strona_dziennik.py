"""Ekran Automat (`/dziennik`): praca automatu, zdrowie portali, koszty AI i historia cykli."""

from __future__ import annotations

import datetime
import functools
import sqlite3
from html import escape
from pathlib import Path

from automat import dziennik, kurs_nbp, limit_konta_panel, oferty_liczniki, rama, straznik_krokow, strona_cykl
from automat import strona_dziennik_dane as dane_mod
from automat import strona_dziennik_karty as karty_mod
from automat import strona_szablon as sz
from automat.strona_dziennik_historia import karta_historia
from automat.strona_dziennik_karty import ETYKIETY_OKIEN
from automat.strona_dziennik_koszty import WARUNEK_WYWOLANIA, koszty_okno
from automat.strona_dziennik_portale import karta_koszty, karta_portale
from automat.strona_dziennik_research import zmiany_kanalu, zmiany_researchu
from automat.strona_dziennik_tabele import komorki as _komorki, powod as _powod, tabela as _tabela, tabela_decyzji, zwijana_karta
from automat.strona_widok import Widok

PUSTO_BRAK_TABEL = "Tego dziennika jeszcze nie ma: pojawi się po pierwszym szukaniu."
DZIENNIK_CSS = (Path(__file__).with_name("dziennik.css")).read_text(encoding="utf-8")


def _bezpiecznie(f):
    """Brak tabel dziennika (baza tylko do odczytu przed pierwszym cyklem) daje pustą sekcję zamiast błędu."""

    @functools.wraps(f)
    def opakowana(w: Widok) -> str:
        try:
            return f(w)
        except sqlite3.OperationalError:
            return ""

    return opakowana


def _czas_lokalny(iso: str) -> datetime.datetime | None:
    try:
        t = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if strona_cykl.STREFA is not None and t.tzinfo is not None:
        t = t.astimezone(strona_cykl.STREFA)
    return t


def _dzien_i_godzina(czas: datetime.datetime, dzis: datetime.date, separator: str = " ") -> str:
    data = czas.date()
    if data == dzis:
        return f"dziś{separator}{czas:%H:%M}"
    if data == dzis - datetime.timedelta(days=1):
        return f"wczoraj{separator}{czas:%H:%M}"
    return f"{sz.formatuj_date(data)}{separator}{czas:%H:%M}"


def _czas_wysylki(iso: str, dzis: datetime.date, separator: str = " ") -> str:
    czas = _czas_lokalny(iso)
    return _dzien_i_godzina(czas, dzis, separator) if czas is not None else iso[:16].replace("T", " ")


@_bezpiecznie
def odkladanie(w: Widok) -> str:
    od = dziennik.od_daty(w.okno, w.dzis)
    wpisy = w.s.w_zamku(lambda db: db.execute(
        "SELECT czas, tab, wiersz, akcja, powod FROM decyzje "
        "WHERE akcja IN ('odloz', 'przywroc-odlozona') AND substr(czas,1,10)>=? ORDER BY id DESC",
        (od,),
    ).fetchall())
    if not wpisy:
        return ""
    tytuly = {(o["tab"], o["id"]): o["tytul"] for o in oferty_liczniki.katalog_ofert(w)}
    wiersze = [
        f'<li><time>{escape(r["czas"][:10])}</time> · {"Odłożono" if r["akcja"] == "odloz" else "Przywrócono"} '
        f'<a href="oferta/{r["tab"]}/{r["wiersz"]}">{escape(tytuly.get((r["tab"], r["wiersz"])) or f"Oferta {r["tab"]}/{r["wiersz"]}")}</a> · {escape(r["powod"])}</li>'
        for r in wpisy
    ]
    return zwijana_karta("clock", "Odłożone oferty", "Historia ręcznego i automatycznego odkładania ofert w wybranym okresie.", '<ul class="cv-dz-lista">' + "".join(wiersze) + "</ul>")


@_bezpiecznie
def pytania_agenta(w: Widok) -> str:
    lista = w.s.w_zamku(lambda db: db.execute(
        "SELECT koniec, model, wynik, powod, we_cache_odczyt, usd FROM kroki "
        "WHERE krok = 'agent_oferty' ORDER BY id DESC LIMIT 30"
    ).fetchall())
    if not lista:
        return ""
    wiersze = [
        "<tr>" + _komorki(
            escape(_czas_wysylki(r["koniec"], w.dzis)),
            escape(r["model"]),
            "Odpowiedź" if r["wynik"] == "ok" else "Błąd",
            _powod(r["powod"]),
            str(r["we_cache_odczyt"]),
            f"{r['usd']:.4f} USD",
        ) + "</tr>"
        for r in lista
    ]
    tabela = _tabela(("kiedy", "model", "wynik", "szczegóły", "Tokeny odczytane z pamięci podręcznej", "koszt"), wiersze)
    return zwijana_karta("message-question", "Zapytaj agenta", "Ostatnie pytania zadane Asystentowi o oferty.", tabela)


@_bezpiecznie
def dziennik_decyzji(w: Widok) -> str:
    """Ostatnie decyzje z tabeli `decyzje`, pokazujące autora (`agent:<nazwa>`, `wlasciciel:strona`, `automat`) i uzasadnienie."""
    tab = tabela_decyzji(w.s, lambda iso: _czas_wysylki(iso, w.dzis))
    return zwijana_karta("list-check", "Dziennik decyzji", "Ostatnie pięćdziesiąt decyzji właściciela, agenta i automatu.", tab) if tab else ""


def archiwum(w: Widok) -> str:
    """Dostęp do dodatkowych dzienników poza ekranem pracy automatu."""
    if w.okno not in dziennik.OKNA:
        w.okno = "dzis"
    tresc = (
        odkladanie(w) + zmiany_researchu(w, _czas_wysylki) + zmiany_kanalu(w, _czas_wysylki)
        + pytania_agenta(w) + dziennik_decyzji(w)
    )
    return rama.zloz(
        w, "Archiwum pracy automatu", "dziennik",
        f'<div class="cv-dziennik dashboard-stack">{tresc or "Brak wpisów w tym okresie."}</div>',
        css_ekranu=DZIENNIK_CSS,
    )


def okna(w: Widok) -> str:
    return karty_mod.przelacznik_okresu(w.okno)


def _ma_wiersz(w: Widok, sql: str) -> bool:
    try:
        return bool(w.s.w_zamku(lambda db: db.execute(sql).fetchone()))
    except sqlite3.OperationalError:
        return False


def _nastepny_termin(w: Widok) -> str:
    cel, juz_pora = w.nastepne_szukanie
    return "oczekuje" if juz_pora else cel.strftime("%H:%M")


def fragment_paska(w: Widok) -> dict:
    """Fragment odświeżania pigułki stanu cyklu na ekranie Automat (`fragment/pasek/dziennik`)."""
    katalog = Path(w.kon["sciezki.stan_db"]).expanduser().parent
    try:
        ostatni = w.s.w_zamku(dziennik.ostatni_cykl)
        aktywny = w.s.w_zamku(lambda db: strona_cykl.aktywny(db, katalog))
    except sqlite3.OperationalError:
        ostatni, aktywny = None, None
    nastepne = "" if aktywny or not ostatni else _nastepny_termin(w)
    klasa, tip, wnetrze, trwa = karty_mod.stan_paska_cyklu(
        aktywny, ostatni, nastepne, lambda c: _czas_wysylki(c["czas_koniec"], w.dzis, ", ")
    )
    return {"html": wnetrze, "klasa": klasa, "podpowiedz": tip, "dalej": trwa}


def _incydenty_potoku(w: Widok) -> str:
    lista = straznik_krokow.pozycje(w.s)
    if not lista:
        return ""
    wiersze = []
    for p in lista:
        etykieta = "Oferta utknęła" if p["rodzaj"] == "oferta_utknela" else "Błąd kroku"
        oferta = escape(p["tytul"] or f'Oferta {p["oferta"]}')
        od = escape(_czas_wysylki(p["od_kiedy"], w.dzis))
        wiersze.append(
            f'<li><a href="oferta/{p["oferta"]}">{oferta}</a> · {etykieta} · '
            f'{escape(p["krok"])} · {escape(p["przyczyna"])} · od {od}</li>'
        )
    return (
        '<section class="cv-card"><h2 class="cv-card-title">Kroki potoku do sprawdzenia</h2>'
        '<ul class="cv-dz-lista">' + "".join(wiersze) + "</ul></section>"
    )


def strona_dziennik(w: Widok, zapytanie: dict | None = None) -> str:
    """Składa cały ekran Automat (`/dziennik`) we wspólnej ramie nowego wyglądu."""
    if w.okno not in dziennik.OKNA:
        w.okno = "dzis"
    zap = zapytanie or {}
    filtr = "uwaga" if (zap.get("filtr") or [""])[0] == "uwaga" else "wszystkie"
    rozwin = (zap.get("portale") or [""])[0] == "wszystkie"
    zak = (zap.get("zakladka") or ["cykle"])[0]
    if zak not in ("cykle", "modele", "wysylki"):
        zak = "cykle"

    od = dziennik.od_daty(w.okno, w.dzis)
    etykieta_okna = dict(ETYKIETY_OKIEN).get(w.okno, "Dziś")
    katalog = Path(w.kon["sciezki.stan_db"]).expanduser().parent

    brak_tabel = False
    try:
        dane_portali = w.s.w_zamku(lambda db: dane_mod.portale_okno(db, od))
        dane_cykli = w.s.w_zamku(lambda db: dane_mod.cykle_szczegoly(db, 6))
        koszty_dane = w.s.w_zamku(lambda db: koszty_okno(db, od))
        podsumowanie = w.s.w_zamku(lambda db: dane_mod.cykle_podsumowanie(db, od))
        aktywny = w.s.w_zamku(lambda db: strona_cykl.aktywny(db, katalog))
    except sqlite3.OperationalError:
        brak_tabel = True
        dane_portali, dane_cykli, aktywny = [], [], None

    nastepne = "" if aktywny or not dane_cykli else _nastepny_termin(w)
    pasek_lewa, pasek_prawa = karty_mod.pasek_gorny(
        w.okno, aktywny, dane_cykli[0] if dane_cykli else None, nastepne,
        lambda c: _czas_wysylki(c["czas_koniec"], w.dzis, ", "), filtr, rozwin, zak,
    )

    ma_inne = (not brak_tabel) and (
        _ma_wiersz(w, f"SELECT 1 FROM kroki WHERE {WARUNEK_WYWOLANIA} LIMIT 1")
        or _ma_wiersz(w, "SELECT 1 FROM wysylki LIMIT 1")
    )

    if brak_tabel or (not dane_cykli and not dane_portali and not aktywny and not ma_inne):
        kom = PUSTO_BRAK_TABEL if brak_tabel else "Automat nie wykonał jeszcze żadnego cyklu"
        cialo = karty_mod.widok_pusty(kom)
    else:
        koszty_dane["kurs_nbp"] = kurs_nbp.aktualny(w.s)
        cialo = (
            karty_mod.karty_kpi(w.okno, etykieta_okna, koszty_dane, dane_portali, podsumowanie, zak)
            + karta_portale(dane_portali, w.okno, etykieta_okna, filtr, rozwin, zak, lambda iso: _czas_wysylki(iso, w.dzis))
            + '<div class="bottom-grid">'
            + karta_koszty(koszty_dane, etykieta_okna)
            + karta_historia(
                w, dane_cykli, aktywny, zak, filtr, rozwin,
                lambda c: _czas_wysylki(c["cykl"], w.dzis, ", ").capitalize(), _czas_wysylki,
            )
            + "</div>"
        )

    return rama.zloz(
        w,
        "Praca automatu i koszty",
        "dziennik",
        f'<div class="cv-dziennik dashboard-stack" id="cv-dziennik">{limit_konta_panel.element(w.kon)}{_incydenty_potoku(w)}{cialo}</div>',
        css_ekranu=DZIENNIK_CSS,
        pasek_lewa=pasek_lewa,
        pasek_prawa=pasek_prawa,
    )
