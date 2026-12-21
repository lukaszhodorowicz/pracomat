"""Polskie etykiety i komunikaty Dziennika oraz wydruku próby w kreatorze."""

from __future__ import annotations

import re

KROKI_SZUKANIA = {
    "czujka": "Szukanie ofert",
    "odsiew": "Ocena ofert",
    "pytania_trybu": "Przeliczenie pytań o tryb pracy",
    "kanal": "Szukanie adresu wysyłki",
    "wymogi": "Wyciąganie wymogów z ogłoszeń",
    "ocena": "Liczenie dopasowania ofert",
    "wybor": "Wybór ofert",
    "potok": "Przygotowanie zgłoszeń",
    "audyt_formatu": "Audyt formatu ofert",
    "strona": "Aktualizacja panelu",
    "koniec": "Zakończenie szukania",
}
STATUSY_SZUKANIA = {
    "ok": "gotowe",
    "blad": "błąd",
    "ostrzezenie": "uwaga",
    "pominiety": "pominięto",
    "zalezny": "pominięto",
    "na_sucho": "tylko próba",
    "czeka_na_limit": "czeka na limit",
}
TRYBY_WYSYLKI = {"proba": "Próba", "reczna": "Ręczna", "wyslij": "Wysyłka"}
WYNIKI_WYSYLKI = {
    "PROBA_WYPELNIENIA": "Formularz wypełniony",
    "WYSLANA": "Wysłano",
    "WYSLANA_NIEPOTWIERDZONA": "Brak potwierdzenia wysyłki",
    "ZATRZYMANA": "Zatrzymano",
    "ODRZUCONA": "Odrzucono",
    "ANULOWANE": "Anulowano",
}
_SLOWA_DZIENNIKA = {
    "dubel wiersza": "powtórzenie oferty",
    "bramki mechaniczne": "sprawdzanie podstawowych wymagań",
    "bramek mechanicznych": "sprawdzania podstawowych wymagań",
    "dociąganie": "pobieranie",
    "dociągania": "pobierania",
    "bezpiecznik: brak werdyktu triażu": "nie udało się wstępnie ocenić oferty",
    "[3b]": "Ponowne sprawdzenie opisu:",
    "limit agentów 3b na bieg": "limit uruchomień modelu na jedno szukanie",
    "triaż": "wstępna ocena",
    "triażu": "wstępnej oceny",
    "wymaga codex": "Wymaga połączenia z kontem ChatGPT",
    "błąd konfiguracji": "Błąd ustawień",
    "bladkonfiguracji": "Błąd ustawień",
    "tomldecodeerror": "Błąd zapisu ustawień",
}
_WZOR_DZIENNIKA = re.compile(
    r"https?://[^\s<>]+|(?<!\w)(?:" + "|".join(map(re.escape, _SLOWA_DZIENNIKA)) + r")(?!\w)",
    re.IGNORECASE,
)


def opis_dziennika(tekst: str) -> str:
    """Zastępuje żargon w treści komunikatu, pozostawiając adresy w całości."""
    return _WZOR_DZIENNIKA.sub(lambda m: _SLOWA_DZIENNIKA.get(m[0].lower(), m[0]), tekst)


def opis_bledu_kroku(blad: str) -> str:
    krok, separator, powod = blad.partition(": ")
    if not separator:
        return blad
    nazwa = KROKI_SZUKANIA.get(krok, "Nieznany krok")
    return f"{nazwa}: {STATUSY_SZUKANIA['blad'] if powod == 'blad' else powod}"
