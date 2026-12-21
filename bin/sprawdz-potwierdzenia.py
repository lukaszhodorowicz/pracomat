#!/usr/bin/env python3
"""Szuka w porannej migawce poczty maili potwierdzających wysyłki automatu i zgłasza je na serwer strony.

Działa na Macu po `sprawdz-odzew.py` (ta sama migawka `dump.jsonl` skilla inbox). Listę wysłanych bez
potwierdzenia bierze z API serwera (`GET api/do-potwierdzenia`), a trafienie odsyła `POST
api/potwierdzenie`. Nie dotyka Baserow: status zapisuje serwer, a pole Odzew dalej wypełnia
`sprawdz-odzew.py`. Trafienie = mail nie starszy niż wysyłka, nadawca z domeny systemu albo firmy
i fraza potwierdzenia w temacie lub treści.

Przykłady:
    python3 bin/sprawdz-potwierdzenia.py --config config/wysylka-mac.toml --na-sucho
    python3 bin/sprawdz-potwierdzenia.py --config config/wysylka-mac.toml
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import konfiguracja_mac as km
from automat.klient_serwera import BladSerwera, Klient
from automat.kontrola_formularza import norm, rdzen_firmy

MIGAWKA = os.environ.get("CV_MATCH_MIGAWKA_POCZTY", "")  # plik dump.jsonl z migawką poczty (poczta jest opcjonalna)
FRAZY = (
    "thank you for applying",
    "thanks for applying",
    "application received",
    "we received your application",
    "we have received your application",
    "your application was sent",
    "application has been received",
    "dziekujemy za aplikacje",
    "dziekujemy za przeslanie",
    "otrzymalismy twoja aplikacje",
    "twoja aplikacja zostala wyslana",
    "aplikacja zostala wyslana",
    "potwierdzenie aplikacji",
)


def wczytaj_maile(sciezka: Path) -> list:
    """Rekordy JSONL migawki; brak pliku to pusta lista."""
    if not sciezka.is_file():
        return []
    maile = []
    for linia in sciezka.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(linia)
        except ValueError:
            continue
        if isinstance(r, dict):
            maile.append(r)
    return maile


def _data(mail: dict):
    try:
        return parsedate_to_datetime(str(mail.get("date") or ""))
    except (TypeError, ValueError):
        return None


def pasuje(mail: dict, wysylka: dict, domeny: tuple) -> bool:
    """Mail po wysyłce, od systemu albo firmy, z frazą potwierdzenia."""
    data, od = _data(mail), str(wysylka.get("zakonczono") or "")
    if data is None or data.tzinfo is None:
        return False
    if od and data < datetime.datetime.fromisoformat(od) - datetime.timedelta(minutes=5):
        return False
    _, adres = parseaddr(str(mail.get("from") or ""))
    domena = adres.rsplit("@", 1)[-1].lower() if "@" in adres else ""
    firma = rdzen_firmy(wysylka.get("firma", ""))
    tresc = norm(f"{mail.get('subject', '')} {str(mail.get('body', ''))[:4000]}")
    od_systemu = any(domena == d or domena.endswith("." + d) for d in domeny)
    od_firmy = bool(firma) and all(
        f" {s} " in f" {norm(domena)} {tresc} " for s in firma
    )
    if not (od_systemu or od_firmy):
        return False
    if od_systemu and firma and not all(f" {s} " in f" {tresc} " for s in firma):
        return (
            False  # mail z systemu musi wymieniać firmę (system obsługuje wiele firm)
        )
    return any(f in tresc for f in FRAZY)


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--config", help="wysylka-mac.toml (albo CV_MATCH_MAC_CONFIG)")
    a.add_argument(
        "--migawka", default=MIGAWKA, help="plik dump.jsonl migawki poczty (albo zmienna CV_MATCH_MIGAWKA_POCZTY)"
    )
    a.add_argument(
        "--na-sucho", action="store_true", help="pokaż trafienia, nic nie zgłaszaj"
    )
    arg = a.parse_args(argv)
    if not arg.migawka:
        print("brak migawki poczty: podaj --migawka albo ustaw zmienną CV_MATCH_MIGAWKA_POCZTY")
        return 2
    migawka = Path(arg.migawka).expanduser()
    if not migawka.is_file():
        print(f"brak migawki poczty: {migawka}")
        return 2
    kon = km.wczytaj(arg.config)
    klient = Klient(kon["serwer"], km.api_token(kon))
    maile = wczytaj_maile(migawka)
    try:
        wysylki = klient.do_potwierdzenia()
    except BladSerwera as e:
        print(f"serwer strony: {e}")
        return 1
    trafienia = 0
    for w in wysylki:
        system = kon.systemy.get(w.get("system") or "")
        domeny = tuple(system.domeny) if system else ()
        for m in sorted(maile, key=lambda x: str(x.get("date") or "")):
            if not pasuje(m, w, domeny):
                continue
            cytat = (
                f"{m.get('date', '')} | {m.get('from', '')} | {m.get('subject', '')}"[
                    :400
                ]
            )
            print(f"{w['tab']}/{w['wiersz']} {w.get('firma', '')}: {cytat}")
            trafienia += 1
            if not arg.na_sucho:
                try:
                    klient.potwierdzenie(int(w["tab"]), int(w["wiersz"]), cytat)
                except BladSerwera as e:
                    print(f"  nie zgłoszono: {e}")
            break
    print(
        f"wysłanych bez potwierdzenia: {len(wysylki)}, trafień w poczcie: {trafienia}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
