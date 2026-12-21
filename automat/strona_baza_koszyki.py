"""Ekran „Koszyki umiejętności” (`/baza/koszyki`) wg makiety `docs/wyglad-2026-12/koszyki-umiejetnosci.html`.

Pokazuje aktualny stan biegu z `koszyki_panel.stan`, przegląd katalogu do zatwierdzenia z liczbą wywołań `3n + 3`,
postęp układania i dopisywania nowych faktów oraz wynik (koszyki ze zdaniami i „Zdania bez koszyka”).
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from automat import (
    baza_akcje as ba, baza_koszyki as bieg, baza_koszyki_katalog as katalog_mod,
    baza_koszyki_nowe as nowe, koszyki_panel, rama, strona_baza_czesci as cz,
    strona_baza_wyciag as sbw, strona_szablon as sz,
)
from automat.ikony import ikona
from automat.odswiez import atrybuty as odswiez_atrybuty
from automat.strona_koszyki_tekst import bez_odwolan
from automat.strona_widok import Widok

ADRES = "baza/koszyki"
ADRES_ODSWIEZANIA = "fragment/koszyki"
ODSTEP_ODSWIEZANIA_S = 2

_RX_POSTEP = re.compile(r"(\d+)\s+z\s+(\d+)")
_RX_PREFIKS_KROKU = re.compile(r"^(?:K[1-9](?:,\s*koszyk\s+\d+)?|Synchronizacja koszyków[^:]*):\s*")
_RX_PLIK = re.compile(r"\S+\.(?:json|md|py)\b")
_STANY_PROSTE = {
    "nierozpoczęty": "brak", "do zatwierdzenia": "zatwierdzenie",
    "gotowe": "gotowe", "zatrzymane": "zatrzymane", "błąd": "zatrzymane",
}


def wywolania_po_zatwierdzeniu(katalog: dict) -> int:
    """Liczba wywołań modelu po zatwierdzeniu katalogu z `n` koszykami tematycznymi (`3n + 3`)."""
    n = sum(1 for k in (katalog.get("pozycje") or []) if k.get("rodzaj", "tematyczny") == "tematyczny")
    return 3 * n + 3


def _postep_liczby(stan: dict) -> tuple[int, int]:
    m = _RX_POSTEP.search(str(stan.get("postep") or ""))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 1)


def _wczytaj_katalog(cel: Path) -> dict | None:
    try:
        return bieg.odczytaj(cel / "katalog.json")
    except (OSError, ValueError):
        return None


def _stan_widoku(stan: dict, cel: Path) -> str:
    status = str(stan.get("stan") or "nierozpoczęty")
    if status in _STANY_PROSTE:
        return _STANY_PROSTE[status]
    if status != "w toku":
        return "brak"
    krok = str(stan.get("krok") or "")
    if krok.startswith(nowe.KROK):
        return "dopisywanie"
    kat = _wczytaj_katalog(cel)
    if (kat is not None and katalog_mod.zatwierdzony(kat)) or krok.startswith(("K4", "K5", "K6", "K7", "K8", "K9")):
        return "ukladanie"
    return "katalog"


def _oczysc_powod(blad: str) -> str:
    tekst = _RX_PREFIKS_KROKU.sub("", str(blad or "").replace("⛔", "").replace("⚠", "").strip()).strip()
    return _RX_PLIK.sub("plik", tekst) or "bieg został przerwany"


def _tekst_zdania(tresc: str) -> str:
    return sbw.tekst_faktu(bez_odwolan(str(tresc or "")))


def _liczba_zdan(n: int) -> str:
    return f"{n} {sz.liczebnik(n, 'zdanie', 'zdania', 'zdań')}"


def _strzalka() -> str:
    return ikona("chevron-down", 15).replace('class="icon"', 'class="icon chevron"', 1)


def _przycisk(
    w: Widok, akcja: str, w_stanie: str, etykieta: str, ik: str, podpowiedz: str, *,
    glowny: bool = False, wersja_katalogu: str = "",
) -> str:
    klasa = "button primary" if glowny else "button"
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    tip = rama.atrybuty_podpowiedzi(podpowiedz) if w.aktywna else ""
    pole_wersji = (
        f'<input type="hidden" name="wersja_katalogu" value="{escape(wersja_katalogu, quote=True)}">'
        if wersja_katalogu else ""
    )
    return (
        f'<form method="post" action="{ADRES}">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="akcja" value="{escape(akcja, quote=True)}">'
        f'{pole_wersji}'
        f'<button class="{klasa}" type="submit" data-akcja="{escape(akcja, quote=True)}" '
        f'data-w-stanie="{escape(w_stanie, quote=True)}"{tip}{wyl}>'
        f"{ikona(ik, 19)}{escape(etykieta)}</button></form>"
    )


def _sekcja_brak(w: Widok) -> tuple[str, str]:
    tytul = "Jeszcze nie ułożone"
    akcja = _przycisk(w, "start", "brak", "Ułóż koszyki", "player-play", "Zacznij od przygotowania katalogu.", glowny=True)
    return (
        '<section data-stan="brak"><div class="status">'
        f'<h3>{ikona("basket", 19)}{tytul}</h3><p>Ułóż koszyki ze zdań z Twojego CV.</p></div>'
        f'<div class="actions">{akcja}</div></section>'
    ), tytul


def _sekcja_katalog() -> tuple[str, str]:
    tytul = "Układam katalog"
    return (
        '<section data-stan="katalog"><div class="status working">'
        f'<h3>{ikona("clock", 19)}{tytul}</h3>'
        "<p>Gdy katalog będzie gotowy, pojawi się tutaj do przejrzenia.</p></div></section>"
    ), tytul


def _sekcja_zatwierdzenie(w: Widok, cel: Path) -> tuple[str, str]:
    tytul = "Czeka na Twoje zatwierdzenie katalogu"
    kat = _wczytaj_katalog(cel) or {"pozycje": []}
    tematyczne = [k for k in (kat.get("pozycje") or []) if k.get("rodzaj", "tematyczny") == "tematyczny"]
    elementy = "".join(
        f"<li><strong>{escape(str(k.get('nazwa') or ''))}</strong><p>{escape(str(k.get('opis') or ''))}</p></li>"
        for k in tematyczne
    )
    wersja = koszyki_panel.wersja_katalogu(kat)
    przycisk_ok = _przycisk(
        w, "zatwierdz", "zatwierdzenie", "Zatwierdź katalog", "check",
        "Po zatwierdzeniu automat przypisze zdania do koszyków.", glowny=True, wersja_katalogu=wersja,
    )
    przycisk_od_nowa = _przycisk(
        w, "od-nowa", "zatwierdzenie", "Ułóż katalog od nowa", "repeat",
        "Usunie wyniki dalszych kroków i przygotuje nowy katalog.", wersja_katalogu=wersja,
    )
    return (
        '<section data-stan="zatwierdzenie">'
        f'<div class="status pending"><h3>{ikona("clock", 19)}{tytul}</h3></div>'
        f'<h3 class="list-title">{ikona("checkbox-card", 19)}Katalog koszyków</h3>'
        f'<ul class="catalogue" id="katalog">{elementy}</ul>'
        '<div class="actions"><div class="approve">'
        f'{przycisk_ok}<span class="count">Wywołania modelu po zatwierdzeniu: '
        f'<strong id="wywolania">{wywolania_po_zatwierdzeniu(kat)}</strong></span>'
        f"</div>{przycisk_od_nowa}</div></section>"
    ), tytul


def _sekcja_postep(tryb: str, tytul: str, etykieta_aria: str, x: int, y: int) -> tuple[str, str]:
    maks = max(y, 1)
    wart = min(max(x, 0), maks)
    return (
        f'<section data-stan="{tryb}"><div class="status working">'
        f'<h3>{ikona("clock", 19)}{escape(tytul)}</h3>'
        f'<progress value="{wart}" max="{maks}" aria-label="{escape(etykieta_aria, quote=True)}">{x} z {y}</progress>'
        "</div></section>"
    ), tytul


def _wiersz_koszyka(koszyk: dict, indeks: dict, nr_domyslny: int, strzalka: str) -> str:
    jest_dosw = koszyk.get("rodzaj") == "doswiadczenie"
    sekcje = (
        {nr: s.get("naglowek", "") for s in (koszyk.get("sekcje") or []) for nr in (s.get("zdania") or [])}
        if jest_dosw else {}
    )
    elementy = []
    for nr in koszyk.get("zdania") or []:
        z = indeks.get(nr)
        if z is None:
            continue
        nag = bez_odwolan(sekcje.get(nr) or z.get("sekcja") or "") if jest_dosw else ""
        zrodlo_html = f'<span class="source">{escape(nag)}</span>' if nag else ""
        elementy.append(f"<li>{zrodlo_html}{_tekst_zdania(z['tekst'])}</li>")
    nr_k = int(koszyk.get("nr") or nr_domyslny)
    return (
        f'<details data-koszyk id="koszyk-{nr_k}">'
        f'<summary><span class="name">{escape(str(koszyk.get("nazwa") or ""))}</span>'
        f'<span class="count">{_liczba_zdan(len(elementy))}</span>{strzalka}</summary>'
        f'<ul>{"".join(elementy)}</ul></details>'
    )


def _sekcja_gotowe(cel: Path) -> tuple[str, str]:
    tytul = "Gotowe"
    try:
        zdania, wynik = bieg.migawka(cel)
    except (OSError, ValueError, KeyError):
        zdania, wynik = [], {"koszyki": [], "bez_koszyka": []}
    indeks = {z["nr"]: z for z in zdania}
    strzalka = _strzalka()
    wiersze = "".join(
        _wiersz_koszyka(k, indeks, i, strzalka)
        for i, k in enumerate(wynik.get("koszyki") or [], start=1)
    )
    bez = [f"<li>{_tekst_zdania(indeks[nr]['tekst'])}</li>" for nr in (wynik.get("bez_koszyka") or []) if nr in indeks]
    return (
        '<section data-stan="gotowe">'
        f'<div class="status ready"><h3>{ikona("check", 19)}{tytul}</h3></div>'
        f'<h3 class="list-title">{ikona("basket", 19)}Koszyki i przypisane zdania</h3>'
        f'<div class="results" id="koszyki">{wiersze}</div>'
        '<details class="results" id="bez-koszyka">'
        f'<summary>Zdania bez koszyka <span class="count">{_liczba_zdan(len(bez))}</span>{strzalka}</summary>'
        f'<ul>{"".join(bez)}</ul></details></section>'
    ), tytul


def _sekcja_zatrzymane(w: Widok, stan: dict) -> tuple[str, str]:
    tytul = f"Zatrzymane: {_oczysc_powod(stan.get('blad') or '')}"
    akcja = _przycisk(w, "ponow", "zatrzymane", "Spróbuj ponownie", "repeat", "Ponów układanie koszyków.", glowny=True)
    return (
        '<section data-stan="zatrzymane">'
        f'<div class="status stopped"><h3>{ikona("pause-circle", 19)}{escape(tytul)}</h3></div>'
        f'<div class="actions">{akcja}</div></section>'
    ), tytul


def wnetrze(w: Widok) -> tuple[str, bool]:
    """Zwraca `(wnętrze #cv-koszyki, czy bieg trwa)` — używane przez stronę i fragment odświeżania."""
    stan = koszyki_panel.stan(w.kon)
    cel = ba.dane_kandydata(w.kon) / "koszyki"
    tryb = _stan_widoku(stan, cel)
    if tryb == "brak":
        sekcja, tytul = _sekcja_brak(w)
    elif tryb == "katalog":
        sekcja, tytul = _sekcja_katalog()
    elif tryb == "zatwierdzenie":
        sekcja, tytul = _sekcja_zatwierdzenie(w, cel)
    elif tryb == "ukladanie":
        x, y = _postep_liczby(stan)
        sekcja, tytul = _sekcja_postep("ukladanie", f"Układam: krok {x} z {y}", "Postęp układania koszyków", x, y)
    elif tryb == "dopisywanie":
        x, y = _postep_liczby(stan)
        sekcja, tytul = _sekcja_postep("dopisywanie", f"Dopisuję nowe fakty: {x} z {y}", "Postęp dopisywania faktów", x, y)
    elif tryb == "gotowe":
        sekcja, tytul = _sekcja_gotowe(cel)
    else:
        sekcja, tytul = _sekcja_zatrzymane(w, stan)

    tip_ai = rama.atrybuty_podpowiedzi("Wybierz model używany do układania koszyków umiejętności.")
    naglowek = (
        f'<header class="section-header"><h2>{ikona("basket", 23)}Koszyki umiejętności</h2>'
        f'<a class="button" href="ustawienia/modele"{tip_ai}>'
        f'{ikona("adjustments", 19)}Ustawienia → Agent AI</a></header>'
        f'<p id="komunikat" class="sr-only" role="status">{escape(tytul)}</p>'
    )
    return naglowek + sekcja, stan.get("stan") == "w toku"


def blok(w: Widok) -> str:
    """Kontener `#cv-koszyki` z automatycznym odświeżaniem fragmentu we wszystkich stanach."""
    srodek, _ = wnetrze(w)
    odswiez = odswiez_atrybuty(ADRES_ODSWIEZANIA, ODSTEP_ODSWIEZANIA_S)
    return f'<div class="content" id="cv-koszyki"{odswiez}>{srodek}</div>'


def strona(w: Widok) -> str:
    """Pełna strona `/baza/koszyki` w ramie ekranu Moje CV."""
    return cz.rama_moje_cv(w, "Koszyki umiejętności", ADRES, blok(w), pokaz_gotowosc=False)


def obsluz_post(kon, pola: dict) -> tuple[int, str, str]:
    """Obsługuje akcje POST `/baza/koszyki`: `start`, `zatwierdz`, `od-nowa`, `ponow`."""
    akcja = (pola.get("akcja") or "").strip()
    if akcja in ("start", "ponow"):
        koszyki_panel.uruchom_reczne(kon)
    elif akcja in ("zatwierdz", "od-nowa"):
        wykonaj = koszyki_panel.zatwierdz if akcja == "zatwierdz" else koszyki_panel.uloz_katalog_od_nowa
        if not wykonaj(kon, wersja=pola.get("wersja_katalogu") or ""):
            return 409, "Przejrzyj aktualny katalog i ponów akcję.", ""
    else:
        return 400, "Nieznana akcja.", ""
    return 303, "", ADRES
