"""Wyszukiwanie gotowych wyników kopii w 4 krokach (model, wymogi, kanał, ocena) i zapis historii kopii.

Odczyt korzysta z magazynu (także z odrzuconych ofert dla kroku modelu, gdy ich ekstrakcja pól była poprawna)
oraz z pamięci bieżącego biegu. Wynik z błędem albo nieoceniony nigdy nie jest przenoszony na kolejną kopię.
"""

from __future__ import annotations

import datetime
import json
import re
import sqlite3
import threading
from pathlib import Path

from automat.magazyn_wspolne import POLE_STATUSU
from odsiew import dopasowanie_magazyn as dop_zapis, kopie, skrypt_zapis, wymogi_magazyn
from odsiew.nieocenione import nieoceniona
from odsiew.wymogi_wynik import STAN_OK, czy_gotowe

_ZAMEK_HISTORII = threading.Lock()
_RX_KOMUNIKAT = re.compile(re.escape(kopie.PREFIKS_KOMUNIKATU) + r"(\d+/\d+|\d+)")

_SCHEMAT_DECYZJE = """
CREATE TABLE IF NOT EXISTS decyzje (
    id INTEGER PRIMARY KEY AUTOINCREMENT, czas TEXT NOT NULL, tab INTEGER, wiersz INTEGER,
    akcja TEXT NOT NULL, z_stanu TEXT NOT NULL DEFAULT '', do_stanu TEXT NOT NULL DEFAULT '',
    powod TEXT NOT NULL DEFAULT '', zrodlo TEXT NOT NULL DEFAULT '', poziom INTEGER,
    uzasadnienie TEXT NOT NULL DEFAULT '');
"""


def sciezka_stan_db(zrodlo) -> Path | None:
    """Wyciąga ścieżkę `stan.db` z obiektu `Konfiguracja`, `odsiew.ustawienia` albo ścieżki."""
    if not zrodlo:
        return None
    if isinstance(zrodlo, (str, Path)):
        return Path(zrodlo).expanduser()
    kon = getattr(zrodlo, "KON_AUTOMATU", None) or zrodlo
    try:
        sc = kon["sciezki.stan_db"]
    except (KeyError, TypeError):
        sc = None
    return Path(sc).expanduser() if sc else None


def wiersze_tabeli_kopii(magazyn, tab: int) -> list:
    """Wszystkie wiersze tabeli `tab` (także ze statusem), z awaryjnym powrotem do `wiersze_odsiewu`."""
    if magazyn is None:
        return []
    czytaj = getattr(magazyn, "wiersze_kopii", None)
    return czytaj(tab) if callable(czytaj) else magazyn.wiersze_odsiewu(tab)


def wiersze_z_magazynu(magazyn, tabele, *, ze_statusem: bool = False) -> list[tuple[int, dict]]:
    """Zwraca listę `(tab, wiersz)` ze wszystkich wskazanych tabel; z `ze_statusem=True` także wiersze ze statusem."""
    if magazyn is None:
        return []
    wynik: list[tuple[int, dict]] = []
    for tab in tabele:
        try:
            wiersze = wiersze_tabeli_kopii(magazyn, tab) if ze_statusem else magazyn.wiersze_odsiewu(tab)
        except Exception:  # noqa: BLE001 — brak tabeli/błąd odczytu kopii nie zatrzymuje kroku
            continue
        for r in wiersze:
            wynik.append((int(tab), r))
    return wynik


def _ta_sama_oferta(src_tab, src_id, tab, row_id) -> bool:
    if tab is not None and src_tab is not None:
        return int(src_tab) == int(tab) and int(src_id) == int(row_id)
    return int(src_id) == int(row_id)


def zapis_modelu_pasuje(zapis_m: dict | None, sygnatura: dict) -> bool:
    """Czy zapis `odsiew_skryptem['model']` jest poprawny (bez błędu) i zgodny z bieżącą sygnaturą."""
    if not isinstance(zapis_m, dict) or zapis_m.get("blad"):
        return False
    if not isinstance(zapis_m.get("wartosci"), dict):
        return False
    if zapis_m.get("hash_szablonu") != sygnatura.get("hash_szablonu"):
        return False
    if zapis_m.get("hash_ustawien") != sygnatura.get("hash_ustawien"):
        return False
    if zapis_m.get("adres_modelu") != sygnatura.get("adres_modelu"):
        return False
    if str(zapis_m.get("model") or "") != str(sygnatura.get("model") or ""):
        return False
    return True


def rekord_modelu_z_wiersza(tab, wiersz: dict, sygnatura: dict) -> dict | None:
    """Wyciąga gotowy wynik modelu z wiersza, jeśli nie był nieoceniony i pasuje do sygnatury."""
    if nieoceniona(wiersz.get("Triaż"), wiersz.get("Powód odsiewu")):
        return None
    zapis_m = skrypt_zapis.odczytaj(wiersz).get("model")
    if not zapis_modelu_pasuje(zapis_m, sygnatura):
        return None
    return {
        "zrodlo": str(zapis_m.get("skopiowano_z") or kopie.numer_oferty(tab, wiersz["id"])),
        "tab": int(tab) if tab is not None else None,
        "id": int(wiersz["id"]),
        "wartosci": dict(zapis_m["wartosci"]),
        "pewnosc": dict(zapis_m.get("pewnosc") or {}),
        "model": str(zapis_m.get("model") or ""),
        "sygnatura": {
            "hash_szablonu": zapis_m.get("hash_szablonu"),
            "hash_ustawien": zapis_m.get("hash_ustawien"),
            "adres_modelu": str(zapis_m.get("adres_modelu") or ""),
            "model": str(zapis_m.get("model") or ""),
        },
    }


def zbuduj_indeks_modelu(zrodla: list[tuple[int, dict]], sygnatura: dict) -> dict[str, dict]:
    """Buduje mapę `klucz_kopii -> wynik modelu` z listy `(tab, wiersz)`."""
    indeks: dict[str, dict] = {}
    for tab, wiersz in zrodla:
        kl = kopie.klucz_kopii(wiersz)
        if not kl or kl in indeks:
            continue
        rek = rekord_modelu_z_wiersza(tab, wiersz, sygnatura)
        if rek is not None:
            indeks[kl] = rek
    return indeks


def zapisz_w_indeksie_modelu(indeks: dict, klucz: str, tab, row_id, wartosci, pewnosc, sygnatura: dict) -> None:
    """Zapamiętuje w indeksie w pamięci poprawny wynik lokalnego modelu dla bieżącej oferty."""
    if not klucz:
        return
    indeks[klucz] = {
        "zrodlo": kopie.numer_oferty(tab, row_id),
        "tab": int(tab) if tab is not None else None,
        "id": int(row_id),
        "wartosci": dict(wartosci or {}),
        "pewnosc": dict(pewnosc or {}),
        "model": str(sygnatura.get("model") or ""),
        "sygnatura": dict(sygnatura),
    }


def znajdz_model(wiersz: dict, tab, indeks: dict[str, dict], sygnatura: dict, *, zrodla=None) -> dict | None:
    """Znajduje gotowy wynik modelu dla `wiersz` w indeksie w pamięci lub w `zrodla` z magazynu."""
    kl = kopie.klucz_kopii(wiersz)
    if not kl:
        return None
    traf = indeks.get(kl)
    if traf is not None and not _ta_sama_oferta(traf.get("tab"), traf.get("id", -1), tab, wiersz["id"]):
        if zapis_modelu_pasuje({**traf.get("sygnatura", {}), **traf}, sygnatura):
            return traf
    if zrodla:
        for s_tab, s_row in zrodla:
            if _ta_sama_oferta(s_tab, s_row["id"], tab, wiersz["id"]):
                continue
            if kopie.klucz_kopii(s_row) != kl:
                continue
            rek = rekord_modelu_z_wiersza(s_tab, s_row, sygnatura)
            if rek is not None:
                indeks[kl] = rek
                return rek
    return None


def wymogi_pasuja(wynik: dict | None, sygnatura: dict) -> bool:
    """Czy zapisany JSON wymogów jest gotowy (`stan == ok`) i pasuje do wersji, szablonu i modelu."""
    if not czy_gotowe(wynik):
        return False
    if wynik.get("wersja_zapytania") != sygnatura.get("wersja_zapytania"):
        return False
    if wynik.get("hash_szablonu") != sygnatura.get("hash_szablonu"):
        return False
    if str(wynik.get("model") or "") != str(sygnatura.get("model") or ""):
        return False
    if str(wynik.get("adres_modelu") or "") != str(sygnatura.get("adres_modelu") or ""):
        return False
    return True


def znajdz_wymogi(
    wiersz: dict, tab, zrodla: list[tuple[int, dict]], sygnatura: dict, hash_wejscia: str
) -> tuple[str, dict] | None:
    """Zwraca `(numer_zrodla, kopia_wyniku_wymogow)` dla pierwszej pasującej kopii z gotowymi wymogami."""
    kl = kopie.klucz_kopii(wiersz)
    if not kl:
        return None
    for s_tab, s_row in zrodla:
        if _ta_sama_oferta(s_tab, s_row["id"], tab, wiersz["id"]):
            continue
        if kopie.klucz_kopii(s_row) != kl:
            continue
        wyn = wymogi_magazyn.odczytaj(s_row)
        if not wymogi_pasuja(wyn, sygnatura):
            continue
        zrodlo_nr = str(wyn.get("skopiowano_z") or kopie.numer_oferty(s_tab, s_row["id"]))
        skopiowane = {
            **wyn,
            "hash_wejscia": hash_wejscia,
            "skopiowano_z": zrodlo_nr,
            "czas": {"sekundy": 0, "wczytane_od_nowa": 0, "z_pamieci": 0, "napisane": 0},
        }
        return zrodlo_nr, skopiowane
    return None


def kanal_wazny(wiersz: dict, sygnatura: str) -> bool:
    """Czy wiersz ma poprawny wynik szukania kanału (w tym „nie znaleziono”, także ze statusem poza WYGASŁA/geo)."""
    if kopie.status_wyklucza_wzorzec(wiersz.get(POLE_STATUSU)):
        return False
    if nieoceniona(wiersz.get("Triaż"), wiersz.get("Powód odsiewu")):
        return False
    if not kopie.kanal_poprawny(wiersz.get("Kanał")):
        return False
    meta = skrypt_zapis.odczytaj(wiersz).get("kanal")
    return isinstance(meta, dict) and meta.get("sygnatura") == sygnatura


def znajdz_kanal(
    wiersz: dict, tab, zrodla: list[tuple[int, dict]], sygnatura: str, *, z_trybem: bool = False,
) -> tuple | None:
    """Zwraca `(numer_zrodla, {'Kanał': ..., 'Kanał URL': ...})` (z `z_trybem=True` także tryb pracodawcy) dla kopii."""
    kl = kopie.klucz_kopii(wiersz)
    if not kl:
        return None
    for s_tab, s_row in zrodla:
        if _ta_sama_oferta(s_tab, s_row["id"], tab, wiersz["id"]):
            continue
        if kopie.klucz_kopii(s_row) != kl:
            continue
        if not kanal_wazny(s_row, sygnatura):
            continue
        meta = skrypt_zapis.odczytaj(s_row).get("kanal") or {}
        zrodlo_nr = str(meta.get("skopiowano_z") or kopie.numer_oferty(s_tab, s_row["id"]))
        pola = {"Kanał": str(s_row.get("Kanał") or ""), "Kanał URL": str(s_row.get("Kanał URL") or "")}
        return (zrodlo_nr, pola, skrypt_zapis.tryb_pracodawcy(s_row)) if z_trybem else (zrodlo_nr, pola)
    return None


def zrodlo_kopii_oferty(o: dict | None) -> str:
    """Odczytuje numer źródłowego ogłoszenia kopii z pól oferty (awaryjnie dla widoku historii bez wpisu w stan.db)."""
    if not isinstance(o, dict):
        return ""
    zapis_s = skrypt_zapis.odczytaj(o)
    for sekcja in ("model", "kanal"):
        nr = str((zapis_s.get(sekcja) or {}).get("skopiowano_z") or "").strip()
        if nr:
            return nr
    wym = wymogi_magazyn.odczytaj(o) or {}
    if nr := str(wym.get("skopiowano_z") or "").strip():
        return nr
    dop = dop_zapis.odczytaj(o) or {}
    if nr := str(dop.get("skopiowano_z") or "").strip():
        return nr
    powod = str(o.get("powod_odsiewu") or o.get("Powód odsiewu") or "")
    m = _RX_KOMUNIKAT.search(powod)
    return m.group(1) if m else ""


def zapisz_historie_kopii(stan_db, tab, wiersz_id, zrodlo_numer: str, krok: str = "") -> None:
    """Zapisuje w tabeli `decyzje` (stan.db) jedno zdanie o wzięciu wyniku z kopii (idempotentnie dla oferty)."""
    sciezka = sciezka_stan_db(stan_db)
    if sciezka is None or tab is None or wiersz_id is None or not zrodlo_numer:
        return
    tresc = kopie.komunikat_kopii(zrodlo_numer)
    zrodlo_txt = f"kopia:{krok}" if krok else "kopia"
    czas = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    with _ZAMEK_HISTORII:
        try:
            sciezka.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(str(sciezka), timeout=30)
            try:
                db.executescript(_SCHEMAT_DECYZJE)
                istnieje = db.execute(
                    "SELECT 1 FROM decyzje WHERE tab = ? AND wiersz = ? AND akcja = ? AND powod = ? LIMIT 1",
                    (int(tab), int(wiersz_id), kopie.AKCJA_HISTORII, tresc),
                ).fetchone()
                if not istnieje:
                    db.execute(
                        "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom, uzasadnienie) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (czas, int(tab), int(wiersz_id), kopie.AKCJA_HISTORII, "", "", tresc, zrodlo_txt, 1, ""),
                    )
                    db.commit()
            finally:
                db.close()
        except (sqlite3.Error, OSError):
            pass
