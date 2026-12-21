"""Kontrola końcowa wysyłki przed kliknięciem: pola, pliki (także CV podpięte z konta pracuj.pl) i problemy do dowodu.

Wydzielone z `przebieg_wysylki.py` (limit 300 linii). Plik pominięty w próbie trafia do dowodu jako „pominięty”.
CV z konta (`cv_z_konta`) nie ma pola pliku w formularzu: potwierdza je nazwa w tekście strony. Gdy jej nie widać,
dowód dostaje `konto_cv.nazwa_w_formularzu = false`, a w trybie `wyslij` to także problem (zatrzymanie przed
kliknięciem wysyłki); w trybie `reczna` klika człowiek, więc zostaje sam zapis w dowodzie.
"""

from __future__ import annotations

from pathlib import Path

from automat import dowod
from automat import kontrola_formularza as kf
from automat import safari_js as sj
from automat.pliki_agenta import plik_wysylajacy


def pole_pliku(spis: dict, nazwa: str) -> dict | None:
    """Pole pliku z tym plikiem, pole Dropzone albo zaznaczona pozycja LinkedIna z nazwą pliku."""
    for p in spis.get("pola", []):
        if p.get("typ") != "file":
            continue
        if p.get("dropzone") or any(
            f.get("nazwa") == nazwa for f in p.get("pliki", [])
        ):
            return p
    trafione = [
        t for t in spis.get("wybrane_pliki", []) if kf.norm(nazwa) in kf.norm(t)
    ]
    return {"linkedin_wybrany": trafione[0]} if trafione else None


def ustawienia_plikow(s) -> dict:
    """Ustawienia plików systemu w kształcie słownika z bieg.json (dla `plik_wysylajacy`)."""
    return {
        "pliki_w_probie": s.pliki_w_probie,
        "kolejnosc_plikow": list(s.kolejnosc_plikow),
        "cv_z_konta": s.cv_z_konta,
    }


def _cv_z_konta(w: dict, nazwa: str, p: dict, tekst: str) -> bool:
    """CV podpięte z konta: nazwa w tekście formularza do dowodu; zwraca, czy ją widać."""
    widac = kf.norm(Path(nazwa).stem) in kf.norm(tekst)
    if "konto_cv" in w:  # podmiana na koncie odbyła się w tym biegu (nie w próbie)
        w["konto_cv"]["nazwa_w_formularzu"] = widac
    w["pliki"].append(
        {
            "nazwa": nazwa,
            "rozmiar_dysk": p["rozmiar"],
            "z_konta": True,
            "potwierdzony": widac,
            "opis": "CV z konta: nazwa " + ("widoczna" if widac else "NIEWIDOCZNA") + " w tekście formularza",
        }
    )
    return widac


def kontrola_koncowa(b, spis: dict, s, pliki: dict, wgrane: list) -> None:
    """Pola, pliki i problemy do wyniku biegu `b` (Przebieg); pliki pominięte w próbie zapisane jako „pominięty”."""
    tekst = b.safari.js(sj.TEKST).get("tekst", "")
    w = b.wynik
    w["pola"] = dowod.pola_do_dowodu(spis)
    w["captcha"] = spis.get("captcha", [])
    w["przycisk_wysylki_znaleziony"] = any(
        kf.przycisk_wysylki(x, s.przycisk_wysylki)
        for x in spis.get("przyciski", [])
    )
    oczekiwane, brak_cv = {}, []
    for nazwa, p in pliki.items():
        if s.cv_z_konta and p["rola"] == "cv":
            if not _cv_z_konta(w, nazwa, p, tekst) and b.z["tryb"] == "wyslij":
                brak_cv.append(f"CV z konta niewidoczne w formularzu: {nazwa} (formularz może mieć inne CV)")
            continue
        reczny = b.z["tryb"] == "reczna" and nazwa == plik_wysylajacy(ustawienia_plikow(s), pliki)
        if nazwa not in wgrane and (b.z["tryb"] == "proba" or reczny):
            w["pliki"].append(
                {
                    "nazwa": nazwa,
                    "rozmiar_dysk": p["rozmiar"],
                    "w_probie": "pominięty",
                }
            )
            continue
        pole = pole_pliku(spis, nazwa)
        ok, opis = (
            kf.plik_potwierdzony(pole, nazwa, p["rozmiar"], tekst)
            if pole
            else (False, "brak pola")
        )
        w["pliki"].append(
            {
                "nazwa": nazwa,
                "rozmiar_dysk": p["rozmiar"],
                "potwierdzony": ok,
                "opis": opis,
            }
        )
        oczekiwane[nazwa] = (p["rozmiar"], pole)
    problemy = kf.braki_formularza(
        spis, kf.korpus(b.teczka, b.kandydat), oczekiwane, tekst
    )
    w["puste_wymagane"] = [
        x.split(": ", 1)[-1] for x in problemy if x.startswith("wymagane")
    ]
    w["problemy"] = problemy + brak_cv
