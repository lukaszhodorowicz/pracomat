"""Opis jednego ustawienia (`Klucz`) i zamiana tekstu z formularza na wartość do pliku TOML, z walidacją.

Schemat kluczy (`ustawienia_klucze.py`) to lista takich opisów. Tu jest tylko to, co dotyczy jednego klucza:
typ kontrolki, zakres i sprawdzenie wartości. Wartość bez zmian względem pliku przechodzi bez sprawdzania,
żeby stary, dziwny wpis w pliku nie blokował zapisu innych pól.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from automat import harmonogram, sekret
from automat.preferencje_trybu import STARE, TRYBY as TRYBY_KAFLE, tryby

USUN = object()  # wartość „usuń klucz z pliku” (pole opcjonalne zostawione puste)
RX_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
RX_KOD_KRAJU = re.compile(r"^[A-Za-z]{2}$")
RX_GODZINA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TYPY = (
    "tekst",
    "dluga",
    "liczba",
    "ulamek",
    "tak_nie",
    "wybor",
    "podzbior",
    "lista",
    "para",
    "godzina",
    "lista_godzin",
    "godziny",
    "minuty",
    "sekret",
    "grupy",
)


class BladWartosci(ValueError):
    """Wartość z formularza nie przechodzi sprawdzenia; komunikat jest po polsku i trafia do użytkownika."""


@dataclass(frozen=True)
class Klucz:
    """Jedno ustawienie: gdzie leży w plikach, jak je pokazać i jakie wartości przyjmuje."""

    nazwa: str  # name= kontrolki w formularzu (ścieżka klucza z kropkami); jedyne miejsce, gdzie klucz widać
    plik: str  # K kandydat, C czujka, A automat, M modele, O odsiew, W wysyłka na Macu
    sciezka: tuple
    typ: str
    zakladka: str
    sekcja: str
    etykieta: str
    opis: str = ""
    domyslna: object = None
    min: float | None = None
    max: float | None = None
    opcje: tuple = ()  # pary (wartość, napis); przy typie `tekst` to podpowiedzi (datalist)
    wymagane: bool = False
    wzor: str = ""  # "email" | "kod_kraju" | "https" | "http" | "lokalny" (http na tym komputerze z portem) | "" (pusty dozwolony poza wymagane)
    max_dl: int = 200
    min_el: int = 0  # lista: najmniej elementów
    max_el: int | None = None  # lista: najwięcej elementów
    liczby: bool = False  # lista: elementy to liczby całkowite
    malejaco: bool = False  # para: pierwsza liczba nie mniejsza od drugiej
    opcjonalny: bool = False  # puste pole usuwa klucz z pliku
    zwiniete: bool = False  # pole w rozwijanym bloku „zaawansowane”
    kopie: tuple = ()  # dodatkowe miejsca tej samej wartości: pary (plik, ścieżka)

    def miejsca(self) -> tuple:
        """Wszystkie pary (plik, ścieżka), do których trafia ta wartość: główne miejsce i kopie."""
        return ((self.plik, self.sciezka), *self.kopie)


def _tekst(k: Klucz, v: str) -> str:
    v = v.strip()
    if not v:
        if k.wymagane:
            raise BladWartosci("to pole jest wymagane")
        return v
    if len(v) > k.max_dl:
        raise BladWartosci(f"najwyżej {k.max_dl} znaków")
    if k.wzor == "email" and not RX_EMAIL.match(v):
        raise BladWartosci("to nie wygląda na adres e-mail")
    if k.wzor == "kod_kraju":
        if not RX_KOD_KRAJU.match(v):
            raise BladWartosci("wpisz dwuliterowy kod kraju, np. PL")
        return v.upper()
    if k.wzor == "lokalny":
        from automat.konfiguracja import modele_plik  # noqa: PLC0415 — ta sama walidacja co przy odczycie modele.toml

        try:
            return modele_plik.adres_lokalny(v, "na tym komputerze (localhost, 127.0.0.1 albo ::1)")
        except ValueError as e:
            raise BladWartosci(str(e)) from None
    if k.wzor in ("http", "https"):
        schematy = ("http", "https") if k.wzor == "http" else ("https",)
        try:
            adres = urlsplit(v)
            port = adres.port
            poprawny = adres.scheme in schematy and adres.hostname and not any(c.isspace() for c in v) and port != 0
        except ValueError:
            poprawny = False
        if not poprawny:
            format_adresu = "http:// lub https://" if k.wzor == "http" else "https://"
            raise BladWartosci(f"wpisz pełny adres zaczynający się od {format_adresu}")
    return v


def _liczba_tekst(x) -> str:
    return "—" if x is None else (str(int(x)) if float(x).is_integer() else str(x))


def _liczba(k: Klucz, v: str, calkowita: bool = True) -> int | float:
    try:
        x = int(v.strip()) if calkowita else float(v.strip().replace(",", "."))
    except ValueError:
        raise BladWartosci(
            "wpisz liczbę" + (" całkowitą" if calkowita else "")
        ) from None
    if k.min is not None and x < k.min or k.max is not None and x > k.max:
        raise BladWartosci(
            f"liczba ma być z zakresu {_liczba_tekst(k.min)} do {_liczba_tekst(k.max)}"
        )
    return x


def _lista(k: Klucz, tekst: str) -> list:
    el = [linia.strip() for linia in tekst.splitlines() if linia.strip()]
    if k.max_el is not None and any(len(x) > k.max_dl for x in el):
        raise BladWartosci(f"każda pozycja może mieć najwyżej {k.max_dl} znaków")
    if k.liczby:
        try:
            el = [int(x) for x in el]
        except ValueError:
            raise BladWartosci("każda linia ma być liczbą całkowitą") from None
    if len(el) < k.min_el:
        raise BladWartosci(
            f"wpisz co najmniej {k.min_el} {'pozycję' if k.min_el == 1 else 'pozycje'}"
        )
    if k.max_el is not None and len(el) > k.max_el:
        raise BladWartosci(f"wpisz najwyżej {k.max_el} pozycji")
    if len(set(el)) != len(el):
        raise BladWartosci("na liście są powtórzone pozycje")
    return el


def tryb_na_kafle(wartosc) -> tuple[str, ...]:
    """Zamienia wartość klucza `preferencje.tryb_pracy` na zaznaczone kafelki (zdalnie, hybrydowo, biuro)."""
    return tryby(wartosc)


def _parsuj_tryb_pracy(pola: list, obecna) -> object:
    """Zamienia zaznaczone kafelki trybu pracy (albo bezpośrednią wartość TOML) na klucz `preferencje.tryb_pracy`."""
    niepuste = [x.strip() for x in pola if x.strip()]
    if not niepuste:
        raise BladWartosci("wybierz co najmniej jeden tryb pracy")
    if len(niepuste) == 1 and niepuste[0] in STARE:
        return list(STARE[niepuste[0]])
    zgodnosc = dict(zip(("zdalnie", "hybrydowo", "biuro"), TRYBY_KAFLE))
    wybrane = {zgodnosc.get(t, t) for t in niepuste}
    if not wybrane.issubset(TRYBY_KAFLE):
        raise BladWartosci("wybierz jedną z pozycji listy")
    return [t for t in TRYBY_KAFLE if t in wybrane]


def do_pola(k: Klucz, wartosc):
    """Wartość z pliku zamieniona na to, co ma stać w polu formularza (godziny i minuty z sekund)."""
    if k.typ in ("godziny", "minuty") and isinstance(wartosc, (int, float)):
        return int(wartosc // (3600 if k.typ == "godziny" else 60))
    return "" if wartosc is None else wartosc


def _lista_godzin(tekst: str) -> list[str]:
    surowe = [x for x in re.split(r"[\s,;]+", tekst.strip()) if x]
    wynik = []
    for x in surowe:
        try:
            wynik.append(harmonogram.normalizuj_godzine(x))
        except ValueError:
            raise BladWartosci("wpisz godziny w postaci GG:MM, np. 12:00 albo 08:00, 18:00") from None
    if len(set(wynik)) != len(wynik):
        raise BladWartosci("godziny nie mogą się powtarzać")
    return sorted(wynik)


def parsuj(k: Klucz, pola: list, obecna) -> object:
    """Wartość do zapisu z listy tekstów formularza (`pola`), albo BladWartosci; `obecna` to wartość z pliku.

    Zwraca `USUN`, gdy pole opcjonalne jest puste. Wartość równa obecnej wraca bez sprawdzania zakresu.
    """
    ost = pola[-1] if pola else ""
    t = k.typ
    if t == "tak_nie":
        return ost == "1"
    if t == "lista":
        w = _lista(k, ost)
        if (k.zakladka == "filtry" or k.sciezka[0] in ("wzorce_portali", "alarm_ai_portali")) and obecna == w:
            return obecna  # zapisana pusta lista źródła nadal nadpisuje wspólną
        return USUN if not w and k.opcjonalny else w
    if t == "lista_godzin":
        return _lista_godzin(ost)
    if t == "podzbior":
        dozwolone = [str(o[0]) for o in k.opcje]
        w = [x for x in pola if x in dozwolone]
        if len(w) != len([x for x in pola if x]):
            raise BladWartosci("wybrano pozycję spoza listy")
        return w
    if t == "para":
        if len(pola) != 2:
            raise BladWartosci("wpisz dwie liczby")
        a, b = _liczba(k, pola[0]), _liczba(k, pola[1])
        if k.malejaco and a < b:
            raise BladWartosci("pierwsza liczba nie może być mniejsza od drugiej")
        return [a, b]
    if t == "wybor":
        if k.nazwa == "preferencje.tryb_pracy":
            return _parsuj_tryb_pracy(pola, obecna)
        if not ost.strip():
            if k.nazwa == "poziom":
                return k.domyslna  # poziom jest wymagany przez program
            return obecna if obecna in (None, "") else USUN
        for wartosc, _ in k.opcje:
            if str(wartosc) == ost.strip():
                return wartosc
        if obecna is not None and str(obecna) == ost.strip():
            return obecna  # wartość spoza listy, ale niezmieniona (np. poziom 3 ustawiony ręcznie)
        raise BladWartosci("wybierz jedną z pozycji listy")
    if (
        obecna is not None
        and not isinstance(obecna, (list, dict))
        and str(do_pola(k, obecna)) == ost.strip()
    ):
        return obecna
    if t in ("tekst", "dluga"):
        w = _tekst(k, ost)
        return USUN if not w and k.opcjonalny else w
    if t == "liczba":
        if not ost.strip() and k.opcjonalny:
            return USUN
        return _liczba(k, ost)
    if t == "ulamek":
        if not ost.strip() and k.opcjonalny:
            return USUN
        return _liczba(k, ost, calkowita=False)
    if t == "godzina":
        if not RX_GODZINA.match(ost.strip()):
            raise BladWartosci("godzina w postaci GG:MM, np. 18:00")
        return ost.strip()
    if t in ("godziny", "minuty"):
        return _liczba(k, ost) * (3600 if t == "godziny" else 60)
    if t == "sekret":
        s = ost.strip()
        if not s:
            return ""
        if not sekret.ma_przedrostek(s) or not sekret.rozbij(s)[1]:
            rzecz, rzecz_d = ("hasło", "hasła") if "haslo" in k.nazwa else ("klucz", "klucza")
            raise BladWartosci(
                f"wpisz, skąd wziąć {rzecz}: keychain:…, plik:… albo env:…; samego {rzecz_d} tu nie wpisuj"
            )
        return s
    raise BladWartosci(f"nieobsługiwany typ pola: {t}")


def fabryka(zakladka: str):
    """Skrót do pisania schematu: `k(nazwa, plik, typ, sekcja, etykieta, opis, **reszta)`; ścieżka z nazwy po kropkach."""

    def k(nazwa: str, plik: str, typ: str, sekcja: str, etykieta: str, opis: str = "", **reszta) -> Klucz:
        return Klucz(nazwa, plik, tuple(nazwa.split(".")), typ, zakladka, sekcja, etykieta, opis, **reszta)

    return k
