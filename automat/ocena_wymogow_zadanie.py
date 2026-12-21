"""Składa polecenie, plik wymogów i katalog koszyków dla agenta oceniającego wymogi ogłoszenia."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from automat import obca_tresc
from model_prompt import ZadanieAgenta, prefiks  # noqa: E402

SZABLON = Path(__file__).resolve().parent / "prompty" / "ocena-wymogow.md"
PLIK_SKROTU = ".skrot_zdan"
_ZMIENNA = re.compile(r"\{\{[A-Z_]+\}\}")


def slug(nazwa: str) -> str:
    """Zamienia nazwę koszyka na fragment nazwy pliku (ASCII, małe litery, max 40 znaków)."""
    tekst = nazwa.replace("ł", "l").replace("Ł", "L")
    tekst = unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", tekst).strip("-")[:40]


def _tekst_wymogu(w) -> str:
    if isinstance(w, str):
        return w
    if "tekst" in w:
        return str(w["tekst"])
    return str(w["wymog"])


def zapisz_wymogi(plik: str | Path, wymogi) -> Path:
    """Zapisuje listę wymogów jako JSON w granicach obcej treści (UTF-8, wcięcie 1)."""
    sciezka = Path(plik)
    sciezka.parent.mkdir(parents=True, exist_ok=True)
    wpisy = [{"nr": i, "wymog": _tekst_wymogu(w)} for i, w in enumerate(wymogi, 1)]
    dane_json = json.dumps(wpisy, ensure_ascii=False, indent=1)
    sciezka.write_text(obca_tresc.opakuj(dane_json, "wymogi z ogłoszenia"), encoding="utf-8")
    return sciezka


def _pozycje_z_katalogu_tekstowego(katalog: str, mapa: dict) -> list[dict]:
    wynik = []
    for linia in katalog.splitlines():
        m = re.match(r"^\s*(\d+)\.\s+(.*)$", linia)
        if not m:
            continue
        nr, reszta = int(m.group(1)), m.group(2)
        nazwa = next((n for n in mapa if reszta.startswith(f"{n}: ")), None)
        if nazwa is not None:
            opis = reszta[len(nazwa) + 2:]
        else:
            nazwa, _, opis = reszta.partition(": ")
        wynik.append({"nr": nr, "nazwa": nazwa, "opis": opis, "zdania": mapa.get(nazwa, {})})
    return wynik


def _rozpakuj_koszyki(koszyki, skrot_zdan: str | None = None) -> tuple[list[tuple[int, str, str, dict[str, str]]], str]:
    if isinstance(koszyki, dict):
        skrot = skrot_zdan if skrot_zdan is not None else koszyki.get("skrot_zdan")
        pozycje = koszyki.get("koszyki", [])
        if isinstance(pozycje, dict):
            katalog = koszyki.get("katalog") or []
            if isinstance(katalog, str):
                lista = _pozycje_z_katalogu_tekstowego(katalog, pozycje)
            elif isinstance(katalog, list):
                lista = [
                    {
                        "nr": p.get("nr") or p.get("numer") or i,
                        "nazwa": p["nazwa"],
                        "opis": p.get("opis", ""),
                        "zdania": pozycje.get(p["nazwa"], {}),
                    }
                    for i, p in enumerate(katalog, 1)
                ]
            else:
                lista = [
                    {"nr": i, "nazwa": nazwa, "opis": "", "zdania": zdania}
                    for i, (nazwa, zdania) in enumerate(pozycje.items(), 1)
                ]
        else:
            lista = list(pozycje)
    else:
        skrot = skrot_zdan
        lista = list(koszyki)

    wynik = []
    for i, k in enumerate(lista, 1):
        nr = int(k.get("nr") or k.get("numer") or i)
        zdania = {str(n): str(t) for n, t in (k.get("zdania") or {}).items()}
        wynik.append((nr, str(k["nazwa"]), str(k.get("opis", "")), zdania))

    if skrot is None:
        skrot = hashlib.sha256(
            json.dumps(wynik, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
    return wynik, str(skrot)


def zapisz_koszyki(katalog: str | Path, koszyki, *, skrot_zdan: str | None = None) -> list[dict]:
    """Zapisuje pliki koszyków NN-<slug>.json i odtwarza katalog po zmianie `skrot_zdan`."""
    kat = Path(katalog)
    pozycje, klucz = _rozpakuj_koszyki(koszyki, skrot_zdan=skrot_zdan)
    oczekiwane = [f"{nr:02d}-{slug(nazwa)}.json" for nr, nazwa, _, _ in pozycje]
    znacznik = kat / PLIK_SKROTU
    aktualny = znacznik.read_text(encoding="utf-8").strip() if znacznik.is_file() else None
    istniejace = {p.name for p in kat.glob("*.json")} if kat.is_dir() else set()

    if aktualny != klucz or istniejace != set(oczekiwane):
        kat.mkdir(parents=True, exist_ok=True)
        if znacznik.is_file():
            znacznik.unlink()
        for stary in kat.glob("*.json"):
            stary.unlink()
        for plik, (_, nazwa, _, zdania) in zip(oczekiwane, pozycje):
            tresc = json.dumps({"koszyk": nazwa, "zdania": zdania}, ensure_ascii=False, indent=1)
            (kat / plik).write_text(tresc, encoding="utf-8")
        znacznik.write_text(klucz, encoding="utf-8")

    return [
        {"plik": plik, "nazwa": nazwa, "opis": opis}
        for plik, (_, nazwa, opis, _) in zip(oczekiwane, pozycje)
    ]


def zbuduj(
    wymogi,
    koszyki,
    plik_wymogow: str | Path,
    katalog_koszykow: str | Path,
    plik_wyniku: str | Path,
) -> ZadanieAgenta:
    """Składa `ZadanieAgenta` z szablonu `ocena-wymogow.md` i katalogu koszyków."""
    szablon = SZABLON.read_text(encoding="utf-8")
    katalog = "\n".join(f"- {k['plik']}: {k['opis']}" for k in koszyki)
    podstawienia = {
        "{{PLIK_WYMOGOW}}": str(plik_wymogow),
        "{{LICZBA_WYMOGOW}}": str(len(wymogi)),
        "{{KATALOG_KOSZYKOW}}": str(katalog_koszykow),
        "{{KATALOG}}": katalog,
        "{{PLIK_WYNIKU}}": str(plik_wyniku),
    }
    tekst = _ZMIENNA.sub(lambda m: podstawienia.get(m.group(0), m.group(0)), szablon)
    if "{{" in tekst:
        raise ValueError("niepodstawiona zmienna w poleceniu oceny wymogów")
    return ZadanieAgenta(prefiks(), tekst)
