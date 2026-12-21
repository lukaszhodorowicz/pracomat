"""EU Remote Jobs (euremotejobs.com): lista z AJAX-a WP Job Manager, bez opisów; oferty z ostatnich 48 godzin dla każdej frazy."""

from __future__ import annotations

import datetime as dt
import html
import json
import re
import urllib.parse

from czujka.konfiguracja import DOMYSLNE, FILTRY_WSPOLNE
from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, data_iso, oferta
from czujka.zrodla.pomoc import bezpiecznie, dodaj, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "fraza",
    "jezyk": "en",
    "zdalna": True,
    "pole_podzialu": "job_function",
    "lista_podzialow": "kategorie ze strony głównej euremotejobs.com (Remote jobs by Category)",
    "opis": "Szuka frazami agregatorów (agregatory.frazy) w wyszukiwarce portalu; portal ma tylko oferty zdalne. Oferta niesie kategorię z listy.",
}

URL = "https://euremotejobs.com/jm-ajax/get_listings/"
KRAJE = {
    "remote-jobs-worldwide": "Worldwide", "remote-jobs-europe": "Europe", "remote-jobs-emea": "EMEA",
    "uk": "United Kingdom", "us": "United States", "usa": "United States", "uae": "United Arab Emirates",
}  # fmt: skip
JEDNOSTKI_H = {"min": 1 / 60, "hour": 1, "day": 24, "week": 168, "month": 720, "year": 8760}


def godziny_temu(blok: str) -> float | None:
    m = re.search(r"Posted\s+(\d+|an?|one)\s+(min|hour|day|week|month|year)", blok, re.I)
    if not m:
        return None
    return (int(m.group(1)) if m.group(1).isdigit() else 1) * JEDNOSTKI_H[m.group(2).lower()]


def _czysc(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def wiersz(blok: str, godzin: float, teraz, filtry=None) -> dict | None:
    """Oferta z jednego bloku `<li id="job_listing-…">`; None bez tytułu albo adresu."""
    otwarcie = blok[: blok.index(">") + 1]
    regiony = [KRAJE.get(m, m.replace("-", " ").title()) for m in re.findall(r"job_listing_region-([a-z0-9-]+)", otwarcie)]
    typ = ", ".join(m.replace("-", " ") for m in re.findall(r"job_listing_type-([a-z0-9-]+)", otwarcie))
    kategoria = ", ".join(m.replace("-", " ") for m in re.findall(r"job_listing_category-([a-z0-9-]+)", otwarcie))
    tytul = _czysc((re.search(r'class="job_listing-title"[^>]*>([\s\S]*?)</h3>', blok) or [None, ""])[1])
    firma = _czysc((re.search(r'class="job_listing-company"[^>]*>\s*<strong>([\s\S]*?)</strong>', blok) or [None, ""])[1])
    adres = html.unescape((re.search(r'data-href="([^"]+)"', otwarcie) or [None, ""])[1])
    if not tytul or not adres:
        return None
    brak_regionu = (filtry or {}).get("brak_regionu", FILTRY_WSPOLNE["brak_regionu"])
    lokalizacja = ", ".join(regiony) or (brak_regionu if brak_regionu != "brak" else "")
    posted = (teraz - dt.timedelta(hours=godzin)).isoformat()
    o = oferta(
        "euremotejobs",
        tytul=tytul,
        firma=firma,
        lokalizacja=lokalizacja,
        employment_type=typ,
        posted=data_iso(posted),
        url=adres,
        job_id="eurj_" + re.match(r"\d+", blok).group(0),
        job_function=kategoria,
        industry=kategoria,
    )
    o["meta"] = meta("", typ, None, None, "", "", [kategoria], lokalizacja)
    return o


def zbierz(k) -> Wynik:
    w = Wynik("euremotejobs")
    ust = {**DOMYSLNE["euremotejobs"], **k.ust}
    widziane: set = set()
    for fraza in k.ust["frazy"]:
        for n in range(1, ust["strony_na_fraze"] + 1):
            tresc = bezpiecznie(
                w, k.http.tekst, URL,
                dane="search_keywords=" + urllib.parse.quote(fraza) + f"&per_page={ust['wyniki_na_strone']}&page={n}",
                naglowki={"User-Agent": AGENT_CZUJKI, "Content-Type": "application/x-www-form-urlencoded"},
                odstep_s=float(k.ust.get("odstep_s", 0.5)),
            )  # fmt: skip
            try:
                bloki = str((json.loads(tresc or "{}")).get("html") or "").split('<li id="job_listing-')[1:]
            except ValueError:
                break
            if not bloki:
                break
            stare = 0
            for b in bloki:
                if not re.match(r"\d+", b):
                    continue
                godzin = godziny_temu(b)
                if godzin is None or godzin > k.ust["okno_h"]:
                    if not ust["pomin_promowane_w_liczniku_starych"] or "job_position_featured" not in b[: b.index(">") + 1]:
                        stare += 1
                    continue
                o = wiersz(b, godzin, k.teraz, k.ust.get("filtry"))
                if o:
                    dodaj(w, o, widziane)
            if stare >= ust["prog_starych"]:
                break
        if w.przerwany:
            break
    return w
