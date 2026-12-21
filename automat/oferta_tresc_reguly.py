"""Reguły rozpoznawania nagłówków sekcji i bezpiecznej normalizacji HTML ogłoszeń.

Listy nagłówków i skrótów wczytywane są z pliku danych `oferta_tresc_naglowki.toml`
(decyzja D-2026-12-01-01: żadne słowo nagłówka nie jest wpisane na sztywno w kodzie).
"""

from __future__ import annotations

import html as html_mod
import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DOMYSLNE_DANE = Path(__file__).parent / "oferta_tresc_naglowki.toml"
ZNACZNIK_H = "\x02H\x03"
ZNACZNIK_LI = "\x02L\x03"

_DUZE = r"A-ZĄĆĘŁŃÓŚŹŻ"
_MALE = r"a-ząćęłńóśźż"
_DEKOR = r"[🟦🔹🔸▪▫▸►📌🔥🚀✅💼🏢💰📍]\s*"
RX_DEKOR_POCZ = re.compile(rf"^(?:{_DEKOR})+")
RX_ENCJA = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);")

RX_HTML_BLOK = re.compile(r"</(?:p|li|h[1-6]|ul|ol|div)>|<br\s*/?>", re.I)
RX_HTML_H = re.compile(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]>", re.I | re.S)
RX_HTML_STRONG_H = re.compile(
    r"<p\b[^>]*>\s*(?:&nbsp;|\s)*<(?:strong|b)\b[^>]*>(.*?)</(?:strong|b)>\s*</p>",
    re.I | re.S,
)
RX_HTML_LI = re.compile(r"<li\b[^>]*>(.*?)</li>", re.I | re.S)
RX_HTML_BR = re.compile(r"<br\s*/?>", re.I)
RX_HTML_BLOK_KONIEC = re.compile(r"</(?:p|div|ul|ol|section|article|tr)>", re.I)
RX_HTML_BEZPIECZNY_TAG = re.compile(
    r"</?(?:p|div|span|strong|b|em|i|u|ul|ol|li|a|section|article|hr|h[1-6]|table|tbody|tr|td|th)\b[^>]*>",
    re.I,
)
RX_WIELKIE_LITERY = re.compile(rf"^[{_DUZE}0-9\s&/+,’'\-–—?!()]+$")


@dataclass(frozen=True)
class Reguly:
    """Skompilowane wzorce zbudowane wyłącznie z pliku danych TOML."""

    rx_sekcja_dwukropek: re.Pattern[str]
    rx_meta_dwukropek: re.Pattern[str]
    rx_bez_dwukropka_po_zdaniu: re.Pattern[str]
    rx_bez_dwukropka_po_spacji: re.Pattern[str]
    samodzielne_naglowki: frozenset[str]
    skroty: frozenset[str]


def _klucz_naglowka(tekst: str) -> str:
    return " ".join(tekst.replace("’", "'").split()).rstrip(":").strip().casefold()


def _odkoduj_encje(tekst: str) -> str:
    """Dekoduje encje HTML bez dopuszczania wewnętrznych znaków sterujących."""
    if "&" not in tekst:
        return tekst
    return RX_ENCJA.sub(
        lambda m: html_mod.unescape(m.group(0)).replace("\x02", "").replace("\x03", ""),
        tekst,
    )


def _wzorzec_frazy(fraza: str, bez_wielkosci_po_pierwszej: bool = False) -> str:
    czesci = [re.escape(c) for c in fraza.split("'")]
    if bez_wielkosci_po_pierwszej and fraza:
        pierwszy = re.escape(fraza[0])
        reszta = "['’]".join(re.escape(c) for c in fraza[1:].split("'"))
        return rf"{pierwszy}(?i:{reszta})"
    return "['’]".join(czesci)


def _rozwin_warianty(frazy: list[str], dwuznaczne: bool) -> list[tuple[str, bool]]:
    wynik: list[tuple[str, bool]] = []
    for f in frazy:
        for wariant in (f, f.upper()):
            if wariant:
                wynik.append((wariant, dwuznaczne))
    return wynik


@lru_cache(maxsize=8)
def wczytaj_reguly(sciezka: Path | str | None = None) -> Reguly:
    """Wczytuje plik TOML z nagłówkami i kompiluje wzorce wyrażeń regularnych."""
    plik = Path(sciezka) if sciezka is not None else DOMYSLNE_DANE
    with open(plik, "rb") as f:
        dane = tomllib.load(f)

    sek_dw = sorted(dane.get("sekcje_z_dwukropkiem", []), key=len, reverse=True)
    meta_dw = sorted(dane.get("metadane_z_dwukropkiem", []), key=len, reverse=True)

    # Sortowanie od najdłuższych gwarantuje, że dłuższy nagłówek wygrywa z krótszym podciągiem.
    pary_bez: dict[str, bool] = {}
    for fraza, dw in _rozwin_warianty(dane.get("sekcje_bez_dwukropka", []), False):
        pary_bez.setdefault(fraza, dw)
    for fraza, dw in _rozwin_warianty(dane.get("sekcje_bez_dwukropka_dwuznaczne", []), True):
        pary_bez.setdefault(fraza, dw)
    posortowane = sorted(pary_bez.items(), key=lambda x: len(x[0]), reverse=True)

    galezie_zdanie = [
        f"{_wzorzec_frazy(h)}(?={'\\s+[' + _DUZE + '0-9•●▪→\\-*]' if dw else '\\s+\\S'})"
        for h, dw in posortowane
    ]
    galezie_spacja = [
        f"{_wzorzec_frazy(h)}(?={'\\s+[0-9•●▪→]' if dw else '\\s+[' + _DUZE + '0-9•●▪→\\-*]'})"
        for h, dw in posortowane
    ]

    war_sek = "|".join(_wzorzec_frazy(h, True) for h in sek_dw)
    war_meta = "|".join(_wzorzec_frazy(h, True) for h in meta_dw)
    samodzielne = frozenset(
        k
        for klucz in ("sekcje_z_dwukropkiem", "sekcje_bez_dwukropka", "sekcje_bez_dwukropka_dwuznaczne")
        for fraza in dane.get(klucz, [])
        if (k := _klucz_naglowka(fraza))
    )

    return Reguly(
        rx_sekcja_dwukropek=re.compile(
            rf"(?P<przed>^|(?<=\s)|(?<=[{_MALE}{_DUZE}0-9)\]]\s)|(?<=[^\s\w]))"
            rf"(?P<dekor>{_DEKOR})?(?P<hdr>(?:{war_sek}))\s*:"
        ),
        rx_meta_dwukropek=re.compile(
            rf"(?P<sep>(?<=\S)\s+|(?<=[^\s\w]))(?P<dekor>{_DEKOR})?(?P<hdr>(?:{war_meta})\s*:)"
        ),
        rx_bez_dwukropka_po_zdaniu=re.compile(
            rf"(?:\A[ \t]*|(?<=\n)[ \t]*|(?<=[.!?])\s+)(?P<dekor>{_DEKOR})?(?P<hdr>{'|'.join(galezie_zdanie)})"
        ),
        rx_bez_dwukropka_po_spacji=re.compile(
            rf"(?<=\S)\s+(?P<dekor>{_DEKOR})?(?P<hdr>{'|'.join(galezie_spacja)})"
        ),
        samodzielne_naglowki=samodzielne,
        skroty=frozenset(s.casefold() for s in dane.get("skroty", [])),
    )


def _oczyszczony_fragment_html(fragment: str) -> str:
    bez = RX_HTML_BEZPIECZNY_TAG.sub(" ", fragment)
    return " ".join(_odkoduj_encje(bez).replace("\u00a0", " ").split()).strip()


def normalizuj_wejscie(tekst: str) -> str:
    """Usuwa znaki sterujące, dekoduje encje i zamienia bezpieczne tagi HTML na układ tekstu."""
    s = tekst.replace("\x02", "").replace("\x03", "").replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    if not RX_HTML_BLOK.search(s):
        return _odkoduj_encje(s).replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")

    def _zamien_h(m: re.Match[str]) -> str:
        t = _oczyszczony_fragment_html(m.group(1)).rstrip(":").strip()
        return f"\n\n{ZNACZNIK_H}{t}\n\n" if t else "\n\n"

    def _zamien_strong_h(m: re.Match[str]) -> str:
        t = _oczyszczony_fragment_html(m.group(1))
        if 2 <= len(t) <= 80 and not t.endswith((".", ",", ";")):
            return f"\n\n{ZNACZNIK_H}{t.rstrip(':').strip()}\n\n"
        return f"\n\n{t}\n\n"

    def _zamien_li(m: re.Match[str]) -> str:
        t = _oczyszczony_fragment_html(m.group(1))
        return f"\n{ZNACZNIK_LI}{t}\n" if t else "\n"

    s = RX_HTML_H.sub(_zamien_h, s)
    s = RX_HTML_STRONG_H.sub(_zamien_strong_h, s)
    s = RX_HTML_LI.sub(_zamien_li, s)
    s = RX_HTML_BR.sub("\n", s)
    s = RX_HTML_BLOK_KONIEC.sub("\n\n", s)
    s = RX_HTML_BEZPIECZNY_TAG.sub("", s)
    s = _odkoduj_encje(s)
    return s.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")


def _samodzielny_naglowek(linia: str, reg: Reguly) -> str | None:
    """Zwraca oczyszczony tytuł, gdy cała linia (po odcięciu dekoracji i `:`) jest znaną frazą z TOML."""
    bez_dekor = RX_DEKOR_POCZ.sub("", linia.strip()).strip()
    tytul = " ".join(bez_dekor.split()).rstrip(":").strip()
    if not tytul:
        return None
    klucz = _klucz_naglowka(tytul)
    if klucz in reg.samodzielne_naglowki or klucz.rstrip("?").strip() in reg.samodzielne_naglowki:
        return tytul
    return None


def _rozbij_linie_naglowkow(linia: str, reg: Reguly) -> str:
    if not linia.strip() or linia.startswith((ZNACZNIK_H, ZNACZNIK_LI)):
        return linia
    sam = _samodzielny_naglowek(linia, reg)
    if sam is not None:
        return f"\n\n{ZNACZNIK_H}{sam}\n\n"
    if czy_naglowek_wielkimi(linia):
        tytul = " ".join(RX_DEKOR_POCZ.sub("", linia.strip()).split()).rstrip(":").strip()
        return f"\n\n{ZNACZNIK_H}{tytul}\n\n"
    s = reg.rx_meta_dwukropek.sub(
        lambda m: "\n\n" + (m.group("dekor") or "") + m.group("hdr"),
        linia,
    )
    czesci = []
    for sub in s.split("\n\n"):
        sub = reg.rx_sekcja_dwukropek.sub(
            lambda m: f"\n\n{ZNACZNIK_H}{m.group('hdr').strip()}\n\n",
            sub,
        )
        czesci.append(sub)
    tekst = "\n\n".join(czesci)

    for rx in (
        reg.rx_bez_dwukropka_po_zdaniu,
        reg.rx_bez_dwukropka_po_spacji,
        reg.rx_bez_dwukropka_po_zdaniu,
    ):
        wynik = []
        for kawalek in tekst.split("\n\n"):
            k = kawalek.strip()
            if not k or k.startswith((ZNACZNIK_H, ZNACZNIK_LI)):
                wynik.append(k)
            else:
                wynik.append(rx.sub(lambda m: f"\n\n{ZNACZNIK_H}{m.group('hdr').strip()}\n\n", k))
        tekst = "\n\n".join(c for c in wynik if c)
    koncowe = []
    for kawalek in tekst.split("\n\n"):
        k = kawalek.strip()
        if not k:
            continue
        if not k.startswith((ZNACZNIK_H, ZNACZNIK_LI)) and (sam_k := _samodzielny_naglowek(k, reg)) is not None:
            koncowe.append(f"{ZNACZNIK_H}{sam_k}")
        else:
            koncowe.append(k)
    return "\n\n".join(koncowe)


def rozbij_naglowki(tekst: str, reg: Reguly) -> str:
    """Wstawia znaczniki nagłówków sekcji i podziały przed metadanymi."""
    return "\n".join(_rozbij_linie_naglowkow(linia, reg) for linia in tekst.split("\n"))


def czy_naglowek_wielkimi(linia: str) -> bool:
    """Samodzielna krótka linia zapisana WIELKIMI LITERAMI (bez krótkich skrótów typu SQL/AWS/REST)."""
    bez_dekor = RX_DEKOR_POCZ.sub("", linia.strip()).strip()
    ma_dwukropek = bez_dekor.endswith(":")
    s = bez_dekor.rstrip(":").strip()
    if not (3 <= len(s) <= 65) or not s[0].isupper() or s.endswith((".", ",", ";")):
        return False
    litery = [c for c in s if c.isalpha()]
    cyfry = [c for c in s if c.isdigit()]
    if not litery or len(litery) <= len(cyfry) or not all(c.isupper() for c in litery):
        return False
    if not RX_WIELKIE_LITERY.fullmatch(s):
        return False
    if ma_dwukropek:
        return len(litery) >= 3
    slowa = [w for w in s.split() if any(c.isalpha() for c in w)]
    return (len(slowa) >= 2 and len(litery) >= 5) or len(litery) >= 7
