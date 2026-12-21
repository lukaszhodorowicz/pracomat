"""Techniczny odczyt pól trybu pracy i odizolowanej treści ogłoszenia ze strony pracodawcy.

Kolejność bez zbędnych pobrań: dane już pobrane przez zwiad (`zwiad_api`: pole `tryb` i treść `tresc`, HTML
strony z potwierdzania adresu), potem jedna odpowiedź publicznego API systemu, gdy zwiad go nie czytał (Workday
`/wday/cxs/…`, Workable `/api/v2/accounts/…`, Lever, Greenhouse, SmartRecruiters), potem jedno pobranie strony,
gdy nie ma jeszcze żadnej treści. Strona bez treści tego ogłoszenia po izolacji (pusta aplikacja JS, sama nakładka
przeglądarki) idzie przez Crawl4AI najwyżej raz (renderowany HTML, izolowany tak samo). Wynik to listy pól i treści w kolejności pierwszeństwa; decyzji ofertowych nie podejmuje.
"""

from __future__ import annotations

import gzip
import html as html_mod
import json
import re
import urllib.error
import urllib.request

from automat.tryb_strony_html import strona_pusta, utnij_inne_oferty, wyczysc_surowe, wyizoluj_tekst_html
from automat.tryb_strony_json import opis_ogloszenia, pole_trybu
from automat.zwiad_api import RX_META_TRYBU
from odsiew.oferta_format import czysc_html

__all__ = ["pobierz_dane_strony", "pobierz_http", "wyczysc_surowe", "wyizoluj_tekst_html"]

UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/142 Safari/537.36",
    "Accept-Language": "en,pl;q=0.8",
}
LIMIT_HTTP_S = 25
KODY_BRAKU = (404, 410)  # strony nie ma: Crawl4AI też jej nie pokaże

_RX_WORKDAY = re.compile(
    r"^https?://([^./]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/job/(.+?)(?:/apply.*)?(?:\?.*)?(?:#.*)?$",
    re.I,
)
_RX_WORKABLE = re.compile(r"^https?://apply\.workable\.com/(?!j/)([^/?#]+)/j/([A-Z0-9]+)", re.I)
_RX_WORKABLE_KROTKI = re.compile(r"^https?://apply\.workable\.com/j/([A-Z0-9]+)", re.I)
_RX_LEVER = re.compile(r"^https?://jobs\.(eu\.)?lever\.co/([^/?#]+)/([0-9a-f-]{36})", re.I)
_RX_GREENHOUSE = re.compile(r"^https?://(?:job-)?boards(?:\.eu)?\.greenhouse\.io/([^/?#]+)/jobs/(\d+)", re.I)
_RX_SMARTRECRUITERS = re.compile(r"^https?://(?:jobs|careers)\.smartrecruiters\.com/([^/?#]+)/([^/?#-]+)", re.I)
_SYSTEM_ADRESU = (("lever", _RX_LEVER), ("greenhouse", _RX_GREENHOUSE), ("workable", _RX_WORKABLE))


def pobierz_http(url: str, naglowki: dict | None = None, timeout: int = LIMIT_HTTP_S) -> tuple[int, str, str]:
    """(kod HTTP, treść UTF-8, adres końcowy); nigdy nie rzuca (błąd sieci daje kod 0)."""
    try:
        req = urllib.request.Request(url, headers={**UA, **(naglowki or {})})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            surowe = r.read()
            if surowe[:2] == b"\x1f\x8b":
                surowe = gzip.decompress(surowe)
            return r.status, surowe.decode("utf-8", "replace"), r.url
    except urllib.error.HTTPError as e:
        return e.code, "", url
    except Exception:  # noqa: BLE001 — błąd sieci nie przerywa kroku
        return 0, "", url


class _Odczyt:
    """Zebrane pola i treści jednej strony oraz liczba zapytań sieciowych."""

    def __init__(self, url: str, pobierz):
        self.url, self._pobierz = url, pobierz
        self.pola: list[tuple[str, str]] = []
        self.teksty: list[str] = []
        self.zapytania = 0
        self.ostatni_kod = 0
        self.blad = ""
        self.uzyto_crawl4ai = False

    def pole(self, wartosc, nazwa: str) -> None:
        w = str(wartosc or "").strip()
        if w and (w, nazwa) not in self.pola:
            self.pola.append((w, nazwa))

    def tekst(self, tekst: str) -> None:
        t = utnij_inne_oferty(tekst or "")
        if t and t not in self.teksty:
            self.teksty.append(t)

    def pobierz(self, url: str, naglowki: dict | None = None) -> tuple[int, str, str]:
        self.zapytania += 1
        try:
            kod, tresc, koncowy = self._pobierz(url, naglowki) if naglowki else self._pobierz(url)
        except Exception as e:  # noqa: BLE001 — błąd sieci nie przerywa kroku
            kod, tresc, koncowy = 0, "", url
            self.blad = self.blad or type(e).__name__
        self.ostatni_kod = kod
        if kod != 200:
            self.blad = self.blad or f"http_{kod}"
        return kod, tresc or "", koncowy or url

    def json(self, url: str) -> dict | None:
        kod, tresc, _ = self.pobierz(url, {"Accept": "application/json"})
        try:
            dane = json.loads(tresc) if kod == 200 and tresc else None
        except ValueError:
            return None
        return dane if isinstance(dane, dict) else None

    def html(self, kod_html: str, tytuly) -> None:
        # Workday wpisuje w JSON-LD „TELECOMMUTE” także przy „Partially Remote”: tam liczy się tylko `remoteType` z API.
        if not _RX_WORKDAY.match(self.url):
            self.pole(*pole_trybu(kod_html, tytuly))
        self.tekst(opis_ogloszenia(kod_html, tytuly))
        self.tekst(wyizoluj_tekst_html(kod_html, tytuly))


def _z_api(o: _Odczyt, url: str) -> bool:
    """Jedno zapytanie do publicznego API znanego systemu; True, gdy adres należy do takiego systemu."""
    if m := _RX_WORKDAY.match(url):
        info = (o.json(f"https://{m[1]}.{m[2]}.myworkdayjobs.com/wday/cxs/{m[1]}/{m[3]}/job/{m[4]}") or {}).get("jobPostingInfo")
        if isinstance(info, dict):
            o.pole(info.get("remoteType"), "remoteType")
            o.tekst(czysc_html(info.get("jobDescription") or ""))
        return True
    if m := _RX_WORKABLE.match(url):
        if j := o.json(f"https://apply.workable.com/api/v2/accounts/{m[1]}/jobs/{m[2]}"):
            o.pole(j.get("workplace") or ("remote" if j.get("remote") is True else ""), "workplace")
            o.tekst(czysc_html(" ".join(str(j.get(k) or "") for k in ("description", "requirements", "benefits"))))
        return True
    if m := _RX_LEVER.match(url):
        j = o.json(f"https://api.{m[1] or ''}lever.co/v0/postings/{m[2]}/{m[3]}")
        if j is None and not m[1] and o.ostatni_kod == 404:  # firma z instancji europejskiej (jak w zwiad_api)
            j = o.json(f"https://api.eu.lever.co/v0/postings/{m[2]}/{m[3]}")
        if j:
            listy = " ".join(f"{x.get('text', '')} {x.get('content', '')}" for x in (j.get("lists") or []) if isinstance(x, dict))
            o.pole(j.get("workplaceType"), "workplaceType")
            o.tekst(czysc_html(" ".join(filter(None, (j.get("descriptionPlain") or j.get("description"), listy, j.get("additionalPlain"))))))
        return True
    if m := _RX_GREENHOUSE.match(url):
        if j := o.json(f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}"):
            for meta in j.get("metadata") or ():
                if isinstance(meta, dict) and RX_META_TRYBU.search(str(meta.get("name") or "")):
                    v = meta.get("value")
                    o.pole(", ".join(map(str, v)) if isinstance(v, list) else v, "metadata")
            o.tekst(czysc_html(html_mod.unescape(str(j.get("content") or ""))))
        return True
    if m := _RX_SMARTRECRUITERS.match(url):
        if j := o.json(f"https://api.smartrecruiters.com/v1/companies/{m[1]}/postings/{m[2]}"):
            lok = j.get("location") if isinstance(j.get("location"), dict) else {}
            o.pole(j.get("workplaceType") or ("hybrid" if lok.get("hybrid") is True else ("remote" if lok.get("remote") is True else "")),
                   "workplaceType")
            sek = (j.get("jobAd") or {}).get("sections") or {}
            o.tekst(czysc_html(" ".join(str((sek.get(k) or {}).get("text") or "") for k in ("jobDescription", "qualifications", "additionalInformation"))))
        return True
    return False


def _zwiad_przeczytal(zw: dict, url: str) -> bool:
    """Czy zwiad pobrał już odpowiedź API tego systemu dla tego ogłoszenia (wtedy jej nie powtarzamy).

    Wykaz Workable (`/api/v1/widget/…`) bez pola trybu to inna odpowiedź niż ogłoszenie z `/api/v2/…` z polem `workplace`."""
    system = str(zw.get("system") or "")
    if system == "workable" and not zw.get("tryb"):
        return False
    return bool(zw.get("na_liscie") is not False and any(s == system and rx.match(url) for s, rx in _SYSTEM_ADRESU)
                and (zw.get("tresc") or zw.get("tryb") or zw.get("na_liscie")))


def pobierz_dane_strony(
    url: str,
    *,
    html: str = "",
    zwiad_api_dane: dict | None = None,
    tytuly=(),
    pobierz_fn=None,
    crawl4ai_fn=None,
    pole_rozstrzyga=None,
    tekst_ma_tryb=None,
) -> dict:
    """{adres, pola, teksty, zapytania, uzyto_crawl4ai, blad}: pola i treści tego ogłoszenia bez drugiego pobrania.

    `pole_rozstrzyga(wartość)` mówi, czy pole daje jeden tryb (mapa z panelu); wtedy nic więcej nie pobieramy.
    `tekst_ma_tryb(tekst)` mówi, czy sito znajduje w tekście słowa trybu. Crawl4AI rusza raz, gdy pole nie
    rozstrzyga, teksty słów trybu nie mają, a w HTML strony po izolacji nie ma widocznej treści tego ogłoszenia
    (strona niepobrana, pusta aplikacja JS, same znaki, nakładka o nieobsługiwanej przeglądarce)."""
    tytuly = tuple(t for t in ((tytuly,) if isinstance(tytuly, str) else tytuly) if t)
    o = _Odczyt(url, pobierz_http if pobierz_fn is None else pobierz_fn)
    rozstrzyga = (lambda: any(pole_rozstrzyga(w) for w, _ in o.pola)) if pole_rozstrzyga else (lambda: bool(o.pola))
    zw = zwiad_api_dane if isinstance(zwiad_api_dane, dict) else {}
    o.pole(zw.get("tryb"), "zwiad_api")
    o.tekst(czysc_html(str(zw.get("tresc") or "")))
    if html:
        o.html(html, tytuly)
    if not _zwiad_przeczytal(zw, url) and not rozstrzyga():
        _z_api(o, url)
    kod_html = html
    if not kod_html and not o.teksty and not rozstrzyga():
        kod, kod_html, koncowy = o.pobierz(url)
        if kod == 200 and koncowy != url and _z_api(o, koncowy):
            pass
        elif kod == 200 and (m := _RX_WORKABLE_KROTKI.match(url)) and (
            pelny := re.search(rf"https?://apply\.workable\.com/(?!j/)[^/\"'\s]+/j/{m[1]}", kod_html or "", re.I)
        ):
            _z_api(o, pelny.group(0))
        if kod_html:
            o.html(kod_html, tytuly)
        if kod in KODY_BRAKU:
            return _wynik(o)
    ma_tryb = tekst_ma_tryb or (lambda _t: False)
    if not rozstrzyga() and not any(ma_tryb(t) for t in o.teksty) and crawl4ai_fn is not None and strona_pusta(kod_html, tytuly):
        o.uzyto_crawl4ai = True
        try:
            wyrenderowany = str(crawl4ai_fn(url) or "")
        except Exception as e:  # noqa: BLE001 — błąd usługi nie przerywa kroku
            wyrenderowany, o.blad = "", o.blad or type(e).__name__
        if "<" in wyrenderowany and ">" in wyrenderowany:
            o.html(wyrenderowany, tytuly)
    return _wynik(o)


def _wynik(o: _Odczyt) -> dict:
    pole, nazwa = o.pola[0] if o.pola else ("", "")
    return {
        "adres": o.url, "pola": list(o.pola), "teksty": list(o.teksty), "pole": pole, "pole_nazwa": nazwa,
        "tekst": o.teksty[0] if o.teksty else "", "zapytania": o.zapytania, "uzyto_crawl4ai": o.uzyto_crawl4ai,
        "blad": o.blad,
    }
