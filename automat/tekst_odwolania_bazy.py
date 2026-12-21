"""Odwołania do plików bazy faktów w pytaniach, rozstrzygnięciach i cytatach pokazywanych w panelu.

Automat i filtry piszą „wpis do ręcznej poprawki: 00-rdzen/doswiadczenie.md:41”, „w 00-rdzen/profil.md, wiersze
41 i 44”, „A (00-rdzen/profil.md:6): …” albo „(oferta.md:1, profil.md:5)”. Na ekranie odwołanie w nawiasie
znika, po przyimku staje się „bazą faktów” w odpowiednim przypadku, a tam, gdzie było podmiotem zdania albo stało
po dwukropku, stoi „baza faktów”. Para „X kontra Y” to „dwa wpisy bazy faktów”. Odwołaniem jest plik `.md`
ze ścieżką katalogu albo z numerem wiersza; sama nazwa pliku („ocena.md”) zostaje dla dalszych filtrów,
które nazywają ją słowem. Plik na dysku zostaje bez zmian.
"""

from __future__ import annotations

import re

from automat.tekst_odsylacze import NUMERY, PRODUKT_JS
from automat.weryfikacja_fakty_parser import oczysc_markdown

_WIERSZE = r"(?:wiersz(?:a|e|u|y|ach)?|lini(?:a|i|e|ach))"
_POZYCJA = rf"(?::{NUMERY}|,?\s+{_WIERSZE}\s+{NUMERY})"
_NAZWA = r"[\w-]+(?:\.[\w-]+)*\.md\b"
_POCZATEK = rf"`?(?<![\w./~@:-])(?!{PRODUKT_JS})"
_SCISLE = rf"{_POCZATEK}(?:(?:~?/)?(?:[\w.~-]+/)+{_NAZWA}`?{_POZYCJA}?|{_NAZWA}`?{_POZYCJA})`?"
_LUZNE = rf"{_POCZATEK}(?:~?/)?(?:[\w.~-]+/)*{_NAZWA}`?{_POZYCJA}?`?"
_LACZNIK = r"\s*(?:[,;]|\bi\b|\boraz\b)\s*"
_LISTA = rf"{_SCISLE}(?:{_LACZNIK}{_LUZNE})*"
_KONTRA = r"\s+(?:kontra|vs\.?)\s+"
_PRZYPADKI = {"w": "bazie faktów", "we": "bazie faktów", "zgodnie z": "bazą faktów"}


def _przyimek(m: re.Match) -> str:
    return f"{m[1]} {_PRZYPADKI.get(m[1].lower(), 'bazy faktów')}"


_ZASADY = [(re.compile(wzor, re.IGNORECASE), zamiana) for wzor, zamiana in (
    (rf"(?:{_SCISLE}{_KONTRA}{_LUZNE}|{_LUZNE}{_KONTRA}{_SCISLE})", "dwa wpisy bazy faktów"),
    (rf"[ \t]*\(\s*(?:(?:zob|por)\.\s*)?{_LISTA}\s*\)", ""),  # cały nawias to odwołanie
    (rf"\b(zgodnie z|na podstawie|według|wg|we|w|ze|z|do|od)\s+{_LISTA}", _przyimek),
    (rf"(:\s*){_LISTA}", r"\1baza faktów"),
    (rf"(^|[.!?…][”\"]?\s+){_LISTA}", r"\1Baza faktów"),
    (rf"\s*[,;]\s*{_LISTA}(?=\s*[.,;)|]|\s*$)", ""),  # dopowiedzenie na końcu zdania
    (_LISTA, "baza faktów"),
)]
_RX_SZYBKI = re.compile(r"\.md\b", re.IGNORECASE)


def bez_odwolan_bazy(tekst: str) -> str:
    """Tekst bez odwołań do plików bazy faktów; zdanie zostaje całe, adresy stron bez zmian."""
    tekst = str(tekst or "")
    if not _RX_SZYBKI.search(tekst):
        return tekst
    czesci = re.split(r"(https?://[^\s`<>]+)", tekst)
    for i in range(0, len(czesci), 2):
        for wzor, zamiana in _ZASADY:
            czesci[i] = wzor.sub(zamiana, czesci[i])
    return "".join(czesci)


def cytat_na_ekran(tekst: str) -> str:
    """Cytat z dokumentu albo etykieta przycisku: bez znaków Markdown i bez odwołań do bazy faktów."""
    return bez_odwolan_bazy(oczysc_markdown(tekst))
