"""Domyślne wartości pól normalizacji wynagrodzeń oraz odczyt polityki konta."""

GODZINY_MIESIACA = 168
DNI_MIESIACA = 21
KURSY_PLN = {"eur": 4.26, "usd": 3.65, "gbp": 4.93}


def kursy(dane):
    return {**KURSY_PLN, **dane.get("kursy_pln", {})}


def normalizacja(dane):
    return dane.get("stawka", {})


def ustawienia_mapy(oferta, dane_odsiewu, dane_czujki):
    """Przekazuje do mapy normalizację i wybór końca widełek danego portalu."""
    from czujka.konfiguracja import filtry_portalu
    from odsiew.filtry_zrodla import portal

    nazwa = portal(oferta)
    wlasne = (dane_czujki.get("portale", {}).get(nazwa) or {}).get("filtry")
    filtry = filtry_portalu(nazwa, dane_czujki.get("filtry"), wlasne)
    return {
        "normalizacja": normalizacja(dane_odsiewu),
        "porownanie": filtry["porownywana_stawka"],
    }


def ustawienia_konta(oferta, kon):
    """Odczytuje ustawienia do oceny pokazywanej na żądanie w panelu."""
    from automat import polityka_oceny, ustawienia_schemat as us

    if not hasattr(kon, "katalog"):
        return {}
    sciezki = us.sciezki_plikow(kon)
    try:
        czujka = us.wczytaj(sciezki["C"])[0]
    except us.BrakPliku:
        czujka = {}
    return ustawienia_mapy(oferta, polityka_oceny.wczytaj_dane_konta(kon), czujka)
