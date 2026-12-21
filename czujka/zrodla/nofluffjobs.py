"""NoFluffJobs: oferty z polskiej wyszukiwarki (POST), deduplikowane po identyfikatorze wpisu."""

from __future__ import annotations

from urllib.parse import quote

from czujka.konfiguracja import DOMYSLNE
from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, data_iso, do_ms, js_str, oferta
from czujka.zrodla.pomoc import bezpiecznie, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "en, pl",
    "zdalna": False,
    "pole_podzialu": "job_function",
    "lista_podzialow": "lista kategorii ze strony głównej (nofluffjobs.com/pl)",
    "opis": "Bierze najnowsze oferty z wyszukiwarki bez frazy (zawężone regionami z ustawień); odsiewa wspólny filtr agregatorów. Oferta niesie kategorię portalu.",
}

URL = "https://nofluffjobs.com/api/search/posting?page={n}&limit=50&salaryCurrency=PLN&salaryPeriod=month"


def wiersz(j: dict) -> dict:
    sal = j.get("salary") or {}
    od, do = sal.get("from"), sal.get("to")
    waluta = str(sal.get("currency") or "").upper()
    typ = sal.get("type") or ""
    poziomy = [str(s) for s in j.get("seniority") or []]
    kategorie = [x for x in (j.get("category"), j.get("technology")) if x]
    miejsce = j.get('location') or {}
    miasta = ', '.join(dict.fromkeys(p['city'] for p in miejsce.get('places') or [] if p.get('city')))
    salary = f"{js_str(od)}-{js_str(do)} {waluta}/month ({typ})" if (od or do) else ""
    o = oferta(
        "nofluffjobs",
        tytul=j.get("title") or "",
        firma=j.get("name") or "",
        lokalizacja=miasta,
        work_mode=miejsce.get('type') or '',
        salary=salary,
        seniority=poziomy,
        employment_type=typ,
        posted=data_iso(j.get("posted")),
        url=f"https://nofluffjobs.com/pl/job/{j.get('url')}",
        job_id="nofluff_" + str(j.get("url")),
        job_function=j.get("category") or "",
        industry=j.get("technology") or "",
    )
    o["meta"] = meta(poziomy, typ, od, do, "month", "", kategorie, 'Poland')
    return o


def zbierz(k) -> Wynik:
    w = Wynik("nofluffjobs")
    regiony = k.ust.get("regiony_pobierania", DOMYSLNE["nofluffjobs"]["regiony_pobierania"])
    prog = k.prog_ms(k.ust["okno_h"])
    wybrane: dict = {}
    puste_z_rzedu = 0
    for n in range(1, int(k.ust["max_stron"]) + 1):
        adres = URL.format(n=n)
        if regiony:
            adres += "&" + "&".join(f"region={quote(region)}" for region in regiony)
        r = bezpiecznie(
            w, k.http.json, adres, dane_json={"rawSearch": "", "pageSize": 50, "page": n},
            naglowki={"User-Agent": AGENT_CZUJKI},
        )  # fmt: skip
        posty = (r or {}).get("postings") or []
        if not posty:
            break
        swieze = 0
        for j in posty:
            if regiony and not set(regiony).intersection(j.get("regions") or []):
                continue
            ms = do_ms(j.get("posted"))
            if ms is not None and ms >= prog:
                swieze += 1
            if ms is not None and ms < prog:
                continue
            klucz = j.get('url') or j.get('id')
            if klucz and klucz not in wybrane:
                wybrane[klucz] = wiersz(j)
        puste_z_rzedu = puste_z_rzedu + 1 if swieze == 0 else 0
        if puste_z_rzedu >= 2 and n >= 6:
            break
    for o in wybrane.values():
        w.oferty.append(o)
        w.pobrane += 1
    return w
