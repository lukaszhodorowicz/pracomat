"""Wspólny podział listu motywacyjnego (dla PDF, podglądu w panelu i API agenta).

Jedna funkcja granicy (`linie_listu`) wyznacza koniec listu zarówno w `bin/list-md2html.py` (PDF),
jak i w podglądzie w panelu oraz odczycie API agenta. Osobno wydobywa krótką wersję do wklejenia
w formularz, a pozostałe sekcje robocze (tłumaczenie, źródła, notatki, uwagi) pomija.
"""

from __future__ import annotations

import re

RX_NAGLOWEK = re.compile(r"(#{2,6})\s*([^#\s].*?)(?:\s+#+)?")
RX_NAGLOWEK_DOWOLNY = re.compile(r"^(#{1,6})\s*([^#\s].*?)(?:\s+#+)?$")
RX_KRESKA = re.compile(r"([-*_])(\s*\1){2,}")
# Nagłówki sekcji roboczych: kończą list niezależnie od miejsca.
RX_ROBOCZA = re.compile(
    r"#+\W*(wersja krótka|wersja skrócona|wersja do wklejenia|short version|tłumaczenie robocze|źródła faktów|notka|uwaga)\b",
    re.IGNORECASE,
)
RX_KROTKA = re.compile(
    r"#+\W*(wersja krótka|wersja skrócona|wersja do wklejenia|short version)\b",
    re.IGNORECASE,
)
# Pożegnanie zajmuje całą linię; za nim może stać podpis. Zdanie zaczynające się tak samo to zwykła treść.
RX_POZEGNANIE = re.compile(
    r"((with )?((best|kind|warm|kindest|warmest) )*regards|(yours )?(sincerely|faithfully|truly)( yours)?|best|best wishes|cheers"
    r"|(many )?thanks|thank you( for (reading|your time|your consideration))?"
    r"|z (wyrazami szacunku|poważaniem|pozdrowieniami)|(serdecznie )?pozdrawiam( serdecznie)?"
    r"|(łączę )?(serdeczne )?(pozdrowienia|wyrazy szacunku))"
    r"\s*[,.!]?(\s*(?-i:[A-ZĄĆĘŁŃÓŚŹŻ])[\w.-]*){0,4}",
    re.IGNORECASE,
)

def inline(tekst: str) -> str:
    """Escapuje HTML i zamienia `**pogrubienie**` oraz `*kursywę*` (wspólne dla PDF i podglądu listu)."""
    tekst = tekst.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    tekst = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", tekst)
    tekst = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<em>\1</em>", tekst)
    return tekst


def _podziel_surowy(tekst: str) -> tuple[list[str], list[str]]:
    """Zwraca `(niepuste linie listu do podpisu, surowe linie od pierwszej sekcji roboczej)`."""
    linie = (tekst or "").splitlines()
    wynik: list[str] = []
    po_pozegnaniu = False
    for idx, linia in enumerate(linie):
        s = linia.strip()
        if RX_ROBOCZA.match(s) or (po_pozegnaniu and RX_NAGLOWEK.fullmatch(s)):
            return wynik, linie[idx:]
        if not s or s.startswith("# ") or RX_KRESKA.fullmatch(s):
            continue
        po_pozegnaniu = po_pozegnaniu or bool(RX_POZEGNANIE.fullmatch(s.strip("*_ ")))
        wynik.append(s)
    return wynik, []


def linie_listu(tekst: str) -> list[str]:
    """Niepuste linie listu do podpisu: bez tytułu `# …`, kresek `---` i wszystkiego od pierwszej sekcji roboczej."""
    return _podziel_surowy(tekst)[0]


def _wyciagnij_krotka(ogon: list[str]) -> str:
    """Wydobywa treść pierwszej sekcji krótkiej wersji z ogona roboczego (z pominięciem zagnieżdżonych w tłumaczeniu)."""
    if not ogon:
        return ""
    w_krotkiej = False
    pomijany_poziom: int | None = None
    surowe: list[str] = []
    for linia in ogon:
        s = linia.strip()
        if m := RX_NAGLOWEK_DOWOLNY.match(s):
            poziom = len(m.group(1))
            if w_krotkiej:
                break
            if pomijany_poziom is not None:
                if poziom > pomijany_poziom:
                    continue
                pomijany_poziom = None
            if RX_KROTKA.match(s):
                w_krotkiej = True
            else:
                pomijany_poziom = poziom
            continue
        if not w_krotkiej or RX_KRESKA.fullmatch(s):
            continue
        surowe.append(linia)

    # Pomijamy wstępne cytaty redakcyjne (`> Pole … ma limit 500 znaków`), jeśli poniżej jest właściwy tekst.
    bez_pustych = [l.strip() for l in surowe if l.strip()]
    if any(not l.startswith(">") for l in bez_pustych):
        oczyszczone: list[str] = []
        na_poczatku = True
        for l in surowe:
            s = l.strip()
            if na_poczatku and (not s or s.startswith(">")):
                continue
            na_poczatku = False
            oczyszczone.append(l.rstrip())
        surowe = oczyszczone
    tekst = "\n".join(surowe).strip()
    return re.sub(r"\n{3,}", "\n\n", tekst)


def krotka_wersja(tekst: str) -> str:
    """Treść krótkiej wersji do wklejenia w formularz (albo pusty ciąg, gdy sekcji brak)."""
    return _wyciagnij_krotka(_podziel_surowy(tekst)[1])


def podziel_list(tekst: str) -> tuple[str, str]:
    """Rozdziela `list-motywacyjny*.md` na `(sam list do podpisu, krótka wersja do formularza)`."""
    linie, ogon = _podziel_surowy(tekst)
    return "\n\n".join(linie), _wyciagnij_krotka(ogon)


def bloki_listu_html(tekst: str, *, przesuniecie_naglowka: int = 0) -> list[str]:
    """Zamienia linie listu na listę bloków HTML (`<hN>` / `<p>`) tą samą regułą co `bin/list-md2html.py`."""
    bloki: list[str] = []
    for s in linie_listu(tekst):
        if m := RX_NAGLOWEK.fullmatch(s):
            poziom = min(len(m[1]) + przesuniecie_naglowka, 6)
            bloki.append(f"<h{poziom}>{inline(m[2])}</h{poziom}>")
            continue
        if s.startswith("- "):
            s = s[2:]
        bloki.append("<p>" + inline(s) + "</p>")
    return bloki
