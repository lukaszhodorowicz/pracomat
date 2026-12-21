"""Himalayas (himalayas.app): publiczne API wyszukiwania; jedno zapytanie na frazę, z pełnym opisem."""

from __future__ import annotations

from czujka.konfiguracja import DOMYSLNE, FILTRY_WSPOLNE
from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, data_iso, oferta, widelki
from czujka.zrodla.pomoc import bezpiecznie, dodaj, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "fraza",
    "jezyk": "en",
    "zdalna": True,
    "pole_podzialu": "job_function",
    "pole_nadrzedne": "industry",
    "lista_podzialow": "",
    "opis": "Szuka frazami agregatorów (agregatory.frazy) w publicznym API; portal ma tylko oferty zdalne. Oferta niesie kategorie i kategorie nadrzędne (parentCategories). Pełnej listy kategorii portal nie udostępnia: mapa stron sitemap-jobs-skills-categories miesza kategorie z umiejętnościami bez rozróżnienia, a API nie ma listy, więc podziały pochodzą tylko z ofert.",
}

URL = "https://himalayas.app/jobs/api/search"


def _lista(x) -> list:
    return list(x) if isinstance(x, list) else ([x] if x else [])


def wiersz(j: dict, filtry=None) -> dict:
    """Oferta z jednego rekordu API (mapowanie 1:1 z węzła n8n)."""
    brak_regionu = (filtry or {}).get("brak_regionu", FILTRY_WSPOLNE["brak_regionu"])
    lokalizacja = ", ".join(_lista(j.get("locationRestrictions"))) or (brak_regionu if brak_regionu != "brak" else "")
    od, do, waluta = j.get("minSalary"), j.get("maxSalary"), j.get("currency") or ""
    okres = j.get("salaryPeriod") or "annual"
    poziom = j.get("seniority")
    o = oferta(
        "himalayas",
        tytul=j.get("title") or "",
        firma=j.get("companyName") or "",
        lokalizacja=lokalizacja,
        salary=widelki(od, do, waluta, okres),
        seniority=_lista(poziom) if isinstance(poziom, list) else (poziom or ""),
        employment_type=j.get("employmentType") or "",
        posted=data_iso(j.get("pubDate")),
        url=j.get("applicationLink") or "",
        job_id="himalayas_" + str(j.get("guid")),
        opis=j.get("description") or "",
        job_function=_lista(j.get("categories")),
        industry=_lista(j.get("parentCategories")),
    )
    o["meta"] = meta(
        poziom, j.get("employmentType") or "", od, do, okres, j.get("description") or "",
        j.get("categories") or [], lokalizacja,
    )  # fmt: skip
    return o


def zbierz(k) -> Wynik:
    w = Wynik("himalayas")
    widziane: set = set()
    for fraza in k.ust["frazy"]:
        r = bezpiecznie(w, k.http.json, URL, parametry={"q": fraza, "limit": k.ust.get("wyniki_na_fraze", DOMYSLNE["himalayas"]["wyniki_na_fraze"])}, naglowki={"User-Agent": AGENT_CZUJKI})
        for j in (r or {}).get("jobs") or []:
            dodaj(w, wiersz(j, k.ust.get("filtry")), widziane)
        if w.przerwany:
            break
    return w
