"""Zasada z AGENTS.md (Lekcje z odrzuceń, Testy): test czeka na sygnał zapisu, a nie odpytuje z przerwami.

Test współbieżności dostaje sygnał (`threading.Event`) ustawiany po rzeczywistym zapisie, czeka na niego
z limitem czasu służącym tylko do wykrycia zakleszczenia i dopiero potem czyta bazę.

Sprawdzenie jest statyczne i ma dwie części:

1. Pętle ponawiające odczyt z przerwą odmierzaną zegarem: `sleep` z `time` lub `asyncio`, `wait` z limitem
   na zdarzeniu, którego nikt nie ustawia, `wait` z niesprawdzonym wynikiem obok odczytu bazy, a także
   wywołanie funkcji lub lambdy pliku, która tak czeka (`przerwa()`). Czekanie, którego przekroczenie
   przerywa test (`assert ev.wait(5)`, `assertTrue`, `if not ev.wait(5): raise`), nie jest przerwą.
   Pętle sprzed zasady są wpisane w `DOTYCHCZASOWE` całym kodem: zmiana takiej pętli albo nowa pętla kładzie
   test. Atrapa zegara (`zegar.sleep`, `zegar.przesun`) nie jest rzeczywistym czekaniem i nie jest zgłaszana.
2. Kolejność w testach z sygnałem zapisu (zdarzenie ustawiane przy zapisie, na które czeka funkcja czytająca
   bazę): każde `set()` stoi po zapisie w swojej funkcji, każde czekanie ma limit i sprawdzony wynik, a każdy
   odczyt bazy w funkcji czekającej stoi po sprawdzonym czekaniu. Pliki z sygnałem są wpisane w `SYGNALY_ZAPISU`.
"""

from __future__ import annotations

import ast
import functools
import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import pytest

KORZEN = Path(__file__).resolve().parents[2]
TESTY = KORZEN / "tests"

# Pętle sprzed zasady: (plik, funkcja, kod pętli w zapisie ast.unparse). Wyjątek dotyczy dokładnie tej pętli:
# po każdej jej zmianie test pada, a wpisu nie poprawia się, tylko przepisuje pętlę na sygnał i wpis usuwa.
# Nowy wpis wolno dodać wyłącznie tam, gdzie test czeka na coś bez własnego sygnału (prawdziwa przeglądarka,
# obcy proces), nigdy dla zapisu wykonywanego przez kod projektu.
DOTYCHCZASOWE = [
    (
        "tests/automat/pomoc_agent_ai.py",
        "czekaj_na_wynik",
        """\
while time.monotonic() < termin:
    status, body, _ = get(cel[1])
    assert status == 200
    dane = json.loads(body)
    if not dane['dalej']:
        return (kod, html + dane['html'] + dane.get('podmiany', ''), nag)
    time.sleep(0.01)
""",
    ),
    (
        "tests/automat/test_agent_ai_strona.py",
        "test_post_wraca_przed_wynikiem_i_fragment_pokazuje_wynik",
        """\
for _ in range(100):
    dane = json.loads(self.get(adres)[1])
    if not dane['dalej']:
        break
    time.sleep(0.01)
""",
    ),
    (
        "tests/automat/test_api_agenta_cykl.py",
        "_poczekaj_na_koniec",
        """\
while time.monotonic() < koniec:
    if not start_cykl.trwa(kon):
        return
    time.sleep(0.03)
""",
    ),
    (
        "tests/automat/test_cien_chrome.py",
        "setUpClass",
        """\
for _ in range(50):
    if not cls.chrome.czy_laduje():
        break
    time.sleep(0.2)
""",
    ),
    (
        "tests/automat/test_cien_chrome.py",
        "test_czy_laduje_czeka_na_wolny_serwer_zanim_pusci_odczyt_dom",
        """\
for _ in range(50):
    if not chrome.czy_laduje():
        break
    time.sleep(0.1)
""",
    ),
    (
        "tests/automat/test_codex_grupa_procesow.py",
        "test_limit_czasu_konczy_cala_grupe",
        """\
while _zyje(pid) and time.monotonic() < koniec:
    time.sleep(0.01)
""",
    ),
    (
        "tests/automat/test_kreator_wyglad.py",
        "test_krok_7_duzy_przycisk_proby_i_nowe_style_stanow",
        """\
for _ in range(150):
    if not proba.trwa(self.kon):
        break
    time.sleep(0.05)
""",
    ),
    (
        "tests/automat/test_kreator_wyglad.py",
        "test_krok_7_duzy_przycisk_proby_i_nowe_style_stanow",
        """\
for _ in range(150):
    if not cykl.trwa(self.kon):
        break
    time.sleep(0.05)
""",
    ),
    (
        "tests/automat/test_panel_codex_logowanie.py",
        "fragment",
        """\
for _ in range(100):
    kod, tresc, _ = self.get('fragment/chatgpt-codex')
    self.assertEqual(kod, 200)
    wynik = json.loads(tresc)
    if wynik['dalej'] == dalej and tekst in wynik['html']:
        return wynik['html']
    time.sleep(0.03)
""",
    ),
    (
        "tests/automat/test_ponow_triaz.py",
        "poczekaj",
        """\
for _ in range(200):
    kod, tresc, _ = self.html_req('GET', adres)
    self.assertEqual(kod, 200, tresc)
    wynik = json.loads(tresc)
    if warunek(wynik):
        return wynik
    time.sleep(0.02)
""",
    ),
    (
        "tests/automat/test_pracuj_konto.py",
        "otworz",
        """\
for _ in range(50):
    if not self.chrome.czy_laduje():
        break
    time.sleep(0.2)
""",
    ),
    (
        "tests/automat/test_start_cykl.py",
        "poczekaj",
        """\
for _ in range(150):
    if not trwa(self.kon):
        return
    time.sleep(0.05)
""",
    ),
    (
        "tests/automat/test_start_cykl.py",
        "proba_z",
        """\
for _ in range(150):
    if not proba.trwa(self.kon):
        break
    time.sleep(0.05)
""",
    ),
    (
        "tests/automat/test_strona_start.py",
        "poczekaj_na_koniec",
        """\
for _ in range(100):
    if not proba.trwa(self.kon):
        return
    time.sleep(0.05)
""",
    ),
]

# Testy, w których zdarzenie sygnalizuje zakończenie rzeczywistego zapisu: plik -> nazwy zdarzeń.
SYGNALY_ZAPISU = {
    "tests/automat/test_cykl_rownolegly_reguly.py": {"piec_zapisanych"},
    "tests/czujka/test_czujka_rownolegle.py": {"szybki_zapisal"},
}

_PETLE = (ast.While, ast.For, ast.AsyncFor)
_FUNKCJE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_MODULY_ZEGARA = ("time", "asyncio")
_SQL_ODCZYT = re.compile(r"\s*(SELECT|WITH)\b", re.I)
_SQL_ZAPIS = re.compile(r"\s*(INSERT|UPDATE|DELETE|REPLACE)\b", re.I)
_SQL_WYWOLANIA = ("execute", "executemany", "executescript")
# Zachowana funkcja projektu, która zapisuje (`prawdziwy_zapis = zapis.zapisz_paczke`).
_FUNKCJA_ZAPISU = re.compile(r"zapis|save|write|insert|commit", re.I)


def _nazwa(wezel: ast.AST) -> str | None:
    if isinstance(wezel, ast.Name):
        return wezel.id
    if isinstance(wezel, ast.Attribute):
        baza = _nazwa(wezel.value)
        return f"{baza}.{wezel.attr}" if baza else wezel.attr
    return None


def _ogon(wezel: ast.AST) -> str | None:
    nazwa = _nazwa(wezel)
    return nazwa.rsplit(".", 1)[-1] if nazwa else None


def _wlasne(korzen: ast.AST, *, bez_petli: bool = False):
    """Węzły wykonywane w obiegu `korzen`: bez ciał funkcji zdefiniowanych w środku."""
    stos = list(ast.iter_child_nodes(korzen))
    while stos:
        wezel = stos.pop()
        yield wezel
        if isinstance(wezel, _FUNKCJE) or (bez_petli and isinstance(wezel, _PETLE)):
            continue
        stos.extend(ast.iter_child_nodes(wezel))


def _poz(wezel: ast.AST) -> tuple[int, int]:
    return (wezel.lineno, wezel.col_offset)


def _to_event(wezel: ast.AST) -> bool:
    return isinstance(wezel, ast.Call) and _ogon(wezel.func) == "Event"


def _sql(wywolanie: ast.Call) -> str:
    if not wywolanie.args:
        return ""
    arg = wywolanie.args[0]
    if isinstance(arg, ast.JoinedStr) and arg.values:
        arg = arg.values[0]
    return arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else ""


class Plik:
    """Co w pliku testów jest zdarzeniem, przerwą odmierzaną zegarem, odczytem bazy i zapisem."""

    def __init__(self, zrodlo: str):
        self.drzewo = ast.parse(zrodlo)
        wezly = list(ast.walk(self.drzewo))
        self.wywolania = [w for w in wezly if isinstance(w, ast.Call)]
        self.zegary: set[str] = set()  # nazwy modułów time i asyncio w tym pliku
        self.spanie: set[str] = set()  # nazwy sleep zaimportowane z tych modułów
        self.zdarzenia: set[str] = set()
        self.oryginaly: set[str] = set()  # `prawdziwy_zapis = zapis.zapisz_paczke`: zachowana funkcja zapisu
        for w in wezly:
            if isinstance(w, ast.Import):
                self.zegary |= {a.asname or a.name for a in w.names if a.name in _MODULY_ZEGARA}
            elif isinstance(w, ast.ImportFrom) and w.module in _MODULY_ZEGARA:
                self.spanie |= {a.asname or a.name for a in w.names if a.name == "sleep"}
            elif isinstance(w, (ast.Assign, ast.AnnAssign)) and w.value is not None:
                cele = w.targets if isinstance(w, ast.Assign) else [w.target]
                ogony = {o for o in map(_ogon, cele) if o}
                if _to_event(w.value):
                    self.zdarzenia |= ogony
                elif isinstance(w.value, ast.Attribute) and _FUNKCJA_ZAPISU.search(_nazwa(w.value) or ""):
                    self.oryginaly |= {c.id for c in cele if isinstance(c, ast.Name)}
        self.ustawiane = {_ogon(w.func.value) for w in self.wywolania if self._metoda(w, "set")} - {None}
        self.funkcje = [w for w in wezly if isinstance(w, (ast.FunctionDef, ast.AsyncFunctionDef))]

    @functools.cached_property
    def czytniki(self) -> set[str]:
        return self._domkniecie(self._sql_odczyt)

    @functools.cached_property
    def pisarze(self) -> set[str]:
        return self._domkniecie(self._sql_zapis)

    @staticmethod
    def _metoda(w: ast.Call, nazwa: str) -> bool:
        return isinstance(w.func, ast.Attribute) and w.func.attr == nazwa

    def _sql_odczyt(self, w: ast.Call) -> bool:
        return isinstance(w.func, ast.Attribute) and w.func.attr in _SQL_WYWOLANIA and bool(_SQL_ODCZYT.match(_sql(w)))

    def _sql_zapis(self, w: ast.Call) -> bool:
        if not isinstance(w.func, ast.Attribute):
            return False
        return w.func.attr == "commit" or (w.func.attr in _SQL_WYWOLANIA and bool(_SQL_ZAPIS.match(_sql(w))))

    def _domkniecie(self, bezposrednio) -> set[str]:
        """Nazwy funkcji pliku, które wykonują daną operację same albo przez inną funkcję pliku."""
        wolane = {f.name: [w for w in ast.walk(f) if isinstance(w, ast.Call)] for f in self.funkcje}
        nazwy = {n for n, wywolania in wolane.items() if any(map(bezposrednio, wywolania))}
        while True:
            nowe = {n for n, wywolania in wolane.items() if n not in nazwy and any(_ogon(w.func) in nazwy for w in wywolania)}
            if not nowe:
                return nazwy
            nazwy |= nowe

    def odczyt(self, w: ast.Call) -> bool:
        return self._sql_odczyt(w) or _ogon(w.func) in self.czytniki

    def zapis(self, w: ast.Call) -> bool:
        if self._sql_zapis(w) or _ogon(w.func) in self.pisarze:
            return True
        return isinstance(w.func, ast.Name) and w.func.id in self.oryginaly

    def czekanie(self, w: ast.Call) -> str | None:
        """Nazwa zdarzenia, na które czeka `x.wait(...)`; None dla innych wywołań."""
        if self._metoda(w, "wait") and _ogon(w.func.value) in self.zdarzenia:
            return _ogon(w.func.value)
        return None

    def _przerwa_wprost(self, w: ast.Call) -> bool:
        f = w.func
        if isinstance(f, ast.Name):
            return f.id in self.spanie
        if not isinstance(f, ast.Attribute):
            return False
        if f.attr == "sleep":
            return _nazwa(f.value) in self.zegary
        if f.attr == "wait" and (w.args or w.keywords) and id(w) not in self.przerywajace:
            return _to_event(f.value) or (_ogon(f.value) in self.zdarzenia - self.ustawiane)
        return False

    @functools.cached_property
    def pomocnicze_przerwy(self) -> set[str]:
        """Funkcje i lambdy pliku, których wywołanie raz czeka odmierzany czas (np. `def przerwa(): time.sleep(0.01)`)."""
        ciala: dict[str, list[ast.Call]] = {}
        for f in self.funkcje:
            ciala.setdefault(f.name, []).extend(w for w in _wlasne(f, bez_petli=True) if isinstance(w, ast.Call))
        for w in ast.walk(self.drzewo):
            if isinstance(w, ast.Assign) and isinstance(w.value, ast.Lambda):
                wywolania = [c for c in ast.walk(w.value.body) if isinstance(c, ast.Call)]
                for cel in w.targets:
                    if isinstance(cel, ast.Name):
                        ciala.setdefault(cel.id, []).extend(wywolania)
            elif isinstance(w, ast.Assign) and isinstance(w.value, ast.Call) and _ogon(w.value.func) == "partial":
                if w.value.args and self._odwolanie_do_spania(w.value.args[0]):
                    ciala.setdefault(_ogon(w.targets[0]) or "", []).append(ast.Call(func=w.value.args[0], args=[], keywords=[]))
        nazwy: set[str] = set()
        while True:
            nowe = {
                n
                for n, wywolania in ciala.items()
                if n not in nazwy and any(self._przerwa_wprost(c) or self._wolanie_pomocniczej(c, nazwy) for c in wywolania)
            }
            if not nowe:
                return nazwy
            nazwy |= nowe

    def _odwolanie_do_spania(self, wezel: ast.AST) -> bool:
        if isinstance(wezel, ast.Name):
            return wezel.id in self.spanie
        return isinstance(wezel, ast.Attribute) and wezel.attr == "sleep" and _nazwa(wezel.value) in self.zegary

    @staticmethod
    def _wolanie_pomocniczej(w: ast.Call, nazwy: set[str]) -> bool:
        f = w.func
        if isinstance(f, ast.Name):
            return f.id in nazwy
        return isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in ("self", "cls") and f.attr in nazwy

    def przerwa(self, w: ast.Call) -> bool:
        """Rzeczywiste czekanie odmierzane zegarem: sleep z time lub asyncio, wait na zdarzeniu bez set()
        albo wywołanie funkcji pliku, która tak czeka. Czekanie, którego przekroczenie przerywa test, nie jest przerwą."""
        return self._przerwa_wprost(w) or self._wolanie_pomocniczej(w, self.pomocnicze_przerwy)

    @functools.cached_property
    def zakresy(self) -> list[tuple[str, ast.AST]]:
        return [(getattr(z, "name", "<moduł>"), z) for z in (self.drzewo, *self.funkcje)]

    @functools.cached_property
    def przerywajace(self) -> set[int]:
        """Czekania na zdarzenie, których przekroczenie przerywa test (assert, assertTrue, `if not ...: raise`)."""
        wynik: set[int] = set()
        for _, zakres in self.zakresy:
            for straz in straze(self, zakres, self.zdarzenia):
                if straz.przerywa:
                    wynik |= {id(w) for w in straz.czekania}
        return wynik


class Straz(NamedTuple):
    """Sprawdzone czekanie: odczyt na pozycji z przedziału [od, do] odbywa się tylko po doczekaniu się sygnału."""

    czekania: list[ast.Call]
    od: tuple[int, int]
    do: tuple[int, int]
    przerywa: bool


_KONIEC = (10**9, 0)
_PORAZKA = ("fail", "skipTest", "skip", "exit")


def _konczy(cialo: list[ast.stmt]) -> bool:
    """Gałąź kończy test albo funkcję zanim dojdzie do odczytu."""
    if not cialo:
        return False
    ostatni = cialo[-1]
    if isinstance(ostatni, (ast.Raise, ast.Return)):
        return True
    if isinstance(ostatni, ast.Assert) and isinstance(ostatni.test, ast.Constant) and not ostatni.test.value:
        return True
    return isinstance(ostatni, ast.Expr) and isinstance(ostatni.value, ast.Call) and _ogon(ostatni.value.func) in _PORAZKA


def _koniec(wezel: ast.AST) -> tuple[int, int]:
    return (wezel.end_lineno, wezel.end_col_offset)


def straze(plik: Plik, zakres: ast.AST, zdarzenia: set[str]) -> list[Straz]:
    """Sprawdzone czekania na `zdarzenia` w obiegu `zakres`.

    Sprawdzony jest wynik wait w `assert`, w `assertTrue`, w `if not ...:` zakończonym raise, return albo fail
    (odczyt dopiero po instrukcji) i w `if ...:` (odczyt tylko w ciele). Wynik przypisany do zmiennej liczy się
    dopiero tam, gdzie zmienna jest tak sprawdzona; samo przypisanie niczego nie sprawdza.
    """
    nazwy: dict[str, list[ast.Call]] = {}

    def prawda(wyr: ast.AST) -> list[ast.Call]:
        if isinstance(wyr, ast.Call) and plik.czekanie(wyr) in zdarzenia:
            return [wyr]
        if isinstance(wyr, ast.Name):
            return list(nazwy.get(wyr.id, []))
        if isinstance(wyr, ast.BoolOp) and isinstance(wyr.op, ast.And):
            return [w for v in wyr.values for w in prawda(v)]
        return []

    wynik: list[Straz] = []
    for s in sorted((w for w in _wlasne(zakres) if isinstance(w, ast.stmt)), key=_poz):
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            nazwy[s.targets[0].id] = prawda(s.value) if isinstance(s.value, ast.Call) else []
        elif isinstance(s, ast.Assert):
            if czekania := prawda(s.test):
                wynik.append(Straz(czekania, _koniec(s), _KONIEC, True))
        elif isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and _ogon(s.value.func) == "assertTrue":
            if s.value.args and (czekania := prawda(s.value.args[0])):
                wynik.append(Straz(czekania, _koniec(s), _KONIEC, True))
        elif isinstance(s, ast.If):
            test = s.test
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
                if _konczy(s.body) and (czekania := prawda(test.operand)):
                    wynik.append(Straz(czekania, _koniec(s), _KONIEC, True))
            elif (czekania := prawda(test)) and s.body:
                wynik.append(Straz(czekania, _poz(s.body[0]), _koniec(s.body[-1]), False))
    return wynik


def _funkcja_wezla(drzewo: ast.AST) -> dict[int, str]:
    wynik: dict[int, str] = {}

    def idz(wezel: ast.AST, nazwa: str) -> None:
        for dziecko in ast.iter_child_nodes(wezel):
            if isinstance(dziecko, (ast.FunctionDef, ast.AsyncFunctionDef)):
                idz(dziecko, dziecko.name)
            else:
                wynik[id(dziecko)] = nazwa
                idz(dziecko, nazwa)

    idz(drzewo, "<moduł>")
    return wynik


def petle_odpytujace(zrodlo: str | Plik) -> list[tuple[str, str]]:
    """Pętle ponawiające odczyt z przerwą odmierzaną zegarem: (funkcja, kod pętli bez komentarzy)."""
    plik = zrodlo if isinstance(zrodlo, Plik) else Plik(zrodlo)
    wynik = []
    for petla in ast.walk(plik.drzewo):
        if not isinstance(petla, _PETLE):
            continue
        swoje = [w for w in _wlasne(petla) if isinstance(w, ast.Call)]
        czekania = [
            w for w in swoje if plik.czekanie(w) and (w.args or w.keywords) and id(w) not in plik.przerywajace
        ]
        # Przy odczycie bazy w pętli limit czasu wait odmierza przerwę, nawet gdy zdarzenie ktoś ustawia,
        # chyba że przekroczenie limitu przerywa test.
        if not (any(map(plik.przerwa, swoje)) or (czekania and any(map(plik.odczyt, swoje)))):
            continue
        warunek = isinstance(petla, ast.While) and not isinstance(petla.test, ast.Constant)
        wyjscie = any(isinstance(w, ast.Return) for w in _wlasne(petla)) or any(
            isinstance(w, ast.Break) for w in _wlasne(petla, bez_petli=True)
        )
        if warunek or wyjscie:
            wynik.append((petla, ast.unparse(petla)))
    if not wynik:
        return []
    funkcja = _funkcja_wezla(plik.drzewo)
    return [(funkcja[id(petla)], kod) for petla, kod in wynik]


def kolejnosc(zrodlo: str | Plik) -> tuple[set[str], list[str]]:
    """Sygnały zapisu w pliku i naruszenia kolejności: zapis, potem sygnał, potem sprawdzone czekanie i odczyt.

    Sygnał zapisu to zdarzenie ustawiane w funkcji wykonującej zapis, na które czeka funkcja czytająca bazę
    (bez względu na kolejność czekania i odczytu, żeby odczyt przed czekaniem był błędem). Każde jego `set()`
    stoi po zapisie w swojej funkcji. W każdej funkcji, która na niego czeka i czyta bazę, każdy odczyt stoi
    po czekaniu z limitem, którego wynik jest sprawdzony, a każde czekanie ma limit i sprawdzony wynik.
    """
    plik = zrodlo if isinstance(zrodlo, Plik) else Plik(zrodlo)
    if not plik.zdarzenia:
        return set(), []
    wywolania = [(n, z, sorted((w for w in _wlasne(z) if isinstance(w, ast.Call)), key=_poz)) for n, z in plik.zakresy]

    def ustawia(w: ast.Call) -> str | None:
        return _ogon(w.func.value) if plik._metoda(w, "set") and _ogon(w.func.value) in plik.zdarzenia else None

    przy_zapisie = {ustawia(w) for _, _, swoje in wywolania if any(map(plik.zapis, swoje)) for w in swoje} - {None}
    czekane = {plik.czekanie(w) for _, _, swoje in wywolania if any(map(plik.odczyt, swoje)) for w in swoje} - {None}
    sygnaly = przy_zapisie & czekane

    bledy: list[str] = []
    for nazwa_z, zakres, swoje in wywolania:
        zapisy = [w for w in swoje if plik.zapis(w)]
        for w in swoje:
            zdarzenie = ustawia(w)
            if zdarzenie not in sygnaly:
                continue
            if not zapisy:
                bledy.append(f"{nazwa_z}:{w.lineno}: {zdarzenie}.set() bez zapisu w tej funkcji sygnalizuje zapis, którego nie było")
            elif _poz(w) < _poz(zapisy[-1]):
                bledy.append(
                    f"{nazwa_z}:{w.lineno}: {zdarzenie}.set() stoi przed zapisem z wiersza {zapisy[-1].lineno}, a ma stać po nim"
                )

        czekania = [w for w in swoje if plik.czekanie(w) in sygnaly]
        odczyty = [w for w in swoje if plik.odczyt(w)]
        if not (czekania and odczyty):
            continue
        sprawdzone = straze(plik, zakres, sygnaly)
        uzyte = {id(c) for s in sprawdzone for c in s.czekania}
        for w in czekania:
            zdarzenie = plik.czekanie(w)
            if not (w.args or w.keywords):
                bledy.append(f"{nazwa_z}:{w.lineno}: {zdarzenie}.wait() bez limitu czasu nie wykryje zakleszczenia")
            elif id(w) not in uzyte:
                bledy.append(
                    f"{nazwa_z}:{w.lineno}: wynik {zdarzenie}.wait(...) nie jest sprawdzony, "
                    "więc limit czasu działa jak przerwa przed odczytem"
                )
        for r in odczyty:
            if not any(s.od <= _poz(r) <= s.do for s in sprawdzone):
                bledy.append(
                    f"{nazwa_z}:{r.lineno}: odczyt bazy nie stoi po sprawdzonym czekaniu na sygnał zapisu "
                    f"({', '.join(sorted(sygnaly))})"
                )
    return sygnaly, bledy


@functools.lru_cache(maxsize=1)
def _stan_testow() -> tuple[list[tuple[str, str, str]], dict[str, set[str]], list[str]]:
    """Pętle odpytujące, sygnały zapisu i naruszenia kolejności we wszystkich plikach testów."""
    petle, sygnaly, bledy = [], {}, []
    for sciezka in sorted(TESTY.rglob("*.py")):
        zrodlo = sciezka.read_text(encoding="utf-8")
        if not re.search(r"sleep|\.wait\(", zrodlo):
            continue
        nazwa, plik = sciezka.relative_to(KORZEN).as_posix(), Plik(zrodlo)
        petle += [(nazwa, funkcja, kod + "\n") for funkcja, kod in petle_odpytujace(plik)]
        znalezione, naruszenia = kolejnosc(plik)
        if znalezione:
            sygnaly[nazwa] = znalezione
        bledy += [f"{nazwa}:{b}" for b in naruszenia]
    return petle, sygnaly, bledy


def nowe_petle(petle: list[tuple[str, str, str]]) -> list[str]:
    """Pętle odpytujące spoza listy wyjątków, także zmieniona pętla z listy."""
    return [f"{plik}, {funkcja}:\n{kod}" for plik, funkcja, kod in (Counter(petle) - Counter(DOTYCHCZASOWE)).elements()]


def _zrodlo(plik: str) -> str:
    return (KORZEN / plik).read_text(encoding="utf-8")


def _petle_pliku(plik: str, zrodlo: str) -> list[tuple[str, str, str]]:
    inne = [p for p in _stan_testow()[0] if p[0] != plik]
    return inne + [(plik, funkcja, kod + "\n") for funkcja, kod in petle_odpytujace(zrodlo)]


SELECT_ZE_SLEEP = """
import time

def test_zapis(kon):
    watek.start()
    termin = time.monotonic() + 2.0
    while time.monotonic() < termin:
        if kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]:
            break
        time.sleep(0.01)
"""

FOR_Z_IMPORTOWANYM_SLEEP = """
from time import sleep as drzemka

def czekaj(kon):
    for _ in range(100):
        if not trwa(kon):
            return
        drzemka(0.05)
"""

SELECT_Z_WAIT_NA_NOWYM_ZDARZENIU = """
import threading

def test_zapis(kon):
    for _ in range(200):
        if kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]:
            break
        threading.Event().wait(0.01)
"""

SELECT_Z_WAIT_NA_ZDARZENIU_BEZ_SET = """
import threading

def test_zapis(kon):
    przerwa = threading.Event()
    while not kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]:
        przerwa.wait(timeout=0.01)
"""

SELECT_Z_WAIT_NA_SYGNALE_JAKO_PRZERWIE = """
import threading

def ile(kon):
    return kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]

def test_zapis(kon):
    stop = threading.Event()
    while not ile(kon):
        stop.wait(0.01)
    stop.set()
"""

SYGNAL_PO_ZAPISIE = """
import threading

def test_zapis(kon):
    zapisano = threading.Event()

    def zapisz():
        kon.execute("INSERT INTO oferty VALUES (1)")
        kon.commit()
        zapisano.set()

    threading.Thread(target=zapisz).start()
    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"
    assert kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0] == 1
"""

PRZERWA_W_FUNKCJI_POMOCNICZEJ = """
import time

def test_zapis(kon):
    def przerwa():
        time.sleep(0.01)

    watek.start()
    while not kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]:
        przerwa()
"""

PRZERWA_EVENT_WAIT_W_FUNKCJI_POMOCNICZEJ = """
import threading

def przerwa():
    threading.Event().wait(0.01)

def test_zapis(kon):
    for _ in range(200):
        if kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]:
            break
        przerwa()
"""

PRZERWA_W_LAMBDZIE = """
import time

def test_zapis(kon):
    przerwa = lambda: time.sleep(0.01)
    while not kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0]:
        przerwa()
"""

SYGNAL_PO_KAZDYM_ZAPISIE_Z_POTWIERDZENIEM = """
import threading

def test_trzy_zapisy(kon):
    gotowe = threading.Event()
    odebrane = threading.Event()

    def zapisuj():
        for nr in range(3):
            kon.execute("INSERT INTO oferty VALUES (?)", (nr,))
            kon.commit()
            gotowe.set()
            assert odebrane.wait(5), "test nie odebrał zapisu"
            odebrane.clear()

    threading.Thread(target=zapisuj).start()
    i = 0
    while i < 3:
        assert gotowe.wait(5), "zakleszczenie: zapis się nie zakończył"
        gotowe.clear()
        assert kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0] == i + 1
        odebrane.set()
        i += 1
"""

SLEEP_W_FUNKCJI_Z_PETLI = """
import time

def test_atrapa():
    for nazwa in ("a", "b"):
        atrapy[nazwa] = lambda: time.sleep(0.01)
    zegar.przesun(5.0)
"""

ATRAPA_ZEGARA_BEZ_BAZY = """
def test_ponowienia(zegar):
    for _ in range(3):
        if kolejka.gotowa(zegar.teraz()):
            break
        zegar.sleep(1.0)
    while zegar.teraz() < 10:
        zegar.przesun(1.0)
"""

WATEK_ROBOCZY_ZE_STOPEM = """
import threading

def test_praca():
    stop = threading.Event()

    def pracuj():
        while not stop.wait(0.01):
            krok()

    threading.Thread(target=pracuj).start()
    stop.set()
"""


@pytest.mark.parametrize(
    "zrodlo",
    [
        SELECT_ZE_SLEEP,
        FOR_Z_IMPORTOWANYM_SLEEP,
        SELECT_Z_WAIT_NA_NOWYM_ZDARZENIU,
        SELECT_Z_WAIT_NA_ZDARZENIU_BEZ_SET,
        SELECT_Z_WAIT_NA_SYGNALE_JAKO_PRZERWIE,
        PRZERWA_W_FUNKCJI_POMOCNICZEJ,
        PRZERWA_EVENT_WAIT_W_FUNKCJI_POMOCNICZEJ,
        PRZERWA_W_LAMBDZIE,
    ],
    ids=[
        "select-sleep",
        "for-sleep-z-importu",
        "select-wait-nowe-zdarzenie",
        "select-wait-bez-set",
        "select-wait-sygnal",
        "przerwa-sleep-w-funkcji",
        "przerwa-event-wait-w-funkcji",
        "przerwa-w-lambdzie",
    ],
)
def test_wykrywa_ponawianie_odczytu_z_przerwa(zrodlo):
    petle = petle_odpytujace(zrodlo)
    assert len(petle) == 1
    assert nowe_petle([("tests/nowy.py", *petle[0])])


@pytest.mark.parametrize(
    "zrodlo",
    [
        SYGNAL_PO_ZAPISIE,
        SYGNAL_PO_KAZDYM_ZAPISIE_Z_POTWIERDZENIEM,
        SLEEP_W_FUNKCJI_Z_PETLI,
        ATRAPA_ZEGARA_BEZ_BAZY,
        WATEK_ROBOCZY_ZE_STOPEM,
    ],
    ids=["sygnal-po-zapisie", "sygnal-z-potwierdzeniem-w-petli", "sleep-w-funkcji", "atrapa-zegara", "watek-ze-stopem"],
)
def test_nie_zglasza_sygnalu_ani_atrapy_zegara(zrodlo):
    assert petle_odpytujace(zrodlo) == []


@pytest.mark.parametrize(
    "zrodlo, sygnaly",
    [(SYGNAL_PO_ZAPISIE, {"zapisano"}), (SYGNAL_PO_KAZDYM_ZAPISIE_Z_POTWIERDZENIEM, {"gotowe"})],
    ids=["sygnal-po-zapisie", "sygnal-z-potwierdzeniem-w-petli"],
)
def test_sygnal_po_zapisie_ma_poprawna_kolejnosc(zrodlo, sygnaly):
    assert kolejnosc(zrodlo) == (sygnaly, [])


@pytest.mark.parametrize(
    "stare, nowe, blad",
    [
        (
            "        kon.commit()\n        zapisano.set()\n",
            "        zapisano.set()\n        kon.commit()\n",
            "zapisano.set() stoi przed zapisem",
        ),
        (
            '        kon.execute("INSERT INTO oferty VALUES (1)")\n        kon.commit()\n        zapisano.set()\n',
            '        zapisano.set()\n        kon.execute("INSERT INTO oferty VALUES (1)")\n        kon.commit()\n',
            "zapisano.set() stoi przed zapisem",
        ),
        (
            '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n',
            "    zapisano.wait(0.05)\n",
            "limit czasu działa jak przerwa",
        ),
        ("zapisano.wait(timeout=5.0)", "zapisano.wait()", "bez limitu czasu"),
        (
            '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n'
            '    assert kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0] == 1\n',
            '    assert kon.execute("SELECT COUNT(*) FROM oferty").fetchone()[0] == 1\n'
            '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n',
            "odczyt bazy nie stoi po sprawdzonym czekaniu",
        ),
        (
            '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n',
            "    ok = zapisano.wait(timeout=5.0)\n",
            "nie jest sprawdzony",
        ),
        (
            "    threading.Thread(target=zapisz).start()\n",
            "    zapisano.set()\n    threading.Thread(target=zapisz).start()\n",
            "zapisano.set() bez zapisu",
        ),
        (
            '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n',
            '    assert zapisano.wait(timeout=5.0), "zakleszczenie: zapis się nie zakończył"\n'
            '    kon.execute("SELECT COUNT(*) FROM oferty").fetchone()\n',
            None,
        ),
    ],
    ids=[
        "set-przed-commit",
        "set-przed-insert",
        "wait-bez-sprawdzenia",
        "wait-bez-limitu",
        "odczyt-przed-wait",
        "wynik-wait-w-nieuzywanej-zmiennej",
        "dodatkowy-set-bez-zapisu",
        "drugi-odczyt-po-sprawdzonym-wait",
    ],
)
def test_wykrywa_zla_kolejnosc_zapisu_sygnalu_i_odczytu(stare, nowe, blad):
    assert SYGNAL_PO_ZAPISIE.count(stare) == 1
    sygnaly, bledy = kolejnosc(SYGNAL_PO_ZAPISIE.replace(stare, nowe))
    assert sygnaly == {"zapisano"}
    if blad is None:
        assert bledy == []
    else:
        assert bledy and any(blad in b for b in bledy), bledy


CZUJKA = "tests/czujka/test_czujka_rownolegle.py"
START = "tests/automat/test_strona_start.py"

# Zmiany łamiące zasadę w prawdziwych testach: (plik, fragment, zamiana, co ma paść).
ZMIANY_LAMIACE = [
    (
        CZUJKA,
        """\
            ile = prawdziwy_zapis(magazyn, tabela, portal, oferty)
            if portal == "himalayas":
                szybki_zapisal.set()
""",
        """\
            if portal == "himalayas":
                szybki_zapisal.set()
            ile = prawdziwy_zapis(magazyn, tabela, portal, oferty)
""",
        "kolejnosc",
    ),
    (
        CZUJKA,
        """\
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        """\
                szybki_zapisal.wait(timeout=0.05)
                wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        "kolejnosc",
    ),
    (
        CZUJKA,
        """\
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        """\
                wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
                szybki_zapisal.wait(timeout=5.0)
""",
        "kolejnosc",
    ),
    (
        CZUJKA,
        """\
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        """\
                ok = szybki_zapisal.wait(timeout=5.0)
                wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        "kolejnosc",
    ),
    (
        CZUJKA,
        """\
        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(himalayas.URL):
                self.assertTrue(linkedin_w_trakcie.wait(timeout=5.0), "LinkedIn nie wystartował równolegle")
""",
        """\
        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            szybki_zapisal.set()
            if url.startswith(himalayas.URL):
                self.assertTrue(linkedin_w_trakcie.wait(timeout=5.0), "LinkedIn nie wystartował równolegle")
""",
        "kolejnosc",
    ),
    (
        CZUJKA,
        """\
        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(himalayas.URL):
                self.assertTrue(linkedin_w_trakcie.wait(timeout=5.0), "LinkedIn nie wystartował równolegle")
""",
        """\
        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
            if url.startswith(himalayas.URL):
                self.assertTrue(linkedin_w_trakcie.wait(timeout=5.0), "LinkedIn nie wystartował równolegle")
""",
        "kolejnosc",
    ),
    (
        CZUJKA,
        """\
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        """\
                def przerwa():
                    time.sleep(0.01)

                while not wiersze_db(self.k):
                    przerwa()
                wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        "petle",
    ),
    (
        CZUJKA,
        """\
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        """\
                for _ in range(500):
                    if wiersze_db(self.k):
                        break
                    threading.Event().wait(0.01)
                wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        "petle",
    ),
    (
        CZUJKA,
        """\
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        """\
                while not wiersze_db(self.k):
                    time.sleep(0.01)
                wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
""",
        "petle",
    ),
    (
        START,
        "if not proba.trwa(self.kon):",
        'if self.kon.execute("SELECT COUNT(*) FROM biegi").fetchone()[0]:',
        "petle",
    ),
]


@pytest.mark.parametrize(
    "plik, stare, nowe, pada",
    ZMIANY_LAMIACE,
    ids=[
        "set-przed-zapisem",
        "wait-jako-przerwa",
        "odczyt-przed-wait",
        "wynik-wait-w-nieuzywanej-zmiennej",
        "dodatkowy-set-przed-zapisem",
        "dodatkowy-odczyt-przed-wait",
        "petla-z-przerwa-w-funkcji",
        "petla-event-wait",
        "petla-sleep",
        "wyjatek-na-select",
    ],
)
def test_zmiana_lamiaca_zasade_w_prawdziwym_tescie_jest_wykryta(plik, stare, nowe, pada):
    zrodlo = _zrodlo(plik)
    assert zrodlo.count(stare) == 1, "fragment prawdziwego testu się zmienił: popraw przypadek"
    assert nowe_petle(_petle_pliku(plik, zrodlo)) == []
    zmienione = zrodlo.replace(stare, nowe)
    if "import time\n" not in zmienione:
        zmienione = "import time\n" + zmienione
    sygnaly, bledy = kolejnosc(zmienione)
    wynik = {
        "petle": bool(nowe_petle(_petle_pliku(plik, zmienione))),
        "kolejnosc": bool(bledy),
        "sygnaly": sygnaly != SYGNALY_ZAPISU.get(plik, set()),
    }
    assert wynik[pada], wynik


def test_testy_nie_dostaja_nowych_petli_odpytujacych():
    nowe = nowe_petle(_stan_testow()[0])
    assert not nowe, (
        "Test ponawia odczyt z przerwami odmierzanymi zegarem (nowa pętla albo zmieniona pętla z listy wyjątków). "
        "Zasygnalizuj koniec zapisu zdarzeniem ustawianym po zapisie i czekaj na nie z limitem czasu "
        "na zakleszczenie:\n" + "\n".join(nowe)
    )


def test_lista_wyjatkow_wskazuje_tylko_istniejace_petle():
    zbedne = (Counter(DOTYCHCZASOWE) - Counter(_stan_testow()[0])).elements()
    opis = "\n".join(f"{plik}, {funkcja}:\n{kod}" for plik, funkcja, kod in zbedne)
    assert not opis, f"Usuń z DOTYCHCZASOWE pętle, których nie ma już w testach:\n{opis}"


def test_sygnal_zapisu_stoi_po_zapisie_a_odczyt_po_czekaniu():
    _, sygnaly, bledy = _stan_testow()
    assert not bledy, "Kolejność ma być: zapis, sygnał, czekanie z limitem, odczyt:\n" + "\n".join(bledy)
    assert sygnaly == SYGNALY_ZAPISU, (
        "Lista testów z sygnałem zapisu różni się od stanu testów. Nowy test dopisz do SYGNALY_ZAPISU; "
        "gdy test z listy zniknął z wyniku, przestał czekać na sygnał przed odczytem bazy."
    )
