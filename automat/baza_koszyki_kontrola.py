"""Sprawdza umowę odpowiedzi i spójność numerów zdań w krokach K4, K5 i K9."""

from automat.brama import BladOdpowiedzi

# D-2026-12-13-03; właściciel 13.12: próg zostaje w poleceniu
PROG_PEWNOSCI = 5


def _sprawdz_numer(nr, dozwolone, widziane, krok):
    if type(nr) is not int:
        raise BladOdpowiedzi(f"{krok}: niepoprawny numer zdania {nr!r}")
    if nr not in dozwolone:
        raise BladOdpowiedzi(f"{krok}: zdanie {nr} jest spoza wejścia")
    if nr in widziane:
        raise BladOdpowiedzi(f"{krok}: zdanie {nr} występuje powtórzone")
    widziane.add(nr)


def sprawdz_przypisanie(odpowiedz, dozwolone_numery, koszyk):
    """Weryfikuje odpowiedź K4 dla jednego koszyka."""
    sprawdz_wybor(odpowiedz, dozwolone_numery, koszyk["nazwa"], f"K4, koszyk {koszyk['nr']}")


def sprawdz_wybor(odpowiedz, dozwolone_numery, nazwa, krok):
    """Weryfikuje nazwę koszyka i numery wybrane z wejścia."""
    if (
        not isinstance(odpowiedz, dict)
        or odpowiedz.keys() != {"koszyk", "zdania"}
        or odpowiedz["koszyk"] != nazwa
        or not isinstance(odpowiedz["zdania"], list)
    ):
        raise BladOdpowiedzi(f"{krok}: odpowiedź musi podać nazwę tego koszyka i listę numerów zdań")
    widziane = set()
    for nr in odpowiedz["zdania"]:
        _sprawdz_numer(nr, dozwolone_numery, widziane, krok)


def sprawdz_dopisanie(odpowiedz, dozwolone_numery, liczba_koszykow):
    """Weryfikuje jedną decyzję K5 dla każdego zdania z wejścia."""
    if (
        not isinstance(odpowiedz, dict)
        or odpowiedz.keys() != {"zdania"}
        or not isinstance(odpowiedz["zdania"], list)
    ):
        raise BladOdpowiedzi("K5: odpowiedź musi zawierać listę decyzji w polu „zdania”")
    dozwolone = set(dozwolone_numery)
    widziane = set()
    for miejsce, decyzja in enumerate(odpowiedz["zdania"], start=1):
        if not isinstance(decyzja, dict) or decyzja.keys() != {
            "nr", "najlepszy_koszyk", "pewnosc", "dopisane", "powod",
        }:
            raise BladOdpowiedzi(f"K5: decyzja {miejsce} ma niepoprawny kształt")
        nr = decyzja["nr"]
        _sprawdz_numer(nr, dozwolone, widziane, "K5")
        koszyk, pewnosc = decyzja["najlepszy_koszyk"], decyzja["pewnosc"]
        if type(koszyk) is not int or not 1 <= koszyk <= liczba_koszykow:
            raise BladOdpowiedzi(f"K5: zdanie {nr} wskazuje niepoprawny numer koszyka {koszyk!r}")
        if type(pewnosc) is not int or not 1 <= pewnosc <= 10:
            raise BladOdpowiedzi(f"K5: zdanie {nr} musi mieć pewność całkowitą od 1 do 10")
        if decyzja["dopisane"] is not (pewnosc > PROG_PEWNOSCI):
            raise BladOdpowiedzi(f"K5: zdanie {nr} ma pole „dopisane” niezgodne z progiem {PROG_PEWNOSCI}")
        powod = decyzja["powod"]
        if not isinstance(powod, str) or not powod.strip():
            raise BladOdpowiedzi(f"K5: zdanie {nr} musi mieć niepusty powód")
        try:
            powod.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise BladOdpowiedzi(f"K5: zdanie {nr} ma powód spoza UTF-8") from exc
    brak = dozwolone - widziane
    if brak:
        raise BladOdpowiedzi(f"K5: brak decyzji dla zdania {min(brak)}")


def sprawdz_decyzje(odpowiedz, dozwolone_numery, numery_koszykow, krok):
    """Weryfikuje dokładnie jedną decyzję K9 dla każdego zdania i koszyk z listy z polecenia."""
    if (
        not isinstance(odpowiedz, dict)
        or odpowiedz.keys() != {"decyzje"}
        or not isinstance(odpowiedz["decyzje"], list)
    ):
        raise BladOdpowiedzi(f"{krok}: odpowiedź musi zawierać listę decyzji w polu „decyzje”")
    dozwolone = set(dozwolone_numery)
    widziane = set()
    for miejsce, decyzja in enumerate(odpowiedz["decyzje"], start=1):
        if not isinstance(decyzja, dict) or decyzja.keys() != {"nr", "koszyk"}:
            raise BladOdpowiedzi(f"{krok}: decyzja {miejsce} ma niepoprawny kształt")
        nr, koszyk = decyzja["nr"], decyzja["koszyk"]
        _sprawdz_numer(nr, dozwolone, widziane, krok)
        if type(koszyk) is not int or koszyk not in numery_koszykow:
            raise BladOdpowiedzi(f"{krok}: zdanie {nr} wskazuje koszyk {koszyk!r} spoza listy")
    brak = dozwolone - widziane
    if brak:
        raise BladOdpowiedzi(f"{krok}: brak decyzji dla zdania {min(brak)}")


def sprawdz_rozlacznosc(koszyki, krok):
    """Zwraca przypisane numery, jeśli każde zdanie leży najwyżej w jednym koszyku."""
    przypisane = {}
    for koszyk, numery in koszyki.items():
        for nr in numery:
            if nr in przypisane:
                raise BladOdpowiedzi(
                    f"{krok}: zdanie {nr} powtórzono w koszykach {przypisane[nr]} i {koszyk}"
                )
            przypisane[nr] = koszyk
    return set(przypisane)


def podsumuj(koszyki, wszystkie_numery, krok):
    """Zwraca liczbę przypisanych i numery pozostałe w kolejności wejścia."""
    przypisane = sprawdz_rozlacznosc(koszyki, krok)
    wszystkie_numery = list(wszystkie_numery)
    spoza = przypisane - set(wszystkie_numery)
    if spoza:
        raise BladOdpowiedzi(f"{krok}: zdanie {min(spoza)} jest spoza wejścia")
    return len(przypisane), [nr for nr in wszystkie_numery if nr not in przypisane]
