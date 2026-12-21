"""Kontekst jednego biegu: klient HTTP, ustawienia portalu, znane klucze magazynu, czas i stan trwały.

Każdy moduł portalu dostaje ten sam obiekt i zwraca `Wynik`. Czas (`teraz`) jest wstrzykiwany, więc testy
liczą okna świeżości na stałej dacie, a `spij` pozwala testom nie czekać między zapytaniami.
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field

from czujka.http import Http


@dataclass
class Kontekst:
    http: Http
    ust: dict  # ustawienia portalu z czujka.toml (domyślne uzupełnione przez `konfiguracja`)
    znane: set = field(default_factory=set)  # klucze ofert, które magazyn już ma
    teraz: dt.datetime = field(default_factory=lambda: dt.datetime.now(dt.timezone.utc))
    stan: dict = field(default_factory=dict)  # stan trwały (okna LinkedIna, licznik ciszy), zapisuje `uruchom`
    spij: object = time.sleep
    zapisz_porcje: object = None  # opcjonalny zapis na bieżąco: (wynik, oferty, po_zapisie=None) -> int
    pula: object = None  # pula zapytań LinkedIna (`czujka.pula_linkedin`); brak = własna pula biegu z ustawień portalu
    statystyki: object = None  # liczniki zapytań LinkedIna w tym biegu (`pula_linkedin.Statystyki`)
    kolejka_linkedin: object = None  # kolejka zadań ostatniego biegu LinkedIna (`linkedin_kolejka.Kolejka`)

    def pauza(self, sekundy: float) -> None:
        """Pauza między zapytaniami (tempo portalu), której nie wolno przeciągnąć poza budżet czasu portalu.

        Prawdziwy klient (`Http`) pilnuje budżetu i śpi własnym `spij`; atrapa bez `pauza` (testy) dostaje zwykłe `self.spij`.
        """
        pauza_http = getattr(self.http, "pauza", None)
        (pauza_http or self.spij)(sekundy)

    @property
    def teraz_ms(self) -> int:
        return int(self.teraz.timestamp() * 1000)

    def prog_ms(self, godziny: float) -> int:
        """Granica świeżości: ms epoki sprzed `godziny` godzin."""
        return self.teraz_ms - int(godziny * 3600000)

    def dzis(self) -> str:
        return self.teraz.strftime("%Y-%m-%d")
