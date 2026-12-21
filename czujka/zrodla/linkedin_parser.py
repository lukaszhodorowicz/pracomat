"""Parsery stron LinkedIna (gościnny endpoint, bez logowania): lista kart i strona jednego ogłoszenia.

Przeniesione 1:1 z `bin/linkedin-api.py`. Lista: `urn:li:jobPosting:<id>`, tytuł, firma, miejsce, data, widełki. Strona
ogłoszenia: opis, cztery pola opisowe (seniority, typ zatrudnienia, funkcja, branża), liczba aplikujących. „Be among the
first 25 applicants” to zaproszenie, nie licznik, więc liczba idzie do pola tylko z napisu „N applicants”.
"""

from __future__ import annotations

import html
import re

from czujka.oferta import czysty_tekst
from automat import slad


def parsuj_liste(tresc: str) -> list:
    """HTML listingu → karty: job_id, job_url, tytul, firma, miejsce, data, widelki."""
    karty = []
    for blok in re.split(r"<li>", tresc)[1:]:
        m = re.search(r"urn:li:jobPosting:(\d+)", blok)
        if not m:
            continue
        k = {"job_id": m.group(1)}
        u = re.search(r'class="base-card__full-link"[^>]*href="([^"]+)"', blok)
        k["job_url"] = (
            html.unescape(u.group(1)).split("?")[0] if u else f"https://www.linkedin.com/jobs/view/{k['job_id']}"
        )
        for nazwa, wzorzec in (
            ("tytul", r'class="base-search-card__title[^"]*"[^>]*>(.*?)</h3>'),
            ("firma", r'class="base-search-card__subtitle[^"]*"[^>]*>(.*?)</h4>'),
            ("miejsce", r'class="job-search-card__location[^"]*"[^>]*>(.*?)</span>'),
            ("widelki", r'class="job-search-card__salary-info[^"]*"[^>]*>(.*?)</span>'),
        ):
            t = re.search(wzorzec, blok, re.S)
            k[nazwa] = czysty_tekst(t.group(1)) if t else ""
        d = re.search(r'<time[^>]*datetime="(\d{4}-\d{2}-\d{2})"', blok)
        k["data"] = d.group(1) if d else ""
        karty.append(k)
    return karty


@slad.wezel('Czujka: parser strony ogłoszenia')
def parsuj_oferte(tresc: str) -> dict:
    """HTML strony ogłoszenia → opis, seniority, typ_zatrudnienia, funkcja, branza, aplikujacy, posted_wzgledny."""
    o = {
        "opis": "", "seniority": "", "typ_zatrudnienia": "", "funkcja": "", "branza": "", "aplikujacy": "",
        "posted_wzgledny": "", "work_mode": "",
    }  # fmt: skip
    m = re.search(r'class="show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>', tresc, re.S)
    if m:
        o["opis"] = czysty_tekst(m.group(1))
    for kryt in re.findall(r"description__job-criteria-item[^>]*>(.*?)</li>", tresc, re.S):
        h = re.search(r"<h3[^>]*>(.*?)</h3>", kryt, re.S)
        v = re.search(r'description__job-criteria-text[^"]*"[^>]*>(.*?)</span>', kryt, re.S)
        if not (h and v):
            continue
        naglowek, wartosc = czysty_tekst(h.group(1)).lower(), czysty_tekst(v.group(1))
        if naglowek in ("workplace type", "work arrangement", "work mode", "tryb pracy"):
            o["work_mode"] = wartosc
            continue
        for slowo, pole in (("seniority", "seniority"), ("employment", "typ_zatrudnienia"), ("function", "funkcja"), ("industr", "branza")):
            if slowo in naglowek:
                o[pole] = wartosc
                break
    a = re.search(r"num-applicants__caption[^>]*>(.*?)</", tresc, re.S)
    if a:
        liczba = re.match(r"^(\d+)\s+applicants?$", czysty_tekst(a.group(1)), re.I)
        o["aplikujacy"] = liczba.group(1) if liczba else ""
    p = re.search(r'posted-time-ago__text[^"]*"[^>]*>(.*?)</span>', tresc, re.S)
    if p:
        o["posted_wzgledny"] = czysty_tekst(p.group(1))
    return o


def sciana_logowania(adres: str, tresc: str) -> bool:
    """Authwall wraca czasem jako 200: wykrywany po adresie i początku treści."""
    return "authwall" in adres or "authwall" in tresc[:2000]
