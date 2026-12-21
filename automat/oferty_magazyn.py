"""Odczyt magazynu ofert (SQLite) dla panelu, wyłącznie do odczytu: lista wszystkich znalezionych ofert i jedna oferta z opisem.

Plik otwiera w trybie `mode=ro` przy każdym żądaniu strony (panel niczego tu nie zapisuje). Lista bez opisu,
najnowsze pierwsze, z kluczem portalu i dniem znalezienia w Europe/Warsaw. Magazyn Baserow albo brak pliku dają
pustą listę; błąd odczytu trafia do `Widok.blad_magazynu`, żeby panel nie udawał pustego magazynu. `zajeta` mówi,
czy status w magazynie oznacza wysłane albo odrzucone przez Ciebie zgłoszenie (wtedy bez „Napisz CV”).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from automat.zapisy_wlasciciela import opis_decyzji
from automat import oferty_filtry as f
from automat.magazyn_sqlite_schemat import KOLUMNA, identyfikator
from automat.magazyn_wspolne import KOLUMNY_ODSIEWU_SKRYPT
from odsiew.nieocenione import nieoceniona

KOLUMNY = (
    "tab, id, tytul, firma, url, job_id, lokalizacja, salary, work_mode, pobrano, triaz, "
    "ocena_wstepna, powod_odsiewu, kanal_url, status_aplikacji, zrodlo"
)
KOLUMNY_OPCJONALNE = ("posted", "kryteria", "wymogi", "dopasowanie", "ocena_trybu", "industry", "employment_type", "seniority", *KOLUMNY_ODSIEWU_SKRYPT)
# triaż odsiewu -> ocena automatu słowem (osobny słownik niż kolumna Stan, bez dwuznacznego „Odrzucona”)
OCENY = {"KANDYDAT": "Pasuje", "SZKOLENIE_AI": "Pasuje", "ODRZUC": "Nie pasuje"}
# filtr „Ocena automatu”: (klucz do adresu, słowo z kolumny) dla każdej wartości `ocena_slowem`
OCENY_FILTRA = (
    ("pasuje", "Pasuje"),
    ("ponizej-progu", "Poniżej progu"),
    ("do-potwierdzenia", "Do potwierdzenia"),
    ("nie-pasuje", "Nie pasuje"),
    ("bez-oceny", "Bez oceny"),
)
KLUCZ_OCENY = {slowo: kl for kl, slowo in OCENY_FILTRA}
OCENA_ALIASY = {"odrzucona": "nie-pasuje"}  # zgodność ze starszymi linkami `?ocena=odrzucona`


class BladOdczytu(Exception):
    """Pliku magazynu nie da się odczytać (uszkodzony, stary schemat, blokada)."""


def ocena_slowem(triaz: str, powod: str = "") -> str:
    """„Pasuje”, „Do potwierdzenia”, „Nie pasuje”; oferta bez wyniku odsiewu albo bez werdyktu modelu: „Bez oceny”."""
    if nieoceniona(triaz, powod):
        return "Bez oceny"
    t = str(triaz or "").strip().upper()
    if t.startswith("DO_POTWIERDZENIA"):
        return "Do potwierdzenia"
    return OCENY.get(t, "Bez oceny")


def ocena_oferty(o: dict, kon=None) -> str:
    slowo = ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", ""))
    procent = f.ocena_procent(o)
    if 0 <= procent < f.progi_oceny(kon)[1] and slowo in ("Pasuje", "Bez oceny"):
        return "Poniżej progu"
    return slowo


def etykieta_oceny(o: dict, kon=None) -> str:
    slowo = ocena_oferty(o, kon)
    return f"Poniżej progu ({f.ocena_procent(o):.0f}%)" if slowo == "Poniżej progu" else slowo


def zajeta(o: dict) -> str:
    """Etykieta oferty, którą magazyn ma już jako wysłaną albo odrzuconą przez Ciebie (np. z czasów Baserow).

    Pusty tekst, gdy oferta jest wolna: bez statusu albo pominięta przez automat (odsiew, auto-kanał, czarna lista).
    Wysłane rozpoznaje jak `magazyn.wyslane()`: status zaczyna się od „WYS” bez względu na wielkość liter.
    """
    s = str(o.get("status") or "").strip()
    if s[:3].upper() == "WYS":
        return "Wysłane"
    if "decyzja właściciela" in opis_decyzji(s).lower():
        return "Odrzucona przez Ciebie"
    return ""


def pominieta_w_magazynie(o: dict) -> bool:
    """Czy oferta bez własnego stanu w stan.db została pominięta przez automat w magazynie (odsiew, 3b, auto-odrzut)."""
    if not o or zajeta(o):
        return False
    s = str(o.get("status") or "").strip().upper()
    if s.startswith(("ODRZUCON", "POMINI")):
        return True
    return ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", "")) == "Nie pasuje"


def stan_wolnej(o: dict) -> str:
    """Kolumna „Stan” oferty bez aplikacji w potoku: „Wysłane”, „Odrzucona przez Ciebie”, „Pominięta przez automat”, „Nieoceniona” albo pusto."""
    if zajeta(o):
        return zajeta(o)
    if pominieta_w_magazynie(o):
        return "Pominięta przez automat"
    if not o:
        return ""
    bez_statusu = not str(o.get("status") or "").strip()
    if bez_statusu and nieoceniona(o.get("triaz"), o.get("powod_odsiewu")):
        return "Nieoceniona"
    return ""


def _polacz(kon) -> sqlite3.Connection | None:
    if kon.dane.get("magazyn") != "sqlite":
        return None
    plik = str((kon.dane.get("sqlite") or {}).get("plik") or "")
    if not plik or plik == ":memory:":
        return None
    sciezka = Path(plik).expanduser()
    if not sciezka.is_file():
        return None
    db = sqlite3.connect(f"{sciezka.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def _oferta(r: sqlite3.Row) -> dict:
    o = {k: str(r[k] or "").strip() for k in r.keys() if k not in ("tab", "id")}  # noqa: SIM118 — Row nie wspiera `in`
    o.update(tab=int(r["tab"]), id=int(r["id"]))
    o["ocena"] = o.pop("ocena_wstepna", "")
    o["status"] = o.pop("status_aplikacji", "")
    for kol in KOLUMNY_OPCJONALNE:
        o.setdefault(kol, "")
    o["portal"] = f.portal(o)
    o["dzien"] = f.dzien_znalezienia(o.get("pobrano", ""))
    return o


def _kolumny_z_opcjonalnymi(db: sqlite3.Connection, dodatkowe: str = "") -> str:
    jest = {r[1] for r in db.execute("PRAGMA table_info(oferty)")}
    czesci = [KOLUMNY]
    for klucz in KOLUMNY_OPCJONALNE:
        nazwa = KOLUMNA.get(klucz, klucz)
        if nazwa in jest:
            czesci.append(f"{identyfikator(nazwa)} AS {identyfikator(klucz)}")
    if dodatkowe:
        czesci.append(dodatkowe)
    return ", ".join(czesci)


def _zapytanie(kon, ogon_sql: str, parametry=(), dodatkowe: str = "") -> list:
    """Wiersze zapytania; brak magazynu SQLite to pusta lista, błąd odczytu to `BladOdczytu`."""
    try:
        db = _polacz(kon)
        if db is None:
            return []
        try:
            kol = _kolumny_z_opcjonalnymi(db, dodatkowe)
            return [
                _oferta(r)
                for r in db.execute(f"SELECT {kol} FROM oferty {ogon_sql}", parametry)
                if int(r["tab"]) in kon.tabele
            ]
        finally:
            db.close()
    except sqlite3.Error as e:
        raise BladOdczytu(str(e)) from e


def oferty(kon) -> list:
    """Wszystkie oferty magazynu z tabel konfiguracji (bez opisu), najnowsze znalezione pierwsze."""
    return _zapytanie(kon, "ORDER BY pobrano DESC, tab DESC, id DESC")


def oferta(kon, tab: int, wiersz: int) -> dict | None:
    """Jedna oferta z opisem (pole `opis`) albo None, gdy jej nie ma albo magazynu nie da się odczytać."""
    try:
        wynik = _zapytanie(
            kon,
            "WHERE tab = ? AND id = ?",
            (tab, wiersz),
            dodatkowe="opis",
        )
    except BladOdczytu:
        return None
    return wynik[0] if wynik else None


def oferty_widoku(w) -> list:
    """Lista ofert magazynu policzona raz na żądanie strony (`Widok`); błąd odczytu zapisuje w `w.blad_magazynu`."""
    if getattr(w, "_oferty_magazynu", None) is None:
        try:
            w._oferty_magazynu, w.blad_magazynu = oferty(w.kon), ""
        except BladOdczytu as e:
            w._oferty_magazynu, w.blad_magazynu = [], str(e)
    return w._oferty_magazynu


def werdykty(kon, klucze) -> dict:
    """Aktualne stany wskazanych ofert z jednego połączenia, bez pobierania opisów."""
    try:
        db = _polacz(kon)
        if db is None:
            return {}
        try:
            jest = {r[1] for r in db.execute("PRAGMA table_info(oferty)")}
            opcje = ("wymogi", "dopasowanie", "odsiew_skryptem", "oferta_pola")
            czesci = ["triaz", "powod_odsiewu", "status_aplikacji", "ocena_wstepna"]
            for klucz in opcje:
                nazwa = KOLUMNA.get(klucz, klucz)
                if nazwa in jest:
                    czesci.append(f"{identyfikator(nazwa)} AS {identyfikator(klucz)}")
            sql = f"SELECT {', '.join(czesci)} FROM oferty WHERE tab=? AND id=?"
            wynik = {}
            for tab, nr in klucze:
                r = db.execute(sql, (tab, nr)).fetchone()
                if r:
                    w = {
                        "triaz": r["triaz"] or "", "powod_odsiewu": r["powod_odsiewu"] or "",
                        "status": r["status_aplikacji"] or "", "ocena": r["ocena_wstepna"] or "",
                    }
                    for klucz in opcje:
                        w[klucz] = (r[klucz] or "") if klucz in r.keys() else ""
                    wynik[tab, nr] = w
            return wynik
        finally:
            db.close()
    except sqlite3.Error as e:
        raise BladOdczytu(str(e)) from e
