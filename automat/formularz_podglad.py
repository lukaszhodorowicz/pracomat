"""Treść odpowiedzi do wklejenia w formularz na podstawie pliku teczki.

Podgląd pokazuje każde pole formularza z odpowiedzią i każde pole czekające na decyzję
właściciela — także przypisane przed pierwszym podnagłówkiem. Ukrywa wyłącznie notatki
robocze: źródła, tłumaczenia PL, uzasadnienia, wpisy po wysyłce, tematy rozmowy,
informacje o nieobecnych polach oraz wewnętrzne dopiski i nazwy plików roboczych.
"""

from __future__ import annotations

import re

from automat import formularz_tekst as ft
from automat.list_tekst import RX_KRESKA, RX_NAGLOWEK_DOWOLNY

# Sekcje robocze w `odpowiedzi-formularza*.md`, które nie idą do formularza pracodawcy.
_RX_ODP_SEKCJA_ROBOCZA = re.compile(
    r"^(?:[⏸⛔🔴\s]*)(?:\d+\.\s*)?(?:"
    r"skąd\s+fakty|źródła(?:\s+(?:faktów|zdań|w\s+bazie))?|"
    r"tłumaczenie\s+robocze|wersja\s+pl\b|pl\s*(?:\(|:)|"
    r"notatka|notka|uwagi(?:\b|\s)|uwaga(?:\b|\s)|"
    r"czego\s+(?:świadomie\s+nie\s+ma|formularz\s+nie\s+ma)|"
    r"dlaczego\s+(?:ten\s+przykład|nie\s+zaznaczamy)|"
    r"weryfikacja\b|wysłane\b|(?:kwestionariusz\s+)?po\s+wysyłce\b|pytania\s+i\s+tematy\s+na\s+rozmowę"
    r")",
    re.IGNORECASE,
)
_RX_ODP_ETYKIETA_EN = re.compile(
    r"^(?:wersja\s+en\b.*|en\s*\([^)]*\)\s*:?)$",
    re.IGNORECASE,
)
_RX_ODP_LINIA_EN = re.compile(
    r"^\*\*EN(?:\s*\([^)]*\))?\s*:\*\*\s*(.*)$",
    re.IGNORECASE,
)
_RX_ODP_BLOK_PL = re.compile(
    r"^(?:\*\*(?:PL(?:\s*\([^)]*\))?|Do\s+wglądu\s*\(PL\))\s*:?\*\*|PL(?:\s*\(do\s+oceny\))?\s*:)",
    re.IGNORECASE,
)
_RX_ODP_BLOK_UWAGA = re.compile(
    r"^(?:\*\*(?:Źródła(?:\s+faktów)?|Źródło|Uwaga|Celowo pominięte|Podstawa(?:\s+faktyczna)?|"
    r"Dlaczego\s+(?:⏸|środek[-–]góra\s+widełek,\s+a\s+nie\s+dół))\s*:\*\*|"
    r"(?:Źródła\s+w\s+bazie|Czego\s+świadomie\s+nie\s+ma(?:\s+w\s+wiadomości)?|"
    r"Podstawa(?:\s+faktyczna)?|Co\s+daje\s+się\s+obronić[^:]*)\s*:)",
    re.IGNORECASE,
)
# Pole albo notatka czekające na decyzję właściciela zostają w podglądzie zawsze.
_RX_DECYZJA = re.compile(r"decyzj|⏸|⛔|🔴", re.IGNORECASE)
_RX_ODP_LINIA_META = re.compile(
    r"^(?:[_*]*\s*(?:Długość|Length|Dlugosc)\s*:|"
    r"To\s+jedyna\s+obowiązująca\s+wersja\s+tekstu\s+do\s+tego\s+pola\b|"
    r"Uwaga\s+do\s+pola\b|"
    r"Wersja\s+poniżej\s*:|"
    r"(?:\d+|Jedno|Dwa|Trzy|Cztery|Pięć)\s+(?:zdani[ae]|słów|słowa|znaków|znaki)\b.*(?:limit|dotrzyman)|"
    r"✅\s*Wystawione\b|"
    r"(?:⚠\s*)?(?:Link\s+jest\s+publiczny\b|Fakty\s+w\s+(?:szkicu|odpowiedzi)\b|To\s+pole\s+idzie\s+do\s+agencji\b)|"
    r"Wejście\s+przez\s+przycisk\b|"
    r"To\s+jedyne\s+miejsce\s+w\s+tym\s+formularzu\b|"
    r"Osobno\s+do\s+rozmowy\b|"
    r"Widełki\s+z\s+ogłoszenia\s*:|"
    r"Ogłoszenie\s+(?:mówi|nie\s+stawia)\b|"
    r"Zgodne\s+z\s+bazowym\s+CV\b|"
    r"To\s+pole\s+jest\s+opcjonalne,\s+ale\s+warto\s+je\s+wypełnić\b|"
    r"[-*]\s*Reguła\s+z\s+bazy\s*:)",
    re.IGNORECASE,
)
# Informacje o polach, których formularz nie zawiera (zawsze pomijane, także gdy wspominają o decyzji na rozmowę).
_RX_NIEOBECNE_POLE = re.compile(
    r"(?:^[-*•\s]*\*{0,2}(?:[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]+\s+)?formularz\s+(?:\([^)]+\)\s+)?(?:nie\s+(?:ma\s+pola|zawiera|pyta))"
    r"|\bformularz\b[^\n]{0,50}\btego\s+nie\s+obejmuje\b"
    r"|\bnie\s+ma\s+pola\s+na\s+list\b"
    r"|\bodebranie\s+dostępu\s*:)",
    re.IGNORECASE,
)
# Przypisanie odpowiedzi lub załącznika do pola zapisane przed pierwszym podnagłówkiem `##`.
_RX_POLE_PRZED_SEKCJA = re.compile(
    r"^(?:Pole\s+(?:[„\"«'][^”\"»']+[”\"»']|[^:→\n]{1,60})\s*(?:→|:)|\|.+\|$)",
    re.IGNORECASE,
)


def _bez_kolumn_roboczych(linie: list[str]) -> list[str]:
    """Usuwa kolumny robocze (źródło, status) i czyści dopiski wewnątrz komórek odpowiedzi."""
    wynik: list[str] = []
    kolumny: list[int] | None = None
    etykieta_idx = 0
    for linia in linie:
        s = linia.strip()
        if not s.startswith("|"):
            kolumny = None
            wynik.append(linia)
            continue
        pola = s.strip("|").split("|")
        if kolumny is None:
            robocze = {"źródło", "źródła", "podstawa", "status", "wymagane"}
            kolumny = [i for i, pole in enumerate(pola) if pole.strip().casefold() not in robocze]
            # Jeśli pierwsza kolumna to numer `#`, etykietą pola jest druga kolumna.
            etykieta_idx = 1 if (len(kolumny) >= 2 and pola[kolumny[0]].strip() == "#") else 0
            wynik.append("|" + "|".join(pola[i] for i in kolumny if i < len(pola)) + "|")
            continue
        if all(re.fullmatch(r"\s*:?-{2,}:?\s*", pola[i]) for i in kolumny if i < len(pola)):
            wynik.append("|" + "|".join(pola[i] for i in kolumny if i < len(pola)) + "|")
            continue
        wybrane = []
        for nr, i in enumerate(kolumny):
            if i >= len(pola):
                continue
            kom = pola[i]
            if nr > etykieta_idx:
                ocz = ft.oczysc_fragment(kom.strip(), jest_komorka=True)
                wybrane.append(f" {ocz} " if ocz else " ")
            else:
                wybrane.append(kom)
        wynik.append("|" + "|".join(wybrane) + "|")
    return wynik


def _bez_pustych_naglowkow(linie: list[str]) -> list[str]:
    """Usuwa nagłówki, pod którymi po oczyszczeniu nie została żadna treść."""
    # Powtarzamy do zbieżności, gdyby usunięcie `###` opróżniło nadrzędny `##`.
    biezace = list(linie)
    while True:
        nowe: list[str] = []
        n = len(biezace)
        for i, linia in enumerate(biezace):
            m = RX_NAGLOWEK_DOWOLNY.match(linia.strip())
            if not m:
                nowe.append(linia)
                continue
            poziom = len(m.group(1))
            ma_tresc = False
            for j in range(i + 1, n):
                s = biezace[j].strip()
                if not s:
                    continue
                m_nast = RX_NAGLOWEK_DOWOLNY.match(s)
                if m_nast and len(m_nast.group(1)) <= poziom:
                    break
                ma_tresc = True
                break
            if ma_tresc:
                nowe.append(linia)
        if len(nowe) == len(biezace):
            break
        biezace = nowe
    # Usuń podwójne puste linie po wycięciu nagłówków.
    scalone: list[str] = []
    for l in biezace:
        if not l.strip() and (not scalone or not scalone[-1].strip()):
            continue
        scalone.append(l)
    return scalone


def oczysc_odpowiedzi(md: str) -> str:
    """Usuwa z `odpowiedzi-formularza*.md` sekcje i notatki robocze, które nie idą do formularza firmy."""
    if not md or not md.strip():
        return ""
    linie = md.splitlines()
    ma_podsekcje = any(re.match(r"^#{2,4}\s+", l.strip()) for l in linie)
    out: list[str] = []
    przed_pierwsza_h2 = ma_podsekcje
    pomijany_poziom: int | None = None
    pomijaj_do_naglowka = False
    pomijaj_akapit = False
    w_kodzie = False

    for linia in linie:
        s = linia.strip()
        if s.startswith("```"):
            if pomijany_poziom is None and not przed_pierwsza_h2 and not pomijaj_do_naglowka and not pomijaj_akapit:
                w_kodzie = not w_kodzie
                out.append(linia)
            continue
        if w_kodzie:
            out.append(linia)
            continue

        m_nag = RX_NAGLOWEK_DOWOLNY.match(s)
        if m_nag:
            poziom = len(m_nag.group(1))
            tytul = m_nag.group(2).strip()
            if poziom == 1 and przed_pierwsza_h2:
                continue
            przed_pierwsza_h2 = False
            pomijaj_do_naglowka = False
            pomijaj_akapit = False
            if pomijany_poziom is not None:
                if poziom > pomijany_poziom:
                    continue
                pomijany_poziom = None
            if _RX_ODP_SEKCJA_ROBOCZA.match(tytul) and not _RX_DECYZJA.search(tytul):
                pomijany_poziom = poziom
                continue
            if _RX_ODP_ETYKIETA_EN.match(tytul):
                continue
            out.append(ft.oczysc_naglowek(linia))
            continue

        if pomijany_poziom is not None:
            continue
        if przed_pierwsza_h2:
            if _RX_POLE_PRZED_SEKCJA.match(s):
                ocz = ft.oczysc_fragment(linia) if not s.startswith("|") else linia
                if ocz:
                    out.append(ocz)
                    out.append("")
            continue
        if pomijaj_do_naglowka:
            if RX_KRESKA.fullmatch(s):
                pomijaj_do_naglowka = False
            if not _RX_ODP_LINIA_EN.match(s):
                continue
            pomijaj_do_naglowka = False
        if pomijaj_akapit:
            if not s or RX_KRESKA.fullmatch(s):
                pomijaj_akapit = False
            continue
        if not s:
            if out and out[-1] != "":
                out.append("")
            continue
        if RX_KRESKA.fullmatch(s):
            continue
        if m_pl := _RX_ODP_BLOK_PL.match(s):
            if s[m_pl.end():].strip(" —–-:"):
                pomijaj_akapit = True
            else:
                pomijaj_do_naglowka = True
            continue
        if _RX_ODP_BLOK_UWAGA.match(s) and not (s.startswith("**Uwaga") and _RX_DECYZJA.search(s)):
            pomijaj_akapit = True
            continue
        if _RX_NIEOBECNE_POLE.search(s):
            continue
        if _RX_ODP_LINIA_META.match(s):
            continue
        if m_en := _RX_ODP_LINIA_EN.match(s):
            reszta = ft.oczysc_fragment(m_en.group(1).strip())
            if reszta:
                out.append(reszta)
            continue
        if s.startswith("|"):
            out.append(linia)
            continue
        if s.startswith(">"):
            out.append(linia)
            continue
        ocz = ft.oczysc_fragment(linia)
        if ocz:
            out.append(ocz)

    return "\n".join(_bez_pustych_naglowkow(_bez_kolumn_roboczych(out))).strip()
