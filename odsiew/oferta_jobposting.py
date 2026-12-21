"""Blok schema.org JobPosting ze strony ogłoszenia i przepisanie jego pól na jeden format oferty (wzór: prototyp etapu 1).

Funkcje czyste, bez sieci. Wartości zostają surowe (bez normalizacji): normalizuje je dalszy etap odsiewu.
"""
import json
import re

from automat.dopasowanie_kanalu import pracodawca_jsonld

TRYB_SCHEMA = {"TELECOMMUTE": "zdalna (TELECOMMUTE)"}  # nazwa wartości schema.org jobLocationType, nie słowo ofertowe


def _blok_jobposting(dane):
    if isinstance(dane, list):
        return next((blok for element in dane if (blok := _blok_jobposting(element))), None)
    if isinstance(dane, dict):
        typ = dane.get("@type")
        if typ == "JobPosting" or (isinstance(typ, list) and "JobPosting" in typ):
            return dane
        return _blok_jobposting(dane.get("@graph"))
    return None


def jobposting(strona):
    """Pierwszy blok JobPosting z bloków JSON-LD strony (także w `@graph` i na liście) albo None."""
    for m in re.finditer(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script\s*>", strona or "", re.S | re.I):
        try:
            dane = json.loads(m.group(1))
        except ValueError:
            continue
        if blok := _blok_jobposting(dane):
            return blok
    return None


def lista(v):
    return v if isinstance(v, list) else [v] if v not in (None, "", {}) else []


def tekst(v):
    return ", ".join(str(x) for x in lista(v) if x not in (None, ""))


def _miejsca(jp):
    wynik = []
    for loc in lista(jp.get("jobLocation")):
        adres = loc.get("address", {}) if isinstance(loc, dict) else {}
        if isinstance(adres, str):
            wynik.append(adres)
            continue
        kraj = adres.get("addressCountry")
        kraj = kraj.get("name") if isinstance(kraj, dict) else kraj
        wynik.append(", ".join(dict.fromkeys(x for x in (adres.get("addressLocality"), adres.get("addressRegion"), kraj) if x)))
    return "; ".join(dict.fromkeys(x for x in wynik if x))


def _wymagana(jp):
    wymagania = jp.get("applicantLocationRequirements")
    miejsca = [wymagania] if isinstance(wymagania, dict) else lista(wymagania)
    nazwy = []
    for miejsce in miejsca:
        if isinstance(miejsce, dict):
            nazwa = miejsce.get("name")
            if not isinstance(nazwa, str):
                raise ValueError("brak nazwy w applicantLocationRequirements")
            nazwy.append(nazwa)
        elif miejsce:
            nazwy.append(str(miejsce))
    return ", ".join(nazwy)


def _stawka(jp):
    s = lista(jp.get("baseSalary"))
    if not s or not isinstance(s[0], dict):
        return "", "", "", ""
    w = s[0].get("value") or {}
    w = w if isinstance(w, dict) else {"value": w}
    return (w.get("minValue") or w.get("value") or "", w.get("maxValue") or "", s[0].get("currency") or "", w.get("unitText") or "")


def z_jobposting(jp, wiersz, opis_surowy=None):
    """(opis przed czyszczeniem, pola rekordu) z bloku JobPosting; brakujący tytuł, firmę i miejsce bierze z wiersza bazy."""
    od, do, waluta, okres = _stawka(jp)
    dosw = jp.get("experienceRequirements")
    dosw = dosw.get("description") or dosw.get("monthsOfExperience") if isinstance(dosw, dict) else dosw
    opis = opis_surowy if opis_surowy is not None else jp.get("description") or ""
    tryby = jp.get("jobLocationType")
    if isinstance(tryby, dict):
        raise ValueError("jobLocationType jest obiektem")
    return opis, {
        "tytul": jp.get("title") or wiersz["tytul"],
        "firma": pracodawca_jsonld(jp.get("hiringOrganization")) or wiersz["firma"],
        "lokalizacja": _miejsca(jp) or wiersz["lokalizacja"], "wymagana_lokalizacja_kandydata": _wymagana(jp),
        "tryb_z_portalu": tekst([TRYB_SCHEMA.get(t, t) for t in lista(tryby)]),
        "rodzaj_umowy": tekst(jp.get("employmentType")), "wymagane_doswiadczenie": tekst(dosw),
        "branza": tekst(jp.get("industry")),
        "widelki_od": od, "widelki_do": do, "waluta": waluta, "okres_stawki": okres,
        "data_publikacji": str(jp.get("datePosted") or "")[:10], "wazne_do": str(jp.get("validThrough") or "")[:10]}
