"""Rozpoznawanie etykiet pól formularza pytających wyłącznie o oczekiwania finansowe kandydata.

Reguła jest odwrócona (biała lista zamiast wyliczania wyjątków): kwota z `stale_odpowiedzi.pensja`
trafia do pola tylko wtedy, gdy etykieta zawiera dokładnie jedno dopasowanie oczekiwań finansowych,
nie pyta o obecne/poprzednie zarobki, a przed i po dopasowaniu zostają wyłącznie neutralne zwroty
pytające oraz kwalifikatory (waluta, netto/brutto, okres, forma umowy, znacznik wymagalności).
Każde pole łączone (np. pensja + okres wypowiedzenia lub data startu), pytanie o obecne zarobki,
walutę, formę umowy albo podwyżkę zwraca False i zostaje pytaniem blokującym do człowieka.
"""

from __future__ import annotations

import re

PENSJA = re.compile(
    r"\b(?:expected|desired|target|requested|preferred)\s+"
    r"(?:(?:annual|monthly|yearly|base|gross|net|hourly|daily|day|b2b|total)\s+){0,2}"
    r"(?:salary|compensation(?:\s+package)?|remuneration|earnings|"
    r"pay(?!\s+(?:date|day|frequency|method|schedule|cycle|period)\b))\b"
    r"|\b(?:expected|desired|target|requested|preferred)\s+"
    r"(?:(?:annual|monthly|yearly|base|gross|net|b2b)\s+)?"
    r"(?:hourly|daily|day|monthly|b2b|pay|billing|consulting|contractor|freelance)\s+rate\b"
    r"|\b(?:(?:annual|monthly|yearly|base|gross|net|total)\s+)?"
    r"(?:salary|compensation|pay|financial|remuneration)\s+"
    r"(?:expectation\w*|requirement\w*|range\s+expectation\w*)\b"
    r"|\b(?:hourly|daily|day|monthly)\s+rate\b"
    r"|\b(?:oczekiwa[nń]\w*|preferowan\w*|pożądan\w*|pozadan\w*|docelow\w*)"
    r"(?:\s+(?:dot\.|dotycząc\w*|dotyczac\w*|co\s+do|w\s+zakresie|miesięczn\w*|miesieczn\w*|"
    r"roczn\w*|godzinow\w*|dzienn\w*|netto|brutto|b2b|uop)){0,3}"
    r"\s+(?:finansow\w*|płacow\w*|placow\w*|wynagrodz\w*|pensj\w*|zarobk\w*|stawk\w*(?!\s+vat\b))\b"
    r"|\b(?:wynagrodz\w*|pensj\w*|zarobk\w*|stawk\w*(?!\s+vat\b))"
    r"(?:\s+(?:miesięczn\w*|miesieczn\w*|roczn\w*|godzinow\w*|dzienn\w*|netto|brutto|b2b|uop)){0,2}"
    r"\s+(?:oczekiwan\w*|preferowan\w*|pożądan\w*|pozadan\w*|docelow\w*)\b",
    re.IGNORECASE,
)
PENSJA_GOLA_STAWKA = re.compile(r"^(?:hourly|daily|day|monthly)\s+rate$", re.IGNORECASE)
_PRZED_WSTEP = (
    r"(?:"
    r"what(?:'s|’s|\s+is|\s+are)"
    r"|(?:please\s+)?(?:state|share|provide|enter|indicate|specify|list|tell\s+us|let\s+us\s+know)"
    r"|jaki[ea]?\s+(?:s[aą]|jest|masz)"
    r"|(?:prosz[eę]|prosimy)\s+(?:o\s+podanie|poda[cć]|wpisa[cć]|okre[sś]li[cć])"
    r"|podaj|wpisz|okre[sś]l"
    r")"
)
_PRZED_ZAIMEK = r"(?:your|the|twoj[eaąy]?|twoich|swoj[eaąy]?|swoich|pana\s*/\s*pani)"
_PRZED_MOD = (
    r"(?:min\.?|minimum|minimaln\w*|max\.?|maximum|maksymaln\w*|"
    r"approx\.?|approximate|orientacyjn\w*|przybli[zż]on\w*|"
    r"annual|monthly|yearly|gross|net|total|"
    r"miesi[eę]czn\w*|roczn\w*|netto|brutto|b2b|uop)"
)
_PRZED_AKTUALNE = r"(?:current|aktualn\w*|bie[zż][aą]c\w*)"


def _wzor_przed(z_aktualne: bool) -> re.Pattern:
    mod = f"(?:{_PRZED_MOD}|{_PRZED_AKTUALNE})" if z_aktualne else _PRZED_MOD
    return re.compile(
        rf"^(?:{_PRZED_WSTEP})(?:\s+{_PRZED_ZAIMEK})?(?:\s+{mod}){{0,2}}$"
        rf"|^(?:{_PRZED_ZAIMEK})(?:\s+{mod}){{0,2}}$"
        rf"|^(?:{mod})(?:\s+{mod})?$",
        re.IGNORECASE,
    )


PRZED_PENSJA = _wzor_przed(True)
PRZED_PENSJA_STAWKA = _wzor_przed(False)
_PO_KWALIFIKATOR = (
    r"(?:"
    r"for\s+(?:this|the)\s+(?:role|position|job)"
    r"|na\s+(?:to\s+stanowisko|tym\s+stanowisku)|dla\s+(?:tej\s+roli|tego\s+stanowiska)"
    r"|w\s+skali\s+(?:miesi[aą]ca|roku)"
    r"|(?:before|after)\s+tax|pre-?tax|post-?tax"
    r"|(?:\+|plus|bez|z)\s*vat\b"
    r"|umow[aęy]\s+o\s+prac[eę]"
    r"|(?:in|w)\s+(?:pln|eur|usd|gbp|chf|cad|aud|czk|sek|nok|dkk|z[łl]\.?|[$€£])"
    r"|per\s+(?:annum|year|yr|month|mo|hour|hr|day|week)"
    r"|na\s+(?:rok|miesi[aą]c|godzin[eę]|dzie[nń]|tydzie[nń])"
    r"|range|przedzia[łl]|wide[łl]ki"
    r"|pln|eur|usd|gbp|chf|cad|aud|czk|sek|nok|dkk|z[łl]\.?|[$€£]"
    r"|net|gross|netto|brutto"
    r"|annual(?:ly)?|yearly|year|yr|p\.a\.?|pa|monthly|month|mo|hourly|hour|hr|h|daily|day|weekly|week"
    r"|roczn[aey]|rocznie|rok|miesi[eę]czn[aey]|miesi[eę]cznie|miesi[aą]c|mies\.?|m-c|mc"
    r"|godzinow[aey]|godzinowo|godz\.?|dzienn[aey]|dziennie|dzie[nń]"
    r"|b2b|uop|uz|uod|fvat|fv|faktura"
    r"|optional|required|opcjonaln[ae]|opcjonalnie|wymagan[ae]"
    r")"
)
_PO_SEP = r"(?: ?[/,:–—-]+ ?| )"
PO_PENSJA = re.compile(
    rf"^{_PO_KWALIFIKATOR}(?:{_PO_SEP}{_PO_KWALIFIKATOR})*$",
    re.IGNORECASE,
)
_FORMA_UMOWY = r"(?:b2b|uop|uz|uod|umow[aęy]\s+o\s+prac[eę])"
WYBOR_UMOWY = re.compile(rf"\b{_FORMA_UMOWY}\s*/\s*{_FORMA_UMOWY}\b", re.IGNORECASE)
OBECNA_PENSJA = re.compile(
    r"\b(?:current|previous|prior|past|present|last|existing)"
    r"(?:(?:\s+(?:and|or)\s+|\s*/\s*)\w+)*\s+"
    r"(?:(?:annual|monthly|base|gross|net|hourly|daily|day|b2b)\s+){0,2}"
    r"(?:salary|pay|compensation|remuneration|rate|package|earnings)\b"
    r"(?!\s+(?:expectation|requirement))"
    r"|\b(?:currently|presently|previously|formerly)\s+"
    r"(?:earn\w*|mak\w*|paid|receiv\w*|get\w*|charg\w*|bill\w*)\b"
    r"|\b(?:earn\w*|made|paid|receiv\w*|charg\w*|bill\w*)\s+"
    r"(?:currently|presently|previously|formerly|today|now|in\s+your\s+(?:current|last|previous|most\s+recent))\b"
    r"|\b(?:salary|pay|compensation)\s+history\b"
    r"|\b(?:obecn\w*|aktualn\w*|dotychczasow\w*|poprzedni\w*|ostatni\w*)"
    r"(?:(?:\s+(?:i|lub|albo)\s+|\s*/\s*)\w+)*\s+"
    r"(?:(?:miesięczn\w*|miesieczn\w*|roczn\w*|godzinow\w*|dzienn\w*|netto|brutto|b2b)\s+){0,2}"
    r"(?:wynagrodz\w*|pensj\w*|zarobk\w*|stawk\w*)\b"
    r"|\b(?:obecn\w*|aktualn\w*|dotychczasow\w*|poprzedni\w*|ostatni\w*)\s+"
    r"(?:zarabi\w*|otrzym\w*|dostaj\w*|pobier\w*|faktur\w*)\b"
    r"|\b(?:zarabi\w*|otrzym\w*|dostaj\w*|faktur\w*)\s+"
    r"(?:obecn\w*|aktualn\w*|dotychczasow\w*|teraz|poprzedni\w*|ostatni\w*)\b"
    r"|\bhistori\w*\s+(?:wynagrodz\w*|pensj\w*|zarobk\w*)\b",
    re.IGNORECASE,
)


def dotyczy_pensji(etykieta: str) -> bool:
    """Rozpoznaje także pola łączone i pytania o dotychczasowe zarobki."""
    tekst = " ".join(etykieta.split())
    return bool(PENSJA.search(tekst) or OBECNA_PENSJA.search(tekst))


def pytanie_o_pensje(etykieta: str) -> bool:
    """Czy etykieta pyta wyłącznie o oczekiwania finansowe (bez pól łączonych, obecnych zarobków i innej treści)."""
    tekst = " ".join(str(etykieta or "").split())
    if not tekst or tekst.count("?") > 1 or OBECNA_PENSJA.search(tekst):
        return False
    dopasowania = list(PENSJA.finditer(tekst))
    if len(dopasowania) != 1:
        return False
    m = dopasowania[0]
    przed = " ".join(tekst[: m.start()].strip(" *").split())
    gola_stawka = bool(PENSJA_GOLA_STAWKA.fullmatch(m.group(0)))
    if przed and not (PRZED_PENSJA_STAWKA if gola_stawka else PRZED_PENSJA).fullmatch(przed):
        return False
    dopisek = tekst[m.end() :]
    if dopisek.startswith("?"):
        dopisek = dopisek[1:]
    po = re.sub(r"[()\[\]]", " ", dopisek)
    po = " ".join(po.split()).rstrip(" .:*?,–—-").lstrip(" :*–—-")
    if WYBOR_UMOWY.search(po):
        return False
    return not po or bool(PO_PENSJA.fullmatch(po))
