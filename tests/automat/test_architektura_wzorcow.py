"""Test architektury: w `czujka/` i `odsiew/` nie wolno trzymać na sztywno list słów ani `re.compile` z dosłownymi słowami.

Zasada właściciela (1.12.2026): żadne słowo, filtr ani próg decydujący o losie oferty nie może być wpisany na sztywno
w kodzie — wszystko przychodzi z ustawień (panel + TOML). W kodzie zostają wyłącznie wzorce techniczne rozpoznawania
strony (ściana bota, szum cookies/logowania, rekomendacje, numer z URL, formaty dat i liczb) z jawnym powodem poniżej.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[2]
KATALOGI = ("czujka", "odsiew")

# (względna ścieżka pliku, nazwa stałej albo funkcji) -> powód techniczny
DOZWOLONE_REGEXY: dict[tuple[str, str], str] = {
    (
        "odsiew/wzorce.py",
        "RX_SCIANA_BOTA",
    ): "Techniczne wykrywanie ściany bota / Cloudflare podczas pobierania HTML strony.",
    (
        "odsiew/wzorce.py",
        "RX_REKOMENDACJE",
    ): "Techniczne odcinanie doklejanych przez scraper sekcji rekomendowanych ogłoszeń na końcu strony.",
    (
        "odsiew/wzorce.py",
        "RX_SZUM",
    ): "Techniczne wycinanie belek cookies, logowania, newsletterów i stopek stron.",
    (
        "odsiew/opisy_linkedin.py",
        "NUMER_Z_ADRESU",
    ): "Techniczne wydobywanie numeru oferty z adresu URL LinkedIn.",
    (
        "czujka/stawka.py",
        "WZORCE",
    ): "Techniczne rozpoznawanie formatu kwot, walut i okresów wynagrodzenia w tekście.",
    (
        "czujka/stawka.py",
        "O_PLACY",
    ): "Techniczny kontekst liczbowy przy ekstrakcji kwoty wynagrodzenia (odróżnienie stawki od innych liczb).",
    (
        "czujka/stawka.py",
        "CYTAT_BEZ_WALUTY",
    ): "Techniczna weryfikacja, że wycięty cytat zawiera walutę albo oznaczenie tys./k.",
    (
        "odsiew/skrypt_widelki.py",
        "KWOTA",
    ): "Techniczne rozpoznawanie formatu kwoty z symbolem albo kodem waluty (PLN, zł, EUR, €, USD, $, GBP, £).",
}

DOZWOLONE_LISTY: dict[tuple[str, str], str] = {
    ("odsiew/opisy_stron.py", "UKRYTE"): "Znaczniki HTML bez widocznego tekstu ogłoszenia.",
    ("odsiew/filtry_zrodla.py", "KLUCZE_WZORCOW"): "Nazwy kluczy schematu, nie słowa dopasowywane do ofert.",
    ("odsiew/skrypt_ustawienia.py", "POLA"): "Nazwy atrybutów modułu ustawień przywracanych po teście, nie słowa dopasowywane do ofert.",
    (
        "odsiew/skrypt_widelki.py",
        "OKRESY",
    ): "Techniczne zapisy okresu stawki (godzina, dzień, miesiąc, rok) do przeliczenia widełek na miesiąc.",
    ("odsiew/model_dowod.py", "POLA_DANYCH"): "Techniczna lista nazw pól rekordu sprawdzanych przez zasadę dowodu (dane() prototypu).",
    ("odsiew/oferta_format.py", "POLA"): "Techniczna lista nazw 21 pól rekordu oferty w jednym formacie (kolejność z prototypu).",
    (
        "czujka/http.py",
        "SCHEMATY_POSREDNIKA",
    ): "Techniczne schematy URL obsługiwanych pośredników sieciowych (HTTP/SOCKS).",
    (
        "czujka/oferta.py",
        "POLA",
    ): "Techniczna lista kluczy słownika oferty odpowiadających kolumnom magazynu.",
    (
        "czujka/posrednik.py",
        "ZMIENNE_OBOK",
    ): "Techniczne nazwy zmiennych środowiskowych wskazujących plik konfiguracji.",
    (
        "czujka/zrodla/workingnomads.py",
        "POLA_ZRODLA",
    ): "Techniczna lista pól _source w zapytaniu API Elasticsearch Working Nomads.",
}

_RX_UCIECZKI = re.compile(r"\\[a-zA-Z]|\(\?[imsxauL-]+\)")
_RX_SLOWO = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{2,}")


def _ma_doslowne_slowa(tekst: str) -> bool:
    """Czy wzorzec (po usunięciu sekwencji sterujących regexa typu \\s, \\d, \\w, (?i)) zawiera dosłowne słowa."""
    bez_ucieczek = _RX_UCIECZKI.sub(" ", tekst)
    return bool(_RX_SLOWO.search(bez_ucieczek))


def _napisy_w_wezle(wezel: ast.AST, stale_tekstowe: dict[str, str]) -> list[str]:
    """Zbiera dosłowne napisy budujące wyrażenie wzorca (pomija klucze indeksowania typu `w['wzorzec']`)."""
    if isinstance(wezel, ast.Constant) and isinstance(wezel.value, str):
        return [wezel.value]
    if isinstance(wezel, ast.Name) and wezel.id in stale_tekstowe:
        return [stale_tekstowe[wezel.id]]
    if isinstance(wezel, ast.JoinedStr):
        wynik: list[str] = []
        for czesc in wezel.values:
            if isinstance(czesc, ast.Constant) and isinstance(czesc.value, str):
                wynik.append(czesc.value)
            elif isinstance(czesc, ast.FormattedValue):
                wynik.extend(_napisy_w_wezle(czesc.value, stale_tekstowe))
        return wynik
    if isinstance(wezel, ast.BinOp):
        return _napisy_w_wezle(wezel.left, stale_tekstowe) + _napisy_w_wezle(wezel.right, stale_tekstowe)
    if isinstance(wezel, (ast.Tuple, ast.List)):
        wynik = []
        for el in wezel.elts:
            wynik.extend(_napisy_w_wezle(el, stale_tekstowe))
        return wynik
    if isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Attribute) and wezel.func.attr == "format":
        return _napisy_w_wezle(wezel.func.value, stale_tekstowe) + [
            s for a in wezel.args for s in _napisy_w_wezle(a, stale_tekstowe)
        ]
    return []


def _aliasy_re(drzewo: ast.Module) -> tuple[set[str], set[str]]:
    """Zbiera nazwy pod jakimi zaimportowano moduł `re` oraz funkcję `re.compile`."""
    moduly_re = {"re"}
    funkcje_compile = {"compile"}
    for n in ast.walk(drzewo):
        if isinstance(n, ast.Import):
            for alias in n.names:
                if alias.name == "re":
                    moduly_re.add(alias.asname or alias.name)
        elif isinstance(n, ast.ImportFrom) and n.module == "re":
            for alias in n.names:
                if alias.name == "compile":
                    funkcje_compile.add(alias.asname or alias.name)
    return moduly_re, funkcje_compile


def _czy_re_compile(wezel: ast.AST, moduly_re: set[str], funkcje_compile: set[str]) -> bool:
    if not isinstance(wezel, ast.Call):
        return False
    f = wezel.func
    return (isinstance(f, ast.Attribute) and f.attr == "compile" and isinstance(f.value, ast.Name) and f.value.id in moduly_re) or (
        isinstance(f, ast.Name) and f.id in funkcje_compile
    )


def _czy_lista_slow(wezel: ast.AST) -> bool:
    """Czy wyrażenie AST jest dosłowną kolekcją napisów (list/tuple/set/frozenset albo '...'.split()) ze słowami."""
    if isinstance(wezel, ast.Call):
        f = wezel.func
        if isinstance(f, ast.Name) and f.id in ("set", "frozenset", "list", "tuple") and len(wezel.args) == 1:
            return _czy_lista_slow(wezel.args[0])
        if (
            isinstance(f, ast.Attribute)
            and f.attr == "split"
            and isinstance(f.value, ast.Constant)
            and isinstance(f.value.value, str)
        ):
            return _ma_doslowne_slowa(f.value.value)
        return False
    if not isinstance(wezel, (ast.List, ast.Tuple, ast.Set)) or not wezel.elts:
        return False
    napisy: list[str] = []
    for el in wezel.elts:
        if isinstance(el, ast.Constant) and isinstance(el.value, str):
            napisy.append(el.value)
        elif isinstance(el, (ast.List, ast.Tuple)) and el.elts and all(
            isinstance(x, ast.Constant) and isinstance(x.value, str) for x in el.elts
        ):
            napisy.extend(x.value for x in el.elts)
        else:
            return False
    return any(_ma_doslowne_slowa(s) for s in napisy)


def _cel_nazwy(wezel: ast.AST) -> str:
    if isinstance(wezel, ast.Assign):
        nazwy = [t.id for t in wezel.targets if isinstance(t, ast.Name)]
        return nazwy[0] if nazwy else "<anon>"
    if isinstance(wezel, ast.AnnAssign) and isinstance(wezel.target, ast.Name):
        return wezel.target.id
    return "<anon>"


def skanuj_zrodlo(sciezka: str, zrodlo: str) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """Zwraca (znalezione_regexy_ze_slowami, znalezione_stale_listy_slow) jako pary (plik, nazwa)."""
    drzewo = ast.parse(zrodlo, sciezka)
    moduly_re, funkcje_compile = _aliasy_re(drzewo)
    stale_tekstowe: dict[str, str] = {}
    for stmt in drzewo.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and stmt.value is not None:
            if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                nazwa = _cel_nazwy(stmt)
                if nazwa != "<anon>":
                    stale_tekstowe[nazwa] = stmt.value.value

    regexy: set[tuple[str, str]] = set()
    listy: set[tuple[str, str]] = set()

    # 1. Stałe na poziomie modułu (przypisania)
    for stmt in drzewo.body:
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign)) or stmt.value is None:
            continue
        nazwa = _cel_nazwy(stmt)
        val = stmt.value
        if _czy_lista_slow(val):
            listy.add((sciezka, nazwa))
        for n in ast.walk(val):
            if _czy_re_compile(n, moduly_re, funkcje_compile) and n.args:
                napisy = _napisy_w_wezle(n.args[0], stale_tekstowe)
                if isinstance(val, ast.ListComp):
                    for gen in val.generators:
                        napisy.extend(_napisy_w_wezle(gen.iter, stale_tekstowe))
                if any(_ma_doslowne_slowa(s) for s in napisy):
                    regexy.add((sciezka, nazwa))

    # 2. Wywołania re.compile i stałe WIELKIMI_LITERAMI wewnątrz funkcji/klas
    def przejdz_funkcje(wezel: ast.AST, kontekst: str) -> None:
        for dziecko in ast.iter_child_nodes(wezel):
            if isinstance(dziecko, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                przejdz_funkcje(dziecko, dziecko.name)
                continue
            if isinstance(dziecko, (ast.Assign, ast.AnnAssign)) and dziecko.value is not None:
                nazwa = _cel_nazwy(dziecko)
                if nazwa.isupper() and _czy_lista_slow(dziecko.value):
                    listy.add((sciezka, f"{kontekst}.{nazwa}"))
                # Wykrywa też ukryte lokalne zbiory/listy słów jak `koncowki = {('poland',), ...}`
                elif isinstance(dziecko.value, ast.Set) and _czy_lista_slow(dziecko.value):
                    listy.add((sciezka, f"{kontekst}.{nazwa}"))
            if _czy_re_compile(dziecko, moduly_re, funkcje_compile) and dziecko.args:
                if any(_ma_doslowne_slowa(s) for s in _napisy_w_wezle(dziecko.args[0], stale_tekstowe)):
                    regexy.add((sciezka, kontekst))
            przejdz_funkcje(dziecko, kontekst)

    for stmt in drzewo.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            przejdz_funkcje(stmt, stmt.name)

    return regexy, listy


def skanuj_katalogi() -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    wszystkie_rx: set[tuple[str, str]] = set()
    wszystkie_listy: set[tuple[str, str]] = set()
    for kat in KATALOGI:
        for plik in sorted((KORZEN / kat).rglob("*.py")):
            rel = plik.relative_to(KORZEN).as_posix()
            rx, lst = skanuj_zrodlo(rel, plik.read_text(encoding="utf-8"))
            wszystkie_rx |= rx
            wszystkie_listy |= lst
    return wszystkie_rx, wszystkie_listy


class TestArchitekturaWzorcow(unittest.TestCase):
    def test_brak_niedozwolonych_wzorcow_i_list_slow_w_czujka_i_odsiew(self):
        regexy, listy = skanuj_katalogi()
        niedozwolone_rx = sorted(regexy - set(DOZWOLONE_REGEXY))
        niedozwolone_listy = sorted(listy - set(DOZWOLONE_LISTY))
        self.assertEqual(
            niedozwolone_rx,
            [],
            "Nowe re.compile z dosłownymi słowami spoza listy wzorców technicznych — przenieś do ustawień: "
            + ", ".join(f"{p}:{n}" for p, n in niedozwolone_rx),
        )
        self.assertEqual(
            niedozwolone_listy,
            [],
            "Nowa stała z listą słów spoza listy wzorców technicznych — przenieś do ustawień: "
            + ", ".join(f"{p}:{n}" for p, n in niedozwolone_listy),
        )

    def test_lista_dozwolonych_nie_ma_martwych_wpisow_i_kazdy_ma_powod(self):
        regexy, listy = skanuj_katalogi()
        for klucz, powod in (*DOZWOLONE_REGEXY.items(), *DOZWOLONE_LISTY.items()):
            self.assertTrue(powod.strip(), f"Brak powodu przy {klucz}")
        martwe_rx = sorted(set(DOZWOLONE_REGEXY) - regexy)
        martwe_listy = sorted(set(DOZWOLONE_LISTY) - listy)
        self.assertEqual(martwe_rx, [], f"Martwe wpisy w DOZWOLONE_REGEXY: {martwe_rx}")
        self.assertEqual(martwe_listy, [], f"Martwe wpisy w DOZWOLONE_LISTY: {martwe_listy}")

    def test_skaner_wykrywa_nowa_stala_i_nowy_regex_ze_slowami(self):
        rx1, lst1 = skanuj_zrodlo("odsiew/probny.py", 'ZAKAZANE = ["junior", "intern"]\n')
        self.assertEqual(lst1, {("odsiew/probny.py", "ZAKAZANE")})
        self.assertEqual(rx1, set())

        rx2, lst2 = skanuj_zrodlo("czujka/probny.py", 'import re\nRX_NOWY = re.compile(r"remote|hybrid", re.I)\n')
        self.assertEqual(rx2, {("czujka/probny.py", "RX_NOWY")})
        self.assertEqual(lst2, set())

        rx3, lst3 = skanuj_zrodlo("odsiew/probny.py", 'import re\nRX_LICZBA = re.compile(r"(\\d+)\\s*%")\n')
        self.assertEqual((rx3, lst3), (set(), set()))

        rx4, lst4 = skanuj_zrodlo("odsiew/probny.py", 'import re as rx\nW = rx.compile(r"stacjonarna", rx.I)\n')
        self.assertEqual(rx4, {("odsiew/probny.py", "W")})
        self.assertEqual(lst4, set())

        rx5, lst5 = skanuj_zrodlo("odsiew/probny.py", 'from re import compile as komp\nW2 = komp(r"hybrydowa")\n')
        self.assertEqual(rx5, {("odsiew/probny.py", "W2")})
        self.assertEqual(lst5, set())


if __name__ == "__main__":
    unittest.main()
