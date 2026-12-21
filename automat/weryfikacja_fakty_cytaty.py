"""Rozwijanie cytatów skróconych wielokropkiem (`…`, `...`, `(…)`, `[…]`) do pełnych zdań z dokumentów teczki."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from automat.weryfikacja_html import WidokHTML

_RX_WIELOKROPEK = re.compile(r"\(\s*(?:…|\.{3,})\s*\)|\[\s*(?:…|\.{3,})\s*\]|…|\.{3,}")
_RX_PREFIKS_PUNKTU = re.compile(r"^\s*(?:[-*•]\s+|\d+\.\s+)?")
_SKROTY = {
    "np.", "m.in.", "itp.", "itd.", "ok.", "dr.", "r.", "sp.", "o.o.", "ul.",
    "tys.", "mln.", "vs.", "etc.", "e.g.", "i.e.", "mr.", "ms.", "inc.", "ltd.",
}


@dataclass(frozen=True)
class WynikCytatu:
    """Wynik dopasowania skróconego cytatu: `doslowny`, `jedno`, `wiele` albo `brak`."""

    status: str
    zdania: list[str]
    sciezka: Path | None = None


def ma_wielokropek(tekst: str) -> bool:
    """Czy cytat zawiera znak skrócenia (`…`, `...`, `(…)` lub `[…]`)."""
    return bool(_RX_WIELOKROPEK.search(str(tekst or "")))


def _wzorzec_fragmentu(fraza: str, html_tryb: bool = False) -> str:
    czesci = []
    for znak in " ".join(fraza.split()):
        if znak in "„”\"»«":
            czesci.append(r"[„”\"»«]" if html_tryb else r"(?:[„”\"»«]|&quot;|&#34;)")
        elif znak in "'’":
            czesci.append(r"['’]" if html_tryb else r"(?:['’]|&#39;|&apos;)")
        elif znak in "-–—":
            czesci.append(r"[-–—]")
        elif znak.isspace():
            czesci.append(r"\s+")
        else:
            czesci.append(re.escape(znak))
    return "".join(czesci)


def _wzorzec_czesci(sporna: str, html_tryb: bool = False) -> re.Pattern | None:
    czesci = [cz.strip() for cz in _RX_WIELOKROPEK.split(sporna or "") if cz.strip()]
    if not czesci or len(re.findall(r"\w", "".join(czesci))) < 2:
        return None
    wzor = r"[^\n]*?".join(_wzorzec_fragmentu(cz, html_tryb) for cz in czesci)
    return re.compile(wzor, re.IGNORECASE)


def pasuje_do_wielokropka(sporna_skrocona: str, pelne_zdanie: str) -> bool:
    """Czy `pelne_zdanie` odpowiada cytatowi skróconemu wielokropkiem."""
    if not ma_wielokropek(sporna_skrocona):
        return False
    rx = _wzorzec_czesci(sporna_skrocona, html_tryb=True)
    return bool(rx and rx.search(pelne_zdanie or ""))


def _podziel_zdania_linii(linia: str) -> list[str]:
    m_pref = _RX_PREFIKS_PUNKTU.match(linia)
    tresc = linia[m_pref.end() :].strip() if m_pref else linia.strip()
    if not tresc:
        return []
    zdania: list[str] = []
    start = 0
    for m in re.finditer(r"[.!?]+(?=\s+)", tresc):
        koniec = m.end()
        pref = tresc[start:koniec].rstrip()
        ost = pref.rsplit(" ", 1)[-1].casefold()
        if ost in _SKROTY:
            continue
        if frag := pref.strip():
            zdania.append(frag)
        start = koniec
    if ogon := tresc[start:].strip():
        zdania.append(ogon)
    return zdania


def _granice_zdania_linii(linia: str, start: int, koniec: int, html_tryb: bool) -> tuple[int, int]:
    lewo = start
    while lewo > 0:
        ch = linia[lewo - 1]
        if not html_tryb and ch == ">":
            break
        if ch in ".!?" and linia[lewo : lewo + 1].isspace():
            pref = linia[:lewo].rstrip()
            if pref.rsplit(" ", 1)[-1].casefold() not in _SKROTY:
                break
        lewo -= 1
    while lewo < start and (linia[lewo].isspace() or linia[lewo] in "-*•"):
        lewo += 1
    if m_nr := re.match(r"\d+\.\s+", linia[lewo:start]):
        lewo += m_nr.end()
    prawo = koniec
    if koniec > 0 and linia[koniec - 1] in ".!?" and (koniec == len(linia) or linia[koniec].isspace()):
        return lewo, koniec
    while prawo < len(linia):
        ch = linia[prawo]
        if not html_tryb and ch == "<":
            break
        if ch in ".!?" and (prawo + 1 == len(linia) or linia[prawo + 1].isspace() or linia[prawo + 1] in "<)\"”»"):
            pref = linia[lewo : prawo + 1].rstrip()
            if pref.rsplit(" ", 1)[-1].casefold() not in _SKROTY:
                prawo += 1
                break
        prawo += 1
    return lewo, prawo


def _dopasuj_w_tekscie(raw: str, sporna: str, *, html_tryb: bool) -> tuple[str, list[str]]:
    widok = WidokHTML(raw).tekst if html_tryb else raw
    doslowny = re.compile(_wzorzec_fragmentu(sporna, html_tryb))
    if doslowny.search(widok):
        return "doslowny", [sporna]
    rx = _wzorzec_czesci(sporna, html_tryb)
    if rx is None:
        return "brak", []

    # Przebieg 1: dopasowanie wewnątrz pojedynczych zdań (nie skleja sąsiednich zdań)
    trafienia: list[str] = []
    for linia in widok.splitlines():
        if not linia.strip():
            continue
        for zd in _podziel_zdania_linii(linia):
            if rx.search(zd):
                trafienia.append(zd)

    # Przebieg 2: gdy wielokropek przeskakuje kropkę wewnątrz jednego punktu/wiersza (np. adres URL)
    if not trafienia:
        for linia in widok.splitlines():
            if not linia.strip():
                continue
            zakresy: set[tuple[int, int]] = set()
            for m in rx.finditer(linia):
                ls, le = _granice_zdania_linii(linia, m.start(), m.end(), html_tryb)
                if (ls, le) not in zakresy:
                    zakresy.add((ls, le))
                    if zd := linia[ls:le].strip():
                        trafienia.append(zd)

    if not trafienia:
        return "brak", []
    if len(trafienia) == 1:
        return "jedno", trafienia
    return "wiele", trafienia


def sciezki_dokumentow_teczki(kat: Path, dokument: str, plik: str = "") -> tuple[list[Path], list[Path]]:
    """Zwraca `(glowne, pozostale)` istniejące pliki dokumentów teczki dla podanego rodzaju dokumentu."""
    cv = kat / ("cv-dopasowane.html" if (kat / "cv-dopasowane.html").is_file() else "cv-dopasowane.md")
    list_pliki = [kat / "list-motywacyjny.md", kat / "list-motywacyjny-en.md"]
    odp_pliki = [
        *([kat / plik] if plik else ()),
        kat / "jak-aplikowac.md",
        *sorted(kat.glob("odpowiedzi-formularza-*.md")),
        kat / "formularz-odpowiedzi.md",
    ]
    if dokument == "CV":
        glowne_kand = [*([kat / plik] if plik and plik.endswith(".html") else ()), cv]
    elif dokument == "list":
        glowne_kand = [*([kat / plik] if plik else ()), *list_pliki]
    elif dokument == "odpowiedzi":
        glowne_kand = odp_pliki
    else:
        glowne_kand = [*([kat / plik] if plik else ()), cv]

    glowne = [p for p in dict.fromkeys(glowne_kand) if p.is_file()]
    wszystkie = [cv, *list_pliki, *odp_pliki]
    pozostale = [p for p in dict.fromkeys(wszystkie) if p.is_file() and p not in glowne]
    return glowne, pozostale


def rozwin_cytat_w_dokumentach(sciezki: Iterable[Path], sporna: str) -> WynikCytatu:
    """Rozwija cytat z wielokropkiem na podanej liście plików; przy kilku trafieniach zwraca `wiele`."""
    dopasowane: list[tuple[Path, str]] = []
    for sciezka in sciezki:
        if not sciezka.is_file():
            continue
        try:
            raw = sciezka.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        status, zdania = _dopasuj_w_tekscie(raw, sporna, html_tryb=(sciezka.suffix == ".html"))
        if status == "doslowny":
            return WynikCytatu("doslowny", [sporna], sciezka)
        for zd in zdania:
            dopasowane.append((sciezka, zd))
    if not dopasowane:
        return WynikCytatu("brak", [], None)
    if len(dopasowane) == 1:
        return WynikCytatu("jedno", [dopasowane[0][1]], dopasowane[0][0])
    return WynikCytatu("wiele", [zd for _, zd in dopasowane], None)


def rozwin_cytat_w_teczce(kat: Path | None, dokument: str, plik: str, sporna: str) -> WynikCytatu:
    """Rozwija cytat z wielokropkiem najpierw w docelowym dokumencie teczki, a w razie braku w pozostałych."""
    if not kat or not kat.is_dir() or not ma_wielokropek(sporna):
        return WynikCytatu("doslowny", [sporna], None)
    glowne, pozostale = sciezki_dokumentow_teczki(kat, dokument, plik)
    wynik = rozwin_cytat_w_dokumentach(glowne, sporna)
    if wynik.status != "brak" or not pozostale:
        return wynik
    return rozwin_cytat_w_dokumentach(pozostale, sporna)


def dopasuj_cytat_teczki(poz: dict, kat: Path | None, dopasuj_prop_fn) -> tuple[str, str, str, str, dict]:
    """Rozwija skrócony cytat pozycji względem teczki lub oznacza wieloznaczność/brak dla właściciela."""
    sporna, prop = poz["sporna_rzecz"], poz["propozycja"]
    cytat_bazy, uwaga = poz["cytat_bazy"], poz["uwaga_filtra"]
    if not kat or not ma_wielokropek(sporna):
        return sporna, prop, cytat_bazy, uwaga, {}
    dop = rozwin_cytat_w_teczce(kat, poz["dokument"], poz["plik"], sporna)
    if dop.status == "jedno":
        pelne = dop.zdania[0]
        prop_nowa = dopasuj_prop_fn(pelne, poz.get("propozycja_raw") or prop, inne_cytaty=poz.get("inne_cytaty") or ())
        return pelne, prop_nowa, cytat_bazy, uwaga, {}
    if dop.status == "wiele":
        opis = f"Skrócony cytat pasuje do kilku zdań w dokumencie ({len(dop.zdania)}) — automat nie wskaże zdania sam."
        return sporna, "", f"{opis} {cytat_bazy}".strip(), f"{opis} {uwaga}".strip(), {
            "dopasowanie_cytatu": "wiele", "kandydaci_cytatu": dop.zdania,
        }
    if dop.status == "brak":
        opis = "Nie znaleziono w dokumencie zdania dla tego skróconego cytatu."
        return sporna, "", f"{opis} {cytat_bazy}".strip(), f"{opis} {uwaga}".strip(), {"dopasowanie_cytatu": "brak"}
    return sporna, prop, cytat_bazy, uwaga, {}


_RX_SLOWO_ZAKRES = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+(?:-[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+)*")


def przesun_koniec_nakladki(widok: str, s: int, ls: int, e: int, le: int, zast: str) -> int:
    """Gdy cytat jest początkiem zdania, a propozycja zawiera już dalszy ciąg po nim, przesuwa koniec podmiany."""
    if e >= le:
        return e
    ogon = widok[e:le]
    tok_z = [m.group(0).casefold() for m in _RX_SLOWO_ZAKRES.finditer(zast)]
    tok_o = [(m.start(), m.end(), m.group(0).casefold()) for m in _RX_SLOWO_ZAKRES.finditer(ogon)]
    if not tok_z or not tok_o or ogon[: tok_o[0][0]].strip(" ,;:"):
        return e
    for k in range(min(len(tok_z), len(tok_o)), 0, -1):
        if tok_z[-k:] == [t[2] for t in tok_o[:k]] and (k >= 2 or len(tok_o[0][2]) >= 4):
            return e + tok_o[k - 1][1]
    if s == ls or not zast[:1].islower():
        for k in range(min(len(tok_z), len(tok_o)), 1, -1):
            pref = [t[2] for t in tok_o[:k]]
            if any(len(w) >= 4 for w in pref) and any(tok_z[i : i + k] == pref for i in range(len(tok_z) - k + 1)):
                return e + tok_o[k - 1][1]
    return e
