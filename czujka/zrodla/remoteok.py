"""RemoteOK (remoteok.com/api): jedna lista najnowszych ofert (element 0 to nota prawna); odsiew robi wspólny filtr agregatorów."""

from __future__ import annotations

from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, data_iso, oferta, widelki
from czujka.zrodla.pomoc import bezpiecznie, dodaj, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "en",
    "zdalna": True,
    "pole_podzialu": "job_function",
    "lista_podzialow": "",
    "opis": "Bierze jedną listę najnowszych ofert bez wyszukiwarki; odsiewa wspólny filtr agregatorów (m.in. słowa wymagane w tytule). Portal ma tylko oferty zdalne, oferta niesie znaczniki.",
}

URL = "https://remoteok.com/api"


def wiersz(j: dict) -> dict:
    tytul = j.get("position") or j.get("title") or ""
    od, do = j.get("salary_min"), j.get("salary_max")
    lokalizacja = j.get("location") or "Worldwide"
    znaczniki = j.get("tags") or []
    o = oferta(
        "remoteok",
        tytul=tytul,
        firma=j.get("company") or "",
        lokalizacja=lokalizacja,
        salary=widelki(od, do, "USD", "annual"),
        posted=data_iso(j.get("date")),
        url=j.get("url") or "",
        job_id="remoteok_" + str(j.get("id")),
        opis=j.get("description") or "",
        job_function=znaczniki,
        industry=znaczniki[:3],
    )
    o["meta"] = meta("", "", od, do, "annual", (j.get("description") or "") + " " + " ".join(znaczniki), znaczniki, lokalizacja)
    return o


def zbierz(k) -> Wynik:
    w = Wynik("remoteok")
    surowe = bezpiecznie(w, k.http.json, URL, naglowki={"User-Agent": AGENT_CZUJKI})
    widziane: set = set()
    if isinstance(surowe, list):
        for j in surowe:
            if not isinstance(j, dict) or not j.get("id"):
                continue
            dodaj(w, wiersz(j), widziane)
    return w
