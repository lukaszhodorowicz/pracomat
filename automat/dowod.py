"""Dowód wysyłki w teczce (faza 3): `_wysylka/<RRRRMMDD-HHMMSS>-<tryb>/` z wynik.json, tekstem strony i HTML.

`wynik.json` ma stały zestaw kluczy (KLUCZE), sprawdzany testem. Ten sam słownik, bez długich tekstów,
idzie POST-em na serwer, więc strona pokazuje wynik bez czekania na Syncthing.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

KLUCZE = (
    "zadanie",
    "tryb",
    "system",
    "poczatek",
    "koniec",
    "adres_start",
    "adres_koniec",
    "firma",
    "tytul",
    "pola",
    "puste_wymagane",
    "pliki",
    "captcha",
    "przycisk_wysylki_znaleziony",
    "kliknieto_wyslij",
    "potwierdzenie",
    "zatrzymanie",
    "agent",
    "problemy",
    "pliki_dowodu",
)


def szkielet(zadanie: dict, system: str) -> dict:
    """Pusty wynik biegu z kompletem kluczy."""
    teraz = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "zadanie": {k: zadanie.get(k) for k in ("id", "tab", "wiersz", "tryb")},
        "tryb": zadanie.get("tryb"),
        "system": system,
        "poczatek": teraz,
        "koniec": "",
        "adres_start": "",
        "adres_koniec": "",
        "firma": {"zgodna": None, "cytat": ""},
        "tytul": {"zgodny": None, "opis": ""},
        "pola": [],
        "puste_wymagane": [],
        "pliki": [],
        "captcha": [],
        "przycisk_wysylki_znaleziony": False,
        "kliknieto_wyslij": False,
        "potwierdzenie": {"znalezione": False, "cytat": ""},
        "zatrzymanie": {"powod": "", "szczegol": ""},
        "agent": {"model": "", "czas_s": 0, "usd": 0, "raport": ""},
        "problemy": [],
        "pliki_dowodu": [],
    }


def braki_schematu(wynik: dict) -> list:
    """Klucze, których brakuje w wyniku (test schematu)."""
    return [k for k in KLUCZE if k not in wynik]


def pola_do_dowodu(spis: dict) -> list:
    """Pola ze spisu strony w kształcie dowodu: etykieta, typ, wymagane, skrót wartości."""
    wynik = []
    for p in spis.get("pola", []):
        if p.get("typ") == "file":
            w = ", ".join(
                f"{f['nazwa']} ({f['rozmiar']} B)" for f in p.get("pliki", [])
            )
        elif p.get("typ") in ("checkbox", "radio"):
            w = "zaznaczone" if p.get("zaznaczone") else ""
        else:
            w = str(p.get("wartosc") or "")
        wynik.append(
            {
                "etykieta": (p.get("etykieta") or p.get("nazwa") or "")[:120],
                "typ": p.get("typ"),
                "wymagane": bool(p.get("wymagane")),
                "wartosc": w[:160],
                "tylko_odczyt": bool(p.get("readOnly")),
            }
        )
    return wynik


def katalog(teczka: Path, tryb: str, czas: datetime.datetime | None = None) -> Path:
    """Nowy katalog dowodu w teczce."""
    t = (czas or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    kat = Path(teczka) / "_wysylka" / f"{t}-{tryb}"
    kat.mkdir(parents=True, exist_ok=True)
    return kat


def zapisz(
    kat: Path, wynik: dict, tekst_przed: str = "", tekst_po: str = "", html: str = ""
) -> dict:
    """Zapisuje pliki dowodu; uzupełnia `pliki_dowodu` i `koniec`; zwraca wynik."""
    wynik["koniec"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    for nazwa, tresc in (
        ("tekst-przed.txt", tekst_przed),
        ("tekst-po.txt", tekst_po),
        ("strona.html", html),
    ):
        if tresc:
            (kat / nazwa).write_text(tresc, encoding="utf-8")
            wynik["pliki_dowodu"].append(nazwa)
    wynik["pliki_dowodu"].append("wynik.json")
    (kat / "wynik.json").write_text(
        json.dumps(wynik, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return wynik
