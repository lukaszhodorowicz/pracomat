"""Jednorazowa migracja ofert zatrzymanych na „sprzeczność w bazie: nie udało się wskazać wpisów” do pytań A/B (DECYZJA)."""

from __future__ import annotations

import re
from pathlib import Path

MIGRACJA = "cv-match-77"
POWOD_PREFIKS = "sprzeczność w bazie: nie udało się wskazać"
_RX_PARA_Z_POWODU = re.compile(
    r"nie znaleziono w baza-nowa:\s*"
    r"A\s*\((?P<pa>[^:()]+?)(?::(?P<la>\d+))?(?::\s*„(?P<ta>[^”]*)”)?\)\s*,\s*"
    r"B\s*\((?P<pb>[^:()]+?)(?::(?P<lb>\d+))?(?::\s*„(?P<tb>[^”]*)”)?\)",
    re.IGNORECASE,
)
_RX_RUNDA = re.compile(r"^r(\d+)-")


def _czy_powod_sprzecznosci(powod: str) -> bool:
    return " ".join(str(powod or "").split()).lower().startswith(POWOD_PREFIKS)


def _pary_z_powodu(powod: str) -> list[dict]:
    """Wyciąga kompletne pary A/B zapisane w powodzie zatrzymania (`_opis_niewskazanej`)."""
    pary: list[dict] = []
    for m in _RX_PARA_Z_POWODU.finditer(str(powod or "")):
        pary.append(
            {
                "temat": "",
                "wpis_a": {
                    "plik": (m.group("pa") or "").strip(),
                    "linia": int(m.group("la")) if m.group("la") else None,
                    "tresc": (m.group("ta") or "").strip(),
                },
                "wpis_b": {
                    "plik": (m.group("pb") or "").strip(),
                    "linia": int(m.group("lb")) if m.group("lb") else None,
                    "tresc": (m.group("tb") or "").strip(),
                },
            }
        )
    return pary


def _sprzecznosci_z_filtra(kat: Path, *, krok: str, dane: Path | None, istniejace: list[dict]) -> list[dict]:
    from automat import rozstrzygniecia_baza as rb

    filtry_kat = kat / "_filtry"
    if not filtry_kat.is_dir():
        return []
    pliki = sorted(filtry_kat.glob("r*-cv-filtr-faktow.md"))
    if not pliki:
        return []
    ostatni = max(pliki, key=lambda p: int(m.group(1)) if (m := _RX_RUNDA.match(p.name)) else 0)
    try:
        tekst = ostatni.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return []
    return rb.analizuj_sprzecznosci_bazy(
        tekst, krok=krok, dane=dane, istniejace=istniejace, start_nr=len(istniejace) + 1
    )["nowe"]


def _krok_zatrzymania(db, tab: int, wiersz: int, znak: dict) -> str:
    if krok := str(znak.get("wstrzymany_krok") or "").strip():
        return krok
    wiersz_k = db.execute(
        "SELECT krok FROM kroki WHERE tab=? AND wiersz=? AND wynik='stop' ORDER BY id DESC LIMIT 1",
        (tab, wiersz),
    ).fetchone()
    return str(wiersz_k["krok"]) if wiersz_k and wiersz_k["krok"] else "cv"


def przywroc(
    db,
    *,
    zatrzymana: str,
    decyzja: str,
    czas: str,
    poziom: int,
    wyniki: str | Path | None = None,
    dane: str | Path | None = None,
) -> None:
    """Zamienia zatrzymane sprzeczności bazy (np. 624/171, 624/172) na otwarte pytania A/B i stan DECYZJA."""
    if wyniki is None:
        return
    wyniki_kat = Path(wyniki).expanduser()
    if not wyniki_kat.is_dir():
        return
    dane_kat = Path(dane).expanduser() if dane else None

    from automat import potok_wznowienie as pw, rozstrzygniecia as roz, rozstrzygniecia_baza as rb, teczka

    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM migracje WHERE nazwa=?", (MIGRACJA,)).fetchone():
            return
        kandydaci = [
            o
            for o in db.execute(
                "SELECT tab, wiersz, stan, zrodlo, powod FROM aplikacje WHERE stan=?",
                (zatrzymana,),
            ).fetchall()
            if _czy_powod_sprzecznosci(o["powod"])
        ]
        zmienione = []
        for o in kandydaci:
            tab, wiersz = int(o["tab"]), int(o["wiersz"])
            kat = teczka.znajdz(wyniki_kat, tab, wiersz)
            if kat is None:
                continue
            znak = teczka.czytaj_znacznik(kat)
            krok = _krok_zatrzymania(db, tab, wiersz, znak)
            istniejace = roz.wczytaj(kat)
            pary = _pary_z_powodu(o["powod"])
            nowe = (
                rb.analizuj_sprzecznosci_z_pisania(
                    pary, krok=krok, dane=dane_kat, istniejace=istniejace, start_nr=len(istniejace) + 1
                )["nowe"]
                if pary
                else (_sprzecznosci_z_filtra(kat, krok=krok, dane=dane_kat, istniejace=istniejace) if krok == "weryfikacja" else [])
            )
            ma_otwarta = any(r.get("rodzaj") == "sprzecznosc_bazy" and not r.get("odpowiedz") for r in istniejace)
            if not nowe and not ma_otwarta:
                continue
            if nowe:
                roz.zapisz(kat, istniejace + nowe)
            if not str(znak.get("wstrzymany_krok") or "").strip():
                pw.ustaw_wznowienie_od_kroku(kat, krok)
            powod_dec = f"czeka na decyzję: sprzeczność w bazie ({krok})"
            zmienione.append((tab, wiersz, o["zrodlo"], powod_dec))

        db.executemany(
            "UPDATE aplikacje SET stan=?, powod=?, zmieniono=? WHERE tab=? AND wiersz=?",
            [(decyzja, powod_dec, czas, tab, wiersz) for tab, wiersz, _, powod_dec in zmienione],
        )
        db.executemany(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom) "
            "VALUES (?, ?, ?, 'przejscie', ?, ?, ?, ?, ?)",
            [(czas, tab, wiersz, zatrzymana, decyzja, powod_dec, zrodlo, poziom) for tab, wiersz, zrodlo, powod_dec in zmienione],
        )
        db.execute("INSERT INTO migracje (nazwa) VALUES (?)", (MIGRACJA,))
