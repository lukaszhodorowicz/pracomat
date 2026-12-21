"""Jednorazowe wznowienie ofert zatrzymanych na kroku kanału oraz oznaczanie powtórek („dubel wiersza …”)."""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path

MIGRACJA = "cv-match-76"
POWOD = "Wznowiono ofertę po zdjęciu blokady braku formularza."
AKCJA_POWTORKA = "migracja-kanal-powtorka"

POWODY_DO_WZNOWIENIA: tuple[str, ...] = (
    "kanał: brak darmowej ścieżki aplikowania",
    "kanał prowadzi do innej oferty",
    "kanał prowadzi do innej firmy",
    "kanał: firma i tytuł niepotwierdzone",
    "kanał: firma niepotwierdzona",
    "kanał: zwiad znalazł niepewny adres",
)
RX_DUBEL = re.compile(r"\bdubel wiersza\s+(\d+/\d+)\b", re.IGNORECASE)
RX_POWTORKA = re.compile(r"\bpowtórka oferty\s+(\d+/\d+)\b", re.IGNORECASE)


def numer_zatrzymanej_powtorki(powod: str) -> str:
    """Czyta numer oryginału z powodu nadanego przy zatrzymaniu na kroku kanału."""
    m = RX_POWTORKA.match(powod)
    return m.group(1) if m else ""


def numer_powtorki(tekst: str) -> str:
    """Zwraca numer oferty źródłowej (`tab/wiersz`) z „dubel wiersza …” albo „powtórka oferty …”; inaczej pusty tekst."""
    t = str(tekst or "")
    for rx in (RX_POWTORKA, RX_DUBEL):
        if m := rx.search(t):
            return m.group(1)
    return ""


def powtorka_oferty(o: dict | None, powod: str = "") -> str:
    """Numer oferty źródłowej, której powtórką jest oferta `o` (po powodzie, ocenie wstępnej albo kanale)."""
    if ref := numer_powtorki(powod):
        return ref
    dane = o or {}
    for pole in ("ocena", "ocena_wstepna", "kanal", "powod_odsiewu"):
        if ref := numer_powtorki(str(dane.get(pole) or "")):
            return ref
    return ""


def _czy_powod_do_wznowienia(stan_wiersza: str, powod: str) -> bool:
    p = " ".join(str(powod or "").split()).lower()
    if stan_wiersza == "DECYZJA" and p.startswith("czeka na decyzję:"):
        p = p.split(":", 1)[1].strip()
    return any(p.startswith(pref) for pref in POWODY_DO_WZNOWIENIA)


def _duble_z_oferty_db(sciezka_stan: Path | None, klucze: list[tuple[int, int]]) -> dict[tuple[int, int], str]:
    """Odczytuje ewentualne wpisy „dubel wiersza …” z `oferty.db` obok `stan.db` (tylko do odczytu)."""
    if not sciezka_stan or not klucze:
        return {}
    oferty_db = Path(sciezka_stan).parent / "oferty.db"
    if not oferty_db.is_file():
        return {}
    wynik: dict[tuple[int, int], str] = {}
    try:
        with closing(sqlite3.connect(f"file:{oferty_db}?mode=ro", uri=True)) as odb:
            for tab, wid in klucze:
                r = odb.execute(
                    "SELECT ocena_wstepna, kanal FROM oferty WHERE tab=? AND id=?",
                    (tab, wid),
                ).fetchone()
                if not r:
                    continue
                if ref := (numer_powtorki(r[0]) or numer_powtorki(r[1])):
                    wynik[(tab, wid)] = ref
    except sqlite3.Error:
        return {}
    return wynik


def przywroc(
    db,
    *,
    zatrzymana,
    cv_w_toku,
    czas,
    poziom,
    decyzja: str = "DECYZJA",
    sciezka_stan: Path | None = None,
) -> None:
    """Przywraca oferty zatrzymane przez brak/niezgodność formularza; powtórki zostawia z numerem pierwowzoru."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM migracje WHERE nazwa=?", (MIGRACJA,)).fetchone():
            return
        kandydaci = [
            o
            for o in db.execute(
                "SELECT tab, wiersz, stan, zrodlo, powod FROM aplikacje WHERE stan IN (?, ?)",
                (zatrzymana, decyzja),
            ).fetchall()
            if _czy_powod_do_wznowienia(o["stan"], o["powod"])
        ]
        bez_ref = [(o["tab"], o["wiersz"]) for o in kandydaci if not numer_powtorki(o["powod"])]
        z_oferty = _duble_z_oferty_db(sciezka_stan, bez_ref)

        do_wznowienia, powtorki = [], []
        for o in kandydaci:
            ref = numer_powtorki(o["powod"]) or z_oferty.get((o["tab"], o["wiersz"]), "")
            if ref:
                powtorki.append((o, ref))
            else:
                do_wznowienia.append(o)

        db.executemany(
            "UPDATE aplikacje SET stan=?, powod=?, zmieniono=? WHERE tab=? AND wiersz=?",
            [(cv_w_toku, POWOD, czas, o["tab"], o["wiersz"]) for o in do_wznowienia],
        )
        db.executemany(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom) "
            "VALUES (?, ?, ?, 'przejscie', ?, ?, ?, ?, ?)",
            [(czas, o["tab"], o["wiersz"], o["stan"], cv_w_toku, POWOD, o["zrodlo"], poziom) for o in do_wznowienia],
        )
        db.executemany(
            "UPDATE aplikacje SET stan=?, powod=?, zmieniono=? WHERE tab=? AND wiersz=?",
            [(zatrzymana, f"powtórka oferty {ref}", czas, o["tab"], o["wiersz"]) for o, ref in powtorki],
        )
        db.executemany(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    czas,
                    o["tab"],
                    o["wiersz"],
                    AKCJA_POWTORKA,
                    o["stan"],
                    zatrzymana,
                    f"Powtórka oferty {ref} — nie wznowiono pisania.",
                    o["zrodlo"],
                    poziom,
                )
                for o, ref in powtorki
            ],
        )
        db.execute("INSERT INTO migracje (nazwa) VALUES (?)", (MIGRACJA,))
