"""Drugie sprawdzenie wymogów z ⚠️ i ❌ w zdaniach ze wszystkich koszyków, z kontrolą znaków i podpowiedziami."""

from __future__ import annotations

import json
import time
from pathlib import Path

from automat import baza_koszyki, obca_tresc, slad
from automat.brama import wyciag_json
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, znak
from automat.ocena_wymogow_zadanie import slug
from odsiew.ustawienia import KORZEN, brama_modelu

SZABLON = KORZEN / "automat" / "prompty" / "ocena-wymogow-drugie.md"
RANGA_ZNAKU = {BRAK: 0, CZESCIOWE: 1, MOCNE: 2}
MAKS_ZDAN = 3
LIMIT_WYWOLANIA_S = 600


def _czysc_tekst(tekst: str) -> str:
    return " ".join(str(tekst or "").replace("**", "").split())


def indeks_zdan_z_katalogu(koszyki, katalog_koszykow: str | Path, klucze_zdan: dict[int, str] | None = None) -> dict[int, dict]:
    """Buduje unikalny indeks zdań z plików koszyków (zdanie obecne w kilku koszykach trafia raz)."""
    kat = Path(katalog_koszykow)
    klucze = klucze_zdan or {}
    indeks: dict[int, dict] = {}
    for k in koszyki:
        plik = str(k["plik"])
        sciezka = kat / plik
        if not sciezka.is_file():
            continue
        try:
            dane = json.loads(sciezka.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        nazwa = str(dane.get("koszyk") or k.get("nazwa") or plik)
        for nr_str, tekst in (dane.get("zdania") or {}).items():
            try:
                nr = int(nr_str)
            except (TypeError, ValueError):
                continue
            if nr in indeks:
                continue
            indeks[nr] = {
                "nr": nr,
                "klucz": str(klucze.get(nr) or nr),
                "tekst": _czysc_tekst(tekst),
                "koszyk": nazwa,
                "plik_koszyka": plik,
            }
    return indeks


def indeks_zdan_z_danych(dane: str | Path) -> tuple[dict[int, dict], dict[str, dict], str]:
    """Zwraca (zdania_w_koszykach_wg_nr, wszystkie_zdania_wg_klucza, wersja_koszykow) z `dane/koszyki/`."""
    zapisane, wynik = baza_koszyki.migawka(Path(dane) / "koszyki")
    surowe = {
        int(z["nr"]): {"tekst": _czysc_tekst(z.get("tekst", "")), "klucz": str(z.get("klucz") or z["nr"])}
        for z in zapisane
    }
    wg_nr: dict[int, dict] = {}
    for k in wynik.get("koszyki") or []:
        nazwa = str(k["nazwa"])
        plik = f"{int(k['nr']):02d}-{slug(nazwa)}.json"
        sekcje = {int(nr): f"[{s['naglowek']}] " for s in k.get("sekcje", []) for nr in s.get("zdania", [])}
        for nr_raw in k.get("zdania") or []:
            nr = int(nr_raw)
            if nr in wg_nr or nr not in surowe:
                continue
            wg_nr[nr] = {
                "nr": nr,
                "klucz": surowe[nr]["klucz"],
                "tekst": sekcje.get(nr, "") + surowe[nr]["tekst"],
                "koszyk": nazwa,
                "plik_koszyka": plik,
            }
    wg_klucza: dict[str, dict] = {z["klucz"]: z for z in wg_nr.values()}
    for nr, info in surowe.items():
        wg_klucza.setdefault(
            info["klucz"],
            {"nr": nr, "klucz": info["klucz"], "tekst": info["tekst"], "koszyk": "", "plik_koszyka": ""},
        )
    return wg_nr, wg_klucza, str(wynik["skrot_zdan"])


def _tekst_zdan(indeks_zdan: dict[int, dict]) -> str:
    linie = []
    for z in indeks_zdan.values():
        etykieta = f"{z['nr']} | {z['koszyk']}" if z["koszyk"] else str(z["nr"])
        linie.append(f"[{etykieta}] {z['tekst']}")
    return "\n".join(linie)


def zbuduj_zapytanie(
    wymogi_do_sprawdzenia: list[dict],
    indeks_zdan: dict[int, dict],
    *,
    wskazane_sugestia: bool = False,
) -> tuple[tuple[str, ...], str, str]:
    """Zwraca (system_staly, system, tresc) dla jednego wywołania drugiego sprawdzenia."""
    instrukcja = SZABLON.read_text(encoding="utf-8").strip()
    naglowek_zdan = (
        "## Wskazane zdania z bazy (sugestia do sprawdzenia, nie gwarancja ✅)"
        if wskazane_sugestia
        else "## Zdania z bazy kandydata (numer | koszyk)"
    )
    system_staly = (
        f"{obca_tresc.REGULA}\n\n{instrukcja}",
        f"{naglowek_zdan}\n{_tekst_zdan(indeks_zdan)}",
    )
    wpisy = [{"nr": int(w["nr"]), "wymog": str(w.get("wymog") or w.get("tekst") or "")} for w in wymogi_do_sprawdzenia]
    if wskazane_sugestia:
        for w in wpisy:
            w["sugestia_zdan"] = list(indeks_zdan)
    tresc = obca_tresc.opakuj(json.dumps(wpisy, ensure_ascii=False, indent=1), "wymogi z ogłoszenia")
    return system_staly, "Oceń podane wymogi na podstawie listy zdań kandydata i zwróć JSON.", tresc


def _parsuj_numer_zdania(wartosc) -> int | None:
    if isinstance(wartosc, bool):
        return None
    if isinstance(wartosc, int):
        return wartosc
    if isinstance(wartosc, str) and wartosc.strip().isdigit():
        return int(wartosc.strip())
    return None


def parsuj_odpowiedz(surowy: str) -> dict[int, dict]:
    """Odczytuje wynik modelu jako mapę {nr_wymogu: {'ocena': znak|None, 'zdania': list}}."""
    dane = wyciag_json(surowy)
    if isinstance(dane, dict):
        lista = dane.get("wyniki")
        if not isinstance(lista, list):
            raise ValueError("odpowiedź drugiego sprawdzenia nie zawiera listy 'wyniki'")
    elif isinstance(dane, list):
        lista = dane
    else:
        raise ValueError("odpowiedź drugiego sprawdzenia ma niepoprawny format")

    wynik: dict[int, dict] = {}
    for poz in lista:
        if not isinstance(poz, dict):
            continue
        nr = poz.get("nr")
        if not isinstance(nr, int) or isinstance(nr, bool):
            continue
        zdania = poz.get("zdania")
        wynik[nr] = {
            "ocena": znak(poz.get("ocena") if "ocena" in poz else poz.get("znak")),
            "zdania": zdania if isinstance(zdania, list) else [],
        }
    return wynik


def _poprawne_zdania(surowe, indeks_zdan: dict[int, dict]) -> list[int]:
    if not isinstance(surowe, list):
        return []
    widziane: list[int] = []
    for x in surowe:
        nr = _parsuj_numer_zdania(x)
        if nr is not None and nr in indeks_zdan and nr not in widziane:
            widziane.append(nr)
            if len(widziane) >= MAKS_ZDAN:
                break
    return widziane


def _podpowiedz(z: dict) -> dict:
    return {"nr": z["nr"], "klucz": z["klucz"], "tekst": z["tekst"], "koszyk": z["koszyk"]}


def zastosuj_wyniki(
    pozycje: list[dict],
    wyniki_modelu: dict[int, dict],
    indeks_zdan: dict[int, dict],
    *,
    tylko_nr: set[int] | None = None,
    pole_znaku: str = "znak",
) -> tuple[list[dict], int]:
    """Stosuje wyniki drugiego sprawdzenia z twardą kontrolą kodem; zwraca (nowe_pozycje, ile_podniesionych)."""
    nowe: list[dict] = []
    podniesione = 0
    for poz in pozycje:
        kopia = dict(poz)
        if "zdania" in kopia and isinstance(kopia["zdania"], list):
            kopia["zdania"] = list(kopia["zdania"])
        if "podpowiedzi" in kopia and isinstance(kopia["podpowiedzi"], list):
            kopia["podpowiedzi"] = [dict(x) for x in kopia["podpowiedzi"]]

        nr = kopia["nr"]
        stary = znak(kopia.get(pole_znaku))
        if (tylko_nr is not None and nr not in tylko_nr) or stary not in (CZESCIOWE, BRAK) or nr not in wyniki_modelu:
            nowe.append(kopia)
            continue

        odp = wyniki_modelu[nr]
        zdania_ok = _poprawne_zdania(odp.get("zdania"), indeks_zdan)
        propozycja = odp.get("ocena")
        if (
            propozycja in RANGA_ZNAKU
            and RANGA_ZNAKU[propozycja] > RANGA_ZNAKU[stary]
            and zdania_ok
        ):
            kopia[pole_znaku] = propozycja
            kopia["zdania"] = zdania_ok
            pierwszy = indeks_zdan[zdania_ok[0]]
            if pierwszy.get("plik_koszyka"):
                kopia["koszyk"] = pierwszy["plik_koszyka"]
            elif pierwszy.get("koszyk"):
                kopia["koszyk"] = pierwszy["koszyk"]
            podniesione += 1
        else:
            kopia[pole_znaku] = stary

        if kopia[pole_znaku] == MOCNE:
            kopia.pop("podpowiedzi", None)
        else:
            kopia["podpowiedzi"] = [_podpowiedz(indeks_zdan[n]) for n in zdania_ok]
        nowe.append(kopia)
    return nowe, podniesione


@slad.wezel("Odsiew: drugie sprawdzenie wymogów", pomin=("brama", "log"))
def sprawdz_wymogi(
    wymogi_do_sprawdzenia: list[dict],
    indeks_zdan: dict[int, dict],
    model: str,
    *,
    brama=None,
    wysilek: str | None = None,
    log=None,
    wskazane_sugestia: bool = False,
) -> dict[int, dict]:
    """Jedno wywołanie modelu na listę wymogów wobec zadanych zdań z bazy."""
    if not wymogi_do_sprawdzenia or not indeks_zdan:
        return {}
    brama_wyw = brama_modelu if brama is None else brama
    system_staly, system, tresc = zbuduj_zapytanie(
        wymogi_do_sprawdzenia, indeks_zdan, wskazane_sugestia=wskazane_sugestia
    )
    start = time.monotonic()
    surowy = brama_wyw.zapytaj_model(
        system,
        tresc,
        model=model,
        wysilek=wysilek,
        prob=2,
        rodzaj="ocena_wymogow",
        log=log,
        timeout=LIMIT_WYWOLANIA_S,
        system_staly=system_staly,
    )
    wyniki = parsuj_odpowiedz(surowy)
    slad.dane(
        {"wyniki": wyniki, "czas_s": round(time.monotonic() - start, 3)},
        wejscie={"liczba_wymogow": len(wymogi_do_sprawdzenia), "liczba_zdan": len(indeks_zdan), "model": model},
    )
    return wyniki


def sprawdz_po_pierwszej(
    lista_wymogow: list[dict],
    oceny_pierwsze: list[dict],
    indeks_zdan: dict[int, dict],
    model: str,
    *,
    brama=None,
    wysilek: str | None = None,
    log=None,
) -> tuple[list[dict], int, str | None]:
    """Uruchamia drugie sprawdzenie dla ⚠️ i ❌; błąd zostawia pierwszą ocenę bez psucia oferty."""
    niepelne = [
        {"nr": p["nr"], "wymog": lista_wymogow[p["nr"] - 1]["tekst"]}
        for p in oceny_pierwsze
        if znak(p.get("ocena")) in (CZESCIOWE, BRAK)
    ]
    if not niepelne or not indeks_zdan:
        return oceny_pierwsze, 0, None
    brama_wyw = brama_modelu if brama is None else brama
    if not callable(getattr(brama_wyw, "zapytaj_model", None)):
        return oceny_pierwsze, 0, None
    try:
        wyniki = sprawdz_wymogi(niepelne, indeks_zdan, model, brama=brama_wyw, wysilek=wysilek, log=log)
    except Exception as e:  # noqa: BLE001 — błąd drugiego wywołania zostawia pierwszą ocenę
        if log:
            log(f"  [drugie sprawdzenie] pominięto po błędzie: {e}")
        return oceny_pierwsze, 0, str(e)
    zaktualizowane, ile = zastosuj_wyniki(oceny_pierwsze, wyniki, indeks_zdan, pole_znaku="ocena")
    return zaktualizowane, ile, None
