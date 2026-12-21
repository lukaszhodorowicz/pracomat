"""Pliki teczki wydawane przez serwer strony: dokumenty oferty i zdjęcia ekranu z `_wysylka/<czas>-<tryb>/`.

Adresy: `teczka/<tab>/<wiersz>/<plik>` (rozszerzenia z TYPY, nazwa bez `_` i `.` na początku) oraz
`teczka/<tab>/<wiersz>/_wysylka/<katalog>/<plik>.png` (tylko obrazy z katalogu dowodu, nic innego spoza teczki).
Ścieżka z `..`, dowiązanie wychodzące z teczki albo katalog o dziwnej nazwie to 404. Zwraca (kod, typ, bajty, nagłówki).
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from automat import teczka

TYPY = {
    ".html": "text/html; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".pdf": "application/pdf",
}
# Raport ma własny skrypt zakładek; plik od modelu nie może wysłać formularza ani łączyć się z siecią.
CSP_TECZKI = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; "
    "form-action 'none'; base-uri 'none'; sandbox allow-scripts"
)
# PDF otwiera wbudowana przeglądarka Chrome i Safari; nagłówek z `sandbox` ją blokuje. PDF nie jest dokumentem ze
# skryptami strony, więc dostaje politykę bez `sandbox` (nadal bez formularzy i bez zmiany adresu bazowego).
CSP_PDF = "form-action 'none'; base-uri 'none'"
# Zdjęcie otwarte w karcie przeglądarka pokazuje we własnej stronie obrazu (wbudowane style i sam obraz z tego adresu);
# bez `img-src 'self'` i `style-src 'unsafe-inline'` konsola sypie błędami zabezpieczeń. Skryptów nadal brak.
CSP_OBRAZU = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
KATALOG_DOWODU = re.compile(r"^\d{8}-\d{6}-[a-z]+$")
NAZWA_OBRAZU = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.png$")
BRAK = (404, "text/plain; charset=utf-8", "nie ma takiego pliku".encode(), {})


def _odpowiedz(plik: Path, typ: str, csp: str, pobierz: bool = False) -> tuple:
    """Długość treści (`Content-Length`) dokłada serwer przy wysyłce, raz dla każdej odpowiedzi."""
    dane = plik.read_bytes()
    naglowki = {"Content-Security-Policy": csp}
    if pobierz:
        naglowki["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(plik.name)}"
    # PDF ma się otworzyć w karcie przeglądarki, nie pobrać; nazwa zapisana tak, by znosiła polskie litery
    elif typ == TYPY[".pdf"]:
        naglowki["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(plik.name)}"
    return 200, typ, dane, naglowki


def _w_teczce(kat: Path, plik: Path) -> bool:
    """Prawda, gdy plik (po rozwiązaniu dowiązań) leży wewnątrz teczki i jest zwykłym plikiem."""
    try:
        return plik.resolve().is_relative_to(kat.resolve()) and plik.resolve().is_file()
    except OSError:
        return False


def dokument_teczki(kat: Path, nazwa: object) -> Path | None:
    if not isinstance(nazwa, str) or nazwa.startswith((".", "_")):
        return None
    if any(znak in nazwa for znak in ("..", "/", "\\", "\x00")):
        return None
    plik = kat / nazwa
    return plik if _w_teczce(kat, plik) and plik.resolve().parent == kat.resolve() else None


def plik_teczki(wyniki: str | Path, seg: list, pobierz: bool = False, *, teczki: dict | None = None) -> tuple:
    """Odpowiedź dla `seg` (segmenty po `teczka/`): dokument teczki, zdjęcie dowodu albo 404.

    `pobierz`: dokument jako załącznik do zapisania (link „Pobierz” przy podglądzie pliku `.md`).
    """
    if len(seg) < 3 or not seg[0].isdigit() or not seg[1].isdigit():
        return BRAK
    klucz = (int(seg[0]), int(seg[1]))
    kat = teczka.znajdz(Path(wyniki).expanduser(), *klucz) if teczki is None else teczki.get(klucz)
    if not kat:
        return BRAK
    reszta = seg[2:]
    if len(reszta) == 1:
        nazwa = reszta[0]
        typ = TYPY.get(Path(nazwa).suffix.lower())
        plik = dokument_teczki(kat, nazwa) if typ else None
        return (
            _odpowiedz(plik, typ, CSP_PDF if typ == TYPY[".pdf"] else CSP_TECZKI, pobierz)
            if plik else BRAK
        )
    if (
        len(reszta) == 3
        and reszta[0] == "_wysylka"
        and KATALOG_DOWODU.match(reszta[1])
        and NAZWA_OBRAZU.match(reszta[2])
        and ".." not in reszta[2]
    ):
        plik = kat / "_wysylka" / reszta[1] / reszta[2]
        return (
            _odpowiedz(plik, "image/png", CSP_OBRAZU) if _w_teczce(kat, plik) else BRAK
        )
    if (
        len(reszta) == 2
        and reszta[0] == "_zwiad"
        and NAZWA_OBRAZU.match(reszta[1])
        and ".." not in reszta[1]
    ):
        plik = kat / "_zwiad" / reszta[1]
        return (
            _odpowiedz(plik, "image/png", CSP_OBRAZU) if _w_teczce(kat, plik) else BRAK
        )
    return BRAK
