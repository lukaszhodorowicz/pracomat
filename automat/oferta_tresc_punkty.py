"""Podział bloków tekstu ogłoszeń na listy punktowane i czytelne akapity.

Obsługuje punkty w osobnych liniach i w jednej linii (`•`, `-`, `*`, `·`, `→`, numeracja `1.`, `1)`,
zdania sklejone bez spacji po kropce jak „…teams.You will…”, listy po średnikach) oraz dzielenie długich bloków.
"""

from __future__ import annotations

import re
from html import escape

_DUZE = r"A-ZĄĆĘŁŃÓŚŹŻ"
_MALE = r"a-ząćęłńóśźż"

RX_SKLEJONE = re.compile(rf"(?<=[{_MALE}])([.!?])(?=[{_DUZE}][{_MALE}])")
RX_LINIA_PUNKT = re.compile(r"^(?:[•●▪▫◦‣⁃▸►→✓✔☑]\s*|[-*+–—]\s+|\d{1,2}[.)]\s+)(.+)$")
RX_INLINE_KROPKA = re.compile(r"\s*[•●▪▸►]\s*")
RX_INLINE_STRZALKA = re.compile(r"\s*→\s*")
RX_INLINE_MYSLNIK = re.compile(r"(?:^|\s+)[-*]\s+")
RX_KONIEC_ZDANIA = re.compile(rf'([.!?][”"»)\]]*)\s+(?=[{_DUZE}„"«(])')
RX_ETYKIETA_PUNKTU = re.compile(r"^([^:\n]+:)(\s+)(.+)$", re.S)


def _zaczyna_sie_mala(tekst: str) -> bool:
    oczyszczony = tekst.lstrip('„"«([\'’ ')
    return bool(oczyszczony) and oczyszczony[0].islower()


def rozbij_numeracje_w_linii(tekst: str) -> tuple[str, list[str]] | None:
    """Wykrywa numerację w jednej linii (`1. ... 2. ...` albo `1) ... 2) ...`) w kolejności rosnącej."""
    dopasowania = list(re.finditer(r"(?:^|\s)(\d{1,2})([.)])\s+", tekst))
    if len(dopasowania) < 2:
        return None
    for idx, m in enumerate(dopasowania):
        if m.group(1) != "1":
            continue
        znak = m.group(2)
        kolejne = [m]
        nastepny = 2
        for kand in dopasowania[idx + 1 :]:
            if kand.group(2) == znak and int(kand.group(1)) == nastepny:
                kolejne.append(kand)
                nastepny += 1
        if len(kolejne) >= 2:
            wstep = tekst[: kolejne[0].start()].strip()
            elementy = []
            for i, cur in enumerate(kolejne):
                koniec = kolejne[i + 1].start() if i + 1 < len(kolejne) else len(tekst)
                elem = tekst[cur.end() : koniec].strip()
                if elem:
                    elementy.append(elem)
            if len(elementy) >= 2:
                # Liczebniki porządkowe w zdaniu („1. stycznia ... 2. lutego.”) używają kropki i małej litery.
                if znak == "." and sum(not _zaczyna_sie_mala(e) for e in elementy) <= len(elementy) / 2:
                    continue
                return wstep, elementy
    return None


def _grupuj_sklejone(czesci: list[str]) -> list[tuple[str, str | list[str]]]:
    wynik: list[tuple[str, str | list[str]]] = []
    bufor: list[str] = []

    def _oproznij() -> None:
        if len(bufor) >= 2:
            wynik.append(("ul", list(bufor)))
        elif bufor:
            wynik.append(("p", bufor[0]))
        bufor.clear()

    for c in czesci:
        if not RX_KONIEC_ZDANIA.search(c) and ":" not in c[:25]:
            bufor.append(c)
        else:
            _oproznij()
            wynik.append(("p", c))
    _oproznij()
    return wynik


def rozbij_inline_punkty(tekst: str) -> list[tuple[str, str | list[str]]]:
    """Rozpoznaje punkty w jednej linii (`•`, `→`, ` · `, `- `, `* `, numeracja, sklejone zdania, `; `)."""
    s = " ".join(tekst.split()).strip()
    if not s:
        return []

    if re.search(r"[•●▪▸►]", s):
        czesci = [c.strip() for c in RX_INLINE_KROPKA.split(s)]
        wstep, punkty = czesci[0], [c for c in czesci[1:] if c]
        if punkty:
            return ([("p", wstep)] if wstep else []) + [("ul", punkty)]

    if "→" in s:
        czesci = [c.strip() for c in RX_INLINE_STRZALKA.split(s)]
        wstep, punkty = czesci[0], [c for c in czesci[1:] if c]
        if punkty and (not wstep or (len(punkty) >= 2 and sum(len(p) >= 15 for p in punkty) >= 2)):
            return ([("p", wstep)] if wstep else []) + [("ul", punkty)]

    if " · " in s:
        punkty = [c.strip() for c in s.split(" · ") if c.strip()]
        if len(punkty) >= 2:
            return [("ul", punkty)]

    if s.startswith(("- ", "* ")):
        punkty = [c.strip() for c in RX_INLINE_MYSLNIK.split(s) if c.strip()]
        if len(punkty) >= 2:
            return [("ul", punkty)]

    num = rozbij_numeracje_w_linii(s)
    if num:
        wstep, punkty = num
        return ([("p", wstep)] if wstep else []) + [("ul", punkty)]

    if RX_SKLEJONE.search(s):
        czesci = [c.strip() for c in RX_SKLEJONE.sub(r"\1\n", s).split("\n") if c.strip()]
        if len(czesci) >= 2:
            return _grupuj_sklejone(czesci)

    if ".; " in s or s.count("; ") >= 2:
        punkty = [c.strip() for c in re.split(r";\s+", s) if c.strip()]
        if len(punkty) >= 2 and (".; " in s or (len(punkty) >= 3 and all(len(p) >= 15 for p in punkty))):
            return [("ul", punkty)]

    return [("p", s)]


def podziel_zdania(tekst: str, skroty: frozenset[str]) -> list[str]:
    """Dzieli blok tekstu na zdania po granicach zdań bez łamania skrótów z pliku danych."""
    zdania: list[str] = []
    start = 0
    for m in RX_KONIEC_ZDANIA.finditer(tekst):
        przed = tekst[start : m.end(1)].strip()
        rdzen = przed.rstrip('”"»)]')
        ostatnie_slowo = re.search(rf"([{_DUZE}{_MALE}.]+)\.$", rdzen)
        if ostatnie_slowo and ostatnie_slowo.group(1).casefold() in skroty:
            continue
        if przed:
            zdania.append(przed)
        start = m.end()
    ogon = tekst[start:].strip()
    if ogon:
        zdania.append(ogon)
    return zdania


def formatuj_etykiete(punkt: str) -> str:
    """Formatuje punkt oceny: pogrubia krótką etykietę `X:` przy postaci `X: Y`, cały tekst po `escape`."""
    m = RX_ETYKIETA_PUNKTU.match(punkt)
    if m:
        etykieta, spacja, reszta = m.group(1), m.group(2), m.group(3)
        prefiks = etykieta[:-1].strip()
        if (
            prefiks
            and len(prefiks) <= 60
            and len(prefiks.split()) <= 6
            and "://" not in etykieta
            and not any(z in prefiks for z in ".!?")
        ):
            return f"<strong>{escape(etykieta)}</strong>{escape(spacja)}{escape(reszta)}"
    return escape(punkt)


def podziel_dlugi_akapit(tekst: str, skroty: frozenset[str], prog: int = 450) -> list[str]:
    """Dzieli długi blok ciągłej prozy na czytelne akapity po granicach zdań."""
    if len(tekst) <= prog:
        return [tekst]
    zdania = podziel_zdania(tekst, skroty)
    if len(zdania) < 4:
        return [tekst]

    akapity: list[str] = []
    biezacy: list[str] = []
    dlugosc = 0
    for z in zdania:
        if biezacy and (len(biezacy) >= 3 or dlugosc + len(z) > 380):
            akapity.append(" ".join(biezacy))
            biezacy = [z]
            dlugosc = len(z)
        else:
            biezacy.append(z)
            dlugosc += len(z) + 1
    if biezacy:
        if len(biezacy) == 1 and akapity and len(akapity[-1]) + len(biezacy[0]) <= 460:
            akapity[-1] += " " + biezacy[0]
        else:
            akapity.append(" ".join(biezacy))
    return akapity
