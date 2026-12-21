"""Wykrywanie sprzeczności między faktami i zakazami (`⛔`) pod tą samą pogrubioną nazwą w bazie faktów.

Baza celowo trzyma pod jedną nazwą opis doświadczenia oraz granicę jego szczegółowości (np. zakaz dopisywania
liczb, kwot, nazw klientów albo wyższego poziomu języka). Ten moduł odróżnia takie ograniczenie szczegółów
od zakazu zaprzeczającego samemu faktowi albo zakazującego deklarowania go w całości.
"""

from __future__ import annotations

import re

from automat import baza_czytaj as bc
from automat import baza_wyciag as bw

RX_POZIOM_JEZYKA = re.compile(r"\b[abc][12]\b")
RX_CZESC_ZAKAZANA = re.compile(r"\b(?:nie|nigdy|zakaz\w*|bez|brak)\b.*")
RX_ROZDZIEL_ZDANIA = re.compile(r"[;.!?]+\s*|\s+-\s+")
RX_ZAKAZ_DEKLARACJI = re.compile(
    r"^(?:(?:nigdy|w cv|w dokumentach|w ofercie)\s+)*"
    r"(?:nie (?:deklarowac|deklaruj|podawac|podawaj|wpisywac|wpisuj|wymieniac|wymieniaj|"
    r"pisac|pisz|wspominac|wspominaj|sugerowac|sugeruj|uzywac|uzywaj|przypisywac|przypisuj)"
    r"|nie wolno (?:deklarowac|podawac|wpisywac|wymieniac|pisac|wspominac|sugerowac|uzywac|przypisywac)"
    r"|zakaz (?:deklarowania|podawania|wpisywania|wymieniania|pisania|uzywania))"
    r"(?:,?\s+(.*))?$"
)
RX_KONTEKST_CV = re.compile(
    r"\b(?:w cv|do cv|w ofercie|w dokumentach|w liscie(?: motywacyjnym)?|"
    r"w ogole|nigdy|w zadnym (?:razie|wypadku|cv)|sobie)\b"
)
CELE_OGOLNE = frozenset({
    "",
    "tego",
    "o tym",
    "go",
    "jej",
    "ich",
    "tego doswiadczenia",
    "doswiadczenia",
    "znajomosci",
    "umiejetnosci",
    "tej umiejetnosci",
    "tej technologii",
    "tego narzedzia",
    "tego tematu",
    "tego faktu",
})
RX_ZAPRZECZENIE = re.compile(
    r"^(?:(?:nigdy\s+)?nie (?:ma|mial[ae]?|zna|umie|potraf\w*|posiad\w*|pracow\w*|uzywa\w*|"
    r"prowadz\w*|budow\w*|program\w*|pis\w*|projekt\w*|wdraz\w*|wdroz\w*|robi\w*)\b"
    r"|brak\b|(?:bez|zero) doswiadczenia\b)"
)
RX_NIE_PODANO = re.compile(
    r"^(?:brak|nie (?:ma|mial[ae]?))\s+"
    r"(?:(?:dokladn\w*|konkretn\w*|tward\w*|formaln\w*|oficjaln\w*)\s+)?"
    r"(?:danych|informacji|potwierdzenia|liczb\w*|kwot\w*|procent\w*|budzet\w*|"
    r"wynik\w*|metryk\w*|statystyk\w*|skali|nazw\w*|dat\w*|certyfikat\w*|"
    r"dyplom\w*|zgody|dostepu|link\w*|dowod\w*|szczegol\w*)\b"
)


def _opis(wpis: dict) -> str:
    tresc = bc.RX_NAZWA.sub("", wpis["tresc"], count=1)
    return bw.normalizuj(tresc.lstrip(" —–:-"))


def _pasuje_do_nazwy(cel: str, nazwa: str) -> bool:
    if not cel or not nazwa:
        return False
    if cel == nazwa:
        return True
    if " " not in nazwa and " " not in cel and len(nazwa) >= 4:
        return cel.startswith(nazwa[:-1]) and len(cel) <= len(nazwa) + 3
    return False


def _cel_ogolny(reszta: str | None, nazwa: str) -> bool:
    """Czy zakaz deklaracji obejmuje cały temat, a nie jego szczegół albo poziom."""
    if not reszta:
        return True
    cel = re.sub(r"\s+", " ", RX_KONTEKST_CV.sub("", reszta)).strip(" ,")
    cel = re.sub(r"^(?:o|na temat) ", "", cel)
    if cel in CELE_OGOLNE or _pasuje_do_nazwy(cel, nazwa):
        return True
    for prefiks in (
        "znajomosci ",
        "obslugi ",
        "uzycia ",
        "uzywania ",
        "doswiadczenia w ",
        "doswiadczenia z ",
    ):
        if cel.startswith(prefiks) and _pasuje_do_nazwy(cel[len(prefiks):].strip(), nazwa):
            return True
    return False


def _poziomy_zakazane(zdanie: str) -> set[str]:
    """Poziomy języka z zakazanej części zdania (np. „tylko B2, nie deklaruj C1” → {c1})."""
    m = RX_CZESC_ZAKAZANA.search(zdanie)
    if m:
        return set(RX_POZIOM_JEZYKA.findall(m.group(0)))
    if zdanie.startswith(("tylko ", "potwierdz", "faktyczn")):
        return set()
    return set(RX_POZIOM_JEZYKA.findall(zdanie))


def zaprzecza_faktowi(fakt: dict, zakaz: dict) -> bool:
    """Rozpoznaj zaprzeczenie doświadczeniu lub zakaz deklarowania go w całości."""
    opis_faktu, opis_zakazu = _opis(fakt), _opis(zakaz)
    poziomy_faktu = set(RX_POZIOM_JEZYKA.findall(opis_faktu))
    fakt_jest_zaprzeczeniem = bool(RX_ZAPRZECZENIE.match(opis_faktu))
    nazwa = bw.normalizuj(fakt["nazwa"])
    for zdanie in RX_ROZDZIEL_ZDANIA.split(opis_zakazu):
        zdanie = zdanie.strip(" .!?")
        if not zdanie:
            continue
        poziomy_zakazu = _poziomy_zakazane(zdanie)
        if poziomy_faktu and poziomy_zakazu:
            if poziomy_faktu & poziomy_zakazu:
                return True
            continue
        deklaracja = RX_ZAKAZ_DEKLARACJI.fullmatch(zdanie)
        if deklaracja:
            if _cel_ogolny(deklaracja[1], nazwa):
                return True
            continue
        if (
            RX_ZAPRZECZENIE.match(zdanie)
            and not RX_NIE_PODANO.match(zdanie)
            and not fakt_jest_zaprzeczeniem
        ):
            return True
    return False


def sprzecznosci(wpisy: list[dict]) -> list[dict]:
    """Pierwsza sprzeczna para faktu i zakazu pod daną nazwą, w kolejności bazy.

    Wspólna nazwa może łączyć opis doświadczenia z granicą jego szczegółowości.
    Sam zakaz podawania szczegółów nie zaprzecza doświadczeniu.
    """
    fakty: dict[str, list[dict]] = {}
    zakazy: dict[str, list[dict]] = {}
    for w in wpisy:
        if not w["nazwa"]:
            continue
        klucz = bw.normalizuj(w["nazwa"])
        if not w["znacznik"]:
            fakty.setdefault(klucz, []).append(w)
        elif w["znacznik"] == bc.ZAKAZ:
            zakazy.setdefault(klucz, []).append(w)
    wynik = []
    for k, lista_faktow in fakty.items():
        para = next(
            ((f, z) for f in lista_faktow for z in zakazy.get(k, []) if zaprzecza_faktowi(f, z)),
            None,
        )
        if para:
            wynik.append({"nazwa": para[0]["nazwa"], "fakt": para[0], "zakaz": para[1]})
    return wynik
