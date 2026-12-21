"""Czy ogłoszenie jeszcze wisi: znaczniki wygaśnięcia, sprawdzenie strony po HTTP i wyjątek „ogłoszenie zdjęte”.

Jedno miejsce dla trzech użytkowników: bramka 0.6 potoku CV (przez `bin/sprawdz-zywotnosc.py`), sprawdzenie
przed startem przeglądarki w biegu wysyłki i sprawdzenie widocznego tekstu strony już w przeglądarce.
Kod HTTP 200 nie dowodzi, że oferta żyje (agregatory trzymają wygasłe ogłoszenia pod tym samym adresem),
więc znaczniki szuka się w widocznym tekście, bez <script> i <style> (tam siedzą słowniki i18n z „wygasa za”).
Tylko werdykt MARTWA z cytatem zatrzymuje wysyłkę; BLAD (np. 403 od portalu) i NIEPEWNA nic nie blokują.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from http.client import HTTPException
from pathlib import Path

# Znaczniki wygaśnięcia — szukane WYŁĄCZNIE w widocznej treści strony.
# Świadomie NIE ma tu samego "wygasa": w kodzie stron siedzą słowniki i18n
# ("wygasa za {count} dni"), przez które żywe oferty wychodziły jako martwe.
ZNACZNIKI = [
    "oferta archiwalna",
    "ogłoszenie archiwalne",
    "oferta nieaktywna",
    "oferta wygasła",
    "ogłoszenie wygasło",
    "oferta jest już nieaktualna",
    "ta oferta jest nieaktualna",
    "rekrutacja zakończona",
    "rekrutacja została zakończona",
    "aplikacje nie są już przyjmowane",
    "no longer accepting applications",
    "no longer available",
    "this job has expired",
    "this position has been filled",
    "applications are closed",
]

# Kody HTTP, którymi portal sam mówi, że ogłoszenia już nie ma (cechy odpowiedzi, nie słowa z ogłoszenia).
KODY_BRAKU_STRONY = (404, 410)

# Wzorce przycisku aplikowania (tekst w elemencie klikalnym).
PRZYCISK = re.compile(
    r">\s*(aplikuj[^<]{0,20}|apply\s*now|apply|złóż aplikację|wyślij aplikację)\s*<",
    re.I,
)

# Traffit zapisuje pola kandydata w tekście HTML. Workable pobiera je z publicznego API po kodzie oferty.
BLOKI_NIEWIDOCZNE = re.compile(r"<(script|style|noscript)\b[^>]*>.*?</\1>|<!--.*?-->", re.S | re.I)
FORMULARZ_TRAFFIT = re.compile(
    r"""<form\b[^>]*\sname=["']dynamic_form["'][^>]*>(.*?)</form\s*>""",
    re.S | re.I,
)
POLE_TRAFFIT = re.compile(r"""<input\b[^>]*\sdata-sid=["'](?:firstName|lastName|email)["']""", re.I)
SCIEZKA_WORKABLE = re.compile(r"/(?:[\w-]+/)?j/([a-z0-9]+)(?:/apply)?/?", re.I | re.ASCII)

NAGLOWKI = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}


class OgloszenieZdjete(Exception):
    """Ogłoszenie nie wisi (werdykt MARTWA z cytatem): wysyłka kończy się bez wysłania, serwer odrzuca ofertę."""

    def __init__(self, cytat: str, adres: str = "", zrodlo: str = "http", znaczniki=()):
        super().__init__(powod_zdjetego(cytat))
        self.cytat, self.adres, self.zrodlo = cytat, adres, zrodlo
        self.znaczniki = list(znaczniki)

    def dowod(self) -> dict:
        """Słownik do wynik.json, `zywotnosc.json` i POST-a na serwer (serwer czyta z niego cytat)."""
        return {
            "werdykt": "MARTWA",
            "adres": self.adres,
            "cytat": self.cytat,
            "znaczniki": self.znaczniki,
            "zrodlo": self.zrodlo,
        }


def powod_zdjetego(cytat: str) -> str:
    """Powód widoczny w panelu: zwykłe zdanie z cytatem ze strony."""
    return f"Ogłoszenie zostało zdjęte ({' '.join(str(cytat).split())[:150]}). Nic nie wysłano."


def normalizuj(tekst: str) -> str:
    """Małe litery i pojedyncze spacje, żeby znaczniki trafiały niezależnie od łamania wierszy."""
    return re.sub(r"\s+", " ", tekst).lower()


def widoczny_tekst(html: str) -> str:
    """Zwraca treść strony bez <script>, <style>, <noscript> i bez znaczników."""
    bez_kodu = BLOKI_NIEWIDOCZNE.sub(" ", html)
    return normalizuj(re.sub(r"<[^>]+>", " ", bez_kodu))


def znajdz_znaczniki(tekst: str) -> tuple:
    """(trafione znaczniki, cytat wokół pierwszego); tekst ma być znormalizowany. Brak trafień: ([], "")."""
    trafienia = [z for z in ZNACZNIKI if z in tekst]
    if not trafienia:
        return [], ""
    idx = tekst.find(trafienia[0])
    return trafienia, tekst[max(0, idx - 60) : idx + 90].strip()


def _ma_formularz_traffit(html: str) -> bool:
    """Rozpoznaje formularz kandydata z co najmniej jednym polem danych kontaktowych."""
    formularz = FORMULARZ_TRAFFIT.search(BLOKI_NIEWIDOCZNE.sub(" ", html))
    return bool(formularz and POLE_TRAFFIT.search(formularz[1]))


def _ma_formularz_workable(sciezka: str, timeout: int) -> bool:
    """Potwierdza pola zgłoszenia, które strona Workable wczytuje dynamicznie."""
    dopasowanie = SCIEZKA_WORKABLE.fullmatch(sciezka)
    if not dopasowanie:
        return False
    endpoint = f"https://apply.workable.com/api/v1/jobs/{dopasowanie[1]}/form"
    try:
        req = urllib.request.Request(endpoint, headers=NAGLOWKI)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sekcje = json.load(resp)
    except (HTTPException, OSError, ValueError):
        return False
    if not isinstance(sekcje, list):
        return False
    for sekcja in sekcje:
        pola = sekcja.get("fields") if isinstance(sekcja, dict) else None
        if isinstance(pola, list) and any(
            isinstance(pole, dict) and pole.get("id") == "email" and pole.get("type") == "email"
            for pole in pola
        ):
            return True
    return False


def _ma_formularz(url: str, html: str, timeout: int) -> bool:
    adres = urllib.parse.urlsplit(url)
    host = adres.hostname or ""
    if host.endswith(".traffit.com") and adres.path.startswith("/public/form/"):
        return _ma_formularz_traffit(html)
    if host == "apply.workable.com":
        return _ma_formularz_workable(adres.path, timeout)
    return False


def sprawdz(url: str, timeout: int = 25) -> dict:
    """Werdykt ZYWA / MARTWA / NIEPEWNA / BLAD dla adresu ogłoszenia (pobranie strony po HTTP)."""
    wynik = {"url": url}
    try:
        req = urllib.request.Request(url, headers=NAGLOWKI)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            wynik["http"] = resp.status
            html = resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        wynik["http"] = exc.code
        if exc.code in KODY_BRAKU_STRONY:  # strona ogłoszenia zniknęła: to dowód wygaśnięcia, nie błąd sieci
            wynik["znaczniki"] = [f"http {exc.code}"]
            wynik["werdykt"] = "MARTWA"
            wynik["cytat"] = f"strona ogłoszenia zwraca błąd {exc.code} (nie ma takiej strony)"
            return wynik
        wynik["werdykt"] = "BLAD"
        wynik["szczegol"] = str(exc)[:120]
        return wynik
    except (HTTPException, OSError, ValueError) as exc:
        wynik["werdykt"] = "BLAD"
        wynik["szczegol"] = str(exc)[:120]
        return wynik

    trafienia, cytat = znajdz_znaczniki(widoczny_tekst(html))
    ma_przycisk = bool(PRZYCISK.search(html))

    wynik["znaczniki"] = trafienia
    wynik["przycisk"] = ma_przycisk
    if trafienia:
        wynik["werdykt"] = "MARTWA"
        wynik["cytat"] = cytat
    elif ma_przycisk or _ma_formularz(url, html, timeout):
        wynik["werdykt"] = "ZYWA"
    else:
        wynik["werdykt"] = "NIEPEWNA"
        wynik["szczegol"] = (
            "brak znacznika wygaśnięcia, ale nie znaleziono przycisku ani formularza — sprawdź przy wysyłce"
        )
    return wynik


def zdjete_przed_przegladarka(teczka, zywotnosc) -> OgloszenieZdjete | None:
    """Sprawdza `kanal_url` z do-wysylki.json funkcją `zywotnosc(url)`; tylko MARTWA zwraca wyjątek (nierzucony).

    BLAD, NIEPEWNA, ZYWA, brak adresu http(s) i każdy błąd samej funkcji to None: z komputera domowego portal potrafi
    odpowiedzieć 403 na zwykłe zapytanie HTTP, więc samo HTTP nie może zatrzymać wysyłki.
    """
    try:
        d = json.loads((Path(teczka) / "do-wysylki.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    url = str(d.get("kanal_url") or "")
    if not url.lower().startswith(("http://", "https://")):
        return None
    try:
        w = zywotnosc(url)
    except Exception:  # noqa: BLE001 — sprawdzenie pomocnicze nigdy nie zatrzymuje wysyłki z własnego błędu
        return None
    if not isinstance(w, dict) or w.get("werdykt") != "MARTWA":
        return None
    znaczniki = w.get("znaczniki") or []
    cytat = w.get("cytat") or ", ".join(znaczniki)
    return OgloszenieZdjete(cytat, url, "http", znaczniki) if cytat else None


def zdjete_w_tekscie(tekst: str, adres: str) -> OgloszenieZdjete | None:
    """Te same znaczniki w widocznym tekście strony otwartej w przeglądarce; brak trafienia to None."""
    trafienia, cytat = znajdz_znaczniki(normalizuj(tekst or ""))
    return (
        OgloszenieZdjete(cytat, adres, "przegladarka", trafienia) if trafienia else None
    )


def wygaslo_w_teczce(kat: Path | None) -> str:
    """Czyta zapisane potwierdzenie wygaśnięcia z potoku lub z późniejszej próby wysyłki."""
    if kat is None:
        return ""
    for sciezka in ("zywotnosc.json", "_surowe/zywotnosc.json"):
        try:
            d = json.loads((kat / sciezka).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("werdykt") == "MARTWA":
            return " ".join(str(d.get("cytat") or ", ".join(d.get("znaczniki") or []) or "Ogłoszenie wygasło").split())
    return ""
