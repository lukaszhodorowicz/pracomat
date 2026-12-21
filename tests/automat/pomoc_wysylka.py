"""Przygotowanie scenariusza, w którym program wysyłki naprawdę wyśle ofertę: puls usługi, adres formularza i zaliczony system.

Ocena „Wyślij zgłoszenie” (`automat/wysylka_obsluga.py`) działa w testach bez atrapy, więc scenariusz podaje jej dane.
"""

import datetime
import json
from pathlib import Path

from automat import teczka
from automat import wysylka_puls as wp
from automat.stan_wysylki import Wysylki
from automat.systemy import system_dla_adresu

LEVER = "https://jobs.lever.co/firma-testowa/0000-1111"


def gotowa_wysylka(kon, s, o: dict, kanal_url: str = "") -> Path:
    """Świeży puls, adres w `do-wysylki.json` (podany, zapisany wcześniej albo Lever) i zaliczenie systemu; zwraca teczkę oferty."""
    wyniki = Path(kon["sciezki.wyniki"])
    kat = teczka.znajdz(wyniki, o["tab"], o["id"]) or teczka.zaloz(wyniki, o, "b", datetime.date.today())
    plik = kat / "do-wysylki.json"
    d = json.loads(plik.read_text(encoding="utf-8")) if plik.is_file() else {}
    d["kanal_url"] = kanal_url or d.get("kanal_url") or LEVER
    plik.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    wp.zapisz_puls(s)
    Wysylki(s).zalicz(system_dla_adresu(kon.systemy, d["kanal_url"]).nazwa, "test")
    return kat
