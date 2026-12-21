"""Pośrednik sieciowy dla adresu strony: czyta `[portale.<nazwa>] posrednik` z czujka.toml i dobiera go po domenie portalu.

Opisy ofert pobiera poza czujką `bin/dociagnij_opisy.py` (odsiew i bramka potoku), więc ta sama konfiguracja i ten sam
otwieracz (`czujka.http.otwieracz_przez_posrednika`) obsługują także tamte pobrania. Plik konfiguracji: argument, zmienna
CV_CZUJKA_CONFIG albo `czujka.toml` obok pliku z CV_MATCH_ODSIEW / CV_MATCH_CONFIG (układ „obok”, jak w cyklu). Brak pliku
albo pusty klucz = połączenie bezpośrednie; plik nieczytelny albo z błędnym adresem = to samo plus jedno ostrzeżenie na stderr.
"""

from __future__ import annotations

import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import tomllib

from czujka.http import otwieracz_przez_posrednika
from czujka.konfiguracja import ZMIENNA, BladKonfiguracji, _sprawdz_posrednika

# Domena portalu → nazwa sekcji `[portale.<nazwa>]`; adres pasuje, gdy jego host to domena albo jej poddomena.
DOMENY = {
    "linkedin.com": "linkedin", "pracuj.pl": "pracuj", "himalayas.app": "himalayas", "jobicy.com": "jobicy",
    "remoteok.com": "remoteok", "nofluffjobs.com": "nofluffjobs", "justjoin.it": "justjoin", "rocketjobs.pl": "rocketjobs",
    "weworkremotely.com": "weworkremotely", "workingnomads.com": "workingnomads", "n8n.io": "n8n_zlecenia",
    "euremotejobs.com": "euremotejobs", "remoterocketship.com": "remoterocketship",
}  # fmt: skip
ZMIENNE_OBOK = ("CV_MATCH_ODSIEW", "CV_MATCH_CONFIG")  # pliki, obok których leży czujka.toml
_otwieracze: dict = {}  # adres pośrednika → funkcja otwierająca
_ostrzezono: set = set()


def _ostrzez(klucz: str, tekst: str) -> None:
    if klucz not in _ostrzezono:
        _ostrzezono.add(klucz)
        print(f"UWAGA (pośrednik): {tekst}", file=sys.stderr)


def plik_konfiguracji(plik: str | os.PathLike | None = None) -> Path | None:
    """Plik czujka.toml: argument, CV_CZUJKA_CONFIG albo plik obok konfiguracji odsiewu / automatu; `None`, gdy go nie ma."""
    kandydaci = [plik, os.environ.get(ZMIENNA)] + [
        Path(os.environ[z]).expanduser().parent / "czujka.toml" for z in ZMIENNE_OBOK if os.environ.get(z)
    ]
    for k in kandydaci:
        if k and Path(k).expanduser().is_file():
            return Path(k).expanduser()
    return None


def posredniki(plik: str | os.PathLike | None = None) -> dict:
    """Nazwa portalu → adres pośrednika (tylko niepuste i poprawne), niezależnie od tego, czy portal jest włączony."""
    p = plik_konfiguracji(plik)
    if p is None:
        return {}
    # Plik czytam przy każdym wywołaniu (kilkaset razy na bieg, kilka linii TOML): pamięć podręczna po czasie modyfikacji
    # oddawała stary wynik po zapisie w tej samej chwili (zegar pliku w CI jest zgrubny).
    wynik = {}
    try:
        portale = tomllib.loads(p.read_text(encoding="utf-8")).get("portale") or {}
        for nazwa, ust in portale.items():
            adres = (ust or {}).get("posrednik", "") if isinstance(ust, dict) else ""
            if adres:
                _sprawdz_posrednika(nazwa, adres)
                wynik[nazwa] = adres.strip()
    except (tomllib.TOMLDecodeError, BladKonfiguracji, OSError) as e:
        _ostrzez(str(p), f"czujka.toml ({p.name}) nie da się odczytać ({type(e).__name__}); strony pobieram bez pośrednika")
        wynik = {}
    return wynik


def portal_dla_adresu(adres: str) -> str:
    """Nazwa portalu czujki, do którego należy adres strony (po domenie), albo pusty napis."""
    host = (urllib.parse.urlsplit(adres or "").hostname or "").lower()
    return next((n for d, n in DOMENY.items() if host == d or host.endswith("." + d)), "")


def posrednik_dla_adresu(adres: str, plik: str | os.PathLike | None = None) -> str:
    """Adres pośrednika portalu, do którego należy `adres` strony; pusty napis = połączenie bezpośrednie."""
    nazwa = portal_dla_adresu(adres)
    return posredniki(plik).get(nazwa, "") if nazwa else ""


def otworz_dla_adresu(adres: str, plik: str | os.PathLike | None = None):
    """Funkcja `otworz(zapytanie, timeout=)` dla strony pod `adres`: przez pośrednika jej portalu albo `urllib.request.urlopen`."""
    posrednik = posrednik_dla_adresu(adres, plik)
    if not posrednik:
        return urllib.request.urlopen
    if posrednik not in _otwieracze:
        _otwieracze[posrednik] = otwieracz_przez_posrednika(posrednik)
    return _otwieracze[posrednik]


def dla_flaresolverra(posrednik: str) -> dict:
    """Pole `proxy` żądania FlareSolverr (`request.get`) dla pośrednika; `{}` bez pośrednika. Schematy socks5h/socks4a → socks5/socks4
    (przeglądarka FlareSolverr sama rozwiązuje nazwy przy SOCKS)."""
    if not posrednik:
        return {}
    c = urllib.parse.urlsplit(posrednik)
    schemat = {"socks5h": "socks5", "socks4a": "socks4"}.get(c.scheme, c.scheme)
    proxy = {"url": f"{schemat}://{c.hostname}:{c.port}"}
    if c.username:
        proxy |= {"username": urllib.parse.unquote(c.username), "password": urllib.parse.unquote(c.password or "")}
    return {"proxy": proxy}
