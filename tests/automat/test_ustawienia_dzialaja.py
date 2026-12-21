"""Test architektury: każdy klucz ze schematu ustawień (`automat/ustawienia_klucze*.py`) musi być czytany przez kod rozwiązania.

Decyzja D-2026-12-02-03: „wszystkie opcje ustawiane w panelu muszą być respektowane; nie może być tak, że to jest tylko okno,
po to, żeby było”. Test:
- analizuje AST kodu uruchomieniowego (automat, czujka, odsiew, potok, vps, bin — bez komentarzy, docstringów ani ekranów UI/kreatora),
  śledząc pełną ścieżkę odczytu (sekcja + klucz, aliasy lokalne, iteracje po stałych słownikach/krotkach);
- dla każdego klucza ze schematu sprawdza, że faktyczny konsument w kodzie rozwiązania odczytuje dokładnie tę ścieżkę;
- pilnuje, że sztucznie dodany klucz bez czytelnika — zarówno o unikalnej nazwie, jak i zbieżnej z innym kluczem
  (np. `stale_odpowiedzi.telefon`, `wysylka.poziom`, `przegladarka.port`, `filtry.location`, `progi.tytul`, `nadpisania.dostawca`) —
  oblewa sprawdzenie dla każdego pliku konfiguracji;
- pilnuje, że w opisach panelu nie ma dopisków o ręcznym dopasowaniu plików systemu ani restarcie;
- sprawdza działanie podłączonych ustawień (`stale_odpowiedzi.pensja` w `kroki_formularz` oraz natychmiastowe odświeżanie
  ustawień `automat.toml` w działającym panelu bez restartu serwera).
"""

from __future__ import annotations

import ast
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pomoc  # noqa: E402
import pomoc_ustawienia as pu  # noqa: E402
import test_strona_ustawienia as tsu  # noqa: E402

from automat import kroki_formularz as kf  # noqa: E402
from automat import ocena_wyglad, serwer_strony, strona  # noqa: E402
from automat import stan as st  # noqa: E402
from automat import ustawienia_klucze as uk  # noqa: E402
from automat.preferencje_trybu import WZORCE_TRYBU  # noqa: E402
from automat.ustawienia_typy import Klucz, fabryka  # noqa: E402
from odsiew.wzorce import DOMYSLNE_PROGI  # noqa: E402
from czujka.konfiguracja import FILTRY_WSPOLNE  # noqa: E402
from czujka.zrodla import AGREGATORY as AGREGATORY_CZUJKI  # noqa: E402
from czujka.zrodla import PORTALE as PORTALE_CZUJKI  # noqa: E402

KORZEN = pomoc.KORZEN

# Jedyna lista wyjątków: klucz schematu -> jedno zdanie powodu (pusta: każde pole w panelu działa).
WYJATKI: dict[str, str] = {}

# Dopiski w panelu o ręcznym dopasowaniu plików systemu lub wymaganym restarcie.
WZORZEC_RECZNEGO_KROKU = re.compile(
    r"trzeba dopasować|dopasować plik|plik harmonogramu|po restarcie|wymaga restartu|zrestartuj",
    re.IGNORECASE,
)

# Pliki samego UI ustawień, kreatora i instalatora — wyświetlenie lub zapis pola w panelu nie oznacza, że program go używa.
PLIKI_UI_AUTOMATU = frozenset(
    {
        "strona_ustawienia.py",
        "strona_zaawansowane.py",
        "strona_agent_ai.py",
        "strona_start.py",
        "instaluj.py",
    }
)

# Czytelnicy `kandydat.toml` w rozwiązaniu (poza generycznym korpusem w `kontrola_formularza.py`, który przepuszcza każdy klucz).
CZYTELNICY_KANDYDATA = frozenset(
    {
        "automat/kroki_formularz.py",
        "automat/kryteria.py",
        "automat/preferencje_trybu.py",
        "automat/teczka.py",
        "automat/baza_kontakt.py",
        "automat/baza_rozmowa.py",
        "automat/baza_rozmowa_akcje.py",
        "bin/list-md2html.py",
    }
)

# Konsumenci `wysylka-mac.toml` (poza samym walidatorem `konfiguracja_mac.py`).
KONSUMENCI_WYSYLKI = frozenset(
    {
        "automat/chrome.py",
        "automat/chrome_start.py",
        "automat/poczta_wysylka.py",
        "automat/przegladarka.py",
        "automat/przebieg_wysylki.py",
        "automat/tryby_wysylki.py",
        "automat/wysylka_mac.py",
    }
)

# Funkcje-owijki, które zwracają ten sam słownik konfiguracji (ew. z domyślnymi).
OWIJKI_SLOWNIKA = frozenset({"dict", "_filtry", "_rozwin_filtry", "odczytaj_ustawienia", "sprawdz"})


def _czy_plik_ui(rel: str) -> bool:
    if not rel.startswith("automat/"):
        return False
    nazwa = Path(rel).name
    return nazwa.startswith(("ustawienia", "start_")) or nazwa in PLIKI_UI_AUTOMATU


def _parsuj(sciezka: Path) -> ast.Module:
    return ast.parse(sciezka.read_text(encoding="utf-8"), filename=str(sciezka))


def _nazwij_expr(wezel: ast.AST) -> str | None:
    """Zamienia łańcuch `a.b.c` na napis `'a.b.c'`; inne wyrażenia -> None."""
    if isinstance(wezel, ast.Name):
        return wezel.id
    if isinstance(wezel, ast.Attribute):
        baza = _nazwij_expr(wezel.value)
        return f"{baza}.{wezel.attr}" if baza else None
    return None


def _symbole_uzyte(drzewo: ast.AST) -> set[str]:
    """Nazwy zmiennych i atrybutów użytych w pliku (bez docstringów i definicji)."""
    sym: set[str] = set()
    for w in ast.walk(drzewo):
        if isinstance(w, ast.Attribute):
            sym.add(w.attr)
        elif isinstance(w, ast.Name) and isinstance(w.ctx, ast.Load):
            sym.add(w.id)
    return sym


def _kolekcje_modulu(drzewo: ast.Module) -> tuple[dict[str, set[str]], dict[str, dict[int, set[str]]], dict[str, str]]:
    """Wyciąga stałe modułowe: zbiory kluczy/napisów, kolumny par/krotek oraz stałe napisowe (np. `ETAP = '...'`)."""
    zbiory: dict[str, set[str]] = {}
    kolumny: dict[str, dict[int, set[str]]] = {}
    napisy_stale: dict[str, str] = {}
    for stmt in drzewo.body:
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            continue
        cele = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        nazwy = [c.id for c in cele if isinstance(c, ast.Name)]
        if not nazwy or stmt.value is None:
            continue
        val = stmt.value
        if isinstance(val, ast.Constant) and isinstance(val.value, str):
            for n in nazwy:
                napisy_stale[n] = val.value
        elif isinstance(val, ast.Dict):
            kl = {k.value for k in val.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
            if kl:
                for n in nazwy:
                    zbiory[n] = kl
        elif isinstance(val, (ast.Tuple, ast.List, ast.Set)):
            proste = {e.value for e in val.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
            if proste:
                for n in nazwy:
                    zbiory[n] = proste
            krotki = [e for e in val.elts if isinstance(e, (ast.Tuple, ast.List))]
            if krotki:
                po_idx: dict[int, set[str]] = {}
                for kr in krotki:
                    for i, elem in enumerate(kr.elts):
                        if isinstance(elem, ast.Constant) and isinstance(elem.value, str):
                            po_idx.setdefault(i, set()).add(elem.value)
                if po_idx:
                    for n in nazwy:
                        kolumny[n] = po_idx
    return zbiory, kolumny, napisy_stale


def _domeny_parametrow(drzewo: ast.Module, zbiory: dict[str, set[str]]) -> dict[str, set[str]]:
    """Wyprowadza skończoną dziedzinę parametru z użycia `SLOWNIK[param]` w tym samym module (np. `TYTUL[jezyk]`)."""
    domeny: dict[str, set[str]] = {}
    for w in ast.walk(drzewo):
        if (
            isinstance(w, ast.Subscript)
            and isinstance(w.value, ast.Name)
            and w.value.id in zbiory
            and isinstance(w.slice, ast.Name)
        ):
            domeny.setdefault(w.slice.id, set()).update(zbiory[w.value.id])
    return domeny


def _czy_wczytaj_plik_a(wezel: ast.AST) -> bool:
    """Czy wyrażenie to `us.wczytaj(us.sciezki_plikow(...)['A'])`."""
    if not (isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Attribute) and wezel.func.attr == "wczytaj"):
        return False
    for pod in ast.walk(wezel):
        if (
            isinstance(pod, ast.Subscript)
            and isinstance(pod.slice, ast.Constant)
            and pod.slice.value == "A"
        ):
            return True
    return False


def _zbierz_sciezki_w_pliku(
    drzewo: ast.Module,
    korzenie: dict[str, tuple[str, ...]],
    *,
    rozbij_kropke: frozenset[str] = frozenset(),
    loadery_korzenia: frozenset[str] = frozenset(),
    wczytaj_plik_a: bool = False,
) -> set[tuple[str, ...]]:
    """Śledzi w AST wszystkie pełne ścieżki słownikowe odczytane od zadanych korzeni (`a['x']['y']`, aliasy, pętle)."""
    zbiory, kolumny, napisy_stale = _kolekcje_modulu(drzewo)
    domeny_param = _domeny_parametrow(drzewo, zbiory)
    odczytane: set[tuple[str, ...]] = set()

    def _zbierz_zakres(instrukcje: list[ast.stmt], zmienne_start: dict[str, tuple[str, ...]] | None = None) -> None:
        zmienne: dict[str, tuple[str, ...]] = dict(zmienne_start or {})
        iteratory: dict[str, set[str]] = {}

        def _klucze_z_wezla(w: ast.AST, dziel_kropke: bool) -> list[tuple[str, ...]]:
            if isinstance(w, ast.Constant) and isinstance(w.value, str):
                if dziel_kropke and "." in w.value:
                    return [tuple(w.value.split("."))]
                return [(w.value,)]
            if isinstance(w, ast.Name):
                if w.id in iteratory:
                    return [(k,) for k in iteratory[w.id]]
                if w.id in napisy_stale:
                    return [(napisy_stale[w.id],)]
                if w.id in domeny_param:
                    return [(k,) for k in domeny_param[w.id]]
                return []
            if isinstance(w, ast.IfExp):
                return _klucze_z_wezla(w.body, dziel_kropke) + _klucze_z_wezla(w.orelse, dziel_kropke)
            return []

        def _bind_iter(cel: ast.AST, zrodlo: ast.AST) -> dict[str, set[str]]:
            nowe: dict[str, set[str]] = {}
            # `for k, v in CONST.items():`
            if (
                isinstance(zrodlo, ast.Call)
                and isinstance(zrodlo.func, ast.Attribute)
                and zrodlo.func.attr == "items"
                and isinstance(zrodlo.func.value, ast.Name)
                and zrodlo.func.value.id in zbiory
            ):
                kl = zbiory[zrodlo.func.value.id]
                if isinstance(cel, ast.Tuple) and cel.elts and isinstance(cel.elts[0], ast.Name):
                    nowe[cel.elts[0].id] = kl
                elif isinstance(cel, ast.Name):
                    nowe[cel.id] = kl
                return nowe
            # `for x in CONST:` lub `for e, p in CONST_PAIRS:`
            if isinstance(zrodlo, ast.Name):
                if isinstance(cel, ast.Name) and zrodlo.id in zbiory:
                    nowe[cel.id] = zbiory[zrodlo.id]
                elif isinstance(cel, ast.Tuple) and zrodlo.id in kolumny:
                    for idx, elem in enumerate(cel.elts):
                        if isinstance(elem, ast.Name) and idx in kolumny[zrodlo.id]:
                            nowe[elem.id] = kolumny[zrodlo.id][idx]
                return nowe
            # `for x in ("imie", "nazwisko"):`
            if isinstance(zrodlo, (ast.Tuple, ast.List, ast.Set)) and isinstance(cel, ast.Name):
                proste = {e.value for e in zrodlo.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
                if proste:
                    nowe[cel.id] = proste
            return nowe

        def _rozwin(expr: ast.AST) -> list[tuple[str, ...]]:
            nazwa = _nazwij_expr(expr)
            if nazwa and nazwa in korzenie:
                return [korzenie[nazwa]]
            if isinstance(expr, ast.Name) and expr.id in zmienne:
                return [zmienne[expr.id]]
            if isinstance(expr, ast.BoolOp) and isinstance(expr.op, ast.Or):
                wynik: list[tuple[str, ...]] = []
                for v in expr.values:
                    p = _rozwin(v)
                    if p and not wynik:
                        wynik = p
                return wynik
            if isinstance(expr, ast.Dict):
                wynik = []
                for k, v in zip(expr.keys, expr.values):
                    if k is not None:
                        _rozwin(k)
                    pv = _rozwin(v)
                    if k is None and pv:
                        wynik.extend(pv)
                return wynik
            if isinstance(expr, ast.Subscript):
                bazy = _rozwin(expr.value)
                _rozwin(expr.slice)
                if bazy:
                    nazwa_bazy = _nazwij_expr(expr.value) or ""
                    klucze = _klucze_z_wezla(expr.slice, nazwa_bazy in rozbij_kropke)
                    out = [b + k for b in bazy for k in klucze]
                    odczytane.update(out)
                    return out
                return []
            if isinstance(expr, ast.Call):
                # `baza.get(klucz, ...)`
                if isinstance(expr.func, ast.Attribute) and expr.func.attr == "get" and expr.args:
                    bazy = _rozwin(expr.func.value)
                    for a in expr.args:
                        _rozwin(a)
                    for kw in expr.keywords:
                        _rozwin(kw.value)
                    if bazy:
                        klucze = _klucze_z_wezla(expr.args[0], False)
                        out = [b + k for b in bazy for k in klucze]
                        odczytane.update(out)
                        return out
                    return []
                # `getattr(kon, "dane", kon)` -> traktuj jak korzeń `kon.dane`
                if (
                    isinstance(expr.func, ast.Name)
                    and expr.func.id == "getattr"
                    and len(expr.args) >= 2
                    and isinstance(expr.args[1], ast.Constant)
                    and expr.args[1].value == "dane"
                ):
                    b = _nazwij_expr(expr.args[0])
                    if b and f"{b}.dane" in korzenie:
                        return [korzenie[f"{b}.dane"]]
                nazwa_fn = _nazwij_expr(expr.func) or ""
                if nazwa_fn + "()" in korzenie:
                    for a in expr.args:
                        _rozwin(a)
                    return [korzenie[nazwa_fn + "()"]]
                # Loadery pliku (np. `tomllib.load(...)`, `wczytaj_kandydata(...)`)
                if nazwa_fn in loadery_korzenia or (
                    isinstance(expr.func, ast.Attribute) and expr.func.attr in loadery_korzenia
                ):
                    for a in expr.args:
                        _rozwin(a)
                    for kw in expr.keywords:
                        _rozwin(kw.value)
                    return [()]
                # Owijki słownika (`dict(x)`, `_filtry(x)`, `odczytaj_ustawienia(x)` itd.)
                if (
                    isinstance(expr.func, ast.Name)
                    and expr.func.id in OWIJKI_SLOWNIKA
                    and expr.args
                ):
                    pierwszy = _rozwin(expr.args[0])
                    for a in expr.args[1:]:
                        _rozwin(a)
                    for kw in expr.keywords:
                        _rozwin(kw.value)
                    return pierwszy
                _rozwin(expr.func)
                for a in expr.args:
                    _rozwin(a)
                for kw in expr.keywords:
                    _rozwin(kw.value)
                return []
            if isinstance(expr, ast.IfExp):
                _rozwin(expr.test)
                return _rozwin(expr.body) + _rozwin(expr.orelse)
            if isinstance(expr, ast.NamedExpr):
                p = _rozwin(expr.value)
                if len(p) == 1 and isinstance(expr.target, ast.Name):
                    zmienne[expr.target.id] = p[0]
                return p
            if isinstance(expr, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                stare_it = dict(iteratory)
                try:
                    for gen in expr.generators:
                        _rozwin(gen.iter)
                        iteratory.update(_bind_iter(gen.target, gen.iter))
                        for cond in gen.ifs:
                            _rozwin(cond)
                    if isinstance(expr, ast.DictComp):
                        _rozwin(expr.key)
                        _rozwin(expr.value)
                    else:
                        _rozwin(expr.elt)
                finally:
                    iteratory.clear()
                    iteratory.update(stare_it)
                return []
            for dziecko in ast.iter_child_nodes(expr):
                if isinstance(dziecko, ast.expr):
                    _rozwin(dziecko)
            return []

        def _odwiedz(instrukcja: ast.stmt) -> None:
            if isinstance(instrukcja, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Osobny zakres dla funkcji zagnieżdżonej (dziedziczy znane aliasy z otaczającej funkcji).
                _zbierz_zakres(instrukcja.body, zmienne)
                return
            if isinstance(instrukcja, ast.ClassDef):
                for cz in instrukcja.body:
                    if isinstance(cz, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        _zbierz_zakres(cz.body, zmienne)
                return
            if isinstance(instrukcja, ast.Assign):
                # Specjalny przypadek: `dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])`
                if (
                    wczytaj_plik_a
                    and _czy_wczytaj_plik_a(instrukcja.value)
                    and len(instrukcja.targets) == 1
                    and isinstance(instrukcja.targets[0], ast.Tuple)
                    and instrukcja.targets[0].elts
                    and isinstance(instrukcja.targets[0].elts[0], ast.Name)
                ):
                    _rozwin(instrukcja.value)
                    zmienne[instrukcja.targets[0].elts[0].id] = ()
                    return
                # Specjalny przypadek: `proces, ..., u = cs.uruchom_proces(ustawienia, ...)`
                if (
                    isinstance(instrukcja.value, ast.Call)
                    and isinstance(instrukcja.value.func, ast.Attribute)
                    and instrukcja.value.func.attr == "uruchom_proces"
                    and instrukcja.value.args
                    and len(instrukcja.targets) == 1
                    and isinstance(instrukcja.targets[0], ast.Tuple)
                    and instrukcja.targets[0].elts
                    and isinstance(instrukcja.targets[0].elts[-1], ast.Name)
                ):
                    p0 = _rozwin(instrukcja.value.args[0])
                    _rozwin(instrukcja.value)
                    if len(p0) == 1:
                        zmienne[instrukcja.targets[0].elts[-1].id] = p0[0]
                    return
                p = _rozwin(instrukcja.value)
                if len(p) == 1:
                    for cel in instrukcja.targets:
                        if isinstance(cel, ast.Name):
                            zmienne[cel.id] = p[0]
                return
            if isinstance(instrukcja, ast.AnnAssign) and instrukcja.value is not None:
                p = _rozwin(instrukcja.value)
                if len(p) == 1 and isinstance(instrukcja.target, ast.Name):
                    zmienne[instrukcja.target.id] = p[0]
                return
            if isinstance(instrukcja, ast.For):
                _rozwin(instrukcja.iter)
                stare_it = dict(iteratory)
                try:
                    iteratory.update(_bind_iter(instrukcja.target, instrukcja.iter))
                    for s in instrukcja.body:
                        _odwiedz(s)
                finally:
                    iteratory.clear()
                    iteratory.update(stare_it)
                for s in instrukcja.orelse:
                    _odwiedz(s)
                return
            if isinstance(instrukcja, ast.With):
                for item in instrukcja.items:
                    _rozwin(item.context_expr)
                for s in instrukcja.body:
                    _odwiedz(s)
                return
            if isinstance(instrukcja, ast.If):
                _rozwin(instrukcja.test)
                for s in instrukcja.body:
                    _odwiedz(s)
                for s in instrukcja.orelse:
                    _odwiedz(s)
                return
            if isinstance(instrukcja, ast.Try):
                for s in instrukcja.body + instrukcja.orelse + instrukcja.finalbody:
                    _odwiedz(s)
                for h in instrukcja.handlers:
                    for s in h.body:
                        _odwiedz(s)
                return
            if isinstance(instrukcja, ast.While):
                _rozwin(instrukcja.test)
                for s in instrukcja.body + instrukcja.orelse:
                    _odwiedz(s)
                return
            for dziecko in ast.iter_child_nodes(instrukcja):
                if isinstance(dziecko, ast.expr):
                    _rozwin(dziecko)

        for instr in instrukcje:
            _odwiedz(instr)

    _zbierz_zakres(drzewo.body)
    return odczytane


def _korzenie_kon() -> dict[str, tuple[str, ...]]:
    return {
        "kon": (),
        "kon.dane": (),
        "self.kon": (),
        "self.kon.dane": (),
        "k.kon": (),
        "k.kon.dane": (),
        "w.kon": (),
        "w.kon.dane": (),
        "p.kon": (),
        "p.kon.dane": (),
    }


def _stale_odsiewu_ze_zrodel(drzewo: ast.Module) -> dict[tuple[str, ...], set[str]]:
    """Mapuje ścieżkę w `odsiew.toml` (np. `('progi', 'max_prob_3b')`) na stałe modułowe z `odsiew/ustawienia.py`."""
    mapa: dict[tuple[str, ...], set[str]] = {}
    for w in ast.walk(drzewo):
        if not isinstance(w, (ast.Assign, ast.AnnAssign)):
            continue
        cele = w.targets if isinstance(w, ast.Assign) else [w.target]
        nazwy = [c.id for c in cele if isinstance(c, ast.Name) and c.id.isupper()]
        if not nazwy or w.value is None:
            continue
        # 1. `CONST = _prog_int(PROGI, 'klucz', ...)` / `_prog_float(PROGI, 'klucz', ...)`
        if (
            isinstance(w.value, ast.Call)
            and isinstance(w.value.func, ast.Name)
            and w.value.func.id in ("_prog_int", "_prog_float")
            and len(w.value.args) >= 2
            and isinstance(w.value.args[1], ast.Constant)
            and isinstance(w.value.args[1].value, str)
        ):
            for n in nazwy:
                mapa.setdefault(("progi", w.value.args[1].value), set()).add(n)
            continue
        # 2. `CONST = okno_godzin(PROGI)`
        if (
            isinstance(w.value, ast.Call)
            and isinstance(w.value.func, ast.Name)
            and w.value.func.id == "okno_godzin"
        ):
            sc_okna = _zbierz_sciezki_w_pliku(_parsuj(KORZEN / "odsiew" / "okno.py"), {"progi": ("progi",)})
            for sc in sc_okna:
                for n in nazwy:
                    mapa.setdefault(sc, set()).add(n)
            continue
        # 3. `CONST = list(WZORCE['klucz'])` / `int(ALARM_AI['klucz'])` / `str((DANE.get('powiadomienie') or {}).get('polecenie'))`
        sc_prawa = _zbierz_sciezki_w_pliku(
            ast.Module(body=[w], type_ignores=[]),
            {
                "DANE": (),
                "WZORCE": ("wzorce",),
                "ALARM_AI": ("alarm_ai",),
                "PROGI": ("progi",),
            },
        )
        for sc in sc_prawa:
            for n in nazwy:
                mapa.setdefault(sc, set()).add(n)
    return mapa


def _argumenty_wywolan(drzewo, nazwa, pozycja):
    return {
        w.args[pozycja].value
        for w in ast.walk(drzewo)
        if isinstance(w, ast.Call) and _nazwij_expr(w.func) == nazwa
        and len(w.args) > pozycja and isinstance(w.args[pozycja], ast.Constant)
        and isinstance(w.args[pozycja].value, str)
    }


def _kryteria_przekazywane(drzewa, symbole, odsiew_kons, wynik):
    """Przechodzi od czytnika wspólnych ustawień do konkretnych odbiorców."""
    wlasne = ("wzorce", "klucze_duplikatu")
    if wlasne in _zbierz_sciezki_w_pliku(drzewa["automat/polityka_duplikatow.py"], {"dane": ()}):
        for plik, moduly in (
            ("A", ("automat/wybor.py",)),
            ("O", ("odsiew/bramki.py", "odsiew/duble.py")),
        ):
            for modul in moduly:
                wynik[plik].update(wlasne + (etap,) for etap in _argumenty_wywolan(drzewa[modul], "dedup.klucze", 1))
    if "klucze_duplikatu" in symbole["czujka/uruchom.py"] and "klucze" in symbole["czujka/filtry.py"]:
        odczyty = _zbierz_sciezki_w_pliku(drzewa["czujka/konfiguracja.py"], {"surowe": ()})
        wynik["C"].update(odczyty & {wlasne + ("agregatory",)})

    stawka = drzewa["automat/polityka_stawki.py"]
    if ("stawka",) in _zbierz_sciezki_w_pliku(stawka, {"dane": ()}) and "normalizacja" in symbole["czujka/uruchom.py"]:
        wynik["O"].update(_zbierz_sciezki_w_pliku(drzewa["czujka/stawka.py"], {"ustawienia": ("stawka",)}))
        if ("kursy_pln",) in _zbierz_sciezki_w_pliku(stawka, {"dane": ()}) and "kursy" in symbole["czujka/stawka.py"]:
            przypisanie = next(w for w in stawka.body if isinstance(w, ast.Assign)
                               and any(isinstance(c, ast.Name) and c.id == "KURSY_PLN" for c in w.targets))
            wynik["O"].update(("stawka", "kursy_pln", k.value) for k in przypisanie.value.keys)

    zrodla = _zbierz_sciezki_w_pliku(drzewa["odsiew/filtry_zrodla.py"], {"ust.DANE": ()})
    for modul in odsiew_kons.values():
        sciezki = _zbierz_sciezki_w_pliku(modul, {
            "filtry_zrodla.wzorce()": ("wzorce",),
            "filtry_zrodla.alarm()": ("alarm_ai",),
        })
        progi = _argumenty_wywolan(modul, "filtry_zrodla.prog", 1)
        if ("progi_portali",) in zrodla:
            wynik["O"].update(("progi_portali", p, n) for p in PORTALE_CZUJKI for n in progi)
        for sekcja, pole in (sc for sc in sciezki if len(sc) == 2):
            wynik["O"].add((sekcja, pole))
            if sekcja == "wzorce" or ("alarm_ai_portali",) in zrodla:
                wynik["O"].update((sekcja + "_portali", p, pole) for p in PORTALE_CZUJKI)


def _sito_trybu(odsiew_kons, symbole, wynik):
    """Odsiew skryptem, tryb pracy: `ustawienia()` czyta każde pole z `pola()` wspólnie i dla źródła oferty."""
    from odsiew import skrypt_tryb_slowa as sito

    modul = odsiew_kons["odsiew/skrypt_tryb_slowa.py"]
    odczyty = _zbierz_sciezki_w_pliku(modul, {"ust.DANE": ()})
    funkcja = next(w for w in modul.body if isinstance(w, ast.FunctionDef) and w.name == "ustawienia")
    if "pola" not in _symbole_uzyte(funkcja) or "ustawienia" not in symbole["odsiew/skrypt_tryb.py"]:
        return
    if ("odsiew_skrypt", "tryb") in odczyty:
        wynik["O"].update(("odsiew_skrypt", "tryb", pole) for pole in sito.pola())
    if ("odsiew_skrypt_portali",) in odczyty and "portal" in _symbole_uzyte(funkcja):
        wynik["O"].update(("odsiew_skrypt_portali", p, "tryb", pole) for p in PORTALE_CZUJKI for pole in sito.pola())


def _kraj_skryptu(odsiew_kons, wynik):
    """Łączy ustawienia wspólne i źródłowe z polami rzeczywiście używanymi przy ocenie kraju."""
    from odsiew import skrypt_kraj

    modul = odsiew_kons["odsiew/skrypt_kraj.py"]
    odczyty = _zbierz_sciezki_w_pliku(modul, {"ust.DANE": ()})
    ocena = next(w for w in modul.body if isinstance(w, ast.FunctionDef) and w.name == "_ocen")
    pola = _zbierz_sciezki_w_pliku(ocena, {"wartosci": ()}) & {(p,) for p in skrypt_kraj.DOMYSLNE}
    if ("odsiew_skrypt", "kraj") in odczyty:
        wynik["O"].update(("odsiew_skrypt", "kraj") + pole for pole in pola)
    if ("odsiew_skrypt_portali",) in odczyty and "portal" in _symbole_uzyte(modul):
        wynik["O"].update(("odsiew_skrypt_portali", p, "kraj") + pole for p in PORTALE_CZUJKI for pole in pola)


def _listy_skryptu(odsiew_kons, wynik, sekcja, domyslne):
    """Łączy wspólne i źródłowe ustawienia skryptu z polami czytanymi przy ocenie ofert."""
    modul = odsiew_kons[f"odsiew/skrypt_{sekcja}.py"]
    odczyty = _zbierz_sciezki_w_pliku(modul, {"ust.DANE": ()})
    pola = _zbierz_sciezki_w_pliku(modul, {"wartosci": ()}) & {(p,) for p in domyslne}
    if ("odsiew_skrypt", sekcja) in odczyty:
        wynik["O"].update(("odsiew_skrypt", sekcja) + pole for pole in pola)
    if ("odsiew_skrypt_portali",) in odczyty and "portal" in _symbole_uzyte(modul):
        wynik["O"].update(("odsiew_skrypt_portali", p, sekcja) + pole for p in PORTALE_CZUJKI for pole in pola)


def _indeks_sciezek() -> dict[str, set[tuple[str, ...]]]:
    """Buduje zbiór rzeczywiście odczytywanych pełnych ścieżek dla każdego pliku konfiguracji (A, K, C, O, M, W)."""
    drzewa: dict[str, ast.Module] = {}
    symbole: dict[str, set[str]] = {}
    for katalog in ("automat", "czujka", "odsiew", "potok", "vps", "bin"):
        kat = KORZEN / katalog
        if not kat.is_dir():
            continue
        for plik in sorted(kat.rglob("*.py")):
            rel = plik.relative_to(KORZEN).as_posix()
            if _czy_plik_ui(rel):
                continue
            drz = _parsuj(plik)
            drzewa[rel] = drz
            symbole[rel] = _symbole_uzyte(drz)

    wynik: dict[str, set[tuple[str, ...]]] = {k: set() for k in ("A", "K", "C", "O", "M", "W")}

    # --- K: kandydat.toml ---
    korzenie_k = {"kandydat": ()}
    loadery_k = frozenset({"tomllib.load", "wczytaj_kandydata", "load"})
    for rel in CZYTELNICY_KANDYDATA:
        if rel not in drzewa:
            continue
        wynik["K"].update(_zbierz_sciezki_w_pliku(drzewa[rel], korzenie_k, loadery_korzenia=loadery_k))

    # --- A: automat.toml ---
    korzenie_a = _korzenie_kon()
    rozbij_a = frozenset({"kon", "self.kon", "k.kon", "w.kon", "p.kon"})
    sym_kons_a: set[str] = set()
    for rel, drz in drzewa.items():
        if not rel.startswith("automat/") or rel in ("automat/konfiguracja.py", "automat/konfiguracja_mac.py"):
            continue
        if rel in KONSUMENCI_WYSYLKI:
            continue
        sym_kons_a.update(symbole[rel])
        wynik["A"].update(
            _zbierz_sciezki_w_pliku(drz, korzenie_a, rozbij_kropke=rozbij_a, wczytaj_plik_a=True)
        )
    # Właściwości i pomocniki w `automat/konfiguracja.py` (`poziom`, `z_panelu` / `wysylka_z_panelu`),
    # których nazwa jest faktycznie używana przez konsumentów `automat/`.
    konf_a = drzewa["automat/konfiguracja.py"]
    for w in ast.walk(konf_a):
        if isinstance(w, ast.FunctionDef) and w.name in ("poziom", "z_panelu_na_biezaco"):
            uzyty = (
                w.name in sym_kons_a
                or (w.name == "z_panelu_na_biezaco" and ({"z_panelu", "wysylka_z_panelu"} & sym_kons_a))
            )
            if uzyty:
                wynik["A"].update(
                    _zbierz_sciezki_w_pliku(
                        ast.Module(body=[w], type_ignores=[]),
                        {"self.dane": (), "kon.dane": (), "dane": ()},
                        wczytaj_plik_a=True,
                    )
                )
    # `harmonogram.*`: `automat/cykl.py` przekazuje `kon.dane.get("harmonogram")` do `harmonogram.py`.
    if ("harmonogram",) in wynik["A"] and "automat/harmonogram.py" in drzewa:
        wynik["A"].update(
            _zbierz_sciezki_w_pliku(
                drzewa["automat/harmonogram.py"],
                {"sekcja": ("harmonogram",), "ust": ("harmonogram",)},
            )
        )

    # --- W: wysylka-mac.toml ---
    for rel in KONSUMENCI_WYSYLKI:
        if rel not in drzewa:
            continue
        wynik["W"].update(_zbierz_sciezki_w_pliku(drzewa[rel], korzenie_a, rozbij_kropke=rozbij_a))
    # `automat/przegladarka.py` przekazuje `kon.dane["przegladarka"]` do `Chrome.uruchom(ustawienia)` -> `chrome_start.py`.
    if ("przegladarka",) in wynik["W"]:
        for rel in ("automat/chrome.py", "automat/chrome_start.py"):
            if rel in drzewa:
                wynik["W"].update(
                    _zbierz_sciezki_w_pliku(
                        drzewa[rel],
                        {"ustawienia": ("przegladarka",), "u": ("przegladarka",)},
                    )
                )

    # --- C: czujka.toml ---
    konf_c = drzewa["czujka/konfiguracja.py"]
    # 1. `portale.<p>.wlaczony`: sprawdzane w `czujka/konfiguracja.py` (`ust["wlaczony"]`).
    if ("wlaczony",) in _zbierz_sciezki_w_pliku(konf_c, {"ust": ()}):
        for p in PORTALE_CZUJKI:
            wynik["C"].add(("portale", p, "wlaczony"))
    # 2. `portale.<p>.<param>`: czytane z `k.ust` / `ust` w plikach `czujka/zrodla/<p>*.py`.
    odczyty_agregatorow: set[str] = set()
    for p in PORTALE_CZUJKI:
        sc_p: set[tuple[str, ...]] = set()
        for rel, drz in drzewa.items():
            if rel.startswith(f"czujka/zrodla/{p}") and rel.endswith(".py"):
                sc_p.update(_zbierz_sciezki_w_pliku(drz, {"k.ust": ("portale", p), "ust": ("portale", p)}))
        wynik["C"].update(sc_p)
        if p in AGREGATORY_CZUJKI or p == "remoterocketship":
            for sc in sc_p:
                if len(sc) == 3 and sc[:2] == ("portale", p):
                    odczyty_agregatorow.add(sc[2])
    # 3. `portale.linkedin.wspolne.<k>`: stałe klucze `DOMYSLNE["linkedin"]["wspolne"]` w `czujka/konfiguracja.py`,
    # gdy `czujka/zrodla/linkedin.py` rzeczywiście czyta `k.ust["wspolne"]`.
    if ("portale", "linkedin", "wspolne") in wynik["C"]:
        for stmt in konf_c.body:
            if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DOMYSLNE" for t in stmt.targets):
                if isinstance(stmt.value, ast.Dict):
                    for k1, v1 in zip(stmt.value.keys, stmt.value.values):
                        if isinstance(k1, ast.Constant) and k1.value == "linkedin" and isinstance(v1, ast.Dict):
                            for k2, v2 in zip(v1.keys, v1.values):
                                if isinstance(k2, ast.Constant) and k2.value == "wspolne" and isinstance(v2, ast.Dict):
                                    for k3 in v2.keys:
                                        if isinstance(k3, ast.Constant) and isinstance(k3.value, str):
                                            wynik["C"].add(("portale", "linkedin", "wspolne", k3.value))
    # 4. `agregatory.<k>`: klucze z `AGREGATORY_WSPOLNE`, o ile któryś agregator czyta `k.ust[<k>]`.
    zbiory_c, _, _ = _kolekcje_modulu(konf_c)
    for k_agr in zbiory_c.get("AGREGATORY_WSPOLNE", set()):
        if k_agr in odczyty_agregatorow:
            wynik["C"].add(("agregatory", k_agr))
    if "kolejnosc_zrodel" in symbole["czujka/uruchom.py"]:
        wynik["C"].update(_zbierz_sciezki_w_pliku(konf_c, {"agregatory": ("agregatory",)})
                         & {("agregatory", "kolejnosc_zrodel")})
    # 5. `powiadomienie.<k>`: czytane w `czujka/powiadomienie.py` (`ust`) albo `czujka/uruchom.py` (`ust.powiadomienie`).
    wynik["C"].update(_zbierz_sciezki_w_pliku(drzewa["czujka/powiadomienie.py"], {"ust": ("powiadomienie",)}))
    wynik["C"].update(_zbierz_sciezki_w_pliku(drzewa["czujka/uruchom.py"], {"ust.powiadomienie": ("powiadomienie",)}))
    # 6. `filtry.<k>` oraz `portale.<p>.filtry.<k>`: śledzimy odczyty z `filtry` / `f` osobno wg zasięgu każdego portalu.
    filtry_tytuly = {
        sc[1]
        for sc in _zbierz_sciezki_w_pliku(drzewa["czujka/tytuly.py"], {"filtry": ("filtry",), "f": ("filtry",)})
        if len(sc) == 2 and sc[0] == "filtry"
    }
    filtry_agreg = {
        sc[1]
        for sc in _zbierz_sciezki_w_pliku(drzewa["czujka/filtry.py"], {"filtry": ("filtry",), "f": ("filtry",)})
        if len(sc) == 2 and sc[0] == "filtry"
    } | filtry_tytuly
    filtry_wszystkie: set[str] = set()
    for p in PORTALE_CZUJKI:
        pliki_p = [rel for rel in drzewa if rel.startswith(f"czujka/zrodla/{p}") and rel.endswith(".py")]
        wlasne_p: set[str] = set()
        sym_p: set[str] = set()
        for rel in pliki_p:
            sym_p.update(symbole[rel])
            wlasne_p.update(
                sc[1]
                for sc in _zbierz_sciezki_w_pliku(drzewa[rel], {"filtry": ("filtry",), "f": ("filtry",)})
                if len(sc) == 2 and sc[0] == "filtry"
            )
        zestaw_p = set(wlasne_p)
        if p == "n8n_zlecenia":
            # `n8n_zlecenia` nie ma `meta`, więc w `filtruj_agregatory` przechodzi `firmy_blokowane` i `powod_tytulu`.
            zestaw_p |= filtry_tytuly | {"firmy_blokowane"}
        elif p in AGREGATORY_CZUJKI or "powod_odrzucenia" in sym_p:
            zestaw_p |= filtry_agreg
        elif "powod_tytulu" in sym_p:
            zestaw_p |= filtry_tytuly
        zestaw_p &= set(FILTRY_WSPOLNE)
        for fk in zestaw_p:
            wynik["C"].add(("portale", p, "filtry", fk))
            filtry_wszystkie.add(fk)
    for fk in filtry_wszystkie:
        wynik["C"].add(("filtry", fk))

    # --- O: odsiew.toml ---
    odsiew_kons = {rel: drz for rel, drz in drzewa.items() if rel.startswith("odsiew/") and rel != "odsiew/ustawienia.py"}
    odsiew_sym = {s for rel in odsiew_kons for s in symbole[rel]}
    # 1. Stałe modułowe z `odsiew/ustawienia.py` użyte przez inne moduły `odsiew/`.
    for sc, stale in _stale_odsiewu_ze_zrodel(drzewa["odsiew/ustawienia.py"]).items():
        if stale & odsiew_sym:
            wynik["O"].add(sc)
    # Przebieg odsiewu skryptem czyta listę kryteriów do weryfikacji modelem i używa jej w `przebieg_skryptu`.
    if "lista_weryfikacji" in symbole["odsiew/skrypt_przebieg.py"]:
        odczyty = _zbierz_sciezki_w_pliku(odsiew_kons["odsiew/skrypt_przebieg.py"], {"ust.DANE": ()})
        wynik["O"].update(odczyty & {("odsiew_skrypt", "weryfikuj_odrzucenia")})
    for drz in odsiew_kons.values():
        odczyty = _zbierz_sciezki_w_pliku(drz, {"ust.PROGI": ("progi",)})
        wynik["O"].update(sc for sc in odczyty if len(sc) == 2 and sc[1] in DOMYSLNE_PROGI)
        odczyty = _zbierz_sciezki_w_pliku(drz, {"ust.DANE": ()})
        wynik["O"].update(sc for sc in odczyty if len(sc) > 1 and sc[0] == "odsiew")
    if "RX_NARZEDZIA" in odsiew_sym:
        wynik["O"].update(_zbierz_sciezki_w_pliku(drzewa["odsiew/ustawienia.py"], {"DANE": ()})
                          & {("narzedzia_bez_odrzutu",)})
    odczyty_jezyka = _zbierz_sciezki_w_pliku(odsiew_kons["odsiew/skrypt_jezyk.py"], {"ust.DANE": ()})
    wynik["O"].update(sc for sc in odczyty_jezyka if len(sc) > 2 and sc[:2] == ("triaz", "jezyk"))
    if "polityka" in symbole["odsiew/prompty.py"] and "zasady_potoku" in symbole["automat/kroki_kanal.py"]:
        odczyty = _zbierz_sciezki_w_pliku(drzewa["automat/polityka_kanalu.py"], {"dane": ()})
        wynik["O"].update(sc for sc in odczyty if len(sc) > 1 and sc[0] in ("kanal", "wzorce"))
        if "prog_pewnosci" in symbole["automat/kroki_kanal.py"]:
            wynik["O"].update(sc for sc in odczyty if sc == ("progi", "pewnosc_kanalu"))
    odczyty_oceny = _zbierz_sciezki_w_pliku(drzewa["automat/polityka_oceny.py"], {"dane": ()})
    uzywane = set()
    for rel in ("automat/polityka_oceny.py", "odsiew/po_odsiewie.py", "odsiew/przebieg.py"):
        uzywane.update(_zbierz_sciezki_w_pliku(drzewa[rel], {"ocena": ("ocena",)}))
    wynik["O"].update(odczyty_oceny & uzywane)
    # 2. Wywołania `wzorzec('k')`, `szukaj('k', ...)`, `wzorzec_alarm_ai('k')` w konsumentach `odsiew/`.
    for rel, drz in odsiew_kons.items():
        for w in ast.walk(drz):
            if not (isinstance(w, ast.Call) and w.args and isinstance(w.args[0], ast.Constant) and isinstance(w.args[0].value, str)):
                continue
            fn = w.func.id if isinstance(w.func, ast.Name) else (w.func.attr if isinstance(w.func, ast.Attribute) else "")
            if fn in ("wzorzec", "szukaj") or (rel == 'odsiew/tryb_zdania.py' and fn == 'znajdz'):
                wynik["O"].add(("wzorce", w.args[0].value))
            elif fn == "wzorzec_alarm_ai":
                wynik["O"].add(("alarm_ai", w.args[0].value))
    # Moduł trybu wybiera nadpisanie przed odczytem wspólnego wzorca. Sprawdzamy
    # zarówno zarejestrowany klucz, jak i faktyczny odczyt w module, nie sam schemat.
    odczyt_trybu = {
        s[0]
        for modul in ('odsiew/tryb_pracy.py', 'odsiew/tryb_zdania.py')
        for s in _zbierz_sciezki_w_pliku(odsiew_kons[modul], {'nadpisane': ()})
        if len(s) == 1
    }
    odczyt_trybu |= {sc[1] for sc in wynik['O'] if len(sc) == 2 and sc[0] == 'wzorce'} & set(WZORCE_TRYBU)
    if ('wzorce_portali',) in wynik['O'] and 'WZORCE_PORTALI' in symbole['odsiew/tryb_pracy.py']:
        wynik['O'].update(('wzorce_portali', p, n) for p in PORTALE_CZUJKI for n in odczyt_trybu & set(WZORCE_TRYBU))
    _kryteria_przekazywane(drzewa, symbole, odsiew_kons, wynik)
    _sito_trybu(odsiew_kons, symbole, wynik)
    _kraj_skryptu(odsiew_kons, wynik)
    from odsiew import skrypt_jezyk, skrypt_pensja, skrypt_umowa

    _listy_skryptu(odsiew_kons, wynik, "jezyk", skrypt_jezyk.DOMYSLNE)
    _listy_skryptu(odsiew_kons, wynik, "umowa", skrypt_umowa.DOMYSLNE)
    _listy_skryptu(odsiew_kons, wynik, "pensja", skrypt_pensja.DOMYSLNE)
    # 3. `model.<k>` w `odsiew.toml` (np. `model.limit_agentow_3b`): odczyt w `vps/model_ustawienia.py` + `USTAWIENIA[k]` w `odsiew/`.
    sc_mod_o = _zbierz_sciezki_w_pliku(drzewa["vps/model_ustawienia.py"], {"konf_odsiewu": ()})
    sc_ust_o: set[tuple[str, ...]] = set()
    for drz in odsiew_kons.values():
        sc_ust_o.update(_zbierz_sciezki_w_pliku(drz, {"brama_modelu.USTAWIENIA": ("model",), "USTAWIENIA": ("model",)}))
    wynik["O"].update(sc_mod_o & sc_ust_o)

    # --- M: modele.toml ---
    drz_m = drzewa["vps/modele_plik.py"]
    sc_loader_m = _zbierz_sciezki_w_pliku(drz_m, {"surowe": ()})
    # Konsumenci pól sekcji `[model]`: `dostawca`, `wysilek`, `klucz`, `model`.
    konsumenci_m = (
        "automat/brama.py",
        "automat/konfiguracja.py",
        "automat/agent_ai_test.py",
        "vps/model.py",
        "vps/model_ustawienia.py",
        "vps/model_api.py",
    )
    odczyty_pol_m: set[str] = set()
    for rel in konsumenci_m:
        if rel not in drzewa:
            continue
        sc = _zbierz_sciezki_w_pliku(
            drzewa[rel],
            {
                "dane": (),
                "plik": (),
                "modele": (),
                "USTAWIENIA": (),
                "sekcja": (),
                "d": (),
                "kon": (),
                "self.kon": (),
            },
        )
        for s in sc:
            if len(s) == 1:
                odczyty_pol_m.add(s[0])
            elif len(s) == 2 and s[0] == "modele":
                odczyty_pol_m.add(s[1])
    for sc in sc_loader_m:
        if len(sc) == 2 and sc[0] == "model":
            if sc[1] == "model" or sc[1] in odczyty_pol_m:
                wynik["M"].add(sc)
    # `[model_pol]`: odczyt w `modele_plik.model_pol` (parametr `sekcja_pol`) i użycie w kliencie modelu odczytu pól.
    sc_pol = _zbierz_sciezki_w_pliku(drz_m, {"sekcja_pol": ("model_pol",)})
    sc_pol &= _zbierz_sciezki_w_pliku(drzewa["odsiew/model_pol/klient.py"], {"model_pol": ("model_pol",)})
    wynik["M"].update(sc_pol)
    # Konsumenci etapów `[nadpisania]`: etap musi być w `ETAPY` (`vps/modele_plik.py`) ORAZ wywoływany przez kod rozwiązania.
    etapy_loadera = {sc[1] for sc in sc_loader_m if len(sc) == 2 and sc[0] == "nadpisania"}
    etapy_konsumentow: set[str] = set()
    for rel, drz in drzewa.items():
        if rel == "vps/modele_plik.py":
            continue
        _, _, stale_str = _kolekcje_modulu(drz)
        # `plik["etapy"]["odsiew_prosty"]` lub `kon["modele"]["nowy_system" if ... else "wysylka"]`
        sc_et = _zbierz_sciezki_w_pliku(drz, {"plik": (), "dane": (), "kon": (), "self.kon": (), "k.kon": ()})
        for s in sc_et:
            if len(s) == 2 and s[0] in ("etapy", "modele"):
                etapy_konsumentow.add(s[1])
        # `modele_z_pliku(katalog, ("ocena", "cv", ...))` oraz `brama_etapu(kon, "baza_pytania")` / `brama_etapu(kon, ETAP)`
        for w in ast.walk(drz):
            if not isinstance(w, ast.Call):
                continue
            fn = w.func.id if isinstance(w.func, ast.Name) else (w.func.attr if isinstance(w.func, ast.Attribute) else "")
            if fn == "modele_z_pliku" and len(w.args) >= 2 and isinstance(w.args[1], (ast.Tuple, ast.List)):
                for elem in w.args[1].elts:
                    if isinstance(elem, ast.Constant) and isinstance(elem.value, str):
                        etapy_konsumentow.add(elem.value)
            elif fn == "brama_etapu" and len(w.args) >= 2:
                arg = w.args[1]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    etapy_konsumentow.add(arg.value)
                elif isinstance(arg, ast.Name) and arg.id in stale_str:
                    etapy_konsumentow.add(stale_str[arg.id])
            elif isinstance(w.func, ast.BoolOp) and isinstance(w.func.op, ast.Or):
                # `(brama_etapu or bra.brama_etapu)(kon, ETAP)`
                if any(
                    (isinstance(v, ast.Name) and v.id == "brama_etapu")
                    or (isinstance(v, ast.Attribute) and v.attr == "brama_etapu")
                    for v in w.func.values
                ) and len(w.args) >= 2:
                    arg = w.args[1]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        etapy_konsumentow.add(arg.value)
                    elif isinstance(arg, ast.Name) and arg.id in stale_str:
                        etapy_konsumentow.add(stale_str[arg.id])
        # Moduły delegujące etap przez stałą `ETAP = "baza_wyciag"` do wspólnego wywołania `brama_etapu`.
        if "ETAP" in stale_str and ({"brama_etapu", "brama_modelu", "wyciagnij"} & symbole[rel] or rel.startswith("automat/baza_")):
            etapy_konsumentow.add(stale_str["ETAP"])
    for etap in etapy_loadera & etapy_konsumentow:
        wynik["M"].add(("nadpisania", etap))

    return wynik


def _czy_klucz_czytany(k: Klucz, indeks: dict[str, set[tuple[str, ...]]]) -> bool:
    return k.sciezka in indeks.get(k.plik, set())


def nieczytane_klucze(klucze=None, wyjatki: dict[str, str] | None = None) -> list[str]:
    """Zwraca posortowaną listę kluczy ze schematu, których kod rozwiązania nie odczytuje (z pominięciem `wyjatki`)."""
    klucze = uk.KLUCZE if klucze is None else klucze
    wyjatki = WYJATKI if wyjatki is None else wyjatki
    indeks = _indeks_sciezek()
    return sorted(
        f"{uk.PLIKI_NAZWY.get(k.plik, k.plik)}: {k.nazwa}"
        for k in klucze
        if k.nazwa not in wyjatki and not _czy_klucz_czytany(k, indeks)
    )


def dopiski_recznych_krokow(klucze=None, wyjatki: dict[str, str] | None = None) -> list[str]:
    """Klucze panelu, których opis lub etykieta każe ręcznie dopasować pliki systemu lub zrestartować serwer."""
    klucze = uk.KLUCZE if klucze is None else klucze
    wyjatki = WYJATKI if wyjatki is None else wyjatki
    znalezione = []
    for k in klucze:
        if k.nazwa in wyjatki:
            continue
        tekst = f"{k.etykieta} {k.opis}"
        if WZORZEC_RECZNEGO_KROKU.search(tekst):
            znalezione.append(f"{k.nazwa}: {k.opis or k.etykieta}")
    return sorted(znalezione)


class TestArchitekturyUstawien(unittest.TestCase):
    def test_kazdy_klucz_schematu_jest_czytany_przez_kod(self):
        self.assertEqual(nieczytane_klucze(), [])

    def test_wyjatki_istnieja_w_schemacie_i_maja_powod(self):
        znane = uk.po_nazwie()
        for nazwa, powod in WYJATKI.items():
            self.assertIn(nazwa, znane, f"Nieaktualny wyjątek spoza schematu: {nazwa}")
            self.assertTrue(powod.strip(), f"Wyjątek {nazwa} wymaga jednego zdania powodu")

    def test_sztucznie_dodany_klucz_oblewa_sprawdzenie(self):
        f = fabryka("ocena")
        sztuczne = (
            f("sztuczny_nieczytany_klucz", "A", "tekst", "Test", "Sztuczny A"),
            f("stale_odpowiedzi.sztuczna_odpowiedz", "K", "tekst", "Test", "Sztuczny K"),
            f("filtry.sztuczny_filtr", "C", "lista", "Test", "Sztuczny C filtr"),
            f("portale.pracuj.sztuczny_parametr", "C", "liczba", "Test", "Sztuczny C portal"),
            f("odsiew_skrypt.umowa.sztuczny_zwrot", "O", "lista", "Test", "Sztuczna forma umowy"),
            f("progi.sztuczny_prog", "O", "liczba", "Test", "Sztuczny O"),
            f("nadpisania.sztuczny_etap", "M", "tekst", "Test", "Sztuczny M"),
            f("przegladarka.sztuczna_opcja", "W", "tak_nie", "Test", "Sztuczny W"),
        )
        wynik = nieczytane_klucze((*uk.KLUCZE, *sztuczne))
        oczekiwane = sorted(f"{uk.PLIKI_NAZWY[k.plik]}: {k.nazwa}" for k in sztuczne)
        self.assertEqual(wynik, oczekiwane)

    def test_nieczytany_klucz_o_zbieznej_nazwie_liscia_tez_oblewa_sprawdzenie(self):
        """Klucze z istniejącym liściem pod złą sekcją albo z innego słownika nie mogą przejść testu."""
        f = fabryka("ocena")
        zbiezne = (
            f("stale_odpowiedzi.telefon", "K", "tekst", "Test", "Telefon w złej sekcji K"),
            f("stale_odpowiedzi.imie", "K", "tekst", "Test", "Imię w złej sekcji K"),
            f("preferencje.angielski", "K", "wybor", "Test", "Angielski w złej sekcji K"),
            f("stopka.telefon", "K", "tekst", "Test", "Telefon w stopce K"),
            f("stanowiska", "K", "lista", "Test", "Stanowiska bez sekcji preferencje"),
            f("wysylka.poziom", "A", "liczba", "Test", "Poziom w złej sekcji A"),
            f("potok.okno_dni", "A", "liczba", "Test", "okno_dni w złej sekcji A"),
            f("harmonogram.poziom", "A", "liczba", "Test", "Poziom w harmonogramie A"),
            f("rundy_poprawek", "A", "liczba", "Test", "rundy_poprawek bez sekcji potok"),
            f("przegladarka.port", "W", "liczba", "Test", "Port z poczty w sekcji przegladarka W"),
            f("poczta.program", "W", "tekst", "Test", "Program z chrome w sekcji poczta W"),
            f("limity.rodzaj", "W", "tekst", "Test", "Rodzaj w złej sekcji W"),
            f("filtry.location", "C", "tekst", "Test", "location z meta w filtrach C"),
            f("portale.linkedin.filtry.location", "C", "tekst", "Test", "location z meta w filtrach LinkedIn"),
            f("portale.linkedin.filtry.min_roczne", "C", "liczba", "Test", "Filtr agregatora w LinkedIn"),
            f("portale.himalayas.limit", "C", "liczba", "Test", "Stały parametr HTTP limit jako opcja portalu"),
            f("portale.linkedin.frazy", "C", "lista", "Test", "Klucz ze stanu jako opcja portalu LinkedIn"),
            f("wzorce.prog_tresc", "O", "liczba", "Test", "Klucz alarm_ai w sekcji wzorce O"),
            f("alarm_ai.zdalna_nie", "O", "lista", "Test", "Klucz wzorce w sekcji alarm_ai O"),
            f("progi.tytul", "O", "lista", "Test", "Klucz alarm_ai w sekcji progi O"),
            f("nadpisania.dostawca", "M", "tekst", "Test", "Klucz model w sekcji nadpisania M"),
            f("model.ocena", "M", "tekst", "Test", "Etap nadpisania w sekcji model M"),
        )
        wynik = nieczytane_klucze((*uk.KLUCZE, *zbiezne))
        oczekiwane = sorted(f"{uk.PLIKI_NAZWY[k.plik]}: {k.nazwa}" for k in zbiezne)
        self.assertEqual(wynik, oczekiwane)

    def test_w_panelu_nie_ma_dopiskow_o_recznym_dopasowaniu_lub_restarcie(self):
        self.assertEqual(dopiski_recznych_krokow(), [])
        self.assertEqual(dopiski_recznych_krokow(wyjatki={}), [])

    def test_wykrywanie_dopiskow_oblewa_na_sztucznym_opisie(self):
        f = fabryka("harmonogram")
        sztuczny = f("proba.klucz", "A", "tekst", "Test", "Próba", "Plik systemu trzeba dopasować po restarcie.")
        self.assertEqual(len(dopiski_recznych_krokow((sztuczny,), wyjatki={})), 1)


class TestStaleOdpowiedziPensja(unittest.TestCase):
    def _kontekst(self, kat: Path, kandydat: dict, pola: list[dict]):
        pytania = []

        class Pyt:
            def dodaj(self, krok, tresc, zrodlo, rodzaj="info", opcje=None):
                pytania.append({"krok": krok, "tresc": tresc, "rodzaj": rodzaj, "opcje": list(opcje or ())})

        zwiad = {
            "system": "ashby",
            "zrodlo": "API",
            "adres": "https://jobs.ashbyhq.com/firma/1/application",
            "pola": pola,
            "pelny": True,
            "pole_listu": False,
            "pole_pliku_cv": True,
            "werdykt_kanalu": "TYLKO CV",
        }
        k = SimpleNamespace(
            kat=kat,
            dane={"zwiad": zwiad, "kanal_url": zwiad["adres"], "kandydat": kandydat},
            pytania=Pyt(),
            kon=SimpleNamespace(systemy={}),
            narzedzia=SimpleNamespace(repo=KORZEN),
        )
        return k, pytania

    def test_wlasna_odpowiedz_pensja_wypelnia_pole_i_nie_blokuje(self):
        kand = {"imie": "Anna", "nazwisko": "Nowak", "stale_odpowiedzi": {"pensja": "20 000 PLN netto"}}
        etykiety = (
            "Expected salary",
            "What are your salary expectations?",
            "Expected annual gross salary (PLN)",
            "Desired compensation",
            "Expected compensation package",
            "Expected pay",
            "Desired hourly rate",
            "Expected day rate",
            "Preferred hourly rate (B2B)",
            "Hourly rate",
            "Daily rate",
            "Hourly rate (PLN net)*",
            "What are your current salary expectations?",
            "Oczekiwania finansowe",
            "Oczekiwania płacowe",
            "Oczekiwane wynagrodzenie",
            "Oczekiwana stawka godzinowa",
            "Oczekiwania dotyczące wynagrodzenia",
            "Stawka oczekiwana",
            "Preferowana stawka B2B",
            "Aktualne oczekiwania finansowe",
            "What is your expected salary?",
            "Please state your salary expectations",
            "Salary expectations (EUR/month, gross)",
            "What are your salary expectations? (PLN net / B2B)",
            "Minimum expected salary",
            "Expected salary for this role (annual, USD)",
            "Jakie są Twoje oczekiwania finansowe?",
            "Proszę o podanie oczekiwań finansowych (PLN netto)",
            "Oczekiwania finansowe (netto B2B / brutto UoP)",
            "Expected salary * (PLN)",
            "Expected salary* (PLN, gross)",
            "Salary expectations? (PLN)",
        )
        for etykieta in etykiety:
            pole = {"etykieta": etykieta, "typ": "tekst", "wymagane": True, "opcje": []}
            self.assertEqual(kf.odpowiedz_stala(pole, kand), "20 000 PLN netto", etykieta)
            with tempfile.TemporaryDirectory() as d:
                k, pytania = self._kontekst(Path(d), kand, [dict(pole)])
                kf.krok_formularz(k)
                self.assertEqual(k.dane["formularz"]["pola"][0]["odpowiedz_stala"], "20 000 PLN netto", etykieta)
                self.assertEqual([p for p in pytania if p["rodzaj"] == "blokuje"], [], etykieta)

    def test_nie_dopasowuje_przypadkowych_etykiet_z_rate_ani_obecnych_zarobkow(self):
        kand = {
            "imie": "Anna",
            "nazwisko": "Nowak",
            "telefon": "+48 500 600 700",
            "stale_odpowiedzi": {"pensja": "20 000 PLN netto", "sponsoring_wizy": "nie"},
        }
        etykiety_blokujace = (
            "How would you rate your English?",
            "Describe how you collaborate with corporate teams",
            "Are you willing to relocate at a moderate pace?",
            "Accurate description of your experience",
            "What is your current salary?",
            "Current compensation",
            "Current hourly rate",
            "What hourly rate do you currently earn?",
            "What hourly rate did you earn in your last role?",
            "What is your desired hourly rate vs what you currently earn?",
            "What is the daily rate of commits in your team?",
            "Expected hourly rate of throughput",
            "Expected rate of growth",
            "Target conversion rate",
            "Current and expected salary",
            "Current/expected compensation",
            "Previous salary",
            "Salary history",
            "Obecne wynagrodzenie",
            "Obecne i oczekiwane wynagrodzenie",
            "Dotychczasowe zarobki",
            "Ile obecnie zarabiasz i jakie masz oczekiwania finansowe?",
            "What is your per-article rate?",
            "Stawka VAT",
            "Oczekiwana stawka VAT",
            "Are you available by phone for an interview?",
            "Will you need relocation or visa sponsorship?",
        )
        for etykieta in etykiety_blokujace:
            pole = {"etykieta": etykieta, "typ": "tekst", "wymagane": True, "opcje": []}
            self.assertEqual(kf.odpowiedz_stala(pole, kand), "", etykieta)
            with tempfile.TemporaryDirectory() as d:
                k, pytania = self._kontekst(Path(d), kand, [dict(pole)])
                kf.krok_formularz(k)
                self.assertEqual(k.dane["formularz"]["pola"][0]["odpowiedz_stala"], "", etykieta)
                self.assertEqual(len([p for p in pytania if p["rodzaj"] == "blokuje"]), 1, etykieta)

        # Pola niebędące deklaracją (np. o paczce/dostawie lub dacie wypłaty) nie dostają kwoty pensji.
        for etykieta in (
            "Expected package delivery time",
            "Preferred package manager",
            "Desired package version",
            "Expected pay date",
            "Preferred pay frequency",
        ):
            pole = {"etykieta": etykieta, "typ": "tekst", "wymagane": True, "opcje": []}
            self.assertEqual(kf.odpowiedz_stala(pole, kand), "", etykieta)
            with tempfile.TemporaryDirectory() as d:
                k, _ = self._kontekst(Path(d), kand, [dict(pole)])
                kf.krok_formularz(k)
                self.assertEqual(k.dane["formularz"]["pola"][0]["odpowiedz_stala"], "", etykieta)

    def test_pola_laczone_i_niepytajace_wylacznie_o_kwote_oczekiwan_zawsze_blokuja(self):
        kand = {
            "imie": "Anna", "nazwisko": "Nowak", "email": "anna@example.test",
            "stale_odpowiedzi": {"pensja": "20 000 PLN netto"},
        }
        etykiety_blokujace = (
            # Pola łączone: oczekiwania finansowe + okres wypowiedzenia / data startu / dostępność / relokacja / drugie pytanie
            "Expected salary and notice period",
            "Salary expectations and notice period",
            "Expected start date and salary expectations",
            "Minimum expected salary and earliest start date",
            "Please describe your compensation requirements and your availability",
            "Oczekiwania finansowe i okres wypowiedzenia",
            "Oczekiwania finansowe oraz dostępność",
            "Expected salary (and notice period)",
            "What are your salary expectations? When can you start?",
            "Expected salary and willingness to relocate",
            "Expected salary, hours per week",
            "Expected remuneration and email",
            "Financial requirements and email",
            # Druga połowa o obecnych zarobkach lub drugi zarobkowy rzeczownik
            "Salary expectations (and current base)",
            "Expected salary. What do you make at the moment?",
            "Salary expectations and how much you make today",
            "Expected salary and your salary at your present employer",
            "Oczekiwania finansowe i wynagrodzenie w obecnej pracy",
            "Salary expectations vs current package",
            "Expected salary (base + bonus)",
            # Pytania o formę, walutę, podwyżkę, akceptację stawki albo niezwiązane z oczekiwaną kwotą
            "Preferred compensation type (B2B / UoP)",
            "Preferred compensation: B2B or UoP?",
            "Preferred compensation: B2B / UoP?",
            "Preferred compensation: B2B / UoP.",
            "Expected salary (B2B / UoP)",
            "Expected salary (PLN, B2B / UoP)",
            "Expected salary (B2B / umowa o pracę)",
            "Expected salary (PLN)? B2B",
            "Oczekiwane wynagrodzenie: B2B lub UoP?",
            "Expected salary currency",
            "What is your expected salary increase compared to your current role?",
            "Czy akceptujesz proponowane wynagrodzenie 8000 zł brutto?",
            "Proponowane wynagrodzenie",
            "Have you managed budgets with financial requirements?",
            "Are your salary expectations negotiable?",
            "Oczekiwana forma wynagrodzenia",
            "Waluta oczekiwanego wynagrodzenia",
            "Stawka oczekiwana VAT",
        )
        for etykieta in etykiety_blokujace:
            pole = {"etykieta": etykieta, "typ": "tekst", "wymagane": True, "opcje": []}
            self.assertEqual(kf.kategoria(pole), "deklaracja", etykieta)
            self.assertEqual(kf.odpowiedz_stala(pole, kand), "", etykieta)
            with tempfile.TemporaryDirectory() as d:
                k, pytania = self._kontekst(Path(d), kand, [dict(pole)])
                kf.krok_formularz(k)
                self.assertEqual(k.dane["formularz"]["pola"][0]["odpowiedz_stala"], "", etykieta)
                self.assertEqual(len([p for p in pytania if p["rodzaj"] == "blokuje"]), 1, etykieta)

    def test_pole_wyboru_z_przedzialami_plac_zawsze_pyta(self):
        kand = {"imie": "Anna", "nazwisko": "Nowak", "stale_odpowiedzi": {"pensja": "20 000 PLN netto"}}
        przypadki = (
            {"etykieta": "Expected salary", "typ": "wybor", "wymagane": True, "opcje": ["15 000–20 000 PLN", "20 000–25 000 PLN"]},
            {"etykieta": "Oczekiwania finansowe", "typ": "wybor", "wymagane": True, "opcje": ["< 15k", "15k-20k", "> 20k"]},
            {"etykieta": "Expected salary", "typ": "tak/nie", "wymagane": True, "opcje": []},
            {"etykieta": "Salary expectations", "typ": "tekst", "wymagane": True, "opcje": ["10k-15k", "15k-20k"]},
        )
        for pole in przypadki:
            self.assertEqual(kf.odpowiedz_stala(pole, kand), "", pole)
            with tempfile.TemporaryDirectory() as d:
                k, pytania = self._kontekst(Path(d), kand, [dict(pole)])
                kf.krok_formularz(k)
                self.assertEqual(k.dane["formularz"]["pola"][0]["odpowiedz_stala"], "", pole)
                blok = [p for p in pytania if p["rodzaj"] == "blokuje"]
                self.assertEqual(len(blok), 1, pole)
                self.assertTrue(blok[0]["opcje"], pole)

    def test_nie_podawaj_albo_puste_nadal_pyta_przy_wymaganym_polu(self):
        pole = {"etykieta": "Oczekiwania finansowe", "typ": "tekst", "wymagane": True, "opcje": []}
        for wart in ("nie podawaj", "Nie podawaj", ""):
            kand = {"imie": "Anna", "nazwisko": "Nowak", "stale_odpowiedzi": {"pensja": wart}}
            self.assertEqual(kf.odpowiedz_stala(pole, kand), "", wart)
            with tempfile.TemporaryDirectory() as d:
                k, pytania = self._kontekst(Path(d), kand, [dict(pole)])
                kf.krok_formularz(k)
                self.assertEqual(k.dane["formularz"]["pola"][0]["odpowiedz_stala"], "", wart)
                self.assertEqual(len([p for p in pytania if p["rodzaj"] == "blokuje"]), 1, wart)
        opis = uk.po_nazwie()["stale_odpowiedzi.pensja"].opis
        self.assertIn("Puste albo „nie podawaj”", opis)


class TestUstawieniaPaneluBezRestartu(tsu.Podstawa):
    """Zapis ustawień z `automat.toml` przez POST `/ustawienia/...` działa od razu w działającym panelu, bez restartu."""

    def test_prog_wieku_zmienia_etykiete_dubla_bez_restartu(self):
        oferta = dict(tab=625, id=98, firma="Alfa", tytul="Rola", url="https://x.test/98")
        s = st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom)
        try:
            s.przejdz(625, 98, st.NOWA, "automat", "", oferta)
            for do in (st.WYBRANA, st.CV_W_TOKU, st.CV_GOTOWE):
                s.przejdz(624, 42, do, "automat", "", {**oferta, "tab": 624, "id": 42})
            s.db.execute("UPDATE decyzje SET czas=datetime('now', '-20 days') WHERE tab=624 AND do_stanu=?", (st.CV_GOTOWE,))
            s.db.commit()
        finally:
            s.zamknij()

        def strona_dubla():
            kod, html, _ = self.get("oferta/625/98")
            self.assertEqual(kod, 200)
            self.assertIn('name="akcja" value="aktualizuj"', html)
            return html

        self.assertNotIn("ponad 30 dni temu", strona_dubla())
        pola = self.formularz("ocena")
        pola["dni_aktualizacji_cv"] = ["14"]
        kod, tresc, _ = self.post("ustawienia/ocena", pola)
        self.assertEqual(kod, 303, tresc[:300])
        self.assertIn("ponad 14 dni temu", strona_dubla())

    def test_powody_odrzutu_i_progi_kolejki_dzialaja_bez_restartu(self):
        pola = self.formularz("ocena")
        pola["powody_odrzutu"] = ["za daleko od profilu\nnie ta branża"]
        pola["progi_kolejki"] = ["90", "70"]
        pola["dni_aktualizacji_cv"] = ["14"]
        pola["limit_ponowien_triazu"] = ["5"]
        kod, tresc, _ = self.post("ustawienia/ocena", pola)
        self.assertEqual(kod, 303, tresc[:300])

        self.assertEqual(self.kon.dane["powody_odrzutu"], ["za daleko od profilu", "nie ta branża"])
        self.assertEqual(ocena_wyglad.progi_oceny(self.kon), (90.0, 70.0))
        self.assertEqual(self.kon.dane["dni_aktualizacji_cv"], 14)
        self.assertEqual(self.kon.dane["limit_ponowien_triazu"], 5)

        # Działający serwer bez restartu pokazuje nowy powód na ekranie oferty i przyjmuje go w kliknięciu „odrzuć”.
        s = st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom)
        s.przejdz(625, 99, st.NOWA, "automat", "", {"tab": 625, "id": 99, "firma": "Alfa", "tytul": "Rola", "url": "https://x.test/99"})
        s.zamknij()
        kod_str, html_str, _ = self.get("oferta/625/99")
        self.assertEqual(kod_str, 200)
        self.assertIn("za daleko od profilu", html_str)

        zapisane = []

        class MagazynZapis:
            def ustaw_status(self, *a):
                zapisane.append(a)

        s = st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom)
        try:
            kod_klik, tresc_klik = serwer_strony.obsluz_klik(
                self.kon,
                MagazynZapis(),
                s,
                {
                    "znacznik": strona.znacznik(pu.TOKEN),
                    "akcja": "odrzuc",
                    "tab": "625",
                    "wiersz": "99",
                    "powod": "za daleko od profilu",
                },
            )
        finally:
            s.zamknij()
        self.assertEqual(kod_klik, 303, tresc_klik)
        self.assertEqual(len(zapisane), 1)
        self.assertIn("za daleko od profilu", zapisane[0][2])

        # Usunięcie opcjonalnej listy wraca do listy standardowej bez restartu.
        pola2 = self.formularz("ocena")
        pola2["powody_odrzutu"] = [""]
        kod2, tresc2, _ = self.post("ustawienia/ocena", pola2)
        self.assertEqual(kod2, 303, tresc2[:300])
        self.assertNotIn("powody_odrzutu", self.kon.dane)

    def test_milczenie_min_dziala_bez_restartu(self):
        pola = self.formularz("konta")
        pola["wysylka.milczenie_min"] = ["45"]
        kod, tresc, _ = self.post("ustawienia/konta", pola)
        self.assertEqual(kod, 303, tresc[:300])
        self.assertEqual(self.kon["wysylka"]["milczenie_min"], 45)


if __name__ == "__main__":
    unittest.main()
