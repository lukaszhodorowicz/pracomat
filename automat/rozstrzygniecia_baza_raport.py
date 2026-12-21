"""Odczyt pozycji A/B z raportu filtra faktów."""

import re

from automat.rozstrzygniecia_baza_cytaty import koniec_cytatu, odczytaj_cytat_b

_POCZATEK = r"^\s*(?:(?:\d+[.)]|[-*•])\s*)?A:"
_RX_POCZATEK = re.compile(_POCZATEK, re.IGNORECASE)
_RX_A = re.compile(
    _POCZATEK + r"\s*`?(?P<pa>(?:[a-z0-9_./-]+\.md|baza-nowa/?))(?::(?P<la>\d+))?`?\s*[—–-]\s*",
    re.IGNORECASE,
)
_RX_B = re.compile(
    r"\s*\|\s*B:\s*`?(?P<pb>(?:[a-z0-9_./-]+\.md|baza-nowa/?))(?::(?P<lb>\d+))?`?\s*[—–-]\s*",
    re.IGNORECASE,
)
_RX_OPIS = re.compile(r"\s+\(opis:\s*((?:(?!\s+\(opis:).)*)\)\.?\s*$", re.IGNORECASE)
_RX_SEPARATOR_A = re.compile(r"A:\s*`", re.IGNORECASE)
_RX_SEPARATOR_B = re.compile(r"\|\s*B:\s*`", re.IGNORECASE)


def czy_niejednoznaczna_pozycja(linia: str) -> bool:
    """Sprawdza powtórzenie separatora A/B w całej pozycji raportu."""
    return bool(_RX_POCZATEK.match(linia)) and (
        len(_RX_SEPARATOR_A.findall(linia)) > 1
        or len(_RX_SEPARATOR_B.findall(linia)) > 1
        or sum(1 for _ in _RX_B.finditer(linia)) > 1
    )


def _granice(linia: str) -> tuple[re.Match, re.Match, int] | None:
    if not (a := _RX_A.match(linia)):
        return None
    opis = _RX_OPIS.search(linia, a.end())
    koniec = opis.start() if opis else len(linia)
    if b := _RX_B.search(linia, a.end(), koniec):
        return a, b, koniec
    return None


def surowy_fragment(linia_uwagi: str, strona: str) -> str:
    """Wyjmuje fragment strony A/B po adresie, zachowując cudzysłowy i interpunkcję."""
    if czy_niejednoznaczna_pozycja(linia_uwagi) or not (granice := _granice(linia_uwagi)):
        return ""
    a, b, koniec = granice
    if strona == "A":
        return linia_uwagi[a.end():b.start()].rstrip()
    if strona == "B":
        return linia_uwagi[b.end():koniec].rstrip()
    return ""


def dopasuj_ab(linia: str) -> tuple[dict, dict, str, str] | None:
    """Rozpoznaje parę A/B i opcjonalny opis po drugim cytacie."""
    if czy_niejednoznaczna_pozycja(linia):
        return {}, {}, "", linia
    if not (granice := _granice(linia)):
        return None
    a, b, koniec = granice
    surowy_a, surowy_b = surowy_fragment(linia, "A"), surowy_fragment(linia, "B")
    if not surowy_a or not surowy_b:
        return None
    koniec_a = koniec_cytatu(surowy_a)
    tresc_b, opis, niepewny = odczytaj_cytat_b(surowy_b) or (surowy_b, "", True)
    if opis_b := _RX_OPIS.match(linia, koniec):
        opis = opis_b[1].strip()
    wa = {"plik": a["pa"], "linia": a["la"], "tresc": surowy_a[1:koniec_a].strip() if koniec_a is not None else surowy_a,
          "surowy_fragment_filtra": surowy_a, "niepewny_cytat": koniec_a != len(surowy_a) - 1}
    wb = {"plik": b["pb"], "linia": b["lb"], "tresc": tresc_b,
          "surowy_fragment_filtra": surowy_b, "niepewny_cytat": niepewny}
    return wa, wb, opis, ""


def _nastepny_nr(krok: str, istniejace, wynik_nowe, start_nr: int) -> int:
    zajete = {str(r.get("id") or "") for r in [*istniejace, *wynik_nowe]}
    nr = start_nr
    while f"{krok}-b{nr}" in zajete:
        nr += 1
    return nr
