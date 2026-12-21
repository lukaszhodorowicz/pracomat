"""Dziennik zmian bazy faktów bez limitu: dopisuje każdą zmianę do `<dane>/_historia/dziennik.jsonl`.

Każdy wiersz JSONL zawiera: identyfikator zmiany (`id`), czas (`kiedy`), autora (`kto`, np. `wlasciciel:strona` albo
`agent:<nazwa>`), rodzaj akcji (`dodaj`, `zastap`, `usun`, `naglowek`, `cofnij`, `rozstrzygniecie`), ścieżkę pliku w `baza-nowa/`,
linię przed i po zmianie oraz opcjonalne `uzasadnienie`, `decyzja_id`, `oferta` i `cofnieto_id`.
Dziennik nie ma limitu długości (kopie całych plików w `_historia/` zostają osobno).
"""

from __future__ import annotations

import datetime
import json
import secrets
import sys
import threading
from pathlib import Path

from automat.zapisy_wlasciciela import odczytaj_wpis, zrodlo_wlasciciela
from automat.magazyn_wspolne import ZRODLO_STRONA

HISTORIA = "_historia"
PLIK_DZIENNIKA = "dziennik.jsonl"
_ZAMEK = threading.RLock()


def sciezka(dane: str | Path) -> Path:
    """Ścieżka pliku dziennika zmian `<dane>/_historia/dziennik.jsonl`."""
    return Path(dane).expanduser() / HISTORIA / PLIK_DZIENNIKA


def teraz() -> str:
    """Bieżący czas lokalny w formacie ISO-8601 z dokładnością do sekundy."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _czysc(tekst: str | None) -> str:
    return " ".join(str(tekst or "").split())


def dopisz(
    dane: str | Path,
    *,
    akcja: str,
    plik: str,
    linia_przed: str = "",
    linia_po: str = "",
    kto: str = "",
    uzasadnienie: str = "",
    decyzja_id: str = "",
    oferta: str = "",
    sekcja: str = "",
    nr_linii: int | None = None,
    cofnieto_id: str = "",
    kotwica_przed: str = "",
    kotwica_po: str = "",
    grupa_id: str = "",
    pozostale_kopie: int = 0,
    kiedy: str | None = None,
    rozstrzygniecie: dict | None = None,
) -> dict:
    """Dopisuje jeden wpis zmiany do `<dane>/_historia/dziennik.jsonl` bez limitu; zwraca zapisany słownik."""
    wpis: dict = {
        "id": secrets.token_hex(8),
        "kiedy": _czysc(kiedy) or teraz(),
        "kto": _czysc(kto),
        "akcja": _czysc(akcja),
        "plik": str(plik or "").strip(),
        "sekcja": _czysc(sekcja),
        "nr_linii": int(nr_linii) if nr_linii is not None else None,
        "linia_przed": str(linia_przed or "").rstrip("\n"),
        "linia_po": str(linia_po or "").rstrip("\n"),
        "uzasadnienie": _czysc(uzasadnienie),
        "decyzja_id": _czysc(decyzja_id),
        "oferta": _czysc(oferta),
    }
    if cofnieto_id:
        wpis["cofnieto_id"] = _czysc(cofnieto_id)
    if grupa_id:
        wpis["grupa_id"] = _czysc(grupa_id)
    if pozostale_kopie:
        wpis["pozostale_kopie"] = pozostale_kopie
    if kotwica_przed:
        wpis["kotwica_przed"] = str(kotwica_przed).rstrip("\n")
    if kotwica_po:
        wpis["kotwica_po"] = str(kotwica_po).rstrip("\n")

    if rozstrzygniecie is not None:
        wpis["rozstrzygniecie"] = rozstrzygniecie

    cel = sciezka(dane)
    linia = json.dumps(wpis, ensure_ascii=False) + "\n"
    with _ZAMEK:
        cel.parent.mkdir(parents=True, exist_ok=True)
        with open(cel, "a", encoding="utf-8") as f:
            if sys.platform != "win32":
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.write(linia)
                f.flush()
            finally:
                if sys.platform != "win32":
                    fcntl.flock(f, fcntl.LOCK_UN)
    return wpis


def _wczytaj_wszystkie(dane: str | Path) -> list[dict]:
    """Wszystkie poprawne wpisy z dziennika w kolejności zapisu (od najstarszego)."""
    cel = sciezka(dane)
    if not cel.is_file():
        return []
    with _ZAMEK:
        tekst = cel.read_text(encoding="utf-8", errors="replace")
    wynik = []
    for linia in tekst.splitlines():
        s = linia.strip()
        if not s:
            continue
        try:
            d = json.loads(s)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("id"):
            wynik.append(odczytaj_wpis(d))
    return wynik


def czytaj(
    dane: str | Path,
    *,
    kto: str = "",
    plik: str = "",
    limit: int | None = None,
) -> list[dict]:
    """Wpisy dziennika od najnowszego (bez domyślnego limitu), opcjonalnie filtrowane po `kto` i `plik`."""
    kto_f = zrodlo_wlasciciela(_czysc(kto))
    plik_f = str(plik or "").strip()
    wszystkie = list(reversed(_wczytaj_wszystkie(dane)))
    if kto_f:
        wszystkie = [w for w in wszystkie if w.get("kto") == kto_f]
    if plik_f:
        wszystkie = [w for w in wszystkie if w.get("plik") == plik_f]
    if limit is not None:
        return wszystkie[: int(limit)]
    return wszystkie


def znajdz(dane: str | Path, id_zmiany: str) -> dict | None:
    """Zwraca wpis dziennika o podanym `id` albo None."""
    cel = _czysc(id_zmiany)
    if not cel:
        return None
    for w in reversed(_wczytaj_wszystkie(dane)):
        if w.get("id") == cel:
            return w
    return None


def cofniete_ids(dane: str | Path) -> set[str]:
    """Zbiór identyfikatorów zmian, dla których zapisano już wpis `cofnij`."""
    return {
        str(w["cofnieto_id"])
        for w in _wczytaj_wszystkie(dane)
        if w.get("akcja") == "cofnij" and w.get("cofnieto_id")
    }


def autorzy(dane: str | Path) -> list[str]:
    """Unikalne niepuste wartości `kto` z dziennika (`wlasciciel:strona` pierwszy, reszta alfabetycznie)."""
    zbior = {str(w["kto"]) for w in _wczytaj_wszystkie(dane) if w.get("kto")}
    wynik = []
    if ZRODLO_STRONA in zbior:
        wynik.append(ZRODLO_STRONA)
        zbior.remove(ZRODLO_STRONA)
    wynik.extend(sorted(zbior))
    return wynik
