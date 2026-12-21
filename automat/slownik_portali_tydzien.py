"""Raz w tygodniu: pełne listy podziałów z portali, które je udostępniają (sprawdzone 18.12.2026).

- pracuj: słownik kategorii (`dictionary/categories`, kategorie główne i ich podkategorie) w `__NEXT_DATA__` strony /praca,
- justjoin i rocketjobs: tablica `categories` w strumieniu danych Next.js strony głównej; kategoria główna ma
  `children` (rocketjobs: 27 głównych i 123 podkategorie, kod podkategorii to `key`, rodzic to `parentKey`),
- nofluffjobs: lista kategorii w zakładce „Kategoria” strony głównej (`<h3><a href="/pl/<kod>">`),
- jobicy: lista branż z API (`?get=industries`),
- workingnomads: kategorie z wyszukiwarki portalu (agregacja `category_name.raw`),
- weworkremotely: kanały RSS kategorii na stronie /remote-job-rss-feed („• Nazwa:” i adres `/categories/<kod>.rss`),
- euremotejobs: menu „Remote jobs by Category” w stopce strony głównej (bez pozycji „All Remote Jobs”).
Himalayas nie ma listy: mapa stron `sitemap-jobs-skills-categories.xml.gz` miesza kategorie z umiejętnościami bez
rozróżnienia, a API nie ma listy, więc jego podziały (kategorie i kategorie nadrzędne) pochodzą tylko z ofert. Tak samo
pozostałe portale bez listy. Błąd jednego portalu zapisuje się przy nim (zostaje poprzednia lista z jej datą) i nie
przerywa ani pozostałych portali, ani cyklu.
"""
from __future__ import annotations

import datetime
import html
import json
import re

from automat import slownik_portali as sp
from czujka.http import AGENT, AGENT_CZUJKI

CO_DNI = 7
NAGLOWKI_STRONY = {"User-Agent": AGENT, "Accept": "text/html", "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"}


class BrakListy(ValueError):
    """Odpowiedź portalu bez listy podziałów (zmieniony układ strony albo pusta lista)."""


def _niepusta(lista: list[dict], portal: str) -> list[dict]:
    if not lista:
        raise BrakListy(f"{portal}: odpowiedź bez listy podziałów")
    return list({(p["nazwa"], p.get("nadrzedny", "")): p for p in lista}.values())


def lista_pracuj(tresc: str) -> list[dict]:
    """Kategorie z `__NEXT_DATA__` strony /praca: podkategoria ma nadrzędną kategorię główną."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', tresc, re.S)
    if not m:
        raise BrakListy("pracuj: strona bez danych __NEXT_DATA__")
    zapytania = json.loads(m.group(1)).get("props", {}).get("pageProps", {}).get("dehydratedState", {}).get("queries", [])
    dane = next((q.get("state", {}).get("data") for q in zapytania if q.get("queryKey", [None, None])[:2] == ["dictionary", "categories"]), None) or []
    nazwy = {d.get("id"): str(d.get("name") or "") for d in dane if isinstance(d, dict)}
    return _niepusta([
        {"nazwa": str(d["name"]), "kod": str(d.get("id") or ""), "nadrzedny": nazwy.get(d.get("parentId"), "")}
        for d in dane if isinstance(d, dict) and d.get("name")
    ], "pracuj")


def strumien_next(tresc: str) -> str:
    """Złączone napisy strumienia danych Next.js (`self.__next_f.push([1,"…"])`) jako jeden tekst JSON-owy."""
    czesci = []
    for napis in re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', tresc):
        try:
            czesci.append(json.loads(napis))
        except ValueError:
            continue
    return "".join(czesci)


def _kategorie_next(strumien: str) -> list:
    """Pierwsza tablica `"categories":[…]` z obiektami `label`/`key` w strumieniu Next.js."""
    dekoder = json.JSONDecoder()
    for m in re.finditer(r'"categories":\s*\[', strumien):
        try:
            lista, _ = dekoder.raw_decode(strumien, m.end() - 1)
        except ValueError:
            continue
        if lista and all(isinstance(x, dict) and x.get("label") and x.get("key") for x in lista):
            return lista
    return []


def lista_justjoin(tresc: str) -> list[dict]:
    """Kategorie główne i ich podkategorie (`children`) z danych strony głównej justjoin.it albo rocketjobs.pl."""
    wynik = []
    for kat in _kategorie_next(strumien_next(tresc)):
        wynik.append({"nazwa": str(kat["label"]), "kod": str(kat["key"]), "nadrzedny": ""})
        for dz in kat.get("children") or []:
            if isinstance(dz, dict) and dz.get("label"):
                wynik.append({"nazwa": str(dz["label"]), "kod": str(dz.get("key") or ""), "nadrzedny": str(kat["label"])})
    return _niepusta(wynik, "justjoin")


def lista_nofluffjobs(tresc: str) -> list[dict]:
    """Kategorie z zakładki „Kategoria” strony głównej: nagłówki z odnośnikiem do strony kategorii."""
    wynik = [
        {"nazwa": html.unescape(etykieta).strip(), "kod": kod}
        for kod, etykieta in re.findall(r'<h3[^>]*>\s*<a[^>]*href="/pl/([a-z0-9-]+)"[^>]*>([^<]+)</a>\s*</h3>', tresc)
    ]
    return _niepusta(wynik, "nofluffjobs")


def lista_jobicy(dane) -> list[dict]:
    wynik = [
        {"nazwa": html.unescape(str(b.get("industryName") or "")).strip(), "kod": str(b.get("industrySlug") or "")}
        for b in (dane or {}).get("industries") or [] if isinstance(b, dict) and b.get("industryName")
    ]
    return _niepusta(wynik, "jobicy")


def lista_workingnomads(dane) -> list[dict]:
    kubelki = (((dane or {}).get("aggregations") or {}).get("kategorie") or {}).get("buckets") or []
    return _niepusta([{"nazwa": str(b["key"])} for b in kubelki if b.get("key")], "workingnomads")


def lista_weworkremotely(tresc: str) -> list[dict]:
    """Kanały RSS kategorii ze strony /remote-job-rss-feed: „• Nazwa:” i odnośnik `/categories/<kod>.rss`."""
    wynik = [
        {"nazwa": html.unescape(nazwa).strip(), "kod": kod}
        for nazwa, kod in re.findall(
            r'•\s*([^<:]+?)\s*:\s*(?:<br\s*/?>)?\s*<a[^>]*href="https://weworkremotely\.com/categories/([a-z0-9-]+)\.rss"', tresc
        )
    ]
    return _niepusta(wynik, "weworkremotely")


def lista_euremotejobs(tresc: str) -> list[dict]:
    """Menu „Remote jobs by Category” ze stopki strony głównej; nazwa bez „Remote … Jobs”, kod z adresu strony kategorii."""
    m = re.search(r"Remote jobs by Category\s*</h3>(.*?)</ul>", tresc, re.S | re.I)
    wynik = []
    for adres, etykieta in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>([^<]+)</a>', m.group(1) if m else ""):
        nazwa = re.sub(r"^Remote\s+|\s+Jobs$", "", html.unescape(etykieta).strip(), flags=re.I)
        if nazwa and not re.match(r"all(\s+remote)?$", nazwa, re.I):
            wynik.append({"nazwa": nazwa, "kod": adres.rstrip("/").rsplit("/", 1)[-1]})
    return _niepusta(wynik, "euremotejobs")


POBIERZ = {
    "pracuj": lambda http: lista_pracuj(http.tekst("https://www.pracuj.pl/praca", naglowki=NAGLOWKI_STRONY)),
    "justjoin": lambda http: lista_justjoin(http.tekst("https://justjoin.it/", naglowki=NAGLOWKI_STRONY)),
    "rocketjobs": lambda http: lista_justjoin(http.tekst("https://rocketjobs.pl/", naglowki=NAGLOWKI_STRONY)),
    "nofluffjobs": lambda http: lista_nofluffjobs(http.tekst("https://nofluffjobs.com/pl", naglowki=NAGLOWKI_STRONY)),
    "jobicy": lambda http: lista_jobicy(http.json(
        "https://jobicy.com/api/v2/remote-jobs", parametry={"get": "industries"}, naglowki={"User-Agent": AGENT_CZUJKI})),
    "workingnomads": lambda http: lista_workingnomads(http.json(
        "https://www.workingnomads.com/jobsapi/_search",
        dane_json={"size": 0, "aggs": {"kategorie": {"terms": {"field": "category_name.raw", "size": 500}}}},
        naglowki={"User-Agent": AGENT_CZUJKI})),
    "weworkremotely": lambda http: lista_weworkremotely(
        http.tekst("https://weworkremotely.com/remote-job-rss-feed", naglowki=NAGLOWKI_STRONY)),
    "euremotejobs": lambda http: lista_euremotejobs(http.tekst("https://euremotejobs.com/", naglowki={"User-Agent": AGENT_CZUJKI})),
}
"""Portal → funkcja `(http) -> [{nazwa, kod, nadrzedny}]`; klucze odpowiadają portalom z niepustym `OPIS["lista_podzialow"]`."""


def pora(db, portal: str, teraz: datetime.datetime, co_dni: int = CO_DNI) -> bool:
    """Prawda, gdy od ostatniej próby pobrania listy (udanej albo nie) minęło co najmniej `co_dni` dni."""
    ostatnia = sp.proba_z_portalu(db, portal)
    if not ostatnia:
        return True
    try:
        chwila = datetime.datetime.fromisoformat(ostatnia)
    except ValueError:
        return True
    return teraz - chwila >= datetime.timedelta(days=co_dni)


def odswiez(db, http, *, teraz: datetime.datetime | None = None, portale=None, posrednicy: dict | None = None,
            wymus: bool = False, pobierz: dict | None = None) -> dict:
    """Pobiera listy portali, którym minął tydzień (albo wszystkie przy `wymus`); zwraca {portal: liczba albo błąd}."""
    teraz = teraz or datetime.datetime.now(datetime.timezone.utc)
    pobierz = POBIERZ if pobierz is None else pobierz
    wynik: dict = {}
    for portal, funkcja in pobierz.items():
        if portale is not None and portal not in portale:
            continue
        if not wymus and not pora(db, portal, teraz):
            continue
        if hasattr(http, "ustaw_posrednika"):
            http.ustaw_posrednika((posrednicy or {}).get(portal, ""))
        try:
            lista = funkcja(http)
        except Exception as e:  # noqa: BLE001 — błąd jednego portalu (sieć, blokada, zmieniona strona) nie przerywa cyklu
            sp.zapisz_blad_portalu(db, portal, f"{type(e).__name__}: {e}", teraz)
            wynik[portal] = f"błąd: {type(e).__name__}: {e}"
            continue
        sp.zapisz_liste_portalu(db, portal, lista, teraz)
        wynik[portal] = len(lista)
    if hasattr(http, "ustaw_posrednika"):
        http.ustaw_posrednika("")
    return wynik
