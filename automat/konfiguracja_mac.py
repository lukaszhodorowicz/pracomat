"""Ustawienia agenta wysyłki na Macu (faza 3): plik wysylka-mac.toml, systemy.toml, kandydat.toml i token API.

Ścieżka do wysylka-mac.toml: argument `--config` albo zmienna CV_MATCH_MAC_CONFIG. Token API bierze
się z pliku (`api_token_plik`) albo z Keychain (`api_token_keychain`, polecenie `security`). Wynik to
`Konfiguracja` (ten sam kształt co na serwerze: `kon["sciezki.repo"]`, `kon["modele"]`), więc bramka
modelu `automat/brama.py` działa bez zmian.
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

from automat import sekret
from automat.konfiguracja import BladKonfiguracji, Konfiguracja, modele_z_pliku, wczytaj_systemy
from automat.przegladarka import RODZAJE

ZMIENNA = "CV_MATCH_MAC_CONFIG"
DOMYSLNE = {
    "kto": "mac",
    "limity": {"agent_s": 900, "czekaj_na_potwierdzenie_s": 1800},
    "modele": {
        "dostawca": "claude-cli",
        "wysilek": "medium",
        "wysylka": "claude-sonnet-5-5",
        "nowy_system": "claude-opus-5-5",
    },
    "przegladarka": {  # rodzaj safari (macOS) albo chrome (Linux, Mac, Windows); reszta tylko dla chrome
        "rodzaj": "safari",
        "program": "",
        "profil": "",
        "ekran": "",
        "proxy": "",
        "proxy_adres_oczekiwany": [],
        "adres_sprawdzenia_adresu": "https://ifconfig.me/ip",
        "min_wolna_pamiec_mb": 0,
        "limit_startu_s": 30,
        "bez_piaskownicy": False,
        "odczekanie_po_odmowie_min": 120,  # po odmowie portalu bieg nie bierze zadań tego systemu przez tyle minut
    },
    # true: przy komplecie CV na koncie pracuj.pl podmiana usuwa najstarsze (kopia w teczce); false: zatrzymanie z nazwami
    "pracuj": {"usuwaj_najstarsze_cv": False},
    # skan skrzynki na Macu (przycisk „Sprawdź” na /wyslane)
    "sprawdzanie_poczty": {"polecenie_migawki": "", "migawka": "", "limit_s": 120},
}
WYMAGANE = (
    "serwer",
    "sciezki.wyniki",
    "sciezki.kandydat",
    "sciezki.systemy",
    "sciezki.stan",
)


def sprawdz_przegladarke(p: dict) -> None:
    """Rodzaj z listy; dla chrome wymagane program i profil; typy pól, które sterownik czyta bez sprawdzania."""
    if p["rodzaj"] not in RODZAJE:
        raise BladKonfiguracji(f"przegladarka.rodzaj musi być jednym z: {', '.join(RODZAJE)}")
    if p["rodzaj"] == "chrome":
        for pole in ("program", "profil"):
            if not str(p[pole]).strip():
                raise BladKonfiguracji(f"przegladarka.{pole} jest wymagane przy rodzaj = \"chrome\"")
    if not isinstance(p["proxy_adres_oczekiwany"], list):
        raise BladKonfiguracji("przegladarka.proxy_adres_oczekiwany musi być listą tekstów")
    if not isinstance(p["bez_piaskownicy"], bool):
        raise BladKonfiguracji("przegladarka.bez_piaskownicy musi być true albo false (bez cudzysłowu)")
    for pole in ("min_wolna_pamiec_mb", "limit_startu_s", "odczekanie_po_odmowie_min"):
        if not isinstance(p[pole], int) or isinstance(p[pole], bool) or p[pole] < 0:
            raise BladKonfiguracji(f"przegladarka.{pole} musi być liczbą całkowitą, nieujemną")


def zgodnosc_limitow(dane: dict) -> dict:
    """Przenosi dawny klucz wysyłki do bieżącego kształtu konfiguracji."""
    limity = dane.get("limity")
    dawny = "czekaj_na_lu" + "kasza_s"
    if isinstance(limity, dict) and dawny in limity:
        limity.setdefault("czekaj_na_potwierdzenie_s", limity.pop(dawny))
    return dane


def wczytaj(argument: str | None = None) -> Konfiguracja:
    """Wczytuje i sprawdza wysylka-mac.toml; brak pola albo pliku to BladKonfiguracji."""
    s = argument or os.environ.get(ZMIENNA)
    if not s or not Path(s).expanduser().is_file():
        raise BladKonfiguracji(
            f"brak pliku wysylka-mac.toml: podaj --config albo zmienną {ZMIENNA}"
        )
    with open(Path(s).expanduser(), "rb") as f:
        surowe = tomllib.load(f)
    zgodnosc_limitow(surowe)
    dane = {**DOMYSLNE, **surowe}
    for klucz in ("limity", "modele", "przegladarka", "pracuj", "sprawdzanie_poczty"):
        dane[klucz] = {**DOMYSLNE[klucz], **dict(surowe.get(klucz) or {})}
    dane["sciezki"] = {
        "repo": str(Path(__file__).resolve().parents[1]),
        **dict(surowe.get("sciezki") or {}),
    }
    z_pliku = modele_z_pliku(Path(s).expanduser().parent, ("wysylka", "nowy_system"))
    if z_pliku:
        dane["modele"] = z_pliku
    kon = Konfiguracja(dane, {}, Path(s).expanduser().parent)
    for nazwa in WYMAGANE:
        try:
            kon[nazwa]
        except KeyError:
            raise BladKonfiguracji(f"brak pola w wysylka-mac.toml: {nazwa}") from None
    if not str(dane["serwer"]).startswith(("http://", "https://")):
        raise BladKonfiguracji(
            "pole serwer: adres strony z tokenem, np. http://<adres VPN>:8898/<token>"
        )
    sprawdz_przegladarke(dane["przegladarka"])
    if not isinstance(dane["pracuj"]["usuwaj_najstarsze_cv"], bool):
        raise BladKonfiguracji("pracuj.usuwaj_najstarsze_cv musi być true albo false (bez cudzysłowu)")
    p = dane.get("poczta") or {}
    if "wlaczona" in p and not isinstance(p["wlaczona"], bool):
        raise BladKonfiguracji("poczta.wlaczona musi być true albo false (bez cudzysłowu)")
    sp = dane["sprawdzanie_poczty"]
    pol = sp.get("polecenie_migawki")
    if not isinstance(pol, str) and not (isinstance(pol, list) and all(isinstance(x, str) for x in pol)):
        raise BladKonfiguracji("sprawdzanie_poczty.polecenie_migawki musi być tekstem albo listą tekstów")
    if not isinstance(sp.get("migawka"), str):
        raise BladKonfiguracji("sprawdzanie_poczty.migawka musi być ścieżką tekstową")
    if not isinstance(sp.get("limit_s"), int) or isinstance(sp.get("limit_s"), bool) or sp["limit_s"] < 1:
        raise BladKonfiguracji("sprawdzanie_poczty.limit_s musi być dodatnią liczbą całkowitą")
    kon.systemy = wczytaj_systemy(Path(kon["sciezki.systemy"]).expanduser())
    return kon


def kandydat(kon: Konfiguracja) -> dict:
    """Dane kandydata z kandydat.toml (wartości wolno wpisywać do formularzy)."""
    p = Path(kon["sciezki.kandydat"]).expanduser()
    if not p.is_file():
        raise BladKonfiguracji(f"brak kandydat.toml: {p}")
    with open(p, "rb") as f:
        return tomllib.load(f)


def api_token(kon: Konfiguracja, uruchom=subprocess.run) -> str:
    """Token API z pliku albo Keychain; brak to BladKonfiguracji."""
    plik = kon.dane.get("api_token_plik", "")
    if kon.dane.get("api_token"):  # wskazanie keychain:/plik:/env: (wzory: domyślnie plik:)
        try:
            token = sekret.odczytaj(kon.dane["api_token"])
        except sekret.BladSekretu as e:
            raise BladKonfiguracji(f"token API wysyłki: {e}") from None
    elif plik and Path(plik).expanduser().is_file():
        token = Path(plik).expanduser().read_text(encoding="utf-8").strip()
    elif kon.dane.get("api_token_keychain"):
        w = uruchom(
            [
                "security",
                "find-generic-password",
                "-s",
                kon.dane["api_token_keychain"],
                "-w",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        token = (w.stdout or "").strip() if w.returncode == 0 else ""
    else:
        token = ""
    if len(token) < 24:
        raise BladKonfiguracji(
            "brak tokenu API wysyłki (api_token: keychain:/plik:/env:, api_token_plik albo api_token_keychain)"
        )
    return token
