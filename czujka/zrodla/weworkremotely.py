"""We Work Remotely: dwa kanały RSS (wszystkie oferty i produktowe); pola wyciągane wyrażeniem regularnym, jak w węźle n8n."""

from __future__ import annotations

import html
import re

from czujka.konfiguracja import DOMYSLNE, FILTRY_WSPOLNE
from czujka.http import AGENT_CZUJKI
from czujka.oferta import Wynik, data_iso, do_ms, oferta
from czujka.zrodla.pomoc import bezpiecznie, dodaj, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "podzial",
    "jezyk": "en",
    "zdalna": True,
    "pole_podzialu": "job_function",
    "lista_podzialow": "kanały RSS kategorii ze strony weworkremotely.com/remote-job-rss-feed",
    "opis": "Czyta kanały RSS kategorii portalu z ustawień (weworkremotely.kanaly) bez wyszukiwarki; odsiewa wspólny filtr agregatorów. Portal ma tylko oferty zdalne, oferta niesie kategorię kanału.",
}


def pole(blok: str, nazwa: str) -> str:
    m = re.search(rf"<{nazwa}[^>]*>(?:<!\[CDATA\[)?([\s\S]*?)(?:\]\]>)?</{nazwa}>", blok)
    return html.unescape(m.group(1).strip()) if m else ""


def wiersz(blok: str, filtry=None) -> dict | None:
    """Oferta z jednego `<item>`; None bez adresu."""
    link = pole(blok, "guid") or pole(blok, "link")
    if not link:
        return None
    surowy = pole(blok, "title")
    idx = surowy.find(": ")
    firma, stanowisko = (surowy[:idx], surowy[idx + 2 :]) if idx >= 0 else ("", surowy)
    region = pole(blok, "region")
    brak_regionu = (filtry or {}).get("brak_regionu", FILTRY_WSPOLNE["brak_regionu"])
    domyslna_lokalizacja = "" if brak_regionu == "brak" else brak_regionu
    lokalizacja = region or domyslna_lokalizacja
    region_filtra = FILTRY_WSPOLNE["brak_regionu"] if re.search("anywhere", region, re.I) else lokalizacja
    opis = re.sub(r"<[^>]+>", " ", pole(blok, "description"))
    o = oferta(
        "weworkremotely",
        tytul=stanowisko,
        firma=firma,
        lokalizacja=lokalizacja,
        employment_type=pole(blok, "type"),
        posted=data_iso(pole(blok, "pubDate")),
        url=pole(blok, "link") or link,
        job_id="wwr_" + re.sub(r".*/", "", link),
        opis=opis,
        job_function=pole(blok, "category"),
        industry=pole(blok, "category"),
    )
    o["meta"] = meta("", pole(blok, "type"), None, None, "", opis, [pole(blok, "category")], region_filtra)
    return o


def zbierz(k) -> Wynik:
    w = Wynik("weworkremotely")
    prog = k.prog_ms(k.ust["okno_h"])
    widziane_linki: set = set()
    widziane: set = set()
    for adres in k.ust.get("kanaly", DOMYSLNE["weworkremotely"]["kanaly"]):
        xml = bezpiecznie(w, k.http.tekst, adres, naglowki={"User-Agent": AGENT_CZUJKI})
        for blok in re.findall(r"<item>[\s\S]*?</item>", xml or ""):
            link = pole(blok, "guid") or pole(blok, "link")
            if not link or link in widziane_linki:
                continue
            widziane_linki.add(link)
            ms = do_ms(pole(blok, "pubDate"))
            if ms is not None and ms < prog:
                continue
            o = wiersz(blok, k.ust.get("filtry"))
            if o:
                dodaj(w, o, widziane)
    return w
