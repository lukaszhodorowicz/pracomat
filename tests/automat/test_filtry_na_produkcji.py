"""Zasada filtr-na-prawdziwych-danych: filtry tekstu z ekranu sprawdzane na wszystkich zdaniach z kopii produkcji.

Dwie części:
1. Spis. Każda funkcja w `automat/`, która czyści tekst, stoi w `FILTRY` (próba na produkcji) albo w `POZA_PROBA`
   (z powodem). Nowy filtr bez wpisu zatrzymuje test wszędzie, także na GitHubie.
2. Próba. Każdy filtr z `FILTRY` dostaje wszystkie zdania ze swojego źródła w kopii produkcji, bez wybierania wejścia,
   a tekst, który po nim trafia na ekran, jest przeszukiwany pod kątem numerów wierszy, nazw plików i urwanych zdań
   (te trzy kontrole ma każda próba) oraz zgubionych słów, adresów i znaków Markdown. Filtr częściowy (np. sam Markdown)
   jest sprawdzany razem z resztą drogi na ekran (`Proba.ekran`). Dane są prywatne, więc test czyta je na miejscu
   (tylko do odczytu), a przy błędzie podaje położenie zdania i rodzaj pozostałości, bez treści.

Próba na produkcji nie blokuje scalania: w zwykłym biegu testów jest pomijana, a każda nowa teczka sprawdza ją osobno
`potok/kontrola_filtrow.py` (po każdym wydaniu i raz na dobę), który zgłasza pozostałości do Dyspozytora. Włącza ją
`CV_MATCH_KONTROLA_PRODUKCJI=1` (przegląd przed oddaniem karty) albo wskazanie kopii w `CV_MATCH_KOPIA_PRODUKCJI`;
bazę stanu zmienia `CV_MATCH_KOPIA_STANU`. Postacie znalezione na produkcji wracają do testów jako zdania zmyślone.
Wzorce szukające pozostałości są celowo niezależne od wzorców w filtrach.
"""

from __future__ import annotations

import ast
import json
import os
import re
import html
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import closing
from functools import cache
from importlib import import_module
from pathlib import Path
from typing import NamedTuple

import pytest

from automat import oferta_rozstrzygniecia, podglad_md
from automat.strona_baza_edycja import bez_odnosnikow
from automat.strona_koszyki_tekst import bez_odwolan
from pomoc import KORZEN

ZMIENNA = "CV_MATCH_KOPIA_PRODUKCJI"
WLACZ = "CV_MATCH_KONTROLA_PRODUKCJI"
PRODUKCJA = Path(os.environ.get(ZMIENNA) or "/srv/cv-match")
STAN_DB = Path(os.environ.get("CV_MATCH_KOPIA_STANU") or "/srv/cv-automat/stan.db")
WZORZEC_KOSZYKOW = Path("/srv/proby-wdrozen/koszyki-wzorzec/zdania.json")  # 574 zdania, na których powstała zasada

_ROZSZERZENIA = r"md|json|py|toml|txt|html?|pdf|png|docx?|ya?ml|db|lock|csv|js|sh"
_RX_ADRES = re.compile(r"https?://[^\s`<>]+")
_PRODUKT = r"(?-i:[A-Z][A-Za-z]*\.js)(?!\w|\.\w)"  # „Node.js”, „Vue.js” to biblioteki, nie pliki
_RX_PLIK = re.compile(rf"(?<![\w-])(?!{_PRODUKT})[\w-]+\.(?:{_ROZSZERZENIA})\b", re.I)
# Liczba, która po odsyłaczu jest treścią, a nie dalszą pozycją listy: godzina, data, liczba z jednostką albo rzeczownikiem.
_ILE = r"\d+(?:[.,]\d+)?"
_CZEGO = (
    r"%|‰|zł|złotych|pln|eur|euro|usd|tys|tysi[ąę]c\w*|mln|mld|milion\w*|proc|procent\w*|pkt|punkt(?:y|ów)"
    r"|lat|lata|latach|latami|rok|roku|r\.|miesi[ąę]c\w*|mies|tydzień|tygodni\w*|dzień|dni|dniach|dniami"
    r"|godz|godzin\w*|h|min|minut\w*|sekund\w*|osób|osoba|osoby|osobami|osobom|os\.|razy|etat\w*|kg|km"
    r"|klient(?:ów|ami)|pracowników|użytkowników|projekt(?:y|ów|ami)|firm|kampanii|kontaktów|szkoleń|ofert"
    r"|stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|września|października|listopada|grudnia"
)
_GODZINA = r"(?:\d{1,2}\s*[-–—]\s*)?(?:[01]?\d|2[0-4]):[0-5]\d(?!\d)"
_DATA = r"(?:\d{1,2}\s*[-–—]\s*)?\d{1,2}\.\d{1,2}(?:\.\d{4})?(?!\d)|\d{4}-\d{2}-\d{2}(?!\d)"
_ILOSC = rf"(?:\d{{1,3}}(?:[ \u00a0]\d{{3}})+|{_ILE})(?:(?:\s*[-–—]\s*|\s+(?:lub|albo|do|czy)\s+){_ILE})?\+?\s*(?:{_CZEGO})(?!\w)"
_TRESC = rf"(?:{_GODZINA}|{_DATA}|{_ILOSC})"
_LINIA = r"\b(?:lini(?:a|i|e|ę|ą|ach|om|ami)|l\.)\s*\d+|(?<![\w:]):\d+\b(?!:)|#L\d+" + rf"|[^\W\d]:(?!\d+(?:[-–—]\d+)?\+?\s*(?:{_CZEGO})(?!\w))\d+\b(?!:)"
_RX_NUMER = re.compile(_LINIA + r"|\b(?:wiersz\w*|w\.)\s*\d+", re.I)
# W dokumentach ofert „wiersz 14265” i „625/14265” to identyfikator oferty (cztery cyfry i więcej), a „15:00” to godzina.
_RX_NUMER_LINII = re.compile(_LINIA + r"|\b(?:wiersz\w*|w\.)\s*\d{1,3}\b(?![/\d])", re.I)
_RX_URWANE = re.compile(
    r"(?<![\w-])(?:w|z|ze|we|do|na|od|przy|i|oraz|kontra|zob\.|por\.)\s*(?:\.(?![\w./])|[,;:)]|$)"
    r"|\(\s*[,;)]|[,;:]\s*(?:\.(?![\w./])|\))",
    re.I,
)
_RX_MARKDOWN = re.compile(r"\*\*|`|\|")
_RX_ZARZUT = re.compile(r"^\s*(?:\d+\.|[-*•|]).*(?:PRZEKŁAMANE|BRAK POKRYCIA)")
_RX_WERDYKT = re.compile(r"PRZEKŁAMANE|BRAK POKRYCIA")
_RX_ODSYLACZ = re.compile(
    rf"_\(potw\.[^\n]*?\)_|pełny zapis w|`[^`\n]*\.\w+[^`\n]*`|\S*\.(?:{_ROZSZERZENIA})\b\S*", re.I
)
_RX_SLOWO = re.compile(r"[^\W\d_]{2,}")
_SLOWA_ODSYLACZA = re.compile(r"lini\w*|wiersz\w*|zob|źródło|plik", re.I)


def nazwa_pliku(_przed: str, po: str) -> bool:
    return bool(_RX_PLIK.search(_RX_ADRES.sub("", po)))


# Plik do wgrania w polu formularza („Upload resume: CV-….pdf”) to odpowiedź, nie odsyłacz do pliku roboczego.
_RX_ZALACZNIK = re.compile(r"(?<![\w-])(?:CV|Cover-Letter|CV-i-list)-[\w-]+\.pdf\b")


def nazwa_pliku_roboczego(przed: str, po: str) -> bool:
    """Nazwa pliku w odpowiedziach do formularza, poza nazwą CV albo listu w PDF, które wgrywa się w pole."""
    return nazwa_pliku(przed, _RX_ZALACZNIK.sub(" ", po))


def numer_wiersza(_przed: str, po: str) -> bool:
    """Każdy numer linii albo wiersza (teksty, w których nie ma identyfikatorów ofert)."""
    return bool(_RX_NUMER.search(_RX_ADRES.sub("", po)))


def numer_linii(_przed: str, po: str) -> bool:
    """Numer linii pliku; identyfikator oferty i godzina nie są odsyłaczem."""
    return bool(_RX_NUMER_LINII.search(_RX_ADRES.sub("", po)))


def urwane_zdanie(przed: str, po: str) -> bool:
    """Osierocony przyimek, „zob.”, przecinek albo pusty nawias, którego nie było przed filtrem."""
    przed = re.sub(r"\*\*|`", "", przed)  # „`właściciel:`.” po zdjęciu znaków Markdown nie jest urwane przez filtr
    return len(_RX_URWANE.findall(po)) > len(_RX_URWANE.findall(przed))


def zgubiony_adres(przed: str, po: str) -> bool:
    """Adres strony, który filtr wyciął albo uszkodził."""
    return any(adres not in po for adres in _RX_ADRES.findall(przed))


_RX_TRESC = re.compile(rf"(?<![\w.:/#–—-]){_TRESC}", re.I)
_NIE_TRESC = rf"(?!{_TRESC})"

_ZAKRES = rf"(?:[-–—]\s*|\s+[-–—]\s*{_NIE_TRESC})"  # „linia 5 – 20 lat” to linia i treść, „5–9” to zakres
_POZ = rf"\d{{1,4}}(?:{_ZAKRES}[L:]?\d{{1,4}})?(?![\w/–—-]|\.\d)"  # „18.08” to data, „10-dzial/” to katalog
_POZ3 = rf"\d{{1,3}}(?:{_ZAKRES}\d{{1,3}})?(?![\w/–—-]|\.\d)"  # „wiersz 8366”, „wiersz 625/17851” to oferta
_DALEJ = rf"(?:\s*[,;]\s*|\s+(?:i|oraz)\s+){_NIE_TRESC}"
_RX_LISTA_ODSYLACZY = re.compile(
    rf"(?:(?<![\d:])(?::|#L)|\b(?:lini\w*|l\.)\s*){_POZ}(?:{_DALEJ}(?::|#L)?{_POZ})*"
    rf"|\b(?:wiersz\w*|w\.)\s*{_POZ3}(?:{_DALEJ}{_POZ3})*",
    re.I,
)


_RX_NAZWA_PLIKU_I_ADNOTACJA = re.compile(rf"_\(potw\.[^\n]*?\)_|[\w./~-]+\.(?:{_ROZSZERZENIA})\b", re.I)


def _liczby(tekst: str) -> Counter:
    """Każda liczba osobno, bez względu na znak i odstęp przed nią („:80,83” to 80 i 83)."""
    return Counter(re.findall(r"\d+", tekst))


def resztka_listy(przed: str, po: str) -> bool:
    """Numer z listy odsyłaczy („:119, 124–125”, „:5,9–10”, „l. 3 i 7”), który został na ekranie także bez prefiksu.

    Numer z listy może zostać tylko tyle razy, ile stoi w treści poza odsyłaczami (liczby, godziny, identyfikatory).
    """
    przed, po = _RX_ADRES.sub(" ", przed), _RX_ADRES.sub(" ", po)
    z_list = Counter()
    for m in _RX_LISTA_ODSYLACZY.finditer(przed):
        z_list += _liczby(m.group(0))
    if not z_list:
        return False
    poza = _liczby(_RX_LISTA_ODSYLACZY.sub(" ", przed))
    zostalo = _liczby(po)
    return any(zostalo[n] > poza[n] for n in z_list)


def zgubiona_liczba(przed: str, po: str) -> bool:
    """Godzina, data albo liczba z jednostką, którą filtr wyciął lub uszkodził razem z odsyłaczem („5, 15:30” → „:30”)."""
    przed = _RX_LISTA_ODSYLACZY.sub(" ", _RX_ADRES.sub(" ", przed))  # najpierw numery, potem nazwy plików i adnotacje
    bylo = Counter(_RX_TRESC.findall(_RX_NAZWA_PLIKU_I_ADNOTACJA.sub(" ", przed)))
    return bool(bylo - Counter(_RX_TRESC.findall(_RX_ADRES.sub(" ", po))))


WYMAGANE = ((nazwa_pliku, nazwa_pliku_roboczego), (numer_wiersza, numer_linii), (urwane_zdanie,), (resztka_listy,))  # pozostałości z zasady


def zgubione_slowo(przed: str, po: str) -> bool:
    """Słowo spoza odsyłacza, które filtr wyciął razem z nim."""
    bylo = Counter(s for s in _RX_SLOWO.findall(_RX_ODSYLACZ.sub(" ", przed)) if not _SLOWA_ODSYLACZA.fullmatch(s))
    return bool(bylo - Counter(_RX_SLOWO.findall(po)))


def znak_markdown(_przed: str, po: str) -> bool:
    return bool(_RX_MARKDOWN.search(po))


def zgubiony_zarzut(przed: str, po: str) -> bool:
    """Pozycja listy albo tabeli z błędnym werdyktem, która zniknęła (zdania o procedurze mogą znikać)."""
    return bool(_RX_ZARZUT.search(przed)) and not _RX_WERDYKT.search(po)


class Zdanie(NamedTuple):
    gdzie: str
    tekst: str


def _linie(wzorzec: str) -> list[Zdanie]:
    """Niepuste linie plików teczek, każda treść raz."""
    wynik: dict[str, Zdanie] = {}
    for plik in sorted((PRODUKCJA / "wyniki").glob(wzorzec)):
        for nr, linia in enumerate(plik.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if linia.strip():
                wynik.setdefault(linia, Zdanie(f"{plik.relative_to(PRODUKCJA)}:{nr}", linia))
    return list(wynik.values())


@cache
def zdania_koszykow() -> list[Zdanie]:
    """Wszystkie zdania i nagłówki sekcji z bieżących koszyków oraz z wzorca."""
    wynik = []
    for plik in (PRODUKCJA / "dane/koszyki/zdania.json", WZORZEC_KOSZYKOW):
        if plik == WZORZEC_KOSZYKOW and not plik.is_file():
            continue
        for z in json.loads(plik.read_text(encoding="utf-8")):
            wynik += [Zdanie(z["id"], z["tekst"]), Zdanie(f"{z['id']} (sekcja)", z.get("sekcja") or "")]
    return wynik


@cache
def linie_filtrow() -> list[Zdanie]:
    """Wszystkie linie odpowiedzi filtrów jakości i faktów."""
    return _linie("*/_filtry/*.md")


@cache
def linie_dokumentow() -> list[Zdanie]:
    """Wszystkie linie dokumentów `.md` teczek, które panel pokazuje w podglądzie."""
    return _linie("*/*.md")


def _rozstrzygniecia() -> list[tuple[str, dict]]:
    wynik = []
    for plik in sorted((PRODUKCJA / "wyniki").glob("*/_rozstrzygniecia.json")):
        lista = json.loads(plik.read_text(encoding="utf-8"))
        wynik += [(f"{plik.relative_to(PRODUKCJA)} {r.get('id', nr)}", r) for nr, r in enumerate(lista) if isinstance(r, dict)]
    return wynik


def _bez_surowych_pozycji(r: dict) -> dict:
    """Pozycja, w której automat nie wskazał wpisów bazy, pokazuje odpowiedź filtra w całości (test cv-match-128):

    człowiek poprawia wtedy bazę ręcznie i potrzebuje adresów wpisów. To pole nie przechodzi przez filtr odsyłaczy.
    """
    return {**r, "sporna_rzecz": "Pozycja filtra w całości."} if r.get("surowa_pozycja_filtra") else r


def _teksty_rozstrzygniecia(r: dict) -> str:
    """Wszystkie napisy zapisanej pozycji, także zagnieżdżone: punkt odniesienia dla liczb w gotowym HTML."""
    if isinstance(r, dict):
        return "\n".join(_teksty_rozstrzygniecia(v) for v in r.values())
    if isinstance(r, list):
        return "\n".join(_teksty_rozstrzygniecia(v) for v in r)
    return r if isinstance(r, str) else ""


@cache
def opisy_rozstrzygniec() -> list[Zdanie]:
    """Wszystkie opisy automatu i filtrów z zapisanych rozstrzygnięć: sporna rzecz, co mówi baza, wpisy A i B."""
    wynik: dict[str, Zdanie] = {}
    for gdzie, r in _rozstrzygniecia():
        r = _bez_surowych_pozycji(r)
        kloci = r.get("z_czym_sie_kloci") or {}
        pola = [r.get("sporna_rzecz"), kloci.get("cytat_bazy"), kloci.get("uwaga_filtra")]
        for wpis in (r.get("wpis_a"), r.get("wpis_b")):
            if isinstance(wpis, dict):
                pola += [wpis.get("tresc"), wpis.get("surowy_fragment_filtra")]
        pola += [wpis.get("tresc") for wpis in r.get("podobne_wpisy") or [] if isinstance(wpis, dict)]
        for tekst in pola:
            if isinstance(tekst, str) and tekst.strip():
                wynik.setdefault(tekst, Zdanie(gdzie, tekst))
    return list(wynik.values())


@cache
def pytania() -> list[Zdanie]:
    """Wszystkie pytania do właściciela z teczek."""
    poczatek = "- **Pytanie:** "
    return [Zdanie(z.gdzie, z.tekst[len(poczatek):]) for z in _linie("*/pytania.md") if z.tekst.startswith(poczatek)]


@cache
def wpisy_bazy() -> list[Zdanie]:
    """Wszystkie linie bazy faktów oraz wpisy bazy zapisane na kartach rozstrzygnięć."""
    wynik: dict[str, Zdanie] = {}
    for plik in sorted((PRODUKCJA / "dane/baza-nowa").rglob("*.md")):
        for nr, linia in enumerate(plik.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if linia.strip():
                wynik.setdefault(linia, Zdanie(f"{plik.relative_to(PRODUKCJA)}:{nr}", linia))
    for gdzie, r in _rozstrzygniecia():
        pola = [*(r.get("wybrane_wersje") or []), (r.get("z_czym_sie_kloci") or {}).get("cytat_bazy")]
        pola += [w.get("tresc") for w in r.get("podobne_wpisy") or [] if isinstance(w, dict)]
        for tekst in pola:
            if isinstance(tekst, str) and tekst.strip():
                wynik.setdefault(tekst, Zdanie(gdzie, tekst))
    return list(wynik.values())


@cache
def odpowiedzi_formularzy() -> list[Zdanie]:
    """Każdy plik odpowiedzi do formularza w całości: filtr usuwa sekcje według nagłówków, więc linia osobno go nie sprawdzi."""
    pliki = sorted((PRODUKCJA / "wyniki").glob("*/odpowiedzi-formularza*.md"))
    return [Zdanie(str(p.relative_to(PRODUKCJA)), p.read_text(encoding="utf-8", errors="replace")) for p in pliki]


_RX_ZNACZNIK_W_WIERSZU = re.compile(r"</?(?:strong|em|b|i|code|a|span)\b[^>]*>")


def tekst_z_html(strona: str) -> str:
    """Tekst gotowego HTML tak, jak go czyta człowiek: znaczniki w wierszu nie rozcinają zdania."""
    return html.unescape(re.sub(r"<[^>]+>", "\n", _RX_ZNACZNIK_W_WIERSZU.sub("", strona)))


@cache
def linie_bazowego_cv() -> list[Zdanie]:
    """Wszystkie linie CV złożonego z bazy faktów (zakładka „Bazowe CV”)."""
    tekst = (PRODUKCJA / "dane/cv-bazowe.md").read_text(encoding="utf-8")
    return [Zdanie(f"dane/cv-bazowe.md:{nr}", linia) for nr, linia in enumerate(tekst.splitlines(), 1) if linia.strip()]


@cache
def powody_zatrzyman() -> list[Zdanie]:
    """Wszystkie powody, z którymi oferty stanęły albo poprosiły o decyzję."""
    with closing(sqlite3.connect(f"file:{STAN_DB}?mode=ro", uri=True)) as db:
        wiersze = db.execute(
            "SELECT min(id), powod FROM decyzje WHERE akcja='przejscie' AND do_stanu IN ('ZATRZYMANA', 'DECYZJA')"
            " AND powod<>'' GROUP BY powod"
        ).fetchall()
    return [Zdanie(f"stan.db decyzje {nr}", powod) for nr, powod in wiersze]


class Proba(NamedTuple):
    zdania: Callable[[], list[Zdanie]]
    kontrole: tuple[Callable[[str, str], bool], ...]
    ekran: tuple[str | Callable[[str], str], ...] = ()  # droga tekstu na ekran, gdy filtr jest tylko jej częścią (po kolei)
    wprost: tuple[Callable[[str, str], bool], ...] = ()  # kontrole samego wyniku filtra, obok kontroli tekstu na ekranie


_OPIS_ROZSTRZYGNIECIA = "oferta_rozstrzygniecia_baza.opis_na_ekran"  # oczysc_markdown, potem bez_odsylaczy_i_plikow
_ODSYLACZE = (nazwa_pliku, numer_wiersza, urwane_zdanie, resztka_listy)
_ODSYLACZE_OFERTY = (nazwa_pliku, numer_linii, urwane_zdanie, resztka_listy)

# Filtr tekstu pokazywanego użytkownikowi → zdania z produkcji i pozostałości, których na ekranie nie może być.
FILTRY = {
    "strona_koszyki_tekst.bez_odwolan": Proba(zdania_koszykow, (*_ODSYLACZE, zgubione_slowo, zgubiona_liczba)),
    "podglad_md._tekst": Proba(linie_dokumentow, (*_ODSYLACZE_OFERTY, zgubiony_adres, zgubiona_liczba)),
    "tekst_odsylacze.bez_odsylaczy": Proba(linie_filtrow, (*_ODSYLACZE_OFERTY, zgubiony_adres, zgubiona_liczba), ekran=("podglad_md._tekst",)),
    "tekst_odsylacze.bez_odsylaczy_i_plikow": Proba(opisy_rozstrzygniec, (*_ODSYLACZE_OFERTY, zgubiony_adres, zgubiona_liczba)),
    "strona_baza_edycja.bez_odnosnikow": Proba(linie_bazowego_cv, (*_ODSYLACZE, zgubione_slowo, zgubiona_liczba)),
    "strona_baza_pytania._ludzki": Proba(pytania, _ODSYLACZE),
    "tekst_odwolania_bazy.bez_odwolan_bazy": Proba(
        opisy_rozstrzygniec, (*_ODSYLACZE_OFERTY, zgubiony_adres, zgubiona_liczba), ekran=(_OPIS_ROZSTRZYGNIECIA,)
    ),
    "strona_slowa.powod_zatrzymania": Proba(powody_zatrzyman, _ODSYLACZE_OFERTY),
    "stan_oferty_opis.znaczek_zatrzymania": Proba(powody_zatrzyman, _ODSYLACZE_OFERTY),
    "oferta_rozstrzygniecia_tekst._bez_odwolan": Proba(
        wpisy_bazy,
        (*_ODSYLACZE_OFERTY, zgubiony_adres, zgubiona_liczba),
        ekran=("oferta_rozstrzygniecia_tekst.tresc_bez_odwolan",),  # wpis na kartę: Markdown, potem odwołania poza adresami
    ),
    # Filtr z założenia usuwa całe notatki robocze (z adresem formularza i datą zwiadu), więc nie ma kontroli zgubionych liczb.
    "formularz_podglad.oczysc_odpowiedzi": Proba(
        odpowiedzi_formularzy,
        (nazwa_pliku_roboczego, numer_linii, urwane_zdanie, resztka_listy),
        ekran=("formularz_podglad.oczysc_odpowiedzi", "oferta_md.md_na_html", tekst_z_html),
    ),
    "weryfikacja_fakty_tekst.oczysc_markdown": Proba(
        linie_filtrow,
        (*_ODSYLACZE_OFERTY, zgubiony_adres, znak_markdown),
        ekran=(_OPIS_ROZSTRZYGNIECIA,),
        wprost=(zgubione_slowo,),  # filtr Markdown nie może wyciąć słowa, które dalsza droga by zostawiła
    ),
    "rozstrzygniecia.usun_wstep_procedury": Proba(
        linie_filtrow,
        (*_ODSYLACZE_OFERTY, zgubiony_adres, zgubiony_zarzut),
        ekran=("rozstrzygniecia.usun_wstep_procedury", _OPIS_ROZSTRZYGNIECIA),
    ),
}

# Funkcja czyszcząca tekst → dlaczego nie ma próby na zdaniach z produkcji.
_BIALE_ZNAKI = "skleja białe znaki przed zapisem, niczego nie ukrywa na ekranie"
_PRACA_Z_CYTATEM = "dzieli albo porównuje cytaty wewnątrz programu, wynik na ekran idzie przez oczysc_markdown"
_FRAGMENT_STRONY = "wybiera element z gotowego HTML panelu, nie zmienia zdań"
POZA_PROBA = {
    "agent_ai_test._oczysc": "ukrywa klucze w komunikacie dostawcy modelu; kluczy nie ma w zdaniach z produkcji",
    "mcp_agenta_klient._oczyszczony_opis": "ukrywa sekrety w błędzie połączenia; sekretów nie ma w zdaniach z produkcji",
    "baza_cv.bez_naglowka": "zdejmuje jedną stałą linię z czasem złożenia, którą dopisuje program",
    "baza_dziennik._czysc": _BIALE_ZNAKI,
    "baza_rejestr_faktow._czysc": _BIALE_ZNAKI,
    "baza_pytania._czysc": "przygotowuje pytanie do zapisu w bazie faktów, nie na ekran",
    "ocena_pytania._czysc": "przygotowuje odpowiedź właściciela do zapisu w bazie faktów, nie na ekran",
    "oferta_wymogi_baza.czysc_zdanie": "przygotowuje zdanie właściciela do zapisu w bazie faktów, nie na ekran",
    "cv_sklad.usun_klauzule_rodo": "czyści HTML dokumentu dla firmy, nie tekst panelu",
    "fakty_cechy.bez_ogonkow": "zamienia litery do porównywania faktów, wynik nie trafia na ekran",
    "oferta_md._wytnij_json": "usuwa całe bloki kodu JSON, nie zmienia zdań",
    "oferta_tresc_reguly._oczyszczony_fragment_html": "zdejmuje znaczniki HTML z cudzego ogłoszenia, nie odsyłacze",
    "podglad_md.oczysc": "pomija całe linie o kosztach i katalogach; treść linii czyści _tekst, który ma próbę",
    "ponow_triaz_wynik._wyczysc_powod": "zdejmuje stały przedrostek dziennika odsiewu, nie zmienia zdania",
    "rozstrzygniecia_baza_cytaty._usun_markdown": _PRACA_Z_CYTATEM,
    "rozstrzygniecia_baza_cytaty._oczyszc_tresc": _PRACA_Z_CYTATEM,
    "weryfikacja_fakty_tekst.wytnij_czesc_bledna": _PRACA_Z_CYTATEM,
    "weryfikacja_fakty_tekst.wytnij_czesc_potwierdzona": _PRACA_Z_CYTATEM,
    "serwer_fragmenty._wytnij_tekst_alertu": _FRAGMENT_STRONY,
    "serwer_fragmenty.wytnij_element": _FRAGMENT_STRONY,
    "serwer_fragmenty.wytnij_wiele": _FRAGMENT_STRONY,
    "tekst_odsylacze.bez_numeru_przy_slowie": "krok wewnątrz bez_odsylaczy i bez_odwolan (słowo z numerem linii), które mają próby",
    "tekst_odsylacze._slowo": "krok wewnątrz bez_odsylaczy: wybiera słowo, które zastąpi odsyłacz w środku zdania",
    "tekst_odsylacze._kawalek": "krok wewnątrz bez_odsylaczy (tekst między adresami stron), który ma próbę",
    "tablice_adresy._bez_konca": "sprowadza adres strony do postaci do porównania dwóch adresów, wynik nie trafia na ekran",
    "formularz_podglad._bez_kolumn_roboczych": "krok wewnątrz oczysc_odpowiedzi (kolumny tabel), który ma próbę",
    "formularz_podglad._bez_pustych_naglowkow": "krok wewnątrz oczysc_odpowiedzi (puste nagłówki), który ma próbę",
    "formularz_tekst._usun_nawiasy_robocze": "krok wewnątrz oczysc_odpowiedzi (nawiasy robocze), który ma próbę",
    "formularz_tekst.oczysc_fragment": "krok wewnątrz oczysc_odpowiedzi (akapit, punkt, komórka), który ma próbę",
    "formularz_tekst.oczysc_naglowek": "krok wewnątrz oczysc_odpowiedzi (nagłówek sekcji), który ma próbę",
    "zwiad_api.czysc_html": "zdejmuje znaczniki HTML z odpowiedzi API systemu rekrutacji, nie odsyłacze",
    "strona_baza_koszyki._oczysc_powod": "dostaje komunikat błędu biegu koszyków, a produkcja trzyma tylko ostatni, nie zbiór zdań",
}

_RX_NAZWA = re.compile(r"_?(?:(?:o|wy|prze)?czy[sś]z?[cć]|usun_|ukryj|wytnij|bez_|filtruj)")
_RX_DEF_FILTRA = re.compile(rf"\bdef {_RX_NAZWA.pattern}")
_RX_WZOR_PLIKU = re.compile(r"\\?\.\(?(?:\?:)?[\w|?]*\bmd\b|\bmd\|\w|\w\|md\b")


def _ma_wzor_pliku(wezel: ast.AST) -> bool:
    return any(isinstance(n, ast.Constant) and isinstance(n.value, str) and _RX_WZOR_PLIKU.search(n.value) for n in ast.walk(wezel))


def _wzorce_plikow(drzewo: ast.Module) -> set[str]:
    """Nazwy z modułu, pod którymi stoi wzorzec nazw plików: wprost, złożony z innego wzorca albo zaimportowany."""
    wzorce = set()
    for n in drzewo.body:
        if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("automat."):
            plik = KORZEN / "automat" / f"{n.module.split('.', 1)[1]}.py"
            if plik.is_file():
                obce = _wzorce_pliku(plik)
                wzorce |= {a.asname or a.name for a in n.names if a.name in obce}
    przypisania = [n for n in drzewo.body if isinstance(n, ast.Assign)]
    while True:
        nowe = {
            cel.id
            for n in przypisania
            if _ma_wzor_pliku(n.value) or any(isinstance(x, ast.Name) and x.id in wzorce for x in ast.walk(n.value))
            for cel in n.targets if isinstance(cel, ast.Name)
        } - wzorce
        if not nowe:
            return wzorce
        wzorce |= nowe


@cache
def _wzorce_pliku(plik: Path) -> frozenset[str]:
    return frozenset(_wzorce_plikow(ast.parse(plik.read_text(encoding="utf-8"))))


def znajdz_filtry(modul: str, kod: str) -> set[str]:
    """Funkcje tekst → tekst, które czyszczą go z nazwy albo podmieniają w nim nazwy plików wyrażeniem regularnym."""
    drzewo = ast.parse(kod)
    wzorce = _wzorce_plikow(drzewo)
    wynik = set()
    for f in ast.walk(drzewo):
        if not isinstance(f, ast.FunctionDef):
            continue
        argumenty = [a for a in f.args.args if a.arg != "self"]
        if not argumenty or (argumenty[0].annotation is not None and "str" not in ast.unparse(argumenty[0].annotation)):
            continue
        if f.returns is not None and ast.unparse(f.returns) not in ("str", "list[str]"):
            continue
        podmienia = any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("sub", "subn")
            and (
                (isinstance(n.func.value, ast.Name) and n.func.value.id in wzorce)
                or (n.args and (_ma_wzor_pliku(n.args[0]) or (isinstance(n.args[0], ast.Name) and n.args[0].id in wzorce)))
            )
            for n in ast.walk(f)
        )
        if podmienia or (_RX_NAZWA.match(f.name) and (f.returns is not None)):
            wynik.add(f"{modul}.{f.name}")
    return wynik


def pozostalosci(filtr: Callable[[str], str], zdania: Iterable[Zdanie], kontrole) -> list[str]:
    """Położenie zdania i rodzaj pozostałości po filtrze; bez treści zdania, bo jest prywatna."""
    wynik = []
    for z in zdania:
        po = filtr(z.tekst)
        wynik += [f"{z.gdzie}: {k.__name__}" for k in kontrole if k(z.tekst, po)]
    return wynik


def _funkcja(nazwa: str) -> Callable[[str], str]:
    modul, funkcja = nazwa.split(".")
    return getattr(import_module(f"automat.{modul}"), funkcja)


def na_ekran(nazwa: str) -> Callable[[str], str]:
    """Tekst po filtrze taki, jaki trafia na ekran: sam filtr albo droga z `Proba.ekran`."""
    kroki = [krok if callable(krok) else _funkcja(krok) for krok in FILTRY[nazwa].ekran or (nazwa,)]

    def wynik(tekst: str) -> str:
        for krok in kroki:
            tekst = krok(tekst)
        return tekst

    return wynik


def rozszerzenia_filtra(nazwa: str) -> set[str]:
    """Rozszerzenia plików, które rozpoznają moduły na drodze tekstu na ekran i moduły, z których biorą wzorce i filtry."""
    kroki = [krok for krok in FILTRY[nazwa].ekran or (nazwa,) if isinstance(krok, str)]
    wynik, kolejka, widziane = set(), [KORZEN / "automat" / f"{krok.split('.')[0]}.py" for krok in kroki], set()
    while kolejka:
        plik = kolejka.pop()
        if plik in widziane or not plik.is_file():
            continue
        widziane.add(plik)
        drzewo = ast.parse(plik.read_text(encoding="utf-8"))
        for n in ast.walk(drzewo):
            if isinstance(n, ast.ImportFrom) and n.module == "automat":  # „from automat import formularz_tekst as ft”
                kolejka += [p for a in n.names if (p := KORZEN / "automat" / f"{a.name}.py").is_file() and _wzorce_pliku(p)]
            if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("automat."):
                obcy = n.module.split(".", 1)[1]
                zrodlo = KORZEN / "automat" / f"{obcy}.py"
                if zrodlo.is_file() and any(a.name in _wzorce_pliku(zrodlo) or f"{obcy}.{a.name}" in FILTRY for a in n.names):
                    kolejka.append(zrodlo)
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                for lista in re.findall(r"(?<![\w|?])[a-z?]+(?:\|[a-z?]+)+(?![\w|?])", n.value):
                    czesci = lista.split("|")
                    if "md" in czesci:
                        for czesc in czesci:
                            wynik |= {czesc.replace("?", ""), re.sub(r".\?", "", czesc)}
    return wynik


def _wymagaj_produkcji() -> None:
    """Próba na produkcji tylko na jawne żądanie: nowa teczka nie może zatrzymać scalania ani wydania."""
    if not (os.environ.get(ZMIENNA) or os.environ.get(WLACZ)):
        pytest.skip(f"próba na danych produkcji działa osobno (potok/kontrola_filtrow.py); włącz ją: {WLACZ}=1")
    assert PRODUKCJA.is_dir() and os.access(PRODUKCJA, os.R_OK | os.X_OK), f"brak katalogu produkcji {PRODUKCJA} (ustaw {ZMIENNA})"


def test_kazdy_filtr_tekstu_ma_probe_na_produkcji_albo_powod():
    znalezione = set()
    for plik in sorted((KORZEN / "automat").glob("*.py")):
        kod = plik.read_text(encoding="utf-8")
        if _RX_DEF_FILTRA.search(kod) or (".sub" in kod and "md" in kod):  # reszty nie trzeba rozbierać na drzewo
            znalezione |= znajdz_filtry(plik.stem, kod)
    assert "podglad_md._tekst" in znalezione and "tekst_odsylacze.bez_odsylaczy" in znalezione  # spis widzi wzorce złożone
    spis = set(FILTRY) | set(POZA_PROBA)
    nowe = sorted(znalezione - spis)
    assert not nowe, f"Filtr tekstu bez próby na zdaniach z produkcji: dopisz do FILTRY albo, z powodem, do POZA_PROBA: {nowe}"
    martwe = sorted(spis - znalezione)
    assert not martwe, f"W spisie są filtry, których nie ma już w automat/: {martwe}"
    assert not set(FILTRY) & set(POZA_PROBA)
    assert all(len(powod) > 15 for powod in POZA_PROBA.values())


@pytest.mark.parametrize("nazwa", sorted(FILTRY))
def test_filtr_na_wszystkich_zdaniach_z_produkcji(nazwa):
    _wymagaj_produkcji()
    proba = FILTRY[nazwa]
    if proba.zdania is powody_zatrzyman and not STAN_DB.is_file():
        pytest.skip("brak kopii bazy stanu na tej maszynie (ustaw CV_MATCH_KOPIA_STANU)")
    zdania = proba.zdania()
    assert zdania, "Kopia produkcji jest, ale nie ma w niej zdań: popraw źródło, bo próba niczego nie sprawdza"
    bledy = pozostalosci(na_ekran(nazwa), zdania, proba.kontrole)
    bledy += [f"{b} (wynik filtra)" for b in pozostalosci(_funkcja(nazwa), zdania, proba.wprost)]
    if bledy:
        pytest.fail(f"{nazwa}: {len(bledy)} pozostałości w {len(zdania)} zdaniach, np. {bledy[:8]}", pytrace=False)


def _tresc_pozycji(strona: str) -> str:
    """Tekst gotowego HTML pozycji bez tego, co widok dodaje celowo: adresu wpisu bazy i numeru porządkowego.

    Numer („1.” z `cv-roz-nr`) nie pochodzi z treści, więc nie może się liczyć jako reszta odsyłacza o tym samym numerze.
    """
    strona = re.sub(r'<code class="cv-roz-loc">.*?</code>', "", strona, flags=re.S)
    strona = re.sub(r'<span class="cv-roz-nr">\d+\.</span>', "", strona)
    return html.unescape(re.sub(r"<[^>]+>", "\n", strona))


def pozostalosci_ekranu_rozstrzygniecia(r: dict, nr: int = 1) -> list[str]:
    """Rodzaje pozostałości w gotowym HTML pozycji; numer pozycji karty („1.”) i adres wpisu (`cv-roz-loc`) to nie odsyłacz."""
    strona = oferta_rozstrzygniecia._pozycja_html(nr, _bez_surowych_pozycji(r), True, ["powód"])
    tekst = _tresc_pozycji(strona)
    wynik = [k.__name__ for k in (nazwa_pliku, numer_linii) if k("", tekst)]
    return wynik + (["resztka_listy"] if resztka_listy(_teksty_rozstrzygniecia(r), tekst) else [])


def test_ekran_rozstrzygniec_z_produkcji_bez_nazw_plikow_i_numerow_linii():
    """Gotowy HTML każdej zapisanej pozycji „Do rozstrzygnięcia”.

    Poza próbą zostają dwa miejsca pokazywane celowo: adres wpisu bazy przy wpisach A i B (`cv-roz-loc`)
    oraz surowa pozycja filtra, gdy automat nie wskazał wpisów sam (`_bez_surowych_pozycji`).
    """
    _wymagaj_produkcji()
    pozycje = _rozstrzygniecia()
    assert pozycje, "Kopia produkcji jest, ale nie ma w niej rozstrzygnięć: popraw źródło, bo próba niczego nie sprawdza"
    bledy = [f"{gdzie}: {nazwa}" for gdzie, r in pozycje for nazwa in pozostalosci_ekranu_rozstrzygniecia(r)]
    if bledy:
        pytest.fail(f"{len(bledy)} pozostałości w {len(pozycje)} rozstrzygnięciach, np. {bledy[:8]}", pytrace=False)


@pytest.mark.parametrize("nr", [1, 23, 89, 91])
def test_numer_pozycji_nie_jest_reszta_odsylacza_a_ten_sam_numer_w_tresci_jest(nr):
    """Pozycja o numerze równym usuniętemu odsyłaczowi przechodzi; ten sam numer zostawiony w treści jest błędem."""
    r = {"id": "próba", "rodzaj": "kanal", "sporna_rzecz": f"Kurs trwał rok (dzial/plik.md:{nr})."}
    strona = oferta_rozstrzygniecia._pozycja_html(nr, r, True, ["powód"])
    assert f'<span class="cv-roz-nr">{nr}.</span>' in strona and "Kurs trwał rok" in strona
    assert pozostalosci_ekranu_rozstrzygniecia(r, nr) == []
    for reszta in (f"Kurs trwał rok, {nr}", f"Kurs trwał rok <span>{nr}.</span>"):
        zepsuta = strona.replace("Kurs trwał rok", reszta)
        assert resztka_listy(_teksty_rozstrzygniecia(r), _tresc_pozycji(zepsuta)), reszta


@pytest.mark.parametrize("nazwa", sorted(FILTRY))
def test_kazda_proba_szuka_trzech_pozostalosci_z_zasady(nazwa):
    """Nazwy plików, numery wierszy i urwane zdania: brak którejkolwiek kontroli przepuszcza przeciek."""
    kontrole = FILTRY[nazwa].kontrole
    assert all(any(k in kontrole for k in rodzaj) for rodzaj in WYMAGANE)
    zdanie = [Zdanie("dzial/plik.md:7", "Zajęcia trwają rok.")]
    for zepsute in ("Urwane w.", "Zajęcia (linia 44) trwają rok.", "Zajęcia trwają rok, zob. zrzut.png.", "Zajęcia z plik:83 trwają."):
        assert pozostalosci(lambda _t, z=zepsute: z, zdanie, kontrole), f"{nazwa} przepuszcza „{zepsute}”"
    assert pozostalosci(lambda _t: "Zajęcia trwają rok.", zdanie, kontrole) == []
    lista = [Zdanie("dzial/plik.md:7", "Zajęcia (plik.md:119, 124–125) trwają rok.")]
    assert pozostalosci(lambda _t: "Zajęcia, 124–125 trwają rok.", lista, kontrole), f"{nazwa} przepuszcza resztę listy"


def test_proba_formularza_pada_gdy_filtr_zostawia_nazwy_plikow(monkeypatch):
    """Zmiana łamiąca zasadę: podgląd odpowiedzi do formularza przestaje czyścić akapity i komórki z plików roboczych."""
    _wymagaj_produkcji()
    from automat import formularz_tekst

    nazwa = "formularz_podglad.oczysc_odpowiedzi"
    assert pozostalosci(na_ekran(nazwa), FILTRY[nazwa].zdania(), FILTRY[nazwa].kontrole) == []
    monkeypatch.setattr(formularz_tekst, "oczysc_fragment", lambda tekst, *, jest_komorka=False: tekst)
    assert pozostalosci(na_ekran(nazwa), FILTRY[nazwa].zdania(), (nazwa_pliku_roboczego,))


def test_proba_wpisow_bazy_pada_na_dawnym_wzorcu_numerow(monkeypatch):
    """Zmiana łamiąca zasadę z produkcji: wzorzec numerów sprzed scalenia zostawia „, 124–125” i „i 870” po odsyłaczu."""
    _wymagaj_produkcji()
    from automat import oferta_rozstrzygniecia_tekst as ort

    stary = re.compile(r"\d+(?:\s*[-–]\s*\d+|,\d+)*")  # _NUMERY z cv-match-236
    zasady = [(re.compile(w.pattern.replace(ort._NUMERY, stary.pattern), w.flags), z) for w, z in ort._ZASADY]
    monkeypatch.setattr(ort, "_ZASADY", zasady)
    monkeypatch.setattr(ort, "bez_odsylaczy_i_plikow", lambda t: t)
    nazwa = "oferta_rozstrzygniecia_tekst._bez_odwolan"
    assert pozostalosci(na_ekran(nazwa), FILTRY[nazwa].zdania(), (resztka_listy,))


def test_proba_oczysc_markdown_pada_gdy_filtr_gubi_slowo(monkeypatch):
    """Zmiana łamiąca zasadę z przeglądu: filtr Markdown wycina słowo, którego dalsza droga na ekran nie ruszy."""
    _wymagaj_produkcji()
    from automat import weryfikacja_fakty_tekst as wft

    nazwa = "weryfikacja_fakty_tekst.oczysc_markdown"
    zdania = [z for z in FILTRY[nazwa].zdania() if "Microsoft " in z.tekst]
    assert zdania, "w kopii produkcji nie ma zdań ze słowem Microsoft: wybierz inne słowo"
    oryginal = wft.oczysc_markdown
    monkeypatch.setattr(wft, "oczysc_markdown", lambda t: oryginal(t).replace("Microsoft ", ""))
    assert pozostalosci(_funkcja(nazwa), zdania, FILTRY[nazwa].wprost)


@pytest.mark.parametrize("nazwa", sorted(FILTRY))
def test_kontrola_zna_kazde_rozszerzenie_ktore_zna_filtr(nazwa):
    """Kontrola niezależna od filtra nie może znać mniej rozszerzeń niż on, bo przeoczy to, co filtr przestanie łapać."""
    rozszerzenia = rozszerzenia_filtra(nazwa)
    nieznane = sorted(r for r in rozszerzenia if not nazwa_pliku("", f"Zapis w nazwa.{r} jest."))
    assert not nieznane, f"{nazwa}: kontrola nazwa_pliku nie zna rozszerzeń {nieznane}"
    if FILTRY[nazwa].zdania is not powody_zatrzyman:  # opisy zatrzymań budują zdanie od nowa, bez wzorca plików
        assert "md" in rozszerzenia, "nie znaleziono wzorca plików filtra: popraw rozszerzenia_filtra"


def test_proba_podgladu_pada_gdy_filtr_przestaje_lapac_rozszerzenie(monkeypatch):
    """Zmiana łamiąca zasadę z przeglądu: podgląd przestaje zamieniać nazwy PNG, a próba na produkcji to widzi."""
    _wymagaj_produkcji()
    bez_png = re.compile(podglad_md._RX_PLIK.pattern.replace("{", "{{").replace("}", "}}").format(), re.I)  # kopia wzorca
    bez_png = re.compile(re.sub(r"\bpng\|", "", podglad_md.ROZSZERZENIA).join(bez_png.pattern.split(podglad_md.ROZSZERZENIA)), re.I)
    assert "png" not in bez_png.pattern
    monkeypatch.setattr(podglad_md, "_RX_PLIK", bez_png)
    assert pozostalosci(na_ekran("podglad_md._tekst"), _linie("*/jak-aplikowac.md"), (nazwa_pliku,))


@pytest.mark.parametrize(("przed", "po", "kontrola"), [
    ("Zajęcia (linia 29) trwają.", "Zajęcia (linia 29) trwają.", numer_wiersza),
    ("Portfolio (zob. :86).", "Portfolio (zob.:86).", numer_wiersza),
    ("Zgoda (9.12.2026, l.41).", "Zgoda (9.12.2026, l.41).", numer_wiersza),
    ("Zakaz stoi w bazie.", "Zakaz stoi w bazie (wiersz 431).", numer_linii),
    ("Zakaz stoi w bazie.", "Zakaz stoi w bazie, plik:83.", numer_linii),
    ("Zrzut ekranu jest w teczce.", "Zrzut ekranu zrzut-1.png jest w teczce.", nazwa_pliku),
    ("Stan trzyma baza.", "Stan trzyma stan.db i blokada.lock.", nazwa_pliku),
    ("Oferta: https://firma.example/praca/oferta.html.", "Oferta: plik.", zgubiony_adres),
    ("Zapis w `dzial/plik.md`.", "Zapis w `dzial/plik.md`.", nazwa_pliku),
    ("Pełny zapis i granice w `dzial/plik.md`.", "Pełny zapis i granice w.", urwane_zdanie),
    ("Program (zob. plik.md, „Pętla”).", "Program (, „Pętla”).", urwane_zdanie),
    ("Zapis (plik.md:3) i raport.", "Zapis.", zgubione_slowo),
    ("**Raport** gotowy.", "**Raport gotowy.", znak_markdown),
    ("1. „A” → BRAK POKRYCIA", "", zgubiony_zarzut),
])
def test_kontrola_wykrywa_blad_i_przepuszcza_poprawny_wynik(przed, po, kontrola):
    """Postacie błędów z odrzuceń cv-match-206 i 215 (zdania zmyślone)."""
    zdanie = [Zdanie("dzial/plik.md:7", przed)]
    assert pozostalosci(lambda _t: po, zdanie, (kontrola,)) == [f"dzial/plik.md:7: {kontrola.__name__}"]
    if kontrola not in (znak_markdown, zgubiony_zarzut):
        assert pozostalosci(bez_odwolan, zdanie, (kontrola,)) == []


@pytest.mark.parametrize(("przed", "po"), [
    ("Wpisać zdanie. `procesy.md:119, 124–125` |", "Wpisać zdanie. Zapis, 124–125 |"),
    ("Program (`szkolenia.md:5,9–10`).", "Program (zapisy–10)."),
    ("POTWIERDZONE (marketing-crm:59–61, 65). Uwaga", "POTWIERDZONE (marketing-crm, 65). Uwaga"),
    ("Brak (STARA:1052, 1103 i 857) w bazie.", "Brak (STARA i 857) w bazie."),
    ("Zapis (:9–10, :14; wyjątek 3c).", "Zapis (, 14; wyjątek 3c)."),
    ("Cytaty z linii 337, 459, 1172 zweryfikowane.", "Cytaty, 1172 zweryfikowane."),
    ("Zapis `a.md:83, :744 i :1155–:1157`.", "Zapisy i:1155–zapis."),
])
def test_kontrola_wykrywa_reszte_listy_odsylaczy_bez_prefiksu(przed, po):
    """Postacie z przeglądu 80f528f (zdania zmyślone): po pierwszej pozycji listy zostają dalsze numery i zakresy."""
    assert resztka_listy(przed, po)
    from automat.tekst_odsylacze import bez_odsylaczy

    assert not resztka_listy(przed, bez_odsylaczy(przed)), bez_odsylaczy(przed)


_PREFIKSY = ("plik.md:", "`dzial/plik.md:", "STARA:", "(:", "plik.md#L", "linii ", "l. ", "wiersza ", "w. ", "plik.md, linie ")
_LACZNIKI = (",", ", ", ";", "; ", " i ", " oraz ")
_MYSLNIKI = (" – ", " - ", " — ")  # przed treścią; w liście to znak zakresu
_TRESCI = (
    "15:30", "9:00–10:30", "9–10:30", "10.12.2026", "18.08", "10–12.12.2026", "2026-12-10", "12 grudnia",
    "20 lat temu", "5–10 lat", "3 lub 4 lata", "1,5 roku", "40%", "10–20 %", "50 osób", "3 osoby", "20 000 zł", "100+ klientów",
)
_FILTRY_ODSYLACZY = (
    "tekst_odsylacze.bez_odsylaczy", "tekst_odsylacze.bez_odsylaczy_i_plikow", "strona_koszyki_tekst.bez_odwolan",
    "oferta_rozstrzygniecia_tekst.tresc_bez_odwolan",
)


def _odsylacz(prefiks: str, pozycje: str) -> str:
    """Odsyłacz z domkniętym grawisem albo nawiasem."""
    return prefiks + pozycje + {"`": "`", "(": ")"}.get(prefiks[0], "")


@pytest.mark.parametrize("filtr", _FILTRY_ODSYLACZY)
@pytest.mark.parametrize("prefiks", _PREFIKSY)
def test_liczba_z_tresci_po_odsylaczu_zostaje_w_filtrze_i_w_kontroli(filtr, prefiks):
    """Godzina, data i liczba z jednostką po odsyłaczu to treść: filtr jej nie rusza, a kontrola nie bierze za resztę listy."""
    bledy = []
    for tresc in _TRESCI:
        for lacznik in _LACZNIKI + _MYSLNIKI:
            for odsylacz in (prefiks + "5", _odsylacz(prefiks, "5, 7–9")):  # treść w tym samym nawiasie i za nim
                przed = f"Dane z {odsylacz}{lacznik}{tresc}."
                po = _funkcja(filtr)(przed)
                if tresc not in po or any(k(przed, po) for k in (resztka_listy, zgubiona_liczba, numer_linii)):
                    bledy.append((przed, po))
                uszkodzone = po.replace(tresc, re.sub(r"^\d+", "", tresc))
                assert zgubiona_liczba(przed, uszkodzone), f"kontrola przepuszcza „{uszkodzone}” z „{przed}”"
    assert not bledy, bledy[:8]


@pytest.mark.parametrize("filtr", _FILTRY_ODSYLACZY)
@pytest.mark.parametrize("prefiks", _PREFIKSY)
def test_kazda_pozycja_listy_znika_a_kontrola_widzi_kazda_pozostawiona(filtr, prefiks):
    """Każda pozycja listy osobno, z odstępem i bez („,83” i „, 83”), także początek zakresu, zakres i ciąg."""
    bledy = []
    for lacznik in _LACZNIKI:
        for dalsze in ("83", "83–91", f"83{lacznik}91", f"83–91{lacznik}97"):
            przed = f"Dane z {_odsylacz(prefiks, f'80{lacznik}{dalsze}')} potwierdzone."
            po = _funkcja(filtr)(przed)
            if re.search(r"\d", po) or resztka_listy(przed, po):
                bledy.append((przed, po))
            for reszta in {f"{lacznik}{dalsze}", f"{lacznik}83", ",83", ", 83", "83", "–91" if "91" in dalsze else ",83"}:
                zepsute = f"Dane{reszta} potwierdzone."
                assert resztka_listy(przed, zepsute), f"kontrola przepuszcza „{zepsute}” z „{przed}”"
                assert resztka_listy(przed, f"Dane\n{reszta}\n potwierdzone."), "kontrola przepuszcza resztę w HTML"
    assert not bledy, bledy[:8]


@pytest.mark.parametrize("filtr", (*_FILTRY_ODSYLACZY, "podglad_md._tekst"))
def test_biblioteka_js_to_nie_plik_a_skrypt_js_tak(filtr):
    """Rozszerzenia js i sh doszły z filtra wpisów bazy: „Node.js” zostaje w zdaniu, „careers.js” obok znika."""
    tekst = "Zna Node.js, Vue.js i Next.js, a pola są w careers.js oraz gate.sh."
    po = _funkcja(filtr)(tekst)
    assert all(nazwa in po for nazwa in ("Node.js", "Vue.js", "Next.js")), po
    if "notatki.js" not in _funkcja(filtr)("Zapis w notatki.js jest."):  # filtr, który chowa same nazwy skryptów
        assert not nazwa_pliku(tekst, po), po  # wyjątek dla bibliotek nie przepuszcza skryptu obok
    assert nazwa_pliku("", "Zna Node.js, a pola są w careers.js.") and not nazwa_pliku("", "Zna Node.js i Vue.js.")


def test_kontrola_na_produkcji_widzi_numer_zostawiony_zaraz_po_przecinku():
    """Zmiana łamiąca zasadę z przeglądu f7d7028: z „.md:80,83” zostaje „,83” albo „, 83” w prawdziwych liniach."""
    _wymagaj_produkcji()
    rx = re.compile(r"(\.md:\d+),(\d+)(?![\d:.])")
    zdania = [z for z in (*linie_dokumentow(), *linie_filtrow(), *opisy_rozstrzygniec()) if rx.search(z.tekst)]
    assert zdania, "w kopii produkcji nie ma list „.md:N,N”: popraw wzorzec próby"
    filtr = na_ekran("podglad_md._tekst")
    for odstep in ("", " "):
        for z in zdania:
            numer = rx.search(z.tekst).group(2)
            assert resztka_listy(z.tekst, filtr(z.tekst) + f",{odstep}{numer}"), z.gdzie


@pytest.mark.parametrize(("tekst", "kontrola"), [
    ("Status w tabeli (tab 625, wiersz 14265) zapisany o 15:30.", numer_linii),
    ("Ta sama firma co wiersz 625/17851, rozmowa 9:00–10:30.", numer_linii),
    ("Oferta: https://firma.example/praca/oferta.html#L12 i https://firma.example:8443/a.pdf.", numer_linii),
    ("Oferta: https://firma.example/praca/oferta.html#L12 i https://firma.example:8443/a.pdf.", nazwa_pliku),
    ("Formularz przyjmuje .pdf i .docx (wersja 2.1).", urwane_zdanie),
    ("Wiersz 625/17851 i wiersz 8366, tab 625, rozmowa 9:00, 10:30 i 11:15.", resztka_listy),
    ("Doświadczenie:5 lat, start:15:30.", numer_linii),
    ("Stara baza (zapis z 18.08) mówi: 5, 20 lat temu.", resztka_listy),
])
def test_kontrola_odroznia_odsylacz_od_oferty_godziny_i_adresu(tekst, kontrola):
    assert pozostalosci(lambda t: t, [Zdanie("dzial/plik.md:7", tekst)], (kontrola,)) == []


@pytest.mark.parametrize(("przed", "po"), [
    ("Praca zdalna ponad 10 lat (baza.md l.69), firma od 2011 (l.7-9).", "Praca zdalna ponad 10 lat, firma od 2011."),
    ("Baza, linia 214: „pisze zapytania”. Linia 228 mówi to samo.", "Baza: „pisze zapytania”. Zapis mówi to samo."),
    ("Zakaz (`braki.md:126`, `:138`) i zgoda z linii 849.", "Zakaz i zgoda."),
    ("Sprzeczność: `ai.md:147` kontra `:71`.", "Sprzeczność: zapisy."),
    ("Status (tab 625, wiersz 14265) o 15:30, zob. https://firma.example/a.md:3", None),
    ("_(źródło: `baza.md`, linie 732-732)_", ""),
    ("Zmień na „X”. `procesy.md:119, 124–125`", "Zmień na „X”."),
    ("Program (`szkolenia.md:5,9–10`), ponad 1000 osób.", "Program, ponad 1000 osób."),
    ("POTWIERDZONE (marketing-crm:59–61, 65). Uwaga", "POTWIERDZONE (marketing-crm). Uwaga"),
    ("- STARA:1052, 1103, 936 i 857 też nie dotyczą adresów.", "- STARA też nie dotyczą adresów."),
    ("Cytaty z linii 337, 459, 1172 zweryfikowane; linie 653, 790, 1051 (inne).", "Cytaty zweryfikowane; zapisy (inne)."),
    ("Zdanie. 10-dzial/kampanie.md, ai.md:83, :744 i :1155–:1157.", "Zdanie. 10-dzial/kampanie.md."),  # sam plik: podgląd
    ("Doświadczenie:5 lat, start:15:30, STARA:5 – 20 lat temu.", "Doświadczenie:5 lat, start:15:30, STARA – 20 lat temu."),
    ("Stara baza :869, 18.08: zgoda, linia 5, 20 lat temu o 15:30.", "Stara baza zapis, 18.08: zgoda, 20 lat temu o 15:30."),
])
def test_odsylacze_znikaja_a_zdanie_zostaje_cale(przed, po):
    """Postacie znalezione próbą na produkcji w podglądzie dokumentów i rozstrzygnięciach (zdania zmyślone)."""
    from automat.tekst_odsylacze import bez_odsylaczy

    assert bez_odsylaczy(przed) == (przed if po is None else po)


def test_rozstrzygniecie_nazywa_plik_slowem_i_nie_pokazuje_linii():
    from automat.tekst_odsylacze import bez_odsylaczy_i_plikow

    assert bez_odsylaczy_i_plikow("Wolno wpisywać (lista w automatyzacje-ai.md); przenieś do `jak-aplikowac.md`.") == (
        "Wolno wpisywać (lista); przenieś do instrukcja aplikowania."
    )
    assert bez_odsylaczy_i_plikow("Brak potwierdzenia w bazie (deklaracje-ogolne.md).") == "Brak potwierdzenia w bazie."
    assert bez_odsylaczy_i_plikow("Cytat z [raportu filtra](/srv/dane/_filtry/r3.md:6) jest pośredni.") == (
        "Cytat z raportu filtra jest pośredni."
    )


def test_numer_porzadkowy_karty_to_nie_reszta_listy_a_prawdziwa_reszta_jest_wykryta(monkeypatch):
    """„1.” przed kartą nie jest linią 1 z odsyłacza „oferta.md:1”; numer zostawiony w opisie nadal jest błędem."""
    opis = "Baza zabrania takiego nagłówka (oferta.md:1, profil.md:5)."
    r = {"id": "weryfikacja-3", "rodzaj": "fakt", "sporna_rzecz": "Konsultant", "z_czym_sie_kloci": {"cytat_bazy": opis}}
    assert pozostalosci_ekranu_rozstrzygniecia(r) == []
    monkeypatch.setattr(oferta_rozstrzygniecia, "_opis_na_ekran", lambda _t: "Baza zabrania takiego nagłówka, 1.")
    assert "resztka_listy" in pozostalosci_ekranu_rozstrzygniecia(r)


@pytest.mark.parametrize(("przed", "po"), [
    ("Wpis do poprawki: 10-dzial/plik-ai.md:153, „Ład AI”.", "Wpis do poprawki: baza faktów, „Ład AI”."),
    ("Wpis do poprawki: 00-rdzen/profil.md, „Rola”.", "Wpis do poprawki: baza faktów, „Rola”."),
    ("Zgoda (dzial/plik.md:80, 83–91) jest w bazie.", "Zgoda jest w bazie."),
    ("Czy zakaz z linii 44 trwa?", "Czy zakaz trwa?"),
    ("Czy zakaz (l. 44 i 48) trwa?", "Czy zakaz trwa?"),
    ("Czy zakaz (raport.json#L44, 48) trwa?", "Czy zakaz trwa?"),
    (
        "Wpis w 00-rdzen/profil.md:153 wymaga zmiany. Czy zakaz (l. 44 i 48) trwa?",
        "Wpis w bazie faktów wymaga zmiany. Czy zakaz trwa?",
    ),
    ("Brak danych w config/ustawienia.toml.", "Brak danych w ustawieniach."),
    ("Rozmowa 15:30, 5 lat pracy, HR/rekrutacja?", "Rozmowa 15:30, 5 lat pracy, HR/rekrutacja?"),
])
def test_pytanie_bez_katalogow_plikow_i_numerow_linii(przed, po):
    """Postacie znalezione próbą na produkcji na ekranie pytań (zdania zmyślone)."""
    filtr = _funkcja("strona_baza_pytania._ludzki")
    assert filtr(przed) == po
    assert pozostalosci(filtr, [Zdanie("pytania.md:1", przed)], _ODSYLACZE) == []


def test_bazowe_cv_bez_odsylaczy_zachowuje_uklad_linii():
    """Postacie znalezione próbą na produkcji w zakładce „Bazowe CV” (zdania zmyślone)."""
    przed = (
        "# Rola\n\n- Raport (12.10.2026, braki.md:63). Dalej.\n  - Zgoda (12.10.2026, l.41), a uwaga z l.44 trwa.\n"
        "- Kurs (zob. dzial/kursy.md, „Pętla”) _(potw. 2026-10-23, rozmowa)_; pełny zapis w `dzial/kursy.md`."
    )
    assert bez_odnosnikow(przed) == (
        "# Rola\n\n- Raport (12.10.2026). Dalej.\n  - Zgoda (12.10.2026), a uwaga trwa.\n- Kurs („Pętla”)."
    )


@pytest.mark.parametrize(("kod", "oczekiwane"), [
    ("def oczysc_odpowiedzi(md: str) -> str:\n    return md", {"nowy.oczysc_odpowiedzi"}),
    ("def _bez_zrodel(t: str) -> list[str]:\n    return [t]", {"nowy._bez_zrodel"}),
    ("import re\n_RX = re.compile(r'\\S+\\.(?:json|md)')\ndef tresc(t):\n    return _RX.sub('', t)", {"nowy.tresc"}),
    ("import re\ndef tresc(t: str) -> str:\n    return re.sub(r'\\w+\\.md', '', t)", {"nowy.tresc"}),
    ("def usun_temat(kon, pola: dict) -> None:\n    pass", set()),
    ("def tresc(t: str) -> str:\n    return t.strip()", set()),
])
def test_spis_wykrywa_nowy_filtr(kod, oczekiwane):
    assert znajdz_filtry("nowy", kod) == oczekiwane
