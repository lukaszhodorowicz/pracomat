"""Schemat ustawień w działaniu: gdzie leżą pliki, odczyt wartości, zamiana pól formularza na zmiany w plikach, pokrycie kluczy.

`zbierz_zmiany` bierze pola jednej zakładki i zwraca, co zapisać w którym pliku (albo błędy do pokazania przy polach).
`braki_pokrycia` sprawdza wzory z katalogu: każdy klucz ma kontrolkę w schemacie albo powód w `POZA`.
Sam zapis do plików robi `ustawienia_zapis.py`; ten moduł niczego nie zapisuje.
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from pathlib import Path

from automat import harmonogram
from automat.konfiguracja_mac import zgodnosc_limitow
from automat import ustawienia_klucze as uk
from automat import ustawienia_klucze_modele as ukm
from automat.ustawienia_typy import USUN, BladWartosci, Klucz, parsuj

RX_GRUPA = re.compile(r"^[A-Za-z0-9_-]{1,30}$")
PREFIKS_GRUP = "portale.linkedin.grupy"
NOWA_NAZWA, NOWE_FRAZY = f"{PREFIKS_GRUP}._nowa_nazwa", f"{PREFIKS_GRUP}._nowe_frazy"


# domyślne, które czytnik wylicza z innych pól (a nie ma stałej): kanał poczty bez pola jest włączony, gdy sekcja ma host
WYLICZONE = {
    "poczta.wlaczona": lambda dane: bool((dane.get("poczta") or {}).get("host")),
    "harmonogram.co": harmonogram.wyliczone_co,
}


class BladPliku(Exception):
    """Plik ustawień nie istnieje albo ma błąd składni (komunikat bez nazwy pliku, do pokazania na stronie)."""


class BrakPliku(BladPliku):
    """Pliku ustawień nie ma na tym komputerze (to nie błąd: część ustawień bywa na innym komputerze)."""


def sciezki_plikow(kon) -> dict:
    """Ścieżki plików ustawień po literze (A, C, K, M, O, S, W); plik może nie istnieć."""
    katalog = Path(kon.katalog)
    sc = kon.dane.get("sciezki") or {}

    def sciezka(nazwa: str, klucz: str) -> Path:
        return Path(sc.get(klucz) or katalog / nazwa).expanduser()

    from automat.konfiguracja import modele_plik  # noqa: PLC0415 — wspólny moduł z vps/

    return {
        "A": Path(kon.plik) if getattr(kon, "plik", None) else katalog / "automat.toml",
        "C": sciezka("czujka.toml", "czujka"),
        "O": sciezka("odsiew.toml", "odsiew"),
        "K": sciezka("kandydat.toml", "kandydat"),
        "S": sciezka("systemy.toml", "systemy"),
        "M": modele_plik.znajdz(katalog_obok=katalog) or katalog / "modele.toml",
        "W": Path(
            os.environ.get("CV_MATCH_MAC_CONFIG") or katalog / "wysylka-mac.toml"
        ).expanduser(),
    }

def wczytaj(plik: Path) -> tuple:
    """(dane, czas modyfikacji w ns) pliku TOML albo BladPliku."""
    try:
        st = plik.stat()
        return zgodnosc_limitow(tomllib.loads(plik.read_text(encoding="utf-8"))), st.st_mtime_ns
    except OSError:
        raise BrakPliku("nie ma jeszcze tych ustawień na tym komputerze") from None
    except tomllib.TOMLDecodeError as e:
        raise BladPliku(
            f"plik z tymi ustawieniami ma błąd i nie da się go pokazać ({e})"
        ) from None
    except UnicodeDecodeError:
        raise BladPliku("plik z tymi ustawieniami nie jest zapisany w UTF-8 i nie da się go pokazać") from None


def pobierz(dane: dict, sciezka: tuple):
    """Wartość pod ścieżką albo None, gdy jej nie ma w pliku."""
    cel = dane
    for czesc in sciezka:
        if not isinstance(cel, dict) or czesc not in cel:
            return None
        cel = cel[czesc]
    return cel


def obecna(k: Klucz, dane: dict):
    """Wartość z pliku, a gdy jej tam nie ma, domyślna ze schematu."""
    w = pobierz(dane, k.sciezka)
    if k.nazwa == "agent_oferty.prompt":
        return ukm.pytania_agenta(w)
    if w is None and k.nazwa in WYLICZONE:
        return WYLICZONE[k.nazwa](dane)
    return k.domyslna if w is None else w


def grupy_z_pliku(dane: dict) -> list:
    """Grupy LinkedIna w kolejności szukania: pary (nazwa, lista fraz)."""
    li = pobierz(dane, ("portale", "linkedin")) or {}
    return [
        (g, list((li.get("grupy") or {}).get(g) or []))
        for g in li.get("kolejnosc") or []
    ]


def _zmiany_grup(pola: dict, dane: dict, bledy: dict) -> dict:
    """Zmiany dla grup LinkedIna: frazy każdej grupy, nowa grupa i nowa kolejność."""
    stare, zm, kolejnosc = grupy_z_pliku(dane), {}, []
    for g, frazy in stare:
        if (
            f"{PREFIKS_GRUP}.{g}" not in pola
        ):  # pola nie ma w formularzu: grupy nie ruszam (usuwa tylko puste pole)
            kolejnosc.append(g)
            continue
        tekst = pola[f"{PREFIKS_GRUP}.{g}"][-1]
        nowe = [x.strip() for x in tekst.splitlines() if x.strip()]
        if nowe:
            kolejnosc.append(g)
        if nowe != frazy:
            zm[("portale", "linkedin", "grupy", g)] = nowe or USUN
    nazwa = (pola.get(NOWA_NAZWA) or [""])[-1].strip()
    frazy = [
        x.strip() for x in (pola.get(NOWE_FRAZY) or [""])[-1].splitlines() if x.strip()
    ]
    if nazwa or frazy:
        if not RX_GRUPA.match(nazwa):
            bledy[NOWA_NAZWA] = (
                "nazwa grupy: do 30 znaków, tylko litery bez polskich znaków, cyfry, - i _"
            )
        elif nazwa in dict(stare):
            bledy[NOWA_NAZWA] = "grupa o tej nazwie już jest"
        elif not frazy:
            bledy[NOWE_FRAZY] = "wpisz co najmniej jedno stanowisko nowej grupy"
        else:
            zm[("portale", "linkedin", "grupy", nazwa)] = frazy
            kolejnosc.append(nazwa)
    if wyslana := pola.get("portale.linkedin.kolejnosc"):
        na_liscie = [g.strip() for g in wyslana[-1].splitlines() if g.strip()]
        stare_nazwy = {g for g, _ in stare}
        if len(set(na_liscie)) != len(na_liscie) or not set(na_liscie) <= (stare_nazwy | set(kolejnosc)):
            bledy["portale.linkedin.kolejnosc"] = "Podaj różne nazwy istniejących grup."
        else:
            kolejnosc = [g for g in na_liscie if g in kolejnosc] + [g for g in kolejnosc if g not in na_liscie]
    if kolejnosc != [g for g, _ in stare]:
        zm[("portale", "linkedin", "kolejnosc")] = kolejnosc
    return zm


def _krzyzowe(ef, bledy: dict) -> None:
    """Zależności między polami (`ef(nazwa)` daje wartość po zmianie)."""
    zas, suf = ef("portale.linkedin.okno_zasiew_s"), ef("portale.linkedin.okno_sufit_s")
    if isinstance(zas, int) and isinstance(suf, int) and suf < zas:
        bledy["portale.linkedin.okno_sufit_s"] = (
            "nie może być mniej niż czas pierwszego szukania grupy"
        )
    if ef("przegladarka.rodzaj") == "chrome":
        for n in ("przegladarka.program", "przegladarka.profil"):
            if not ef(n):
                bledy[n] = "przy Chrome to pole jest wymagane"
    if ef("poczta.wlaczona") is True:
        for n in ("poczta.host", "poczta.nadawca", "poczta.haslo"):
            if not ef(n):
                bledy[n] = "przy włączonej poczcie to pole jest wymagane"
    tryb_h, co_h, jedn_h, godz_h = (
        ef("harmonogram.tryb"),
        ef("harmonogram.co"),
        ef("harmonogram.jednostka"),
        ef("harmonogram.godziny"),
    )
    if isinstance(co_h, int) and jedn_h == "minut" and not (harmonogram.MIN_MINUT <= co_h <= harmonogram.MAX_MINUT):
        bledy["harmonogram.co"] = f"przy minutach wpisz liczbę od {harmonogram.MIN_MINUT} do {harmonogram.MAX_MINUT}"
    if isinstance(co_h, int) and jedn_h == "godzin" and not (harmonogram.MIN_GODZIN <= co_h <= harmonogram.MAX_GODZIN):
        bledy["harmonogram.co"] = f"przy godzinach wpisz liczbę od {harmonogram.MIN_GODZIN} do {harmonogram.MAX_GODZIN}"
    if tryb_h == "godziny" and not godz_h:
        bledy["harmonogram.godziny"] = "wpisz co najmniej jedną godzinę, np. 12:00"


def zbierz_zmiany(klucze: tuple, pola: dict, dane: dict) -> tuple:
    """(zmiany, błędy): zmiany to {plik: {ścieżka: wartość albo USUN}}, błędy to {nazwa pola: komunikat}.

    `dane` to odczytane pliki {litera: słownik}; klucze plików, których nie ma w `dane`, są pomijane.
    Do zmian wchodzą tylko wartości różne od obecnych (efektywnych: z pliku albo domyślnych).
    """
    zmiany: dict = {}
    bledy: dict = {}
    nowe: dict = {}
    for k in klucze:
        if k.plik not in dane:
            continue
        if k.typ == "grupy":
            for sc, w in _zmiany_grup(pola, dane[k.plik], bledy).items():
                zmiany.setdefault(k.plik, {})[sc] = w
            continue
        if k.nazwa == "portale.linkedin.kolejnosc":
            continue  # edytowana razem z grupami
        if k.nazwa not in pola:
            bledy[k.nazwa] = "w formularzu brakuje tego pola"
            continue
        ob = obecna(k, dane[k.plik])
        try:
            w = parsuj(k, pola[k.nazwa], ob)
            if k.nazwa == "przegladarka.rodzaj" and w is USUN:
                dozwolone = dict(ukm.dostepne_przegladarki())
                if k.domyslna not in dozwolone:
                    w = next(iter(dozwolone))
        except BladWartosci as e:
            bledy[k.nazwa] = str(e)
            continue
        nowe[k.nazwa] = k.domyslna if w is USUN else w  # po usunięciu klucza program użyje swojej domyślnej
        for p, s in k.miejsca():
            if p not in dane:
                continue
            tam = pobierz(dane[p], s)
            if w is USUN:
                zapisac = tam is not None
            elif tam is None:
                zapisac = (
                    w != ob
                )  # klucza nie ma w pliku: dopisuję tylko to, co różni się od obowiązującej wartości
            else:
                zapisac = tam != w
            if zapisac:
                zmiany.setdefault(p, {})[s] = w
    if not bledy:
        nowy_rodzaj = zmiany.get("W", {}).get(("przegladarka", "rodzaj"))
        if nowy_rodzaj and nowy_rodzaj not in {o for o, _ in ukm.dostepne_przegladarki(sys.platform)}:
            bledy["przegladarka.rodzaj"] = "Safari działa tylko na macOS — na tym komputerze wybierz Chrome."
        ef = lambda n: nowe[n] if n in nowe else _efektywna(n, dane)  # noqa: E731
        _krzyzowe(ef, bledy)
    if not bledy and _migrowac_co_minut(dane, zmiany):
        zm_a = zmiany.setdefault("A", {})
        for pole in ("tryb", "co", "jednostka", "godziny"):
            nazwa = f"harmonogram.{pole}"
            zm_a[("harmonogram", pole)] = nowe[nazwa] if nazwa in nowe else _efektywna(nazwa, dane)
        zm_a[("harmonogram", "co_minut")] = USUN
    return zmiany, bledy


def _migrowac_co_minut(dane: dict, zmiany: dict) -> bool:
    """Prawda, gdy plik automatu ma stary klucz `[harmonogram] co_minut`, a w zmianach jest któreś pole harmonogramu."""
    harm = (dane.get("A") or {}).get("harmonogram")
    return isinstance(harm, dict) and "co_minut" in harm and any(
        sc[0] == "harmonogram" for sc in zmiany.get("A", {})
    )


def _efektywna(nazwa: str, dane: dict):
    k = uk.po_nazwie().get(nazwa)
    return obecna(k, dane[k.plik]) if k and k.plik in dane else None


def _pasuje(wzorzec: tuple, sciezka: tuple) -> bool:
    if wzorzec and wzorzec[-1] == "**":
        glowa = wzorzec[:-1]
        return len(sciezka) >= len(glowa) and all(
            w in ("*", s) for w, s in zip(glowa, sciezka)
        )
    return len(wzorzec) == len(sciezka) and all(
        w in ("*", s) for w, s in zip(wzorzec, sciezka)
    )


def _liscie(dane: dict, prefiks: tuple = ()):
    for n, w in dane.items():
        if isinstance(w, dict):
            yield from _liscie(w, (*prefiks, n))
        else:
            yield (*prefiks, n)


def pokryty(plik: str, sciezka: tuple) -> bool:
    """Czy klucz ma kontrolkę w schemacie albo powód w liście „poza ekranem”."""
    for k in uk.KLUCZE:
        if k.typ == "grupy":
            if plik == k.plik and (
                _pasuje(("portale", "linkedin", "grupy", "**"), sciezka)
                or sciezka == ("portale", "linkedin", "kolejnosc")
            ):
                return True
        elif (plik, sciezka) in k.miejsca():
            return True
    return any(p == plik and _pasuje(w, sciezka) for p, w, _ in uk.POZA)


def braki_pokrycia(katalog) -> list:
    """Klucze z plików konfiguracji w katalogu, których nie obejmuje ani schemat, ani lista „poza ekranem”."""
    wynik = []
    for litera, nazwa in uk.PLIKI_NAZWY.items():
        plik = Path(katalog) / nazwa
        if not plik.is_file():
            continue
        dane = zgodnosc_limitow(tomllib.loads(plik.read_text(encoding="utf-8")))
        wynik += [
            f"{nazwa}: {'.'.join(s)}" for s in _liscie(dane) if not pokryty(litera, s)
        ]
    return sorted(wynik)
