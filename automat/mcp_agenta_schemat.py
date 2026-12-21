"""Schematy JSON i polskie opisy 12 narzędzi MCP zewnętrznego agenta cv-match."""

from __future__ import annotations

from typing import Any


def definicje() -> list[dict[str, Any]]:
    """Lista definicji 12 narzędzi MCP z polskimi nazwami i opisami dla modelu."""
    return [
        {
            "name": "co_czeka",
            "description": (
                "Zwraca listę wszystkiego, co teraz czeka na decyzję: otwarte rozstrzygnięcia "
                "(blokujące i nieblokujące), oferty zatrzymane, oferty czekające na odpowiedzi "
                "oraz oferty do wyboru, wraz z numerem ostatniego zdarzenia i stanem propozycji."
            ),
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "pokaz_oferte",
            "description": (
                "Pokazuje pełne dane jednej oferty: bieżący stan, powód, treść i metadane ogłoszenia, "
                "ocenę, research firmy, listę plików teczki, gotowe CV, list motywacyjny, odpowiedzi "
                "do formularza, rozstrzygnięcia, kroki potoku, historię decyzji i oczekujące propozycje."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {"type": "integer", "description": "Numer tabeli oferty (np. 624 lub 625)."},
                    "wiersz": {"type": "integer", "description": "Numer wiersza oferty."},
                },
                "required": ["tab", "wiersz"],
            },
        },
        {
            "name": "pokaz_rozstrzygniecia",
            "description": (
                "Pokazuje otwarte (lub wszystkie przy `wszystkie=true`) rozstrzygnięcia dla wskazanej "
                "oferty albo zbiorczo wszystkie otwarte rozstrzygnięcia ze wszystkich aktywnych ofert, "
                "gdy pominięto `tab` i `wiersz`."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {"type": "integer", "description": "Numer tabeli oferty (opcjonalny)."},
                    "wiersz": {"type": "integer", "description": "Numer wiersza oferty (opcjonalny)."},
                    "wszystkie": {
                        "type": "boolean",
                        "description": "Gdy true (i podano tab/wiersz), zwraca także zamknięte rozstrzygnięcia.",
                    },
                },
            },
        },
        {
            "name": "odpowiedz",
            "description": (
                "Odpowiada na rozstrzygnięcia (blokujące albo nieblokujące pytania z oceny) dla oferty "
                "albo zostawia pytanie człowiekowi. Zawsze podaj uzasadnienie (skąd to wiesz — np. z bazy "
                "faktów albo rozmowy z właścicielem); gdy nie wiesz, wybierz «zostaw właścicielowi» "
                "(ustaw `dzialanie=\"zostaw_wlascicielowi\"` albo `zostaw_wlascicielowi=true`)."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {"type": "integer", "description": "Numer tabeli oferty."},
                    "wiersz": {"type": "integer", "description": "Numer wiersza oferty."},
                    "uzasadnienie": {
                        "type": "string",
                        "description": "Wymagane: skąd to wiesz albo dlaczego zostawiasz pytanie właścicielowi.",
                    },
                    "odpowiedzi": {
                        "type": "object",
                        "description": (
                            "Mapa `{rozstrzygniecie_id: {dzialanie, wlasne_brzmienie?, powod?, cel?, skrot?, znacznik?}}` "
                            "przy odpowiedzi na jedno lub wiele pytań naraz."
                        ),
                    },
                    "rozstrzygniecie_id": {
                        "type": "string",
                        "description": "Identyfikator pojedynczego rozstrzygnięcia (np. `cv-b1`, `ocena-1`).",
                    },
                    "dzialanie": {
                        "type": "string",
                        "description": (
                            "Wybrane działanie dla pojedynczego rozstrzygnięcia (np. `prawdziwy_a`, `prawdziwy_b`, "
                            "`oba_prawdziwe`, `nowe_brzmienie`, `tak`, `nie`, `odrzuc` albo `zostaw_wlascicielowi`)."
                        ),
                    },
                    "wlasne_brzmienie": {
                        "type": "string",
                        "description": "Własne brzmienie odpowiedzi lub spornej linii bazy (np. dla `nowe_brzmienie`).",
                    },
                    "powod": {"type": "string", "description": "Powód odrzucenia, gdy `dzialanie=\"odrzuc\"`."},
                    "cel": {"type": "string", "description": "Dla `nowe_brzmienie`: `a` albo `b` (domyślnie `a`)."},
                    "skrot": {"type": "string", "description": "Dla `nowe_brzmienie`: opcjonalny skrót linii bazy."},
                    "znacznik": {"type": "string", "description": "Dla `nowe_brzmienie`: `\"\"`, `⛔` albo `⚠`."},
                    "nieblokujace": {
                        "type": "boolean",
                        "description": "Ustaw true dla nieblokujących pytań z oceny (`rozstrzygnij-pytania`).",
                    },
                    "zostaw_wlascicielowi": {
                        "type": "boolean",
                        "description": "Ustaw true, gdy nie wiesz i chcesz zostawić pytanie właścicielowi w panelu.",
                    },
                },
                "required": ["tab", "wiersz", "uzasadnienie"],
            },
        },
        {
            "name": "napisz_cv",
            "description": "Zleca napisanie CV dla wskazanej oferty (albo aktualizację starego CV). Wymaga uzasadnienia.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {"type": "integer", "description": "Numer tabeli oferty."},
                    "wiersz": {"type": "integer", "description": "Numer wiersza oferty."},
                    "uzasadnienie": {"type": "string", "description": "Wymagane uzasadnienie wyboru oferty."},
                    "tryb": {
                        "type": "string",
                        "enum": ["napisz", "mimo", "aktualizuj"],
                        "description": "Tryb zlecenia: `napisz` (domyślnie), `mimo` lub `aktualizuj`.",
                    },
                },
                "required": ["tab", "wiersz", "uzasadnienie"],
            },
        },
        {
            "name": "odrzuc",
            "description": "Odrzuca wskazaną ofertę z powodem z listy albo własnym. Wymaga uzasadnienia.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {"type": "integer", "description": "Numer tabeli oferty."},
                    "wiersz": {"type": "integer", "description": "Numer wiersza oferty."},
                    "uzasadnienie": {"type": "string", "description": "Wymagane uzasadnienie odrzucenia."},
                    "powod": {"type": "string", "description": "Powód odrzucenia z listy panelu."},
                    "powod_wlasny": {"type": "string", "description": "Własny powód odrzucenia, gdy inny nie pasuje."},
                },
                "required": ["tab", "wiersz", "uzasadnienie"],
            },
        },
        {
            "name": "wznow",
            "description": (
                "Wznawia zatrzymaną ofertę. Opcjonalnie obsługuje też kontrolę kanału/linku (`pisz_mimo_to`, "
                "`pisz_z_linkiem`, `zapisz_link_wysylki`) oraz poprawę CV i listu w tej samej teczce według bieżącej bazy faktów (`popraw_cv`). "
                "Wymaga uzasadnienia."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {"type": "integer", "description": "Numer tabeli oferty."},
                    "wiersz": {"type": "integer", "description": "Numer wiersza oferty."},
                    "uzasadnienie": {"type": "string", "description": "Wymagane uzasadnienie wznowienia."},
                    "tryb": {
                        "type": "string",
                        "enum": ["wznow", "pisz_mimo_to", "pisz_z_linkiem", "zapisz_link_wysylki", "popraw_cv"],
                        "description": "Domyślnie `wznow`. Dla linku/kanału użyj `pisz_mimo_to`, `pisz_z_linkiem` lub `zapisz_link_wysylki`.",
                    },
                    "kanal_url": {
                        "type": "string",
                        "description": "Adres http(s) formularza zgłoszeniowego dla `pisz_z_linkiem` lub `zapisz_link_wysylki`.",
                    },
                },
                "required": ["tab", "wiersz", "uzasadnienie"],
            },
        },
        {
            "name": "pokaz_baze",
            "description": (
                "Pokazuje bazę faktów kandydata linia po linii (z polami `plik`, `nr`, `sekcja`, `znacznik`, "
                "`tresc`, `skrot`), listę plików tematów."
            ),
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "slownik_portali",
            "description": (
                "Pokazuje słownik portali (tylko odczyt): jak szuka każdy portal (nazwa stanowiska, fraza, podział portalu "
                "albo bez wyszukiwania z odsiewem filtrem), język fraz, czy portal sam filtruje pracę zdalną, podziały "
                "portalu z datą sprawdzenia i źródłem (z ofert albo z portalu) oraz nazwy stanowisk z ofert z ostatnich "
                "30 dni z liczbą i datą ostatniego wystąpienia. Służy do proponowania słów i portali do szukania."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "stanowisk": {"type": "integer", "description": "Ile najczęstszych nazw stanowisk na portal (domyślnie 100)."},
                },
            },
        },
        {
            "name": "zmien_baze",
            "description": (
                "Zmienia bazę faktów kandydata: dodaje nowy wpis (`dodaj`), zastępuje istniejący po polu `skrot` "
                "(`zastap`) albo usuwa wpis po polu `skrot` (`usun`). Wymaga uzasadnienia."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "operacja": {
                        "type": "string",
                        "enum": ["dodaj", "zastap", "usun"],
                        "description": "Rodzaj zmiany: `dodaj`, `zastap` albo `usun`.",
                    },
                    "uzasadnienie": {"type": "string", "description": "Wymagane: skąd pochodzi fakt lub zmiana."},
                    "plik": {"type": "string", "description": "Ścieżka pliku bazy (wymagana przy `dodaj`)."},
                    "skrot": {"type": "string", "description": "Skrót linii z `pokaz_baze` (wymagany przy `zastap` i `usun`)."},
                    "tresc": {"type": "string", "description": "Treść faktu (wymagana przy `dodaj` i `zastap`)."},
                    "znacznik": {"type": "string", "description": "Opcjonalny znacznik: `\"\"`, `⛔` albo `⚠`."},
                    "sekcja": {"type": "string", "description": "Opcjonalna nazwa sekcji przy `dodaj`."},
                    "tytul": {"type": "string", "description": "Opcjonalny tytuł nowego pliku przy `dodaj`."},
                    "oferta": {"type": "string", "description": "Opcjonalny numer oferty (np. `624/171`)."},
                },
                "required": ["operacja", "uzasadnienie"],
            },
        },
        {
            "name": "uruchom_cykl",
            "description": (
                "Uruchamia w tle pełny cykl pobierania nowych ofert i triażu AI (czujka, odsiew, wybór kolejki, "
                "potok CV, odświeżenie panelu). Uwaga na koszt: cykl wywołuje płatne modele AI (odsiew ofert). "
                "Obowiązuje dzienny limit cykli agentów (`[agent] cykle_dziennie`, domyślnie 3 dziennie; po wyczerpaniu "
                "serwer zwraca błąd 429 z godziną odnowienia). Wymaga niepustego `uzasadnienie`. "
                "W trybie `tylko_proponuje` zapisuje propozycję z przyciskiem uruchomienia w panelu."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "uzasadnienie": {
                        "type": "string",
                        "description": "Wymagane uzasadnienie, dlaczego uruchamiasz cykl teraz zamiast czekać na harmonogram.",
                    },
                },
                "required": ["uzasadnienie"],
            },
        },
        {
            "name": "stan_cyklu",
            "description": (
                "Pokazuje stan bieżącego lub ostatniego cyklu pobierania ofert i triażu: czy cykl trwa, "
                "kto go uruchomił, czas startu i końca, kod wyjścia, ostatnie linie wydruku oraz ile cykli "
                "agenta zostało jeszcze dziś w ramach dziennego limitu."
            ),
            "inputSchema": {"type": "object", "properties": {}},
        },
    ]
