"""justjoin.it: oferty od najnowszych z API kandydata (`/api/candidate-api/offers`); wspólny silnik z rocketjobs.pl.

Stare `api.<portal>/v2/user-panel/offers` zwraca 404 od listopada 2026. Nowe API stronicuje kursorem: `from` to numer
pierwszej oferty, `meta.next.cursor` podaje następny. Kwoty bierzemy z pierwszej umowy w walucie oryginalnej
(`currencySource = original`), w jednostce oferty (`fromPerUnit`); `from` w nowym API to przeliczenie na miesiąc.
"""

from __future__ import annotations

import re

from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, data_iso, do_ms, oferta, widelki
from czujka.zrodla.pomoc import bezpiecznie, dodaj, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "en, pl",
    "zdalna": False,
    "pole_podzialu": "job_function",
    "lista_podzialow": "lista kategorii ze strony głównej (justjoin.it)",
    "opis": "Bierze najnowsze oferty z API kandydata bez frazy; odsiewa wspólny filtr agregatorów. Oferta niesie kategorię portalu.",
}

NA_STRONE = 100
PARAMETRY = {
    "sortBy": "publishedAt",
    "orderBy": "descending",
    "itemsCount": NA_STRONE,
}
# API podaje 7 cyfr ułamka sekundy; Python przed 3.11 czyta najwyżej 6.
ULAMEK = re.compile(r"(\.\d{6})\d+")


def data(p) -> str:
    """Data publikacji z ułamkiem sekundy przyciętym do 6 cyfr (czytelna dla `do_ms` na każdej wersji Pythona)."""
    return ULAMEK.sub(r"\1", str(p or ""))


def umowa(j: dict) -> dict:
    """Pierwsza umowa w walucie oryginalnej; bez niej pierwsza z listy (API dokłada przeliczenia na USD, EUR, CHF, GBP)."""
    umowy = [e for e in (j.get("employmentTypes") or []) if e]
    return next(
        (e for e in umowy if e.get("currencySource") == "original"),
        umowy[0] if umowy else {},
    )


def kwota(e: dict, pole: str):
    """Kwota w jednostce oferty (`fromPerUnit`), a gdy jej brak `from`; ułamek z przeliczenia zaokrąglony do groszy."""
    v = e.get(f"{pole}PerUnit")
    v = e.get(pole) if v is None else v
    return round(v, 2) if isinstance(v, float) else v


def wiersz(portal: str, adres_oferty: str, j: dict) -> dict:
    e0 = umowa(j)
    od, do = kwota(e0, "from"), kwota(e0, "to")
    waluta, jednostka = str(e0.get("currency") or "").upper(), str(e0.get("unit") or "").lower()
    poziom = j.get("experienceLevel") or ""
    typ = " / ".join(x for x in (e0.get("type"), j.get("workingTime")) if x)
    miasto = j.get('city') or ''
    o = oferta(
        portal,
        tytul=j.get("title") or "",
        firma=j.get("companyName") or "",
        lokalizacja=miasto,
        work_mode=j.get('workplaceType') or '',
        salary=widelki(od, do, waluta, jednostka),
        seniority=poziom,
        employment_type=typ,
        posted=data_iso(data(j.get("publishedAt"))),
        url=adres_oferty.replace("{slug}", str(j.get("slug"))),
        job_id=f"{portal}_{j.get('guid')}",
        job_function=str((j.get("category") or {}).get("key") or ""),
        industry=j.get("city") or "",
    )
    o["meta"] = meta([poziom] if poziom else [], typ, od, do, jednostka, "", [], j.get('country') or '')
    return o


def silnik(k, portal: str, host: str, adres_oferty: str, max_stron: int, okno_h: int) -> Wynik:
    """Strony po 100 ofert aż do pierwszej starszej niż okno, pustej albo bez kursora; błąd strony kończy zbieranie bez wyjątku."""
    w = Wynik(portal)
    prog = k.prog_ms(okno_h)
    widziane: set = set()
    adres = f"https://{host}/api/candidate-api/offers"
    kursor = 0
    for _ in range(max_stron):
        r = bezpiecznie(
            w, k.http.json, adres,
            parametry={**PARAMETRY, "from": kursor},
            naglowki={"User-Agent": AGENT_CZUJKI},
        )  # fmt: skip
        dane = (r or {}).get("data") or []
        if not dane:
            break
        for j in dane:
            ms = do_ms(data(j.get("publishedAt")))
            if ms is not None and ms < prog:
                return w
            dodaj(w, wiersz(portal, adres_oferty, j), widziane)
        kursor = ((r.get("meta") or {}).get("next") or {}).get("cursor")
        if kursor is None:
            break
    return w


def zbierz(k) -> Wynik:
    return silnik(k, "justjoin", "justjoin.it", "https://justjoin.it/job-offer/{slug}", int(k.ust["max_stron"]), k.ust["okno_h"])
