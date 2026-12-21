"""Karta „Kontrola przed wysłaniem” na ekranie Teczka oferty: 5 sprawdzeń z `weryfikacja.md`.

Paski i wiersze pokazują zwięzłe nazwy i status ✓/!; szczegółowe opisy trafiają do `data-tooltip` (bez podpisów
pod wierszami), a pod listą stoi link „Pełny protokół kontroli” do `weryfikacja.md`.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from automat import rama, teczka, weryfikacja_styl as styl
from automat.ikony import ikona
from automat.strona_szablon import liczebnik

# Kolejność i nazwy 1:1 z makiety `docs/wyglad-2026-12/teczka-oferty.html` oraz filtrów z `automat/weryfikacja.py`
FILTRY_OPISY = (
    (
        "cv-filtr-faktow",
        "Prawdziwość faktów",
        "Każde zdanie ma pokrycie",
        "Są uwagi do pokrycia faktów",
    ),
    (
        "cv-filtr-jezyka",
        "Zgodność języka",
        "Język dokumentów zgodny z ofertą",
        "Są uwagi językowe do przejrzenia",
    ),
    (
        "cv-filtr-deklaracji",
        "Deklaracje i RODO",
        "Brak deklaracji, których nie potwierdziłeś",
        "Są deklaracje lub zgody do potwierdzenia",
    ),
    (
        "cv-filtr-jasnosci",
        "Jasność i styl",
        "Dokumenty są zwięzłe i czytelne",
        "Są uwagi do przejrzenia",
    ),
    (
        "cv-krytyk-dopasowania",
        "Dopasowanie do oferty",
        "Kluczowe wymagania pokryte",
        "Są uwagi do dopasowania wymagań",
    ),
)

_RX_WIERSZ_FILTRA = re.compile(r"^\|\s*`?([a-z0-9-]+)`?\s*\|(.+)\|\s*$")
_RX_RUNDA_STYLU = re.compile(r"^## Dodatkowa runda stylu \(R\d+\)\n(.*?)(?=^## |\Z)", re.M | re.S)
_RX_WYNIK_STYLU = re.compile(r"^- `([a-z0-9-]+)`: (OK|POPRAW|wyłączony w konfiguracji)$", re.M)


def kontrola_teczki(kat: Path | None) -> list[dict]:
    """Wyniki 5 filtrów z `weryfikacja.md` jako lista `{klucz, nazwa, ok, opis}`; pusta lista, gdy pliku nie ma."""
    if not kat or not (kat / "weryfikacja.md").is_file():
        return []
    try:
        tekst = (kat / "weryfikacja.md").read_text(encoding="utf-8")
    except OSError:
        return []
    w_protokole = "## protokół" not in tekst.lower()
    surowe: dict[str, list[str]] = {}
    for linia in tekst.splitlines():
        s = linia.strip()
        if s.startswith("## "):
            if s.lower().startswith("## protokół"):
                w_protokole = True
            elif w_protokole and surowe:
                break
            else:
                w_protokole = False
            continue
        if not w_protokole:
            continue
        m = _RX_WIERSZ_FILTRA.match(s)
        if not m:
            continue
        kl = m.group(1).strip().lower()
        if kl in surowe:
            continue
        komorki = [c.strip() for c in m.group(2).split("|") if c.strip() and c.strip() not in ("—", "-")]
        if komorki:
            surowe[kl] = komorki
    if not surowe:
        return []
    for sekcja in _RX_RUNDA_STYLU.findall(tekst):
        for filtr, werdykt in _RX_WYNIK_STYLU.findall(sekcja):
            surowe.setdefault(filtr, []).append(werdykt)
    wynik = []
    for kl, nazwa, opis_ok, opis_uwagi in FILTRY_OPISY:
        rundy = surowe.get(kl, [])
        if not rundy:
            wynik.append({"klucz": kl, "nazwa": nazwa, "ok": False, "opis": "Brak wyniku w protokole"})
            continue
        ostatni = rundy[-1]
        low = ostatni.lower()
        if low.startswith("ok"):
            byla_poprawka = any(not r.lower().startswith("ok") for r in rundy[:-1])
            opis = "Poprawione po kontroli — w porządku" if byla_poprawka else opis_ok
            wynik.append({"klucz": kl, "nazwa": nazwa, "ok": True, "opis": opis})
        elif "wyłączony" in low or "wylaczony" in low:
            wynik.append({"klucz": kl, "nazwa": nazwa, "ok": False, "opis": "Filtr wyłączony w ustawieniach"})
        else:
            wynik.append({"klucz": kl, "nazwa": nazwa, "ok": False, "opis": opis_uwagi})
    return wynik


def _uwagi_stylu(kat, tab, wiersz, zn):
    if zn is None:
        return ""
    uwagi = (teczka.czytaj_znacznik(kat).get("dane_biegu") or {}).get(styl.UWAGI) or {}
    if not uwagi:
        return ""
    return (
        '<form method="post" action="klik" class="offer-style-action">'
        f'<input type="hidden" name="akcja" value="{styl.AKCJA}">'
        f'<input type="hidden" name="tab" value="{tab}">'
        f'<input type="hidden" name="wiersz" value="{wiersz}">'
        f'<input type="hidden" name="znacznik" value="{escape(zn, quote=True)}">'
        f'<button type="submit" class="cv-btn-outline offer-style-btn" data-zaczynam="Poprawiam styl…">{styl.ETYKIETA}</button></form>'
    )


def karta_kontroli(kat: Path | None, tab: int, wiersz: int, *, w_toku: bool = False, zn_stylu: str | None = None) -> str:
    """Karta „Kontrola przed wysłaniem” z paskiem 5 segmentów, wierszami ✓/! i opisami wyłącznie w `data-tooltip`."""
    pozycje = kontrola_teczki(kat)
    if not pozycje:
        badge = '<span class="static-badge blue">W kolejce</span>' if w_toku else ""
        meter = (
            '<div class="checks-meter" aria-hidden="true">'
            + "".join('<span class="checks-meter-seg pending"></span>' for _ in range(5))
            + "</div>"
            if w_toku
            else ""
        )
        return (
            '<section class="cv-card" aria-label="Kontrola przed wysłaniem">'
            '<div class="card-head">'
            '<div class="card-title-row">'
            f'<span class="card-icon">{ikona("shield-check", 15)}</span>'
            '<h2 class="card-title">Kontrola przed wysłaniem</h2></div>'
            f"{badge}</div>"
            f"{meter}"
            '<p class="text-secondary cv-empty-note">Kontrola jeszcze nie została przeprowadzona.</p>'
            "</section>"
        )

    ok_n = sum(1 for f in pozycje if f["ok"])
    uwag_n = len(pozycje) - ok_n
    if uwag_n == 0:
        podsumowanie = f"{ok_n}/{len(pozycje)} OK"
        ton = "green"
    else:
        podsumowanie = f"{ok_n}/{len(pozycje)} · {uwag_n} {liczebnik(uwag_n, 'uwaga', 'uwagi', 'uwag')}"
        ton = "amber" if ok_n < len(pozycje) - 1 else "green"

    meter = (
        '<div class="checks-meter" aria-hidden="true">'
        + "".join(f'<span class="checks-meter-seg {"ok" if f["ok"] else "warn"}"></span>' for f in pozycje)
        + "</div>"
    )

    wiersze = []
    for f in pozycje:
        if f["ok"]:
            znak = '<span class="status-icon-circle ok" role="img" aria-label="w porządku">✓</span>'
            kl_w = "check-row"
        else:
            znak = '<span class="status-icon-circle warn" role="img" aria-label="są uwagi">!</span>'
            kl_w = "check-row is-warn"
        tip = rama.atrybuty_podpowiedzi(f["opis"])
        wiersze.append(
            f'<li class="{kl_w}" tabindex="0"{tip}>'
            '<div class="check-row-main">'
            f"{znak}"
            f'<span class="check-title">{escape(f["nazwa"])}</span>'
            "</div>"
            f'<span class="tooltip-cue" aria-hidden="true">{ikona("info-circle", 14)}</span>'
            "</li>"
        )

    tip_prot = rama.atrybuty_podpowiedzi("Otwiera pełny protokół kontroli wszystkich 5 sprawdzeń.")
    stopka = (
        f'<a class="protocol-link" href="teczka/{tab}/{wiersz}/weryfikacja.md"{tip_prot}>'
        f'{ikona("file-text", 14)}Pełny protokół kontroli</a>'
    )
    return (
        '<section class="cv-card" aria-label="Kontrola przed wysłaniem">'
        '<div class="card-head">'
        '<div class="card-title-row">'
        f'<span class="card-icon">{ikona("shield-check", 15)}</span>'
        '<h2 class="card-title">Kontrola przed wysłaniem</h2></div>'
        f'<span class="static-badge {ton} tabular">{escape(podsumowanie)}</span></div>'
        f"{meter}"
        f'<ul class="checks-list">{"".join(wiersze)}</ul>'
        f"{_uwagi_stylu(kat, tab, wiersz, zn_stylu)}"
        f"{stopka}</section>"
    )
