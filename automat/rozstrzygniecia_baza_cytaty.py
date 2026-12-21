"""Normalizacja cytatów z bazy faktów podczas identyfikowania wpisów A/B."""

from __future__ import annotations

import re
import unicodedata

from automat import baza_czytaj as bc, rozstrzygniecia as roz

_ZAMIANA_ZNAKOW = str.maketrans({**dict.fromkeys("‐‑‒−", "-"), **dict.fromkeys("“‟″", '"')})
_RX_ADNOTACJA_KONIEC = re.compile(r"\s*_\(potw\.[^()]*\)_\.?\s*$", re.IGNORECASE)
_RX_ADNOTACJA_LUZNA = re.compile(r"\s*\(potw\.[^()]*\)\.?\s*$", re.IGNORECASE)
_RX_WIELOKROPEK_BRZEG = re.compile(r"^(?:…|\.{3,})\s*|\s*(?:…|\.{3,})$")
_RX_POGRUBIENIE = re.compile(r"\*\*(.+?)\*\*")
_MD_WZORCE = (
    (re.compile(r"\[([^\]]+)\]\([^)]+\)"), r"\1"), (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"~~([^~]+)~~"), r"\1"), (_RX_POGRUBIENIE, r"\1"),
    (re.compile(r"\*(?!\s)([^*]+?)(?<!\s)\*"), r"\1"), (re.compile(r"(?<!\w)__(.+?)__(?!\w)"), r"\1"),
    (re.compile(r"(?<!\w)_([^_]+)_(?!\w)"), r"\1"), (re.compile(r"(?<!\w)\*\*|\*\*(?!\w)"), ""),
)


def pelny_cytat_pasuje(tresc: str, cytat: str) -> bool:
    """Porównuje cały cytat modelu, który może pominąć pogrubienie."""
    from automat.rozstrzygniecia_kopie import caly_tekst

    return caly_tekst(_RX_POGRUBIENIE.sub(r"\1", tresc), _RX_POGRUBIENIE.sub(r"\1", cytat))


def _usun_markdown(tresc: str) -> str:
    """Usuwa formatowanie Markdown (pogrubienia, kursywę, kod, przekreślenie, linki) do porównywania cytatów."""
    t = str(tresc or "")
    for rx, zast in _MD_WZORCE:
        t = rx.sub(zast, t)
    return t


def _rozdziel_znacznik_i_tresc(tresc: str) -> tuple[str, str]:
    t = re.sub(r"^\s*(?:[-*•]\s+|[-•](?=[⛔⚠]))", "", str(tresc or "").strip())
    znak, t = (t[0], t[1:].lstrip("\ufe0e\ufe0f ").strip()) if t[:1] in (bc.ZAKAZ, bc.GRANICA) else ("", t)
    return znak, _RX_ADNOTACJA_KONIEC.sub("", bc.RX_ADNOTACJA.sub("", t)).strip()


def _oczyszc_tresc(tresc: str) -> str:
    _, czysta = _rozdziel_znacznik_i_tresc(tresc)
    czysta = _usun_markdown(czysta).strip()
    if czysta[:1] in (bc.ZAKAZ, bc.GRANICA):
        czysta = czysta[1:].lstrip("\ufe0e\ufe0f ").strip()
    czysta = _RX_ADNOTACJA_LUZNA.sub("", czysta).strip().replace("’", "'").replace("‘", "'")
    return roz.normalizuj_tekst(czysta.translate(_ZAMIANA_ZNAKOW))


def _slowa(tekst: str) -> set[str]:
    tekst = unicodedata.normalize("NFKD", tekst.casefold().replace("ł", "l"))
    bez_akcentow = "".join(znak for znak in tekst if not unicodedata.combining(znak))
    return set(re.findall(r"[^\W\d_]{4,}", bez_akcentow))


def _tresc_pasuje(wpis: str, cytat: str, *, surowy_fragment: str = "") -> bool:
    poczatek = _oczyszc_tresc(cytat)
    if poczatek.startswith(("…", "...")):
        return False
    poczatek = _RX_WIELOKROPEK_BRZEG.sub("", poczatek).rstrip()
    if len(poczatek) < 25:
        return False
    if surowy_fragment:
        return _oczyszc_tresc(wpis).startswith(poczatek[:25]) and _slowa(surowy_fragment) <= _slowa(wpis)
    return _oczyszc_tresc(wpis).startswith(poczatek)


_CUDZYSLOWY = {"„": "”", "“": "”", "«": "»", '"': '"'}
_RX_OPIS_AB = re.compile(r"\s*\((?:opis:\s*)?([^)]*)\)", re.IGNORECASE)
_RX_PROSTE_CUDZYSLOWY = re.compile(r'\\.|(")')


def koniec_cytatu(tekst: str) -> int | None:
    if not tekst or tekst[0] not in _CUDZYSLOWY:
        return None
    otwarcie = tekst[0]
    zamkniecie = _CUDZYSLOWY[otwarcie]
    poziom, ukosniki = 1, 0
    for i, znak in enumerate(tekst[1:], 1):
        if znak == "\\":
            ukosniki += 1
            continue
        cytat_ucieczki = ukosniki % 2
        ukosniki = 0
        if cytat_ucieczki:
            continue
        if znak == '"' and otwarcie == '"':
            # Prosty cudzysłów może otwierać cytat wewnętrzny na początku wyrazu.
            przed, po = tekst[i - 1], tekst[i + 1:i + 2]
            if (i == 1 or przed.isspace() or przed in "([{/:=—–-") and po and po not in " \t.,;:!?)]}":
                poziom += 1
                continue
        elif _CUDZYSLOWY.get(znak) == zamkniecie:
            poziom += 1
            continue
        if znak == zamkniecie:
            poziom -= 1
            if poziom == 0:
                return i
    return None


def odczytaj_cytat_b(tekst: str) -> tuple[str, str, bool] | None:
    """Zwraca treść, opis i informację o niepewnej granicy cytatu B."""
    if not tekst or tekst[0] not in _CUDZYSLOWY:
        return None
    koniec = koniec_cytatu(tekst)
    niepewny = False
    if tekst[0] == '"':
        ostatni = max((m.start(1) for m in _RX_PROSTE_CUDZYSLOWY.finditer(tekst, 1) if m[1]), default=0)
        if ostatni > (koniec or 0):
            # Kolejny prosty cudzysłów może należeć do B albo do dopisku filtra.
            # Zachowaj tekst dla człowieka i nie używaj go jako dowodu adresu w bazie.
            koniec, niepewny = ostatni, True
    if koniec is None or not (tresc := tekst[1:koniec].strip()):
        return None
    opis = _RX_OPIS_AB.match(tekst, koniec + 1)
    return tresc, opis[1] if opis else "", niepewny
