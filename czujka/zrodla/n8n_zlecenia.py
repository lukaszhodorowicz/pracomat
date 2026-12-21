"""Zlecenia ze społeczności n8n (kategoria „Jobs” na community.n8n.io): wątki „szukam wykonawcy”, bez ofert „for hire”.

Cała kategoria jest w profilu, więc ten portal omija wspólny filtr agregatorów (oferta bez `meta`); listy słów
(`zlecenia_szuka`, `zlecenia_oferuje`, `wykluczone_systemy` i filtr tytułu) pochodzą z ustawień źródła.
"""

from __future__ import annotations

from czujka.filtry import wykluczony_tytul
from czujka.http import AGENT_CZUJKI
from czujka.konfiguracja import filtry_portalu
from czujka.oferta import Wynik, data_iso, do_ms, oferta
from czujka.slownik import zapamietaj
from czujka.tytuly import wzorzec_slow
from czujka.zrodla.pomoc import bezpiecznie, dodaj

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "en",
    "zdalna": False,
    "pole_podzialu": "job_function",
    "lista_podzialow": "",
    "opis": "Czyta całą kategorię Jobs społeczności n8n bez filtra pracy zdalnej; odsiewa słowa zleceń z ustawień źródła. Wątek niesie znaczniki.",
}

URL = "https://community.n8n.io/c/jobs/13.json"


def wiersz(t: dict) -> dict:
    tagi = [x.get("name", "") if isinstance(x, dict) else str(x) for x in t.get("tags") or []]
    return oferta(
        "n8n_zlecenia",
        tytul="[ZLECENIE n8n] " + (t.get("title") or ""),
        firma="n8n community",
        lokalizacja="Remote",
        employment_type="freelance / kontrakt",
        posted=data_iso(t.get("created_at")),
        url=f"https://community.n8n.io/t/{t.get('slug')}/{t.get('id')}",
        job_id=f"n8njobs_{t.get('id')}",
        job_function=tagi,
        industry="n8n / automatyzacja",
    )


def zbierz(k) -> Wynik:
    w = Wynik("n8n_zlecenia")
    filtry = k.ust.get("filtry") or filtry_portalu("n8n_zlecenia")
    szuka = wzorzec_slow(filtry.get("zlecenia_szuka"))
    oferuje = wzorzec_slow(filtry.get("zlecenia_oferuje"))
    prog = k.prog_ms(k.ust["okno_h"])
    r = bezpiecznie(w, k.http.json, URL, naglowki={"User-Agent": AGENT_CZUJKI})
    widziane: set = set()
    for t in ((r or {}).get("topic_list") or {}).get("topics") or []:
        tytul = t.get("title") or ""
        zapamietaj(w, wiersz(t))  # słownik portali: cała kategoria, przed odsiewem słów zleceń
        if (oferuje and oferuje.search(tytul)) or (szuka and not szuka.search(tytul)):
            continue
        ms = do_ms(t.get("created_at"))
        if (ms is not None and ms < prog) or wykluczony_tytul(tytul, filtry):
            continue
        dodaj(w, wiersz(t), widziane)
    return w
