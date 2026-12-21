"""Szablony i przykłady NuExtract3 dla odsiewu i wymogów."""

import json
from pathlib import Path

from automat import slad
from odsiew import ustawienia as ust
from odsiew.wzorce import DOMYSLNE_OBSZARY_ROLI


def _wczytaj(nazwa):
    return json.loads(Path(__file__).with_name(nazwa).read_text(encoding="utf-8"))


def przyklady_odsiewu():
    """Zwraca wszystkie przykłady według identyfikatorów ofert w kolejności prototypu."""
    return _wczytaj("przyklady_odsiewu.json")


@slad.wezel("Odsiew: szablon i przykłady modelu")
def szablon_i_przyklady(ustawienia_konta=ust):
    """Zwraca słownik pól oraz pary tekstu oferty i odpowiedzi dla funkcji zapytanie."""
    ustawienia = ust.DANE.get("odsiew", {}) if ustawienia_konta is ust else ustawienia_konta.DANE.get("odsiew", {})
    pasuja = ustawienia.get("obszary_pasuja", DOMYSLNE_OBSZARY_ROLI["obszary_pasuja"])
    odpadaja = ustawienia.get("obszary_odpadaja", DOMYSLNE_OBSZARY_ROLI["obszary_odpadaja"])
    obszary = pasuja + odpadaja
    szablon = _wczytaj("szablon_pol_odsiewu.json")
    if obszary:
        szablon["obszar_roli"] = obszary

    obszary_przykladow = ustawienia.get("przyklady_obszaru", {})
    przyklady = []
    pominiete = {}
    for oferta, przyklad in przyklady_odsiewu().items():
        obszar = obszary_przykladow.get(oferta, przyklad["odpowiedz"]["obszar_roli"])
        odpowiedz = {**przyklad["odpowiedz"], "obszar_roli": obszar}
        if obszar in obszary:
            przyklady.append((przyklad["wejscie"], odpowiedz))
        else:
            pominiete[oferta] = obszar
    slad.dane({"obszary_roli": obszary, "pominiete_przyklady_spoza_list": pominiete})
    return szablon, przyklady


def szablon_i_przyklady_wymogow():
    """Zwraca szablon wymogów i pary przykładów w kolejności prototypu."""
    szablon = _wczytaj("szablon_wymogow.json")["szablon"]
    odpowiedzi = _wczytaj("przyklady_wymogow.json")
    wejscia = przyklady_odsiewu()
    return szablon, [(wejscia[oferta]["wejscie"], odpowiedz) for oferta, odpowiedz in odpowiedzi.items()]
