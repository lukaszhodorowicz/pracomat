"""Budowanie wzorców ze słów z ustawień, filtry tytułów i czarna lista pracodawców.

Żadne słowo decydujące o odrzuceniu nie jest tu wpisane na stałe: wszystkie listy przychodzą z ustawień portalu
(`czujka/konfiguracja.py`, domyślne w `czujka/filtry_domyslne.toml`). Składnia wpisów dla człowieka:
- zwykłe słowo lub fraza (bez gwiazdek): dopasowuje całe słowo lub frazę bez wielkości liter,
- gwiazdka `*` na końcu: dopasowuje początek słowa z dowolną końcówką,
- gwiazdka `*` na początku i końcu: fragment w dowolnym miejscu.
"""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path

from automat.firmy_konta import PREFIKS, kompiluj
from czujka.konfiguracja import filtry_portalu
from automat import slad

FIRMY_DOMYSLNE = Path(__file__).resolve().parents[1] / "vps" / "firmy-blokowane.json"


def _fragment(surowe: str) -> str | None:
    """Zamienia pojedyncze słowo/frazę z ustawień (opcjonalnie z `*`) na bezpieczny kawałek wyrażenia regularnego."""
    s = str(surowe).strip()
    if not s:
        return None
    lewo_otw, prawo_otw = s.startswith("*"), s.endswith("*")
    rdzen = s.strip("*")
    if not rdzen:
        return None
    escaped = re.sub(r"\\ ", r"\\s+", re.escape(rdzen))
    lewo = "" if (lewo_otw or not re.match(r"\w", rdzen)) else r"(?<!\w)"
    prawo = "" if (prawo_otw or not re.search(r"\w$", rdzen)) else r"(?!\w)"
    return f"{lewo}{escaped}{prawo}"


@functools.lru_cache(maxsize=256)
def _kompiluj(slowa: tuple[str, ...]) -> re.Pattern | None:
    czesci = [c for s in slowa if (c := _fragment(s))]
    return re.compile("|".join(czesci), re.I) if czesci else None


@functools.lru_cache(maxsize=256)
def _kompiluj_osobno(slowa: tuple[str, ...]) -> tuple[tuple[re.Pattern, str], ...]:
    wynik = []
    for s in slowa:
        c = _fragment(s)
        if c:
            wynik.append((re.compile(c, re.I), str(s).strip()))
    return tuple(wynik)


def wzorzec_slow(slowa) -> re.Pattern | None:
    """Składa jeden wzorzec (bez wielkości liter) z listy zwykłych słów/fraz; pusta lista = None."""
    return _kompiluj(tuple(slowa or ()))


def wzorce_osobno(slowa) -> tuple[re.Pattern, ...]:
    """Osobny wzorzec dla każdej pozycji z listy (do zliczania dopasowanych sygnałów w opisie)."""
    return tuple(w for w, _ in _kompiluj_osobno(tuple(slowa or ())))


def firmy_z_listy(slowa) -> list:
    """Kompiluje listę firm konta z zachowaniem wpisów przeniesionych ze starego formatu."""
    wynik = []
    for wpis in slowa or ():
        if wpis.startswith(PREFIKS):
            rx, nazwa, _ = kompiluj(wpis)
            wynik.append((rx, nazwa))
        else:
            wynik.extend(_kompiluj_osobno((wpis,)))
    return wynik


def _rozwin_filtry(filtry: dict | str | None) -> dict:
    if isinstance(filtry, dict):
        return filtry
    return filtry_portalu(filtry or "")


@slad.wezel('Czujka: filtr tytułu')
def powod_tytulu(tytul: str, filtry: dict | str | None = None) -> str | None:
    """Powód odrzucenia tytułu (`pusty tytuł`, `ban`, `szum`, `WYKL_TYTUL`) albo None, gdy tytuł przechodzi."""
    if not str(tytul or "").strip():
        slad.dane({"wynik": "pusty tytuł", "powód": "brak tytułu"})
        return "pusty tytuł"
    f = _rozwin_filtry(filtry)
    ban = wzorzec_slow(f.get("tytul_zakazane"))
    wyjatek = wzorzec_slow(f.get("tytul_wyjatki"))
    if ban and ban.search(tytul) and not (wyjatek and wyjatek.search(tytul)):
        if slad.aktywny():
            slad.dane({"wynik": "ban", "powód": "ban", "lista": "tytul_zakazane",
                       "frazy": [s for rx, s in _kompiluj_osobno(tuple(f.get("tytul_zakazane") or ())) if rx.search(tytul)]})
        return "ban"
    szum = wzorzec_slow(f.get("tytul_szum"))
    if szum and szum.search(tytul):
        if slad.aktywny():
            slad.dane({"wynik": "szum", "powód": "szum", "lista": "tytul_szum",
                       "frazy": [s for rx, s in _kompiluj_osobno(tuple(f.get("tytul_szum") or ())) if rx.search(tytul)]})
        return "szum"
    wykl = wzorzec_slow(f.get("wykluczone_systemy"))
    if wykl and wykl.search(tytul):
        if slad.aktywny():
            slad.dane({"wynik": "WYKL_TYTUL", "powód": "WYKL_TYTUL", "lista": "wykluczone_systemy",
                       "frazy": [s for rx, s in _kompiluj_osobno(tuple(f.get("wykluczone_systemy") or ())) if rx.search(tytul)]})
        return "WYKL_TYTUL"
    if slad.aktywny():
        frazy = [s for rx, s in _kompiluj_osobno(tuple(f.get("tytul_wyjatki") or ())) if rx.search(tytul)]
        slad.dane({"wynik": None, "powód": "wyjątek od zakazu tytułu", "lista": "tytul_wyjatki", "frazy": frazy}
                   if ban and ban.search(tytul) and frazy else
                   {"wynik": None, "powód": "brak dopasowania do list odrzucających tytuł"})
    return None


def wczytaj_firmy_blokowane(sciezka: str | Path | None = None) -> list:
    """Lista (wzorzec, nazwa) ze starszego pliku JSON; błąd odczytu albo zły JSON = pusta lista."""
    plik = Path(sciezka).expanduser() if sciezka else FIRMY_DOMYSLNE
    try:
        wpisy = json.loads(plik.read_text(encoding="utf-8"))["firmy"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    wynik = []
    for w in wpisy:
        try:
            wynik.append((re.compile(w["wzorzec"], re.I), w.get("nazwa") or w["wzorzec"]))
        except (re.error, KeyError, TypeError):
            continue
    return wynik


@slad.wezel('Czujka: filtr firmy')
def firma_zablokowana(firma: str, lista: list) -> str | None:
    """Nazwa wpisu czarnej listy, do którego pasuje firma, albo None."""
    for wzorzec, nazwa in lista:
        if wzorzec.search(firma or ""):
            slad.dane({"wynik": nazwa, "powód": "dopasowanie do czarnej listy firm", "fraza": nazwa})
            return nazwa
    slad.dane({"wynik": None, "powód": "brak dopasowania do czarnej listy firm"})
    return None
