"""Working Nomads: zapytanie Elasticsearch bez klucza (oferty z ostatniej doby dla Polski, Europy, EMEA i „Anywhere”)."""

from __future__ import annotations

from czujka.konfiguracja import DOMYSLNE, FILTRY_WSPOLNE
from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, czysty_tekst, data_iso, oferta
from czujka.zrodla.pomoc import bezpiecznie, dodaj, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "en",
    "zdalna": True,
    "pole_podzialu": "job_function",
    "lista_podzialow": "kategorie z wyszukiwarki portalu (agregacja category_name)",
    "opis": "Bierze najnowsze oferty z regionów z ustawień bez frazy; odsiewa wspólny filtr agregatorów. Portal ma tylko oferty zdalne, oferta niesie kategorię.",
}

URL = "https://www.workingnomads.com/jobsapi/_search"
POZIOMY = {"ENTRY_LEVEL": "entry", "MID_LEVEL": "mid-level", "SENIOR_LEVEL": "senior", "EXECUTIVE": "director"}
POLA_ZRODLA = [
    "id", "title", "company", "locations", "location_base", "category_name", "experience_level", "position_type",
    "pub_date", "apply_url", "salary_range", "annual_salary_usd", "description", "tags", "slug",
]  # fmt: skip


def zapytanie(ust=None) -> dict:
    ust = {**DOMYSLNE["workingnomads"], **(ust or {})}
    warunki = []
    if ust["regiony_pobierania"]:
        warunki.append({"terms": {"locations": ust["regiony_pobierania"]}})
    if ust["pomijaj_wygasle"]:
        warunki.append({"term": {"expired": False}})
    godziny = ust["okno_h"]
    okno = f"{godziny // 24}d" if godziny % 24 == 0 else f"{godziny}h"
    warunki.append({"range": {"pub_date": {"gte": f"now-{okno}"}}})
    return {
        "size": ust["limit"],
        "_source": POLA_ZRODLA,
        "query": {"bool": {"must": warunki}},
        "sort": [{"pub_date": "desc"}],
    }  # fmt: skip


def wiersz(j: dict, filtry=None) -> dict:
    brak_regionu = (filtry or {}).get("brak_regionu", FILTRY_WSPOLNE["brak_regionu"])
    lokalizacja = j.get("location_base") or ", ".join(j.get("locations") or []) or (brak_regionu if brak_regionu != "brak" else "")
    opis = czysty_tekst(j.get("description"))
    poziom = POZIOMY.get(j.get("experience_level"), "")
    kategoria = j.get("category_name") or ""
    roczne = j.get("annual_salary_usd")
    o = oferta(
        "workingnomads",
        tytul=j.get("title") or "",
        firma=j.get("company") or "",
        lokalizacja=lokalizacja,
        salary=j.get("salary_range") or (f"{roczne} USD/annual" if roczne else ""),
        seniority=poziom,
        employment_type=j.get("position_type") or "",
        posted=data_iso(j.get("pub_date")),
        url="https://www.workingnomads.com/jobs/" + str(j.get("slug") or j.get("id")),
        job_id="wnomads_" + str(j.get("id")),
        opis=opis,
        job_function=kategoria,
        industry=kategoria,
        kanal_url=j.get("apply_url") or "",
    )
    o["meta"] = meta(poziom, j.get("position_type") or "", None, roczne or None, "annual", opis, [kategoria], lokalizacja)
    return o


def zbierz(k) -> Wynik:
    w = Wynik("workingnomads")
    r = bezpiecznie(w, k.http.json, URL, dane_json=zapytanie(k.ust), naglowki={"User-Agent": AGENT_CZUJKI})
    widziane: set = set()
    for h in ((r or {}).get("hits") or {}).get("hits") or []:
        j = h.get("_source") or {}
        if j.get("title"):
            dodaj(w, wiersz(j, k.ust.get("filtry")), widziane)
    return w
