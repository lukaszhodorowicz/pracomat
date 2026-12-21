"""Tablice ofert systemów rekrutacyjnych: adres tablicy z adresu stanowiska i odczyt wykazu ofert bez modelu.

`rozpoznaj(url)` zamienia adres konkretnego stanowiska na adres tablicy firmy (bez stanowiska), a
`czytaj(...)` pobiera wykaz ofert tej tablicy: publiczne API (Workable, Greenhouse, Lever, Ashby, Recruitee,
Breezy HR, BambooHR, Workday), kanał RSS (Teamtailor), wyszukiwarkę strony (SAP SuccessFactors) albo samą stronę
tablicy (PeopleForce, eRecruiter i inne), w razie pustej strony wyrenderowaną przez Crawl4AI. Wynik to tylko
kandydaci: adres oferty przyjmuje dopiero sprawdzenie strony stanowiska (`sprawdz_link`).
"""

from __future__ import annotations

import html as html_mod
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit

from automat.dopasowanie_kanalu import host, slowa, w_domenie
from automat.tablice_adresy import _KONTO_W_SCIEZCE, _SF_STANOWISKO, _bez_konca, _konto_sciezki  # noqa: F401
from automat.tablice_adresy import ogolna_strona, rozpoznaj  # noqa: F401 — wspólne nazwy dla wołających

_ODNOSNIK = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
_ZNACZNIK = re.compile(r"<[^>]+>")
# Techniczne rozpoznanie odnośników prowadzących do listy ofert na stronie tablicy (jeden poziom w głąb).
_LISTA_OFERT = re.compile(r"oferty|praca|jobs?\b|careers?|kariera|vacanc|openings|positions", re.I)
LIMIT_PODSTRON = 3
_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/120 Safari/537.36"}


@dataclass
class Wykaz:
    """Odczyt tablicy: kod HTTP (0 = brak połączenia), oferty (None = nie odczytano) i nazwa firmy z tablicy."""
    kod: int
    oferty: list | None = None
    firma: str = ""
    adresy: list = field(default_factory=list)
    po_tytule: bool = False  # wykaz z wyszukiwania po tytule, a nie pełny

    @property
    def znikla(self) -> bool:
        return self.kod in (404, 410)




def _tekst(fragment: str) -> str:
    return " ".join(html_mod.unescape(_ZNACZNIK.sub(" ", fragment or "")).split())


def _json(t: str):
    return json.loads(t) if t and t.strip()[:1] in "[{" else None


def _api(pobierz, adres: str, rozbior, po_tytule: bool = False):
    kod, tekst, _ = pobierz(adres)
    if kod != 200:
        return Wykaz(kod)
    try:
        dane = _json(tekst)
        if dane is None:
            return Wykaz(kod)
        oferty, firma = rozbior(dane)
    except (ValueError, TypeError, AttributeError, KeyError):
        return Wykaz(kod)
    return Wykaz(kod, [o for o in oferty if o.get("url") and o.get("tytul")], firma or "", [adres], po_tytule)


def _workable(tablica, tytul, pobierz, wyslij=None, **_):
    konto = _konto_sciezki(tablica)
    wykaz = _api(pobierz, f"https://apply.workable.com/api/v1/widget/accounts/{konto}?details=true", lambda d: (
        [{"tytul": j.get("title", ""), "url": j.get("url") or f"https://apply.workable.com/{konto}/j/{j.get('shortcode', '')}/"}
         for j in d.get("jobs", [])], d.get("name")))
    if wykaz.oferty is not None or wykaz.znikla or wyslij is None:
        return wykaz
    # Widżet odpowiada 429 na serię zapytań; wyszukiwarka tablicy (POST) zwraca stanowiska po tytule.
    adres, szukaj = f"https://apply.workable.com/api/v3/accounts/{konto}/jobs", {"query": tytul, "remote": []}
    return _api(lambda _: (*wyslij(adres, szukaj), adres), adres, lambda d: ([{"tytul": j.get("title", ""), "url":
        f"https://apply.workable.com/{konto}/j/{j['shortcode']}/"} for j in d.get("results", []) if j.get("shortcode")],
        ""), po_tytule=True)


def _greenhouse(tablica, tytul, pobierz, **_):
    konto = _konto_sciezki(tablica)
    return _api(pobierz, f"https://boards-api.greenhouse.io/v1/boards/{konto}/jobs", lambda d: (
        [{"tytul": j.get("title", ""), "url": j.get("absolute_url", "")} for j in d.get("jobs", [])],
        next((j.get("company_name") for j in d.get("jobs", []) if j.get("company_name")), "")))


def _lever(tablica, tytul, pobierz, **_):
    api = "api.eu.lever.co" if ".eu." in tablica else "api.lever.co"
    return _api(pobierz, f"https://{api}/v0/postings/{_konto_sciezki(tablica)}?mode=json", lambda d: (
        [{"tytul": j.get("text", ""), "url": j.get("hostedUrl", "")} for j in d], ""))


def _ashby(tablica, tytul, pobierz, **_):
    return _api(pobierz, f"https://api.ashbyhq.com/posting-api/job-board/{_konto_sciezki(tablica)}", lambda d: (
        [{"tytul": j.get("title", ""), "url": j.get("jobUrl", "")} for j in d.get("jobs", []) if j.get("isListed", True)],
        ""))


def _recruitee(tablica, tytul, pobierz, **_):
    baza = f"https://{host(tablica)}"
    return _api(pobierz, f"{baza}/api/offers/", lambda d: (
        [{"tytul": o.get("title", ""), "url": o.get("careers_url") or f"{baza}/o/{o.get('slug', '')}"}
         for o in d.get("offers", [])],
        next((o.get("company_name") for o in d.get("offers", []) if o.get("company_name")), "")))


def _breezy(tablica, tytul, pobierz, **_):
    return _api(pobierz, f"https://{host(tablica)}/json", lambda d: (
        [{"tytul": j.get("name", ""), "url": j.get("url", "")} for j in d],
        next(((j.get("company") or {}).get("name") for j in d if (j.get("company") or {}).get("name")), "")))


def _bamboohr(tablica, tytul, pobierz, **_):
    baza = f"https://{host(tablica)}/careers"
    return _api(pobierz, f"{baza}/list", lambda d: (
        [{"tytul": j.get("jobOpeningName", ""), "url": f"{baza}/{j.get('id')}"} for j in d.get("result", [])
         if j.get("id")], ""))


def wyslij_json(url: str, dane: dict, timeout: int = 25) -> tuple[int, str]:
    """POST z JSON (wykaz Workday); nigdy nie rzuca — brak połączenia to kod 0."""
    req = urllib.request.Request(url, data=json.dumps(dane).encode("utf-8"), method="POST",
                                 headers={**_UA, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:  # noqa: BLE001 — sieć: tak jak przy zwykłym pobraniu
        return 0, ""


def _workday(tablica, tytul, pobierz, wyslij=None, **_):
    if wyslij is None:
        return Wykaz(0)
    h, sciezka = host(tablica), urlsplit(tablica).path.strip("/")
    adres = f"https://{h}/wday/cxs/{h.split('.')[0]}/{sciezka.split('/')[-1]}/jobs"
    kod, tekst = wyslij(adres, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": tytul})
    if kod != 200:
        return Wykaz(kod)
    try:
        dane = _json(tekst) or {}
        oferty = [{"tytul": j.get("title", ""), "url": f"https://{h}/{sciezka}{j.get('externalPath', '')}"}
                  for j in dane.get("jobPostings", []) if j.get("externalPath")]
    except (ValueError, AttributeError):
        return Wykaz(kod)
    return Wykaz(kod, oferty, "", [adres])


def _successfactors(tablica, tytul, pobierz, **_):
    baza = f"https://{host(tablica)}"
    adres = f"{baza}/search/?q={quote(tytul)}"
    kod, tekst, _ = pobierz(adres)
    if kod != 200:
        return Wykaz(kod)
    oferty = {}
    for href, srodek in _ODNOSNIK.findall(tekst):
        if _SF_STANOWISKO.match(urlsplit(urljoin(baza, href)).path) and _tekst(srodek):
            oferty.setdefault(urljoin(baza, href), _tekst(srodek))
    return Wykaz(kod, [{"tytul": t, "url": u} for u, t in oferty.items()], "", [adres])


def _teamtailor(tablica, tytul, pobierz, **_):
    adres = f"https://{host(tablica)}/jobs.rss"
    kod, tekst, _ = pobierz(adres)
    if kod != 200 or "<item" not in (tekst or ""):
        return Wykaz(kod) if kod != 200 else _strona(tablica, tytul, pobierz)
    kanal = re.search(r"<channel>\s*<title>(.*?)</title>", tekst, re.S)
    oferty = [{"tytul": _tekst(t), "url": _tekst(u)} for t, u in
              re.findall(r"<item>.*?<title>(.*?)</title>.*?<link>(.*?)</link>", tekst, re.S)]
    return Wykaz(kod, oferty, _tekst(kanal.group(1)) if kanal else "", [adres])


def _odnosniki(tekst: str, adres: str) -> dict:
    h, out = host(adres), {}
    for href, srodek in _ODNOSNIK.findall(tekst or ""):
        url = urljoin(adres, html_mod.unescape(href.strip()))
        hu = host(url)
        if hu and (w_domenie(hu, h) or w_domenie(h, hu) or "erecruiter" in hu) and (opis := _tekst(srodek)):
            out.setdefault(url, opis)
    return out


def _strona(tablica, tytul, pobierz, crawl=None, **_):
    """Strona tablicy bez wykazu: odnośniki z tekstem (pusta strona przez Crawl4AI) i jeden poziom podstron list."""
    kod, tekst, koncowy = pobierz(tablica)
    if kod != 200:
        return Wykaz(kod)
    adres = koncowy or tablica
    linki = _odnosniki(tekst, adres)
    if not linki and crawl is not None:
        linki = _odnosniki(_wyrenderuj(crawl, adres), adres)
    adresy = [tablica]
    if not any(_kandydat(tytul, t) for t in linki.values()):
        podstrony = [u for u, t in linki.items() if _LISTA_OFERT.search(urlsplit(u).path + " " + t)
                     and urlsplit(u).path.strip("/") and _bez_konca(u) != _bez_konca(adres)][:LIMIT_PODSTRON]
        for u in podstrony:
            k, t, kon = pobierz(u)
            if k == 200:
                adresy.append(u)
                for url, opis in _odnosniki(t, kon or u).items():
                    linki.setdefault(url, opis)
    firma = re.search(r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)', tekst or "", re.I)
    return Wykaz(kod, [{"tytul": t, "url": u} for u, t in linki.items()], _tekst(firma.group(1)) if firma else "",
                 adresy)


def _wyrenderuj(crawl, adres: str) -> str:
    """HTML z Crawl4AI; przekroczony czas, odmowa i niepoprawna odpowiedź to pusta strona, a nie koniec szukania."""
    try:
        tekst = crawl(adres)
    except Exception:  # noqa: BLE001 — usługa renderowania jest pomocnicza: szukanie idzie dalej skryptem i modelem
        return ""
    return tekst if isinstance(tekst, str) else ""


def _kandydat(tytul: str, znaleziony: str) -> bool:
    """Tytuł oferty występuje w tytule z wykazu jako ciągły fragment słów (np. z numerem referencyjnym obok)."""
    cel, rola = slowa(tytul), slowa(znaleziony)
    return bool(cel) and any(rola[i:i + len(cel)] == cel for i in range(len(rola) - len(cel) + 1))


CZYTNIKI = {"Workable": _workable, "Greenhouse": _greenhouse, "Lever": _lever, "Ashby": _ashby,
            "Recruitee": _recruitee, "PeopleForce": _strona, "Breezy HR": _breezy, "BambooHR": _bamboohr,
            "Workday": _workday, "SuccessFactors": _successfactors, "Teamtailor": _teamtailor,
            "eRecruiter": _strona, "UKG": _strona, "strona": _strona}


def czytaj(system: str, tablica: str, tytul: str, *, pobierz, wyslij=None, crawl=None) -> Wykaz:
    """Wykaz ofert tablicy w danym systemie; nieznany system czyta jak zwykłą stronę tablicy."""
    return CZYTNIKI.get(system, _strona)(tablica, tytul, pobierz, wyslij=wyslij, crawl=crawl)


def kandydaci(wykaz: Wykaz, tytul: str, limit: int = 5) -> list[dict]:
    """Pozycje wykazu, których tytuł zawiera tytuł oferty; najpierw dokładne zgodności."""
    pasujace = [o for o in (wykaz.oferty or []) if _kandydat(tytul, o.get("tytul")) and not ogolna_strona(o["url"])]
    pasujace.sort(key=lambda o: slowa(o["tytul"]) != slowa(tytul))
    return list({o["url"]: o for o in pasujace}.values())[:limit]
