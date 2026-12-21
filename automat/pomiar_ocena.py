"""Odtwarza krok oceny wymogów w koszykach na potrzeby `automat.pomiar_zapytan`."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from automat import baza_koszyki, kontrole_pominiecia
from automat.dopasowanie_wymogow import BRAK, MOCNE
from automat.ocena_wymogow_zadanie import zapisz_koszyki
from odsiew import dopasowanie_magazyn, ocena_wymogow


def dopasowanie_z_teczki(kat: Path) -> dict | None:
    """Wynik dopasowania z wiersza zapisanego w teczce; starsza teczka daje go z mapy wymagań w `ocena.md`."""
    plik = kat / "_surowe/wiersz-baserow.json"
    wiersz = json.loads(plik.read_text(encoding="utf-8")) if plik.is_file() else {}
    if (wynik := dopasowanie_magazyn.odczytaj(wiersz)) and wynik.get("stan") == "ok":
        return wynik
    ocena = kontrole_pominiecia.ocena_ponizej_progu("ocena 0%", kat)
    znaki = [(w, MOCNE) for w in ocena.mocne] + [(w, BRAK) for w in ocena.braki]
    if not znaki:
        return None
    return {
        "stan": "ok", "procent": 0, "liczby": {"mocne": len(ocena.mocne), "czesciowe": 0, "braki": len(ocena.braki)},
        "pozycje": [{"nr": i, "typ": "kluczowy", "wymog": w, "koszyk": "", "znak": z} for i, (w, z) in enumerate(znaki, 1)],
    }


def zmierz(r, dane: Path, oferta: dict, dopasowanie: dict) -> dict:
    """Wywołuje `ocena_wymogow.ocen` z koszykami konta (albo koszykiem próbnym) na atrapie bramy."""
    wymogi = [
        {"typ": p["typ"], "tekst": p["wymog"]}
        for p in dopasowanie.get("pozycje") or [{"typ": "kluczowy", "wymog": oferta["tytul"]}]
    ]
    if (dane / "koszyki" / "koszyki.json").is_file():
        spis, lista_k = baza_koszyki.dla_oceny(dane)
    else:
        spis = "1. Rdzeń: kompetencje"
        lista_k = [{"koszyk": "Rdzeń", "zdania": {"1": "Kompetencje"}}]
    with tempfile.TemporaryDirectory(prefix="pomiar-koszyki-") as kat_k:
        pliki = zapisz_koszyki(kat_k, {"katalog": spis, "koszyki": {x["koszyk"]: x["zdania"] for x in lista_k}})
        r.odpowiedzi["ocena_wymogow"] = json.dumps(
            [{"nr": i, "koszyk": pliki[0]["plik"], "ocena": "✅"} for i in range(1, len(wymogi) + 1)],
            ensure_ascii=False,
        )
        return ocena_wymogow.ocen(wymogi, pliki, kat_k, "atrapa")
