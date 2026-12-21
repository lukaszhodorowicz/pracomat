"""Jobicy (jobicy.com): publiczne API ofert zdalnych; jedno zapytanie na frazę (znacznik `tag`), do 50 ofert."""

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
    "lista_podzialow": "lista branż z API (?get=industries)",
    "opis": "Szuka frazami agregatorów (agregatory.frazy) jako znacznikiem w API; portal ma tylko oferty zdalne. Oferta niesie branżę.",
}

URL = "https://jobicy.com/api/v2/remote-jobs"


def _tekst(x) -> str:
    return ", ".join(map(str, x)) if isinstance(x, list) else str(x or "")


def wiersz(j: dict, filtry=None) -> dict:
    od, do = j.get("annualSalaryMin"), j.get("annualSalaryMax")
    waluta = j.get("salaryCurrency") or ""
    brak_regionu = (filtry or {}).get("brak_regionu", FILTRY_WSPOLNE["brak_regionu"])
    lokalizacja = _tekst(j.get("jobGeo")) or (brak_regionu if brak_regionu != "brak" else "")
    poziom, typ = _tekst(j.get("jobLevel")), _tekst(j.get("jobType"))
    branza = _tekst(j.get("jobIndustry"))
    o = oferta(
        "jobicy",
        tytul=j.get("jobTitle") or "",
        firma=j.get("companyName") or "",
        lokalizacja=lokalizacja,
        salary=widelki(od, do, waluta, "annual"),
        seniority=poziom,
        employment_type=typ,
        posted=data_iso(j.get("pubDate")),
        url=j.get("url") or "",
        job_id="jobicy_" + str(j.get("id")),
        opis=j.get("jobDescription") or "",
        job_function=branza,
        industry=branza,
    )
    o["meta"] = meta(poziom, typ, od, do, "annual", j.get("jobDescription") or "", [branza], lokalizacja)
    return o


def zbierz(k) -> Wynik:
    w = Wynik("jobicy")
    widziane: set = set()
    for fraza in k.ust["frazy"]:
        r = bezpiecznie(w, k.http.json, URL, parametry={"count": k.ust.get("wyniki_na_fraze", DOMYSLNE["jobicy"]["wyniki_na_fraze"]), "tag": fraza}, naglowki={"User-Agent": AGENT_CZUJKI})
        for j in (r or {}).get("jobs") or []:
            dodaj(w, wiersz(j, k.ust.get("filtry")), widziane)
        if w.przerwany:
            break
    return w
