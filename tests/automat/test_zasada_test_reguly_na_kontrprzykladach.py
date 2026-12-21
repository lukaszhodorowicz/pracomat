"""Zasada z AGENTS.md (Lekcje z odrzuceń, Testy): test reguły sprawdzany na kontrprzykładach.

Test reguły, który ocenia kod (czyta źródła testów albo pilnuje ich biegu), łatwo napisać tak, że liczy
wywołania albo szuka samej nazwy funkcji zamiast sprawdzać kolejność, miejsce i argumenty. Dlatego każdy taki
test ma tu wpis w `KONTROLE`: swoją kontrolę i pary źródeł. W parze wariant łamiący regułę ma tyle samo wywołań
co poprawny. Każda kontrola ma osobno oba rodzaje par:

- `KOLEJNOSC`: te same funkcje w innej kolejności albo w innym miejscu (argumenty mogą się zmienić),
- `ZAMIANA`: dozwolony przypadek zastąpiony zabronionym (inna funkcja albo inne argumenty). Gdy zamiana wnosi
  funkcję, której poprawny wariant nie woła, para ma też `te_same`: poprawne użycie dokładnie tych funkcji co
  naruszenie (np. `time.sleep` poza pętlą). Kontrola szukająca samej nazwy odrzuci wtedy poprawny wariant.

Kontrola zwraca `Wynik`: naruszenia badanej reguły oraz inne błędy próbki. Naruszenie liczy się tylko wtedy,
gdy zgłosiła je badana reguła we właściwym miejscu; każdy inny błąd próbki (także w przygotowaniu i sprzątaniu)
jest zgłaszany jako wada pary, a nie jako wykrycie naruszenia.

Test pada, gdy:
- kontrola z testu reguły przestanie rozróżniać warianty którejś pary (np. zacznie liczyć wywołania),
- którejś kontroli zabraknie pary danego rodzaju albo poprawnego użycia tych samych funkcji,
- dojdzie plik `tests/automat/test_zasada_*.py` bez wpisu w `KONTROLE` albo `ZACHOWANIE`,
- plik wpisany w `ZACHOWANIE` (test reguły, który woła kod produkcyjny i sprawdza jego wynik) zacznie analizować
  źródła: parsować je, czytać tekst plików `.py` (`read_text`, `open`, `inspect.getsource`) albo uruchamiać testy.
  Ścieżka pliku z kodem jest śledzona przez zmienne, pętle, wyrażenia listowe, dopisywanie do list, funkcje
  pomocnicze, metody klasy odbiorcy, atrybuty obiektów, `return`/`yield` i `params` fixture oraz kolumny
  `parametrize`, z zasięgami nazw jak w Pythonie (ta sama nazwa w innym teście, metodzie albo klasie to inna wartość).
  Lista katalogu (`glob`, `rglob`, `iterdir`, `os.walk`, `listdir`) może dać kod, gdy nie jest katalogiem
  tymczasowym testu (`tmp_path`, `tempfile`), a wzorzec ani filtr rozszerzenia (`if`, `continue`, wyrażenie
  listowe, `filter`) nie wyklucza plików `.py`, niezależnie od tego, jak wskazano katalog.

Dla testów z `ZACHOWANIE` kontrprzykładem jest zmiana kodu produkcyjnego, której nie da się zrobić w procesie
testu; tam zmianę łamiącą regułę wykonuje przegląd.
"""

from __future__ import annotations

import ast
import fnmatch
import functools
import itertools
import posixpath
import re
import socket
import tempfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Callable, NamedTuple
from unittest import mock

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
import test_zasada_test_zapisu_bez_serwera as bez_serwera
import test_zasada_zapis_bez_odpytywania as bez_odpytywania
from straznik_portu import KOMUNIKAT, StraznikPortu, klucz

KORZEN = Path(__file__).resolve().parents[2]
KATALOG = Path(__file__).resolve().parent
TEN_PLIK = Path(__file__).name

KOLEJNOSC = "kolejność"  # te same funkcje w innej kolejności albo w innym miejscu
ZAMIANA = "zamiana"  # dozwolony przypadek zastąpiony zabronionym, liczba wywołań bez zmian
RODZAJE = (KOLEJNOSC, ZAMIANA)


class Para(NamedTuple):
    opis: str
    rodzaj: str
    poprawne: str
    lamiace: str
    te_same: str | None = None  # poprawne użycie tych samych funkcji co `lamiace`, gdy zamiana wnosi nową funkcję


class Wynik(NamedTuple):
    naruszenia: list  # co zgłosiła badana reguła
    inne: list  # pozostałe błędy próbki: nie są wykryciem naruszenia


Kontrola = Callable[[str], Wynik]


def _wywolania_wezly(zrodlo: str) -> list[ast.Call]:
    return [w for w in ast.walk(ast.parse(zrodlo)) if isinstance(w, ast.Call)]


def nazwa_funkcji(wezel: ast.AST) -> str:
    """`time.sleep`, `kon.commit`, `port`; obiekt wyliczany wyrażeniem zastępuje `()`, bez jego argumentów."""
    if isinstance(wezel, ast.Name):
        return wezel.id
    if isinstance(wezel, ast.Attribute):
        return f"{nazwa_funkcji(wezel.value)}.{wezel.attr}"
    return "()"


def wywolania(zrodlo: str) -> Counter:
    """Nazwy wywołanych funkcji z liczbą wystąpień (bez argumentów i miejsca wywołania)."""
    return Counter(nazwa_funkcji(w.func) for w in _wywolania_wezly(zrodlo))


def wywolania_z_argumentami(zrodlo: str) -> Counter:
    return Counter(ast.dump(w) for w in _wywolania_wezly(zrodlo))


def ksztalt(p: Para) -> list[str]:
    """Wady samej pary: czy kontrola licząca albo szukająca nazw funkcji mogłaby ją rozróżnić."""
    if p.rodzaj not in RODZAJE:
        return [f"{p.opis}: nieznany rodzaj pary {p.rodzaj!r}"]
    dobre, zle = wywolania(p.poprawne), wywolania(p.lamiace)
    if sum(dobre.values()) != sum(zle.values()):
        return [f"{p.opis}: warianty mają różną liczbę wywołań, więc rozróżni je samo liczenie"]
    if ast.dump(ast.parse(p.poprawne)) == ast.dump(ast.parse(p.lamiace)):
        return [f"{p.opis}: warianty są takie same"]
    if p.rodzaj == KOLEJNOSC:
        if dobre != zle:
            return [f"{p.opis}: zmiana kolejności ma używać tych samych funkcji: {sorted((dobre - zle) + (zle - dobre))}"]
        return []
    if wywolania_z_argumentami(p.poprawne) == wywolania_z_argumentami(p.lamiace):
        return [f"{p.opis}: zamiana nie zastąpiła żadnego wywołania ani argumentu"]
    if dobre != zle and (p.te_same is None or wywolania(p.te_same) != zle):
        return [f"{p.opis}: brak poprawnego użycia tych samych funkcji co naruszenie: {sorted(zle - dobre)}"]
    return []


def braki(kontrola: Kontrola, pary: list[Para]) -> list[str]:
    """Czego brakuje sprawdzeniu kontroli na kontrprzykładach; pusta lista, gdy kontrola je rozróżnia."""
    if not pary:
        return ["brak par: kontrola nie jest sprawdzona na żadnym kontrprzykładzie"]
    wynik = [f"brak pary rodzaju {r!r}" for r in RODZAJE if r not in {p.rodzaj for p in pary}]
    for p in pary:
        wynik += ksztalt(p)
        warianty = [("poprawny wariant", p.poprawne, False), ("naruszenie", p.lamiace, True)]
        if p.te_same is not None:
            warianty.append(("poprawne użycie tych samych funkcji", p.te_same, False))
        for nazwa, zrodlo, lamie in warianty:
            try:
                w = kontrola(zrodlo)
            except Exception as e:  # noqa: BLE001 — błąd kontroli to wada pary, nie wykrycie naruszenia
                wynik.append(f"{p.opis}: kontrola nie oceniła wariantu ({nazwa}): {e!r}")
                continue
            if w.inne:
                wynik.append(f"{p.opis}: {nazwa} ma błędy poza badaną regułą: {w.inne}")
            if lamie and not w.naruszenia:
                wynik.append(f"{p.opis}: kontrola przepuszcza naruszenie")
            elif not lamie and w.naruszenia:
                wynik.append(f"{p.opis}: kontrola odrzuca {nazwa}")
    return wynik


# --- Rozpoznanie testu, który analizuje źródła, od testu, który bada wynik kodu produkcyjnego.

# Moduły czytające albo rozkładające kod (każde ich użycie poza importem) i pojedyncze funkcje innych modułów.
_MODULY_KODU = {"ast", "tokenize", "dis", "symtable", "libcst", "linecache"}
_BEZ_KODU = {"ast.literal_eval"}  # odczyt danych, nie kodu
_FUNKCJE_KODU = {
    "compile",
    "pytest.main",
    "inspect.getsource",
    "inspect.getsourcelines",
    "inspect.getsourcefile",
    "inspect.getfile",
    "inspect.getcomments",
    "inspect.findsource",
}
# Testy reguł, których kontrole zostały już tu sprawdzone, oraz strażnik biegu testów.
_MODULY_KONTROLI = ("straznik_portu", "test_zasada_")
_ODCZYT_PLIKU = {"read_text", "read_bytes", "open", "readlines"}
_OTWARCIE = {"open", "io.open", "codecs.open", "builtins.open"}
_LISTA_KATALOGU = {"iterdir", "walk", "scandir", "listdir"}
_DOPISANIE = {"append", "extend", "add", "insert", "update", "appendleft", "extendleft"}  # zbiór przejmuje wartość
_TYMCZASOWE = {"tmp_path", "tmpdir", "tmp_path_factory", "tmpdir_factory"}  # fixture pytest z katalogiem tymczasowym
_PLIK_PY = re.compile(r"\.py\b")
_ROZSZERZENIE = re.compile(r"\.\w+$")
_FUNKCJE = (ast.FunctionDef, ast.AsyncFunctionDef)
_KOMPREHENSJE = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_WYJSCIE = (ast.Continue, ast.Break, ast.Return, ast.Raise)


def _aliasy(drzewo: ast.AST) -> dict[str, str]:
    wynik = {}
    for w in ast.walk(drzewo):
        if isinstance(w, ast.Import):
            for a in w.names:
                wynik[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(w, ast.ImportFrom) and w.module:
            for a in w.names:
                wynik[a.asname or a.name] = f"{w.module}.{a.name}"
    return wynik


def _pelna(wezel: ast.AST, aliasy: dict[str, str]) -> str | None:
    """Pełna nazwa `a.b.c` z rozwinięciem importów albo None dla innego wyrażenia."""
    czesci = []
    while isinstance(wezel, ast.Attribute):
        czesci.append(wezel.attr)
        wezel = wezel.value
    if not isinstance(wezel, ast.Name):
        return None
    return ".".join([aliasy.get(wezel.id, wezel.id), *reversed(czesci)])


def _czyta_kod_nazwa(nazwa: str) -> bool:
    if nazwa in _BEZ_KODU:
        return False
    modul, _, reszta = nazwa.partition(".")
    return nazwa in _FUNKCJE_KODU or (modul in _MODULY_KODU and bool(reszta))


def _nazwa_wywolania(f: ast.AST) -> str | None:
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def _dekoratory(funkcja: ast.AST) -> list[str]:
    return [_nazwa_wywolania(d.func if isinstance(d, ast.Call) else d) or "" for d in funkcja.decorator_list]


def _nazwa_fixture(funkcja: ast.AST) -> str | None:
    """Nazwa, pod którą testy dostają wartość fixture (`name=` albo nazwa funkcji); None dla zwykłej funkcji."""
    for d in funkcja.decorator_list:
        if "fixture" in ast.unparse(d.func if isinstance(d, ast.Call) else d):
            nazwa = next((k.value for k in getattr(d, "keywords", []) if k.arg == "name"), None)
            return nazwa.value if isinstance(nazwa, ast.Constant) and isinstance(nazwa.value, str) else funkcja.name
    return None


def _argument(w: ast.Call, pozycja: int, nazwa: str) -> ast.AST | None:
    if len(w.args) > pozycja:
        return w.args[pozycja]
    return next((k.value for k in w.keywords if k.arg == nazwa), None)


def _indeks(lista: list, wezel: ast.AST) -> int | None:
    return next((i for i, x in enumerate(lista) if x is wezel), None)


def _wychodzi(blok: list) -> bool:
    return bool(blok) and isinstance(blok[-1], _WYJSCIE)


class _Plik:
    """Budowa pliku: zasięgi nazw jak w Pythonie (moduł, funkcje, klasy, wyrażenia listowe), definicje funkcji
    i klas, klasy obiektów, wiersze parametryzacji i warunki, pod którymi wykonuje się dane miejsce kodu."""

    def __init__(self, drzewo: ast.Module) -> None:
        self.drzewo = drzewo
        self.aliasy = _aliasy(drzewo)
        self.rodzic = {id(c): n for n in ast.walk(drzewo) for c in ast.iter_child_nodes(n)}
        self.wezly = {id(n): n for n in ast.walk(drzewo)}
        self.zakres: dict[int, ast.AST] = {}  # id(węzła) -> zasięg, w którym węzeł jest obliczany
        self.lokalne: dict[int, set[str]] = defaultdict(set)
        self.parametry: dict[int, set[str]] = {}  # id(funkcji) -> nazwy parametrów
        self.klasa: dict[int, ast.ClassDef] = {}  # id(metody) -> klasa, w której ciele jest zdefiniowana
        self.z_parametrem: dict[str, list[ast.AST]] = defaultdict(list)  # nazwa parametru -> funkcje
        self.klasy = [n for n in ast.walk(drzewo) if isinstance(n, ast.ClassDef)]
        self._zapisy: list[tuple[ast.AST, str]] = []
        self._globalne: dict[int, set[str]] = defaultdict(set)
        self._deklarowane: dict[int, set[str]] = defaultdict(set)  # global i nonlocal
        self._odwiedz(drzewo, drzewo)
        for zakres, nazwa in self._zapisy:
            if nazwa in self._globalne[id(zakres)]:
                self.lokalne[id(drzewo)].add(nazwa)
            elif nazwa not in self._deklarowane[id(zakres)]:
                self.lokalne[id(zakres)].add(nazwa)
        self.definicje: dict[tuple, list[ast.AST]] = defaultdict(list)
        self.przypisania: dict[tuple, list[ast.AST]] = defaultdict(list)  # wartości przypisane wprost nazwie
        zapisy = Counter()
        for n in ast.walk(drzewo):
            if isinstance(n, (*_FUNKCJE, ast.ClassDef)):
                self.definicje[self.wiazanie(n.name, self.zakres[id(n)])].append(n)
            elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                self.przypisania[self.klucz(n.targets[0])].append(n.value)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                zapisy[self.klucz(n)] += 1
        self.typy: dict[tuple, list[ast.ClassDef]] = {}  # zmienna -> klasy, gdy każde przypisanie to konstruktor
        for klucz, wartosci in self.przypisania.items():
            klasy = [self.klasy_konstruktora(v) for v in wartosci]
            if all(klasy) and not zapisy[klucz] and klucz[1] not in self.parametry.get(klucz[0], ()):
                self.typy[klucz] = [k for ks in klasy for k in ks]
        self.stale = {}  # stałe modułu z jednym przypisaniem literału
        for (zakres, nazwa), wartosci in self.przypisania.items():
            if zakres == id(drzewo) and len(wartosci) == 1:
                try:
                    self.stale[nazwa] = ast.literal_eval(wartosci[0])
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    pass

    def _odwiedz(self, n: ast.AST, zakres: ast.AST) -> None:
        self.zakres[id(n)] = zakres
        if isinstance(n, (*_FUNKCJE, ast.Lambda)):
            a = n.args
            wszystkie = [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]
            self.parametry[id(n)] = {x.arg for x in wszystkie}
            self.lokalne[id(n)] |= self.parametry[id(n)]
            zewnetrzne = [*a.defaults, *filter(None, a.kw_defaults), *filter(None, (x.annotation for x in wszystkie))]
            if not isinstance(n, ast.Lambda):
                zewnetrzne += [*n.decorator_list, *filter(None, [n.returns])]
                self._zapisy.append((zakres, n.name))
                for x in wszystkie:
                    self.z_parametrem[x.arg].append(n)
                if isinstance(zakres, ast.ClassDef):
                    self.klasa[id(n)] = zakres
            for z in zewnetrzne:
                self._odwiedz(z, zakres)
            for s in n.body if isinstance(n.body, list) else [n.body]:
                self._odwiedz(s, n)
            return
        if isinstance(n, ast.ClassDef):
            self._zapisy.append((zakres, n.name))
            for z in [*n.bases, *(k.value for k in n.keywords), *n.decorator_list]:
                self._odwiedz(z, zakres)
            for s in n.body:
                self._odwiedz(s, n)
            return
        if isinstance(n, _KOMPREHENSJE):
            for i, g in enumerate(n.generators):  # pierwsze źródło liczy się w zasięgu zewnętrznym
                self._odwiedz(g.iter, zakres if i == 0 else n)
                self.zakres[id(g)] = n
                self._odwiedz(g.target, n)
                for w in g.ifs:
                    self._odwiedz(w, n)
            for c in [n.key, n.value] if isinstance(n, ast.DictComp) else [n.elt]:
                self._odwiedz(c, n)
            return
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            self._zapisy.append((zakres, n.id))
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            self._zapisy += [(zakres, a.asname or a.name.split(".")[0]) for a in n.names]
        elif isinstance(n, ast.ExceptHandler) and n.name:
            self._zapisy.append((zakres, n.name))
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            self._deklarowane[id(zakres)] |= set(n.names)
            if isinstance(n, ast.Global):
                self._globalne[id(zakres)] |= set(n.names)
        for c in ast.iter_child_nodes(n):
            self._odwiedz(c, zakres)

    def wiazanie(self, nazwa: str, zakres: ast.AST) -> tuple[int, str]:
        """Zasięg, w którym nazwa jest zdefiniowana (ciało klasy nie jest widoczne z jej metod)."""
        s, pierwszy = zakres, True
        while True:
            if nazwa in self._globalne[id(s)]:
                return (id(self.drzewo), nazwa)
            if (pierwszy or not isinstance(s, ast.ClassDef)) and nazwa in self.lokalne[id(s)]:
                return (id(s), nazwa)
            if s is self.drzewo:
                return (id(s), nazwa)
            s, pierwszy = self.zakres[id(s)], False

    def klucz(self, n: ast.Name) -> tuple[int, str]:
        return self.wiazanie(n.id, self.zakres[id(n)])

    def funkcja(self, w: ast.AST) -> ast.AST | None:
        """Najbliższa funkcja, w której ciele leży węzeł."""
        s = self.zakres.get(id(w), self.drzewo)
        while not isinstance(s, _FUNKCJE) and s is not self.drzewo:
            s = self.zakres[id(s)]
        return s if isinstance(s, _FUNKCJE) else None

    def klasy_konstruktora(self, w: ast.AST) -> list[ast.ClassDef] | None:
        if isinstance(w, ast.Call) and isinstance(w.func, ast.Name):
            definicje = self.definicje.get(self.klucz(w.func), [])
            if definicje and all(isinstance(d, ast.ClassDef) for d in definicje):
                return definicje
        return None

    def klasy_odbiorcy(self, w: ast.AST) -> tuple[list[ast.ClassDef], bool] | None:
        """Klasy obiektu przed kropką i czy to obiekt klasy (a nie sama klasa); None, gdy nieznane."""
        if (klasy := self.klasy_konstruktora(w)) is not None:
            return klasy, True
        if not isinstance(w, ast.Name):
            return None
        klucz = self.klucz(w)
        definicje = self.definicje.get(klucz, [])
        if definicje and all(isinstance(d, ast.ClassDef) for d in definicje):
            return definicje, False
        metoda = self.wezly.get(klucz[0])
        if id(metoda) in self.klasa and "staticmethod" not in _dekoratory(metoda):
            pierwszy = [*metoda.args.posonlyargs, *metoda.args.args][:1]
            if pierwszy and pierwszy[0].arg == w.id:
                return [self.klasa[id(metoda)]], "classmethod" not in _dekoratory(metoda)
        if klucz in self.typy:
            return self.typy[klucz], True
        return None

    def z_bazami(self, klasy: list[ast.ClassDef]) -> list[ast.ClassDef]:
        wynik = []
        kolejka = list(klasy)
        while kolejka:
            k = kolejka.pop(0)
            if all(k is not x for x in wynik):
                wynik.append(k)
                for b in k.bases:
                    if isinstance(b, ast.Name):
                        kolejka += [d for d in self.definicje.get(self.klucz(b), []) if isinstance(d, ast.ClassDef)]
        return wynik

    def metody(self, klasy: list[ast.ClassDef], nazwa: str) -> list[ast.AST]:
        """Metoda o tej nazwie w każdej z klas: z jej ciała albo z najbliższej bazy w tym pliku."""
        wynik = []
        for k in klasy:
            for c in self.z_bazami([k]):
                znalezione = [m for m in c.body if isinstance(m, _FUNKCJE) and m.name == nazwa]
                if znalezione:
                    wynik += znalezione
                    break
        return wynik

    def cele(self, w: ast.Call) -> tuple[list[tuple[ast.AST, int]], bool]:
        """Funkcje z tego pliku, które wywołanie może uruchomić (z liczbą pominiętych parametrów), i czy na pewno."""
        f = w.func
        if isinstance(f, ast.Name):
            wynik = []
            definicje = self.definicje.get(self.klucz(f), [])
            for d in definicje:
                if isinstance(d, ast.ClassDef):
                    wynik += [(m, 1) for m in self.metody([d], "__init__")]
                else:
                    wynik.append((d, 0))
            return wynik, bool(definicje)
        if not isinstance(f, ast.Attribute):
            return [], False
        odbiorca = self.klasy_odbiorcy(f.value)
        if odbiorca is None:  # obiekt nieznany: każda metoda o tej nazwie
            metody, instancja = [m for k in self.klasy for m in k.body if isinstance(m, _FUNKCJE) and m.name == f.attr], True
        else:
            metody, instancja = self.metody(odbiorca[0], f.attr), odbiorca[1]
        wynik = []
        for m in metody:
            dekoratory = _dekoratory(m)
            pomin = 0 if "staticmethod" in dekoratory else 1 if instancja or "classmethod" in dekoratory else 0
            wynik.append((m, pomin))
        return wynik, odbiorca is not None

    def wiersze(self, w: ast.AST | None, glebokosc: int = 0) -> list[ast.AST]:
        """Wiersze wartości parametryzacji: elementy literału, element wyrażenia listowego albo całe wyrażenie."""
        if w is None:
            return []
        if isinstance(w, (ast.List, ast.Tuple, ast.Set)):
            return list(w.elts)
        if isinstance(w, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            return [w.elt]
        if glebokosc < 3:
            if isinstance(w, ast.Name) and len(wartosci := self.przypisania.get(self.klucz(w), [])) == 1:
                return self.wiersze(wartosci[0], glebokosc + 1)
            if isinstance(w, ast.Call) and _nazwa_wywolania(w.func) in ("sorted", "list", "tuple") and w.args:
                return self.wiersze(w.args[0], glebokosc + 1)
        return [w]

    @staticmethod
    def kolumny(wiersz: ast.AST, liczba: int) -> list[ast.AST] | None:
        """Wartości kolejnych parametrów w wierszu; None, gdy wiersz nie jest literałem o tej liczbie kolumn."""
        if isinstance(wiersz, ast.Call) and _nazwa_wywolania(wiersz.func) == "param":
            elementy = wiersz.args
            if liczba == 1:
                return elementy[:1] or None
        elif liczba == 1:
            return [wiersz]
        elif isinstance(wiersz, (ast.Tuple, ast.List)):
            elementy = wiersz.elts
        else:
            return None
        return list(elementy) if len(elementy) == liczba else None

    def straznicy(self, n: ast.Name) -> list[tuple[ast.AST, bool]]:
        """Warunki o tej samej zmiennej, od których zależy wykonanie miejsca `n` (warunek, wymagana wartość)."""
        klucz, wynik, c = self.klucz(n), [], n
        while id(c) in self.rodzic:
            a, kandydaci = self.rodzic[id(c)], []
            if isinstance(a, ast.IfExp) and c is not a.test:
                kandydaci.append((a.test, c is a.body))
            elif isinstance(a, ast.If) and c is not a.test:
                kandydaci.append((a.test, _indeks(a.body, c) is not None))
            elif isinstance(a, ast.BoolOp):
                kandydaci += [(v, isinstance(a.op, ast.And)) for v in a.values[: _indeks(a.values, c)]]
            elif isinstance(a, _KOMPREHENSJE) and _indeks(a.generators, c) is None:
                kandydaci += [(t, True) for g in a.generators for t in g.ifs]
            elif isinstance(a, ast.comprehension):
                komp = self.rodzic[id(a)]
                kandydaci += [(t, True) for g in komp.generators[: _indeks(komp.generators, a)] for t in g.ifs]
                if (i := _indeks(a.ifs, c)) is not None:
                    kandydaci += [(t, True) for t in a.ifs[:i]]
            for pole in ("body", "orelse", "finalbody"):
                lista = getattr(a, pole, None)
                if isinstance(lista, list) and (i := _indeks(lista, c)) is not None:
                    for s in lista[:i]:  # `if warunek: continue` przed miejscem
                        if isinstance(s, ast.If) and _wychodzi(s.body) != _wychodzi(s.orelse):
                            kandydaci.append((s.test, _wychodzi(s.orelse)))
            wynik += [
                (t, b)
                for t, b in kandydaci
                if any(isinstance(x, ast.Name) and x.id == n.id and self.klucz(x) == klucz for x in ast.walk(t))
            ]
            if isinstance(a, (*_FUNKCJE, ast.Lambda, ast.ClassDef)):
                break
            c = a
        return wynik


class _Probka(str):
    """Nazwa albo ścieżka pliku `.py` podstawiana za zmienną w warunku, który filtruje listę plików."""

    name = property(lambda s: PurePosixPath(s).name)
    suffix = property(lambda s: PurePosixPath(s).suffix)
    suffixes = property(lambda s: PurePosixPath(s).suffixes)
    stem = property(lambda s: PurePosixPath(s).stem)
    parts = property(lambda s: PurePosixPath(s).parts)
    parent = property(lambda s: _Probka(str(PurePosixPath(s).parent)))

    def match(self, *wzorce):
        return PurePosixPath(self).match(*wzorce)

    def with_suffix(self, x):
        return _Probka(str(PurePosixPath(self).with_suffix(x)))

    def with_name(self, x):
        return _Probka(str(PurePosixPath(self).with_name(x)))

    def as_posix(self):
        return str(self)


_BEZPIECZNE = {
    "os": SimpleNamespace(path=posixpath, sep="/"),
    "os.path": posixpath,
    "posixpath": posixpath,
    "fnmatch": fnmatch,
    "pathlib": SimpleNamespace(Path=PurePosixPath, PurePath=PurePosixPath, PurePosixPath=PurePosixPath),
    **{f"os.path.{n}": getattr(posixpath, n) for n in ("splitext", "basename", "dirname", "join", "normpath")},
    **{f"fnmatch.{n}": getattr(fnmatch, n) for n in ("fnmatch", "fnmatchcase")},
    **{f"pathlib.{n}": PurePosixPath for n in ("Path", "PurePath", "PurePosixPath")},
}
_WBUDOWANE = {"str": str, "len": len, "any": any, "all": all, "tuple": tuple, "list": list, "set": set, "frozenset": frozenset}
_WEZLY_WARUNKU = (
    ast.BoolOp, ast.UnaryOp, ast.Compare, ast.Attribute, ast.Name, ast.Constant, ast.Call, ast.Tuple, ast.List,
    ast.Set, ast.Subscript, ast.Slice, ast.keyword, ast.JoinedStr, ast.FormattedValue, ast.GeneratorExp,
    ast.comprehension, ast.expr_context, ast.boolop, ast.cmpop, ast.unaryop,
)


def _bezpieczny(warunek: ast.AST) -> bool:
    """Czy warunek da się obliczyć na próbce bez skutków ubocznych (bez wywołań spoza bezpiecznych nazw)."""
    for w in ast.walk(warunek):
        if isinstance(w, (ast.BinOp, ast.operator)):  # tylko łączenie i formatowanie tekstu
            if not isinstance(w.op if isinstance(w, ast.BinOp) else w, (ast.Add, ast.Mod)):
                return False
            continue
        if not isinstance(w, _WEZLY_WARUNKU):
            return False
        if isinstance(w, ast.Attribute) and w.attr.startswith("_") or isinstance(w, ast.Name) and w.id.startswith("__"):
            return False
    return True


def _probki(stale: list[str]) -> list[_Probka]:
    """Pliki `.py` zbudowane ze stałych warunku, żeby warunek o nazwie albo katalogu mógł je przepuścić."""
    kawalki = list(dict.fromkeys(k for s in stale if 0 < len(k := s.replace("*", "x").replace("?", "x").strip("/")) <= 60))[:6]
    nazwy = {"x", "test_x", "__init__", "conftest", *kawalki, *(a + b for a in kawalki for b in kawalki)}
    pliki = sorted({p for n in nazwy for p in (n, n + ".py", "x" + n + ".py", n + "x.py") if p.endswith(".py")})
    katalogi = ["", "kat/", *(k + "/" for k in kawalki if "." not in k)]
    return [_Probka(k + p) for k in katalogi for p in pliki if PurePosixPath(k + p).suffix == ".py"]


def _moze_przepuscic_py(warunki: list[tuple[ast.AST, bool]], zmienna: str, plik: _Plik) -> bool:
    """Czy filtr rozszerzenia z warunków może przepuścić plik `.py`; warunek nieznany albo bez rozszerzenia - tak."""
    if not warunki:
        return True

    def teksty(x) -> list[str]:
        if isinstance(x, str):
            return [x]
        return [t for e in x for t in teksty(e)] if isinstance(x, (tuple, list, set, frozenset)) else []

    stale = []
    for t, _ in warunki:
        for w in ast.walk(t):
            if isinstance(w, ast.Constant):
                stale += teksty(w.value)
            elif isinstance(w, ast.Name) and w.id in plik.stale:
                stale += teksty(plik.stale[w.id])
            if isinstance(w, (ast.Name, ast.Attribute)) and (_pelna(w, plik.aliasy) or "").split(".")[0] == "re":
                return True  # wyrażenia regularnego nie odwracamy
    if not any(_ROZSZERZENIE.search(s) for s in stale):
        return True
    nazwy = {"__builtins__": _WBUDOWANE, **plik.stale}
    nazwy |= {lok: _BEZPIECZNE[pel] for lok, pel in plik.aliasy.items() if pel in _BEZPIECZNE}
    obliczane = [(compile(ast.Expression(t), "<warunek>", "eval"), b) for t, b in warunki if _bezpieczny(t)]

    def spelnia(kod, wymagane, probka) -> bool:
        try:
            return bool(eval(kod, {**nazwy, zmienna: probka})) == wymagane  # noqa: S307 — tylko bezpieczne węzły
        except Exception:  # noqa: BLE001 — warunek nieznany na próbce może być spełniony
            return True

    return any(all(spelnia(k, b, p) for k, b in obliczane) for p in _probki(stale))


class _Przeplyw:
    """Które zmienne, atrybuty i wyniki funkcji w pliku mogą nieść wartość z danego źródła, aż do ustalenia.

    Nazwy są wiązane według zasięgów Pythona, więc zmienne o tej samej nazwie w różnych testach, metodach
    i wyrażeniach listowych są niezależne. Wywołanie trafia do funkcji widocznej w zasięgu albo do metody klasy
    odbiorcy (`B().m()`, `self.m()`, zmienna z konstruktora); dopiero przy nieznanym odbiorcy do każdej metody
    o tej nazwie. `parametrize` skaża tylko parametry kolumn, w których jest wartość ze źródła, a `return`/`yield`
    fixture skaża parametry testów o jej nazwie.
    """

    def __init__(self, plik: _Plik) -> None:
        self.p = plik
        self.nazwy: set[tuple[int, str]] = set()
        self.atrybuty: set[tuple[int, str]] = set()  # (id(klasy), atrybut)
        self.zwracajace: set[int] = set()  # id(funkcji), która zwraca skażoną wartość
        self.parametry_fixture: set[int] = set()  # id(fixture), której `params` niosą skażoną wartość
        wezly = list(ast.walk(plik.drzewo))
        while True:
            przed = len(self.nazwy) + len(self.atrybuty) + len(self.zwracajace) + len(self.parametry_fixture)
            for w in wezly:
                self._krok(w)
            if len(self.nazwy) + len(self.atrybuty) + len(self.zwracajace) + len(self.parametry_fixture) == przed:
                return

    _argument = staticmethod(_argument)

    def _stala(self, tekst: str) -> bool:
        return False

    def _zrodlo_nazwy(self, w: ast.Name) -> bool:
        return False

    def _dopuszcza(self, w: ast.Name) -> bool:
        return True

    def _skaz(self, cel: ast.AST | None) -> None:
        if isinstance(cel, ast.Name):
            self.nazwy.add(self.p.klucz(cel))
        elif isinstance(cel, (ast.Tuple, ast.List)):
            for e in cel.elts:
                self._skaz(e)
        elif isinstance(cel, ast.Starred):
            self._skaz(cel.value)
        elif isinstance(cel, ast.Attribute):
            odbiorca = self.p.klasy_odbiorcy(cel.value)
            if odbiorca is not None:
                self.atrybuty |= {(id(k), cel.attr) for k in odbiorca[0]}
            else:
                self._skaz(cel.value)
        elif isinstance(cel, ast.Subscript):
            self._skaz(cel.value)

    def _przypisz(self, cel: ast.AST, wartosc: ast.AST) -> None:
        if isinstance(cel, (ast.Tuple, ast.List)) and isinstance(wartosc, (ast.Tuple, ast.List)):
            if len(cel.elts) == len(wartosc.elts):
                for c, v in zip(cel.elts, wartosc.elts):
                    self._przypisz(c, v)
                return
        if self.kod(wartosc):
            self._skaz(cel)

    def _krok(self, w: ast.AST) -> None:
        if isinstance(w, ast.Assign):
            for c in w.targets:
                self._przypisz(c, w.value)
        elif isinstance(w, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)) and w.value is not None and self.kod(w.value):
            self._skaz(w.target)
        elif isinstance(w, (ast.For, ast.AsyncFor, ast.comprehension)) and self.kod(w.iter):
            self._skaz(w.target)
        elif isinstance(w, ast.withitem) and self.kod(w.context_expr):
            self._skaz(w.optional_vars)
        elif isinstance(w, (ast.Return, ast.Yield, ast.YieldFrom)) and w.value is not None:
            if (funkcja := self.p.funkcja(w)) is not None and self.kod(w.value):
                self.zwracajace.add(id(funkcja))
                if (nazwa := _nazwa_fixture(funkcja)) is not None:  # parametr testu o nazwie fixture niesie jej wartość
                    self.nazwy |= {(id(g), nazwa) for g in self.p.z_parametrem[nazwa] if g is not funkcja}
        elif isinstance(w, _FUNKCJE):
            self._funkcja(w)
            self._parametryzacja(w, [w])
        elif isinstance(w, ast.ClassDef):
            self._parametryzacja(w, [m for m in w.body if isinstance(m, _FUNKCJE)])
        elif isinstance(w, ast.Call):
            self._wywolanie(w)

    def _funkcja(self, f: ast.AST) -> None:
        a = f.args
        pozycyjne = [*a.posonlyargs, *a.args]
        domyslne = [*zip(pozycyjne[len(pozycyjne) - len(a.defaults) :], a.defaults), *zip(a.kwonlyargs, a.kw_defaults)]
        self.nazwy |= {(id(f), x.arg) for x, d in domyslne if d is not None and self.kod(d)}
        for d in f.decorator_list:
            if isinstance(d, ast.Call) and "fixture" in ast.unparse(d.func):
                params = next((k.value for k in d.keywords if k.arg == "params"), None)
                if any(map(self.kod, self.p.wiersze(params))):
                    self.parametry_fixture.add(id(f))

    def _parametryzacja(self, w: ast.AST, funkcje: list[ast.AST]) -> None:
        for d in w.decorator_list:
            if not (isinstance(d, ast.Call) and _nazwa_wywolania(d.func) == "parametrize"):
                continue
            nazwy, wartosci = self._argument(d, 0, "argnames"), self._argument(d, 1, "argvalues")
            if isinstance(nazwy, ast.Constant) and isinstance(nazwy.value, str):
                parametry = [n.strip() for n in nazwy.value.split(",") if n.strip()]
            elif isinstance(nazwy, (ast.Tuple, ast.List)):
                parametry = [e.value for e in nazwy.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            else:
                continue
            for wiersz in self.p.wiersze(wartosci):
                kolumny = self.p.kolumny(wiersz, len(parametry))
                for i, nazwa in enumerate(parametry):
                    if self.kod(wiersz if kolumny is None else kolumny[i]):
                        self.nazwy |= {(id(f), nazwa) for f in funkcje}

    def _wywolanie(self, w: ast.Call) -> None:
        f, argumenty = w.func, [*w.args, *(k.value for k in w.keywords)]
        if isinstance(f, ast.Attribute) and f.attr in _DOPISANIE and any(map(self.kod, argumenty)):
            self._skaz(f.value)
        for funkcja, pomin in self.p.cele(w)[0]:
            parametry = [x.arg for x in (*funkcja.args.posonlyargs, *funkcja.args.args)][pomin:]
            for parametr, argument in zip(parametry, w.args):
                if isinstance(argument, ast.Starred):
                    break
                if self.kod(argument):
                    self.nazwy.add((id(funkcja), parametr))
            self.nazwy |= {(id(funkcja), k.arg) for k in w.keywords if k.arg and self.kod(k.value)}

    def kod(self, w: ast.AST) -> bool:
        """Czy wyrażenie może nieść wartość ze źródła tego przepływu."""
        if isinstance(w, ast.Constant):
            return isinstance(w.value, str) and self._stala(w.value)
        if isinstance(w, ast.Name):
            return self._zrodlo_nazwy(w) or (self.p.klucz(w) in self.nazwy and self._dopuszcza(w))
        if isinstance(w, (ast.Lambda, ast.Compare)):
            return False
        if isinstance(w, _KOMPREHENSJE):
            return any(map(self.kod, [w.key, w.value] if isinstance(w, ast.DictComp) else [w.elt]))
        if isinstance(w, ast.Attribute):
            if (odbiorca := self.p.klasy_odbiorcy(w.value)) is not None:
                return any((id(k), w.attr) in self.atrybuty | self.nazwy for k in self.p.z_bazami(odbiorca[0]))
            if w.attr == "param" and (f := self.p.funkcja(w)) is not None and id(f) in self.parametry_fixture:
                return True
        if isinstance(w, ast.Call):
            cele, pewne = self.p.cele(w)
            if any(id(f) in self.zwracajace for f, _ in cele):
                return True
            if pewne:  # wynik funkcji z tego pliku zależy tylko od tego, co ona zwraca
                return False
        return any(self.kod(d) for d in ast.iter_child_nodes(w) if isinstance(d, ast.expr))


class _Polecenia(_Przeplyw):
    """Wartości, które mogą być poleceniem uruchomienia pytest (literał albo zmienna z nim)."""

    def _stala(self, tekst: str) -> bool:
        return "pytest" in tekst


class _Tymczasowe(_Przeplyw):
    """Ścieżki w katalogu tymczasowym testu (`tmp_path`, `tmpdir`, `tempfile`): pliki danych, a nie kod projektu."""

    def _zrodlo_nazwy(self, w: ast.Name) -> bool:
        klucz = self.p.klucz(w)
        return w.id in _TYMCZASOWE and w.id in self.p.parametry.get(klucz[0], ())

    def kod(self, w: ast.AST) -> bool:
        if isinstance(w, ast.Call) and (_pelna(w.func, self.p.aliasy) or "").startswith("tempfile."):
            return True
        return super().kod(w)


def _moze_byc_py(wzorzec: str) -> bool:
    """Czy wzorzec glob może dopasować plik `.py` (`*.py`, `test_*`, `*`, `**`), a nie np. `*.json`."""
    ostatni = wzorzec.rsplit("/", 1)[-1]
    return bool(_PLIK_PY.search(ostatni)) or ostatni.endswith(("*", "?", "]"))


class _Sciezki(_Przeplyw):
    """Które wartości w pliku mogą wskazywać plik z kodem Pythona albo listę plików, wśród których jest kod.

    Kod to stała z `.py`, `__file__` i plik źródła modułu. Lista katalogu (`glob`, `rglob`, `iterdir`, `os.walk`,
    `listdir`) poza katalogiem tymczasowym testu może zawierać kod, chyba że wzorzec albo filtr rozszerzenia
    (warunek `if`, `continue`, wyrażenie listowe, `filter`) wyklucza pliki `.py`, niezależnie od tego, jak wskazano katalog.
    """

    def __init__(self, plik: _Plik) -> None:
        self.tymczasowe = _Tymczasowe(plik)
        self._filtry: dict[int, bool] = {}
        super().__init__(plik)

    def _stala(self, tekst: str) -> bool:
        return bool(_PLIK_PY.search(tekst))

    def _zrodlo_nazwy(self, w: ast.Name) -> bool:
        return w.id == "__file__"

    def _dopuszcza(self, w: ast.Name) -> bool:
        if id(w) not in self._filtry:
            self._filtry[id(w)] = _moze_przepuscic_py(self.p.straznicy(w), w.id, self.p)
        return self._filtry[id(w)]

    def _rozszerzenie(self, w: ast.AST) -> bool | None:
        """Dla stałej z nazwą pliku z rozszerzeniem: czy to `.py`; None dla innej wartości."""
        if isinstance(w, ast.Constant) and isinstance(w.value, str) and PurePosixPath(w.value).suffix:
            return self._stala(w.value)
        return None

    def _tekst(self, w: ast.AST | None) -> str | None:
        if isinstance(w, ast.Name) and len(wartosci := self.p.przypisania.get(self.p.klucz(w), [])) == 1:
            w = wartosci[0]
        return w.value if isinstance(w, ast.Constant) and isinstance(w.value, str) else None

    def _lista_kodu(self, katalogi: list[ast.AST]) -> bool:
        return not any(map(self.tymczasowe.kod, katalogi))

    def kod(self, w: ast.AST) -> bool:
        if isinstance(w, ast.Attribute):
            if w.attr == "__file__":
                return True
            if w.attr in ("parent", "parents"):
                return False
        elif isinstance(w, ast.BinOp) and isinstance(w.op, ast.Div) and (r := self._rozszerzenie(w.right)) is not None:
            return r
        elif isinstance(w, ast.Call) and (r := self._sciezka_wywolania(w)) is not None:
            return r
        return super().kod(w)

    def _sciezka_wywolania(self, w: ast.Call) -> bool | None:
        f, pelna = w.func, _pelna(w.func, self.p.aliasy) or ""
        ostatnia = _nazwa_wywolania(f)
        katalogi = [*([f.value] if isinstance(f, ast.Attribute) else []), *w.args]
        if pelna in ("inspect.getsourcefile", "inspect.getfile"):
            return True
        if ostatnia in ("glob", "rglob", "iglob"):
            if pelna.startswith("glob."):  # glob.glob('katalog/*.py'): katalog jest częścią wzorca
                wzorzec = self._argument(w, 0, "pathname")
                katalogi = [x for x in [wzorzec, next((k.value for k in w.keywords if k.arg == "root_dir"), None)] if x]
            else:
                wzorzec = self._argument(w, 0, "pattern")
            tekst = self._tekst(wzorzec)
            if tekst is not None and self._stala(tekst):
                return True
            return (tekst is None or _moze_byc_py(tekst)) and self._lista_kodu(katalogi)
        if ostatnia in _LISTA_KATALOGU:
            return self._lista_kodu(katalogi)
        if ostatnia in ("with_name", "with_suffix", "with_stem"):
            return any(map(self.kod, w.args))
        if (ostatnia in ("join", "joinpath") or pelna.startswith("pathlib.")) and w.args:
            return self._rozszerzenie(w.args[-1])
        if pelna == "filter" and len(w.args) == 2 and isinstance(w.args[0], ast.Lambda):
            lam = w.args[0]
            if len(lam.args.args) == 1 and self.kod(w.args[1]):
                return _moze_przepuscic_py([(lam.body, True)], lam.args.args[0].arg, self.p)
        return None


@functools.lru_cache(maxsize=64)
def powody_oceny_kodu(zrodlo: str) -> list[str]:
    """Czym test analizuje źródła albo bieg testów; pusta lista, gdy bada tylko wynik kodu produkcyjnego."""
    drzewo = ast.parse(zrodlo)
    plik = _Plik(drzewo)
    aliasy = plik.aliasy
    sciezki, polecenia = _Sciezki(plik), _Polecenia(plik)
    powody = []
    for w in ast.walk(drzewo):
        if isinstance(w, (ast.Import, ast.ImportFrom)):
            moduly = [a.name for a in w.names] if isinstance(w, ast.Import) else [w.module or ""]
            powody += [f"import {m}" for m in moduly if m.split(".")[0].startswith(_MODULY_KONTROLI)]
        elif isinstance(w, (ast.Name, ast.Attribute)):
            nazwa = _pelna(w, aliasy)
            if nazwa and _czyta_kod_nazwa(nazwa):
                powody.append(nazwa)
        if not isinstance(w, ast.Call):
            continue
        f, nazwa = w.func, _pelna(w.func, aliasy) or ""
        argumenty = [*w.args, *(k.value for k in w.keywords)]
        if isinstance(f, ast.Attribute) and f.attr in _ODCZYT_PLIKU and (sciezki.kod(f.value) or any(map(sciezki.kod, argumenty))):
            powody.append(f"{ast.unparse(w)}: odczyt pliku z kodem")
        elif nazwa in _OTWARCIE and (plik_kodu := _argument(w, 0, "file")) is not None and sciezki.kod(plik_kodu):
            powody.append(f"{ast.unparse(w)}: odczyt pliku z kodem")
        elif nazwa.split(".")[0] in ("subprocess", "os") and any(map(polecenia.kod, argumenty)):
            powody.append(f"{ast.unparse(w)}: bieg testów")
    return sorted(set(powody))


def ocenia_kod(zrodlo: str) -> bool:
    """Czy test reguły ocenia kod (analizuje źródła albo pilnuje biegu testów), a nie sam wynik kodu produkcyjnego."""
    return bool(powody_oceny_kodu(zrodlo))


def nieobjete(pliki: dict[str, str], kontrole: set[str], zachowanie: set[str]) -> list[str]:
    """Testy reguł bez kontrprzykładów: `pliki` to nazwa pliku i jego źródło."""
    wynik = [f"{n}: wpis wskazuje plik, którego nie ma" for n in sorted((kontrole | zachowanie) - set(pliki))]
    wynik += [f"{n}: plik jest jednocześnie w KONTROLE i ZACHOWANIE" for n in sorted(kontrole & zachowanie)]
    for nazwa, zrodlo in sorted(pliki.items()):
        if nazwa in kontrole:
            continue
        if nazwa not in zachowanie:
            wynik.append(f"{nazwa}: nowy test reguły bez wpisu; dopisz kontrolę i pary do KONTROLE")
        elif ocenia_kod(zrodlo):
            wynik.append(f"{nazwa}: test ocenia kod, więc potrzebuje par w KONTROLE, a nie wpisu w ZACHOWANIE")
    return wynik


def _zamien(zrodlo: str, stare: str, nowe: str) -> str:
    assert zrodlo.count(stare) == 1, f"fragment wzorca się zmienił: {stare!r}"
    return zrodlo.replace(stare, nowe)


# --- Kontrola z test_zasada_zapis_bez_odpytywania.py: kolejność zapisu, sygnału i odczytu oraz pętle z przerwą.


def _kontrola_bez_odpytywania(zrodlo: str) -> Wynik:
    return Wynik([*bez_odpytywania.kolejnosc(zrodlo)[1], *bez_odpytywania.petle_odpytujace(zrodlo)], [])


_SYGNAL = bez_odpytywania.SYGNAL_PO_ZAPISIE
_ATRAPA = "import time\n" + bez_odpytywania.ATRAPA_ZEGARA_BEZ_BAZY
_CZEKANIE = '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n'
_ODCZYT = '    assert kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0] == 1\n'
_PRZERWA_ATRAPY = "        zegar.sleep(1.0)\n"

PARY_BEZ_ODPYTYWANIA = [
    Para(
        "sygnał przed zapisem",
        KOLEJNOSC,
        _SYGNAL,
        _zamien(_SYGNAL, "        kon.commit()\n        zapisano.set()\n", "        zapisano.set()\n        kon.commit()\n"),
    ),
    Para("odczyt przed czekaniem", KOLEJNOSC, _SYGNAL, _zamien(_SYGNAL, _CZEKANIE + _ODCZYT, _ODCZYT + _CZEKANIE)),
    Para(
        "czekanie bez limitu czasu",
        ZAMIANA,
        _SYGNAL,
        _zamien(_SYGNAL, "zapisano.wait(timeout=5.0)", "zapisano.wait()"),
    ),
    Para(
        "prawdziwy zegar zamiast atrapy w pętli",
        ZAMIANA,
        _ATRAPA,
        _zamien(_ATRAPA, _PRZERWA_ATRAPY, "        time.sleep(1.0)\n"),
        te_same=_zamien(_ATRAPA, _PRZERWA_ATRAPY, "    time.sleep(1.0)\n"),  # ten sam sleep poza pętlą
    ),
]


# --- Kontrola z test_zasada_test_zapisu_bez_serwera.py: strażnik portu w biegu testu zapisu.

_NUMER = itertools.count()
_TESTY_PROBKI = ("test_port", "test_zapis")


class _Swiadek(StraznikPortu):
    """Ten sam strażnik portu, który dodatkowo zapisuje, gdzie przechwycił otwarcie portu i jakie testy padły."""

    def __init__(self, katalog: Path) -> None:
        super().__init__(katalog)
        self.teraz = ("", "")
        self.przechwycone: set[tuple[str, str]] = set()
        self.poza_straznikiem: set[tuple[str, str]] = set()  # testy, które próbowały otworzyć port poza strażnikiem
        self.raporty: list[tuple[tuple[str, str], str, str]] = []

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.teraz = klucz(item, self.katalog)
        yield from super().pytest_runtest_protocol(item, nextitem)
        if self.otwarty:
            self.przechwycone.add(self.teraz)

    def pytest_runtest_logreport(self, report) -> None:
        if report.failed:
            zalamanie = getattr(getattr(report.longrepr, "reprcrash", None), "message", None)
            self.raporty.append((self.teraz, report.when, str(zalamanie or report.longrepr)))


def _kontrola_bez_serwera(zrodlo: str) -> Wynik:
    """Bieg próbki pod strażnikiem portu w tym procesie.

    Naruszenie to wyłącznie błąd strażnika w `test_zapis`, gdy strażnik naprawdę przechwycił tam otwarcie portu.
    Każdy inny błąd (także błąd strażnika w `test_port`), brak testu i próbka, która w ogóle nie próbuje otworzyć
    portu, trafiają do `inne`. Poza strażnikiem bind i listen tylko zapisują próbę, więc żaden port się nie otwiera.
    """
    with tempfile.TemporaryDirectory() as katalog:
        plik = Path(katalog) / f"test_probka_kontrprzyklad_{next(_NUMER)}.py"
        plik.write_text(zrodlo, encoding="utf-8")
        przypadki = {(plik.name, nazwa) for nazwa in _TESTY_PROBKI}
        swiadek = _Swiadek(Path(katalog))

        def proba_otwarcia(_gniazdo, *_a, **_k) -> None:
            swiadek.poza_straznikiem.add(swiadek.teraz)  # tylko zapis próby: port się nie otwiera

        # Strażnik podmienia bind i listen na czas pilnowanego testu; poza nim próba otwarcia trafia tutaj.
        with mock.patch.object(socket.socket, "bind", proba_otwarcia), mock.patch.object(
            socket.socket, "listen", proba_otwarcia
        ):
            bieg = bez_serwera.Bieg(Path(katalog), przypadki, swiadek)

    naruszenia, inne = [], []
    inne += [f"nie wykonano {n}" for _, n in sorted(przypadki - bieg.zakonczone)]
    for test, faza, tresc in swiadek.raporty:
        if test[1] == "test_zapis" and test in swiadek.przechwycone and KOMUNIKAT in tresc:
            naruszenia.append(f"{test[1]} ({faza}): {KOMUNIKAT}")
        else:
            inne.append(f"{test[1]} ({faza}): {tresc}")
    if not swiadek.przechwycone and not swiadek.poza_straznikiem:
        inne.append("próbka nie otwiera portu w żadnym teście, więc nie sprawdza strażnika")
    return Wynik(naruszenia, inne)


_WSTEP_SERWERA = bez_serwera.WSTEP + (
    "def gniazdo(otworz):\n"
    '    http.server.HTTPServer(("127.0.0.1", 0), None, bind_and_activate=otworz).server_close()\n\n'
)


def _probka_serwera(test_port: str, test_zapis: str) -> str:
    return f"{_WSTEP_SERWERA}def test_port():\n{test_port}\ndef test_zapis():\n{test_zapis}"


_ZAPIS = "    uz.zapisz_wiele({}, {})\n"

PARY_BEZ_SERWERA = [
    Para(
        "port otwarty w teście zapisu zamiast w teście serwera",
        KOLEJNOSC,
        _probka_serwera("    port()\n", _ZAPIS),
        _probka_serwera("    pass\n", "    port()\n" + _ZAPIS),
    ),
    Para(
        "serwer z otwarciem portu zamiast bez otwarcia w teście zapisu",
        ZAMIANA,
        _probka_serwera("    port()\n", "    gniazdo(False)\n" + _ZAPIS),
        _probka_serwera("    port()\n", "    gniazdo(True)\n" + _ZAPIS),
    ),
]


# --- Kontrola z tego pliku: test reguły analizujący źródła nie może uchodzić za test zachowania.

_NOWY = "test_zasada_nowa.py"


def _kontrola_wpisow(zrodlo: str) -> Wynik:
    return Wynik(nieobjete({_NOWY: zrodlo}, set(), {_NOWY}), [])


_WSTEP_WPISU = "from pathlib import Path\n\nKORZEN = Path(__file__).resolve().parents[2]\n\n"

PARY_WPISOW = [
    Para(
        "ścieżka kodu i wyniku zamienione miejscami",
        KOLEJNOSC,
        _WSTEP_WPISU
        + "def test_wynik(tmp_path):\n"
        + '    kod, dane = KORZEN / "tests/automat/test_cel.py", tmp_path / "wynik.txt"\n'
        + "    uruchom(kod, dane)\n"
        + '    assert "sukces" in dane.read_text()\n',
        _WSTEP_WPISU
        + "def test_wynik(tmp_path):\n"
        + '    dane, kod = KORZEN / "tests/automat/test_cel.py", tmp_path / "wynik.txt"\n'
        + "    uruchom(kod, dane)\n"
        + '    assert "sukces" in dane.read_text()\n',
    ),
    Para(
        "liczenie w źródle testu zamiast w dokumencie zasad",
        ZAMIANA,
        _WSTEP_WPISU + 'def test_wpis():\n    assert (KORZEN / "AGENTS.md").read_text().count("Sprawdzenie:") == 1\n',
        _WSTEP_WPISU + 'def test_wpis():\n    assert (KORZEN / "tests/automat/test_cel.py").read_text().count("sleep(") == 0\n',
    ),
]
# Zamiana wnosząca inspect.getsource nie ma poprawnego użycia tej funkcji w teście zachowania, więc nie jest
# parą kontroli (`ksztalt` słusznie by ją odrzucił); zostaje kontrprzykładem samego rozpoznania.
PARY_KLASYFIKACJI = [
    Para(
        "źródło funkcji zamiast jej wyniku",
        ZAMIANA,
        "import inspect\n\ndef test_wynik():\n    assert not inspect.isawaitable(wynik())\n",
        "import inspect\n\ndef test_wynik():\n    assert 'sleep(' not in inspect.getsource(wynik)\n",
    ),
]


# Testy reguł oceniające kod: plik -> (kontrola, pary).
KONTROLE: dict[str, tuple[Kontrola, list[Para]]] = {
    "test_zasada_zapis_bez_odpytywania.py": (_kontrola_bez_odpytywania, PARY_BEZ_ODPYTYWANIA),
    "test_zasada_test_zapisu_bez_serwera.py": (_kontrola_bez_serwera, PARY_BEZ_SERWERA),
    TEN_PLIK: (_kontrola_wpisow, PARY_WPISOW),
}

# Testy reguł, które wołają kod produkcyjny i sprawdzają jego wynik.
ZACHOWANIE = {
    "test_zasada_izolacja_zasobow.py",
    "test_zasada_numeracja_poza_trescia.py",
    "test_zasada_spor_az_do_wyboru.py",
    "test_zasada_waznosc_wyniku_kazda_droga.py",
}


def _pliki_zasad() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in KATALOG.glob("test_zasada_*.py")}


@pytest.mark.parametrize("plik", sorted(KONTROLE))
def test_kontrola_odrzuca_naruszenie_i_przepuszcza_poprawny_wariant(plik):
    kontrola, pary = KONTROLE[plik]
    assert braki(kontrola, pary) == []


def test_kazdy_test_reguly_ma_kontrprzyklady_albo_sprawdza_zachowanie():
    assert nieobjete(_pliki_zasad(), set(KONTROLE), ZACHOWANIE) == []


# --- To sprawdzenie na własnych kontrprzykładach: słabe kontrole i źle dobrane pary muszą zostać zgłoszone.

_PARY = [(plik, p) for plik, (_, pary) in sorted(KONTROLE.items()) for p in pary]


@pytest.mark.parametrize("plik", sorted(KONTROLE))
def test_kontrola_bez_pary_danego_rodzaju_jest_zglaszana(plik):
    _, pary = KONTROLE[plik]
    for rodzaj in RODZAJE:  # rodzaj par liczy się osobno dla każdej kontroli; sama kontrola nie gra tu roli
        reszta = [p for p in pary if p.rodzaj != rodzaj]
        assert f"brak pary rodzaju {rodzaj!r}" in braki(lambda zrodlo: Wynik([], []), reszta)


@pytest.mark.parametrize(("plik", "para"), _PARY, ids=[p.opis for _, p in _PARY])
def test_kontrola_liczaca_albo_szukajaca_nazw_jest_zglaszana(plik, para):
    poprawne = [wywolania(z) for z in (para.poprawne, para.te_same) if z is not None]
    nowe = set(wywolania(para.lamiace) - wywolania(para.poprawne))

    def liczy(zrodlo: str) -> Wynik:
        return Wynik([] if wywolania(zrodlo) in poprawne else ["inne wywołania"], [])

    def szuka_nazw(zrodlo: str) -> Wynik:
        return Wynik(sorted(nowe & set(wywolania(zrodlo))), [])

    assert f"{para.opis}: kontrola przepuszcza naruszenie" in braki(liczy, [para])
    zgloszone = braki(szuka_nazw, [para])
    assert {f"{para.opis}: kontrola przepuszcza naruszenie", f"{para.opis}: kontrola odrzuca poprawne użycie tych samych funkcji"} & set(zgloszone)


@pytest.mark.parametrize(("plik", "para"), _PARY, ids=[p.opis for _, p in _PARY])
def test_kontrola_odrzucajaca_wszystko_i_kontrola_bez_zarzutow_sa_zglaszane(plik, para):
    assert f"{para.opis}: kontrola odrzuca poprawny wariant" in braki(lambda zrodlo: Wynik(["zawsze"], []), [para])
    assert f"{para.opis}: kontrola przepuszcza naruszenie" in braki(lambda zrodlo: Wynik([], []), [para])


@pytest.mark.parametrize(("plik", "para"), _PARY, ids=[p.opis for _, p in _PARY])
def test_inny_blad_proby_nie_jest_wykryciem_naruszenia(plik, para):
    def blad_obok(zrodlo: str) -> Wynik:
        return Wynik(["naruszenie"] if zrodlo == para.lamiace else [], ["niezależny błąd próbki"])

    def blad_kontroli(zrodlo: str) -> Wynik:
        raise SyntaxError("zepsuta próbka")

    assert f"{para.opis}: naruszenie ma błędy poza badaną regułą: ['niezależny błąd próbki']" in braki(blad_obok, [para])
    assert any("kontrola nie oceniła wariantu (naruszenie)" in b for b in braki(blad_kontroli, [para]))


_PORT, _BEZ_PORTU = PARY_BEZ_SERWERA[0].poprawne, PARY_BEZ_SERWERA[0].lamiace


def test_kontrola_straznika_liczy_tylko_jego_blad_w_tescie_zapisu():
    # Port otwarty wyłącznie w test_port, a test_zapis pada z innego powodu: to nie jest wykrycie naruszenia.
    obok = _probka_serwera("    port()\n", _ZAPIS + "    assert False, 'niezależny błąd'\n")
    wynik = _kontrola_bez_serwera(obok)
    assert wynik.naruszenia == [] and any("niezależny błąd" in b for b in wynik.inne)
    para = Para("błąd obok", KOLEJNOSC, _PORT, obok)
    assert braki(_kontrola_bez_serwera, [para])[-2:] == [
        f"błąd obok: naruszenie ma błędy poza badaną regułą: {wynik.inne}",
        "błąd obok: kontrola przepuszcza naruszenie",
    ]
    # Prawdziwe naruszenie z dodatkowym błędem w sprzątaniu też jest zgłaszane jako wada próbki.
    sprzatanie = _BEZ_PORTU + "\n@pytest.fixture(autouse=True)\ndef sprzatanie():\n    yield\n    assert False, 'sprzątanie'\n"
    wynik = _kontrola_bez_serwera(sprzatanie)
    assert wynik.naruszenia and any("sprzątanie" in b for b in wynik.inne)
    # Błąd strażnika w test_port (tam też jest zapis), gdy test_zapis przechodzi, to nie naruszenie w teście zapisu.
    w_tescie_portu = _probka_serwera("    port()\n" + _ZAPIS, _ZAPIS)
    wynik = _kontrola_bez_serwera(w_tescie_portu)
    assert wynik.naruszenia == [] and any(b.startswith("test_port (call)") and KOMUNIKAT in b for b in wynik.inne)
    assert "błąd w teście portu: kontrola przepuszcza naruszenie" in braki(
        _kontrola_bez_serwera, [Para("błąd w teście portu", KOLEJNOSC, _PORT, w_tescie_portu)]
    )


def test_kontrola_straznika_widzi_probe_otwarcia_i_przechwycenie_bez_otwierania_portu():
    swiadkowie = []
    oryginal = _Swiadek.pytest_runtest_logreport

    def zapisz(self, report):
        swiadkowie.append(self)
        return oryginal(self, report)

    otwarcia = []

    def prawdziwe_otwarcie(*_a, **_k):
        otwarcia.append(_a)
        raise OSError("kontrola otworzyła prawdziwy port")

    # Kontrola podmienia bind i listen na swoje; prawdziwe (tu: ta atrapa) nie mogą zostać wywołane.
    with mock.patch.object(_Swiadek, "pytest_runtest_logreport", zapisz), mock.patch.object(
        socket.socket, "bind", prawdziwe_otwarcie
    ), mock.patch.object(socket.socket, "listen", prawdziwe_otwarcie):
        assert _kontrola_bez_serwera(_PORT) == Wynik([], [])
        assert _kontrola_bez_serwera(_BEZ_PORTU).naruszenia
    assert otwarcia == []
    poprawny, lamiacy = swiadkowie[0], swiadkowie[-1]
    assert {t for _, t in poprawny.poza_straznikiem} == {"test_port"} and not poprawny.przechwycone
    assert {t for _, t in lamiacy.przechwycone} == {"test_zapis"} and not lamiacy.poza_straznikiem
    # Próbka, która w ogóle nie otwiera portu, nie sprawdza strażnika.
    bez = _probka_serwera("    pass\n", _ZAPIS)
    assert _kontrola_bez_serwera(bez) == Wynik([], ["próbka nie otwiera portu w żadnym teście, więc nie sprawdza strażnika"])


def test_zle_dobrana_para_jest_zglaszana():
    def kontrola(zrodlo: str) -> Wynik:
        return Wynik([] if zrodlo.startswith("a()") else ["najpierw ma być a"], [])

    dobra = Para("para", KOLEJNOSC, "a()\nb()\n", "b()\na()\n")
    zamiana = Para("zamiana", ZAMIANA, "a()\nb(1)\n", "b(2)\na()\n")
    assert braki(kontrola, [dobra, zamiana]) == []
    assert braki(kontrola, []) == ["brak par: kontrola nie jest sprawdzona na żadnym kontrprzykładzie"]
    assert braki(kontrola, [dobra]) == [f"brak pary rodzaju {ZAMIANA!r}"]
    assert "różną liczbę wywołań" in ksztalt(dobra._replace(lamiace="b()\na()\na()\n"))[0]
    assert "tych samych funkcji" in ksztalt(dobra._replace(lamiace="c()\na()\n"))[0]
    assert "takie same" in ksztalt(dobra._replace(lamiace="a()\nb()\n"))[0]
    assert "nie zastąpiła" in ksztalt(dobra._replace(rodzaj=ZAMIANA))[0]
    assert "nieznany rodzaj" in ksztalt(dobra._replace(rodzaj="inny"))[0]
    # Zamiana argumentu albo miejsca bez zmiany nazw funkcji jest dozwolona.
    assert ksztalt(zamiana) == []
    assert ksztalt(Para("miejsce", KOLEJNOSC, "for _ in r():\n    a()\nb()\n", "for _ in r():\n    b()\na()\n")) == []
    # Zamiana wnosząca nową funkcję wymaga poprawnego użycia tych samych funkcji.
    nowa = Para("nowa", ZAMIANA, "a()\nb()\n", "a()\nc()\n")
    assert "brak poprawnego użycia tych samych funkcji" in ksztalt(nowa)[0]
    assert "brak poprawnego użycia" in ksztalt(nowa._replace(te_same="a()\nb()\n"))[0]
    assert ksztalt(nowa._replace(te_same="c()\na()\n")) == []


def test_brak_wpisu_i_zly_wpis_sa_zglaszane():
    pliki = _pliki_zasad()
    kontrole = set(KONTROLE)
    nowy = {**pliki, _NOWY: PARY_WPISOW[1].poprawne}
    assert nieobjete(nowy, kontrole, ZACHOWANIE) == [f"{_NOWY}: nowy test reguły bez wpisu; dopisz kontrolę i pary do KONTROLE"]
    assert nieobjete(nowy, kontrole, ZACHOWANIE | {_NOWY}) == []
    for plik in sorted(kontrole):  # test oceniający kod nie przejdzie jako test zachowania
        zgloszone = nieobjete(pliki, kontrole - {plik}, ZACHOWANIE | {plik})
        assert zgloszone == [f"{plik}: test ocenia kod, więc potrzebuje par w KONTROLE, a nie wpisu w ZACHOWANIE"]
    for plik in sorted(ZACHOWANIE):  # test zachowania naprawdę nie ocenia kodu
        assert powody_oceny_kodu(pliki[plik]) == [], plik
    assert nieobjete(pliki, kontrole | {"test_zasada_usunieta.py"}, ZACHOWANIE) == [
        "test_zasada_usunieta.py: wpis wskazuje plik, którego nie ma"
    ]
    wspolny = sorted(ZACHOWANIE)[0]
    assert nieobjete(pliki, kontrole | {wspolny}, ZACHOWANIE) == [f"{wspolny}: plik jest jednocześnie w KONTROLE i ZACHOWANIE"]


# Dopiski do już wpisanych testów zachowania: analiza źródeł musi zostać zgłoszona, badanie wyniku nie.
_WSTEP_DOPISKU = "\n\nimport fnmatch as _fn\nimport os as _os\nfrom pathlib import Path\n\nimport pytest\n\n"
DOPISKI_ANALIZY = {
    "liczenie w read_text pliku testu": (
        "\n\ndef test_dopisany():\n"
        '    assert (Path(__file__).resolve().parents[2] / "tests/automat/test_cel.py").read_text().count("sleep(") == 0\n'
    ),
    "regex w open() pliku modułu": (
        "\n\nimport re as _re\nimport json as _json\n\ndef test_dopisany():\n"
        "    with open(_json.__file__) as f:\n        assert not _re.search(r'sleep\\(', f.read())\n"
    ),
    "własny plik": "\n\ndef test_dopisany():\n    assert Path(__file__).read_text().count('sleep(') < 3\n",
    "pliki z listy katalogu": (
        "\n\nfrom pathlib import Path as _P\n\nKAT = _P(__file__).parent\n\n"
        "@pytest.mark.parametrize('sciezka', sorted(KAT.glob('test_*.py')))\n"
        "def test_dopisany(sciezka):\n    assert 'time.sleep' not in sciezka.read_text()\n"
    ),
    "plik przez funkcję pomocniczą": (
        "\n\ndef _tresc(p):\n    return p.read_text()\n\n"
        "def test_dopisany():\n    assert 'sleep(' not in _tresc(Path(__file__).with_name('test_cel.py'))\n"
    ),
    "inspect.getsource": "\n\nimport inspect as _i\n\ndef test_dopisany():\n    assert 'sleep(' not in _i.getsource(test_dopisany)\n",
    "ast.parse": "\n\nfrom ast import parse as _p\n\ndef test_dopisany():\n    assert _p('x = 1').body\n",
    "pytest w podprocesie": "\n\nimport subprocess as _s\n\ndef test_dopisany():\n    _s.run(['python', '-m', 'pytest', '-q'])\n",
    "pytest w podprocesie przez zmienną": (
        "\n\nimport subprocess as _s\nimport sys as _sys\n\ndef test_dopisany():\n"
        "    polecenie = [_sys.executable, '-m', 'pytest', '-q']\n    _s.run(polecenie, check=True)\n"
    ),
    "fixture z yield ścieżki kodu": (
        "\n\n@pytest.fixture\ndef _zrodlo_celu():\n    yield Path(__file__).with_name('test_cel.py')\n\n"
        "def test_dopisany(_zrodlo_celu):\n    assert 'sleep(' not in _zrodlo_celu.read_text()\n"
    ),
    "parametrize z krotką nazw": (
        "\n\n@pytest.mark.parametrize(('nazwa', 'sciezka'), [('cel', Path(__file__).with_name('test_cel.py'))])\n"
        "def test_dopisany(nazwa, sciezka):\n    assert 'sleep(' not in sciezka.read_text()\n"
    ),
    "parametrize z listą nazw w argumentach nazwanych": (
        "\n\n@pytest.mark.parametrize(argnames=['sciezka'], argvalues=[Path(__file__)])\n"
        "def test_dopisany(sciezka):\n    assert 'sleep(' not in sciezka.read_text()\n"
    ),
    "open z argumentem nazwanym": (
        "\n\ndef test_dopisany():\n    with open(file=__file__) as f:\n        assert f.read().count('sleep(') < 3\n"
    ),
    "rglob wszystkiego z filtrem .py": (
        "\n\nfrom pathlib import Path as _P\n\ndef test_dopisany():\n"
        "    for p in _P(__file__).resolve().parents[1].rglob('*'):\n"
        "        if p.suffix == '.py':\n            assert 'sleep(' not in p.read_text()\n"
    ),
    "glob wszystkiego w wyrażeniu listowym": (
        "\n\nfrom pathlib import Path as _P\n\n_KAT = _P(__file__).parent\n\ndef test_dopisany():\n"
        "    zrodla = [p.read_text() for p in _KAT.glob('*') if p.suffix == '.py']\n    assert zrodla\n"
    ),
    "os.walk katalogu testów": (
        "\n\nimport os as _os\n\ndef test_dopisany():\n"
        "    for korzen, _, nazwy in _os.walk(_os.path.dirname(__file__)):\n"
        "        for n in nazwy:\n            with open(_os.path.join(korzen, n)) as f:\n                assert f.read()\n"
    ),
    "zagnieżdżona pomocnicza o tej samej nazwie w dwóch testach": (
        "\n\ndef test_dopisany_kod():\n    def _czytaj(kod_testu):\n        return kod_testu.read_text()\n"
        "    assert 'sleep(' not in _czytaj(Path(__file__).with_name('test_cel.py'))\n\n"
        "def test_dopisany_nazwa():\n    def _czytaj(p):\n        return p.name\n"
        "    assert _czytaj(Path('wynik.json')) == 'wynik.json'\n"
    ),
    "metody o tej samej nazwie w dwóch klasach": (
        "\n\nclass _A:\n    def plik(self, katalog):\n        return katalog / 'a.json'\n\n"
        "class _B:\n    def plik(self, katalog):\n        return katalog / 'b.py'\n\n"
        "def test_dopisany(tmp_path):\n    assert 'sleep(' not in _B().plik(Path(__file__).parent).read_text()\n"
    ),
    "glob wszystkiego w katalogu względnym z filtrem .py": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    for p in Path('automat').glob('*'):\n"
        "        if p.suffix == '.py':\n            assert p.read_text().count('sleep(') == 0\n"
    ),
    "rglob z Path.cwd() z filtrem .py": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    for p in Path.cwd().rglob('*'):\n"
        "        assert not (p.suffix == '.py' and p.read_text().count('sleep('))\n"
    ),
    "pliki .py zebrane w pętli do listy": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    pliki = []\n    for n in _os.listdir('automat'):\n"
        "        if _fn.fnmatch(n, 'test_*.py'):\n            pliki.append(_os.path.join('automat', n))\n"
        "    for n in pliki:\n        with open(n) as f:\n            assert 'sleep(' not in f.read()\n"
    ),
    "pominięcie plików innych niż .py przez continue": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    for p in Path(__file__).parent.iterdir():\n"
        "        if p.suffix != '.py':\n            continue\n        assert 'sleep(' not in p.read_text()\n"
    ),
    "kolumna kodu w parametryzacji": (
        _WSTEP_DOPISKU + "@pytest.mark.parametrize(('kod', 'dane'), [(Path('test.py'), Path('AGENTS.md'))])\n"
        "def test_dopisany(kod, dane):\n    assert 'sleep(' not in kod.read_text()\n"
    ),
    "metoda klasy zwracającej kod obok klasy z dokumentem": (
        _WSTEP_DOPISKU + "class _A:\n    def plik(self):\n        return Path('AGENTS.md')\n\n"
        "class _B:\n    def plik(self):\n        return Path('test.py')\n\n"
        "def test_dopisany():\n    b = _B()\n    assert 'sleep(' not in b.plik().read_text()\n"
    ),
    "ścieżka kodu w atrybucie obiektu": (
        _WSTEP_DOPISKU + "class _Zrodlo:\n    def __init__(self):\n        self.plik = Path(__file__)\n\n"
        "    def tekst(self):\n        return self.plik.read_text()\n\n"
        "def test_dopisany():\n    assert 'sleep(' not in _Zrodlo().tekst()\n"
    ),
    "params fixture ze ścieżką kodu": (
        _WSTEP_DOPISKU + "@pytest.fixture(params=[Path('test.py')])\ndef _zrodlo(request):\n    return request.param\n\n"
        "def test_dopisany(_zrodlo):\n    assert 'sleep(' not in _zrodlo.read_text()\n"
    ),
}
DOPISKI_WYNIKU = {
    "inspect.isawaitable wyniku": "\n\nimport inspect as _i\n\ndef test_dopisany():\n    assert not _i.isawaitable(len([]))\n",
    "ast.literal_eval wyniku": "\n\nimport ast as _a\n\ndef test_dopisany():\n    assert _a.literal_eval(repr([1])) == [1]\n",
    "regex w dokumencie zasad": (
        "\n\nimport re as _re\nfrom pathlib import Path as _P\n\n_K = _P(__file__).resolve().parents[2]\n\n"
        "def test_dopisany():\n    assert _re.search('Testy', (_K / 'AGENTS.md').read_text())\n"
    ),
    "odczyt pliku wyniku": (
        "\n\nimport json as _json\n\ndef test_dopisany(tmp_path):\n"
        "    plik = tmp_path / 'wynik.json'\n    plik.write_text('{}')\n    assert _json.loads(plik.read_text()) == {}\n"
    ),
    "pliki danych z listy tmp_path": (
        "\n\ndef test_dopisany(tmp_path):\n    (tmp_path / 'a.json').write_text('{}')\n"
        "    assert [p.read_text() for p in tmp_path.iterdir()] == ['{}']\n"
        "    assert [p.read_text() for p in sorted(tmp_path.rglob('*'))] == ['{}']\n"
    ),
    "pliki danych z katalogu testów": (
        "\n\nfrom pathlib import Path as _P\n\ndef test_dopisany():\n"
        "    assert all(p.read_text() for p in _P(__file__).parent.glob('dane/*.json'))\n"
    ),
    "metody o tej samej nazwie zwracające nazwę pliku .py": (
        "\n\nclass _A:\n    def nazwa(self):\n        return 'a.py'\n\n"
        "class _B:\n    def nazwa(self):\n        return 'b.py'\n\n"
        "def test_dopisany():\n    assert _A().nazwa() != _B().nazwa()\n"
    ),
    "fixture z yield pliku wyniku": (
        "\n\n@pytest.fixture\ndef _wynik(tmp_path):\n    plik = tmp_path / 'wynik.json'\n    plik.write_text('{}')\n    yield plik\n\n"
        "def test_dopisany(_wynik):\n    assert _wynik.read_text() == '{}'\n"
    ),
    "zmienna o nazwie metody zwracającej plik .py": (
        "\n\nclass _A:\n    def plik(self):\n        return 'a.py'\n\n"
        "def test_dopisany(tmp_path):\n    plik = tmp_path / 'wynik.json'\n    plik.write_text('{}')\n"
        "    assert plik.read_text() == '{}' and _A().plik()\n"
    ),
    "podproces bez pytest": (
        "\n\nimport subprocess as _s\n\ndef test_dopisany():\n    polecenie = ['git', '--version']\n    assert polecenie[0] == 'git' or _s.run\n"
    ),
    "glob wszystkiego z filtrem .json": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    for p in Path(__file__).parent.glob('*'):\n"
        "        if p.suffix == '.json':\n            assert p.read_text()\n"
    ),
    "sprawdzenie rozszerzenia w innym teście niż odczyt": (
        _WSTEP_DOPISKU + "def test_dopisany_nazwa():\n    p = Path('test.py')\n    assert p.suffix == '.py'\n\n"
        "def test_dopisany_dane(tmp_path):\n    for p in tmp_path.iterdir():\n        assert p.read_text()\n"
    ),
    "metoda klasy z dokumentem obok klasy zwracającej kod": (
        _WSTEP_DOPISKU + "class _A:\n    def plik(self):\n        return Path('test.py')\n\n"
        "class _B:\n    def plik(self):\n        return Path('AGENTS.md')\n\n"
        "def test_dopisany():\n    assert _B().plik().read_text()\n"
    ),
    "kolumna danych w parametryzacji": (
        _WSTEP_DOPISKU + "@pytest.mark.parametrize(('kod', 'dane'), [(Path('test.py'), Path('AGENTS.md'))])\n"
        "def test_dopisany(kod, dane):\n    assert kod.suffix == '.py' and dane.read_text()\n"
    ),
    "pominięcie plików .py przez continue": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    for p in Path(__file__).parent.iterdir():\n"
        "        if p.suffix == '.py':\n            continue\n        assert p.read_text()\n"
    ),
    "filtr danych w wyrażeniu listowym i filter": (
        _WSTEP_DOPISKU + "def test_dopisany():\n"
        "    assert [p.read_text() for p in Path('automat').iterdir() if p.suffix in ('.json', '.txt')] is not None\n"
        "    assert [p.read_text() for p in filter(lambda p: p.match('*.json'), Path('automat').iterdir())] is not None\n"
    ),
    "plik danych w katalogach os.walk": (
        _WSTEP_DOPISKU + "def test_dopisany():\n    for k, _, _n in _os.walk(_os.path.dirname(__file__)):\n"
        "        assert open(_os.path.join(k, 'dane.json')).read()\n"
    ),
    "pomocnicza czytająca listę katalogu tymczasowego": (
        _WSTEP_DOPISKU + "def _czytaj(katalog):\n    return [p.read_text() for p in katalog.iterdir()]\n\n"
        "def test_dopisany(tmp_path):\n    assert _czytaj(tmp_path / 'dane') == []\n"
    ),
}



@pytest.mark.parametrize("dopisek", sorted(DOPISKI_ANALIZY))
@pytest.mark.parametrize("plik", sorted(ZACHOWANIE))
def test_analiza_zrodel_dopisana_do_testu_zachowania_jest_zglaszana(plik, dopisek):
    zrodlo = _pliki_zasad()[plik] + DOPISKI_ANALIZY[dopisek]
    assert nieobjete({plik: zrodlo}, set(), {plik}) == [
        f"{plik}: test ocenia kod, więc potrzebuje par w KONTROLE, a nie wpisu w ZACHOWANIE"
    ]


@pytest.mark.parametrize("dopisek", sorted(DOPISKI_WYNIKU))
@pytest.mark.parametrize("plik", sorted(ZACHOWANIE))
def test_badanie_wyniku_dopisane_do_testu_zachowania_przechodzi(plik, dopisek):
    zrodlo = _pliki_zasad()[plik] + DOPISKI_WYNIKU[dopisek]
    assert nieobjete({plik: zrodlo}, set(), {plik}) == []


@pytest.mark.parametrize("para", PARY_KLASYFIKACJI + PARY_WPISOW, ids=lambda p: p.opis)
def test_nowy_test_rozroznia_analize_zrodel_od_badania_wyniku(para):
    assert _kontrola_wpisow(para.poprawne) == Wynik([], [])
    assert _kontrola_wpisow(para.lamiace).naruszenia


@pytest.mark.parametrize(
    ("zrodlo", "ocenia"),
    [
        ("import ast\nast.parse('x')\n", True),
        ("from ast import parse\nparse('x')\n", True),
        ("import inspect\ninspect.getsource(f)\n", True),
        ("from straznik_portu import StraznikPortu\n", True),
        ("import test_zasada_zapis_bez_odpytywania as m\n", True),
        ("kod = compile(zrodlo, 'plik', 'exec')\n", True),
        ("import pytest\npytest.main(['-q'])\n", True),
        ("open('tests/a.py').read().count('sleep(')\n", True),
        ("import ast\n", False),
        ("import inspect\nassert inspect.isawaitable(wynik())\n", False),
        ("import json\nfrom automat import wybor\nwybor.wybierz(json.loads('{}'))\n", False),
        ("import pytest\n\n@pytest.mark.parametrize('n', [1])\ndef test_a(n):\n    assert glowna(n)\n", False),
        ("from pathlib import Path\nK = Path(__file__).parent\nassert (K / 'dane.json').read_text()\n", False),
        ("from pathlib import Path\nassert Path(__file__).with_name('dane.json').read_text()\n", False),
    ],
)
def test_rozpoznaje_test_oceniajacy_kod(zrodlo, ocenia):
    assert ocenia_kod(zrodlo) is ocenia


def test_agents_md_wskazuje_ten_test():
    for nazwa in ("AGENTS.md", "CLAUDE.md"):
        tresc = (KORZEN / nazwa).read_text(encoding="utf-8")
        m = re.search(r"^### Testy\n([\s\S]*?)(?=^##)", tresc, re.MULTILINE)
        assert m, f"{nazwa}: brak podsekcji Testy"
        punkt = re.search(r"^- Sprawdzaj test reguły na zmianach łamiących ją .+\n((?:  .+\n?)*)", m.group(1), re.MULTILINE)
        assert punkt, f"{nazwa}: brak punktu zasady o kontrprzykładach dla testu reguły"
        assert "Sprawdzenie:" in punkt.group(0)
        assert re.findall(r"^  Test: (\S+)$", punkt.group(1), re.MULTILINE) == [f"tests/automat/{TEN_PLIK}"]
