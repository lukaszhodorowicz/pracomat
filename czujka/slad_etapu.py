"""Przypisanie obserwacji czujki do numeru wiersza nadanego przez magazyn."""
from automat import slad
from czujka.oferta import klucz


def karta(tab, oferta):
    return slad.oferta(tab, klucz(oferta) or oferta.get("job_url"), oferta.get("firma", ""))


@slad.wezel("Czujka: pobranie strony ogłoszenia", pomin=("pobierz",))
def strona(pobierz, url, **opcje):
    return pobierz(url, **opcje)


def zapis(magazyn, tab, paczka):
    liczba = magazyn.dodaj_oferty(paczka, tab=tab)
    if not slad.wlaczony():
        return liczba
    try:
        wiersze = {klucz({"job_id": r.get("Job ID"), "url": r.get("Job URL")}): r
                   for r in magazyn.wiersze_odsiewu(tab)}
        for oferta in paczka:
            wiersz = wiersze.get(klucz(oferta))
            with karta(tab, oferta), slad.obserwacja("Czujka: zapis do bazy ofert", oferta):
                slad.dane({"długość opisu": len(oferta.get("opis", "")), "przed": None, "po": wiersz})
            if wiersz:
                slad.przypisz_wiersz(tab, klucz(oferta), wiersz["id"])
    except Exception as e:
        slad.ostrzez(e)
    return liczba
