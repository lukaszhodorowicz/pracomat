"""Propozycja rozmowy „Czego szukasz” bez odrzuconych stanowisk i wzorce pokazywane w rozmowie zwykłymi słowami.

`odsiej` usuwa ze stanowisk LinkedIna, fraz Pracuj.pl i fraz zagranicznych pozycje, które odrzuciłby filtr tytułu czujki
(`czujka.filtry.czarna`, ta sama funkcja co przy ofertach) dla słów odrzuconych szczebli i słów odrzucenia z pytań CV.
Grupa LinkedIna pusta po odsiewie znika. Lista powodów to pary (opis zwykłymi słowami, słowa tytułu) z
`start_rozmowa_zapis.powody_odrzucenia`, więc ten moduł nie zna żadnego słowa ani szczebla.

`tekstem` zamienia wzorzec z ustawień na zwykłe słowa dla rozmowy: „rozrachun*” → „rozrachun…”, „*biuro rachunkowe*” →
„biuro rachunkowe”. Zapis do plików ustawień dalej dostaje wzorce.
"""

from __future__ import annotations

import re

from czujka.filtry import czarna

RX_OBA = re.compile(r"\*([^*\n,;:„”()]+?)\*")  # „*fragment*”: samo słowo albo fraza
RX_KONIEC = re.compile(r"(\w)\*")  # „początek*”: początek słowa z wielokropkiem
RX_POCZATEK = re.compile(r"\*(\w)")  # „*koniec”: koniec słowa z wielokropkiem
POMIJAM = "Pomijam "  # początek zdania o pominiętych pozycjach
STANOWISKA = "stanowiska "  # początek opisu odrzuconego szczebla (`start_rozmowa_zapis.powody_odrzucenia`)


def tekstem(tekst) -> str:
    """Tekst bez składni wzorca: gwiazdki po obu stronach znikają, gwiazdka przy jednym końcu staje się wielokropkiem."""
    t = RX_OBA.sub(r"\1", str(tekst))
    t = RX_POCZATEK.sub(r"…\1", RX_KONIEC.sub(r"\1…", t))
    return t.replace("*", "")


def _powod(pozycja: str, powody) -> str:
    """Opis pierwszego powodu, którego słowa odrzuciłyby tytuł `pozycja` w filtrze czujki; pusty napis, gdy żaden."""
    for opis, slowa in powody:
        if czarna(str(pozycja), {"tytul_zakazane": list(slowa)}):
            return opis
    return ""


def odsiej(p: dict, powody) -> tuple[dict, list[tuple[str, str]]]:
    """(propozycja bez odrzuconych pozycji, [(pozycja, opis powodu)]); wejściowa propozycja się nie zmienia."""
    powody = [(o, s) for o, s in powody or () if s]
    if not powody or not p:
        return dict(p or {}), []
    pominiete: dict[str, tuple[str, str]] = {}  # ta sama nazwa na kilku portalach (bez wielkości liter) raz

    def zostaw(lista) -> list:
        wynik = []
        for x in lista or ():
            if opis := _powod(x, powody):
                pominiete.setdefault(str(x).casefold(), (x, opis))
            else:
                wynik.append(x)
        return wynik

    nowa = dict(p)
    if "linkedin" in p:
        grupy = [{**g, "stanowiska": zostaw(g.get("stanowiska"))} for g in p.get("linkedin") or []]
        nowa["linkedin"] = [g for g in grupy if g["stanowiska"]]
    for klucz in ("pracuj", "zagraniczne"):
        if klucz in p:
            nowa[klucz] = zostaw(p.get(klucz))
    return nowa, list(pominiete.values())


def _i(elementy: list[str]) -> str:
    return " i ".join([", ".join(elementy[:-1]), elementy[-1]]) if len(elementy) > 1 else "".join(elementy)


def zdanie(pominiete: list[tuple[str, str]]) -> str:
    """Jedno zdanie o pominiętych pozycjach, np. „Pomijam Chief Accountant: odrzucasz stanowiska dyrektorskie.”."""
    if not pominiete:
        return ""
    opisy, rodzaje = [], []  # „stanowiska dyrektorskie” i „stanowiska seniorskie” → „stanowiska dyrektorskie i seniorskie”
    for o in dict.fromkeys(o for _, o in pominiete):
        if o.startswith(STANOWISKA):
            if not rodzaje:
                opisy.append(STANOWISKA)
            rodzaje.append(o[len(STANOWISKA):])
        else:
            opisy.append(o)
    opisy = [STANOWISKA + _i(rodzaje) if o == STANOWISKA else o for o in opisy]
    return f"{POMIJAM}{_i([tekstem(x) for x, _ in pominiete])}: odrzucasz {_i(opisy)}."
