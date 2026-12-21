"""Wspólny zamek RLock dla jednego połączenia SQLite w `Stan` oraz osłona połączenia i kursora.

Jedna instancja `Stan` bywa używana z wielu wątków (np. równoległe żądania panelu), a `sqlite3.Connection`
bez synchronizacji daje „API misuse”. Dekoratory `pod_zamkiem` / `pod_zamkiem_stanu` i `PolaczeniePodZamkiem`
pilnują, żeby każda operacja na wspólnym połączeniu szła pod tym samym zamkiem `Stan._zamek`.
"""

from __future__ import annotations

import functools
import sqlite3
import threading


def pod_zamkiem(metoda):
    """Dekorator metody `Stan`: wykonuje metodę pod `self._zamek`."""

    @functools.wraps(metoda)
    def owinieta(self, *a, **k):
        with self._zamek:
            return metoda(self, *a, **k)

    owinieta._pod_zamkiem = True
    return owinieta


def pod_zamkiem_stanu(metoda):
    """Dekorator metody klas pomocniczych (np. `Wysylki`): przekazuje `db` w ramach `self.s.w_zamku`."""

    @functools.wraps(metoda)
    def owinieta(self, *a, **k):
        return self.s.w_zamku(lambda db: metoda(self, db, *a, **k))

    return owinieta


class KursorPodZamkiem:
    """Kursor SQLite trzymający wspólny zamek `Stan` przy każdym odczycie z bazy."""

    def __init__(self, kursor: sqlite3.Cursor, zamek: threading.RLock):
        self._kursor = kursor
        self._zamek = zamek

    def execute(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            self._kursor.execute(*a, **k)
            return self

    def executemany(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            self._kursor.executemany(*a, **k)
            return self

    def executescript(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            self._kursor.executescript(*a, **k)
            return self

    def fetchone(self):
        with self._zamek:
            return self._kursor.fetchone()

    def fetchall(self):
        with self._zamek:
            return self._kursor.fetchall()

    def fetchmany(self, size=None):
        with self._zamek:
            return self._kursor.fetchmany() if size is None else self._kursor.fetchmany(size)

    def close(self) -> None:
        with self._zamek:
            self._kursor.close()

    def __iter__(self):
        return self

    def __next__(self):
        with self._zamek:
            return next(self._kursor)

    def __getattr__(self, nazwa: str):
        with self._zamek:
            return getattr(self._kursor, nazwa)


class PolaczeniePodZamkiem:
    """Połączenie SQLite owinięte wspólnym zamkiem `Stan` (ten sam RLock co na metodach)."""

    def __init__(self, polaczenie: sqlite3.Connection, zamek: threading.RLock):
        self._polaczenie = polaczenie
        self._zamek = zamek

    def cursor(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            return KursorPodZamkiem(self._polaczenie.cursor(*a, **k), self._zamek)

    def execute(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            return KursorPodZamkiem(self._polaczenie.execute(*a, **k), self._zamek)

    def executemany(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            return KursorPodZamkiem(self._polaczenie.executemany(*a, **k), self._zamek)

    def executescript(self, *a, **k) -> KursorPodZamkiem:
        with self._zamek:
            return KursorPodZamkiem(self._polaczenie.executescript(*a, **k), self._zamek)

    def commit(self) -> None:
        with self._zamek:
            self._polaczenie.commit()

    def rollback(self) -> None:
        with self._zamek:
            self._polaczenie.rollback()

    def close(self) -> None:
        with self._zamek:
            self._polaczenie.close()

    def backup(self, cel, *a, **k) -> None:
        with self._zamek:
            docelowe = cel._polaczenie if isinstance(cel, PolaczeniePodZamkiem) else cel
            self._polaczenie.backup(docelowe, *a, **k)

    @property
    def row_factory(self):
        with self._zamek:
            return self._polaczenie.row_factory

    @row_factory.setter
    def row_factory(self, wartosc) -> None:
        with self._zamek:
            self._polaczenie.row_factory = wartosc

    def __enter__(self):
        self._zamek.acquire()
        try:
            self._polaczenie.__enter__()
        except BaseException:
            self._zamek.release()
            raise
        return self

    def __exit__(self, *a):
        try:
            return self._polaczenie.__exit__(*a)
        finally:
            self._zamek.release()

    def __getattr__(self, nazwa: str):
        with self._zamek:
            return getattr(self._polaczenie, nazwa)
