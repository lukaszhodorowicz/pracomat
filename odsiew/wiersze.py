"""Wejście i wyjście odsiewu przez automat/magazyn: pula wierszy, wysłane, zapis wpisów; na sucho zapis idzie do pliku.

Odsiew operuje na wierszach z kluczami jak kolumny Baserow („Job Title”, „Triaż”…), tak jak stary
skrypt. W trybie `--na-sucho` magazyn jest otwarty tylko do odczytu, a każdy wpis, który poszedłby do
magazynu, trafia do listy PLANOWANE i na koniec do pliku `<katalog>/na-sucho/odsiew-<czas>.jsonl`.
"""

from __future__ import annotations

import datetime
import json

from automat.magazyn import Magazyn
from odsiew.slad_etapu import zapis_odsiewu
from odsiew import filtry_zrodla, log, okno
from odsiew import ustawienia as ust

MAG = None
ZAREZERWOWANE_DLA_PYTAN: set[tuple[int, int]] = set()
NA_SUCHO = False
PLANOWANE: list = []  # (etap, tabela, wpis) — na sucho zamiast zapisu
TYLKO_ID: dict | None = None  # {tabela: {id…}} z `--tylko-id`: bieg z zawężeniem (cykl); None = cała pula jak dotąd
SCISLE_ID = False  # ręczne ponowienie obejmuje wyłącznie jawnie wskazane wiersze
WYCZYSZCZONE: dict = {}  # {tabela: {id…}}: wiersze, którym TEN bieg wyczyścił `Triaż` (opisy, etap 3b), więc wracają do triażu


def w_zakresie(table: int, r: dict) -> bool:
    """Czy wiersz należy do biegu z zawężeniem: wskazany id, wyczyszczony w biegu, pobrany w oknie albo z worka DO_POTWIERDZENIA."""
    if TYLKO_ID is None:
        return True
    if SCISLE_ID:
        return wskazany(table, r["id"])
    if wskazany(table, r["id"]) or r["id"] in WYCZYSZCZONE.get(int(table), ()):
        return True
    godziny = filtry_zrodla.prog(r, "okno_nowych_h", ust.OKNO_NOWYCH_H)
    return okno.w_oknie(r.get("Pobrano"), godziny) or str(r.get("Triaż") or "").startswith("DO_POTWIERDZENIA")


def wskazany(table: int, id_) -> bool:
    """Czy cykl wskazał ten wiersz wprost w `--tylko-id`; bez zawężenia nic nie jest wskazane (nieocenione czekają na cykl)."""
    return TYLKO_ID is not None and id_ in TYLKO_ID.get(int(table), ())


def ogranicz(table: int, pula: list) -> list:
    """Pula zawężona do `w_zakresie`; bez `--tylko-id` zwraca pulę bez zmian."""
    return [r for r in pula if w_zakresie(table, r)]


def otworz(na_sucho: bool) -> None:
    """Otwiera magazyn z konfiguracji odsiewu; na sucho tylko do odczytu."""
    global MAG, NA_SUCHO
    NA_SUCHO = na_sucho
    PLANOWANE.clear()
    WYCZYSZCZONE.clear()
    MAG = Magazyn(ust.KON, tylko_odczyt=na_sucho)


def wyzeruj() -> None:
    """Zamyka magazyn i przywraca domyślny stan modułu po biegu odsiewu."""
    global MAG, NA_SUCHO, TYLKO_ID, SCISLE_ID
    zamknij = getattr(MAG, "zamknij", None)
    if callable(zamknij):
        zamknij()
    MAG = None
    NA_SUCHO = False
    TYLKO_ID = None
    SCISLE_ID = False
    ZAREZERWOWANE_DLA_PYTAN.clear()
    PLANOWANE.clear()
    WYCZYSZCZONE.clear()


def zarezerwowany(table: int, row: dict) -> bool:
    return (table, row["id"]) in ZAREZERWOWANE_DLA_PYTAN


def pobierz_pule(table: int, *, do_opisow: bool = False) -> list:
    """Aktywna pula. Dociąganie może naprawić dawniej ucięte opisy ofert z rezerwacją."""
    return [
        r for r in MAG.wiersze_odsiewu(table)
        if not zarezerwowany(table, r) or (do_opisow and dawniej_uciety_opis(r))
    ]


def pobierz_wyslane(table: int) -> list:
    """Wysłane aplikacje do ostrożnej bramki duplikatów (D-2026-08-07-13)."""
    return MAG.wiersze_odsiewu(table, wyslane=True)


def pobierz_kopie(table: int) -> list:
    """Wszystkie wiersze tabeli (także odrzucone) jako źródło gotowych wyników kopii."""
    if hasattr(MAG, "wiersze_kopii"):
        return MAG.wiersze_kopii(table)
    return MAG.wiersze_odsiewu(table)


def dawniej_uciety_opis(row):
    """Rozpoznaje dawną granicę zapisu, przed normalizacją tekstu."""
    return len(row.get("Job Description") or "") in (8000, 12000)


@zapis_odsiewu
def zapisz(table: int, items: list, etap: str = "pula") -> None:
    """Zapis wpisów do magazynu; na sucho tylko zapamiętanie (z etykietą etapu) do pliku próby."""
    if TYLKO_ID is not None:
        WYCZYSZCZONE.setdefault(int(table), set()).update(
            w["id"] for w in items if "Triaż" in w and not str(w["Triaż"] or "").strip()
        )
    if NA_SUCHO:
        PLANOWANE.extend((etap, table, dict(w)) for w in items)
        return
    pominiete = MAG.zapisz_odsiew(table, items)
    if pominiete:
        log(f"[zapis] tab {table}: {pominiete} wierszy pominiętych — w trakcie biegu dostały status aplikacji")


def zapisz_plan() -> str:
    """Na sucho: plik z wpisami, które poszłyby do magazynu; zwraca ścieżkę (pusta poza próbą)."""
    if not NA_SUCHO:
        return ""
    kat = ust.KATALOG / "na-sucho"
    kat.mkdir(parents=True, exist_ok=True)
    plik = kat / f"odsiew-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.jsonl"
    with open(plik, "w", encoding="utf-8") as f:
        for etap, tab, wpis in PLANOWANE:
            f.write(
                json.dumps({"etap": etap, "tab": tab, "wpis": wpis}, ensure_ascii=False)
                + "\n"
            )
    log(f"[na sucho] {len(PLANOWANE)} wpisów, które poszłyby do magazynu: {plik}")
    return str(plik)
