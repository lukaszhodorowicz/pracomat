"""Zwiad formularza przez publiczne API czterech systemów (Ashby, Greenhouse, Lever, Workable) → `formularz.json`.

Tylko odczyt: nic nie wypełnia i nic nie wysyła. Wynik to przesłanka dla potoku (krok 0.7 skilla
`dopasuj-cv`): tytuł i lokalizacje na stronie docelowej, czy ogłoszenie wisi na liście, pola
formularza z wymaganymi i opcjami, czy jest pole pliku CV i pole listu, werdykt kanału, tryb pracy
i treść ogłoszenia z tej samej odpowiedzi (`tryb`, `tresc`; czyta je odczyt trybu pracodawcy bez drugiego pobrania).
Adres spoza czterech systemów: `zwiad()` zwraca None, a potok idzie drogą zapasową.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request

from automat import slad

_RX_ZNACZNIK = re.compile(r"<(?:script|style)\b.*?</(?:script|style)\s*>|<[^>]+>", re.S | re.I)


def czysc_html(tekst: str) -> str:
    """Tekst bez znaczników HTML (bez importu odsiewu: plik działa też sam na VPS przy zwiadzie bez modelu)."""
    return " ".join(html.unescape(_RX_ZNACZNIK.sub(" ", tekst or "")).split())

UA = {"User-Agent": "cv-match/automat", "Accept": "application/json"}
LIMIT_S = 30
RX_LIST = re.compile(
    r"cover\s*letter|list\s+motywacyjny|motivation(al)?\s+letter|covering\s+letter",
    re.IGNORECASE,
)
RX_META_TRYBU = re.compile(r"workplace|work\s*mode|work\s*type|location\s*type|remote\s*type|tryb", re.IGNORECASE)
RX_CV = re.compile(r"resume|\bcv\b|curriculum", re.IGNORECASE)
ASHBY_ZAPYTANIE = (
    "query ApiJobPosting($organizationHostedJobsPageName: String!, $jobPostingId: String!) "
    "{ jobPosting(organizationHostedJobsPageName: $organizationHostedJobsPageName, "
    "jobPostingId: $jobPostingId) { id title locationName workplaceType employmentType "
    "secondaryLocationNames applicationForm { sections { title fieldEntries "
    "{ ... on FormFieldEntry { id isRequired isHidden field } } } } } }"
)
WZORCE = (
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", re.IGNORECASE)),
    (
        "greenhouse",
        re.compile(r"(?:job-)?boards\.greenhouse\.io/([^/?#]+)/jobs/(\d+)", re.IGNORECASE),
    ),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([^/?#]+)/([0-9a-f-]{36})", re.IGNORECASE)),
    ("workable", re.compile(r"apply\.workable\.com/([^/?#]+)/j/([0-9A-Z]+)", re.IGNORECASE)),
)


def rozpoznaj(url: str) -> tuple | None:
    """(system, tablica, identyfikator ogłoszenia) z adresu; None dla innych systemów."""
    for system, rx in WZORCE:
        m = rx.search(str(url or ""))
        if m:
            return system, m.group(1), m.group(2)
    return None


@slad.wezel("Kanał: żądanie weryfikacyjne ATS")
def _http(url: str, dane: dict | None = None) -> tuple:
    """(kod HTTP, JSON albo None). Nigdy nie rzuca: błąd sieci to kod 0."""
    cialo = json.dumps(dane).encode() if dane is not None else None
    nagl = {**UA, **({"Content-Type": "application/json"} if dane is not None else {})}
    req = urllib.request.Request(
        url, data=cialo, headers=nagl, method="POST" if dane else "GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=LIMIT_S) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, None
    except (OSError, ValueError):
        return 0, None


def _pole(etykieta: str, typ: str, wymagane: bool, opcje=(), ident: str = "") -> dict:
    return {
        "id": ident,
        "etykieta": " ".join(str(etykieta or "").split()),
        "typ": typ,
        "wymagane": bool(wymagane),
        "opcje": [str(o) for o in opcje],
    }


def werdykt(pola: list, pelny: bool) -> str | None:
    """CV+LIST, gdy formularz ma pole listu (plik albo tekst); TYLKO CV, gdy pełna lista go nie ma."""
    if any(RX_LIST.search(p["etykieta"]) for p in pola):
        return "CV+LIST"
    return "TYLKO CV" if pelny else None


def _wynik(
    system, adres, na_liscie, tytul, lokalizacje, tryb, pola, pelny, firma=""
) -> dict:
    return {
        "system": system,
        "zrodlo": "api",
        "adres": adres,
        "na_liscie": na_liscie,
        "tytul": tytul or "",
        "firma": firma or "",
        "lokalizacje": [x for x in lokalizacje if x],
        "tryb": tryb or "",
        "pola": pola,
        "pelny": pelny,
        "pole_pliku_cv": any(
            p["typ"] == "plik" and RX_CV.search(p["etykieta"]) for p in pola
        ),
        "pole_listu": any(RX_LIST.search(p["etykieta"]) for p in pola),
        "werdykt_kanalu": werdykt(pola, pelny),
    }


def z_ashby(posting: dict, adres: str, na_liscie) -> dict:
    """Odpowiedź `ApiJobPosting` (pole `data.jobPosting`) → wynik zwiadu."""
    j = posting.get("data", {}).get("jobPosting") or {}
    pola = []
    for sekcja in (j.get("applicationForm") or {}).get("sections") or []:
        for e in sekcja.get("fieldEntries") or []:
            f = e.get("field") or {}
            if e.get("isHidden"):
                continue
            typ = {
                "File": "plik",
                "ValueSelect": "wybor",
                "MultiValueSelect": "wybor",
                "Boolean": "tak/nie",
            }.get(f.get("type"), "tekst")
            opcje = [v.get("label", "") for v in f.get("selectableValues") or []]
            pola.append(
                _pole(f.get("title"), typ, e.get("isRequired"), opcje, e.get("id", ""))
            )
    lok = [j.get("locationName", "")] + list(j.get("secondaryLocationNames") or [])
    return _wynik(
        "ashby",
        adres,
        na_liscie,
        j.get("title"),
        lok,
        j.get("workplaceType"),
        pola,
        bool(j),
    )


def z_greenhouse(job: dict, adres: str) -> dict:
    """Odpowiedź `boards-api …/jobs/<id>?questions=true` → wynik zwiadu (jedno pole na pytanie)."""
    pola = []
    for q in job.get("questions") or []:
        fields = q.get("fields") or [{}]
        typy = [f.get("type", "") for f in fields]
        typ = "plik" if "input_file" in typy else "wybor" if any("select" in t for t in typy) else "tekst"
        opcje = [v.get("label", "") for f in fields for v in f.get("values") or []]
        pola.append(_pole(q.get("label"), typ, q.get("required"), opcje, fields[0].get("name", "")))
    lok = [(job.get("location") or {}).get("name", "")]
    wynik = _wynik(
        "greenhouse", adres, True, job.get("title"), lok, _tryb_greenhouse(job), pola, bool(job), job.get("company_name", "")
    )
    return {**wynik, "tresc": czysc_html(html.unescape(str(job.get("content") or "")))}


def _tryb_greenhouse(job: dict) -> str:
    """Wartość pola metadanych o trybie pracy (np. „Workplace Type”) z odpowiedzi Greenhouse."""
    for meta in job.get("metadata") or ():
        if isinstance(meta, dict) and RX_META_TRYBU.search(str(meta.get("name") or "")):
            v = meta.get("value")
            v = ", ".join(str(x).strip() for x in v if str(x).strip()) if isinstance(v, list) else str(v or "").strip()
            if v:
                return v
    return ""


def z_lever(posting: dict, adres: str) -> dict:
    """Lever nie wystawia pól formularza w API: tytuł i lokalizacja tak, lista pól niepełna."""
    kat = posting.get("categories") or {}
    lok = [kat.get("location", "")] + list(kat.get("allLocations") or [])
    listy = " ".join(f"{x.get('text', '')}\n{x.get('content', '')}" for x in posting.get("lists") or [] if isinstance(x, dict))
    tresc = "\n".join(filter(None, (posting.get("descriptionPlain") or posting.get("description"), listy, posting.get("additionalPlain"))))
    wynik = _wynik("lever", adres, True, posting.get("text"), lok, posting.get("workplaceType"), [], False)
    return {**wynik, "tresc": czysc_html(tresc)}


def zwiad(url: str, http=_http) -> dict | None:
    """Wynik zwiadu z polem `tablica` (konto firmy w adresie systemu) do kontroli firmy, gdy API jej nie podaje."""
    w = _zwiad(url, http)
    if w is not None:
        w["tablica"] = rozpoznaj(url)[1]
    return w


def _zwiad(url: str, http=_http) -> dict | None:
    """Wynik zwiadu dla adresu z czterech systemów; None dla innych; `na_liscie` False = brak ogłoszenia."""
    r = rozpoznaj(url)
    if not r:
        return None
    system, tablica, ident = r
    if system == "ashby":
        k, lista = http(f"https://api.ashbyhq.com/posting-api/job-board/{tablica}")
        na_liscie = None
        if k == 200 and isinstance(lista, dict):
            na_liscie = any(
                j.get("id") == ident and j.get("isListed", True)
                for j in lista.get("jobs", [])
            )
        k, d = http(
            "https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobPosting",
            {
                "operationName": "ApiJobPosting",
                "query": ASHBY_ZAPYTANIE,
                "variables": {
                    "organizationHostedJobsPageName": tablica,
                    "jobPostingId": ident,
                },
            },
        )
        if (
            k != 200
            or not isinstance(d, dict)
            or not (d.get("data") or {}).get("jobPosting")
        ):
            return _wynik(
                system,
                url,
                False if na_liscie is False else None,
                "",
                [],
                "",
                [],
                False,
            )
        return z_ashby(d, url, na_liscie)
    if system == "greenhouse":
        k, d = http(
            f"https://boards-api.greenhouse.io/v1/boards/{tablica}/jobs/{ident}?questions=true"
        )
        if k == 404:
            return _wynik(system, url, False, "", [], "", [], False)
        return (
            z_greenhouse(d, url)
            if k == 200 and isinstance(d, dict)
            else _wynik(system, url, None, "", [], "", [], False)
        )
    if system == "lever":
        eu = ".eu." in str(url).lower()
        k, d = http(f"https://api{'.eu' if eu else ''}.lever.co/v0/postings/{tablica}/{ident}")
        if k == 404 and not eu:  # firma z instancji europejskiej (jak w odsiew-nocny.py)
            k, d = http(f"https://api.eu.lever.co/v0/postings/{tablica}/{ident}")
        if k == 404:
            return _wynik(system, url, False, "", [], "", [], False)
        return (
            z_lever(d, url)
            if k == 200 and isinstance(d, dict)
            else _wynik(system, url, None, "", [], "", [], False)
        )
    k, d = http(
        f"https://apply.workable.com/api/v1/widget/accounts/{tablica}?details=true"
    )
    if k != 200 or not isinstance(d, dict):
        return _wynik(system, url, None, "", [], "", [], False)
    job = next(
        (
            j
            for j in d.get("jobs", [])
            if j.get("shortcode", "").upper() == ident.upper()
        ),
        None,
    )
    if not job:
        return _wynik(system, url, False, "", [], "", [], False, d.get("name", ""))
    loc = job.get("location") or {}
    wynik = _wynik(
        system, url, True, job.get("title"), [loc.get("location_str", "")], loc.get("workplace_type", ""), [], False, d.get("name", ""),
    )
    return {**wynik, "tresc": czysc_html(" ".join(str(job.get(k) or "") for k in ("description", "requirements", "benefits")))}
