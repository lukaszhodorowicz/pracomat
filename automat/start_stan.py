"""Stan kreatora pierwszego uruchomienia: zrobione kroki, ostatnio otwarty krok, szkice pól i wynik połączenia z modelem.

Wszystko leży w pliku `.kreator-stan.json` obok konfiguracji (zapis atomowy), więc przerwanie nic nie psuje, a powrót
trafia w ten sam krok. Krok 0 (powitanie) zalicza się po zielonych sprawdzeniach, krok 3 po udanej próbnej odpowiedzi
modelu, krok 2 po zapisie ustawień w rozmowie z asystentem, krok 4 po zapisie albo „Pomiń”. Kroki 1, 4 i 5 liczą się
też z plików (karta kandydata, lista narzędzi, zatwierdzone fakty w bazie). Szkic to pola formularza zachowane przy „Wstecz”, bez sekretów.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import tomllib

from automat import baza_gotowosc
from automat import ustawienia_schemat as us

NAZWA_PLIKU = ".kreator-stan.json"
POWITANIE = 0  # krok przed paskiem siedmiu kroków: sprawdzenia instalacji
# (numer, tytuł, podpis w pasku) w kolejności przechodzenia. Numer to adres `/start/<n>` i klucz zapisanego stanu,
# a miejsce w pasku daje `pozycja`: najpierw model i CV, bo rozmowa „Czego szukasz” (krok 2) zna już Twoje CV
# (decyzja właściciela z 18.12). Krok 5 („Twoje CV”) to gotowy ekran bazy faktów pod adresem /start/5.
KROKI = (
    (1, "Kim jesteś", "dane do formularzy i listów"),
    (3, "Model AI", "który model pracuje za Ciebie"),
    (5, "Twoje CV", "plik albo tekst, fakty, kilka pytań"),
    (2, "Czego szukasz", "rozmowa z asystentem: frazy i portale"),
    (4, "Narzędzia", "czego brak nie dyskwalifikuje"),
    (6, "Samodzielność", "co robię sam i jak często"),
    (7, "Próba", "na sucho, potem pierwsze oferty"),
)
KOLEJNOSC = tuple(n for n, _, _ in KROKI)
LICZBA = len(KROKI)
POLA_POMIJANE = ("znacznik", "klucz_api", "kod_claude", "wstecz", "polacz", "pomin")  # nie trafiają do szkicu


def pozycja(n: int) -> int:
    """Miejsce kroku `n` w pasku (1-7), pokazywane jako „Krok X z 7”."""
    return KOLEJNOSC.index(n) + 1


def nastepny(n: int) -> int:
    """Krok po kroku `n` (po ostatnim: ostatni)."""
    i = KOLEJNOSC.index(n)
    return KOLEJNOSC[min(i + 1, LICZBA - 1)]


def poprzedni(n: int) -> int:
    """Krok przed krokiem `n`; przed pierwszym jest powitanie."""
    i = KOLEJNOSC.index(n)
    return KOLEJNOSC[i - 1] if i else POWITANIE


def plik_stanu(kon) -> Path:
    return Path(kon.katalog) / NAZWA_PLIKU


def odczytaj(kon) -> dict:
    """Cały zapisany stan kreatora; brak albo uszkodzony plik to pusty słownik."""
    try:
        dane = json.loads(plik_stanu(kon).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dane if isinstance(dane, dict) else {}


def _zapisz(kon, dane: dict) -> None:
    cel = plik_stanu(kon)
    fd, tmp = tempfile.mkstemp(dir=cel.parent, prefix=f".{cel.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dane, f, ensure_ascii=False)
        os.replace(tmp, cel)
    finally:
        Path(tmp).unlink(missing_ok=True)


def ustaw(kon, klucz: str, wartosc) -> None:
    """Zapisuje jedno pole stanu; `None` je usuwa. Bez zmiany wartości plik zostaje nietknięty."""
    dane = odczytaj(kon)
    if dane.get(klucz) == wartosc:
        return
    if wartosc is None:
        dane.pop(klucz, None)
    else:
        dane[klucz] = wartosc
    _zapisz(kon, dane)


def _zapisane(kon) -> set:
    try:
        return {int(n) for n in odczytaj(kon).get("zrobione", [])}
    except (TypeError, ValueError):
        return set()


def oznacz(kon, n: int) -> None:
    """Zapamiętuje, że krok `n` jest zrobiony."""
    ustaw(kon, "zrobione", sorted(_zapisane(kon) | {n}))


def cofnij(kon, n: int) -> None:
    """Zdejmuje zaliczenie kroku `n` (np. po zmianie dostawcy modelu bez próby odpowiedzi)."""
    ustaw(kon, "zrobione", sorted(_zapisane(kon) - {n}))


def fakty_w_bazie(kon) -> int:
    """Liczba zatwierdzonych faktów w bazie kandydata (0, gdy bazy jeszcze nie ma)."""
    try:
        return int(baza_gotowosc.gotowosc(baza_gotowosc.dane_z_konfiguracji(kon))["fakty"])
    except Exception:  # noqa: BLE001 — zepsuta konfiguracja ścieżek nie może wywrócić paska kroków
        return 0


def _z_plikow(kon) -> set:
    wynik, pliki = set(), us.sciezki_plikow(kon)
    if pliki["K"].is_file():
        wynik.add(1)
    try:
        lista = tomllib.loads(pliki["O"].read_text(encoding="utf-8")).get("narzedzia_bez_odrzutu")
        if isinstance(lista, list) and lista:
            wynik.add(4)
    except (OSError, tomllib.TOMLDecodeError):
        pass
    if fakty_w_bazie(kon):
        wynik.add(5)
    return wynik


def zrobione(kon) -> set:
    """Zrobione kroki paska (1-7); powitanie ma własne pytanie `powitanie_zaliczone`."""
    return (_zapisane(kon) | _z_plikow(kon)) - {POWITANIE}


def powitanie_zaliczone(kon) -> bool:
    return POWITANIE in _zapisane(kon)


def pierwszy_niezrobiony(kon) -> int:
    """Numer pierwszego niezrobionego kroku; gdy wszystkie są zrobione, ostatni (próba)."""
    z = zrobione(kon)
    return next((n for n in KOLEJNOSC if n not in z), KOLEJNOSC[-1])


def krok_powrotu(kon) -> int:
    """Krok dla `/start`: powitanie do zaliczenia sprawdzeń, potem ostatnio otwarty krok, a bez niego pierwszy niezrobiony."""
    if not powitanie_zaliczone(kon):
        return POWITANIE
    ostatni = odczytaj(kon).get("ostatni")
    return ostatni if isinstance(ostatni, int) and 1 <= ostatni <= LICZBA else pierwszy_niezrobiony(kon)


def zapamietaj_krok(kon, n: int) -> None:
    """Zapamiętuje otwarty krok, żeby powrót do kreatora trafił w to samo miejsce."""
    ustaw(kon, "ostatni", n)


def szkic(kon, n: int) -> dict | None:
    """Pola formularza kroku `n` zachowane przy „Wstecz” ({nazwa: [wartości]}) albo None."""
    s = (odczytaj(kon).get("szkice") or {}).get(str(n))
    return s if isinstance(s, dict) and s else None


def zapisz_szkic(kon, n: int, pola: dict | None) -> None:
    """Zachowuje wpisane pola kroku `n` (bez sekretów i pól technicznych); `None` kasuje szkic po udanym zapisie."""
    szkice = dict(odczytaj(kon).get("szkice") or {})
    if pola is None:
        szkice.pop(str(n), None)
    else:
        szkice[str(n)] = {
            k: list(v) for k, v in pola.items() if k not in POLA_POMIJANE and not k.startswith("mt.")
        }
    ustaw(kon, "szkice", szkice or None)


def polaczenie(kon) -> dict:
    """Wynik ostatniej próbnej odpowiedzi modelu: {"dostawca", "opis"}; pusty słownik, gdy żadna się nie udała."""
    p = odczytaj(kon).get("polaczenie")
    return p if isinstance(p, dict) else {}


def zapisz_polaczenie(kon, dostawca: str | None, opis: str = "", odcisk: str = "") -> None:
    """Zapisuje udaną próbę (z odciskiem klucza API) albo ją kasuje (`dostawca=None`)."""
    ustaw(kon, "polaczenie", None if dostawca is None else {"dostawca": dostawca, "opis": opis, "odcisk": odcisk})
