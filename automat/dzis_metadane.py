"""Etykiety prezentacyjne ekranu Do zrobienia dla metadanych z portali."""

import re

from automat import oferty_filtry as of

_BRAK = {"any", "not applicable", "unspecified", "not specified", "n/a", "unknown", "other"}
_ZATRUDNIENIE = {
    "full time": "Pełny etat",
    "ft": "Pełny etat",
    "part time": "Część etatu",
    "pt": "Część etatu",
    "permanent": "Praca stała",
    "temporary": "Praca tymczasowa",
    "contract": "Kontrakt",
    "contractor": "Kontrakt",
    "kontrakt": "Kontrakt",
    "freelance": "Freelance",
    "fr": "Freelance",
    "internship": "Staż",
    "volunteer": "Wolontariat",
    "mandate contract": "Umowa zlecenie",
    "employment contract": "Umowa o pracę",
    "b2b": "B2B",
    "b2b contract": "B2B",
    "4 day week": "4-dniowy tydzień",
    "high salary": "Wysoka stawka",
    "relocation support": "Wsparcie relokacji",
    "bilingual": "Dwujęzyczna",
    "multilingual": "Wielojęzyczna",
}
_POZIOM = {
    "internship": "Staż",
    "entry level": "Początkujący",
    "junior": "Początkujący",
    "associate": "Poziom podstawowy",
    "mid": "Średni poziom",
    "mid level": "Średni poziom",
    "mid senior level": "Średni lub starszy poziom",
    "senior": "Starszy specjalista",
    "lead": "Lider",
    "expert": "Ekspert",
    "manager": "Menedżer",
    "director": "Dyrektor",
    "executive": "Kadra zarządzająca",
    "c level": "Kadra zarządzająca",
}
_MIEJSCE = {
    "remote": "Zdalnie",
    "fully remote": "W pełni zdalnie",
    "hybrid": "Hybrydowo",
    "on site": "Stacjonarnie",
    "onsite": "Stacjonarnie",
    "poland": "Polska",
    "poland (remote)": "Polska (zdalnie)",
    "europe": "Europa",
    "anywhere in the world": "Dowolny kraj",
}
_RX_UMOWA = re.compile(r"\b(B2B|UoP|UZ|UoD|Umowa o pracę|Pełny etat|Full[- ]time|Part[- ]time|Contract)\b", re.I)


def _tekst(wartosc) -> str:
    return " ".join(str(wartosc or "").split())


def _etykieta(wartosc: str, slownik: dict[str, str]) -> str:
    klucz = " ".join(re.sub(r"[-_]", " ", wartosc.casefold()).split())
    return "" if klucz in _BRAK else slownik.get(klucz, wartosc)


def branza(o: dict) -> str:
    # Starsze rekordy obu portali mają w tej kolumnie miasto z API.
    if (o.get("portal") or of.portal(o)) in {"justjoin", "rocketjobs"}:
        return ""
    return _tekst(o.get("industry"))


def umowa(o: dict) -> str:
    pola = (
        (o.get("employment_type"), _ZATRUDNIENIE),
        (o.get("seniority"), _POZIOM),
    )
    czesci = []
    for wartosc, slownik in pola:
        for czesc in re.split(r"\s*(?:[·,]|\s/\s)\s*", _tekst(wartosc)):
            if (etykieta := _etykieta(czesc, slownik)) and etykieta not in czesci:
                czesci.append(etykieta)
        if slownik is _ZATRUDNIENIE and not czesci and (m := _RX_UMOWA.search(stawka(o))):
            czesci.append(_etykieta(m[1], _ZATRUDNIENIE))
    return " · ".join(czesci)


def miejsce(o: dict) -> str:
    czesci = (_etykieta(_tekst(o.get(pole)), _MIEJSCE) for pole in ("work_mode", "lokalizacja"))
    return " / ".join(dict.fromkeys(czesc for czesc in czesci if czesc))


def stawka(o: dict) -> str:
    tekst = re.sub(r"(?<=\d)\s*[-–]\s*(?=\d|€|\$|£)", " – ", _tekst(o.get("salary")))
    tekst = re.sub(r"\bPLN\b", "zł", tekst, flags=re.I)
    tekst = re.sub(r"(?:/|\s+per\s+)(?:hours?|hourly|hr|h)\b", "/godz.", tekst, flags=re.I)
    tekst = re.sub(r"(?:/|\s+per\s+)(?:months?|monthly|mo)\b", "/mies.", tekst, flags=re.I)
    tekst = re.sub(r"(?:/|\s+per\s+)(?:years?|yearly|annual|yr)\b", "/rok", tekst, flags=re.I)
    tekst = re.sub(r"\(permanent\)", "(umowa o pracę)", tekst, flags=re.I)
    return re.sub(r"\(b2b\)", "(B2B)", tekst, flags=re.I)
