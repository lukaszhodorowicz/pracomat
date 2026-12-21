"""Odsiew skryptem, krok 7: ocena stanowiska według list tytułu z panelu Filtry."""

from automat import slad
from czujka.konfiguracja import filtry_portalu
from czujka.tytuly import wzorzec_slow
from odsiew import ustawienia as ust
from odsiew.filtry_zrodla import portal
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena

KROK = 7
STANOWISKO = "stanowisko"


def _trafienie(slowa, tytul):
    for slowo in slowa:
        wzorzec = wzorzec_slow((slowo,))
        if wzorzec and (trafienie := wzorzec.search(tytul)):
            return slowo.strip(), trafienie.group()
    return None


@slad.wezel("Odsiew skryptem: stanowisko")
def stanowisko(rekord):
    """Zakaz bez wyjątku odrzuca ofertę, a rdzeń w tytule daje wynik „przechodzi”."""
    nazwa = portal(rekord)
    wlasne = (ust.DANE_CZUJKI.get("portale", {}).get(nazwa) or {}).get("filtry")
    filtry = filtry_portalu(nazwa, ust.DANE_CZUJKI.get("filtry"), wlasne)
    tytul = rekord.get("tytul") or ""
    wyjatek = _trafienie(filtry["tytul_wyjatki"], tytul)
    zakaz = None if wyjatek else _trafienie(filtry["tytul_zakazane"], tytul)
    if zakaz:
        decyzja, klucz, trafienie = ODPADA, "tytul_zakazane", zakaz
    elif rdzen := _trafienie(filtry["tytul_rdzen"], tytul):
        decyzja, klucz, trafienie = PRZECHODZI, "tytul_rdzen", rdzen
    else:
        powod = "brak dopasowania rdzenia lub zakazu bez wyjątku"
        if wyjatek:
            powod += f" (wyjątek: {wyjatek[0]})"
        return do_sladu(ocena(STANOWISKO, NIE_WIEM, powod, tytul, krok=KROK), "filtry tytułu", zrodlo=nazwa)

    slowo, fragment = trafienie
    powod = f"tytuł zawiera „{fragment}” (słowo z listy: {slowo})"
    sekcja = f"portale.{nazwa}.filtry" if klucz in (wlasne or {}) else "filtry"
    return do_sladu(ocena(STANOWISKO, decyzja, powod, tytul, krok=KROK), f"{sekcja}.{klucz}", zrodlo=nazwa)
