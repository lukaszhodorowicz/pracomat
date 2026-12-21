"""Pola trybu pracy z danych strukturalnych strony pracodawcy (JSON-LD, osadzone JSON) tylko dla tego ogłoszenia.

Techniczne rozpoznawanie: bloki `application/ld+json`, `application/json`, `__NEXT_DATA__` i `window.__appData`.
Pole liczy się wyłącznie z obiektu, którego tytuł pasuje do tytułu oferty (albo roli potwierdzonej przez zwiad);
obiekty innych ofert na stronie (np. `relatedJobs`) i wartości bez tytułu są pomijane. Gdy pasujące obiekty
podają różne wartości, pole zostaje puste (nie bierzemy pierwszej pozycji).
"""

from __future__ import annotations

import json
import re

from automat import dopasowanie_kanalu as dop
from odsiew.oferta_format import czysc_html

POLA_TRYBU = ("jobLocationType", "workplaceType", "workplace_type", "remoteType", "workplace", "locationType", "workLocationType")
POLA_ZDALNOSCI = ("isRemote", "remote")  # wartość logiczna True oznacza wartość pola „remote”
POLA_TYTULU = ("title", "name", "jobTitle", "postingTitle", "text", "job_title")
POLA_OPISU = ("description", "descriptionHtml", "descriptionPlain", "jobDescription")
POLA_MIEJSCA = ("locationName", "location", "jobLocationText")  # napis miejsca tego ogłoszenia, np. „Europe (remote)”
_ZAGNIEZDZONE = ("location", "jobLocation", "jobPostingInfo")

_RX_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script\s*>", re.S | re.I)
_RX_JSON = re.compile(r"<script[^>]*(?:application/json|id=[\"']__NEXT_DATA__[\"'])[^>]*>(.*?)</script\s*>", re.S | re.I)
_RX_APPDATA = re.compile(r"window\.__appData\s*=\s*(?=\{)")  # dalej obiekt JSON, a po nim zwykle inny kod skryptu


def pasuje_tytul(kandydat: str, tytuly) -> bool:
    """Czy tytuł z obiektu strony to tytuł tej oferty: wszystkie słowa tytułu (przy 4+ słowach bez jednego na 4)."""
    slowa_kand = set(dop.slowa(kandydat))
    for t in tytuly or ():
        cel = [s for s in dop.slowa(t) if len(s) > 1]
        if cel and len([s for s in cel if s not in slowa_kand]) <= len(cel) // 4:
            return True
    return False


def _bloki(kod_html: str) -> list:
    bloki = []
    for rx in (_RX_LD, _RX_JSON):
        for m in rx.finditer(kod_html or ""):
            try:
                bloki.append(json.loads(m.group(1)))
            except ValueError:
                continue
    for m in _RX_APPDATA.finditer(kod_html or ""):
        try:
            bloki.append(json.JSONDecoder().raw_decode(kod_html, m.end())[0])
        except ValueError:
            continue
    return bloki


def _obiekty(dane, out: list[dict]) -> None:
    if isinstance(dane, list):
        for el in dane:
            _obiekty(el, out)
    elif isinstance(dane, dict):
        out.append(dane)
        for v in dane.values():
            if isinstance(v, (dict, list)):
                _obiekty(v, out)


def _tytul(obj: dict) -> str:
    return next((str(obj[k]) for k in POLA_TYTULU if isinstance(obj.get(k), str) and obj[k].strip()), "")


def _wartosc_trybu(obj: dict) -> tuple[str, str]:
    for zrodlo in (obj, *(obj.get(k) for k in _ZAGNIEZDZONE)):
        for el in (zrodlo if isinstance(zrodlo, list) else [zrodlo]):
            if not isinstance(el, dict):
                continue
            for nazwa in POLA_TRYBU:
                v = el.get(nazwa)
                if isinstance(v, list):
                    v = ", ".join(str(x).strip() for x in v if isinstance(x, str) and x.strip())
                if isinstance(v, str) and v.strip():
                    return v.strip(), nazwa
            for nazwa in POLA_ZDALNOSCI:
                if el.get(nazwa) is True:
                    return "remote", nazwa
    return "", ""


def _ogloszenia(kod_html: str, tytuly) -> list[dict]:
    """Obiekty z tytułem pasującym do oferty; bez tytułów oferty tylko jedyny obiekt z tytułem i polem trybu albo opisem."""
    wszystkie: list[dict] = []
    for blok in _bloki(kod_html):
        _obiekty(blok, wszystkie)
    z_tytulem = [o for o in wszystkie if _tytul(o) and (_wartosc_trybu(o)[0] or any(o.get(k) for k in POLA_OPISU))]
    if tytuly:
        return [o for o in z_tytulem if pasuje_tytul(_tytul(o), tytuly)]
    return z_tytulem if len(z_tytulem) == 1 else []


def pole_trybu(kod_html: str, tytuly=()) -> tuple[str, str]:
    """(wartość, nazwa pola) z obiektów tego ogłoszenia; różne wartości pasujących obiektów albo ich brak dają („”, „”)."""
    wartosci: dict[str, tuple[str, str]] = {}
    for o in _ogloszenia(kod_html, tytuly):
        w, nazwa = _wartosc_trybu(o)
        if w:
            wartosci.setdefault(w.casefold(), (w, nazwa))
    return next(iter(wartosci.values())) if len(wartosci) == 1 else ("", "")


def opis_ogloszenia(kod_html: str, tytuly=()) -> str:
    """Opis z jedynego pasującego obiektu ogłoszenia (np. `description` w JSON-LD) z napisem miejsca; inaczej pusty tekst."""
    opisy, miejsca = set(), {}
    for o in _ogloszenia(kod_html, tytuly):
        teksty = [czysc_html(str(v)) for k in POLA_OPISU if isinstance(v := o.get(k), str) and v.strip()]
        if teksty := [" ".join(t.split()) for t in teksty if t.strip()]:
            opisy.add(max(teksty, key=len))
        for k in POLA_MIEJSCA:
            if isinstance(v := o.get(k), str) and v.strip():
                miejsca.setdefault(" ".join(v.split()).casefold(), " ".join(v.split()))
    if len(opisy) > 1:
        return ""
    return " ".join([*(f"Location: {m}." for m in miejsca.values()), *opisy])
