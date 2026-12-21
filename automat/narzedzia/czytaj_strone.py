#!/usr/bin/env python3
"""Czyta strony WWW jako tekst: zwykłe pobranie HTTP, a gdy podano adres Crawl4AI, najpierw jego renderowanie z JS.

Wejście: adresy HTTP/HTTPS w argumentach albo plik JSON `{"urls": [...]}` (`--input` wyłącznie z teczki).
Wyjście: JSON `{"pages": [{"url", "title", "markdown", "status": "ok|error", "error"}]}` na stdout albo do `--output`.
Crawl4AI jest opcjonalny i pochodzi wyłącznie z konfiguracji procesu (`CVM_CRAWL4AI_URL`, `CVM_CRAWL4AI_KLUCZ`).
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import logging
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from automat import slad, slad_podproces
from automat.narzedzia.tekst_strony import tekst_ze_strony

UA = "Mozilla/5.0 (compatible; cv-match/1.0)"
LIMIT_DOMENY = 3
TYPY_TEKSTOWE = {"application/json", "application/xhtml+xml", "application/xml", "application/ld+json"}
KONFIGURACJA_CRAWLERA = {"wait_until": "networkidle", "page_timeout": 30000}  # jak w dotychczasowym skrypcie

class NieTekst(Exception):
    """Odpowiedź ma typ treści inny niż tekstowy (obraz, PDF, plik binarny) albo niedozwolony schemat adresu."""


def _sprawdz_adres_http(url: str) -> str:
    """Przepuszcza wyłącznie adresy `http://` i `https://` (blokuje `file://`, `ftp://`, `data:`)."""
    czesci = urllib.parse.urlsplit((url or "").strip())
    if czesci.scheme.lower() not in ("http", "https") or not czesci.netloc:
        raise NieTekst(f"niedozwolony schemat adresu: {czesci.scheme or 'brak'}")
    return url


def pobierz(url: str, timeout: int = 30) -> str:
    """Treść odpowiedzi GET (wyłącznie HTTP/HTTPS) jako tekst; typ nietekstowy lub obcy schemat to NieTekst."""
    _sprawdz_adres_http(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as odp:
        koncowy = getattr(odp, "geturl", lambda: "")()
        if koncowy:
            _sprawdz_adres_http(koncowy)
        typ = (odp.headers.get_content_type() or "text/html").lower()
        if not (typ.startswith("text/") or typ in TYPY_TEKSTOWE or typ.endswith(("+xml", "+json"))):
            raise NieTekst(f"typ treści {typ}")
        kodowanie = odp.headers.get_content_charset() or "utf-8"
        surowe = odp.read()
    try:
        return surowe.decode(kodowanie, "replace")
    except LookupError:
        return surowe.decode("utf-8", "replace")


def przez_crawl4ai(url: str, adres: str, klucz: str, timeout: int = 120, *, zachowaj_naglowki=False, surowy_html=False) -> str:
    """Tekst strony z Crawl4AI. Przy weryfikacji nagłówków czyta renderowany HTML."""
    for u in (url, adres):
        czesci = urllib.parse.urlsplit((u or "").strip())
        if czesci.scheme.lower() not in ("http", "https") or not czesci.netloc:
            raise ValueError(f"niedozwolony schemat adresu: {czesci.scheme or 'brak'}")
    naglowki = {"Content-Type": "application/json", "User-Agent": UA}
    if klucz:
        naglowki["Authorization"] = f"Bearer {klucz}"
    ladunek = {"urls": [url], "crawler_config": KONFIGURACJA_CRAWLERA}
    req = urllib.request.Request(adres, data=json.dumps(ladunek).encode(), headers=naglowki, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as odp:
        dane = json.load(odp)
    wyniki = dane.get("results") or []
    if not wyniki or not wyniki[0].get("success"):
        blad = (wyniki[0].get("error_message") if wyniki else "") or "brak wyniku"
        raise ValueError(f"Crawl4AI success=false: {str(blad)[:120]}")
    if surowy_html:
        return str(wyniki[0].get("html") or "")
    if zachowaj_naglowki:
        kod_html = wyniki[0].get("html") or ""
        return tekst_ze_strony(kod_html, zachowaj_naglowki=True)[1]
    md = wyniki[0].get("markdown") or ""
    return md.get("raw_markdown", "") if isinstance(md, dict) else str(md)


def html_przez_crawl4ai(url: str, adres: str, klucz: str, timeout: int = 120) -> str:
    """Wyrenderowany HTML strony z Crawl4AI (do izolacji treści ogłoszenia bez menu, stopki i innych ofert)."""
    return przez_crawl4ai(url, adres, klucz, timeout, surowy_html=True)


_SYGNATURA_PNG = b"\x89PNG\r\n\x1a\n"


def zrzut_crawl4ai(url: str, adres: str, klucz: str, timeout: int = 120) -> bytes | None:
    """Prawdziwy zrzut ekranu PNG strony z Crawl4AI (`screenshot: True`); None, gdy brak PNG."""
    for u in (url, adres):
        czesci = urllib.parse.urlsplit((u or "").strip())
        if czesci.scheme.lower() not in ("http", "https") or not czesci.netloc:
            raise ValueError(f"niedozwolony schemat adresu: {czesci.scheme or 'brak'}")
    naglowki = {"Content-Type": "application/json", "User-Agent": UA}
    if klucz:
        naglowki["Authorization"] = f"Bearer {klucz}"
    ladunek = {"urls": [url], "crawler_config": {**KONFIGURACJA_CRAWLERA, "screenshot": True}}
    req = urllib.request.Request(adres, data=json.dumps(ladunek).encode(), headers=naglowki, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as odp:
        dane = json.load(odp)
    wyniki = dane.get("results") or []
    if not wyniki or not wyniki[0].get("success"):
        return None
    raw = wyniki[0].get("screenshot")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        bajty = base64.b64decode(raw, validate=False)
    except (ValueError, binascii.Error):
        return None
    return bajty if bajty.startswith(_SYGNATURA_PNG) else None


def zrzut(url: str, crawl_url: str = "", klucz: str = "") -> bytes | None:
    """Prawdziwy zrzut PNG strony przez Crawl4AI; zwraca None, gdy usługa jest wyłączona albo zawiedzie."""
    if not crawl_url:
        return None
    try:
        return zrzut_crawl4ai(url, crawl_url, klucz)
    except (urllib.error.URLError, OSError, ValueError):
        return None


@slad.wezel('Czytnik stron (Crawl4AI albo zwykłe pobranie)')
def czytaj(url: str, crawl_url: str = "", klucz: str = "", *, zachowaj_naglowki=False) -> dict:
    """Jedna strona jako słownik wyniku; Crawl4AI (gdy ustawiony) ma pierwszeństwo, a jego błąd daje zwykłe pobranie z polem `warning`."""
    ostrzezenie = odmowa = None
    if crawl_url:
        try:
            opcje = {"zachowaj_naglowki": True} if zachowaj_naglowki else {}
            md = przez_crawl4ai(url, crawl_url, klucz, **opcje).strip()
            if md:
                slad_podproces.strona({"adres": url, "droga": "Crawl4AI", "długość": len(md), "treść": md})
                return {"url": url, "title": "", "markdown": md, "status": "ok", "error": None}
            odmowa = "pusta strona"
            ostrzezenie = "Crawl4AI zwrócił pustą stronę, użyto zwykłego pobrania"
        except (urllib.error.URLError, OSError, ValueError) as e:
            odmowa = {"kod": getattr(e, "code", None), "błąd": str(e)}
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403):
                logging.getLogger(__name__).warning("Crawl4AI odmówił dostępu (HTTP %s) dla strony %s", e.code, url)
            ostrzezenie = f"Crawl4AI nie zadziałał ({type(e).__name__}: {str(e)[:120]}), użyto zwykłego pobrania"
    try:
        kod_html = pobierz(url)
        tytul, tekst = tekst_ze_strony(kod_html, zachowaj_naglowki=zachowaj_naglowki)
        slad_podproces.strona({"adres": url, "droga": "zwykłe pobranie", "Crawl4AI": odmowa,
                   "długość": len(tekst), "treść": tekst, "HTML": kod_html})
    except NieTekst as e:
        slad_podproces.strona({"adres": url, "droga": "zwykłe pobranie", "Crawl4AI": odmowa,
                               "długość": 0, "treść": "", "błąd": str(e), "kod": getattr(e, "code", None)})
        return {"url": url, "title": "", "markdown": "", "status": "error", "error": f"pominięto: {e}", "warning": ostrzezenie}
    except (urllib.error.URLError, OSError) as e:
        slad_podproces.strona({"adres": url, "droga": "zwykłe pobranie", "Crawl4AI": odmowa,
                               "długość": 0, "treść": "", "błąd": str(e), "kod": getattr(e, "code", None)})
        return {"url": url, "title": "", "markdown": "", "status": "error", "error": f"{type(e).__name__}: {e}"[:200], "warning": ostrzezenie}
    wynik = {"url": url, "title": tytul, "markdown": tekst, "status": "ok", "error": None}
    if ostrzezenie:
        wynik["warning"] = ostrzezenie
    return wynik


def polecenie(repo) -> str:
    """Polecenie dla modelu. Konfigurację Crawl4AI dostaje wyłącznie proces czytnika."""
    from automat.narzedzia_agentow import SKRYPT_CZYTAJ_STRONE, skrypt

    return skrypt(repo, SKRYPT_CZYTAJ_STRONE)


def srodowisko(opisy: dict | None = None, katalog=None, bez_plikow: bool = False) -> dict:
    """Zmienne środowiskowe przekazywane agentowi: zaufana konfiguracja Crawl4AI i granice plików."""
    env: dict[str, str] = {}
    opisy = opisy or {}
    if opisy.get("crawl4ai_url"):
        env["CVM_CRAWL4AI_URL"] = str(opisy["crawl4ai_url"])
        if opisy.get("crawl4ai_klucz"):
            env["CVM_CRAWL4AI_KLUCZ"] = str(opisy["crawl4ai_klucz"])
    if bez_plikow:
        env["CVM_BEZ_PLIKOW"] = "1"
    elif katalog:
        env["CVM_KATALOG_DOZWOLONY"] = str(Path(katalog).expanduser().resolve())
    return env


def _sciezka_w_katalogu(sciezka: str) -> Path:
    """Ścieżka pliku wyłącznie wewnątrz teczki (albo bieżącego katalogu roboczego, nigdy `/` ani `/tmp`)."""
    if os.environ.get("CVM_BEZ_PLIKOW") == "1":
        raise SystemExit("czytaj_strone: odczyt i zapis plików są wyłączone w tym kroku")
    dozw = os.environ.get("CVM_KATALOG_DOZWOLONY", "").strip()
    baza = Path(dozw).expanduser().resolve() if dozw else Path.cwd().resolve()
    if baza in (Path("/"), Path(tempfile.gettempdir()).resolve()):
        raise SystemExit(f"czytaj_strone: operacje na plikach w katalogu ogólnym {baza} są niedozwolone")
    cel = Path(sciezka).expanduser().resolve()
    if cel != baza and baza not in cel.parents:
        raise SystemExit(f"czytaj_strone: ścieżka poza katalogiem roboczym jest niedozwolona: {sciezka}")
    return cel


def adresy(a) -> list:
    """Adresy z argumentów i z pliku `--input`, bez powtórzeń, nie więcej niż LIMIT_DOMENY na domenę."""
    lista = list(a.url)
    if a.input:
        dane = json.loads(_sciezka_w_katalogu(a.input).read_text(encoding="utf-8"))
        lista += dane.get("urls") or [u for l in (dane.get("queries") or {}).values() for u in l]
    wynik, licznik = [], {}
    for u in lista:
        domena = re.sub(r"^https?://([^/]+).*$", r"\1", u)
        if u in wynik or licznik.get(domena, 0) >= a.max_per_domain:
            continue
        licznik[domena] = licznik.get(domena, 0) + 1
        wynik.append(u)
    return wynik


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="*", help="adresy stron (wyłącznie http/https)")
    ap.add_argument("--input", help="plik JSON z {\"urls\": [...]} (tylko w teczce)")
    ap.add_argument("--output", help="plik wyniku JSON (tylko w teczce; domyślnie stdout)")
    ap.add_argument("--max-per-domain", type=int, default=LIMIT_DOMENY)
    ap.add_argument("--crawl4ai-url", default="", help="opcjonalnie: adres POST /crawl (musi zgadzać się z CVM_CRAWL4AI_URL)")
    ap.add_argument("--crawl4ai-klucz", default="", help="opcjonalnie: wskazanie klucza (musi zgadzać się z CVM_CRAWL4AI_KLUCZ)")
    a = ap.parse_args(argv)
    cel_wyjscia = _sciezka_w_katalogu(a.output) if a.output else None

    dozw_crawl_url = os.environ.get("CVM_CRAWL4AI_URL", "").strip()
    dozw_crawl_klucz = os.environ.get("CVM_CRAWL4AI_KLUCZ", "").strip()
    if a.crawl4ai_url and a.crawl4ai_url != dozw_crawl_url:
        raise SystemExit("czytaj_strone: --crawl4ai-url poza konfiguracją procesu jest niedozwolony")
    if a.crawl4ai_klucz and a.crawl4ai_klucz != dozw_crawl_klucz:
        raise SystemExit("czytaj_strone: --crawl4ai-klucz poza konfiguracją procesu jest niedozwolony")
    crawl_url = a.crawl4ai_url or dozw_crawl_url
    crawl_klucz = a.crawl4ai_klucz or dozw_crawl_klucz

    from automat import obca_tresc as obca

    klucz = ""
    if crawl_url and crawl_klucz:
        from automat import sekret

        try:
            klucz = sekret.odczytaj(crawl_klucz)
        except sekret.BladSekretu as e:
            print(f"czytaj_strone: {e}; idę bez tokenu", file=sys.stderr)
    strony = []
    for u in adresy(a):
        s = czytaj(u, crawl_url, klucz)
        for pole in ("markdown", "title", "error", "warning"):
            if s.get(pole):
                s[pole] = obca.opakuj(s[pole], f"strona WWW, pole {pole}, adres {u}")
        strony.append(s)
    wynik = json.dumps({"pages": strony}, ensure_ascii=False, indent=1)
    if cel_wyjscia:
        cel_wyjscia.write_text(wynik, encoding="utf-8")
    else:
        print(wynik)
    return 0 if all(s["status"] == "ok" for s in strony) else 1


if __name__ == "__main__":
    sys.exit(main())
