"""Klient lokalnego serwera llama.cpp z modelem odczytu pól (NuExtract3): zapytanie do `/completion` i rozgrzewka przedrostka.

Adres i limit czasu czyta przy każdym wywołaniu z sekcji `[model_pol]` pliku modele.toml (panel: zakładka „Agent AI”),
więc zmiana w panelu działa od następnego zapytania. Model jest obowiązkowy (D-2026-12-13-05): nie ma klucza, który go
wyłącza, ani drogi zastępczej przez inny model. Błąd sieci, kod HTTP różny od 200, przekroczenie czasu i nieczytelna
odpowiedź to `BladModelu`, nigdy pusty wynik.

Parametry generowania to pomiar prototypu (krok_pewnosc.py), nie decyzja o ofercie:
- `TEMPERATURA` 0.2: wartość z karty modelu dla trybu bez myślenia;
- `N_PREDICT` 4096: najdłuższa odpowiedź 17 pól z listami wymogów mieści się z zapasem;
- `N_PROBS` 5: tyle alternatyw na token serwer zwraca do liczenia pewności pól (`odczyt.pewnosc`).
Ziarna nie ma, jak w prototypie. `cache_prompt` pozwala serwerowi użyć zapamiętanego przedrostka po rozgrzewce.
Każde wywołanie to węzeł śladu z pełnym tekstem zapytania i odpowiedzią (D-2026-12-11-05: bez ucinania).
"""

import json
import time
from pathlib import PurePath
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from automat import slad
from odsiew.ustawienia import brama_modelu

import model_ustawienia  # noqa: E402 — katalog vps na ścieżce kładzie odsiew.ustawienia
import modele_plik  # noqa: E402

BladModelu = brama_modelu.BladModelu


class NieczytelnaOdpowiedz(BladModelu):
    """Serwer odpowiedział, ale jego odpowiedź nie spełnia kontraktu JSON."""

TEMPERATURA = 0.2
N_PREDICT = 4096
N_PROBS = 5


def ustawienia(sciezka=None):
    """Sekcja [model_pol] z modele.toml (jawna ścieżka, plik ostatniej konfiguracji bramy, CV_MATCH_MODELE); brak pliku = domyślne."""
    plik = sciezka or model_ustawienia.PLIK_MODELI or modele_plik.znajdz()
    if not plik:
        return modele_plik.model_pol(None)
    try:
        return modele_plik.wczytaj(plik)["model_pol"]
    except modele_plik.BladPlikuModeli as e:
        raise BladModelu(f"model odczytu pól: {e}") from None


def _http(model_pol, punkt, cialo=None):
    adres = model_pol["adres"] + punkt
    dane = json.dumps(cialo).encode() if cialo is not None else None
    zadanie = Request(adres, data=dane, headers={"Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({})).open(zadanie, timeout=model_pol["limit_czasu_s"]) as odp:
            if odp.status != 200:
                raise BladModelu(f"model odczytu pól ({adres}): odpowiedź HTTP {odp.status}")
            dane = json.load(odp)
    except HTTPError as e:
        raise BladModelu(f"model odczytu pól ({adres}): odpowiedź HTTP {e.code}") from None
    except OSError as e:  # URLError, odmowa połączenia, przekroczenie czasu przy łączeniu i czytaniu
        przyczyna = e.reason if isinstance(e, URLError) else e
        powod = (f"przekroczony limit czasu {model_pol['limit_czasu_s']} s" if isinstance(przyczyna, TimeoutError)
                 else f"brak połączenia ({przyczyna})")
        raise BladModelu(f"model odczytu pól ({adres}): {powod}") from None
    except ValueError:
        raise NieczytelnaOdpowiedz(f"model odczytu pól ({adres}): nieczytelna odpowiedź serwera") from None
    return dane


def parametry_serwera(model_pol):
    """Nazwa modelu i okno kontekstu slotu z llama.cpp /props."""
    dane = _http(model_pol, "/props")
    try:
        n_ctx = dane["default_generation_settings"]["n_ctx"]
        if type(n_ctx) is int and n_ctx > N_PREDICT:
            return nazwa_modelu(dane.get("model_alias"), "llama.cpp"), n_ctx
    except (KeyError, TypeError):
        pass
    raise BladModelu("model odczytu pól: nieprawidłowe okno kontekstu w /props")


def licz_tokeny(tekst, model_pol):
    """Liczba tokenów pełnego zapytania z uwzględnieniem tokenów specjalnych."""
    dane = _http(model_pol, "/tokenize", {"content": tekst, "add_special": True, "parse_special": True})
    if not isinstance(dane, dict) or not isinstance(dane.get("tokens"), list):
        raise BladModelu("model odczytu pól: brak listy tokenów w /tokenize")
    return len(dane["tokens"])


def nazwa_modelu(alias, domyslna):
    """Alias modelu bez ścieżki zwracanej przez serwer bez --alias."""
    return PurePath(alias).name if isinstance(alias, str) and alias else domyslna


def generuj(tekst, model_pol, *, rozgrzewka=False):
    """Transport /completion bez osobnego węzła śladu, do użycia w obrębie obserwacji oferty."""
    cialo = {"prompt": tekst, "temperature": TEMPERATURA,
             "n_predict": 1 if rozgrzewka else N_PREDICT, "cache_prompt": True}
    if not rozgrzewka:
        cialo["n_probs"] = N_PROBS
    start = time.monotonic()
    dane = _http(model_pol, "/completion", cialo)
    if not isinstance(dane, dict) or not isinstance(dane.get("content"), str):
        raise NieczytelnaOdpowiedz("model odczytu pól: odpowiedź bez pola content")
    slad.model(nazwa_modelu(dane.get("model"), "model odczytu pól (llama.cpp)"),
               {"input_tokens": dane.get("tokens_evaluated"), "output_tokens": dane.get("tokens_predicted")})
    return {**dane, "sekundy": round(time.monotonic() - start, 3)}


def _zapisz_slad(odp):
    slad.dane({"odpowiedz": odp["content"], "sekundy": odp["sekundy"], "timings": odp.get("timings")})
    return odp


@slad.wezel("Odsiew: model lokalny: odczyt pól", typ="generation")
def zapytaj(tekst, sciezka=None):
    """Wysyła pełny tekst zapytania (`zapytanie.zapytanie`); zwraca odpowiedź serwera z `content` i `completion_probabilities`."""
    odp = _zapisz_slad(generuj(tekst, ustawienia(sciezka)))
    if not odp["content"].strip():
        raise BladModelu("model odczytu pól: pusta odpowiedź")
    return odp


@slad.wezel("Odsiew: model lokalny: odczyt pól", typ="generation")
def rozgrzej(przedrostek, sciezka=None):
    """Wysyła sam wspólny przedrostek (`zapytanie.przedrostek`) z `n_predict` 1, żeby serwer zapamiętał go przed ofertami biegu."""
    return _zapisz_slad(generuj(przedrostek, ustawienia(sciezka), rozgrzewka=True))
