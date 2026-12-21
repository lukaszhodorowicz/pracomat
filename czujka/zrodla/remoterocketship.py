"""Remote Rocketship: mapy stron z ofertami (sitemap), wstępny odsiew po adresie i oknie, potem strona oferty z JSON-LD.

Przeniesione z `bin/zrodlo-rr.py` i bloku RR przepływu n8n (D-2026-10-08-01). Cloudflare blokuje adresy serwerów, a z
domowego łącza strona odpowiada, więc ten portal ma sens na komputerze użytkownika. Tempo: jedno zapytanie na 2 s, do
`limit` stron ofert na bieg; 403/429 przerywa portal. Oferty mają własny filtr (ten sam co wspólny filtr agregatorów),
dlatego zwracane są bez `meta`: wspólny filtr ich nie powtarza.
"""

from __future__ import annotations

import json
import re

from automat.dopasowanie_kanalu import pracodawca_jsonld
from czujka.filtry import czarna, powod_odrzucenia, rdzen_w_tytule, wykluczony_tytul
from czujka.http import AGENT_CZUJKI
from czujka.konfiguracja import DOMYSLNE, filtry_portalu
from czujka.slad_etapu import karta, strona as strona_oferty
from czujka.oferta import Wynik, czysty_tekst, data_iso, do_ms, js_str, oferta
from czujka.slownik import zapamietaj
from czujka.tytuly import firma_zablokowana, firmy_z_listy
from czujka.zrodla.pomoc import bezpiecznie, meta

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "en",
    "zdalna": True,
    "pole_podzialu": "",
    "lista_podzialow": "",
    "opis": "Czyta mapy stron z ofertami bez wyszukiwarki; odsiewa własny filtr (ten sam co wspólny filtr agregatorów) po adresie oferty. Portal ma tylko oferty zdalne, oferty nie niosą kategorii.",
}

ETYKIETY_MAP = {"pl": "Poland", "worldwide": "Worldwide"}
ADRES_MAPY = "https://www.remoterocketship.com/sitemap_job_openings_{}.xml"


def odsiew_slugu(
    xml: str, lokalizacja: str, prog: int, kandydaci: dict, licz: dict, filtry: dict | None = None, widziane: list | None = None
) -> None:
    """Kandydaci z mapy: okno `lastmod`, zakazane słowa roli, wykluczone systemy i rdzeń — wszystko po samym adresie (slugu)."""
    for m in re.finditer(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", xml):
        url, lm = m.group(1).strip(), do_ms(m.group(2))
        licz["mapa"] += 1
        if lm is not None and lm < prog:
            continue
        licz["okno"] += 1
        s = re.search(r"/company/([^/]+)/jobs/([^/]+)/?$", url)
        if not s:
            continue
        jid = f"rr_{s.group(1)}/{s.group(2)}"
        if jid in kandydaci:
            continue
        tl = re.sub(r"-(poland|worldwide|europe|emea)-remote(-\d+)?$", "", s.group(2))
        tl = re.sub(r"-\d+$", "", tl).replace("-", " ").lower()
        if widziane is not None:  # słownik portali: tytuł z adresu przed odsiewem (strona ogłoszenia go potem poprawia)
            widziane.append({"job_id": jid, "url": url, "tytul": tl.capitalize()})
        if czarna(tl, filtry) or wykluczony_tytul(tl, filtry) or not rdzen_w_tytule(tl, set(tl.split(" ")), filtry=filtry):
            continue
        licz["slug"] += 1
        kandydaci[jid] = {"url": url, "loc_dom": lokalizacja}


def job_posting(strona: str) -> dict | None:
    """Pierwszy obiekt `JobPosting` z bloków JSON-LD strony."""
    for blok in re.findall(r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", strona):
        try:
            j = json.loads(blok)
        except ValueError:
            continue
        for x in j if isinstance(j, list) else j.get("@graph", [j]) if isinstance(j, dict) else []:
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                return x
    return None


def wiersz(jid: str, kand: dict, jp: dict | None, prog: int, tolerancja_h=None) -> dict | None:
    """Oferta z JSON-LD (mapowanie 1:1 z bloku n8n); None bez tytułu albo gdy starsza niż okno (+ doba zapasu)."""
    if not jp or not jp.get("title"):
        return None
    dp = do_ms(jp.get("datePosted"))
    if tolerancja_h is None:
        tolerancja_h = DOMYSLNE["remoterocketship"]["tolerancja_daty_h"]
    if dp is not None and dp + tolerancja_h * 3_600_000 < prog:
        return None
    alr = jp.get("applicantLocationRequirements")
    miejsca = [x.get("name") for x in (alr if isinstance(alr, list) else [alr] if alr else []) if isinstance(x, dict) and x.get("name")]
    lokalizacja = ", ".join(miejsca) or kand["loc_dom"]
    bs = jp.get("baseSalary") or {}
    v = bs.get("value") if isinstance(bs.get("value"), dict) else {}
    od, do, waluta = v.get("minValue"), v.get("maxValue"), bs.get("currency") or ""
    jednostka = str(v.get("unitText") or "YEAR").lower()
    okres = "month" if "month" in jednostka else "hour" if "hour" in jednostka else "annual"
    opis = czysty_tekst(jp.get("description"))
    zatrudnienie = jp.get("employmentType")
    typ = (", ".join(zatrudnienie) if isinstance(zatrudnienie, list) else str(zatrudnienie or "")).replace("_", "-").lower()
    o = oferta(
        "remoterocketship",
        tytul=czysty_tekst(jp["title"]),
        firma=czysty_tekst(pracodawca_jsonld(jp.get("hiringOrganization"))),
        lokalizacja=lokalizacja,
        salary=f"{js_str(od)}-{js_str(do)} {waluta}/{okres}" if (od or do) else "",
        employment_type=typ,
        posted=data_iso(jp.get("datePosted")),
        url=kand["url"],
        job_id=jid,
        opis=opis,
    )
    o["meta"] = meta("", typ, od, do, okres, opis, [], lokalizacja)
    return o


def zbierz(k) -> Wynik:
    w = Wynik("remoterocketship")
    filtry = k.ust.get("filtry") or filtry_portalu("remoterocketship")
    firmy = firmy_z_listy(filtry.get("firmy_blokowane"))
    prog = k.prog_ms(k.ust["okno_h"])
    licz = {"mapa": 0, "okno": 0, "slug": 0}
    kandydaci: dict = {}
    ust = {**DOMYSLNE["remoterocketship"], **k.ust}
    for mapa in ust["regiony_pobierania"]:
        lokalizacja = ETYKIETY_MAP.get(mapa, mapa)
        xml = bezpiecznie(w, k.http.tekst, ADRES_MAPY.format(mapa), naglowki={"User-Agent": AGENT_CZUJKI}, odstep_s=float(k.ust["odstep_s"]))
        if xml:
            odsiew_slugu(xml, lokalizacja, prog, kandydaci, licz, filtry, w.widziane)
        if w.przerwany:
            return w
    do_pobrania = [(j, kand) for j, kand in kandydaci.items() if j not in k.znane and kand["url"] not in k.znane]
    widziane_dk: set = set()
    for jid, kand in do_pobrania[: int(k.ust["limit"])]:
        with karta(int(k.ust.get("tabela", w.tabela)), {**kand, "job_id": jid}):
            strona = bezpiecznie(w, strona_oferty, k.http.tekst, kand["url"], naglowki={"User-Agent": AGENT_CZUJKI}, odstep_s=float(k.ust["odstep_s"]))
            if w.przerwany:
                break
            if strona is None:
                continue
            w.pobrane += 1
            o = wiersz(jid, kand, job_posting(strona), prog, ust["tolerancja_daty_h"])
            if o is None:
                continue
            zapamietaj(w, o)  # słownik portali: tytuł ze strony ogłoszenia przed odsiewem firmy i tytułu
            if (nazwa := firma_zablokowana(o["firma"], firmy)):
                w.odrzuc(f"firma zablokowana: {nazwa}")
                continue
            powod = powod_odrzucenia(o["tytul"], o["posted"], o.pop("meta"), k.teraz_ms, filtry)
            dk = o["tytul"].lower().strip() + "|" + o["firma"].strip().lower()
            if powod:
                w.odrzuc(powod)
            elif dk in widziane_dk:
                w.odrzuc("duplikat tytuł+firma")
            else:
                widziane_dk.add(dk)
                w.oferty.append(o)
    return w
