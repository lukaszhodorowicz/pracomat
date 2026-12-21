"""Adresy tablic ofert: tablica firmy z adresu stanowiska i rozpoznanie strony ogólnej (lista, wyszukiwarka, tablica).

`rozpoznaj(url)` zamienia adres konkretnego stanowiska (albo wyszukiwarki tablicy z parametrem roli) na adres tablicy
firmy bez stanowiska i parametrów roli. `ogolna_strona(url)` mówi, czy adres jest tablicą, listą ofert, wyszukiwarką
albo stroną główną: taki adres nigdy nie zostaje adresem oferty (najwyżej punktem startu albo wpisem pamięci tablicy).
`potwierdzony(w)` i `spor(w, firma)` oceniają wynik sprawdzenia strony tak samo w kroku kanału i w skrypcie
bin/zwiad-kanal-bez-ai.py, który staje na pierwszej sprzeczności (zasada 3).
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from automat.dopasowanie_kanalu import host, ta_sama_firma, w_domenie

# Konto firmy w ścieżce adresu (host -> system); konto w subdomenie (końcówka hosta -> system).
_KONTO_W_SCIEZCE = {"apply.workable.com": "Workable", "boards.greenhouse.io": "Greenhouse",
                    "job-boards.greenhouse.io": "Greenhouse", "job-boards.eu.greenhouse.io": "Greenhouse",
                    "jobs.lever.co": "Lever", "jobs.eu.lever.co": "Lever", "jobs.ashbyhq.com": "Ashby"}
_KONTO_W_SUBDOMENIE = {"recruitee.com": "Recruitee", "peopleforce.io": "PeopleForce", "breezy.hr": "Breezy HR",
                       "bamboohr.com": "BambooHR", "teamtailor.com": "Teamtailor"}
_SF_STANOWISKO = re.compile(r"^/(?:[a-z]{2}_[A-Z]{2}/)?job/[^/]+/\d+(?:-[a-z]{2}_[A-Z]{2})?/?$")
_TT_STANOWISKO = re.compile(r"^/jobs/\d+-[^/]+/?$")
_WD_STANOWISKO = re.compile(r"^/((?:[a-z]{2}-[A-Z]{2}/)?[^/]+)/job/")
_UKG_TABLICA = re.compile(r"^(/[^/]+/JobBoard/[^/]+)(?:/|$)", re.I)
# Parametr adresu wskazujący jedno stanowisko (np. gh_jid, jobId, opportunityId); reszta (q, source, utm_*) to lista.
_PARAM_STANOWISKA = re.compile(r"id$|job|posting|vacanc|offer|opening|req", re.I)
# Parametr wyszukiwarki (lista wyników, a nie jedno stanowisko).
_PARAM_SZUKANIA = re.compile(r"^(?:q|query|search|keywords?|s|term)$", re.I)


def _konto_sciezki(url: str) -> str:
    return urlsplit(url).path.strip("/").split("/")[0]


def rozpoznaj(url: str) -> tuple[str, str] | None:
    """(system, adres tablicy) dla adresu stanowiska w znanym systemie; None, gdy tablicy nie da się wyznaczyć."""
    h = host(url)
    if not h:
        return None
    sciezka = urlsplit(url).path
    if h in _KONTO_W_SCIEZCE:
        konto = _konto_sciezki(url)
        if not konto or konto in ("api", "embed", "v1", "j"):
            return None
        return _KONTO_W_SCIEZCE[h], f"https://{h}/{konto}" + ("/" if "workable" in h else "")
    for koncowka, system in _KONTO_W_SUBDOMENIE.items():
        if w_domenie(h, koncowka) and h != koncowka and h.count(".") == koncowka.count(".") + 1:
            sufiks = {"PeopleForce": "/careers", "BambooHR": "/careers", "Teamtailor": "/jobs"}.get(system, "/")
            return system, f"https://{h}{sufiks}"
    if w_domenie(h, "myworkdayjobs.com") and (m := _WD_STANOWISKO.match(sciezka)):
        return "Workday", f"https://{h}/{m.group(1)}"
    if w_domenie(h, "erecruiter.pl") and "jobslist.aspx" in sciezka.lower() and "cfg=" in url.lower():
        return "eRecruiter", url
    if _SF_STANOWISKO.match(sciezka):
        return "SuccessFactors", f"https://{h}"
    if _TT_STANOWISKO.match(sciezka):
        return "Teamtailor", f"https://{h}/jobs"
    if w_domenie(h, "ultipro.com") and (m := _UKG_TABLICA.match(sciezka)):
        return "UKG", f"https://{h}{m.group(1)}/"
    return None


# Techniczne rozpoznanie ścieżek list ofert (strona kariery, a nie jedno ogłoszenie).
_SCIEZKA_LISTY = re.compile(r"^(?:[a-z]{2}(?:[-_][a-z]{2})?/)?(?:jobs|careers?|kariera|praca|oferty(?:-pracy)?|search"
                            r"|careers/list|open-positions|vacancies|o-nas/kariera)$", re.I)


def _bez_konca(url: str) -> str:
    return (url or "").split("#")[0].rstrip("/").lower().removeprefix("http://").removeprefix(
        "https://").removeprefix("www.").replace("/?", "?")


def ogolna_strona(url: str, tablica: str = "") -> bool:
    """Czy adres jest tablicą, listą ofert albo stroną główną, a nie konkretnym stanowiskiem.

    Taki adres nigdy nie zostaje adresem oferty (najwyżej punktem startu albo wpisem pamięci tablicy).
    """
    if not host(url):
        return True
    adres, czesci = _bez_konca(url), urlsplit(url)
    if tablica and adres == _bez_konca(tablica):
        return True
    rozp = rozpoznaj(url)
    if rozp and adres == _bez_konca(rozp[1]):
        return True
    sciezka = czesci.path.strip("/")
    if w_domenie(host(url), "myworkdayjobs.com") and "/job/" not in czesci.path:
        return True
    if host(url) in _KONTO_W_SCIEZCE and "/" not in sciezka:
        return True
    if rozp and rozp[0] == "UKG" and not _parametr_stanowiska(czesci.query):
        return True  # wyszukiwarka tablicy (?q=…), a nie karta stanowiska (OpportunityDetail?opportunityId=…)
    if _parametr_stanowiska(czesci.query):
        return False
    return not sciezka or bool(_SCIEZKA_LISTY.match(sciezka)) or _wyszukiwarka(czesci.query)


def _parametr_stanowiska(query: str) -> bool:
    return any(_PARAM_STANOWISKA.search(p.split("=", 1)[0]) for p in query.split("&") if "=" in p)


def _wyszukiwarka(query: str) -> bool:
    return any(_PARAM_SZUKANIA.match(p.split("=", 1)[0]) for p in query.split("&") if "=" in p)


def potwierdzony(w: dict | None, tablica: str = "") -> bool:
    """Strona konkretnego stanowiska, na której `sprawdz_link` potwierdził rolę i firmę (nie strona ogólna)."""
    url = (w or {}).get("kanal_url") or ""
    return bool(url) and w.get("rola_zgodna") is True and not w.get("wymaga_potwierdzenia") \
        and not w.get("sprzeczny_formularz") and not ogolna_strona(url, tablica)


def spor(w: dict | None, firma: str) -> bool:
    """Sprzeczność do rozstrzygnięcia przez człowieka: formularz innej roli albo ta sama rola u innej firmy."""
    w = w or {}
    if w.get("kanal_url") and potwierdzony(w):
        return False
    if w.get("sprzeczny_formularz"):
        return True
    na_stronie = str(w.get("firma") or "").strip()
    return bool(w.get("wymaga_potwierdzenia") and w.get("rola_zgodna") and host(w.get("adres") or "")
                and na_stronie and not ta_sama_firma(firma, na_stronie))
