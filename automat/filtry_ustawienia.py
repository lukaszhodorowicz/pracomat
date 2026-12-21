"""Ustawienia pięciu filtrów CV: model i włącznik każdego filtra z `[filtry]` w modele.toml oraz tabela kosztu per filtr."""

from __future__ import annotations

from automat import konfiguracja  # noqa: F401 — dokłada vps/ do sys.path
from modele_plik import FILTRY_SKROTY

SKROT = dict(zip(
    ("cv-filtr-faktow", "cv-filtr-jezyka", "cv-filtr-deklaracji", "cv-filtr-jasnosci", "cv-krytyk-dopasowania"),
    FILTRY_SKROTY,
))
FAKTY = "cv-filtr-faktow"
OSTRZEZENIE_FAKTOW = "CV bez kontroli faktów"
POLA = ("we", "we_cache_odczyt", "we_cache_zapis", "wy", "usd")


def ustawienie(k, nazwa: str):
    """Wpis filtra z `[filtry]`: nazwa modelu, False (wyłączony) albo None (brak wpisu)."""
    return (k.kon["modele"].get("filtry_osobno") or {}).get(SKROT[nazwa])


def wlaczony(k, nazwa: str) -> bool:
    return ustawienie(k, nazwa) is not False


def model_filtra(k, nazwa: str) -> str:
    """Model filtra: wpis z `[filtry]`, a bez niego model etapu `filtry` (jak przed zmianą)."""
    return ustawienie(k, nazwa) or k.kon["modele"]["filtry"]


def zapisz_koszt(k, nazwa: str, runda: int, model: str, uzycie: dict) -> None:
    """Dopisuje uruchomienie filtra do listy kosztu (`k.dane['koszt_filtrow']`)."""
    k.dane.setdefault("koszt_filtrow", []).append(
        {"filtr": nazwa, "runda": runda, "model": model, **{p: (uzycie or {}).get(p, 0) for p in POLA}}
    )


def tabela_kosztu(wiersze: list) -> list:
    """Linie markdown: wiersz na uruchomienie filtra i suma (równa zużyciu wiersza „weryfikacja” w kroki)."""
    if not wiersze:
        return ["Żaden filtr nie biegł."]
    linie = [
        "| Filtr | Runda | Model | USD | Wejście | Z pamięci | Zapis pamięci | Wyjście |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for w in wiersze:
        linie.append(
            f"| `{w['filtr']}` | {w['runda']} | {w['model']} | {w['usd']:.4f} | {w['we']} | "
            f"{w['we_cache_odczyt']} | {w['we_cache_zapis']} | {w['wy']} |"
        )
    s = {p: sum(w[p] for w in wiersze) for p in POLA}
    linie.append(
        f"| **Suma** | | | {s['usd']:.4f} | {s['we']} | {s['we_cache_odczyt']} | {s['we_cache_zapis']} | {s['wy']} |"
    )
    return linie
