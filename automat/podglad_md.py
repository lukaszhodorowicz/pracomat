"""Podgląd dokumentu `.md` z teczki jako strona panelu: markdown na HTML w ramie panelu, bez technicznych szczegółów.

Plik od automatu (np. `pytania.md`, `weryfikacja.md`) ma tabele kosztów, klucze filtrów, numery kroków i nazwy plików;
podgląd zostawia samą treść dla człowieka. Surowy plik idzie osobnym linkiem „Pobierz” (`?pobierz=1`).
Obsługiwany podzbiór markdown: nagłówki, akapity, listy, tabele, pogrubienie i kursywa; wszystko inne to zwykły tekst.
Treść zawsze przechodzi przez `escape` (plik może zawierać tekst z ogłoszenia).
"""

from __future__ import annotations

import re
from html import escape
from urllib.parse import quote

from automat import rama
from automat.oferta_kontrola import FILTRY_OPISY
from automat.strona_oferta import PLIKI
from automat.tekst_odsylacze import NAZWY_PLIKOW, PRODUKT_JS, ROZSZERZENIA, bez_odsylaczy
from automat.tekst_odwolania_bazy import bez_odwolan_bazy

TYTULY = dict(PLIKI)
TYTUL_INNY = "Dokument oferty"

# Klucze filtrów z protokołu kontroli → nazwy z karty „Kontrola przed wysłaniem”
NAZWY_FILTROW = {klucz: nazwa for klucz, nazwa, *_ in FILTRY_OPISY}
# Kroki automatu z nagłówków pytań (`## 1. 0.7 formularz (blokuje)`) → zwykłe nazwy
NAZWY_KROKOW = {
    "kanał": "Sposób aplikowania",
    "osiągalność z polski": "Dostępność oferty z Polski",
    "formularz": "Formularz zgłoszeniowy",
    "cv": "CV",
    "list": "List motywacyjny",
    "weryfikacja": "Sprawdzenie dokumentów",
    "wyjście": "Przygotowanie plików",
    "wiersz": "Dane oferty",
}
NAZWY_RODZAJOW = {"blokuje": "wstrzymuje wysyłkę", "uzupełnij bazę": "uzupełnij swoje dane", "flaga": "do wiadomości"}
ZDANIA = {
    ("Brak pytań: automat nie trafił na miejsce, w którym skill pytałby Łu"
     "kasza."): "Przy tej ofercie nie ma pytań do Ciebie.",
    "Pięć niezależnych filtrów (osobne uruchomienia agentów), automat poziomu 2.": (
        "Dokumenty sprawdziło pięć niezależnych kontroli."
    ),
}

_RX_PLIK = re.compile(
    rf"(https?://[^\s`]+)|`?(?<![\w-])(?!{PRODUKT_JS})(?:[\w.-]+/)*([\w-]+(?:\.[\w-]+)*\.(?:{ROZSZERZENIA})\b)`?",
    re.I,
)
_RX_KATALOG = re.compile(r"`[^`]*/`|`_[^`]*`")
_RX_KOD = re.compile(r"`([^`]*)`")
_RX_NAGLOWEK = re.compile(r"^(#{1,6})\s+(.*)$")
_RX_LISTA = re.compile(r"^([-*]|\d+\.)\s+")
_RX_NAGLOWEK_PYTANIA = re.compile(r"^(#{2,3}) (\d+)\. (?:[\d.]+ )?(.+?)(?: \(([^()]+)\))?\s*$")
_RX_RUNDA = re.compile(r"^R(\d+)$")


def _krok(nazwa: str) -> str:
    return NAZWY_KROKOW.get(nazwa.strip().lower(), nazwa.strip().capitalize())


def _tekst(t: str) -> str:
    """Zamienia klucze filtrów, nazwy plików i kod w zwykły tekst, a odsyłacze do linii usuwa (przed `escape`)."""
    t = ZDANIA.get(t.strip(), t)
    t = _RX_KOD.sub(lambda m: NAZWY_FILTROW.get(m.group(1), m.group(0)), t)
    t = bez_odsylaczy(bez_odwolan_bazy(t))
    t = _RX_PLIK.sub(lambda m: m.group(1) or NAZWY_PLIKOW.get(m.group(2).lower(), "plik"), t)
    t = _RX_KOD.sub(lambda m: m.group(1), t)
    for k, n in NAZWY_FILTROW.items():
        t = t.replace(k, n)
    return t


def _wiersz_tabeli(linia: str) -> list[str]:
    return [k.strip() for k in linia.strip().strip("|").split("|")]


def _czy_separator(linia: str) -> bool:
    return bool(re.fullmatch(r"\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?", linia.strip()))


def oczysc(md: str) -> list[str]:
    """Linie bez sekcji i tabel kosztów oraz bez wierszy, które wskazują tylko wewnętrzne katalogi automatu."""
    wynik, pomin_poziom = [], 0
    linie = md.splitlines()
    i = 0
    while i < len(linie):
        linia = linie[i]
        m = _RX_NAGLOWEK.match(linia)
        if m:
            poziom = len(m.group(1))
            if pomin_poziom and poziom > pomin_poziom:
                i += 1
                continue
            pomin_poziom = poziom if "koszt" in m.group(2).lower() else 0
            if pomin_poziom:
                i += 1
                continue
        if pomin_poziom:
            i += 1
            continue
        if linia.lstrip().startswith("|"):  # cała tabela naraz: tabela z kwotami (USD, tokeny) znika
            j = i
            while j < len(linie) and linie[j].lstrip().startswith("|"):
                j += 1
            tabela = linie[i:j]
            if not re.search(r"\bUSD\b|\bkoszt", tabela[0], re.I):
                wynik += tabela
            i = j
            continue
        if not _RX_KATALOG.search(linia):
            wynik.append(linia)
        i += 1
    return wynik


def _inline(t: str) -> str:
    h = escape(_tekst(t))
    h = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", h)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", h)


def _tabela(linie: list[str]) -> str:
    glowa = _wiersz_tabeli(linie[0])
    glowa = [f"Runda {m.group(1)}" if (m := _RX_RUNDA.match(k)) else k for k in glowa]
    cialo = [_wiersz_tabeli(x) for x in linie[1:] if not _czy_separator(x)]
    th = "".join(f"<th>{_inline(k)}</th>" for k in glowa)
    tr = "".join("<tr>" + "".join(f"<td>{_inline(k)}</td>" for k in w) + "</tr>" for w in cialo)
    return f'<div class="table-responsive"><table class="table table-vcenter"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def _naglowek(linia: str) -> str:
    m = _RX_NAGLOWEK_PYTANIA.match(linia)
    if m:
        poziom, nr, krok, rodzaj = m.groups()
        tekst = f"{nr}. {_krok(krok)}" + (f" ({NAZWY_RODZAJOW.get(rodzaj, rodzaj)})" if rodzaj else "")
        return f"<h{len(poziom) + 1}>{_inline(tekst)}</h{len(poziom) + 1}>"
    m = _RX_NAGLOWEK.match(linia)
    poziom = min(len(m.group(1)) + 1, 6)  # h1 to tytuł strony panelu
    return f"<h{poziom}>{_inline(m.group(2).strip())}</h{poziom}>"


def na_html(md: str) -> str:
    """HTML treści dokumentu (bez ramy) po oczyszczeniu z technicznych szczegółów."""
    linie, czesci, i = oczysc(md), [], 0
    while i < len(linie):
        linia = linie[i]
        s = linia.strip()
        if not s:
            i += 1
        elif _RX_NAGLOWEK.match(s):
            czesci.append(_naglowek(s))
            i += 1
        elif s.startswith("|"):
            j = i
            while j < len(linie) and linie[j].strip().startswith("|"):
                j += 1
            czesci.append(_tabela(linie[i:j]))
            i = j
        elif _RX_LISTA.match(s):
            uporz = bool(re.match(r"^\d+\.", s))
            el = []
            while i < len(linie) and _RX_LISTA.match(linie[i].strip()):
                el.append(_RX_LISTA.sub("", linie[i].strip()))
                i += 1
            znacznik = "ol" if uporz else "ul"
            czesci.append(f"<{znacznik}>" + "".join(f"<li>{_inline(x)}</li>" for x in el) + f"</{znacznik}>")
        else:
            akapit = []
            while i < len(linie):
                s_i = linie[i].strip()
                if not s_i or _RX_NAGLOWEK.match(s_i) or s_i.startswith("|") or _RX_LISTA.match(s_i):
                    break
                akapit.append(s_i)
                i += 1
            czesci.append(f"<p>{_inline(' '.join(akapit))}</p>")
    return "\n".join(czesci) or '<p class="text-secondary">Dokument jest pusty.</p>'


def czy_podglad(seg: list) -> bool:
    """Prawda dla dokumentu `.md` leżącego wprost w teczce (`<tab>/<wiersz>/<plik>.md`)."""
    return len(seg) == 3 and seg[2].lower().endswith(".md")


def strona(w, seg: list, dane: bytes) -> str:
    """Pełna strona panelu z podglądem dokumentu, linkiem „Pobierz” i powrotem do oferty (`seg` jak w `czy_podglad`)."""
    tab, wiersz, nazwa = int(seg[0]), int(seg[1]), seg[2]
    tytul = TYTULY.get(nazwa, TYTUL_INNY)
    adres = f"teczka/{tab}/{wiersz}/{quote(nazwa, safe="")}"
    przyciski = (
        '<div class="btn-list">'
        f'<a class="btn" href="oferta/{tab}/{wiersz}">Wróć do oferty</a>'
        f'<a class="btn btn-primary" href="{adres}?pobierz=1" download>Pobierz</a>'
        "</div>"
    )
    tresc = f'<section class="card"><div class="card-body cv-md">{na_html(dane.decode("utf-8", "replace"))}</div></section>'
    return rama.zloz(w, tytul, "oferty", tresc, pasek_lewa=rama.pasek_tytul(tytul), pasek_prawa=przyciski)
