"""Wymagania kluczowe i mile widziane z pól, które portale podają osobno (bez modelu i bez list słów).

Wzór: prototyp etapu 1, `wymagania_portali.py:65-79` i `wymagania.py:14-50`. Dane pochodzą z tej samej odpowiedzi,
którą krok 0 odsiewu pobrał dla rekordu oferty (`odsiew/oferta_pobranie.py`), bez drugiego zapytania:
- pracuj.pl: sekcje ogłoszenia złożone z `textSections` danych strony (`pracuj_sekcje`);
- NoFluffJobs: `requirements.musts` / `requirements.nices` z API ogłoszenia (`nofluff_wymagania`);
- justjoin.it i rocketjobs.pl: `requiredSkills` / `niceToHaveSkills` z danych strony (`umiejetnosci_strony`);
- pozostałe źródła: pola `skills`, `qualifications`, `educationRequirements` bloku JobPosting, gdy są.
Źródło z polem portalu zachowuje nazwę źródła także przy pustych listach; pozostałe bez pozycji dostają powód braku.
Błąd pobrania albo odczytu pola daje puste listy i powód „pole portalu niedostępne: …”, nigdy wyjątek.
"""

from __future__ import annotations

import json
import re

from automat import slad

WEZEL = "Oferta: wymagania z pól portalu (bez modelu)"
KLUCZ_BLEDU = "blad_pol_portalu"
BRAK = "portal nie podaje wymagań w osobnych polach"
NIEDOSTEPNE = "pole portalu niedostępne: "
POLA_WYMAGAN = {"wymagania_kluczowe": list, "wymagania_mile": list, "wymagania_zrodlo": str, "wymagania_brak": str}

# Nagłówki sekcji pracuj.pl (z `SEKCJE_PRACUJ` w bin/dociagnij_opisy.py) -> lista wyniku: 0 kluczowe, 1 mile, None inne.
_SEKCJE_PRACUJ = {
    "O projekcie": None, "Twój zakres obowiązków": None, "Nasze wymagania": 0, "Mile widziane": 1,
    "Technologie wymagane": 0, "Technologie mile widziane": 1, "Organizacja pracy": None, "Praktyki rozwoju": None,
    "To oferujemy": None, "Benefity": None, "Etapy rekrutacji": None, "O firmie": None,
}  # fmt: skip  nazwy sekcji układu strony pracuj.pl, nie słowa dopasowywane do ofert
# Pola danych strony justjoin.it / rocketjobs.pl (Next.js, cudzysłowy z ukośnikiem) -> lista wyniku.
_UMIEJETNOSCI = {"requiredSkills": 0, "niceToHaveSkills": 1}
_WZOR_UMIEJETNOSCI = r'\\"{pole}\\":(\[(?:[^\[\]])*\])'
_POLA_JOBPOSTING = {"skills": 1, "qualifications": 1, "educationRequirements": 1}  # klucze schema.org JobPosting
# Źródło -> klucz danych pola portalu w surowych danych pobrania i opis źródła wymagań (teksty z prototypu).
ZRODLA = {
    "pracuj": ("pracuj_sekcje", "pracuj.pl: sekcje ogłoszenia (Nasze wymagania, Technologie wymagane / Mile widziane, "
                                "Technologie mile widziane)"),
    "nofluffjobs": ("nofluff_wymagania", "NoFluffJobs API: requirements.musts / requirements.nices"),
    "justjoin": ("umiejetnosci_strony", "justjoin: dane strony ogłoszenia (requiredSkills / niceToHaveSkills)"),
    "rocketjobs": ("umiejetnosci_strony", "rocketjobs: dane strony ogłoszenia (requiredSkills / niceToHaveSkills)"),
}
ZRODLO_JOBPOSTING = "blok JobPosting (schema.org): skills / qualifications / educationRequirements"


def opis_bledu(e: BaseException) -> str:
    """Opis wyjątku do powodu braku (jak prototyp: nazwa typu i do 120 znaków treści)."""
    return f"{type(e).__name__}: {str(e)[:120]}"


def umiejetnosci_strony(strona: str) -> dict:
    """`requiredSkills` / `niceToHaveSkills` z danych strony justjoin.it / rocketjobs.pl; wyjątek, gdy pól nie ma."""
    wynik = {}
    for pole in _UMIEJETNOSCI:
        m = re.search(_WZOR_UMIEJETNOSCI.format(pole=pole), strona or "")
        if m:
            wynik[pole] = json.loads(m.group(1).replace('\\"', '"'))
    if not wynik:
        raise ValueError("na stronie nie ma pól requiredSkills / niceToHaveSkills")
    return wynik


def pola_strony(zrodlo: str, strona: str) -> dict:
    """Dane pól wymagań z pobranej strony (justjoin.it, rocketjobs.pl) albo `{KLUCZ_BLEDU: powód}`; bez wyjątków."""
    if ZRODLA.get(zrodlo, ("",))[0] != "umiejetnosci_strony":
        return {}
    try:
        return {"umiejetnosci_strony": umiejetnosci_strony(strona)}
    except Exception as e:  # noqa: BLE001 — błąd odczytu pola: powód braku przy tej jednej ofercie
        return {KLUCZ_BLEDU: opis_bledu(e)}


def _pracuj(opis):
    """Listy z sekcji pracuj.pl w złożonym opisie („Nasze wymagania: a · b · c Mile widziane: …”)."""
    wynik = ([], [])
    kawalki = re.split(rf"({'|'.join(map(re.escape, _SEKCJE_PRACUJ))}):", opis)
    for naglowek, tresc in zip(kawalki[1::2], kawalki[2::2]):
        if _SEKCJE_PRACUJ[naglowek] is not None:
            wynik[_SEKCJE_PRACUJ[naglowek]].extend(e.strip(" .·") for e in tresc.split(" · ") if e.strip(" .·"))
    return wynik


def _nofluff(dane):
    return [x.get("value", "") for x in dane.get("musts") or []], [x.get("value", "") for x in dane.get("nices") or []]


def _umiejetnosci(dane):
    wynik = ([], [])
    for pole, grupa in _UMIEJETNOSCI.items():
        for x in dane.get(pole) or []:
            wynik[grupa].append(f"{x.get('name')}" + (f" (poziom {x.get('level')})" if x.get("level") else ""))
    return wynik


def _jobposting(jp):
    wynik = []
    for pole in _POLA_JOBPOSTING:
        v = jp.get(pole)
        for x in v if isinstance(v, list) else [v] if v else []:
            wynik.append(f"{pole}: {x.get('name') or x.get('credentialCategory') or x if isinstance(x, dict) else x}")
    return wynik


_ODCZYT = {"pracuj_sekcje": _pracuj, "nofluff_wymagania": _nofluff, "umiejetnosci_strony": _umiejetnosci}


def _wymagania(zrodlo, surowe, blad):
    if surowe.get(KLUCZ_BLEDU):
        return [], [], "", NIEDOSTEPNE + str(surowe[KLUCZ_BLEDU])
    klucz, opis_zrodla = ZRODLA.get(zrodlo, (None, ZRODLO_JOBPOSTING))
    if klucz is None:
        kluczowe = _jobposting(surowe.get("jobposting") or {})
        return (kluczowe, [], opis_zrodla, "") if kluczowe else ([], [], "", BRAK)
    if klucz not in surowe:
        return [], [], "", NIEDOSTEPNE + (blad or "dane pola nie zostały pobrane")
    return (*_ODCZYT[klucz](surowe[klucz]), opis_zrodla, "")


@slad.wezel(WEZEL, pomin=("rekord", "surowe"))
def wymagania_oferty(rekord, surowe, blad=None):
    """(kluczowe, mile widziane, źródło, powód braku) z rekordu i surowych danych tego samego pobrania.

    `blad` to błąd pobrania (`oferta_pobranie.pobierz`); dotyczy pola tylko wtedy, gdy jego danych brak.
    """
    zrodlo = str(rekord.get("zrodlo") or "").replace("czujka:", "").strip()
    try:
        kluczowe, mile, opis_zrodla, brak = _wymagania(zrodlo, surowe or {}, blad)
    except Exception as e:  # noqa: BLE001 — uszkodzone pole portalu: puste listy z powodem, bieg idzie dalej
        kluczowe, mile, opis_zrodla, brak = [], [], "", NIEDOSTEPNE + opis_bledu(e)
    if slad.aktywny():
        slad.dane({"źródło": opis_zrodla or brak, "kluczowe": kluczowe, "mile": mile},
                  wejscie={"portal": zrodlo, "adres": rekord.get("url", ""), "błąd pobrania": blad})
    return kluczowe, mile, opis_zrodla, brak


def pola_wymagan(rekord, surowe, blad=None) -> dict:
    """Cztery pola wymagań rekordu (`wymagania_kluczowe`, `wymagania_mile`, `wymagania_zrodlo`, `wymagania_brak`)."""
    return dict(zip(POLA_WYMAGAN, wymagania_oferty(rekord, surowe, blad)))
