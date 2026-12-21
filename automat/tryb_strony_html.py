"""Izolacja treści pojedynczego ogłoszenia z HTML strony pracodawcy.

Wyłącznie techniczne rozpoznawanie znaczników HTML: wycina menu, nagłówek, stopkę, filtry, panele boczne
i sekcje innych ofert. Gdy strona ma kilka wpisów `<article>`, liczy się tylko wpis z tytułem tej oferty; gdy
żaden albo kilka pasuje, bierze treść poza wpisami (bez obcych ogłoszeń), a nie całą stronę ani pierwszy wpis.
Pustość strony (`strona_pusta`) ocenia po treści ogłoszenia zostałej po izolacji: nakładka o nieobsługiwanej
przeglądarce, elementy ukryte, nagłówek dokumentu i same znaki treścią ogłoszenia nie są.
"""

from __future__ import annotations

import html as html_mod
import re
from html.parser import HTMLParser

from automat import dopasowanie_kanalu as dop
from automat.tryb_strony_json import pasuje_tytul
from odsiew.wzorce import RX_REKOMENDACJE

_RX_INNE_SEKCJE = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?(?:inne\s+oferty|podobne\s+oferty|więcej\s+ofert|wiecej\s+ofert"
    r"|other\s+(?:jobs|openings|positions|roles)|similar\s+(?:jobs|offers|positions|roles)"
    r"|related\s+(?:jobs|offers|positions|roles)|more\s+(?:jobs|openings|positions|roles)"
    r"|open\s+positions|recommended\s+(?:jobs|offers))[ \t]*:?[ \t]*$"
)
_POMIN_TAGI = frozenset({
    "script", "style", "noscript", "template", "svg", "nav", "header", "footer", "aside", "menu", "select", "iframe", "dialog",
})
_POMIN_ROLE = frozenset({"navigation", "banner", "contentinfo", "complementary", "search"})
_RX_KLASA_SZUM = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|menu|header|footer|cookie|consent|sidebar|similar|related|recommended"
    r"|other[-_]?jobs?|more[-_]?jobs?|job[-_]?card|open[-_]?positions?|other[-_]?openings?)(?:$|[\s_-])",
    re.I,
)
_BLOKI = frozenset({"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "section", "article", "dd", "dt"})
_PUSTE = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
MIN_SLOW_OGLOSZENIA = 10  # tyle słów treści po izolacji to ogłoszenie także bez rozpoznanego tytułu oferty
MIN_SLOW_ZDANIA = 3  # tytuł oferty i choć jedno krótkie zdanie to już ogłoszenie
# Techniczny szum strony bez przeglądarki: komunikaty o nieobsługiwanej przeglądarce i wyłączonym JavaScripcie.
_RX_NAKLADKA = re.compile(
    r"(?i)\b(?:un)?supported\s+browser|\bbrowser\s+is\s+(?:not\s+supported|out\s+of\s+date|outdated)"
    r"|\b(?:update|upgrade)\s+your\s+browser|\bdownload\s+(?:mozilla\s+|google\s+|microsoft\s+)?"
    r"(?:firefox|chrome|edge|safari|opera|internet\s+explorer)\b|\b(?:enable|requires?|without|turn\s+on)\s+javascript"
    r"|\bjavascript\s+(?:is\s+)?(?:required|disabled|not\s+enabled)|\bwłącz\s+(?:obsługę\s+)?javascript"
    r"|\bprzeglądark\w*\s+nie\s+jest\s+(?:obsługiwana|wspierana)|\bnieobsługiwan\w+\s+przeglądark"
)
_RX_STYL_UKRYTY = re.compile(r"(?i)(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)")
WIERSZE_NAGLOWKA = 4  # pierwsze wiersze wpisu, w których szukamy tytułu oferty


class _IzolatorOgloszenia(HTMLParser):
    """Zbiera tekst poza szumem: osobno wpisy `<article>`, treść `<main>` poza wpisami i resztę strony."""

    def __init__(self, tylko_widoczne: bool = False):
        super().__init__()
        self._tylko_widoczne = tylko_widoczne  # bez `<head>` i elementów ukrytych (ocena pustości strony)
        self._pomin = 0
        self._stos: list[tuple[str, bool]] = []
        self._w_main = 0
        self._w_art = 0
        self._art_buf: list[str] = []
        self.byl_main = False
        self.artykuly: list[str] = []
        self.main_poza: list[str] = []
        self.body_poza: list[str] = []

    def _szum(self, tag: str, attr: dict[str, str]) -> bool:
        if tag in _POMIN_TAGI or (attr.get("role") or "").strip().lower() in _POMIN_ROLE:
            return True
        if self._tylko_widoczne and (
            tag == "head" or "hidden" in attr or (attr.get("aria-hidden") or "").strip().lower() == "true"
            or _RX_STYL_UKRYTY.search(attr.get("style") or "")
        ):
            return True
        klasy = f"{attr.get('id') or ''} {attr.get('class') or ''}"
        return bool(klasy.strip() and _RX_KLASA_SZUM.search(klasy))

    def _dopisz(self, s: str) -> None:
        if self._w_art:
            self._art_buf.append(s)
            return
        if self._w_main:
            self.main_poza.append(s)
        self.body_poza.append(s)

    def handle_starttag(self, tag: str, attrs):
        tag, attr = tag.lower(), dict(attrs)
        ukryty = self._pomin > 0 or self._szum(tag, attr)
        if tag not in _PUSTE:
            self._stos.append((tag, ukryty))
            if ukryty:
                self._pomin += 1
        if self._pomin:
            return
        if tag == "main":
            self._w_main += 1
            self.byl_main = True
        elif tag == "article":
            if self._w_art == 0:
                self._art_buf = []
            self._w_art += 1
        if tag in _BLOKI:
            self._dopisz("\n")

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if not self._pomin:
            if tag in _BLOKI:
                self._dopisz("\n")
            if tag == "main" and self._w_main:
                self._w_main -= 1
            elif tag == "article" and self._w_art:
                self._w_art -= 1
                if self._w_art == 0 and (t := normalizuj_wiersze("".join(self._art_buf))):
                    self.artykuly.append(t)
        if any(t == tag for t, _ in self._stos):
            while self._stos:  # niedomknięte znaczniki wewnątrz zamykanego też się kończą
                t, liczony = self._stos.pop()
                self._pomin -= int(liczony)
                if t == tag:
                    break

    def handle_data(self, data: str):
        if not self._pomin:
            self._dopisz(data)


def normalizuj_wiersze(tekst: str) -> str:
    """Czyści białe znaki i encje HTML z zachowaniem podziału na wiersze."""
    wiersze = [re.sub(r"[ \t\r\f\v]+", " ", w).strip() for w in html_mod.unescape(tekst or "").splitlines()]
    return "\n".join(w for w in wiersze if w)


def utnij_inne_oferty(tekst: str) -> str:
    """Ucina sekcje z innymi/podobnymi ofertami na końcu treści."""
    t = normalizuj_wiersze(tekst)
    for rx in (RX_REKOMENDACJE, _RX_INNE_SEKCJE):
        if m := rx.search(t):
            t = t[: m.start()].strip()
    return t


def _parsuj(kod_html: str, tylko_widoczne: bool = False) -> _IzolatorOgloszenia:
    p = _IzolatorOgloszenia(tylko_widoczne)
    p.feed(kod_html or "")
    p.close()
    return p


def _slowa(tekst: str) -> list[str]:
    return [w for w in dop.slowa(tekst) if len(w) > 1]


def ma_tresc_ogloszenia(tekst: str, tytuly=()) -> bool:
    """Czy tekst po izolacji to treść ogłoszenia: dość słów albo tytuł oferty i choć jedno zdanie (bez nakładek)."""
    wiersze = [w for w in normalizuj_wiersze(tekst).splitlines() if not _RX_NAKLADKA.search(w)]
    slowa = _slowa(" ".join(wiersze))
    if len(slowa) >= MIN_SLOW_OGLOSZENIA:
        return True
    for t in tytuly or ():
        cel = set(_slowa(t))
        if cel and pasuje_tytul(" ".join(wiersze), (t,)) and len([w for w in slowa if w not in cel]) >= MIN_SLOW_ZDANIA:
            return True
    return False


def strona_pusta(kod_html: str, tytuly=()) -> bool:
    """Czy strona bez przeglądarki nie ma treści tego ogłoszenia (pusta aplikacja JS, sama nakładka, brak HTML).

    Liczy się widoczna treść po izolacji; słowa spoza ogłoszenia strony nie wypełniają. Opis schowany w danych
    strony też nie: aplikacja JS pokazuje obok niego pola (np. rodzaj miejsca pracy), których w danych brak."""
    if not (kod_html or "").strip():
        return True
    if isinstance(tytuly, str):
        tytuly = (tytuly,) if tytuly else ()
    return not ma_tresc_ogloszenia(wyizoluj_tekst_html(kod_html, tytuly, tylko_widoczne=True), tytuly)


def _naglowek(wpis: str) -> str:
    return " ".join(wpis.splitlines()[:WIERSZE_NAGLOWKA])


def wyizoluj_tekst_html(kod_html: str, tytuly=(), *, tylko_widoczne: bool = False) -> str:
    """Tekst tego ogłoszenia bez nawigacji, stopki i innych ofert; przy niejasnym wpisie bez obcych wpisów."""
    if not kod_html:
        return ""
    if isinstance(tytuly, str):
        tytuly = (tytuly,) if tytuly else ()
    p = _parsuj(kod_html, tylko_widoczne)
    if p.artykuly:
        if tytuly:
            pasujace = [a for a in p.artykuly if pasuje_tytul(_naglowek(a), tytuly)]
        else:
            pasujace = p.artykuly if len(p.artykuly) == 1 else []
        if len(pasujace) == 1:
            return utnij_inne_oferty(pasujace[0]).strip()  # krótki wpis też jest treścią tego ogłoszenia
        if len(pasujace) > 1:
            return ""
    baza = p.main_poza if p.byl_main else p.body_poza
    return utnij_inne_oferty("".join(baza)).strip()


def wyczysc_surowe(dane):
    """Zwraca kopię bez wewnętrznego pola `_html` (do bezpiecznego zapisu JSON w teczce i śladach)."""
    if isinstance(dane, dict):
        return {k: wyczysc_surowe(v) for k, v in dane.items() if k != "_html"}
    if isinstance(dane, list):
        return [wyczysc_surowe(x) for x in dane]
    return dane
