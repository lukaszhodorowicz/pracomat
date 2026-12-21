"""Oferta w jednym formacie pól dla wszystkich źródeł: czysty opis bez HTML-u i 21 pól jak w prototypie etapu 1.

Funkcje czyste, bez sieci i bez zapisu do magazynu. Wartości pól zostają surowe; normalizuje je etap odsiewu.
"""
import html
import re

from automat import slad
from odsiew.oferta_jobposting import TRYB_SCHEMA, tekst, z_jobposting  # noqa: F401  TRYB_SCHEMA: słownik wartości schema.org
from odsiew.oferta_pensja import dopelnij_pensje

POLA = ("oferta", "zrodlo", "url", "tytul", "firma", "opis", "opis_znakow", "lokalizacja", "wymagana_lokalizacja_kandydata",
        "tryb_z_portalu", "rodzaj_umowy", "poziom", "wymagane_doswiadczenie", "branza", "widelki_od", "widelki_do", "waluta",
        "okres_stawki", "data_publikacji", "wazne_do", "metoda_pobrania")
_ZNACZNIK = r"<[^>]+>"


def czysc_html(t):
    """Tekst bez znaczników i encji HTML; akapity i punkty list zostają jako nowe wiersze („• ” przy punkcie)."""
    if not t:
        return ""
    t = html.unescape(str(t))
    t = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)<li[^>]*>", "\n• ", t)
    t = re.sub(r"(?i)</(p|div|li|ul|ol|h[1-6]|tr|section|article)\s*>", "\n", t)
    t = re.sub(_ZNACZNIK, " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


@slad.wezel("Oferta: oczyszczenie z HTML")
def _oczysc(opis):
    czysty = czysc_html(opis)
    if slad.aktywny():
        surowy = "" if opis is None else str(opis)
        slad.dane({"opis czysty": czysty, "znaków": len(czysty),
                   "znaczników w surowym": len(re.findall(_ZNACZNIK, html.unescape(surowy)))},
                  wejscie={"opis surowy": surowy, "znaków": len(surowy)})
    return czysty


def polacz_wartosci(wartosc, kolumna, *, separator=r"[,\n]"):
    """Pole uzupełnione wartością z listy ofert: puste bierze kolumnę, strona ma pierwszeństwo, różne wartości zostają obie."""
    wartosc, kolumna = str(wartosc or ""), str(kolumna or "").strip()
    jest = {x.strip().casefold() for x in re.split(separator, wartosc) if x.strip()}
    nowe = [x.strip() for x in re.split(separator, kolumna) if x.strip() and x.strip().casefold() not in jest]
    if not wartosc.strip():
        return kolumna
    return ", ".join([wartosc, *nowe]) if nowe else wartosc


def tryb_z_kolumna(tryb, kolumna):
    """Pole trybu uzupełnione wartością z listy ofert (kolumna `work_mode`): puste bierze kolumnę, a różne wartości zostają obie."""
    return polacz_wartosci(tryb, kolumna)


def dopelnij_z_wiersza(rekord, wiersz):
    """Dopełnia puste pola rekordu danymi z listy ofert; strona ma pierwszeństwo, a różne wartości zostają obie."""
    for pole, kol in (("tytul", "tytul"), ("firma", "firma")):
        if not str(rekord.get(pole) or "").strip() and str(wiersz.get(kol) or "").strip():
            rekord[pole] = str(wiersz.get(kol)).strip()
    if not str(rekord.get("data_publikacji") or "").strip():
        data = str(wiersz.get("posted") or "").strip()[:10]
        if data:
            rekord["data_publikacji"] = data
    rekord["lokalizacja"] = polacz_wartosci(rekord.get("lokalizacja"), wiersz.get("lokalizacja"), separator=r"[,;\n]")
    rekord["tryb_z_portalu"] = tryb_z_kolumna(rekord.get("tryb_z_portalu"), wiersz.get("work_mode"))
    rekord["rodzaj_umowy"] = polacz_wartosci(rekord.get("rodzaj_umowy"), wiersz.get("employment_type"))
    rekord["poziom"] = polacz_wartosci(rekord.get("poziom"), wiersz.get("seniority"))
    rekord["branza"] = polacz_wartosci(rekord.get("branza"), wiersz.get("industry"))
    dopelnij_pensje(rekord, wiersz)
    return rekord


def _pola(wiersz, surowe):
    if "jobposting" in surowe:
        opis, pola = z_jobposting(surowe["jobposting"], wiersz, surowe.get("pracuj_sekcje") or None)
    elif "linkedin" in surowe:
        o = surowe["linkedin"]
        opis, pola = o.get("opis") or "", {
            "tytul": wiersz["tytul"], "firma": wiersz["firma"], "lokalizacja": wiersz["lokalizacja"],
            "tryb_z_portalu": o.get("work_mode") or "", "rodzaj_umowy": o.get("typ_zatrudnienia") or "",
            "poziom": o.get("seniority") or "", "branza": o.get("branza") or "",
            "data_publikacji": str(wiersz.get("posted") or "")[:10]}
    elif "workingnomads" in surowe:
        s = surowe["workingnomads"]
        opis, pola = s.get("description") or "", {
            "tytul": s.get("title") or wiersz["tytul"], "firma": s.get("company") or wiersz["firma"],
            "lokalizacja": s.get("location_base") or tekst(s.get("locations")) or wiersz["lokalizacja"],
            "rodzaj_umowy": s.get("position_type") or "", "poziom": s.get("experience_level") or "",
            "branza": s.get("category_name") or "", "widelki_od": s.get("salary_range") or "",
            "data_publikacji": str(s.get("pub_date") or "")[:10]}
    else:
        b = surowe["baza"]
        opis, pola = b.get("opis") or "", {
            "tytul": b.get("tytul"), "firma": b.get("firma"), "lokalizacja": b.get("lokalizacja"),
            "tryb_z_portalu": b.get("work_mode") or "", "widelki_od": b.get("salary") or "",
            "data_publikacji": str(b.get("posted") or "")[:10]}
    return opis, pola


@slad.wezel("Oferta: jeden format pól", pomin=("wiersz", "metoda", "opis_dluzszy"))
def ujednolic(wiersz, metoda, surowe, opis_dluzszy=None):
    """(opis przed czyszczeniem, rekord 21 pól) z surowych danych źródła: blok JobPosting, LinkedIn, Working Nomads
    albo zapis z bazy. Puste pola dopełnia lista ofert (`dopelnij_z_wiersza`, pensja: `oferta_pensja.dopelnij_pensje`). `opis_dluzszy` (dłuższy opis z bazy) zastępuje opis źródła; pozostałe pola zostają ze źródła."""
    opis, pola = _pola(wiersz, surowe)
    if opis_dluzszy is not None:
        opis = opis_dluzszy
    czysty = _oczysc(opis)
    rekord = {p: "" for p in POLA}
    rekord.update({k: ("" if v is None else v) for k, v in pola.items()})
    dopelnij_z_wiersza(rekord, wiersz)
    rekord.update({"oferta": f"{wiersz['tab']}/{wiersz['id']}", "zrodlo": wiersz["zrodlo"].replace("czujka:", ""),
                   "url": wiersz["url"], "opis": czysty, "opis_znakow": len(czysty), "metoda_pobrania": metoda})
    if slad.aktywny():
        slad.dane(rekord)
    return opis, rekord
