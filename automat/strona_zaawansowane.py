"""Strona `/zaawansowane` (Bezpieczniki): co jest poza ekranem ustawień i dlaczego, z nazwą pliku i linią; tylko do odczytu.

Wartości kluczy nie są pokazywane (to ścieżki, adresy i tokeny); strona mówi, gdzie zajrzeć i czemu nie da się tego zmienić
kliknięciem. Źródłem jest lista `POZA` ze schematu kluczy. Opisy powodów siedzą w `data-tooltip` (wzór: `ustawienia.html`).
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from automat import rama
from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat import ustawienia_widok as uw
from automat.ikony import ikona
from automat.strona_widok import Widok

OPIS_BEZPIECZNIKOW = (
    "Tych rzeczy nie zmieniasz kliknięciem: zmiana w złym momencie gubi stan, odcina dostęp albo zawiesza pracę. "
    "Zmieniasz je w pliku, gdy wiesz, po co."
)


def _linia(plik: Path, wzorzec: tuple) -> int | None:
    """Numer pierwszej linii z kluczem albo sekcją wzorca (przybliżony: pierwsze trafienie po nazwie)."""
    glowa = [w for w in wzorzec if w not in ("*", "**")]
    if not glowa:
        return None
    ostatni = glowa[-1]
    rx = re.compile(
        rf"^\s*(\[+[^\]]*\b{re.escape(ostatni)}\b[^\]]*\]+|{re.escape(ostatni)}\s*=)"
    )
    try:
        for n, linia in enumerate(plik.read_text(encoding="utf-8").splitlines(), 1):
            if rx.match(linia):
                return n
    except OSError:
        return None
    return None


def _nazwa(wzorzec: tuple) -> str:
    if wzorzec == ("**",):
        return "cały plik"
    return ".".join("…" if w in ("*", "**") else w for w in wzorzec) + (
        " (cała sekcja)" if wzorzec[-1] == "**" else ""
    )


def sekcja_bezpieczniki(w: Widok) -> str:
    """Sekcja „Bezpieczniki” tylko do odczytu (używana na `/zaawansowane` oraz w trybie „Wszystkie (7)”)."""
    pliki, wiersze = us.sciezki_plikow(w.kon), []
    for litera, wzorzec, powod in uk.POZA:
        linia = _linia(pliki[litera], wzorzec)
        nr_txt = f"linia {linia}" if linia else "—"
        tip = rama.atrybuty_podpowiedzi(powod, kotwica=".fuse-title")
        wiersze.append(
            f'<div class="fuse-row"{tip}>'
            '<div class="fuse-left">'
            f'<span class="fuse-title"><code>{escape(_nazwa(wzorzec))}</code>{rama.ikona_podpowiedzi()}</span>'
            "</div>"
            '<div class="fuse-right">'
            f'<span class="fuse-value-box">{ikona("lock", 12)}<span>{escape(uk.PLIKI_NAZWY[litera])}</span></span>'
            f'<span class="fuse-live-note">{escape(nr_txt)}</span>'
            "</div></div>"
        )
    intro_tip = rama.atrybuty_podpowiedzi(OPIS_BEZPIECZNIKOW)
    karta_tip = rama.atrybuty_podpowiedzi("Klucze techniczne chronione przed przypadkową zmianą w panelu.", kotwica=".card-title-row")
    return (
        '<div class="section-intro">'
        f'<h2 class="section-h2"{intro_tip}>'
        f'{ikona("lock", 20)}<span>Bezpieczniki</span>'
        f'<span class="static-badge gray">{ikona("lock", 12)}Tylko do odczytu</span>'
        f'<span class="static-badge gray tabular">{len(uk.POZA)}</span>'
        f"{rama.ikona_podpowiedzi()}</h2></div>"
        '<section class="cv-card" aria-label="Bezpieczniki — klucze poza ekranem">'
        '<div class="ust-card-head">'
        f'<div class="card-title-row"{karta_tip}>'
        f'<h3 class="cv-card-title">Ograniczenia i klucze poza panelem</h3>{rama.ikona_podpowiedzi()}'
        "</div></div>"
        f'<div class="fuse-list">{"".join(wiersze)}</div>'
        "</section>"
    )


def strona(w: Widok, zapytanie: dict | None = None) -> str:
    """Ekran `/zaawansowane` (Bezpieczniki) we wspólnym układzie Ustawień (7 grup po lewej)."""
    from automat import strona_ustawienia as su  # noqa: PLC0415

    wszystkie = ((zapytanie or {}).get("widok") or [""])[0] == "wszystkie"
    if wszystkie:
        tresc = su.tresc_wszystkie(w, aktywny="zaawansowane")
    else:
        tresc = su.zloz_uklad(
            w,
            aktywny="zaawansowane",
            prawa=f'<div class="settings-group-block" id="section-bezpieczniki">{sekcja_bezpieczniki(w)}</div>',
            wszystkie=False,
        )
    from automat import ustawienia_rama as ur  # noqa: PLC0415

    pasek_lewa, pasek_prawa = ur.pasek_gorny(w, "zaawansowane", wszystkie=wszystkie)
    d = w.dane_ramy()
    return rama.strona_html(
        "Ustawienia: Bezpieczniki",
        "ustawienia",
        tresc,
        w.token,
        d["liczniki"],
        d["ostatnie"],
        d["nastepne"],
        d["wskaznik"],
        d["trwa"],
        dodatkowy_css=uw.USTAWIENIA_CSS,
        agent_aktywny=w.aktywna,
        pasek_lewa=pasek_lewa,
        pasek_prawa=pasek_prawa,
        stan_automatu=d["stan_automatu"],
    )
