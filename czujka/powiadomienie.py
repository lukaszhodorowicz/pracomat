"""Powiadomienie o biegu: tekst raportu, zapis do pliku i opcjonalny webhook (adres w konfiguracji); bez żadnego komunikatora na stałe.

Raport zawsze trafia na standardowe wyjście biegu; plik (dopisywanie) i webhook (POST JSON `{"text": ...}`) działają tylko
wtedy, gdy ustawione w `[powiadomienie]`. Awaria powiadomienia nigdy nie psuje biegu: błąd idzie na stderr.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path


def raport_biegu(wyniki: list, na_sucho: bool, max_ofert: int = 25) -> str:
    """Zwięzły raport: liczby per portal i lista pierwszych nowych ofert."""
    nowe = [o for w in wyniki for o in w.nowe]
    linie = [f"Czujka cv-match{' (na sucho)' if na_sucho else ''}: nowych ofert {len(nowe)}"]
    for w in wyniki:
        status = "PRZERWANY" if w.przerwany else "WSTRZYMANY" if w.wstrzymany else "ok"
        linie.append(f"  {w.portal}: pobrane {w.pobrane}, po filtrach {len(w.oferty)}, nowe {len(w.nowe)} [{status}]")
        if getattr(w, "podsumowanie", ""):
            linie.append(f"    {w.podsumowanie}")
    for o in nowe[:max_ofert]:
        linie.append(f"\n• {o['tytul'] or '?'} — {o['firma'] or '?'} [{o['portal']}]\n{o['url']}")
    if len(nowe) > max_ofert:
        linie.append(f"\n…i {len(nowe) - max_ofert} dalszych.")
    return "\n".join(linie)[:4000]


def wyslij(ust: dict, tekst: str) -> None:
    """Dopisuje tekst do pliku i wysyła go na webhook, jeśli ustawione; błędy tylko na stderr."""
    if ust.get("plik"):
        try:
            with open(Path(ust["plik"]).expanduser(), "a", encoding="utf-8") as f:
                f.write(tekst + "\n\n")
        except OSError as e:
            print(f"ALARM (zapis powiadomienia padł: {e}): {tekst}", file=sys.stderr, flush=True)
    if ust.get("webhook_url"):
        try:
            zapytanie = urllib.request.Request(
                ust["webhook_url"], data=json.dumps({"text": tekst}).encode(), headers={"Content-Type": "application/json"}
            )
            urllib.request.urlopen(zapytanie, timeout=30)
        except (OSError, ValueError) as e:
            print(f"ALARM (webhook padł: {e}): {tekst}", file=sys.stderr, flush=True)
