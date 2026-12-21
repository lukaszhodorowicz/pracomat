"""Formatowanie miejsca pracy, terminu i stawek w katalogu ofert."""

from __future__ import annotations

import re
from html import escape

from automat import rama
from automat.ikony import ikona
from automat.oferty_tryb import TRYBY, tryby_oferty
from automat.strona_cykl import skrot_czasu

_TRYB_W_NAWIASIE = re.compile(
    r"\s*\((?:remote|hybrid|on[ -]?site|zdaln\w*|hybryd\w*|stacjon\w*)\)\s*$",
    re.I,
)
_SAM_TRYB = re.compile(
    r"^(?:remote|hybrid|on[ -]?site|zdaln\w*|hybryd\w*|stacjon\w*)$",
    re.I,
)
_LICZBA_STAWKI = re.compile(
    r"(?<![A-Za-z\d])(\d{1,3}(?:[ .,]\d{3})+|\d+)(?:([.,])(\d{1,2}))?(k(?![A-Za-z]))?(?![A-Za-z\d])",
    re.I,
)
_WALUTA_PRZY_LICZBIE = re.compile(
    r"(?<=\d)(?=(?:pln|z[łl]|eur|usd|gbp|chf|czk|sek|nok|dkk|cad|aud)(?![^\W\d_]))",
    re.I,
)
_WALUTY: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:pln|z[łl])\b", re.I), "zł"),
    (re.compile(r"\beur\b|€", re.I), "EUR"),
    (re.compile(r"\busd\b|\$", re.I), "USD"),
    (re.compile(r"\bgbp\b|£", re.I), "GBP"),
    (re.compile(r"\b(chf|czk|sek|nok|dkk|cad|aud)\b", re.I), ""),
)
_ROZLICZENIA: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:netto|net)\b", re.I), "netto"),
    (re.compile(r"\b(?:brutto|gross)\b", re.I), "brutto"),
)
_UMOWY: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bb2b\b", re.I), "B2B"),
    (re.compile(r"\b(?:uop|permanent|umowa\s+o\s+prac[ęe])\b", re.I), "UoP"),
    (re.compile(r"\b(?:uz|zlecenie|umowa\s+zlecenie)\b", re.I), "UZ"),
    (re.compile(r"\b(?:uod|umowa\s+o\s+dzie[łl]o)\b", re.I), "UoD"),
)
_OKRESY: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:/\s*|\bper\s+|\b)(?:annual(?:ly)?|year(?:ly)?|yr|rocznie|rok)\b", re.I), "rocznie"),
    (re.compile(r"(?:/\s*|\bper\s+|\b)(?:month(?:ly)?\b|mo\b|miesi[ęe]cznie\b|mies(?:\.|\b))", re.I), "/mies."),
    (re.compile(r"(?:/\s*|\bper\s+|\b)(?:hour(?:ly)?\b|godzin[ęea]\b|godz(?:\.|\b))|(?:/\s*|\bper\s+)h\b", re.I), "/godz."),
    (re.compile(r"(?:/\s*|\bper\s+|\b)(?:day|daily|dzie[ńn]|dziennie)\b|/\s*d\b", re.I), "/dzień"),
    (re.compile(r"(?:/\s*|\bper\s+|\b)(?:week(?:ly)?\b|tygodniowo\b|tydzie[ńn]\b|tydz(?:\.|\b))", re.I), "/tydz."),
)


def czas(pobrano: str) -> tuple[str, str]:
    dzien, _, godzina = skrot_czasu(str(pobrano)).partition(", ")
    return dzien, godzina


def _pierwsza_lokalizacja(lokalizacja: str, ma_tryb: bool) -> str:
    miejscowosci = [x.strip() for x in re.split(r"[,;\n]+", lokalizacja) if x.strip()]
    pierwsza = miejscowosci[0] if miejscowosci else ""
    if ma_tryb:
        pierwsza = _TRYB_W_NAWIASIE.sub("", pierwsza).strip()
        if _SAM_TRYB.fullmatch(pierwsza):
            return ""
    return pierwsza


def komorka_trybu(o: dict) -> str:
    tryby = tryby_oferty(o)
    surowy_tryb = str(o.get("work_mode") or "").strip()
    lokalizacja = str(o.get("lokalizacja") or "").strip()
    if not (tryby or surowy_tryb or lokalizacja):
        return '<span class="salary-main missing">–</span>'
    tryb_glowny = tryby[0] if tryby else surowy_tryb
    tryby_opis = " / ".join(tryby) if tryby else surowy_tryb
    ik = ikona(TRYBY[tryby[0]][0] if tryby else "map-pin", 14, grubosc=2)
    pierwsza = _pierwsza_lokalizacja(lokalizacja, bool(tryby))
    if pierwsza and tryb_glowny and pierwsza.casefold() == tryb_glowny.casefold():
        pierwsza = ""
    lok_tip = "" if (tryby and _SAM_TRYB.fullmatch(lokalizacja)) else lokalizacja
    tip = rama.atrybuty_podpowiedzi(" · ".join(filter(None, (tryby_opis, lok_tip))), "top")
    tryb_html = f'<strong class="mode-strong">{escape(tryb_glowny)}</strong>' if tryb_glowny else ""
    tekst = " · ".join(filter(None, (tryb_html, escape(pierwsza))))
    return f'<div class="mode-cell" tabindex="0"{tip}>{ik}<span class="mode-text">{tekst}</span></div>'


def _formatuj_liczbe(m: re.Match[str]) -> str:
    calkowita = int(re.sub(r"\D", "", m[1]))
    ulamek = m[3] or ""
    if m[4]:
        wartosc = float(f"{calkowita}.{ulamek}" if ulamek else calkowita) * 1000
        return format(round(wartosc), ",").replace(",", " ")
    wynik = format(calkowita, ",").replace(",", " ")
    if ulamek and set(ulamek) != {"0"}:
        return f"{wynik},{ulamek}"
    return wynik


def _znajdz_pierwsze(tekst: str, wzorce: tuple[tuple[re.Pattern[str], str], ...]) -> str:
    for rx, etykieta in wzorce:
        if m := rx.search(tekst):
            return etykieta or m[1].upper()
    return ""


def komorka_stawki(surowa: str) -> str:
    if not surowa:
        return '<span class="salary-main missing">Nie podano</span>'
    tekst = _WALUTA_PRZY_LICZBIE.sub(" ", re.sub(r"[\u00a0\u202f]+", " ", surowa)).strip()
    bez_nawiasow = re.sub(r"\([^)]*\)", " ", tekst)
    liczby = [_formatuj_liczbe(m) for m in _LICZBA_STAWKI.finditer(bez_nawiasow)]
    waluta = _znajdz_pierwsze(tekst, _WALUTY)
    if len(liczby) >= 2:
        kwota = f"{liczby[0]} – {liczby[1]}"
    elif len(liczby) == 1:
        prefiks = re.match(r"^(od|do)\s+", bez_nawiasow, re.I)
        kwota = f"{prefiks[1].lower()} {liczby[0]}" if prefiks else liczby[0]
    else:
        kwota = tekst
    if liczby and waluta:
        kwota = f"{kwota} {waluta}"
    detale = [
        x
        for x in (
            _znajdz_pierwsze(tekst, _ROZLICZENIA),
            _znajdz_pierwsze(tekst, _UMOWY),
            _znajdz_pierwsze(tekst, _OKRESY),
        )
        if x
    ]
    podtytul = f'<div class="salary-sub">{escape(" · ".join(detale))}</div>' if detale else ""
    tip = rama.atrybuty_podpowiedzi(surowa, "top")
    return f'<div class="salary-main"{tip}>{escape(kwota)}</div>{podtytul}'
