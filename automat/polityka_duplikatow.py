"""Klucze duplikatu dostępne w poszczególnych etapach potoku."""

DOMYSLNE = {
    "kolejka_wyslane": ["id", "url", "ft", "teczka", "rejestr"],
    "kolejka_dnia": ["ft"],
    "odsiew_wyslane": ["ft"],
    "odsiew_ocena": ["ft"],
    "agregatory": ["id_lub_url", "ft"],
}
NAZWY = {
    "id": "Identyfikator ogłoszenia",
    "url": "Adres ogłoszenia",
    "ft": "Firma i tytuł",
    "teczka": "Teczka na dysku",
    "rejestr": "Rejestr przygotowanych CV",
    "id_lub_url": "Identyfikator lub adres, gdy brakuje identyfikatora",
}


def klucze(dane, etap):
    return (dane.get("wzorce") or {}).get("klucze_duplikatu", {}).get(etap, DOMYSLNE[etap])


def pasujace(klucze_oferty, aktywne):
    return {k for k in klucze_oferty if k.partition(":")[0] in aktywne}
