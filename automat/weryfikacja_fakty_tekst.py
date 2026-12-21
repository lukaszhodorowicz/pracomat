"""Narzędzia tekstowe parsera `cv-filtr-faktow`: czyszczenie Markdown, skracanie po słowach, tabele i podwójne werdykty."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from automat.weryfikacja_wzorce import (
    _RX_PLIK_LINIA,
    _RX_PROPOZYCJA,
    _RX_WERDYKT_LINIA,
    _RX_ZARZUT_ETYKIETA,
    _RX_ZARZUT_STRZALKA,
    _RX_ZERO_ZARZUTU,
    _ZERO_TRESC,
)
from automat.weryfikacja_zastosuj import znajdz_plik_bazy

_PLIKI_OFERTY = {
    "cv-dopasowane.md",
    "cv-dopasowane-en.md",
    "list-motywacyjny.md",
    "list-motywacyjny-en.md",
    "jak-aplikowac.md",
    "oferta.md",
    "ocena.md",
    "research-firmy.md",
    "pytania.md",
    "weryfikacja.md",
    "uzasadnienie-zmian.md",
}

_RX_SEPARATOR_TABELI = re.compile(r"^:?-+:?$")
_RX_PLIK_MD = re.compile(r"\b([a-z0-9_-]+\.md)\b", re.IGNORECASE)
_RX_WPISAC = re.compile(
    r"(?:^|[\s.(])"
    r"(?:w\s+(?:obu\s+miejscach|obu\s+zdaniach|cv|liście|pliku\s+`?[\w.-]+`?|`?[\w.-]+`?)\s+)?"
    r"(?:wpisać|wpisz|zapisz|napisać|napisz|użyć|zastąpić\s+przez|zamienić\s+na|wierne\s+brzmienie|proponuję)\s*:?\s*"
    r"(?:„([^”]+)”|\"([^\"]+)\")",
    re.IGNORECASE,
)
RX_WIELE_MIEJSC = re.compile(
    r"\b(?:w\s+obu\s+(?:miejscach|zdaniach|cytatach|punktach|kopiach|wersjach|przypadkach)"
    r"|we\s+wszystkich\s+miejscach|w\s+każdym\s+z\s+(?:tych\s+)?miejsc)\b",
    re.IGNORECASE,
)
_RX_BLAD_WIELKIE = re.compile(r"(?<!\w)(PRZEKŁAMANE|BRAK POKRYCIA)\b(?!" + _ZERO_TRESC + r")")
_RX_BLAD_PO_ZNAKU = re.compile(
    r"(?:→|->|:|\|\s*|^[ \t]*(?:[-*•][ \t]*)?\*{0,2}WERDYKT\*{0,2}[ \t]*:\*{0,2})[ \t]*\*{0,2}(PRZEKŁAMANE|BRAK POKRYCIA)\b(?!"
    + _ZERO_TRESC
    + r")",
    re.IGNORECASE | re.MULTILINE,
)
_RX_ZARZUT_PO_INTERPUNKCJI = re.compile(
    r"(?:[.!?;,]\s*)\*{0,2}(PRZEKŁAMANE|BRAK POKRYCIA)\b(?!" + _ZERO_TRESC + r")",
    re.IGNORECASE,
)
RX_POTWIERDZONE_KLAUZULA = re.compile(
    r"(?:^|(?<=[.!?;]\s))\*{0,2}POTWIERDZONE\*{0,2}[^.!?\n]*(?:[.!?]|$)",
    re.IGNORECASE,
)
_RX_ZAPYTANIE_OGON = re.compile(r",?\s*\bzapytanie\s+[A-Z](?:\s+poniżej)?\.?\s*$", re.IGNORECASE)
_RX_CYTAT_ROZSZERZONY = re.compile(r"(?:„([^”]+)”|\"([^\"]+)\"|“([^”]+)”)")
_RX_SLOWA = re.compile(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ0-9]{4,}")


def oczysc_markdown(tekst: str, *, zamien_kreske: bool = True) -> str:
    """Usuwa znaki Markdown (`**`, odwrotne apostrofy i opcjonalnie `|`) z tekstu pokazywanego na ekranie."""
    t = str(tekst or "")
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = t.replace("**", "").replace("`", "")
    if zamien_kreske:
        t = re.sub(r"\\\|", " — ", t)
        t = re.sub(r"^\s*\|+\s*|\s*\|+\s*$", "", t)
        t = re.sub(r"\s*\|\s*", " — ", t)
    else:
        t = t.replace("\\|", "|")
    return " ".join(t.split()).strip()


def skroc_po_slowach(tekst: str, maks: int) -> str:
    """Skraca tekst do limitu `maks` na granicy słowa (z `…`), nigdy w środku słowa."""
    t = " ".join(str(tekst or "").split())
    if len(t) <= maks:
        return t
    if maks <= 1:
        return "…"
    ciety = t[: maks - 1]
    if t[maks - 1].isspace():
        baza = ciety.rstrip(" ,;:-–—")
    elif " " in ciety:
        baza = ciety.rsplit(" ", 1)[0].rstrip(" ,;:-–—")
    else:
        baza = ciety
    return (baza or ciety.rstrip()) + "…"


def mapuj_dokument(etykieta: str) -> tuple[str, str]:
    """Zamienia nagłówek sekcji filtra (CV, List, jak-aplikowac.md, Formularz) na `(dokument, plik)`."""
    low = (etykieta or "").strip().lower()
    if low.startswith("cv"):
        return "CV", "cv-dopasowane.md"
    if "list" in low:
        return "list", "list-motywacyjny.md"
    bez_akcentow = "".join(c for c in unicodedata.normalize("NFD", low) if not unicodedata.combining(c))
    if re.search(r"\bjak[\s-]*aplikowac\b", bez_akcentow):
        return "odpowiedzi", "jak-aplikowac.md"
    if "formularz" in low or "odpowiedzi" in low:
        return "odpowiedzi", ""
    return "CV", "cv-dopasowane.md"


def podziel_komorki_tabeli(linia: str) -> list[str] | None:
    """Dzieli wiersz tabeli Markdown na komórki bez rozbijania na `\\|`. Zwraca `[]` dla separatora, `None` dla zwykłej linii."""
    s = (linia or "").strip()
    if not s.startswith("|"):
        return None
    komorki: list[str] = []
    bufor: list[str] = []
    i, n = 1, len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] == "|":
            bufor.append("|")
            i += 2
            continue
        if ch == "|":
            komorki.append("".join(bufor).strip())
            bufor = []
            i += 1
            continue
        bufor.append(ch)
        i += 1
    if ogon := "".join(bufor).strip():
        komorki.append(ogon)
    if len(komorki) < 2:
        return None
    if all(_RX_SEPARATOR_TABELI.match(c.replace(" ", "")) for c in komorki if c) and any(komorki):
        return []
    return komorki


def wszystkie_cytaty(tekst: str) -> list[str]:
    """Zwraca wszystkie fragmenty w cudzysłowach polskich albo prostych z podanego tekstu."""
    return [
        (m.group(1) or m.group(2) or m.group(3) or "").strip()
        for m in _RX_CYTAT_ROZSZERZONY.finditer(tekst or "")
        if (m.group(1) or m.group(2) or m.group(3) or "").strip()
    ]


def wytnij_czesc_bledna(tekst: str) -> str:
    """Zwraca wyłącznie część błędną (od PRZEKŁAMANE / BRAK POKRYCIA), usuwając fragmenty POTWIERDZONE."""
    m1 = _RX_BLAD_WIELKIE.search(tekst)
    m2 = _RX_BLAD_PO_ZNAKU.search(tekst)
    m = (m1 if m1.start() <= m2.start(1) else m2) if (m1 and m2) else (m1 or m2)
    if not m:
        return ""
    start = m.start(1) if m.lastindex else m.start()
    frag = RX_POTWIERDZONE_KLAUZULA.sub("", tekst[start:].strip())
    frag = _RX_ZAPYTANIE_OGON.sub("", frag).strip()
    return oczysc_markdown(frag, zamien_kreske=True)


def wytnij_czesc_potwierdzona(tekst: str) -> str:
    """Zwraca część opisu dotyczącą werdyktu POTWIERDZONE (do wykluczenia potwierdzonych cytatów przy wyborze)."""
    m1 = _RX_BLAD_WIELKIE.search(tekst or "")
    m2 = _RX_BLAD_PO_ZNAKU.search(tekst or "")
    m = (m1 if m1.start() <= m2.start(1) else m2) if (m1 and m2) else (m1 or m2)
    czesci = []
    if m:
        przed = tekst[: m.start(1) if m.lastindex else m.start()]
        if "POTWIERDZONE" in przed.upper():
            czesci.append(przed)
    czesci.extend(x.group(0) for x in RX_POTWIERDZONE_KLAUZULA.finditer(tekst or ""))
    return " ".join(czesci).strip()


def wyciagnij_propozycje(tekst: str) -> str:
    """Wyciąga proponowane brzmienie z etykiet (`Propozycja:`, `Proponuję:`, …) lub z formuły `Wpisać „…”`."""
    if not tekst:
        return ""
    for linia in tekst.splitlines():
        if m_p := _RX_PROPOZYCJA.search(linia.strip()):
            cyt = wszystkie_cytaty(m_p.group(1))
            kand = cyt[-1] if cyt else m_p.group(1).strip().strip("„”\"")
            return oczysc_markdown(kand, zamien_kreske=True)
    if m_w := _RX_WPISAC.search(tekst):
        return oczysc_markdown(m_w.group(1) or m_w.group(2) or "", zamien_kreske=True)
    return ""


def wyciagnij_plik_i_linie(tekst: str, dane: Path | None) -> tuple[str, int | None]:
    """Odnajduje `plik.md:linia` lub sam `plik.md` bazy faktów (pomijając pliki dokumentów aplikacji)."""
    for m_f in _RX_PLIK_LINIA.finditer(tekst or ""):
        nazwa = m_f.group(1)
        if nazwa.lower() not in _PLIKI_OFERTY:
            return znajdz_plik_bazy(dane, nazwa) or nazwa, int(m_f.group(2))
    for m_p in _RX_PLIK_MD.finditer(tekst or ""):
        nazwa = m_p.group(1)
        if nazwa.lower() in _PLIKI_OFERTY:
            continue
        sciezka = znajdz_plik_bazy(dane, nazwa)
        if sciezka or dane is None:
            return sciezka or nazwa, None
    return "", None


def wybierz_cytat(cytat_kol: str, czesc_bledna: str, propozycja: str = "", czesc_potwierdzona: str = "") -> str:
    """Wybiera sporny cytat z komórki dokumentu; przy kilku cytatach trafia w ten powiązany z błędem, nie z POTWIERDZONE."""
    cytaty = [c for c in (oczysc_markdown(x, zamien_kreske=False) for x in wszystkie_cytaty(cytat_kol)) if c]
    if not cytaty:
        return oczysc_markdown(cytat_kol, zamien_kreske=False)
    if len(cytaty) == 1:
        return cytaty[0]
    cytaty_bledu = [c.lower() for c in wszystkie_cytaty(czesc_bledna) if c and c != propozycja]
    slowa_prop = {w.lower() for w in _RX_SLOWA.findall(propozycja)}
    slowa_bledu = {w.lower() for w in _RX_SLOWA.findall(czesc_bledna)}
    slowa_potw = {w.lower() for w in _RX_SLOWA.findall(czesc_potwierdzona)} - slowa_bledu - slowa_prop

    def wynik(c: str) -> tuple[int, int]:
        low = c.lower()
        punkty = sum(100 for f in cytaty_bledu if f in low)
        slowa_c = {w.lower() for w in _RX_SLOWA.findall(c)}
        return (punkty + 2 * len(slowa_c & slowa_prop) + len(slowa_c & slowa_bledu) - len(slowa_c & slowa_potw), len(c))

    return max(cytaty, key=wynik)


def czy_linia_zarzutu(linia: str) -> bool:
    """Czy linia odpowiedzi filtra faktów zawiera rzeczywisty zarzut PRZEKŁAMANE albo BRAK POKRYCIA (lista lub tabela)."""
    s = str(linia or "").strip()
    if not s or _RX_WERDYKT_LINIA.match(s):
        return False
    if (kom := podziel_komorki_tabeli(s)) is not None:
        return bool(kom) and bool(wytnij_czesc_bledna(" ".join(kom[1:])))
    strzalka = _RX_ZARZUT_STRZALKA.search(s)
    po_int = _RX_ZARZUT_PO_INTERPUNKCJI.search(s)
    m = strzalka or _RX_ZARZUT_ETYKIETA.search(s) or po_int
    if not m or _RX_ZERO_ZARZUTU.match(s[m.end() :]):
        return False
    idx_potw = s[: m.start()].upper().rfind("POTWIERDZONE")
    if idx_potw != -1 and not re.search(r"[.!?;,]\s+", s[idx_potw : m.start()]):
        return False
    cytowany_fakt = "„" in s[: m.start()] or '"' in s[: m.start()]
    return bool(strzalka or po_int or cytowany_fakt or not _RX_ZERO_ZARZUTU.match(s[m.end() :]))
