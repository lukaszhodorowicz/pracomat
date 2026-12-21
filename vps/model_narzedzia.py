"""Spis narzędzi agentów bramy modelu: jedyne miejsce, które mówi, co wolno agentowi czytającemu obcą treść.

Agent dostaje przez bramę (`uruchom_agenta`) listę narzędzi (`narzedzia`, np. `Read,Glob,Grep`) i listę zgód
(`dozwolone`, wzorce w zapisie Claude Code). Wolna powłoka (`Bash` bez wzorca), zapis i edycja bez zawężenia
do katalogu są niedozwolone dla żadnego agenta: `sprawdz` odmawia, a test architektury pilnuje, żeby każde
wywołanie agenta brało uprawnienia stąd (`uprawnienia`). Odczyt i zapis plików zawężone są do teczki oferty,
odczyt do katalogu bazy faktów; polecenie dostaje tylko wskazany skrypt (`Bash(python3 <skrypt>:*)`).
Strony WWW pobiera kod albo skrypt `czytaj_strone.py`, nigdy `curl` w rękach modelu.

Spis agentów (nazwa = rodzaj w `uprawnienia`), narzędzia przed zmianą (cv-match-42) → po zmianie:
  research          Bash,Read,Write                → Bash(czytaj_strone.py), Read/Write(teczka), Read(baza faktów)
  filtr-cv-filtr-faktow  Read,Grep,Glob,Bash       → Read/Grep/Glob(teczka, baza), Bash(szukaj-fakt.py)
  filtr-<inny>      Read,Grep,Glob,Bash            → Read/Grep/Glob(teczka, baza), bez Bash
  wysylka           Bash(narzedzia_agenta.py:*)    → bez zmiany (przeniesione do wspólnego spisu)
  odsiew-3b, odsiew-zwiad, odsiew-szkic  Bash      → Bash(czytaj_strone.py)
  odsiew-zwiad-deepseek, odsiew-3b-deepseek  (lokalne web_crawl/http_head) → w tym spisie (`narzedzia_funkcyjne`)
  kanal-strona      Bash                           → bez agenta: kod pobiera stronę, model dostaje tekst w granicach danych
  ocena-wymogow     Read,Write                     → Read(teczka, koszyki), Write(teczka/ocena.json), bez Bash
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import NamedTuple

WRAZLIWE = ("Bash", "Write", "Edit", "MultiEdit", "NotebookEdit")
CZYTANIE = ("Read", "Glob", "Grep")
ZAKRESOWE = WRAZLIWE + CZYTANIE
SKRYPT_CZYTAJ_STRONE = "automat/narzedzia/czytaj_strone.py"
SKRYPT_SZUKAJ_FAKT = "skills/cv-zweryfikuj/bin/szukaj-fakt.py"
SKRYPT_AGENTA_WYSYLKI = "automat/narzedzia_agenta.py"


class NiedozwoloneNarzedzia(Exception):
    """Agent dostałby wolną powłokę albo zapis bez zawężenia."""


class Uprawnienia(NamedTuple):
    """`narzedzia` idzie do `--tools`, `dozwolone` do `--allowedTools` (każdy wzorzec osobno)."""

    narzedzia: str
    dozwolone: tuple


def zgody(dozwolone) -> list:
    """Lista wzorców zgody z napisu (jeden wzorzec) albo listy/krotki; puste i None to pusta lista."""
    if not dozwolone:
        return []
    return [dozwolone] if isinstance(dozwolone, str) else [str(x) for x in dozwolone if x]


def _wzorzec_zbyt_szeroki(narz: str, wzorzec: str) -> bool:
    """Czy wzorzec wewnątrz `Narz(<wzorzec>)` nie zawęża narzędzia (np. `*`, `:*`, `/**`, `//**`)."""
    s = wzorzec.strip()
    if not s or s in ("*", ":*", "**", "/**", "//**", "/"):
        return True
    if narz == "Bash" and s.lstrip(":").strip() in ("*", "**"):
        return True
    if narz in (*CZYTANIE, "Write", "Edit", "MultiEdit", "NotebookEdit"):
        if s.rstrip("*") in ("", "/", "//"):
            return True
    return False


def sprawdz(narzedzia: str, dozwolone=None) -> list:
    """Lista zgód dla agenta; wolny `Bash`, `Write`, `Edit`, `Read`, `Glob`, `Grep` bez zawężonego wzorca to NiedozwoloneNarzedzia."""
    lista = zgody(dozwolone)
    nazwy = [n.strip() for n in (narzedzia or "").split(",") if n.strip()]
    for narz in nazwy:
        if narz in ZAKRESOWE and not any(z.startswith(narz + "(") and z.endswith(")") for z in lista):
            raise NiedozwoloneNarzedzia(
                f"narzędzie {narz} bez zawężenia wzorcem: agent czytający obcą treść nie dostaje wolnego {narz}"
            )
    for z in lista:
        nazwa, sep, reszta = z.partition("(")
        nazwa = nazwa.strip()
        if nazwa in ZAKRESOWE:
            if not sep or not reszta.endswith(")"):
                raise NiedozwoloneNarzedzia(f"zgoda {z} bez wzorca: wolny {nazwa} jest niedozwolony")
            if _wzorzec_zbyt_szeroki(nazwa, reszta[:-1]):
                raise NiedozwoloneNarzedzia(f"zgoda {z} jest zbyt szeroka: wymagane zawężenie do skryptu albo katalogu")
    return lista


def regula(narzedzie: str, sciezka, katalog: bool = True) -> str:
    """`Read(//abs/**)`: ścieżka bezwzględna w zapisie Claude Code (`//` = od korzenia), katalog z podkatalogami."""
    p = str(Path(sciezka).resolve())
    return f"{narzedzie}(/{p}/**)" if katalog else f"{narzedzie}(/{p})"


def skrypt(repo, wzgledna: str, python: str = "python3") -> str:
    """Początek polecenia skryptu z repozytorium, taki sam jak w poleceniu dla agenta (`python3 <repo>/<skrypt>`)."""
    return f"{python} {shlex.quote(f'{repo}/{wzgledna}')}"


def zgoda_skryptu(repo, wzgledna: str, python: str = "python3") -> str:
    """`Bash(python3 <skrypt>:*)`: jedyne polecenie, które agent może uruchomić (z dowolnymi argumentami)."""
    return f"Bash({skrypt(repo, wzgledna, python)}:*)"


def _odczyt(narzedzia, *katalogi) -> list:
    return [regula(n, k) for n in narzedzia for k in katalogi if k]


def _research(repo, teczka, dane, python) -> Uprawnienia:
    z = _odczyt(("Read",), teczka, Path(dane) / "baza-nowa" if dane else None) + [regula("Write", teczka), zgoda_skryptu(repo, SKRYPT_CZYTAJ_STRONE)]
    return Uprawnienia("Bash,Read,Write", tuple(z))


def _filtr(repo, teczka, dane, python, szukaj_fakt: bool) -> Uprawnienia:
    z = _odczyt(CZYTANIE, teczka, Path(dane) / "baza-nowa" if dane else None)
    if szukaj_fakt:
        return Uprawnienia("Read,Glob,Grep,Bash", tuple(z + [zgoda_skryptu(repo, SKRYPT_SZUKAJ_FAKT)]))
    return Uprawnienia("Read,Glob,Grep", tuple(z))


def _wysylka(repo, teczka, dane, python) -> Uprawnienia:
    return Uprawnienia("Bash", (zgoda_skryptu(repo, SKRYPT_AGENTA_WYSYLKI, python),))


def _strony(repo, teczka, dane, python) -> Uprawnienia:
    return Uprawnienia("Bash", (zgoda_skryptu(repo, SKRYPT_CZYTAJ_STRONE),))


def _test_polaczenia(repo, teczka, dane, python) -> Uprawnienia:
    return Uprawnienia("Read", (regula("Read", teczka / "proba-mcp.txt", katalog=False),))


def _ocena_wymogow(repo, teczka, dane, python) -> Uprawnienia:
    z = _odczyt(("Read",), teczka, dane) + [regula("Write", Path(teczka) / "ocena.json", katalog=False)]
    return Uprawnienia("Read,Write", tuple(z))


SPIS = {
    "agent-ai-test": _test_polaczenia,
    "research": _research,
    "filtr-cv-filtr-faktow": lambda *a: _filtr(*a, szukaj_fakt=True),
    "filtr": lambda *a: _filtr(*a, szukaj_fakt=False),  # pozostałe filtry (języka, jasności, krytyk, deklaracji): nazwa `filtr-<nazwa>`
    "wysylka": _wysylka,
    "odsiew-3b": _strony,
    "odsiew-zwiad": _strony,
    "odsiew-szkic": _strony,
    "ocena-wymogow": _ocena_wymogow,
}


def uprawnienia(agent: str, repo, teczka=None, dane=None, python: str = "python3") -> Uprawnienia:
    """Uprawnienia agenta o nazwie ze spisu (`filtr-<nazwa>` bierze wspólną regułę filtrów); nieznany to KeyError."""
    budowa = SPIS.get(agent) or (SPIS["filtr"] if agent.startswith("filtr-") else None)
    if budowa is None:
        raise KeyError(f"agent {agent!r} nie ma wpisu w spisie narzędzi (vps/model_narzedzia.py)")
    wynik = budowa(repo, teczka, dane, python)
    sprawdz(*wynik)
    return wynik


_NARZEDZIA_DEEPSEEK = (
    {
        "type": "function",
        "function": {
            "name": "web_crawl",
            "description": "Pobiera strony internetowe (renderuje skrypty) i zwraca ich treść jako markdown.",
            "parameters": {
                "type": "object",
                "properties": {
                    "urls": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista adresów do pobrania (max 5 na wywołanie)",
                    },
                },
                "required": ["urls"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "http_head",
            "description": (
                "Sprawdza kod odpowiedzi HTTP i przekierowania adresu — tanio, bez pobierania treści. "
                "Używaj, żeby szybko odsiać adresy nieistniejące (404) i potwierdzić działające (200)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "urls": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista adresów do sprawdzenia (max 8 na wywołanie)",
                    },
                },
                "required": ["urls"],
            },
        },
    },
)

def _funkcja(nazwa, opis, pola, wymagane=()):
    return {
        "type": "function",
        "function": {
            "name": nazwa, "description": opis,
            "parameters": {
                "type": "object", "properties": pola, "required": list(wymagane),
                "additionalProperties": False,
            },
        },
    }


def _narzedzia_katalogu():
    # Stany panelu zależą od modułów modelu, więc pobieramy je dopiero przy budowie schematu.
    from automat.oferty_stan import KLUCZE_STANOW

    return (
        _funkcja("szukaj_ofert", "Wyszukuje w katalogu. Zwraca najwyżej 30 ofert, bez opisów.", {
            "okres": {"type": "string", "enum": ["dzis", "wczoraj", "dzis_wczoraj", "7dni", "30dni", "wszystkie"]},
            "zrodla": {"type": "array", "items": {"type": "string"},
                       "description": "Klucze portali, np. pracuj, linkedin. Wielkość liter nie ma znaczenia."},
            "ocena_od": {"type": "number", "minimum": 0, "maximum": 100},
            "stany": {"type": "array", "items": {"type": "string", "enum": list(KLUCZE_STANOW)},
                      "description": "Klucze stanu panelu."},
            "slowa_w_tytule": {"type": "string", "maxLength": 200, "description": "Wszystkie podane słowa muszą być w tytule."},
            "slowa_w_opisie": {"type": "string", "maxLength": 200, "description": "Wszystkie podane słowa muszą być w opisie."},
            "sortuj": {"type": "string", "enum": ["data", "ocena"]},
            "limit": {"type": "integer", "minimum": 1, "maximum": 30},
        }),
        _funkcja("pokaz_oferte", "Zwraca krótki opis jednej oferty.", {
            "id": {"type": "string", "description": "Numer oferty w formacie tabela/wiersz albo sam numer wiersza, jeśli jest jednoznaczny."},
        }, ("id",)),
        _funkcja("praca_automatu_teraz", "Odczytuje bieżące pisanie CV, kolejkę, harmonogram szukania i ostatnie zatrzymania.", {}),
    )


SPIS_FUNKCYJNY = {
    "agent_katalogu": _narzedzia_katalogu,
    "odsiew-zwiad-deepseek": _NARZEDZIA_DEEPSEEK,
    "odsiew-3b-deepseek": _NARZEDZIA_DEEPSEEK,
}


def narzedzia_funkcyjne(agent: str, *, anthropic: bool = False) -> list[dict]:
    """Lista definicji narzędzi funkcyjnych (JSON Schema) ze spisu dla agentów spoza CLI (np. DeepSeek)."""
    if agent not in SPIS_FUNKCYJNY:
        raise KeyError(f"agent funkcyjny {agent!r} nie ma wpisu w spisie narzędzi (vps/model_narzedzia.py)")
    wpis = SPIS_FUNKCYJNY[agent]
    narzedzia = wpis() if callable(wpis) else wpis
    if anthropic:
        return [
            {"name": d["name"], "description": d["description"], "input_schema": d["parameters"]}
            for d in (t["function"] for t in narzedzia)
        ]
    return [dict(t) for t in narzedzia]
