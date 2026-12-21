"""pracuj.pl przez własne API listingu (host massachusetts.pracuj.pl): bez logowania i bez bramki antybotowej.

Przeniesione z węzłów n8n „Zapytania pracuj.pl”, „Normalizuj pracuj” i „Filtruj nowe pracuj” oraz `bin/pracuj-api.py`.
Nagłówki `x-app-name` i `x-app-version` są obowiązkowe (bez nich host odpowiada 404).
Tryb pracy rozstrzyga odsiew z treści ogłoszenia. Opis z API jest ucięty
(~250 znaków), pełną treść dociąga osobne narzędzie. Oferta nie ma numeru: `job_id` zostaje pusty, kluczem jest adres
(tabela 624). Listing zwraca najnowsze pierwsze, więc stronicowanie kończy się, gdy strona nie ma już świeżych ofert.
"""

from __future__ import annotations

import datetime as dt
import urllib.parse

from czujka.http import AGENT
from czujka.konfiguracja import filtry_portalu
from czujka.slad_etapu import karta
from czujka.oferta import Wynik, oferta
from czujka.slownik import zapamietaj
from czujka.tytuly import firma_zablokowana, firmy_z_listy, powod_tytulu
from czujka.zrodla.pomoc import bezpiecznie

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "fraza",
    "jezyk": "pl",
    "zdalna": False,
    "pole_podzialu": "",
    "lista_podzialow": "słownik kategorii ze strony wyszukiwarki (www.pracuj.pl/praca)",
    "opis": "Szuka frazami z Ustawień (portale.pracuj.frazy) w API listingu; tryb pracy rozstrzyga odsiew z treści ogłoszenia. Oferty z listingu nie niosą kategorii.",
}

API = "https://massachusetts.pracuj.pl/jobOffers/listing/grouped"
NA_STRONE = 100


def naglowki(fraza: str) -> dict:
    return {
        "User-Agent": AGENT,
        "Accept": "application/json, text/plain, */*",
        "x-app-name": "pracujowapatrycja-listing-tech",
        "x-app-version": "4.1.1",
        "Origin": "https://www.pracuj.pl",
        "Referer": "https://www.pracuj.pl/praca/" + urllib.parse.quote(fraza) + ";kw",
    }


def _lista(x) -> str:
    return ", ".join(map(str, x)) if isinstance(x, list) else str(x or "")


def oferty_z_grupy(g: dict) -> list:
    """Grupa ogłoszeń (ta sama rola w kilku miastach) rozbita na osobne oferty, każda z własnym adresem."""
    wynik = []
    for m in g.get("offers") or [{}]:
        o = oferta(
            "pracuj",
            tytul=g.get("jobTitle") or "",
            firma=g.get("companyName") or "",
            lokalizacja="Cała Polska" if m.get("isWholePoland") else m.get("displayWorkplace") or "",
            salary=g.get("salaryDisplayText") or "",
            seniority=_lista(g.get("positionLevels")),
            employment_type=_lista(g.get("typesOfContract")),
            posted=str(g.get("lastPublicated") or "")[:10],
            url=m.get("offerAbsoluteUri") or "",
            opis=g.get("jobDescription") or "",
            work_mode=_lista(g.get("workModes")),
        )
        o["_id"] = m.get("partitionId")
        o["_wygasa"] = str(g.get("expirationDate") or "")[:10]
        wynik.append(o)
    return wynik


def zbierz(k) -> Wynik:
    w = Wynik("pracuj", tabela=int(k.ust.get("tabela", 624)))
    prog = (k.teraz - dt.timedelta(days=int(k.ust["dni"]))).strftime("%Y-%m-%d")

    def swieza(g) -> bool:
        return str(g.get("lastPublicated") or "")[:10] >= prog

    def strona(fraza: str, pn: int):
        return bezpiecznie(
            w, k.http.json, API, parametry={"kw": fraza, "pn": pn, "rop": NA_STRONE},
            naglowki=naglowki(fraza),
        )  # fmt: skip

    filtry = k.ust.get("filtry") or filtry_portalu("pracuj")
    firmy = firmy_z_listy(filtry.get("firmy_blokowane"))
    widziane_id: set = set()
    widziane_url: set = set()
    for fraza in k.ust["frazy"]:
        pierwsza = strona(fraza, 1)
        if pierwsza is None:
            if w.przerwany:
                break
            continue  # martwa fraza nie kładzie biegu
        stron = max(1, -(-int(pierwsza.get("offersTotalCount") or 0) // NA_STRONE))
        grupy = [g for g in pierwsza.get("groupedOffers") or [] if swieza(g)]
        pn = 2
        while pn <= stron and grupy:
            dalsza = strona(fraza, pn)
            nowe = [g for g in (dalsza or {}).get("groupedOffers") or [] if swieza(g)]
            grupy += nowe
            if not nowe:
                break
            pn += 1
        for g in grupy:
            for o in oferty_z_grupy(g):
                if not o["_id"] or o["_id"] in widziane_id:
                    continue
                widziane_id.add(o["_id"])
                w.pobrane += 1
                zapamietaj(w, o)  # słownik portali: tytuł przed odsiewem tytułu i firmy
                with karta(w.tabela, o):
                    if o["_wygasa"] and o["_wygasa"] < k.dzis():
                        w.odrzuc("wygasła")
                    elif not o["url"] or o["url"] in widziane_url:
                        w.odrzuc("brak adresu albo duplikat")
                    elif (powod := powod_tytulu(o["tytul"], filtry)):
                        w.odrzuc(powod)
                    elif (nazwa := firma_zablokowana(o["firma"], firmy)):
                        w.odrzuc(f"firma zablokowana: {nazwa}")
                    else:
                        widziane_url.add(o["url"])
                        w.oferty.append(o)
        if w.przerwany:
            break
    return w
