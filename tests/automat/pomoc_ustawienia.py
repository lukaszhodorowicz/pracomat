"""Pomoc testów ekranu ustawień: kopia wzorów konfiguracji w katalogu tymczasowym (nigdy pliki właściciela) i atrapa magazynu.

Kopia ma ważny token strony, ścieżki do katalogu testu i wielowierszowe listy tam, gdzie wzory mają je w jednej linii.
Wzór nie ma list wyszukiwania (układa je rozmowa „Czego szukasz”), więc kopia dostaje zmyślone listy jak po tej rozmowie
(`wypelnij_szukanie`). Zmienne środowiska wskazujące prawdziwe pliki (modele, wysyłka na Macu) są na czas testu wyłączone.
"""

import os
import re
import shutil
from html.parser import HTMLParser
import sys
from pathlib import Path
from unittest import mock

KORZEN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KORZEN))

TOKEN = "tokenustawien0123456789abcdef"
WZORY = KORZEN / "config" / "przyklad"
ZMIENNE = (
    "CV_MATCH_MODELE",
    "CV_MATCH_MAC_CONFIG",
    "CV_MATCH_CONFIG",
    "CV_CZUJKA_CONFIG",
    "CV_MATCH_ODSIEW",
)


def izoluj_srodowisko(test) -> None:
    """Na czas testu usuwa zmienne środowiska wskazujące prawdziwe pliki konfiguracji (przywraca po teście)."""
    p = mock.patch.dict(os.environ)
    p.start()
    test.addCleanup(p.stop)
    for z in ZMIENNE:
        os.environ.pop(z, None)


def kopia_wzorow(katalog: Path) -> Path:
    """Kopiuje 7 wzorów do `katalog` i zwraca ścieżkę automat.toml gotowego do `konfiguracja.wczytaj`."""
    katalog = Path(katalog)
    for f in WZORY.glob("*.toml"):
        shutil.copy(f, katalog / f.name)
    a = katalog / "automat.toml"
    t = a.read_text(encoding="utf-8")
    t = t.replace("ZMIEN-NA-LOSOWY-CIAG", TOKEN)
    t = t.replace("port = 8898", "port = 0")  # system wybiera wolny port; 8898 może zajmować prawdziwy panel
    t = t.replace('wyniki = "/sciezka/do/wyniki"', f'wyniki = "{katalog / "wyniki"}"')
    t = t.replace(
        'stan_db = "/sciezka/do/stan.db"', f'stan_db = "{katalog / "stan.db"}"'
    )
    t = t.replace(
        '# kandydat = "/sciezka/do/kandydat.toml" # opcjonalny; brak = pola deklaracji idą do pytania.md, a list nie ma stopki',
        f'kandydat = "{katalog / "kandydat.toml"}"',
    )
    assert f'kandydat = "{katalog / "kandydat.toml"}"' in t, (
        "wzór automat.toml zmienił się: popraw kopia_wzorow"
    )
    t = t.replace(
        'auto_odrzut_powody = ["rola wygasła"]',
        'auto_odrzut_powody = ["rola wygasła"]\npowody_odrzutu = [\n  "za nisko płatne",\n  "nie ta branża",\n]  # własna lista',
    )
    a.write_text(t, encoding="utf-8")
    (katalog / "wyniki").mkdir(exist_ok=True)
    wypelnij_szukanie(katalog)
    return a


GRUPY_LINKEDIN = {
    "wdrozenia": ["Specjalista ds. wdrożeń", "Konsultant wdrożeniowy"],
    "szkoleniowe": ["Trener", "Specjalista ds. szkoleń"],
    "marketing": ["Specjalista ds. marketingu"],
}
FRAZY = ["specjalista ds. wdrożeń", "trener", "marketing"]
STANOWISKA = ["Specjalista ds. marketingu", "Specjalista ds. e-mail marketingu"]


def _lista(wartosci) -> str:
    return "[" + ", ".join(f'"{w}"' for w in wartosci) + "]"


def wypelnij_szukanie(katalog: Path, stanowiska=True) -> None:
    """Wpisuje do czujka.toml (i kandydat.toml) w `katalog` zmyślone listy, jakie zostawia zapisana rozmowa „Czego szukasz”."""
    c = Path(katalog) / "czujka.toml"
    t = c.read_text(encoding="utf-8")
    grupy = "".join(f"{n} = [\n" + "".join(f'    "{f}",\n' for f in fr) + "  ]\n" for n, fr in GRUPY_LINKEDIN.items())
    for stare, nowe in (
        ("\nfrazy = []", f"\nfrazy = {_lista(FRAZY)}"),
        ("\nkolejnosc = []", f"\nkolejnosc = {_lista(GRUPY_LINKEDIN)}"),
        ("[portale.linkedin.grupy]\n", f"[portale.linkedin.grupy]\n{grupy}"),
    ):
        assert stare in t, f"wzór czujka.toml zmienił się: popraw wypelnij_szukanie ({stare!r})"
        t = t.replace(stare, nowe)
    c.write_text(t, encoding="utf-8")
    k = Path(katalog) / "kandydat.toml"
    if stanowiska and k.exists():
        k.write_text(k.read_text(encoding="utf-8").replace("\nstanowiska = []", f"\nstanowiska = {_lista(STANOWISKA)}"), encoding="utf-8")


class AtrapaMagazynu:
    """Serwer ustawień nie zapisuje do magazynu ofert; atrapa wystarcza do zbudowania serwera."""

    def ustaw_status(self, *a):  # pragma: no cover
        raise AssertionError("ustawienia nie powinny pisać do magazynu ofert")


class _Formularz(HTMLParser):
    """Zbiera pola formularza tak, jak wysłałaby je przeglądarka po kliknięciu „Zapisz” bez zmian."""

    def __init__(self):
        super().__init__()
        self.pola: dict = {}
        self._tekst = None  # nazwa otwartego textarea
        self._select = None  # (nazwa, pierwsza, wybrana)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        n = a.get("name")
        if tag == "input" and n and a.get("type") in ("hidden", "text", "password", "number", None):
            self.pola.setdefault(n, []).append(a.get("value", ""))
        elif tag == "input" and n and a.get("type") in ("checkbox", "radio") and "checked" in a:
            self.pola.setdefault(n, []).append(a.get("value", "on"))
        elif tag == "textarea" and n:
            self._tekst = n
            self.pola.setdefault(n, []).append("")
        elif tag == "select" and n:
            self._select = [n, None, None]
        elif tag == "option" and self._select:
            w = a.get("value", "")
            self._select[1] = w if self._select[1] is None else self._select[1]
            if "selected" in a:
                self._select[2] = w

    def handle_endtag(self, tag):
        if tag == "textarea":
            self._tekst = None
        elif tag == "select" and self._select:
            n, pierwsza, wybrana = self._select
            self.pola.setdefault(n, []).append(wybrana if wybrana is not None else pierwsza or "")
            self._select = None

    def handle_data(self, data):
        if self._tekst:
            self.pola[self._tekst][-1] += data


def pola_formularza(html: str, akcja: str = "") -> dict:
    """Pola formularza ustawień z HTML-a strony: {nazwa: [wartości]} gotowe do wysłania POST-em."""
    if akcja:
        # Przycisk „Odśwież podziały teraz” słownika portali ma osobny mały formularz pod tym samym adresem: pomijamy go.
        wzor = rf'<form\b(?![^>]*ust-slownik-form)[^>]*action="{re.escape(akcja)}"[^>]*>(.*?)</form>'
        formularz = re.search(wzor, html, re.S)
        assert formularz is not None, f"Brak formularza {akcja}"
        html = formularz.group(1)
    f = _Formularz()
    f.feed(html)
    return f.pola
