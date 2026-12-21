"""Wycofanie historycznej blokady researchu i jednorazowe przywrócenie ofert do pisania."""

import json
import re

RODZAJ = "konkurent w edukacji AI"
POWOD = f"Wznowiono ofertę po wycofaniu blokady „{RODZAJ}”."
WPIS_POMINIECIA = "blokada-research-pominieta"
MIGRACJA = "cv-match-65-json"
BRAK_PLIKU = "research: agent nie zapisał research-firmy.md"


def wycofana(blokada):
    return isinstance(blokada, dict) and str(blokada.get("rodzaj", "")).strip().casefold() == RODZAJ.casefold()


def _wycofana_w_powodzie(powod):
    powod = powod.strip()
    prefiks = f"research: {RODZAJ}".casefold()
    if powod.casefold() == prefiks or powod.casefold().startswith(prefiks + ":"):
        return True
    if not powod.casefold().startswith(BRAK_PLIKU.casefold() + ":"):
        return False

    # Powód zawiera końcówkę odpowiedzi agenta, czasem z zamykającym ogrodzeniem Markdown.
    odpowiedz = powod.split(":", 2)[2].removesuffix("```").rstrip()
    for poczatek in re.finditer(r'\{\s*"blokada"\s*:', odpowiedz):
        try:
            dane = json.loads(odpowiedz[poczatek.start():])
        except json.JSONDecodeError:
            continue
        return wycofana(dane["blokada"])
    return False


def przywroc(db, *, zatrzymana, cv_w_toku, czas, poziom):
    """Przywraca oferty i zapisuje decyzje wraz ze znacznikiem migracji w jednej transakcji."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        wykonana = db.execute("SELECT 1 FROM migracje WHERE nazwa=?", (MIGRACJA,)).fetchone()
        if wykonana:
            return
        kandydaci = db.execute(
            "SELECT tab, wiersz, zrodlo, powod FROM aplikacje WHERE stan=? AND trim(powod) LIKE 'research:%'",
            (zatrzymana,),
        ).fetchall()
        oferty = [o for o in kandydaci if _wycofana_w_powodzie(o["powod"])]
        db.executemany(
            "UPDATE aplikacje SET stan=?, powod=?, zmieniono=? WHERE tab=? AND wiersz=?",
            [(cv_w_toku, POWOD, czas, o["tab"], o["wiersz"]) for o in oferty],
        )
        db.executemany(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom) "
            "VALUES (?, ?, ?, 'przejscie', ?, ?, ?, ?, ?)",
            [(czas, o["tab"], o["wiersz"], zatrzymana, cv_w_toku, POWOD, o["zrodlo"], poziom) for o in oferty],
        )
        db.execute("INSERT INTO migracje (nazwa) VALUES (?)", (MIGRACJA,))
