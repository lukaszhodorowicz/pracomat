"""Pracuj.pl: jedna nazwa systemu, limit nazwy pliku i sposób aplikowania odczytany z danych strony (bez klikania, bez modelu).

Strona ogłoszenia ma w `__NEXT_DATA__` obiekt `applying` (pomiar 16.12.2026 na 14 ofertach w grze):
- `strefa` = formularz Pracuj.pl („Aplikuj szybko”), zgłoszenie przyjmuje Pracuj.pl;
- `ats.formUrl` albo `eRecruiter.formUrl` = formularz pracodawcy. „Aplikuj” prowadzi wtedy na ekran pośredni
  `/aplikowanie/formularz-pracodawcy/<id>`, którego „Kontynuuj aplikowanie” otwiera ten adres w nowej karcie
  (`externalAtsAddress` w danych ekranu pośredniego), zapisuje w Pracuj.pl samo przejście i pokazuje stronę
  podziękowania z `ex=1`. CV nie idzie wtedy przez Pracuj.pl, a `ex=1` nie potwierdza wysłania.
"""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

SYSTEM = "pracuj"  # jedyna nazwa systemu Pracuj.pl: systemy.toml, formularz.json, zadania wysyłki
DOMENA = "pracuj.pl"
MAKS_NAZWY_PLIKU = 50  # formularz Pracuj.pl: „Nazwa pliku jest za długa. Maks. 50 znaków”
EKRAN_POSREDNI = "/aplikowanie/formularz-pracodawcy/"
PRZYCISK_POSREDNI = "Kontynuuj aplikowanie"

_NEXT = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_ATS = (  # fragment adresu -> nazwa systemu rekrutacyjnego
    ("erecruiter", "eRecruiter"), ("traffit", "Traffit"), ("peopleforce", "PeopleForce"),
    ("recruitee", "Recruitee"), ("greenhouse", "Greenhouse"), ("ashbyhq", "Ashby"), ("workable", "Workable"),
    ("lever.co", "Lever"), ("smartrecruiters", "SmartRecruiters"), ("bamboohr", "BambooHR"),
    ("zohorecruit", "Zoho"), ("teamtailor", "Teamtailor"), ("recruitify", "Recruitify"),
    ("softgarden", "softgarden"), ("myworkdayjobs", "Workday"), ("successfactors", "SuccessFactors"),
    ("icims", "iCIMS"), ("jobvite", "Jobvite"), ("breezy.hr", "Breezy HR"),
)


def host(adres: str) -> str:
    """Host adresu małymi literami, bez `www.`."""
    return (urlparse(str(adres or "").strip()).hostname or "").lower().removeprefix("www.")


def czy_pracuj(adres: str) -> bool:
    """Czy adres należy do domeny Pracuj.pl (także subdomeny, np. dziekujemy.pracuj.pl)."""
    h = host(adres)
    return h == DOMENA or h.endswith("." + DOMENA)


def nazwa_systemu(nazwa) -> str:
    """Kanoniczna nazwa systemu: „pracuj.pl”, „Pracuj.pl” i „www.pracuj.pl” to `SYSTEM`; inne nazwy bez zmian."""
    tekst = str(nazwa or "").strip()
    return SYSTEM if tekst.lower().removeprefix("www.") in (SYSTEM, DOMENA) else tekst


def czy_system_pracuj(nazwa) -> bool:
    """Czy nazwa systemu (także dawna „pracuj.pl” z teczek) oznacza formularz Pracuj.pl."""
    return nazwa_systemu(nazwa) == SYSTEM


def nazwa_ats(adres: str) -> str | None:
    """Nazwa systemu rekrutacyjnego z adresu formularza; None, gdy adres nie pasuje do znanego systemu."""
    a = str(adres or "").lower()
    return next((nazwa for wzor, nazwa in _ATS if wzor in a), None)


def dane_strony(html: str) -> dict | None:
    """Słownik z `__NEXT_DATA__` strony Pracuj.pl albo None (brak skryptu albo zły JSON)."""
    m = _NEXT.search(str(html or ""))
    if not m:
        return None
    try:
        dane = json.loads(m.group(1))
    except ValueError:
        return None
    return dane if isinstance(dane, dict) else None


def _szukaj(obiekt, klucz: str):
    """Pierwsza wartość-słownik pod kluczem `klucz` w zagnieżdżonych danych (przeszukanie wszerz)."""
    kolejka = [obiekt]
    while kolejka:
        x = kolejka.pop(0)
        if isinstance(x, dict):
            if isinstance(x.get(klucz), dict):
                return x[klucz]
            kolejka.extend(x.values())
        elif isinstance(x, list):
            kolejka.extend(x)
    return None


def _zewnetrzny(adres: str, rodzaj: str, zrodlo: str) -> dict:
    adres = str(adres).strip()
    return {
        "zewnetrzny": True, "adres": adres, "rodzaj": rodzaj, "zrodlo": zrodlo,
        "system": nazwa_ats(adres) or host(adres) or "formularz pracodawcy",
    }


def sposob(html: str) -> dict | None:
    """Sposób aplikowania z danych strony Pracuj.pl; None, gdy strona nie ma tych danych.

    Wynik: `zewnetrzny` (bool), `adres` formularza pracodawcy (pusty przy formularzu Pracuj.pl), `system`,
    `rodzaj` (`ats`, `eRecruiter`, `strefa`, `ekran pośredni`) i `zrodlo` (pole danych strony, z którego pochodzi).
    """
    dane = dane_strony(html)
    if dane is None:
        return None
    props = (dane.get("props") or {}).get("pageProps") or {}
    adres = str(props.get("externalAtsAddress") or "").strip() if isinstance(props, dict) else ""
    if adres.startswith(("http://", "https://")) and not czy_pracuj(adres):
        return _zewnetrzny(adres, "ekran pośredni", "externalAtsAddress")
    aplikowanie = _szukaj(dane, "applying")
    if aplikowanie is None:
        aplikowanie = _szukaj(dane, "offerApplyType")
    if aplikowanie is None:
        return None
    for rodzaj in ("ats", "eRecruiter"):
        cel = aplikowanie.get(rodzaj)
        adres = str((cel or {}).get("formUrl") or "").strip() if isinstance(cel, dict) else ""
        if adres.startswith(("http://", "https://")) and not czy_pracuj(adres):
            return _zewnetrzny(adres, rodzaj, f"applying.{rodzaj}.formUrl")
    if aplikowanie.get("strefa"):
        return {"zewnetrzny": False, "adres": "", "rodzaj": "strefa", "zrodlo": "applying.strefa", "system": SYSTEM}
    return None


def ekran_posredni(adres: str) -> bool:
    """Czy adres to ekran pośredni Pracuj.pl przed formularzem pracodawcy."""
    return czy_pracuj(adres) and EKRAN_POSREDNI in urlparse(str(adres)).path


def przejscie_bez_wyslania(adres: str) -> bool:
    """Strona podziękowania Pracuj.pl po przejściu do formularza pracodawcy (`ex=1`): to nie potwierdzenie wysłania."""
    if not czy_pracuj(adres):
        return False
    return "1" in (parse_qs(urlparse(str(adres)).query).get("ex") or [])


def nazwa_za_dluga(nazwa: str) -> bool:
    """Czy nazwa pliku przekracza limit formularza Pracuj.pl."""
    return len(str(nazwa or "")) > MAKS_NAZWY_PLIKU
