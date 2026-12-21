"""Pola punktacji dopasowania, stawki i duplikatów w panelu oceny."""

from automat import polityka_duplikatow as dedup
from automat.polityka_oceny import DOMYSLNE
from automat.polityka_stawki import DNI_MIESIACA, GODZINY_MIESIACA, KURSY_PLN
from automat.ustawienia_typy import fabryka

k = fabryka("ocena")
GRUPA = "Punktacja dopasowania"

KLUCZE = (
    k("ocena.kryteria_mapy", "O", "lista", GRUPA, "Kryteria widoczne na mapie",
      "Wpisz nazwy kryteriów w wybranej kolejności. Pusta lista pomija mapę.",
      domyslna=DOMYSLNE["kryteria_mapy"]),
    k("ocena.uzyj_oceny_dubla", "O", "tak_nie", GRUPA, "Użyj oceny i kanału z duplikatu",
      "Kopiowana jest tylko ocena bliźniaka z tą samą listą wymogów; oferty z inną listą wymogów są oceniane osobno.",
      domyslna=DOMYSLNE["uzyj_oceny_dubla"]),
    k("ocena.waga_kluczowy", "O", "liczba", GRUPA, "Waga wymogu kluczowego",
      "Wymóg kluczowy liczy się tyle razy bardziej niż mile widziany (przy wadze mile widzianego 1).",
      min=1, domyslna=DOMYSLNE["waga_kluczowy"]),
    k("ocena.waga_mile_widziany", "O", "liczba", GRUPA, "Waga wymogu mile widzianego",
      "Ile razy liczy się w procencie wymóg mile widziany; wymóg kluczowy liczy się tyle razy bardziej "
      "niż mile widziany, ile wynosi stosunek obu wag.",
      min=1, domyslna=DOMYSLNE["waga_mile_widziany"]),
    k("ocena.wartosc_czesciowo", "O", "ulamek", GRUPA, "Ile wart jest wymóg spełniony częściowo (⚠️)",
      "Ułamek od 0 do 1: ✅ to 1, ❌ to 0, a ⚠️ tyle, ile tu wpiszesz. Waga wymogu (kluczowy albo mile "
      "widziany) mnoży tę wartość.",
      min=0, max=1, domyslna=DOMYSLNE["wartosc_czesciowo"]),
)

KLUCZE += (
    k("stawka.godziny_miesiaca", "O", "liczba", GRUPA, "Godziny w miesiącu do normalizacji stawki",
      min=1, domyslna=GODZINY_MIESIACA),
    k("stawka.dni_miesiaca", "O", "liczba", GRUPA, "Dni w miesiącu do normalizacji stawki",
      min=1, domyslna=DNI_MIESIACA),
    *(k(f"stawka.kursy_pln.{waluta}", "O", "ulamek", GRUPA, f"Kurs {waluta.upper()} w PLN",
        min=0.01, domyslna=kurs) for waluta, kurs in KURSY_PLN.items()),
)

KLUCZE += tuple(
    k(f"wzorce.klucze_duplikatu.{etap}", plik, "podzbior", "Duplikaty ofert", etykieta,
      domyslna=dedup.DOMYSLNE[etap], opcje=tuple((n, dedup.NAZWY[n]) for n in opcje))
    for etap, plik, etykieta, opcje in (
        ("kolejka_wyslane", "A", "Wybór: wcześniejsze aplikacje i teczki", dedup.DOMYSLNE["kolejka_wyslane"]),
        ("kolejka_dnia", "A", "Wybór: oferty w kolejce dnia", ("id", "url", "ft")),
        ("odsiew_wyslane", "O", "Odsiew: wcześniejsze aplikacje", ("id", "url", "ft")),
        ("odsiew_ocena", "O", "Odsiew: wzorzec wcześniejszej oceny", ("id", "url", "ft")),
        ("agregatory", "C", "Pobieranie: duplikaty z agregatorów", dedup.DOMYSLNE["agregatory"]),
    )
)
