"""Wejście magazynu ofert na lokalnym pliku SQLite (domyślne): tabela `oferty` z kolumnami jak w Baserow 625 i 624.

Klucz główny to (tab, id), jak w Baserow, więc reszta automatu (stan.db, strona, potok) działa bez zmian.
Kolumny: 13 pól czujki, wynik odsiewu (triaz, ocena_wstepna, powod_odsiewu, kanal, kanal_url,
research_szkic), work_mode, pobrano, stawka_od, stawka_do, status_aplikacji i zrodlo (skąd oferta). Plik
z wcześniejszej wersji schematu dostaje brakujące kolumny przy pierwszym otwarciu do zapisu. Status zapisuje jedno
UPDATE z warunkiem „status pusty”, więc dwa zapisy naraz nie nadpiszą się. Tryb tylko-do-odczytu
otwiera plik w `mode=ro` i nie tworzy go, gdy go brak (wtedy podpowiada import z Baserow).
"""

from __future__ import annotations

import datetime
import sqlite3
import threading
from pathlib import Path

from automat.magazyn_wspolne import (
    KOLUMNY_ODSIEWU,
    KOLUMNY_ODSIEWU_SKRYPT,
    POLA,
    POLA_PELNE,
    BazaMagazynu,
    BladMagazynu,
    OdmowaZapisu,
    klucz_oferty,
)
from automat import magazyn_sqlite_odsiew as so, oferty_fts
from automat.magazyn_sqlite_schemat import (
    KLUCZ_OFERTA_POLA,
    KOLUMNY_TEKSTOWE,
    identyfikator,
    SCHEMAT,
    WSTAW,
    _kol,
    _uzupelnij_kolumny,
)


class MagazynSqlite(BazaMagazynu):
    """SQLite: pełny interfejs magazynu na jednym pliku; jedno połączenie pod blokadą (serwer strony jest wielowątkowy)."""

    _kolumny_odsiewu = KOLUMNY_ODSIEWU

    def __init__(self, kon, tylko_odczyt: bool = False, plik: str | None = None):
        super().__init__(kon, tylko_odczyt)
        self.plik = str(plik or kon.dane["sqlite"]["plik"])
        self._blokada = threading.RLock()
        self._polaczenie = None
        self._kolumny_db: set[str] | None = None

    def _db(self, utworz: bool = False) -> sqlite3.Connection:
        """Połączenie z plikiem; brak pliku to błąd, chyba że `utworz` (tylko dopisywanie ofert zakłada plik)."""
        if self._polaczenie is not None:
            return self._polaczenie
        if self.plik == ":memory:":
            db = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            sciezka = Path(self.plik).expanduser()
            if not sciezka.is_file() and not (utworz and not self.tylko_odczyt):
                raise BladMagazynu(
                    f"brak pliku magazynu {sciezka}: zrób import z Baserow (bin/import-z-baserow.py) "
                    "albo sprawdź sqlite.plik w konfiguracji"
                )
            if self.tylko_odczyt:
                db = sqlite3.connect(f"file:{sciezka}?mode=ro", uri=True, check_same_thread=False)
            else:
                sciezka.parent.mkdir(parents=True, exist_ok=True)
                db = sqlite3.connect(sciezka, timeout=30, check_same_thread=False)
                db.execute("PRAGMA journal_mode=WAL")
        db.row_factory = sqlite3.Row
        if not self.tylko_odczyt:
            db.execute(SCHEMAT[0])
            _uzupelnij_kolumny(db)  # przed indeksami: indeks na kolumnie, której stary plik nie ma, by padł
            for instrukcja in SCHEMAT[1:]:
                db.execute(instrukcja)
            db.commit()
            oferty_fts.przygotuj(db)
        self._kolumny_db = {r[1] for r in db.execute("PRAGMA table_info(oferty)")}
        self._polaczenie = db
        return db

    def zamknij(self) -> None:
        with self._blokada:
            if self._polaczenie is not None:
                self._polaczenie.close()
                self._polaczenie = None
                self._kolumny_db = None

    def _zapytanie(self, sql: str, parametry=()) -> list:
        try:
            with self._blokada:
                return self._db().execute(sql, parametry).fetchall()
        except sqlite3.Error as e:
            raise BladMagazynu(f"odczyt magazynu SQLite nie powiódł się: {e}") from e

    def _zmien(self, sql: str, parametry=()) -> int:
        """Jedno polecenie zapisu w transakcji; zwraca liczbę zmienionych wierszy."""
        try:
            with self._blokada, self._db() as db:
                return db.execute(sql, parametry).rowcount
        except sqlite3.Error as e:
            raise BladMagazynu(f"zapis do magazynu SQLite nie powiódł się: {e}") from e

    @staticmethod
    def _oferta(w: sqlite3.Row, pola: dict) -> dict:
        klucze = set(w.keys())
        o = {k: str(w[_kol(k)] or "").strip() if _kol(k) in klucze else "" for k in pola}
        o.update(
            tab=int(w["tab"]),
            id=int(w["id"]),
            status=str(w["status_aplikacji"] or "").strip(),
        )
        return o

    def _kolumny_select(self, pola: dict) -> str:
        with self._blokada:
            self._db()
            jest = self._kolumny_db or set()
        wybrane = [identyfikator(_kol(k)) for k in pola if not jest or _kol(k) in jest]
        return ", ".join(wybrane)

    def _lista(self, warunek: str) -> list:
        kol = self._kolumny_select(POLA)
        sql = f"SELECT tab, id, status_aplikacji, {kol} FROM oferty WHERE {warunek} ORDER BY tab, id"
        return [
            self._oferta(w, POLA)
            for w in self._zapytanie(sql)
            if w["tab"] in self.kon.tabele
        ]

    def kandydaci(self) -> list:
        """Wiersze z pustym statusem aplikacji ze wszystkich tabel, z polami potrzebnymi do kolejki."""
        return self._lista("TRIM(status_aplikacji) = ''")

    def wyslane(self) -> list:
        """Wszystkie WYSŁANE ze wszystkich tabel; łapie też pisownię bez ogonka i małe litery."""
        return [
            o
            for o in self._lista(
                "SUBSTR(TRIM(status_aplikacji), 1, 3) = 'WYS' COLLATE NOCASE"
            )
            if o["status"]
        ]

    def _jeden(self, tab: int, wiersz: int, kolumny: str) -> sqlite3.Row:
        r = self._zapytanie(
            f"SELECT {kolumny} FROM oferty WHERE tab = ? AND id = ?", (tab, wiersz)
        )
        if not r:
            raise BladMagazynu(f"brak wiersza {tab}/{wiersz} w magazynie")
        return r[0]

    def status(self, tab: int, wiersz: int) -> str:
        """Bieżący status aplikacji jednego wiersza (pusty tekst, gdy brak)."""
        return str(
            self._jeden(tab, wiersz, "status_aplikacji")["status_aplikacji"] or ""
        ).strip()

    def wiersz(self, tab: int, wiersz: int) -> dict:
        """Pełny wiersz oferty dla potoku: pola kolejki plus opis, szkic researchu i tryb pracy."""
        if tab not in self.kon.tabele:
            raise BladMagazynu(f"tabela {tab} nie jest na liście sqlite.tabele")
        pola = {**POLA_PELNE, **{k: k for k in KOLUMNY_ODSIEWU_SKRYPT}}
        kol = self._kolumny_select(pola)
        w = self._jeden(tab, wiersz, f"tab, id, status_aplikacji, {kol}")
        wynik = self._oferta(w, POLA_PELNE)
        wynik.update({k: w[k] for k in KOLUMNY_ODSIEWU_SKRYPT if k in w.keys()})
        return wynik

    def znane_klucze(self) -> set:
        """Klucze (`job_id` albo adres) wszystkich ofert w magazynie."""
        klucze = {
            klucz_oferty({"job_id": r["job_id"], "url": r["url"]})
            for r in self._zapytanie("SELECT job_id, url FROM oferty")
        }
        klucze.discard("")
        return klucze

    def _zapisz_status(self, tab: int, wiersz: int, status: str, zrodlo: str) -> None:
        zmieniono = self._zmien(
            "UPDATE oferty SET status_aplikacji = ?, status_zrodlo = ? WHERE tab = ? AND id = ? AND TRIM(status_aplikacji) = ''",
            (status, zrodlo, tab, wiersz),
        )
        if zmieniono != 1:
            raise OdmowaZapisu(
                f"wiersz {tab}/{wiersz} dostał status w międzyczasie albo go nie ma"
            )

    def _wyczysc_status(self, tab: int, wiersz: int, obecny: str) -> None:
        zmieniono = self._zmien(
            "UPDATE oferty SET status_aplikacji = '', status_zrodlo = '' WHERE tab = ? AND id = ? AND status_aplikacji = ?",
            (tab, wiersz, obecny),
        )
        if zmieniono != 1:
            raise OdmowaZapisu(f"wiersz {tab}/{wiersz} zmienił status w międzyczasie albo go nie ma")

    def _zapisz_werdykt(self, tab: int, wiersz: int, pola: dict) -> None:
        ustaw = ", ".join(f"{identyfikator(_kol(k))} = ?" for k in pola)
        if (
            self._zmien(
                f"UPDATE oferty SET {ustaw} WHERE tab = ? AND id = ?",
                (*pola.values(), tab, wiersz),
            )
            != 1
        ):
            raise BladMagazynu(
                f"brak wiersza {tab}/{wiersz}: werdyktu nie ma gdzie zapisać"
            )

    def _dodaj(self, tab: int, oferty: list) -> None:
        self.wstaw(tab, oferty)

    def _wiersze_odsiewu(self, tab: int, wyslane: bool) -> list:
        return [
            so.wiersz(w, _kol) for w in self._zapytanie(*so.zapytanie(tab, wyslane))
        ]

    def wiersze_kopii(self, tab: int) -> list:
        """Wszystkie wiersze tabeli (także odrzucone) do odczytu gotowych wyników kopii."""
        return [so.wiersz(w, _kol) for w in self._zapytanie("SELECT * FROM oferty WHERE tab = ? ORDER BY id", (tab,))]

    def _zapisz_odsiew(self, tab: int, wpisy: list) -> int:
        return self._w_transakcji(lambda db: so.zapisz(db, tab, wpisy, _kol))

    def _dopisz(self, tab: int, oferty: list) -> int:
        """Znane klucze i zapis w jednej transakcji `BEGIN IMMEDIATE`: dwa procesy nie dopiszą tej samej oferty ani numeru."""
        return self._w_transakcji(
            lambda db: self._wstaw_w(db, tab, self._nowe(oferty, self._klucze_z(db)), False)
        )

    def _w_transakcji(self, praca):
        """Wykonuje `praca(db)` pod blokadą zapisu pliku; błąd SQLite to BladMagazynu, błąd pracy cofa całość."""
        with self._blokada:
            try:
                db = self._db(utworz=True)
                db.execute("BEGIN IMMEDIATE")
                try:
                    wynik = praca(db)
                except BaseException:
                    db.rollback()
                    raise
                db.commit()
                return wynik
            except sqlite3.Error as e:
                raise BladMagazynu(f"zapis do magazynu SQLite nie powiódł się: {e}") from e

    def wstaw(self, tab: int, oferty: list, zachowaj_id: bool = False) -> int:
        """Wstawia oferty do tabeli `tab`; z `zachowaj_id` (import) pomija te, których numer już jest. Zwraca liczbę wstawionych."""
        return self._w_transakcji(lambda db: self._wstaw_w(db, tab, oferty, zachowaj_id))

    @staticmethod
    def _wstaw_w(db: sqlite3.Connection, tab: int, oferty: list, zachowaj_id: bool) -> int:
        """Wstawia w otwartej transakcji. Import (`zachowaj_id`) przenosi wiersz dokładnie jak jest; dopisanie nadaje
        nowy numer (największy + 1) i datę `pobrano`, gdy jej brak."""
        wstawiane = [k for k in KOLUMNY_TEKSTOWE if k not in ("status_zrodlo", KLUCZ_OFERTA_POLA)
                     and k not in KOLUMNY_ODSIEWU_SKRYPT]
        sql = WSTAW.format(
            tryb="OR IGNORE" if zachowaj_id else "",
            kol=", ".join(identyfikator(_kol(k)) for k in wstawiane),
            znaki=", ".join("?" * len(wstawiane)),
        )
        teraz = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        nastepny = db.execute("SELECT COALESCE(MAX(id), 0) FROM oferty WHERE tab = ?", (tab,)).fetchone()[0]
        wstawiono = 0
        for o in oferty:
            if zachowaj_id:
                wiersz_id = int(o["id"])
            else:
                nastepny += 1
                wiersz_id = nastepny
            wartosci = [str(o.get(k) or "").strip() for k in wstawiane]
            if not zachowaj_id and not wartosci[wstawiane.index("pobrano")]:
                wartosci[wstawiane.index("pobrano")] = teraz
            wstawiono += db.execute(sql, (tab, wiersz_id, *wartosci)).rowcount
        return wstawiono

    @staticmethod
    def _klucze_z(db: sqlite3.Connection) -> set:
        klucze = {klucz_oferty({"job_id": r[0], "url": r[1]}) for r in db.execute("SELECT job_id, url FROM oferty")}
        klucze.discard("")
        return klucze
