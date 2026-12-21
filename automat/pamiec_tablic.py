"""Pamięć tablic ofert firm w `stan.db`: znormalizowana firma -> system rekrutacyjny i adres tablicy (D-2026-12-16-07).

Wpis powstaje po każdym potwierdzonym adresie (skrypt, ChatGPT, wybór właściciela) i przy pierwszym uruchomieniu
z adresów już zapisanych w bazie ofert; kanał pośrednika nigdy nie trafia do pamięci. Nazwę firmy normalizuje ta sama funkcja, której odsiew używa dla firm
(`odsiew.bramki._normalizuj_firme`). Zamek na firmę sprawia, że druga oferta tej samej firmy czeka na wynik
pierwszej i bierze go z pamięci, zamiast szukać od nowa.
"""

from __future__ import annotations

import datetime
import re
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlsplit

from automat import tablice_ats
from automat.dopasowanie_kanalu import host, w_domenie

SCHEMAT = (
    "CREATE TABLE IF NOT EXISTS pamiec_tablic (firma TEXT PRIMARY KEY, nazwa TEXT NOT NULL DEFAULT '', "
    "system TEXT NOT NULL DEFAULT '', tablica TEXT NOT NULL, zrodlo TEXT NOT NULL DEFAULT '', "
    "data TEXT NOT NULL DEFAULT '');"
    "CREATE TABLE IF NOT EXISTS pamiec_tablic_stan (klucz TEXT PRIMARY KEY, wartosc TEXT NOT NULL DEFAULT '');"
)
ZRODLA = ("skrypt", "chatgpt", "właściciel", "potok", "baza ofert")
_BIEZACA: ContextVar = ContextVar("pamiec_tablic", default=None)
_ZAMEK_BAZY = threading.Lock()


def klucz_firmy(firma: str) -> str:
    """Znormalizowana nazwa firmy funkcją odsiewu (bez form prawnych z ustawień `wzorce.koncowki_firm`)."""
    from odsiew.bramki import _normalizuj_firme

    return _normalizuj_firme(firma or "")


def _teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class PamiecTablic:
    """Odczyt, zapis i usuwanie wpisów pamięci w jednej bazie SQLite."""

    def __init__(self, sciezka) -> None:
        self.sciezka = Path(sciezka).expanduser()

    @contextmanager
    def _db(self):
        with _ZAMEK_BAZY:
            self.sciezka.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(str(self.sciezka), timeout=30)
            try:
                db.executescript(SCHEMAT)
                yield db
                db.commit()
            finally:
                db.close()

    def odczytaj(self, firma: str) -> dict | None:
        klucz = klucz_firmy(firma)
        if not klucz:
            return None
        with self._db() as db:
            r = db.execute("SELECT firma, nazwa, system, tablica, zrodlo, data FROM pamiec_tablic WHERE firma = ?",
                           (klucz,)).fetchone()
        return dict(zip(("firma", "nazwa", "system", "tablica", "zrodlo", "data"), r)) if r else None

    def zapisz(self, firma: str, system: str, tablica: str, zrodlo: str, data: str = "") -> bool:
        """Zapisuje tablicę firmy; adres stanowiska nigdy nie trafia do pamięci (tylko tablica)."""
        klucz = klucz_firmy(firma)
        if not klucz or not host(tablica):
            return False
        with self._db() as db:
            db.execute(
                "INSERT INTO pamiec_tablic (firma, nazwa, system, tablica, zrodlo, data) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(firma) DO UPDATE SET nazwa=excluded.nazwa, system=excluded.system, "
                "tablica=excluded.tablica, zrodlo=excluded.zrodlo, data=excluded.data",
                (klucz, firma, system or "", tablica, zrodlo, data or _teraz()),
            )
        return True

    def zapamietaj_adres(self, firma: str, url: str, zrodlo: str, *, tablica: str = "", data: str = "") -> bool:
        """Wyznacza tablicę z potwierdzonego adresu stanowiska (albo bierze podaną stronę tablicy) i ją zapisuje."""
        if not url or posredni(url):
            return False
        wyznaczona = tablica_z_adresu(firma, url)
        if wyznaczona is None:
            if not tablica or posredni(tablica):
                return False
            # Strona, na której skrypt znalazł odsyłacz (np. kariera firmy z ofertami w eRecruiterze), czyta się
            # jak zwykłą stronę tablicy, bez względu na system stanowiska.
            wyznaczona = ("strona", tablica)
        return self.zapisz(firma, *wyznaczona, zrodlo, data)

    def usun(self, firma: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM pamiec_tablic WHERE firma = ?", (klucz_firmy(firma),))

    def wypelniona(self) -> bool:
        with self._db() as db:
            return bool(db.execute("SELECT 1 FROM pamiec_tablic_stan WHERE klucz = 'wypelniono'").fetchone())

    def oznacz_wypelnienie(self, liczba: int) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO pamiec_tablic_stan (klucz, wartosc) VALUES ('wypelniono', ?)",
                       (f"{_teraz()} ({liczba})",))


_SEGMENT_LISTY = re.compile(r"^(?:jobs|careers?|kariera|praca|oferty(?:-pracy)?|vacancies|positions)$", re.I)


def lista_ofert_firmy(firma: str, url: str) -> str:
    """Lista ofert nad adresem stanowiska w nieznanym systemie (np. kariera.firma.pl/praca/<rola> -> …/praca).

    Tylko na stronie z nazwą firmy w adresie; pojedyncze `/job/` (stanowisko w Phenom, SuccessFactors) nie jest listą.
    """
    czesci = urlsplit(url)
    sciezka = [c for c in czesci.path.split("/") if c]
    for i, segment in enumerate(sciezka[:-1]):
        if _SEGMENT_LISTY.match(segment):
            lista = f"{czesci.scheme}://{czesci.netloc}/" + "/".join(sciezka[: i + 1])
            return lista if firma_w_tablicy(firma, lista) and not posredni(lista) else ""
    return ""


def tablica_z_adresu(firma: str, url: str) -> tuple[str, str] | None:
    """(system, tablica) z adresu stanowiska albo listy z parametrami roli; None, gdy tablicy nie da się wyznaczyć.

    Znany system daje tablicę bez stanowiska i parametrów (np. wyszukiwarka UKG ?q=… -> tablica UKG); nieznany system
    tylko listę ofert z nazwą firmy w adresie, także gdy adres jest samą listą z parametrem (np. /careers?q=…).
    """
    if not url or posredni(url):
        return None
    if rozp := tablice_ats.rozpoznaj(url):
        return rozp
    if lista := lista_ofert_firmy(firma, url):
        return "strona", lista
    czesci = urlsplit(url)
    bez_parametrow = f"{czesci.scheme}://{czesci.netloc}{czesci.path}"
    if czesci.path.strip("/") and tablice_ats.ogolna_strona(url) and firma_w_tablicy(firma, bez_parametrow):
        return "strona", bez_parametrow
    return None


def kanal_posrednika(opis: str) -> bool:
    """Kanał oznaczony jako pośrednika („kanał pośrednika — pogłębić w sesji”): nigdy nie jest tablicą firmy."""
    return "pośrednik" in str(opis or "").lower()


def posredni(url: str) -> bool:
    """Adres portalu z ogłoszeniami albo LinkedIna: nigdy nie jest tablicą firmy."""
    from automat.rozstrzygniecia_kanal import portal_dla_adresu

    h = host(url)
    return not h or w_domenie(h, "linkedin.com") or bool(portal_dla_adresu(url))


def firma_w_tablicy(firma: str, tablica: str) -> bool:
    """Czy adres tablicy nosi nazwę firmy z oferty (konto w subdomenie, ścieżce albo domena firmy)."""
    from odsiew.bramki import _slowa_normalizacji

    slowa = klucz_firmy(firma).split()
    adres = "".join(_slowa_normalizacji(tablica.split("://", 1)[-1]))
    return bool(slowa) and ("".join(slowa) in adres or any(len(s) >= 4 and s in adres for s in slowa))


def wypelnij_z_ofert(pamiec: PamiecTablic, wiersze) -> int:
    """Pierwsze uruchomienie: tablice z adresów `Kanał URL` już zapisanych w bazie ofert, bez modelu i sieci.

    Tablicę wyznacza ta sama reguła co przy zwykłym zapisie (`tablica_z_adresu`). Pomija portale z ogłoszeniami
    i każdy kanał oznaczony jako pośrednika, także z nazwą firmy w adresie; przy kilku tablicach firmy wygrywa najnowsza.
    """
    if pamiec.wypelniona():
        return 0
    najnowsze: dict[str, tuple[str, dict]] = {}
    for w in wiersze:
        url = str(w.get("Kanał URL") or w.get("kanal_url") or "").strip()
        firma = str(w.get("Company") or w.get("firma") or "").strip()
        if kanal_posrednika(w.get("Kanał") or w.get("kanal")) or not klucz_firmy(firma):
            continue
        if not (wyznaczona := tablica_z_adresu(firma, url)):
            continue
        data = str(w.get("Pobrano") or w.get("pobrano") or "")
        klucz = klucz_firmy(firma)
        if klucz not in najnowsze or data >= najnowsze[klucz][0]:
            najnowsze[klucz] = (data, {"firma": firma, "tablica": wyznaczona, "data": data})
    zapisane = sum(pamiec.zapisz(d["firma"], *d["tablica"], "baza ofert", d["data"]) for _, d in najnowsze.values())
    pamiec.oznacz_wypelnienie(zapisane)
    return zapisane


class ZamekFirm:
    """Single-flight na firmę: druga oferta tej samej firmy czeka, aż pierwsza skończy szukanie adresu."""

    def __init__(self, przy_czekaniu=None) -> None:
        self._cond = threading.Condition()
        self._w_toku: set[str] = set()
        self._przy_czekaniu = przy_czekaniu  # wywołanie tuż przed czekaniem (w testach zdarzenie zamiast zegara)

    @contextmanager
    def firma(self, firma: str):
        klucz = klucz_firmy(firma)
        if not klucz:
            yield
            return
        with self._cond:
            while klucz in self._w_toku:
                if self._przy_czekaniu is not None:
                    self._przy_czekaniu(klucz)
                self._cond.wait()
            self._w_toku.add(klucz)
        try:
            yield
        finally:
            with self._cond:
                self._w_toku.discard(klucz)
                self._cond.notify_all()


ZAMEK = ZamekFirm()


@contextmanager
def uzyj(sciezka):
    """Ustawia pamięć tablic dla szukania adresu w bieżącym wątku; brak ścieżki wyłącza pamięć."""
    token = _BIEZACA.set(PamiecTablic(sciezka) if sciezka else None)
    try:
        yield _BIEZACA.get()
    finally:
        _BIEZACA.reset(token)


def biezaca() -> PamiecTablic | None:
    return _BIEZACA.get()


def zapamietaj_z_potoku(kon, firma: str, url: str, zrodlo: str) -> bool:
    """Zapis tablicy po adresie potwierdzonym w potoku oferty (np. wybranym przez właściciela); błąd bazy pomija."""
    from odsiew.kopie_wyniki import sciezka_stan_db

    try:
        sciezka = sciezka_stan_db(kon) if kon is not None else None
        return bool(sciezka) and PamiecTablic(sciezka).zapamietaj_adres(firma, url, zrodlo)
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return False


def przygotuj(sciezka, magazyn, tabele) -> int:
    """Jednorazowe wypełnienie pamięci z bazy ofert przed pierwszym szukaniem adresów; błąd nie zatrzymuje kroku."""
    if not sciezka:
        return 0
    try:
        pamiec = PamiecTablic(sciezka)
        if pamiec.wypelniona():
            return 0
        from odsiew import kopie_wyniki

        wiersze = [w for tab in tabele for w in kopie_wyniki.wiersze_tabeli_kopii(magazyn, tab)]
        return wypelnij_z_ofert(pamiec, wiersze)
    except (sqlite3.Error, OSError, ValueError, AttributeError, TypeError):
        return 0
