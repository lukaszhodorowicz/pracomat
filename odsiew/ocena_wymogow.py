"""Uruchamia agenta oceniającego wymogi oferty w koszykach, sprawdza wynik kodem i liczy procent dopasowania."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path

from automat import slad
from automat.dopasowanie_wymogow import BladOceny, policz, znak
from automat.narzedzia_agentow import uprawnienia
from automat.ocena_wymogow_zadanie import zapisz_wymogi, zbuduj
from automat.polityka_oceny import WARTOSC_CZESCIOWO
from odsiew.ocena_wymogow_drugie import indeks_zdan_z_katalogu, sprawdz_po_pierwszej
from odsiew.ustawienia import KORZEN, brama_modelu
from model_prompt import ZadanieAgenta

LIMIT_AGENTA_S = 600


def _sprawdz_odpowiedz(
    plik_wyniku: Path,
    liczba_wymogow: int,
    dozwolone_koszyki: set[str],
) -> tuple[list[dict] | None, str, list[str]]:
    """Sprawdza plik `ocena.json` w kodzie: lista, numery 1..N po razie, znane koszyki i znaki po `znak()`."""
    if not plik_wyniku.is_file():
        return None, "", ["brak pliku wyniku ocena.json"]
    try:
        surowy = plik_wyniku.read_text(encoding="utf-8")
    except OSError as e:
        return None, "", [f"nie można odczytać pliku wyniku: {e}"]
    try:
        dane = json.loads(surowy)
    except ValueError as e:
        return None, surowy, [f"niepoprawny JSON w pliku wyniku: {e}"]
    if not isinstance(dane, list):
        return None, surowy, ["odpowiedź musi być listą JSON"]

    powody: list[str] = []
    wg_nr: dict[int, dict] = {}
    for i, poz in enumerate(dane, 1):
        if not isinstance(poz, dict):
            powody.append(f"pozycja {i}: oczekiwano obiektu JSON")
            continue
        nr = poz.get("nr")
        if not isinstance(nr, int) or isinstance(nr, bool) or not 1 <= nr <= liczba_wymogow:
            powody.append(f"numer spoza 1..{liczba_wymogow}: {nr!r}")
            continue
        if nr in wg_nr:
            powody.append(f"wymóg {nr}: numer podwojony")
            continue
        koszyk = poz.get("koszyk")
        if not isinstance(koszyk, str) or koszyk not in dozwolone_koszyki:
            powody.append(f"wymóg {nr}: nieznany koszyk {koszyk!r}")
        z = znak(poz.get("ocena"))
        if z is None:
            powody.append(f"wymóg {nr}: nieznany znak {poz.get('ocena')!r}")
        wg_nr[nr] = {"nr": nr, "koszyk": koszyk, "ocena": z}

    brak = [n for n in range(1, liczba_wymogow + 1) if n not in wg_nr]
    if brak:
        powody.append("brak oceny wymogów: " + ", ".join(map(str, brak)))
    if powody:
        return None, surowy, powody
    return [wg_nr[n] for n in range(1, liczba_wymogow + 1)], surowy, []


@slad.wezel("Odsiew: ocena dopasowania wymogów", pomin=("brama", "log"))
def ocen(
    wymogi,
    koszyki,
    katalog_koszykow,
    model,
    *,
    wagi=None,
    wartosc_czesciowo=None,
    brama=None,
    log=None,
    drugie_sprawdzenie: bool = True,
    klucze_zdan: dict[int, str] | None = None,
    wysilek: str | None = None,
) -> dict:
    """Ocenia listę wymogów jednym agentem (`Read,Write`, bez `Bash`), ponawia raz po błędzie i liczy procent."""
    wartosc_cz = WARTOSC_CZESCIOWO if wartosc_czesciowo is None else wartosc_czesciowo
    lista_wymogow = list(wymogi)
    lista_koszykow = list(koszyki)
    sciezka_koszykow = Path(katalog_koszykow)

    if not lista_wymogow:
        wyliczenie = policz([], [], wagi=wagi, wartosc_czesciowo=wartosc_cz)
        wynik = {
            **wyliczenie,
            "oceny": [],
            "powod": "brak wymogów",
            "ponowienia": 0,
            "narzedzia": "",
            "dozwolone": [],
            "czas_s": 0.0,
        }
        slad.dane(
            {"wynik_plik": "", **wynik},
            wejscie={
                "wymogi": lista_wymogow,
                "koszyki": lista_koszykow,
                "katalog_koszykow": str(sciezka_koszykow),
                "model": model,
                "wagi": wagi,
                "wartosc_czesciowo": wartosc_czesciowo,
                "polecenie": "",
            },
        )
        return wynik

    brama_wyw = brama_modelu if brama is None else brama
    dozwolone_koszyki = {str(k["plik"]) for k in lista_koszykow}
    katalog_zadania = Path(tempfile.mkdtemp(prefix="ocena-wymogow-"))

    try:
        plik_wymogow = zapisz_wymogi(katalog_zadania / "wymogi.json", lista_wymogow)
        plik_wyniku = katalog_zadania / "ocena.json"
        zadanie_bazowe = zbuduj(lista_wymogow, lista_koszykow, plik_wymogow, sciezka_koszykow, plik_wyniku)
        narz = uprawnienia("ocena-wymogow", KORZEN, teczka=katalog_zadania, dane=sciezka_koszykow)

        oceny: list[dict] | None = None
        surowy_wynik = ""
        powody: list[str] = []
        ponowienia = 0
        czas_s = 0.0
        ostatnie_zadanie = zadanie_bazowe

        for proba in range(2):
            if proba == 1:
                ponowienia = 1
                plik_wyniku.unlink(missing_ok=True)
                dopisek = f"\n\nUWAGA: poprzednia odpowiedź była niepoprawna: {'; '.join(powody)}. Zapisz plik od nowa."
                zadanie = ZadanieAgenta(zadanie_bazowe.bloki, zadanie_bazowe.tresc + dopisek)
            else:
                zadanie = zadanie_bazowe
            ostatnie_zadanie = zadanie

            start = time.monotonic()
            brama_wyw.uruchom_agenta(
                zadanie,
                narz.narzedzia,
                model=model,
                katalog=katalog_zadania,
                timeout=LIMIT_AGENTA_S,
                rodzaj="ocena_wymogow",
                log=log,
                dozwolone=narz.dozwolone,
            )
            czas_s += time.monotonic() - start

            oceny, surowy_wynik, powody = _sprawdz_odpowiedz(plik_wyniku, len(lista_wymogow), dozwolone_koszyki)
            if not powody:
                break

        wejscie_sladu = {
            "wymogi": lista_wymogow,
            "koszyki": lista_koszykow,
            "katalog_koszykow": str(sciezka_koszykow),
            "model": model,
            "wagi": wagi,
            "wartosc_czesciowo": wartosc_czesciowo,
            "system": ostatnie_zadanie.system,
            "polecenie": ostatnie_zadanie.tresc,
        }

        if powody or oceny is None:
            slad.dane(
                {
                    "wynik_plik": surowy_wynik,
                    "procent": None,
                    "powod": "; ".join(powody),
                    "ponowienia": ponowienia,
                    "narzedzia": narz.narzedzia,
                    "dozwolone": list(narz.dozwolone),
                    "czas_s": round(czas_s, 3),
                },
                wejscie=wejscie_sladu,
            )
            raise BladOceny(powody)

        if drugie_sprawdzenie:
            indeks_zdan = indeks_zdan_z_katalogu(lista_koszykow, sciezka_koszykow, klucze_zdan=klucze_zdan)
            start_d = time.monotonic()
            oceny, _, _ = sprawdz_po_pierwszej(
                lista_wymogow, oceny, indeks_zdan, model, brama=brama_wyw, wysilek=wysilek, log=log
            )
            czas_s += time.monotonic() - start_d

        wyliczenie = policz(lista_wymogow, oceny, wagi=wagi, wartosc_czesciowo=wartosc_cz)
        powod = None if wyliczenie["procent"] is not None else "wszystkie wymogi pominięte (➖)"
        wynik = {
            **wyliczenie,
            "oceny": oceny,
            "powod": powod,
            "ponowienia": ponowienia,
            "narzedzia": narz.narzedzia,
            "dozwolone": list(narz.dozwolone),
            "czas_s": round(czas_s, 3),
        }
        slad.dane({"wynik_plik": surowy_wynik, **wynik}, wejscie=wejscie_sladu)
        return wynik
    finally:
        shutil.rmtree(katalog_zadania, ignore_errors=True)
