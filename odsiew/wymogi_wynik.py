"""Składanie i kontrola rekordu wyniku wymogów z odpowiedzi lokalnego modelu pól (NuExtract3).

Czysta logika bez sieci i bez zapisu do bazy: zamienia odpowiedź serwera modelu w rekord JSON o stałej kolejności
kluczy, odróżnia ofertę bez wymogów (`stan == "ok"`) od nieczytelnej lub niekompletnej odpowiedzi
(`stan == "blad_odpowiedzi"`) oraz oferty niemieszczącej się w oknie kontekstu (`stan == "za_dlugie"`, bez ucinania
tekstu, D-2026-12-11-05).

Kontrola dosłowności porównuje znormalizowane wymogi (`html.unescape`, białe znaki do jednej spacji, `casefold`)
z opisem ogłoszenia: wymóg spoza opisu oraz duplikat między listami zostają na listach i trafiają do pola `kontrola`,
nic nie znika po cichu. `jako_lista` zwraca kontrakt `[{"typ": "kluczowy" | "mile_widziany", "tekst": ...}]`
wyłącznie dla stanu `"ok"`, a dla pozostałych stanów rzuca `ValueError`.
"""

from __future__ import annotations

import hashlib
import html
import json
from functools import lru_cache
from pathlib import Path

from odsiew.model_pol import odczyt

WERSJA_ZAPYTANIA = "wymogi-v3"
STAN_OK = "ok"
STAN_BLAD_ODPOWIEDZI = "blad_odpowiedzi"
STAN_ZA_DLUGIE = "za_dlugie"
TYP_KLUCZOWY = "kluczowy"
TYP_MILE_WIDZIANY = "mile_widziany"
POLE_KLUCZOWE = "required_qualifications"
POLE_MILE_WIDZIANE = "nice_to_have_qualifications"


@lru_cache(maxsize=1)
def _pola_szablonu() -> tuple[str, ...]:
    """Kolejność 17 pól z szablonu wymogów (`odsiew/model_pol/szablon_wymogow.json`)."""
    sciezka = Path(__file__).with_name("model_pol") / "szablon_wymogow.json"
    return tuple(json.loads(sciezka.read_text(encoding="utf-8"))["szablon"])


def normalizuj(tekst) -> str:
    """Normalizacja do kontroli dosłowności: `html.unescape`, białe znaki do jednej spacji, `casefold`."""
    return " ".join(html.unescape(str(tekst or "")).split()).casefold()


def hash_wejscia_tekstu(tekst_dla_modelu) -> str:
    return hashlib.sha256(str(tekst_dla_modelu or "").encode("utf-8")).hexdigest()


def _czas(odpowiedz_serwera, sekundy) -> dict:
    tm = odpowiedz_serwera.get("timings") if isinstance(odpowiedz_serwera, dict) else None
    tm = tm if isinstance(tm, dict) else {}
    if sekundy is None and isinstance(odpowiedz_serwera, dict):
        sekundy = odpowiedz_serwera.get("sekundy")
    if sekundy is None and ("prompt_ms" in tm or "predicted_ms" in tm):
        sekundy = round(((tm.get("prompt_ms") or 0) + (tm.get("predicted_ms") or 0)) / 1000, 3)
    return {
        "sekundy": sekundy,
        "wczytane_od_nowa": tm.get("prompt_n"),
        "z_pamieci": tm.get("cache_n"),
        "napisane": tm.get("predicted_n"),
    }


def _pusta_kontrola() -> dict:
    return {"wymogi_poza_tekstem": [], "w_obu_listach": [], "brakujace_pola": []}


def _pewnosc(odpowiedz_serwera: dict) -> list[dict]:
    """Lista pewności pól z `odczyt.pola` w postaci czystego JSON (krotki alternatyw jako listy)."""
    wynik = []
    for wpis in odczyt.pola(odpowiedz_serwera):
        if "alternatywy" in wpis:
            wpis = {**wpis, "alternatywy": [[tok, p] for tok, p in wpis["alternatywy"]]}
        wynik.append(wpis)
    return wynik


def _rekord(model, hash_wejscia, stan, kluczowe, mile_widziane, pola, pewnosc, kontrola, czas, **dodatki) -> dict:
    return {
        "wersja_zapytania": WERSJA_ZAPYTANIA,
        "model": model,
        "hash_wejscia": hash_wejscia,
        "stan": stan,
        "kluczowe": kluczowe,
        "mile_widziane": mile_widziane,
        "pola": pola,
        "pewnosc": pewnosc,
        "kontrola": kontrola,
        "czas": czas,
        **dodatki,
    }


def _blad(model, hash_wejscia, czas, powod: str, surowa: str) -> dict:
    return _rekord(
        model, hash_wejscia, STAN_BLAD_ODPOWIEDZI, [], [], {}, [], _pusta_kontrola(), czas,
        blad=powod, surowa_odpowiedz=surowa,
    )


def _lista_napisow(wartosc) -> bool:
    return isinstance(wartosc, list) and all(isinstance(x, str) for x in wartosc)


def zloz_wynik(odpowiedz_serwera, tekst_dla_modelu, opis, model, stan=None, sekundy=None) -> dict:
    """Składa i sprawdza rekord wyniku wymogów z odpowiedzi serwera llama.cpp.

    Dla ofert niemieszczących się w kontekście serwera bieg przekazuje `stan="za_dlugie"` (tekstu nie ucinamy).
    Odpowiedź nieczytelna albo bez poprawnego klucza `required_qualifications` daje `stan="blad_odpowiedzi"`
    z surowym tekstem odpowiedzi i pustymi, nieużywanymi listami wymogów.
    """
    hash_wejscia = hash_wejscia_tekstu(tekst_dla_modelu)
    czas = _czas(odpowiedz_serwera, sekundy)
    if stan is not None:
        if stan != STAN_ZA_DLUGIE:
            raise ValueError(f"nieobsługiwany stan wejściowy: {stan!r}")
        return _rekord(model, hash_wejscia, STAN_ZA_DLUGIE, [], [], {}, [], _pusta_kontrola(), czas)

    if not isinstance(odpowiedz_serwera, dict) or not isinstance(odpowiedz_serwera.get("content"), str):
        return _blad(model, hash_wejscia, czas, "odpowiedź serwera bez tekstu content", "")

    surowa = odpowiedz_serwera["content"]
    dane = odczyt.json_z(surowa)
    if isinstance(dane, odczyt.NieczytelnyJSON):
        return _blad(model, hash_wejscia, czas, dane.powod, surowa)

    if POLE_KLUCZOWE not in dane:
        return _blad(model, hash_wejscia, czas, f"brak klucza {POLE_KLUCZOWE}", surowa)
    if not _lista_napisow(dane[POLE_KLUCZOWE]):
        return _blad(model, hash_wejscia, czas, f"pole {POLE_KLUCZOWE} nie jest listą napisów", surowa)

    kluczowe = list(dane[POLE_KLUCZOWE])
    if POLE_MILE_WIDZIANE not in dane or dane[POLE_MILE_WIDZIANE] is None:
        mile_widziane = []
    elif _lista_napisow(dane[POLE_MILE_WIDZIANE]):
        mile_widziane = list(dane[POLE_MILE_WIDZIANE])
    else:
        return _blad(model, hash_wejscia, czas, f"pole {POLE_MILE_WIDZIANE} nie jest listą napisów", surowa)

    pola_szablonu = _pola_szablonu()
    pola = {
        k: dane[k]
        for k in pola_szablonu
        if k != POLE_KLUCZOWE and k != POLE_MILE_WIDZIANE and k in dane
    }

    opis_norm = normalizuj(opis)
    poza_tekstem = [
        t for t in (*kluczowe, *mile_widziane)
        if not (nt := normalizuj(t)) or nt not in opis_norm
    ]
    kluczowe_norm = {nt for t in kluczowe if (nt := normalizuj(t))}
    w_obu_listach = [t for t in mile_widziane if normalizuj(t) in kluczowe_norm]
    brakujace_pola = [k for k in pola_szablonu if k not in dane]
    kontrola = {
        "wymogi_poza_tekstem": poza_tekstem,
        "w_obu_listach": w_obu_listach,
        "brakujace_pola": brakujace_pola,
    }
    return _rekord(
        model, hash_wejscia, STAN_OK, kluczowe, mile_widziane, pola, _pewnosc(odpowiedz_serwera), kontrola, czas
    )


def czy_gotowe(wynik) -> bool:
    """Prawda wyłącznie dla wyniku w stanie `ok`; błąd odpowiedzi i oferta za długa dają False."""
    return isinstance(wynik, dict) and wynik.get("stan") == STAN_OK


def jako_lista(wynik) -> list[dict]:
    """Lista wymogów `[{"typ": "kluczowy" | "mile_widziany", "tekst": ...}]` tylko dla stanu `ok`.

    Dla stanów innych niż `ok` rzuca `ValueError` zamiast zwracać pustą listę, żeby dalsze kroki nie
    potraktowały błędu modelu jak oferty bez wymagań.
    """
    if not czy_gotowe(wynik):
        stan = wynik.get("stan") if isinstance(wynik, dict) else None
        raise ValueError(f"wynik wymogów nie jest gotowy (stan={stan!r})")
    return [
        *({"typ": TYP_KLUCZOWY, "tekst": t} for t in wynik["kluczowe"]),
        *({"typ": TYP_MILE_WIDZIANY, "tekst": t} for t in wynik["mile_widziane"]),
    ]
