"""Odnajduje oryginalną pozycję raportu dla zapisanych pytań A/B."""

import re
from pathlib import Path

from automat.baza_zapis import BrakWpisu
from automat.rozstrzygniecia_baza_raport import czy_niejednoznaczna_pozycja, dopasuj_ab

FILTR_FAKTOW = "cv-filtr-faktow"


def odzyskaj_pozycje_raportu(kat: Path, r: dict) -> dict:
    """Powiązuje starsze pytanie z pozycją raportu i ukrywa niepewne adresy."""
    if (
        not isinstance(r, dict) or r.get("rodzaj") != "sprzecznosc_bazy" or r.get("zrodlo") != FILTR_FAKTOW
        or r.get("surowa_pozycja_filtra") or r.get("zastosowano")
    ):
        return r
    if pozycja := r.get("pozycja_raportu_filtra"):
        return _bez_adresow(r, pozycja) if czy_niejednoznaczna_pozycja(pozycja) else r
    a, b = r.get("wpis_a") or {}, r.get("wpis_b") or {}
    fragment_a, fragment_b = (w.get("surowy_fragment_filtra") for w in (a, b))
    if not fragment_a or not fragment_b:
        return r

    # W starszym zapisie separatory mogły zostać w cytacie lub w polu opisu.
    adres_a, adres_b = (_adres(w) for w in (a, b))
    opis = r.get("sporna_rzecz") or ""
    if opis == _domyslny_opis(a, b):
        opis = ""
    pozycja = f"A: `{adres_a}` — {fragment_a} | B: `{adres_b}` — {fragment_b}"
    if opis:
        pozycja += f" (opis: {opis})"
    wzor = (
        r"\s*(?:(?:\d+[.)]|[-*•])\s*)?"
        + rf"(?i:A:)\s*`?{re.escape(adres_a)}`?\s*[—–-]\s*{re.escape(fragment_a)}\s*"
        rf"\|\s*(?i:B:)\s*`?{re.escape(adres_b)}`?\s*[—–-]\s*{re.escape(fragment_b)}"
    )
    if opis:
        wzor += rf"\s+\((?i:opis):\s*{re.escape(opis)}\s*\)"
    oryginal = _oryginalna_pozycja(kat, re.compile(wzor + r"\.?\s*"))
    if oryginal and not czy_niejednoznaczna_pozycja(oryginal):
        return dict(r, pozycja_raportu_filtra=oryginal)
    if not oryginal and not czy_niejednoznaczna_pozycja(pozycja):
        return r
    return _bez_adresow(r, oryginal or pozycja)


def _bez_adresow(r: dict, pozycja: str) -> dict:
    wynik = dict(r, surowa_pozycja_filtra=pozycja, sporna_rzecz=pozycja, z_czym_sie_kloci={})
    wynik.pop("pozycja_raportu_filtra", None)
    wynik.pop("wpis_a", None)
    wynik.pop("wpis_b", None)
    return wynik


def _adres(wpis: dict, przyrostek: str = "_filtra") -> str:
    plik, linia = wpis.get(f"plik{przyrostek}") or "", wpis.get(f"linia{przyrostek}")
    return f"{plik}:{linia}" if linia else plik


def _domyslny_opis(a: dict, b: dict) -> str:
    return f"Sprzeczność w bazie: {_adres(a, '')} kontra {_adres(b, '')}"


def _oryginalna_pozycja(kat: Path, wzor: re.Pattern) -> str:
    pasujace = set()
    for plik in (kat / "_filtry").glob(f"r*-{FILTR_FAKTOW}.md"):
        try:
            linie = plik.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        pasujace.update(linia for linia in linie if wzor.fullmatch(linia))
    return next(iter(pasujace)) if len(pasujace) == 1 else ""


def wpisy_z_pozycji(r: dict) -> tuple[dict, dict]:
    """Weryfikuje zapisane A/B z oryginalnym wierszem przed zapisem bazy."""
    if not (pozycja := r.get("pozycja_raportu_filtra")):
        raise BrakWpisu("brak potwierdzonej pozycji raportu filtra")
    para = dopasuj_ab(pozycja)
    if not para or para[-1]:
        raise BrakWpisu("niejednoznaczna pozycja raportu filtra")
    wynik = []
    strony = para[:2][::-1] if r.get("odwrocony_raport") else para[:2]
    for strona, odczyt in zip(("wpis_a", "wpis_b"), strony):
        wpis = r.get(strona) or {}
        if (
            wpis.get("plik_filtra") != odczyt["plik"]
            or wpis.get("linia_filtra") != (int(odczyt["linia"]) if odczyt["linia"] else None)
            or "niepewny_cytat" not in wpis
            or wpis.get("surowy_fragment_filtra") != odczyt["surowy_fragment_filtra"]
        ):
            raise BrakWpisu("zapisane pytanie różni się od pozycji raportu filtra")
        wynik.append(dict(wpis, cytat_filtra=odczyt["tresc"], niepewny_cytat=odczyt["niepewny_cytat"],
                          surowy_fragment_filtra=odczyt["surowy_fragment_filtra"]))
    return wynik[0], wynik[1]
