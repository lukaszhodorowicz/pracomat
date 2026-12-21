"""Treść ogłoszenia i oceny „Dlaczego pasuje”: surowy tekst zamieniony na bezpieczny, czytelny HTML.

Dopiski automatu od „[DOCIĄGNIĘTE” w górę są ucinane w `czysty`/`tresc` (to notatki odsiewu, nie treść ogłoszenia).
Reguły nagłówków sekcji, punktów i podziału długich akapitów leżą w `oferta_tresc_reguly.py` i pliku danych
`oferta_tresc_naglowki.toml`. Wynik to wyłącznie `<h3>`, `<ul><li>` i `<p>`, a każdy znak tekstu przechodzi przez `escape`.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from automat import oferta_tresc_punkty as pkt
from automat import oferta_tresc_reguly as reg

DOPISEK = "[DOCIĄGNIĘTE"
PUSTO = "Treść tego ogłoszenia nie została pobrana."


def czysty(opis: str | None) -> str:
    """Tekst ogłoszenia bez dopisków automatu i bez pustych brzegów."""
    tekst = str(opis or "")
    if DOPISEK in tekst:
        tekst = tekst[: tekst.index(DOPISEK)]
    return tekst.strip()


def _bloki(tekst: str, zasady: reg.Reguly) -> list[tuple[str, str | list[str]]]:
    """Zamienia znormalizowany tekst ze znacznikami na listę krotek (`h3`|`ul`|`p`, zawartość)."""
    wynik: list[tuple[str, str | list[str]]] = []
    lista_buf: list[str] = []

    def _zamknij_liste() -> None:
        if lista_buf:
            wynik.append(("ul", list(lista_buf)))
            lista_buf.clear()

    for blok in re.split(r"\n\s*\n", tekst):
        if not blok.strip():
            continue
        _zamknij_liste()
        for surowa in blok.splitlines():
            linia = surowa.strip()
            if not linia:
                continue
            if linia.startswith(reg.ZNACZNIK_H):
                _zamknij_liste()
                tytul = linia[len(reg.ZNACZNIK_H) :].rstrip(":").strip()
                if tytul:
                    wynik.append(("h3", tytul))
                continue
            if linia.startswith(reg.ZNACZNIK_LI):
                elem = linia[len(reg.ZNACZNIK_LI) :].strip()
                if elem:
                    lista_buf.append(elem)
                continue
            m_pkt = pkt.RX_LINIA_PUNKT.match(linia)
            if m_pkt:
                # Linia z punktu może mieć jeszcze sklejone w jednej linii kolejne punktory (np. „- a - b” albo „→ a → b”).
                rozbite = pkt.rozbij_inline_punkty(linia)
                if len(rozbite) == 1 and rozbite[0][0] == "ul":
                    lista_buf.extend(rozbite[0][1])
                else:
                    elem = m_pkt.group(1).strip()
                    if elem:
                        lista_buf.append(elem)
                continue
            if reg.czy_naglowek_wielkimi(linia):
                _zamknij_liste()
                wynik.append(("h3", linia.rstrip(":").strip()))
                continue

            for rodzaj, zawartosc in pkt.rozbij_inline_punkty(linia):
                if rodzaj == "ul":
                    lista_buf.extend(zawartosc)
                else:
                    _zamknij_liste()
                    for akapit in pkt.podziel_dlugi_akapit(str(zawartosc), zasady.skroty):
                        wynik.append(("p", akapit))
    _zamknij_liste()
    return wynik


def _bloki_oceny(
    bloki: list[tuple[str, str | list[str]]],
    skroty: frozenset[str],
) -> list[tuple[str, str | list[str]]]:
    """Zamienia kolejne akapity oceny w punkty listy (gdy jest >= 2 zdania), zachowując `h3` i `ul`."""
    wynik: list[tuple[str, str | list[str]]] = []
    zdania_buf: list[str] = []

    def _oproznij() -> None:
        if len(zdania_buf) == 1:
            wynik.append(("p", zdania_buf[0]))
        elif len(zdania_buf) >= 2:
            wynik.append(("ul", list(zdania_buf)))
        zdania_buf.clear()

    for rodzaj, zawartosc in bloki:
        if rodzaj == "p":
            zdania_buf.extend(pkt.podziel_zdania(str(zawartosc), skroty))
        else:
            _oproznij()
            wynik.append((rodzaj, zawartosc))
    _oproznij()
    return wynik


def _renderuj(
    bloki: list[tuple[str, str | list[str]]],
    pogrub_etykiety: bool = False,
) -> str:
    fmt = pkt.formatuj_etykiete if pogrub_etykiety else escape
    czesci: list[str] = []
    for rodzaj, zawartosc in bloki:
        if rodzaj == "h3":
            czesci.append(f"<h3>{escape(str(zawartosc))}</h3>")
        elif rodzaj == "ul":
            elementy = "".join(f"<li>{fmt(str(p))}</li>" for p in zawartosc)
            czesci.append(f"<ul>{elementy}</ul>")
        else:
            czesci.append(f"<p>{fmt(str(zawartosc))}</p>")
    return "".join(czesci)


def _parsuj(
    tekst: str | None, sciezka_naglowkow: Path | str | None = None
) -> tuple[list[tuple[str, str | list[str]]], reg.Reguly] | None:
    surowy = str(tekst or "").strip()
    if not surowy:
        return None
    zasady = reg.wczytaj_reguly(sciezka_naglowkow)
    znormalizowany = reg.normalizuj_wejscie(surowy)
    podzielony = reg.rozbij_naglowki(znormalizowany, zasady)
    return _bloki(podzielony, zasady), zasady


def formatuj(tekst: str | None, sciezka_naglowkow: Path | str | None = None) -> str:
    """Formatowanie treści ogłoszenia na `<h3>`, `<ul><li>`, `<p>` (wszystko po `escape`)."""
    sp = _parsuj(tekst, sciezka_naglowkow)
    return _renderuj(sp[0]) if sp else ""


def formatuj_dlaczego(tekst: str | None, sciezka_naglowkow: Path | str | None = None) -> str:
    """Formatowanie „Dlaczego pasuje” wspólnymi regułami treści, z punktami ze zdań i pogrubieniem `X: Y`."""
    sp = _parsuj(tekst, sciezka_naglowkow)
    if not sp:
        return ""
    bloki, zasady = sp
    return _renderuj(_bloki_oceny(bloki, zasady.skroty), pogrub_etykiety=True)


def tresc(opis: str | None, sciezka_naglowkow: Path | str | None = None) -> str:
    """HTML treści ogłoszenia (`<div class="tresc">`) albo zdanie, że treści nie pobrano."""
    tekst = czysty(opis)
    if not tekst:
        return f'<p class="tresc-pusto">{escape(PUSTO)}</p>'
    return f'<div class="tresc">{formatuj(tekst, sciezka_naglowkow)}</div>'


def tresc_oceny(tekst: str | None, klasa: str = "tresc") -> str:
    """HTML uzasadnienia „Dlaczego pasuje” według tych samych reguł co treść ogłoszenia."""
    sformatowane = formatuj_dlaczego(tekst)
    if not sformatowane:
        return ""
    return f'<div class="{escape(klasa, quote=True)}">{sformatowane}</div>'


def surowa_tresc_ogloszenia(m: dict | None, o: dict, kat: Path | None) -> tuple[str, str]:
    """(rodzaj 'txt'|'md'|'', tekst) — treść ogłoszenia z magazynu, obiektu oferty albo plików teczki."""
    for surowy in ((m or {}).get("opis"), o.get("opis")):
        if czysty(surowy):
            return "txt", str(surowy)
    if kat and kat.is_dir():
        plik_txt = kat / "_surowe" / "opis-oferty.txt"
        if plik_txt.is_file():
            try:
                txt = plik_txt.read_text(encoding="utf-8")
                if czysty(txt):
                    return "txt", txt
            except OSError:
                pass
        plik_md = kat / "oferta.md"
        if plik_md.is_file():
            try:
                md = plik_md.read_text(encoding="utf-8")
                if md.strip():
                    return "md", md
            except OSError:
                pass
    return "", ""


def tresc_ogloszenia(m: dict | None, o: dict, kat: Path | None) -> tuple[bool, str]:
    """(czy istnieje treść ogłoszenia, HTML treści) — najpierw z magazynu, potem z teczki (`opis-oferty.txt`, `oferta.md`)."""
    rodzaj, tekst = surowa_tresc_ogloszenia(m, o, kat)
    if rodzaj == "txt":
        return True, tresc(tekst)
    if rodzaj == "md":
        from automat import oferta_podglad as op

        return True, f'<div class="cv-doc-md">{op.md_na_html(tekst)}</div>'
    return False, tresc("")
