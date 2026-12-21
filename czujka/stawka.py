"""Stawka z treści ogłoszenia: surowy cytat do pola `salary`, gdy portal go nie podał (LinkedIn nie podaje widełek).

Przeniesione 1:1 z węzła n8n „Stawka z opisu” i `bin/stawki-z-opisu.py` (decyzja właściciela 28.08.2026): do pola idzie
cytat z ogłoszenia, niczego nie przeliczamy, ZERO wywołań modelu, niepustego `salary` nie nadpisujemy. Kolejność wzorców
ma znaczenie: pierwszy trafiony wygrywa, zakresy stoją przed pojedynczymi kwotami.
"""

from __future__ import annotations

import re

from automat.polityka_stawki import DNI_MIESIACA, GODZINY_MIESIACA, kursy

LICZBA = r"(?<![\d.,])\d{1,3}(?:[\s  .,]?\d{3})*(?:[.,]\d{1,2})?(?!\d)"
WALUTA = r"(?:zł|PLN|EUR|USD|€|\$|GBP)"
OKRES = (
    r"(?:/\s*(?:h|godz\.?|godzin[ęy]?|dzień|dniówk[ęa]|miesiąc|mies\.?|rok|month|year|hour|day)|"
    r"\s*(?:miesięcznie|rocznie|dziennie|godzinowo|monthly|yearly|annually|per\s+(?:hour|day|month|year)|"
    r"netto|brutto|gross|net))"
)
WZORCE = [
    re.compile(w, re.I)
    for w in (
        rf"(?:od\s*)?{LICZBA}\s*[-–—]\s*{LICZBA}\s*tys(?:\.|iąc\w*)?\s*(?:{WALUTA})?\s*(?:netto|brutto|na rękę|\+\s*VAT)?",
        rf"od\s*{LICZBA}\s*(?:{WALUTA})?\s*do\s*{LICZBA}\s*{WALUTA}?\s*(?:netto|brutto|gross|net)?(?:{OKRES})?",
        rf"{LICZBA}\s*{WALUTA}?\s*[-–—]\s*{LICZBA}\s*{WALUTA}\s*(?:\([^)]{{0,40}}\))?",
        rf"{LICZBA}\s*[-–—]\s*{LICZBA}\s*{WALUTA}\s*(?:netto|brutto|gross)?\s*(?:\+\s*VAT)?{OKRES}?",
        rf"{LICZBA}\s*k\s*[-–—]\s*{LICZBA}\s*k\s*{WALUTA}",
        rf"{LICZBA}\s*tys(?:\.|iąc\w*)?\s*{WALUTA}?\s*(?:netto|brutto|na rękę)",
        rf"{LICZBA}\s*{WALUTA}\s*(?:netto|brutto|gross|net)?\s*(?:\+\s*VAT)?{OKRES}",
    )
]
O_PLACY = re.compile(
    r"wynagrodzeni|stawk|widełk|zarobk|salary|compensation|pay range|remuneration|rate\b",
    re.I,
)
CYTAT_BEZ_WALUTY = re.compile(rf"{WALUTA}|tys|\bk\b", re.I)
ZAKRES_LAT = re.compile(r"^(19|20)\d{2}\s*[-–—]\s*(19|20)\d{2}$")


def _duza(cytat: str) -> bool:
    """Kwota z „tys.”, „k” albo co najmniej czterocyfrowa."""
    if re.search(r"tys|\dk\b", cytat, re.I):
        return True
    m = re.search(r"\d[\d\s  .,]*", cytat)
    return len(re.sub(r"\D", "", m.group(0))) >= 4 if m else False


def stawka_z_opisu(opis: str) -> str:
    """Pierwszy cytat stawki z opisu albo pusty tekst.

    Kwota musi stać przy słowie o wynagrodzeniu albo sama sięgać tysiąca (inaczej łapiemy dopłatę do karty sportowej);
    bez waluty i bez „tys.”/„k” to zwykle godziny pracy albo lata stażu.
    """
    if not opis:
        return ""
    for wzorzec in WZORCE:
        for m in wzorzec.finditer(opis):
            okno = opis[max(0, m.start() - 160) : m.end() + 60]
            if not (O_PLACY.search(okno) or _duza(m.group(0))):
                continue
            cytat = re.sub(r"\s+", " ", m.group(0)).strip()
            if ZAKRES_LAT.match(cytat) or len(cytat) > 120:
                continue
            if not CYTAT_BEZ_WALUTY.search(cytat):
                continue
            return cytat
    return ""


# Przeliczenie cytatu na dwie liczby miesięczne (węzeł n8n „Stawka z opisu”, druga połowa): do filtrowania ofert progiem
# pensji w raporcie ofert. Cytat w `salary` zostaje nietknięty; kursy i mnożniki 1:1 z węzła.
def _jednostka(c: str) -> str:
    t = c.lower()
    if re.search(r"/\s*h\b|godz|hour|hourly|godzinowo", t):
        return "h"
    if re.search(r"dzień|dzien|dniów|day|daily|dziennie", t):
        return "dzien"
    if re.search(r"rok|rocznie|year|annual|/\s*yr", t):
        return "rok"
    return "miesiac"


def _js_round(x: float) -> int:
    """Math.round z JS (połówki w górę), nie zaokrąglanie bankowe Pythona."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def stawka_miesieczna(cytat: str, ustawienia=None) -> tuple:
    """(od, do) w zł miesięcznie z cytatu stawki albo (None, None); odpowiednik `przelicz()` z węzła n8n."""
    if not cytat:
        return None, None
    liczby = []
    for m in re.finditer(r"\d[\d\s  .,]*", cytat):
        czysta = re.sub(r"\D", "", re.sub(r"[.,]\d{2}$", "", m.group(0).strip()))
        if czysta:
            liczby.append(int(czysta))
    if re.search(r"\dk\b|\d\s*k\b", cytat, re.I):
        liczby = [n * 1000 if n < 1000 else n for n in liczby]
    if re.search(r"tys", cytat, re.I):
        liczby = [n * 1000 if n < 1000 else n for n in liczby]
    if any(n >= 100 for n in liczby):
        liczby = [n for n in liczby if n >= 100]  # „b2b” to nie kwota
    liczby = liczby[:2]
    if not liczby:
        return None, None
    ustawienia = ustawienia or {}
    przeliczniki = kursy(ustawienia)
    t = cytat.lower()
    kurs = przeliczniki["eur"] if "eur" in t or "€" in cytat else przeliczniki["usd"] if "usd" in t or "$" in cytat else przeliczniki["gbp"] if "gbp" in t or "£" in cytat else 1
    jednostka = _jednostka(cytat)
    if jednostka == "miesiac":
        najmniejsza = min(liczby)
        if najmniejsza < 400:
            jednostka = "h"
        elif najmniejsza < 2500:
            jednostka = "dzien"
        elif najmniejsza * kurs > 60000:
            jednostka = "rok"  # próg roczny liczymy po kursie: „44 800 € gross” to 190 tys. zł
    mnoznik = {
        "h": ustawienia.get("godziny_miesiaca", GODZINY_MIESIACA),
        "dzien": ustawienia.get("dni_miesiaca", DNI_MIESIACA),
        "miesiac": 1,
        "rok": 1 / 12,
    }
    kw = sorted(_js_round(n * mnoznik[jednostka] * kurs) for n in liczby)
    return kw[0], kw[-1]
