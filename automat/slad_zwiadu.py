"""Rejestruje adresy i powody decyzji na kolejnych warstwach zwiadu kanału."""
from contextvars import ContextVar

from automat import dopasowanie_kanalu as dop, slad

_WYKAZ = ContextVar("slad_wykazu_ats", default=None)


def pobierz_wykaz(pobierz, adres, poprawna_tresc):
    kod, tresc, koncowy = pobierz(adres)
    poprawny = kod == 200 and poprawna_tresc(tresc)
    dane = _WYKAZ.get()
    if dane is not None:
        dane.update(adres=adres, adres_końcowy=koncowy, kod=kod)
        if kod != 200:
            dane["powód"] = powod_pobrania(kod)
        elif not poprawny and tresc:
            dane["powód"] = "treść nie zawiera wykazu w oczekiwanym formacie"
    return tresc if poprawny else None


def powod_pobrania(kod):
    return f"pobranie zakończyło się HTTP {kod}" if kod else "nie udało się połączyć z adresem"


def sprawdz_wykaz(nazwa, fun, ident, firma, tytul, sprawdz):
    with slad.obserwacja(f"Kanał: lista ofert {nazwa.lower()}",
                         {"identyfikator": ident, "firma": firma, "tytuł": tytul}) as wezel:
        dane = {"adres": None, "oferty": [], "sprawdzone pozycje": []}
        token = _WYKAZ.set(dane) if wezel else None
        try:
            return _wybierz(fun, ident, firma, tytul, sprawdz, dane if wezel else None)
        finally:
            if token is not None:
                _WYKAZ.reset(token)
                slad.dane(dane)


def _wybierz(fun, ident, firma, tytul, sprawdz, slad_wykazu):
    try:
        oferty = fun(ident) or []
    except (ValueError, TypeError, AttributeError) as e:
        if slad_wykazu is not None:
            slad_wykazu["powód"] = f"nie udało się odczytać wykazu ({type(e).__name__})"
        return [], None, None
    if slad_wykazu is not None:
        slad_wykazu["oferty"] = oferty
        slad_wykazu.setdefault("powód", "brak pasującego tytułu z adresem oferty" if oferty else "brak ofert w wykazie")
    for oferta in oferty:
        url = oferta.get("url") or ""
        if not dop.tytul_pasuje(tytul, oferta.get("tytul"), firma) or not dop.host(url):
            continue
        w = sprawdz(url)
        if slad_wykazu is not None:
            slad_wykazu["sprawdzone pozycje"].append({"adres": url, "wynik": w})
            slad_wykazu["powód"] = "żaden adres pasującej roli nie potwierdził ogłoszenia"
        if w.get("kanal_url") or w.get("sprzeczny_formularz"):
            if slad_wykazu is not None:
                slad_wykazu["powód"] = (
                    "potwierdzono adres pasującej roli" if w.get("kanal_url")
                    else "pasująca rola ma niejednoznaczny kanał, który wymaga potwierdzenia"
                )
            return oferty, oferta, w
        if w.get("wymaga_potwierdzenia") and slad_wykazu is not None:
            slad_wykazu["powód"] = "adres pasującej roli wymaga potwierdzenia"
    return oferty, None, None


def wynik(wartosc, powod, **szczegoly):
    if slad.aktywny():
        slad.dane({"wynik": wartosc, "powód": powod, **szczegoly})
    return wartosc


def proba(adres, koncowy, kod, powod):
    return {"adres": adres, "adres końcowy": koncowy, "kod": kod, "powód": powod}


def powod_domeny(kod, odpowiada, pasuje):
    if pasuje:
        return "domena odpowiada i odpowiada nazwie firmy"
    return "przekierowanie poza domenę kandydata" if odpowiada else powod_pobrania(kod)


def powod_mapy(przed, znalezione, kolejka):
    adresy = len(znalezione) - przed[0]
    mapy = len(kolejka) - przed[1]
    if adresy or mapy:
        return f"znaleziono pasujące adresy ({adresy}) i mapy do sprawdzenia ({mapy})"
    return "mapa nie zawiera pasujących adresów ani map do sprawdzenia"
