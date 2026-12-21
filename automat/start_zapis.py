"""Zapis kroków kreatora (1, 3, 4 i 6; krok 2 „Czego szukasz” zapisuje rozmowa w `start_rozmowa_zapis`) do plików konfiguracji: wyłącznie przez schemat i `ustawienia_zapis`, po walidacji.

`zapisz(kon, n, pola)` zwraca słownik błędów {nazwa pola: komunikat}; pusty słownik znaczy, że krok zapisany. Błąd pod kluczem
„” to komunikat ogólny. Klucz API z kroku 3 trafia do osobnego pliku 0600, a w `modele.toml` ląduje tylko wskazanie `plik:…`.
Krok 1 zakłada brakujący `kandydat.toml` z wzoru dopiero po poprawnej walidacji (nic nie powstaje przy błędzie).
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import replace
from pathlib import Path

import tomllib

from automat import sekret
from automat import ustawienia_klucze as uk
from automat import ustawienia_poziom as up
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz
from automat.ustawienia_typy import USUN

WZOR_KANDYDATA = (
    Path(__file__).resolve().parents[1] / "config" / "przyklad" / "kandydat.toml"
)
KLUCZ_PLIK = "~/.config/cv-match/anthropic-key"
NAZWY_PORTALI = tuple(
    k.nazwa
    for k in uk.KLUCZE
    if k.nazwa.startswith("portale.") and k.nazwa.endswith(".wlaczony")
)
KLUCZE = {
    1: ("imie", "nazwisko", "email", "telefon", "linkedin", "kraj"),
    3: ("model.dostawca",),
    4: ("narzedzia_bez_odrzutu",),
    6: (
        "poziom",
        "limit_cv_dziennie",
        "harmonogram.tryb",
        "harmonogram.co",
        "harmonogram.jednostka",
        "harmonogram.godziny",
    ),
}
RX_KLUCZ_API = re.compile(r"^[\x21-\x7e]{20,300}$")


def kryteria_ofert():
    """Zaawansowane kryteria dostępne w kroku przeglądania ofert."""
    return tuple(
        k for k in uk.KLUCZE if k.zakladka in {"odsiew", "ocena", "filtry"}
        or k.sciezka[0] in {"kolejka", "potok", "agregatory", "progi_kolejki"}
        or k.sciezka[0] == "portale" and k.typ not in {"grupy", "sekret"} and k.nazwa not in (*NAZWY_PORTALI, "portale.linkedin.kolejnosc")
    )


def klucze(n: int) -> tuple:
    po_nazwie = uk.po_nazwie()
    klucze_kroku = tuple(po_nazwie[nazwa] for nazwa in KLUCZE[n])
    if n == 3:
        dostawca = klucze_kroku[0]
        return (replace(dostawca, opcje=tuple(o for o in dostawca.opcje if o[0] not in ("openai", "ollama"))),)
    if n == 4:
        return (*klucze_kroku, *kryteria_ofert())
    return klucze_kroku


def wczytaj(kon, *litery) -> tuple:
    """(dane, czasy, ścieżki) wskazanych plików; brak pliku pomija literę, błędny plik to `us.BladPliku`."""
    pliki, dane, czasy = us.sciezki_plikow(kon), {}, {}
    for litera in litery:
        try:
            dane[litera], czasy[litera] = us.wczytaj(pliki[litera])
        except us.BrakPliku:
            continue
    return dane, czasy, pliki


def zapisz_klucz(klucz: str) -> str:
    """Zapisuje klucz API do pliku 0600 w `~/.config/cv-match/` (atomowo) i zwraca wskazanie `plik:…` do `modele.toml`."""
    cel = Path(KLUCZ_PLIK).expanduser()
    cel.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=cel.parent, prefix=".klucz-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(klucz + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, cel)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return f"plik:{KLUCZ_PLIK}"


def _czasy(czasy: dict, pola: dict) -> dict:
    """Czasy plików z chwili pokazania formularza (ukryte pola `mt.<litera>`); bez nich z chwili zapisu."""
    wynik = dict(czasy)
    for litera in czasy:
        try:
            wynik[litera] = int((pola.get(f"mt.{litera}") or [""])[-1])
        except ValueError:
            pass
    return wynik


def _zapisz(pliki: dict, zmiany: dict, czasy: dict) -> dict:
    try:
        uz.zapisz_wiele(pliki, zmiany, czasy)
    except uz.KonfliktCzasu:
        return {
            "": "Ustawienia zmieniły się, zanim kliknąłeś „Dalej”. Nic nie zapisałem, spróbuj jeszcze raz."
        }
    except uz.BladZapisu as e:
        return {"": f"Nic nie zapisałem: {e}"}
    return {}


def _usun_nietknieta(plik: Path) -> None:
    """Kasuje kartę założoną przez to żądanie, ale tylko gdy nadal jest wzorem (inne żądanie mogło już zapisać w niej dane)."""
    try:
        if plik.read_text(encoding="utf-8") == WZOR_KANDYDATA.read_text(
            encoding="utf-8"
        ):
            plik.unlink(missing_ok=True)  # zostawiony wzór z cudzymi danymi byłby gorszy niż brak pliku
    except OSError:
        pass


def _krok1(kon, pola: dict) -> dict:
    pliki = us.sciezki_plikow(kon)
    plik = pliki["K"]
    istnial = plik.is_file()
    try:
        stare = tomllib.loads(
            (plik if istnial else WZOR_KANDYDATA).read_text(encoding="utf-8")
        )
    except (OSError, tomllib.TOMLDecodeError):
        return {"": "Nie mogę odczytać pliku z Twoimi danymi."}
    zmiany, bledy = us.zbierz_zmiany(klucze(1), pola, {"K": stare})
    if bledy:
        return bledy
    automat, _, _ = wczytaj(kon, "A")  # przed założeniem karty: zepsuty automat.toml nie zostawi nic na dysku
    zalozony = False
    if not istnial:
        zalozony = uz.utworz_brakujacy(plik, WZOR_KANDYDATA)
        zmiany.setdefault("K", {})[("preferencje", "stanowiska")] = USUN  # lista stanowisk zostaje pusta: szukanie ustawia rozmowa w kroku „Czego szukasz”
    if "A" in automat and us.pobierz(automat["A"], ("sciezki", "kandydat")) is None:
        zmiany.setdefault("A", {})[("sciezki", "kandydat")] = str(plik)  # programy czytają kartę kandydata spod tego wpisu
    wynik = {"": "Nic nie zapisałem."}
    try:
        czasy = _czasy({"K": plik.stat().st_mtime_ns}, pola) if istnial else None
        wynik = _zapisz(pliki, zmiany, czasy)
    finally:
        if wynik and zalozony:
            _usun_nietknieta(plik)
    return wynik


def _ma_klucz(modele: dict) -> bool:
    wskazanie = (modele.get("model") or {}).get("klucz") or ""
    try:
        return bool(sekret.ma_przedrostek(wskazanie) and sekret.odczytaj(wskazanie))
    except sekret.BladSekretu:
        return False


def blad_klucza(modele: dict, nowy: str) -> str:
    """Zdanie o błędzie pola klucza API (zły kształt albo brak klucza i brak zapisanego) albo pusty napis."""
    if nowy and not RX_KLUCZ_API.match(nowy):
        return "To nie wygląda na klucz API (20-300 znaków bez spacji). Wklej go jeszcze raz."
    if not nowy and not _ma_klucz(modele):
        return "Przy kluczu API wklej klucz."
    return ""


def _krok3(kon, pola: dict) -> dict:
    dane, czasy, pliki = wczytaj(kon, "M")
    if "M" not in dane:
        return {
            "": "Brakuje pliku z wyborem modelu (modele.toml). Uruchom instalację jeszcze raz."
        }
    zmiany, bledy = us.zbierz_zmiany(klucze(3), pola, dane)
    dostawca = zmiany.get("M", {}).get(("model", "dostawca")) or (
        dane["M"].get("model") or {}
    ).get("dostawca")
    nowy = (pola.get("klucz_api") or [""])[-1].strip()
    if dostawca == "api" and (blad := blad_klucza(dane["M"], nowy)):
        bledy["klucz_api"] = blad
    if bledy:
        return bledy
    if dostawca == "api" and nowy:
        zmiany.setdefault("M", {})[("model", "klucz")] = zapisz_klucz(nowy)
    return _zapisz(pliki, zmiany, _czasy(czasy, pola))


def _krok_prosty(kon, n: int, pola: dict) -> dict:
    """Kroki, które tylko zmieniają wartości ze schematu: 4 (lista narzędzi) i 6 (poziom, limit, rytm)."""
    k = tuple(x for x in klucze(n) if n != 4 or x.nazwa in pola or x.nazwa in KLUCZE[n])
    dane, czasy, pliki = wczytaj(kon, *sorted({x.plik for x in k}))
    if any(x.plik not in dane for x in k):
        return {"": "Brakuje pliku z ustawieniami. Uruchom instalację jeszcze raz."}
    zmiany, bledy = us.zbierz_zmiany(k, pola, dane)
    bledy = bledy or up.blad_poziomu(zmiany, kon)  # poziom 2 tylko przy gotowej bazie faktów, jak na ekranie ustawień
    return bledy or _zapisz(pliki, zmiany, _czasy(czasy, pola))


def zapisz(kon, n: int, pola: dict) -> dict:
    """Zapisuje krok `n` z pól formularza {nazwa: [wartości]}; zwraca błędy albo pusty słownik."""
    try:
        if n == 1:
            return _krok1(kon, pola)
        if n == 3:
            return _krok3(kon, pola)
        return _krok_prosty(kon, n, pola)
    except us.BladPliku as e:
        return {"": f"Plik z ustawieniami ma błąd i nie da się go zmienić: {e}"}
