"""Rejestr systemów rekrutacyjnych (systemy.toml): `System`, wczytanie pliku i dopasowanie systemu do adresu oferty.

Wydzielone z `konfiguracja.py` (limit 300 linii); `konfiguracja` eksportuje te same nazwy, więc
`from automat.konfiguracja import System, wczytaj_systemy, system_dla_adresu` działa dalej.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass
class System:
    """Jeden system rekrutacyjny z systemy.toml."""

    nazwa: str
    domeny: tuple = ()
    zaliczony: bool = False
    wymaga_logowania: bool = False
    # Faza 3 (agent wysyłki): tryb „reczna” = wysyłkę zawsze klikasz Ty (LinkedIn, captcha).
    tryb_wysylki: str = "auto"
    wymaga_czlowieka: bool = False  # formularz poza zasięgiem agenta (np. ramka z innej domeny)
    captcha: bool = False  # formularz z captcha (np. DataDome): program wysyłki jej nie obchodzi, wysyła człowiek
    przycisk_wysylki: tuple = ()  # napisy przycisku wysyłki (agent nie może go kliknąć)
    wzorzec_potwierdzenia: tuple = ()  # fragmenty adresu albo tekstu strony po udanej wysyłce
    kolejnosc_plikow: tuple = ("cv", "list")  # pracuj.pl: ("list", "cv"), bo wgranie CV wysyła
    pliki_w_probie: bool = True  # pracuj.pl: false, w próbie nic nie wgrywamy
    # Strona polecenia logowania (automat.chrome_logowanie) i strona sprawdzenia sesji przed ogłoszeniem.
    adres_logowania: str = ""
    adres_sprawdzenia_sesji: str = ""  # ekran logowania = zatrzymanie; puste = bez sprawdzenia
    # pracuj.pl: formularz podpina CV domyślne z konta; kod ustawia CV z teczki jako domyślne (pracuj_konto),
    # agent go nie wgrywa. `adres_konta_cv` = strona z plikami CV na koncie (wymagana przy `cv_z_konta`).
    cv_z_konta: bool = False
    adres_konta_cv: str = ""


def wczytaj_systemy(sciezka: Path) -> dict:
    """systemy.toml: jedna sekcja na system (domeny, zaliczony, wymaga_logowania)."""
    from automat.konfiguracja import BladKonfiguracji  # tu, bo konfiguracja.py importuje ten moduł

    if not sciezka.is_file():
        raise BladKonfiguracji(f"brak pliku systemów: {sciezka}")
    with open(sciezka, "rb") as f:
        surowe = tomllib.load(f)
    wynik = {}
    for nazwa, s in surowe.items():
        if not isinstance(s, dict) or not s.get("domeny"):
            raise BladKonfiguracji(f"systemy.toml: sekcja [{nazwa}] bez pola domeny")
        kolejnosc = tuple(s.get("kolejnosc_plikow", ("cv", "list")))
        if set(kolejnosc) - {"cv", "list"} or s.get("tryb_wysylki", "auto") not in ("auto", "reczna"):
            raise BladKonfiguracji(f"systemy.toml [{nazwa}]: kolejnosc_plikow albo tryb_wysylki spoza listy")
        if s.get("cv_z_konta") and not str(s.get("adres_konta_cv", "")).strip():
            raise BladKonfiguracji(f"systemy.toml [{nazwa}]: cv_z_konta = true wymaga adres_konta_cv")
        wynik[nazwa] = System(
            nazwa=nazwa,
            domeny=tuple(str(d).lower() for d in s["domeny"]),
            zaliczony=bool(s.get("zaliczony", False)),
            wymaga_logowania=bool(s.get("wymaga_logowania", False)),
            tryb_wysylki=str(s.get("tryb_wysylki", "auto")),
            wymaga_czlowieka=bool(s.get("wymaga_czlowieka", False)),
            captcha=bool(s.get("captcha", False)),
            przycisk_wysylki=tuple(str(x) for x in s.get("przycisk_wysylki", ())),
            wzorzec_potwierdzenia=tuple(
                str(x) for x in s.get("wzorzec_potwierdzenia", ())
            ),
            kolejnosc_plikow=kolejnosc,
            pliki_w_probie=bool(s.get("pliki_w_probie", True)),
            adres_logowania=str(s.get("adres_logowania", "")),
            adres_sprawdzenia_sesji=str(s.get("adres_sprawdzenia_sesji", "")),
            cv_z_konta=bool(s.get("cv_z_konta", False)),
            adres_konta_cv=str(s.get("adres_konta_cv", "")),
        )
    return wynik


def system_dla_adresu(systemy: dict, adres: str):
    """System, którego domena pasuje do adresu (domena albo jej subdomena); `mailto:` to system „mail”; brak to None."""
    if str(adres or "").strip().lower().startswith("mailto:"):
        return systemy.get("mail")
    host = (urlparse(str(adres or "").strip()).hostname or "").lower()
    if not host:
        return None
    for s in systemy.values():
        if any(host == d or host.endswith("." + d) for d in s.domeny):
            return s
    return None
