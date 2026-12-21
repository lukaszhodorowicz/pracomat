"""Ustawienia bramy modelu odsiewu cv-match: dostawca, modele, wysiłek, limit agentów 3b.

Źródło: sekcja `model` w odsiew.json (brak sekcji = wartości domyślne). Używa tego brama
`vps/model.py` (re-eksportuje nazwy publiczne), a limit agentów czyta `vps/odsiew-nocny.py`.
Pola: dostawca (`claude-cli`, `api` albo `chatgpt`; `api` wymaga pola klucz), prosty (model pytań bez narzędzi), agent (model agenta
z narzędziami), wysilek, klucz (wskazanie klucza API z modele.toml), limit_agentow_3b (ile agentów etapu 3b na cały bieg, obie tabele razem).
"""

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

DOSTAWCY = ("claude-cli", "api", "chatgpt", "openai", "ollama")
DOMYSLNY_ADRES_OLLAMA = "http://127.0.0.1:11434"
DOMYSLNA_PULA_OFERT = 3
DOMYSLNE = {
    "dostawca": "claude-cli",
    "prosty": "claude-sonnet-5-5",
    "agent": "claude-sonnet-5-5",
    "ocena_wymogow": "claude-sonnet-5-5",
    "wysilek": "medium",
    "klucz": "",
    "cache_promptow": True,
    "pula_ofert": DOMYSLNA_PULA_OFERT,
    "ollama_url": DOMYSLNY_ADRES_OLLAMA,
    "limit_agentow_3b": 5,
}
USTAWIENIA = dict(DOMYSLNE)
PLIK_MODELI = None  # ścieżka modele.toml z ostatniego `skonfiguruj_z_plikow`; klient modelu pól czyta ją przy każdym wywołaniu


def adres_lokalny(wartosc, usluga):
    """Adres HTTP serwera na tym komputerze (localhost, 127.0.0.1, ::1) z portem, bez ścieżki; inaczej ValueError."""
    adres = urlsplit(wartosc)
    if (
        adres.scheme != "http" or adres.hostname not in ("localhost", "127.0.0.1", "::1")
        or adres.username or adres.password or adres.path not in ("", "/")
        or adres.query or adres.fragment or not adres.port
    ):
        raise ValueError(f"Podaj adres HTTP lokalnego serwera {usluga} z numerem portu.")
    return wartosc.rstrip("/")


def adres_ollama(wartosc):
    return adres_lokalny(wartosc, "Ollama")


def skonfiguruj(sekcja=None):
    """Ustawia dostawcę, modele, wysiłek i limit z sekcji `model` odsiew.json (None = domyślne)."""
    ust = dict(DOMYSLNE)
    for k, v in (sekcja or {}).items():
        if k == "limit_agentow_3b":
            try:
                ust[k] = int(v)
            except (TypeError, ValueError):
                raise SystemExit(
                    f"BŁĄD KONFIGURACJI: model.limit_agentow_3b musi być liczbą całkowitą, jest {v!r}"
                )
        elif k == "pula_ofert":
            ust[k] = v if type(v) is int and 1 <= v <= 8 else DOMYSLNE[k]
        elif k == "cache_promptow":
            ust[k] = v is not False
        elif k in DOMYSLNE and str(v).strip():
            ust[k] = str(v).strip()
    if ust["dostawca"] not in DOSTAWCY:
        raise SystemExit(
            f"BŁĄD KONFIGURACJI: nieznany dostawca modelu {ust['dostawca']!r} w odsiew.json "
            f"(model.dostawca); obsługiwani: {', '.join(DOSTAWCY)}"
        )
    if ust["dostawca"] in ("api", "openai") and not ust["klucz"]:
        raise SystemExit(
            "BŁĄD KONFIGURACJI: dostawca api wymaga klucza: ustaw [model].klucz w modele.toml "
            '("keychain:<nazwa>", "plik:<ścieżka>" albo "env:<ZMIENNA>")'
        )
    try:
        ust["ollama_url"] = adres_ollama(ust["ollama_url"])
    except ValueError as e:
        raise SystemExit(f"BŁĄD KONFIGURACJI: {e}") from None
    USTAWIENIA.clear()
    USTAWIENIA.update(ust)


def wczytaj_plik(sciezka):
    """Czyta odsiew.json i stosuje jego sekcję `model`; brak pliku = wartości domyślne."""
    try:
        with open(sciezka, encoding="utf-8") as f:
            konf = json.load(f)
    except (OSError, ValueError):
        konf = {}
    skonfiguruj_z_plikow(konf, str(Path(sciezka).parent))


def skonfiguruj_z_plikow(konf_odsiewu, katalog, *, sciezka_automatu=None):
    """Czyta modele z CV_MATCH_MODELE, obok konfiguracji automatu lub obok konfiguracji odsiewu."""
    import modele_plik  # noqa: PLC0415 — modele_plik importuje stąd DOSTAWCY

    global PLIK_MODELI
    konf_odsiewu = konf_odsiewu or {}
    sciezka_automatu = sciezka_automatu or os.environ.get("CV_MATCH_CONFIG", "").strip()
    katalog_modeli = Path(sciezka_automatu).expanduser().parent if sciezka_automatu else katalog
    sciezka = modele_plik.znajdz(katalog_obok=katalog_modeli)
    if sciezka is None and sciezka_automatu:
        sciezka = modele_plik.znajdz(katalog_obok=katalog)
    PLIK_MODELI = sciezka
    if sciezka is None:
        print(
            "OSTRZEŻENIE: brak modele.toml, modele idą ze starych sekcji [modele] "
            "(sekcja model w odsiew.json)",
            file=sys.stderr,
        )
        skonfiguruj(konf_odsiewu.get("model"))
        return
    try:
        plik = modele_plik.wczytaj(sciezka)
    except modele_plik.BladPlikuModeli as e:
        raise SystemExit(f"BŁĄD KONFIGURACJI: {e}")
    sekcja = {
        "dostawca": plik["dostawca"],
        "wysilek": plik["wysilek"],
        "klucz": plik["klucz"],
        "cache_promptow": plik["cache_promptow"],
        "pula_ofert": plik["pula_ofert"],
        "ollama_url": plik["ollama_url"],
        "prosty": plik["etapy"]["odsiew_prosty"],
        "agent": plik["etapy"]["odsiew_agent"],
        "ocena_wymogow": plik["etapy"]["ocena_wymogow"],
    }
    if "limit_agentow_3b" in (konf_odsiewu.get("model") or {}):
        sekcja["limit_agentow_3b"] = konf_odsiewu["model"]["limit_agentow_3b"]
    skonfiguruj(sekcja)
