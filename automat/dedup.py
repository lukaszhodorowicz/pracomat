"""Klucze dopasowania ofert (ID, adres, firma plus tytuł) i dopasowanie do nazw katalogów wyniki/.

Przeniesione z skills/raport-ofert/bin/raport-ofert.py (klucze_wiersza, slowa, dopasuj_nazwa).
"""

from __future__ import annotations

import re


def klucze_wiersza(job_id, job_url, firma, tytul) -> set:
    """Klucze dopasowania oferty: ID, adres bez ozdobników, firma+tytuł."""
    k = set()
    if job_id:
        k.add("id:" + str(job_id).strip())
    if job_url:
        u = re.sub(r"^https?://(www\.)?", "", str(job_url).strip().lower()).rstrip("/")
        u = u.split("?")[0]
        if u:
            k.add("url:" + u)
    if firma and tytul:
        norm = lambda s: re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()
        # tytuł bez dopisków typu „(m/f/d)": te same etaty bywają zapisane różnie
        t = norm(re.sub(r"\([^)]*\)", " ", str(tytul)))
        # firma: wariant pełny i wariant bez nawiasów oraz sufiksów prawnych
        warianty = {norm(firma)}
        goła = re.sub(r"\([^)]*\)", " ", str(firma))
        goła = re.sub(
            r"\b(sp\.?\s*z\s*o\.?\s*o\.?|s\.?a\.?|ltd\.?|limited|gmbh|inc\.?|llc|b\.?v\.?)\b",
            " ",
            goła,
            flags=re.I,
        )
        warianty.add(norm(goła))
        for w in warianty:
            if w and t:
                k.add("ft:" + w + "|" + t)
    return k


def slowa(tekst) -> set:
    """Zbiór znaczących słów: małe litery, bez znaków obcych, bez sufiksów prawnych."""
    t = re.sub(r"\([^)]*\)", " ", str(tekst or ""))
    t = re.sub(
        r"\b(sp|z|o|o o|s a|ltd|limited|gmbh|inc|llc|b v|polska)\b", " ", t, flags=re.I
    )
    t = re.sub(r"[^0-9a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ]+", " ", t).lower()
    zam = str.maketrans("ąćęłńóśźż", "acelnoszz")
    return {w.translate(zam) for w in t.split() if len(w) > 2}


def normalizuj_firme_tytul(firma, tytul) -> tuple[str, str]:
    """Znormalizowana para `(firma, tytuł)` z zachowaniem liter narodowych, bez dopisków w nawiasach i form prawnych."""
    norm = lambda s: re.sub(r"[^\w]+", " ", str(s or "").casefold(), flags=re.UNICODE).strip()
    surowa_f = norm(firma)
    surowy_t = norm(tytul)
    if not (surowa_f and surowy_t):
        return "", ""
    gola_f = re.sub(r"\([^)]*\)", " ", str(firma or ""))
    gola_f = re.sub(
        r"\b(sp\.?\s*z\s*o\.?\s*o\.?|s\.?a\.?|ltd\.?|limited|gmbh|inc\.?|llc|b\.?v\.?)\b",
        " ",
        gola_f,
        flags=re.I,
    )
    goly_t = re.sub(r"\([^)]*\)", " ", str(tytul or ""))
    return norm(gola_f) or surowa_f, norm(goly_t) or surowy_t


def firma_klucz(firma) -> str:
    """Znormalizowana nazwa firmy do liczenia ofert jednego pracodawcy."""
    return re.sub(r"[^a-z0-9]+", " ", str(firma or "").lower()).strip()


def slowa_katalogu(katalog: str) -> set:
    return slowa(re.sub(r"-\d{4}-\d{2}-\d{2}$", "", katalog))


def pasuje_katalog(katalog: str, firma, tytul) -> bool:
    """Czy nazwa katalogu `Firma-Tytul-RRRR-MM-DD` opisuje tę ofertę (firma plus tytuł).

    Warunek ostry, jak w raport-ofert: połowa słów firmy (w tym jedno dłuższe niż trzy
    znaki) i 60% słów tytułu. Fałszywy duplikat kosztuje mniej niż druga teczka tej samej roli.
    """
    return pasuja_slowa(slowa_katalogu(katalog), slowa(firma), slowa(tytul))


def pasuja_slowa(kat: set, firma_s: set, tytul_s: set) -> bool:
    if not kat or not firma_s or not tytul_s:
        return False
    wspolne = firma_s & kat
    if len(wspolne) / len(firma_s) < 0.5 or not any(len(w) > 3 for w in wspolne):
        return False
    return len(tytul_s & kat) / len(tytul_s) >= 0.6
