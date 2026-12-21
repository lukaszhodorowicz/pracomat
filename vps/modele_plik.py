"""Czyta plik modele.toml: jeden model AI dla wszystkich etapów, z opcjonalnym nadpisaniem etapu.

Plik ma sekcję [model] (dostawca, model, wysilek, klucz) i [nadpisania] (etap = model) i [filtry] (filtr = model albo false)
i [model_pol] (adres i limit czasu lokalnego modelu odczytu pól, `odsiew/model_pol/klient.py`). Pole `klucz`
jest tylko sprawdzane i oddawane (keychain:, plik:, env:; dostawca `api` go wymaga); sekret czyta
dopiero `vps/model_api.py`.
Ścieżka: jawna, zmienna CV_MATCH_MODELE albo modele.toml w podanym katalogu.
"""

import os
from pathlib import Path

from model_ustawienia import DOMYSLNA_PULA_OFERT, DOMYSLNY_ADRES_OLLAMA, DOSTAWCY, adres_lokalny, adres_ollama

ZMIENNA = "CV_MATCH_MODELE"
NAZWA_PLIKU = "modele.toml"
ETAPY = ("odsiew_prosty", "odsiew_agent", "ocena_wymogow", "research", "cv", "filtry", "wysylka", "nowy_system", "baza_wyciag", "baza_pytania", "baza_odpowiedz", "agent_oferty", "baza_koszyki", "baza_koszyki_porzadek")
ETAPY_WYCOFANE = ("ocena",)  # wpisy starszych kont w [nadpisania]: pomijane bez błędu
FILTRY_SKROTY = ("fakty", "jezyk", "deklaracje", "jasnosc", "dopasowanie")  # klucze [filtry]
PREFIKSY_KLUCZA = ("keychain:", "plik:", "env:")
DOMYSLNY_ADRES_MODELU_POL = "http://127.0.0.1:8904"
DOMYSLNY_LIMIT_MODELU_POL_S = 2400  # pomiar prototypu (krok_pewnosc.py): najdłuższa oferta z 17 polami i rozgrzewką
USLUGA_MODELU_POL = "modelu odczytu pól (llama.cpp)"
DOMYSLNE = {"dostawca": "claude-cli", "wysilek": "medium", "klucz": "", "klucz_openai": "", "cache_promptow": True}


class BladPlikuModeli(ValueError):
    """Plik modele.toml jest niekompletny albo ma niedozwoloną wartość."""


def znajdz(katalog_obok=None, sciezka=None):
    """Ścieżka modele.toml: jawna, potem CV_MATCH_MODELE, potem plik w katalogu; brak to None."""
    if sciezka:
        return Path(sciezka).expanduser()
    z_env = os.environ.get(ZMIENNA, "").strip()
    if z_env:
        return Path(z_env).expanduser()
    if katalog_obok:
        p = Path(katalog_obok).expanduser() / NAZWA_PLIKU
        if p.is_file():
            return p
    return None


def migruj_dostawce(dostawca):
    """Przy odczycie zastępuje wycofanego dostawcę logowaniem kodem."""
    return "chatgpt" if isinstance(dostawca, str) and dostawca.strip() == "chatgpt-plan" else dostawca


def wczytaj(sciezka):
    """Wczytuje i sprawdza plik; zwraca {dostawca, wysilek, klucz, etapy: {etap: model}}."""
    import tomllib  # noqa: PLC0415 — dopiero tu, by reszta modułu ładowała się na Pythonie < 3.11

    p = Path(sciezka)
    try:
        with open(p, "rb") as f:
            surowe = tomllib.load(f)
    except OSError as e:
        raise BladPlikuModeli(f"{p.name}: nie da się odczytać pliku ({e})") from e
    except tomllib.TOMLDecodeError as e:
        raise BladPlikuModeli(f"{p.name}: plik nieczytelny ({e})") from e
    sekcja = surowe.get("model")
    sekcja = sekcja if isinstance(sekcja, dict) else {}
    model = str(sekcja.get("model", "")).strip()
    if not model:
        raise BladPlikuModeli(f"{p.name}: brak pola [model].model (nazwa modelu dla wszystkich etapów)")
    wynik = {k: str(sekcja.get(k, v)).strip() or v for k, v in DOMYSLNE.items() if k in ("dostawca", "wysilek")}
    wynik["cache_promptow"] = sekcja.get("cache_promptow", DOMYSLNE["cache_promptow"])
    if not isinstance(wynik["cache_promptow"], bool):
        raise BladPlikuModeli(f"{p.name}: [model].cache_promptow musi być true albo false")
    pula = sekcja.get("pula_ofert", DOMYSLNA_PULA_OFERT)
    if type(pula) is not int or not 1 <= pula <= 8:
        raise BladPlikuModeli(f"{p.name}: [model].pula_ofert musi być liczbą całkowitą od 1 do 8")
    wynik["pula_ofert"] = pula
    dostawca = migruj_dostawce(wynik["dostawca"])
    pole_klucza = "klucz_openai" if dostawca == "openai" else "klucz"
    klucz = sekcja.get("klucz", DOMYSLNE["klucz"])
    wynik["klucz_openai"] = str(sekcja.get("klucz_openai", DOMYSLNE["klucz_openai"])).strip()
    wynik["klucz"] = wynik["klucz_openai"] if dostawca == "openai" else str(klucz).strip()
    wynik["dostawca"] = migruj_dostawce(wynik["dostawca"])
    if wynik["dostawca"] not in DOSTAWCY:
        raise BladPlikuModeli(
            f"{p.name}: nieznany dostawca {wynik['dostawca']!r} w [model].dostawca; "
            f"obsługiwani: {', '.join(DOSTAWCY)}"
        )
    if wynik["klucz"] and not wynik["klucz"].startswith(PREFIKSY_KLUCZA):
        raise BladPlikuModeli(
            f"{p.name}: [model].klucz musi zaczynać się od keychain:, plik: albo env: "
            f"(jest {wynik['klucz']!r}); pusty = bez klucza"
        )
    if wynik["dostawca"] in ("api", "openai") and not wynik["klucz"]:
        raise BladPlikuModeli(f"{p.name}: dostawca {dostawca} wymaga pola [model].{pole_klucza}")
    try:
        wynik["ollama_url"] = adres_ollama(str(sekcja.get("ollama_url", DOMYSLNY_ADRES_OLLAMA)))
    except ValueError as e:
        raise BladPlikuModeli(f"{p.name}: {e}") from None
    nadpisania = surowe.get("nadpisania") or {}
    for etap in nadpisania:
        if etap not in (*ETAPY, *ETAPY_WYCOFANE):
            raise BladPlikuModeli(
                f"{p.name}: nieznany etap {etap!r} w [nadpisania]; dozwolone: {', '.join(ETAPY)}"
            )
    filtry = surowe.get("filtry") or {}
    if not isinstance(filtry, dict):
        raise BladPlikuModeli(f"{p.name}: [filtry] musi być sekcją (klucz = nazwa filtra)")
    wynik["filtry_osobno"] = {}
    for nazwa, wartosc in filtry.items():
        if nazwa not in FILTRY_SKROTY:
            raise BladPlikuModeli(
                f"{p.name}: nieznany filtr {nazwa!r} w [filtry]; dozwolone: {', '.join(FILTRY_SKROTY)}"
            )
        if wartosc is False or (isinstance(wartosc, str) and wartosc.strip()):
            wynik["filtry_osobno"][nazwa] = False if wartosc is False else wartosc.strip()
        else:
            raise BladPlikuModeli(
                f"{p.name}: [filtry].{nazwa} to nazwa modelu (tekst) albo false (filtr wyłączony); "
                f"jest {wartosc!r}; filtry: {', '.join(FILTRY_SKROTY)}"
            )
    wynik["model_pol"] = model_pol(surowe.get("model_pol"), p.name)
    wynik["etapy"] = {e: (str(nadpisania.get(e, "")).strip() or model) for e in ETAPY}
    return wynik


def model_pol(sekcja_pol, nazwa=NAZWA_PLIKU):
    """Sekcja [model_pol]: adres lokalnego serwera i limit pojedynczego zapytania w sekundach."""
    if sekcja_pol is None:
        sekcja_pol = {}
    if not isinstance(sekcja_pol, dict):
        raise BladPlikuModeli(f"{nazwa}: [model_pol] musi być sekcją (adres, limit_czasu_s)")
    try:
        adres = adres_lokalny(str(sekcja_pol.get("adres", DOMYSLNY_ADRES_MODELU_POL)), USLUGA_MODELU_POL)
    except ValueError as e:
        raise BladPlikuModeli(f"{nazwa}: [model_pol].adres: {e}") from None
    limit = sekcja_pol.get("limit_czasu_s", DOMYSLNY_LIMIT_MODELU_POL_S)
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or limit <= 0:
        raise BladPlikuModeli(f"{nazwa}: [model_pol].limit_czasu_s musi być liczbą sekund większą od zera, jest {limit!r}")
    return {"adres": adres, "limit_czasu_s": limit}
