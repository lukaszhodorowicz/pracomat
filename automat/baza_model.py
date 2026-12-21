"""Wspólne wywołanie modelu dla rozmowy uzupełniającej bazy: brama, JSON z odpowiedzi, zapis zużycia do `stan.db`.

Każde wywołanie (paczka pytań 5, odpowiedź → fakt) idzie przez `automat.brama` z etapem z modele.toml
i zostawia wiersz w tabeli `kroki` (bieg „baza”), także przy błędzie. Tu leżą też bramki tekstu, które
sprawdzają fakt zaproponowany przez model kodem: liczby tylko te, które padły, i żadnego słowa mocniejszego
niż w odpowiedzi użytkownika.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from string import Template

from automat import baza_wyciag as bw
from automat import konfiguracja
from automat import stan as st
from automat.brama import BladOdpowiedzi, Brama, wyciag_json
from model_prompt import polacz, prefiks

BIEG = "baza"
LIMIT_S = 300
PROMPTY = Path(__file__).resolve().parent / "prompty"
# Rdzenie słów podnoszących rangę: lista wyciągu plus słowa, którymi model „wygładza” luźne „pomagałam / robiłam”.
RANGA = (
    *bw.RANGA,
    "prowadz",
    "odpowiada",
    "koordyn",
    "samodziel",
    "nadzorow",
    "wdrozyl",
    "wdrozyla",
)


def _obiekt_bez_powtorzen(pary: list[tuple]) -> dict:
    obiekt = dict(pary)
    if len(obiekt) != len(pary):
        raise BladOdpowiedzi("odpowiedź JSON zawiera powtórzony klucz")
    return obiekt


def _odrzuc_stala(stala: str) -> None:
    raise BladOdpowiedzi(f"odpowiedź zawiera wartość spoza JSON: {stala}")


def odczytaj_scisly_json(tekst: str):
    """Czyta jeden dokument JSON i odrzuca zduplikowane klucze oraz stałe spoza JSON."""
    try:
        return json.loads(tekst, object_pairs_hook=_obiekt_bez_powtorzen, parse_constant=_odrzuc_stala)
    except (ValueError, RecursionError) as exc:
        raise BladOdpowiedzi(f"nieczytelny JSON w odpowiedzi: {exc}") from exc


def system_prompt(prompt: str, system_staly=(), *, pola_promptu=None) -> str:
    """System przekazywany do bramy, wspólny dla wywołania i podglądu."""
    instrukcja = (PROMPTY / prompt).read_text(encoding="utf-8")
    if pola_promptu is not None:
        instrukcja = Template(instrukcja).substitute(pola_promptu)
    return instrukcja if system_staly else polacz(prefiks(), instrukcja)


def wywolaj(
    brama, etap: str, prompt: str, tresc: str, model: str, stan=None, wysilek: str = "",
    *, system_staly=(), sprawdz=None, odczytaj_json=wyciag_json, pola_promptu=None,
) -> tuple[dict, dict]:
    """(JSON z odpowiedzi modelu, zużycie); `prompt` to nazwa pliku w `automat/prompty/`. Błędy idą dalej po zapisie kroku."""
    poczatek, start = st.teraz(), time.time()
    wpis = {
        "bieg": BIEG,
        "krok": etap,
        "poczatek": poczatek,
        "model": model,
        "wysilek": wysilek,
    }

    def zapisz(wynik: str, powod: str, uzycie: dict) -> None:
        if stan is not None:
            stan.zapisz_krok(
                0,
                0,
                {
                    **wpis,
                    "czas_s": time.time() - start,
                    "wynik": wynik,
                    "powod": powod[:200],
                    "uzycie": uzycie,
                },
            )

    uzycie: dict = {}
    system = system_prompt(prompt, system_staly, pola_promptu=pola_promptu)
    try:
        tekst, uzycie = brama.zapytaj(
            etap,
            system,
            tresc,
            model,
            LIMIT_S,
            prob=2,
            **({"system_staly": system_staly} if system_staly else {}),
        )
        dane = odczytaj_json(tekst)
        if not isinstance(dane, dict):
            raise BladOdpowiedzi("odpowiedź modelu nie jest obiektem JSON")
        if sprawdz is not None:
            sprawdz(dane)
    except brama.BladModelu as e:
        zapisz("blad", str(e), getattr(e, "uzycie", {}))
        raise
    except BladOdpowiedzi as e:
        zapisz("blad", str(e), uzycie)
        raise
    zapisz("ok", "", uzycie)
    return dane, uzycie


def liczby(tekst: str) -> set[str]:
    """Liczby z tekstu po normalizacji (przecinek dziesiętny = kropka)."""
    return {x.replace(",", ".") for x in bw.RX_LICZBA.findall(bw.normalizuj(tekst))}


def blad_tresci(tresc: str, odpowiedz: str) -> str:
    """Pusty napis = treść wolno pokazać; inaczej powód: liczba spoza odpowiedzi albo słowo podnoszące rangę."""
    if not liczby(tresc) <= liczby(odpowiedz):
        return "liczba"
    t, o = bw.normalizuj(tresc), bw.normalizuj(odpowiedz)
    if any(r in t and r not in o for r in RANGA):
        return "ranga"
    return ""


def brama_z_pliku(
    sciezka_modeli: str | None, etap: str, *, kon=None, stan_db: str | None = None
) -> tuple:
    """(Brama, model etapu, wysiłek) z modele.toml (jawna ścieżka albo CV_MATCH_MODELE)."""
    mp = konfiguracja.modele_plik
    plik = mp.znajdz(sciezka=sciezka_modeli)
    if plik is None:
        raise SystemExit(
            "brak modele.toml: podaj --modele albo zmienną CV_MATCH_MODELE"
        )
    d = mp.wczytaj(plik)
    modele = {k: d[k] for k in ("dostawca", "wysilek", "klucz", "cache_promptow")}
    if d["dostawca"] == "ollama":
        modele["ollama_url"] = d["ollama_url"]
    dod: dict = {}
    if kon is not None:
        try:
            kon_stan = str(kon["sciezki.stan_db"] or "").strip()
        except (KeyError, TypeError):
            kon_stan = ""
        if kon_stan:
            dod["stan_db"] = kon_stan
    if "stan_db" not in dod and stan_db:
        dod["stan_db"] = str(stan_db)
    kat = getattr(kon, "katalog", None) or plik.parent
    return Brama(bw._Ustawienia(modele=modele, katalog=kat, **dod)), d["etapy"][etap], d["wysilek"]
