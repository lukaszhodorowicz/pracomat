"""Magazyn kolejki scaleń: zgłoszenia w pliku SQLite w katalogu stanu (poza repozytorium)."""

from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path

KONCOWE = ("MERGED", "FAIL", "BLOCKED", "CANCELLED", "INFRA")
LIMIT_PROB = 5  # tyle nieudanych prób z rzędu kończy czekanie (błędy gh, scalenie, zlecenie wydania)

_SCHEMAT = """
CREATE TABLE IF NOT EXISTS zgloszenia (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo TEXT NOT NULL,
    pr INTEGER NOT NULL,
    head TEXT NOT NULL,
    review TEXT NOT NULL DEFAULT '',
    authorization TEXT NOT NULL DEFAULT '',
    requested_by TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'QUEUED',
    reason TEXT NOT NULL DEFAULT '',
    updated_head TEXT,
    update_from TEXT,
    update_main TEXT,
    merge_commit TEXT,
    release_requested INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    merge_attempts INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL,
    changed TEXT NOT NULL,
    UNIQUE (repo, pr, head)
)
"""
# Pola, które wolno zmieniać obrotowi kolejki (reszta to treść zgłoszenia, nie do ruszenia).
_ZMIENNE = (
    "state",
    "reason",
    "updated_head",
    "update_from",
    "update_main",
    "merge_commit",
    "release_requested",
    "attempts",
    "merge_attempts",
)
_PUBLICZNE = (
    "pr",
    "head",
    "state",
    "reason",
    "updated_head",
    "merge_commit",
    "release_requested",
    "repo",
    "review",
    "authorization",
    "requested_by",
    "attempts",
    "created",
    "changed",
)


def _teraz() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class Magazyn:
    """Zgłoszenia kolejki; każda zmiana jest od razu zapisana, więc przerwany obrót nie gubi stanu."""

    def __init__(self, katalog):
        self.katalog = Path(katalog).expanduser()
        self.katalog.mkdir(parents=True, exist_ok=True)
        self.baza = sqlite3.connect(
            self.katalog / "kolejka.sqlite3", timeout=30, isolation_level=None
        )
        self.baza.row_factory = sqlite3.Row
        self.baza.execute(_SCHEMAT)

    def zamknij(self) -> None:
        self.baza.close()

    def dodaj(self, z: dict) -> bool:
        """Dopisuje zgłoszenie w stanie QUEUED; False, gdy trójka repo+pr+head już jest (nic nie zmienia)."""
        teraz = _teraz()
        kursor = self.baza.execute(
            "INSERT OR IGNORE INTO zgloszenia (repo, pr, head, review, authorization, requested_by, created, changed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                z["repo"],
                z["pr"],
                z["head"],
                z["review"],
                z["authorization"],
                z["requested_by"],
                teraz,
                teraz,
            ),
        )
        return kursor.rowcount == 1

    def _jeden(self, zapytanie: str, parametry=()) -> dict | None:
        wiersz = self.baza.execute(zapytanie, parametry).fetchone()
        return dict(wiersz) if wiersz else None

    def wiersz(self, id_: int) -> dict:
        return self._jeden("SELECT * FROM zgloszenia WHERE id = ?", (id_,))

    def najstarsze_w_toku(self) -> dict | None:
        """Najstarsze zgłoszenie w stanie niekońcowym; tylko nim zajmuje się obrót."""
        znaki = ", ".join("?" for _ in KONCOWE)
        return self._jeden(
            f"SELECT * FROM zgloszenia WHERE state NOT IN ({znaki}) ORDER BY id LIMIT 1",
            KONCOWE,
        )

    def czekajace_na_wydanie(self) -> dict | None:
        """Najstarsze scalone zgłoszenie, dla którego wydanie nie jest jeszcze zlecone, a próby się nie skończyły."""
        return self._jeden(
            "SELECT * FROM zgloszenia WHERE state = 'MERGED' AND release_requested = 0 AND merge_commit IS NOT NULL"
            " AND attempts < ? ORDER BY id LIMIT 1",
            (LIMIT_PROB,),
        )

    def zapisz(self, z: dict, **zmiany) -> None:
        """Zapisuje podane pola zgłoszenia w bazie i w słowniku `z`."""
        nieznane = set(zmiany) - set(_ZMIENNE)
        if nieznane:
            raise ValueError(f"pola nie do zmiany: {sorted(nieznane)}")
        z.update(zmiany)
        pola = ", ".join(f"{p} = ?" for p in zmiany)
        self.baza.execute(
            f"UPDATE zgloszenia SET {pola}, changed = ? WHERE id = ?",
            (*zmiany.values(), _teraz(), z["id"]),
        )

    def lista(self) -> list[dict]:
        """Zgłoszenia dla `list`: `head` to zawsze commit zgłoszony, `release_requested` to true albo false."""
        wynik = []
        for wiersz in self.baza.execute("SELECT * FROM zgloszenia ORDER BY id"):
            z = {pole: wiersz[pole] for pole in _PUBLICZNE}
            z["release_requested"] = bool(z["release_requested"])
            wynik.append(z)
        return wynik
