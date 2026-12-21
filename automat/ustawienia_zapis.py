"""Zapis zmian do plików konfiguracji przez tomlkit: komentarze i układ zostają, zmienia się tylko to, co zlecono.

Kolejność: porównanie czasu modyfikacji z tym z formularza (rozjazd = `KonfliktCzasu`), złożenie nowego tekstu,
sprawdzenie, że po ponownym odczycie zmieniły się wyłącznie zlecone wartości, sprawdzenie plikiem-czytnikiem
(`ustawienia_walidatory`), kopia `<plik>.bak-ui-<data-czas>` (zostaje 5 ostatnich), zapis do pliku tymczasowego i podmiana.
Wszystkie pliki są sprawdzane PRZED pierwszym zapisem; gdyby zapis któregoś z kolejnych plików się nie udał, pliki już
zapisane wracają do stanu sprzed zapisu. Listy zmieniają się w miejscu (dopisana albo usunięta pozycja, komentarze
przy pozostałych zostają). tomlkit jest ładowany dopiero przy zapisie, żeby jego brak nie zatrzymał całego panelu.
"""

from __future__ import annotations

import copy
import datetime
import difflib
import os
import shutil
import stat
import tomllib
from pathlib import Path

from automat import ustawienia_walidatory as uw
from automat.ustawienia_typy import USUN

ZACHOWAJ_KOPII = 5


class BladZapisu(Exception):
    """Zapis odrzucony; komunikat po polsku. Pliki są w stanie sprzed zapisu."""


class KonfliktCzasu(BladZapisu):
    """Plik zmienił się od chwili pokazania formularza."""


def _tomlkit():
    try:
        import tomlkit  # noqa: PLC0415 — dopiero przy zapisie
    except ImportError:
        raise BladZapisu(
            "brakuje biblioteki tomlkit: zainstaluj ją poleceniem `pip install -r requirements.txt`"
        ) from None
    return tomlkit


def _wartosc(nowa):
    """Wartość nowego klucza w postaci tomlkit; dłuższa lista idzie wielowierszowo."""
    if not isinstance(nowa, list):
        return nowa
    arr = _tomlkit().array()
    for e in nowa:
        arr.append(e)
    if sum(len(str(e)) for e in nowa) > 70:
        arr.multiline(True)
    return arr


def _edytuj_liste(arr, nowa: list) -> None:
    """Zmienia istniejącą tablicę w miejscu: tylko dopisane i usunięte pozycje, reszta (wcięcia, komentarze) zostaje."""
    stare = [str(x) if not isinstance(x, (int, float, bool)) else x for x in arr]
    docelowe = [str(x) if not isinstance(x, (int, float, bool)) else x for x in nowa]
    for op, i1, i2, j1, j2 in reversed(
        difflib.SequenceMatcher(None, stare, docelowe, autojunk=False).get_opcodes()
    ):
        if op == "equal":
            continue
        for i in range(i2 - 1, i1 - 1, -1):
            del arr[i]
        for offset, w in enumerate(nowa[j1:j2]):
            arr.insert(i1 + offset, w)


def _ustaw(doc, sciezka: tuple, w) -> None:
    *droga, klucz = sciezka
    cel = doc
    for czesc in droga:
        if czesc not in cel:
            if w is USUN:
                return
            cel[czesc] = _tomlkit().table()
        cel = cel[czesc]
    if w is USUN:
        if klucz in cel:
            del cel[klucz]
        return
    if klucz in cel and isinstance(w, list) and type(cel[klucz]).__name__ == "Array":
        _edytuj_liste(cel[klucz], w)
        return
    cel[klucz] = _wartosc(w)


def _zastosuj(dane: dict, sciezka: tuple, w) -> None:
    """To samo co `_ustaw`, na zwykłym słowniku (wzorzec do porównania z wynikiem tomlkit)."""
    *droga, klucz = sciezka
    cel = dane
    for czesc in droga:
        if czesc not in cel:
            if w is USUN:
                return
            cel[czesc] = {}
        cel = cel[czesc]
    if w is USUN:
        cel.pop(klucz, None)
    else:
        cel[klucz] = w


def zloz(tekst: str, zmiany: dict) -> str:
    """Nowy tekst pliku ze zmianami, albo BladZapisu, gdy wynik różniłby się od zleconego."""
    tk = _tomlkit()
    try:
        stare = tomllib.loads(tekst)
        doc = tk.parse(tekst)
    except (tomllib.TOMLDecodeError, tk.exceptions.TOMLKitError) as e:
        raise BladZapisu(f"plik ma błąd składni, nie zapisuję ({e})") from None
    oczekiwane = copy.deepcopy(stare)
    for sc, w in zmiany.items():
        _ustaw(doc, sc, w)
        _zastosuj(oczekiwane, sc, w)
    nowy = tk.dumps(doc)
    try:
        if tomllib.loads(nowy) != oczekiwane:
            raise BladZapisu("zapis zmieniłby więcej niż zlecono, nie zapisuję")
    except tomllib.TOMLDecodeError as e:
        raise BladZapisu(f"po zmianie plik byłby błędny, nie zapisuję ({e})") from None
    return nowy


def _kopia(plik: Path) -> Path:
    znacznik = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    cel, n = plik.with_name(f"{plik.name}.bak-ui-{znacznik}"), 0
    while cel.exists():
        n += 1
        cel = plik.with_name(f"{plik.name}.bak-ui-{znacznik}-{n}")
    shutil.copy2(plik, cel)
    for stara in sorted(plik.parent.glob(f"{plik.name}.bak-ui-*"))[:-ZACHOWAJ_KOPII]:
        stara.unlink(missing_ok=True)
    return cel


def _podmien(plik: Path, tekst: str) -> int:
    """Zapis do pliku tymczasowego i atomowa podmiana; zwraca nowy czas modyfikacji w ns."""
    cel = plik.resolve()
    tmp = cel.with_name(f".{cel.name}.ui-tmp-{os.getpid()}")
    try:
        tmp.write_text(tekst, encoding="utf-8")
        os.chmod(tmp, stat.S_IMODE(cel.stat().st_mode))
        os.replace(tmp, cel)
    finally:
        tmp.unlink(missing_ok=True)
    return cel.stat().st_mtime_ns


def _przywroc(zapisane: list) -> None:
    """Cofa pliki już zapisane w tym przebiegu do stanu sprzed zapisu (z kopii)."""
    for plik, kopia in reversed(zapisane):
        try:
            _podmien(plik, kopia.read_text(encoding="utf-8"))
        except OSError:
            pass  # kopia .bak-ui-* zostaje obok pliku, można wrócić do niej ręcznie


def zapisz_wiele(pliki: dict, zmiany: dict, czasy: dict | None = None) -> dict:
    """Zapisuje zmiany {litera: {ścieżka: wartość}} do plików {litera: Path}; zwraca {litera: nowy czas w ns}.

    `czasy` to czasy modyfikacji z formularza ({litera: ns}); rozjazd to KonfliktCzasu. Bez żadnej zmiany nic się nie dzieje.
    """
    przygotowane = {}
    for litera, zm in zmiany.items():
        if not zm:
            continue
        plik = pliki[litera]
        try:
            tekst, czas = plik.read_text(encoding="utf-8"), plik.stat().st_mtime_ns
        except (OSError, UnicodeDecodeError) as e:
            raise BladZapisu(f"nie mogę odczytać pliku ({type(e).__name__})") from None
        if czasy and czasy.get(litera) not in (None, czas):
            raise KonfliktCzasu("plik zmienił się od chwili pokazania formularza")
        nowy = zloz(tekst, zm)
        uw.sprawdz(litera, tomllib.loads(tekst), tomllib.loads(nowy), nowy)
        przygotowane[litera] = (plik, nowy, czas)
    wynik, zapisane = {}, []
    try:
        for litera, (plik, nowy, czas) in przygotowane.items():
            if plik.stat().st_mtime_ns != czas:
                raise KonfliktCzasu("plik zmienił się w trakcie zapisu")
            kopia = _kopia(plik)
            wynik[litera] = _podmien(plik, nowy)
            zapisane.append((plik, kopia))
    except KonfliktCzasu:
        _przywroc(zapisane)
        raise
    except OSError as e:
        _przywroc(zapisane)
        raise BladZapisu(
            f"zapis nie powiódł się ({type(e).__name__}); pliki wróciły do stanu sprzed zapisu"
        ) from None
    return wynik


def zapisz(plik: Path, zmiany: dict, oczekiwany_czas: int | None = None, litera: str = "") -> int:
    """Zapis jednego pliku (skrót dla testów i prostych zmian); `litera` włącza sprawdzenie czytnikiem tego pliku."""
    klucz = litera or "?"
    return zapisz_wiele({klucz: plik}, {klucz: zmiany}, {klucz: oczekiwany_czas} if oczekiwany_czas else None)[klucz]


def utworz_brakujacy(plik: Path, wzor: Path) -> bool:
    """Zakłada `plik` jako kopię `wzor`, gdy go nie ma (katalog też; prawa 0600); True = założony, False = już był.

    Istniejącego pliku nigdy nie nadpisuje. Dalsze zmiany wchodzą przez `zapisz_wiele` jak w każdym innym pliku.
    """
    plik = Path(plik)
    plik.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(plik, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(Path(wzor).read_text(encoding="utf-8"))
    return True


def odswiez_kon_a(kon, zmiany_a: dict | None) -> None:
    """Aktualizuje `kon.dane` po udanym zapisie `automat.toml`, żeby działający panel widział zmiany bez restartu."""
    if not zmiany_a or not isinstance(getattr(kon, "dane", None), dict):
        return
    for sc, wart in zmiany_a.items():
        _zastosuj(kon.dane, sc, list(wart) if isinstance(wart, list) else wart)
