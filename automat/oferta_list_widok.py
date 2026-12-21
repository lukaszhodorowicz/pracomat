"""Renderowanie zakładki „List motywacyjny” w panelu: treść równa PDF oraz osobna karta krótkiej wersji.

Korzysta z jednej reguły granicy listu w `automat/list_tekst.py` (tej samej, której używa `bin/list-md2html.py`).
Krótka wersja, jeśli istnieje, pojawia się w osobnej karcie pod listem z przyciskiem „Kopiuj”
obsługiwanym przez istniejący mechanizm `button[data-kopiuj-cel]` w `panel_odswiez.js`.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path
from urllib.parse import quote

from automat import cv_tekst, list_tekst, rama
from automat.ikony import ikona

TYTUL_KROTKIEJ = "Krótka wersja do wklejenia w formularz"
OPIS_KROTKIEJ = "Nie jest częścią listu, użyj jej, gdy formularz nie przyjmuje pliku."
ID_KROTKIEJ = "list-krotka-tresc"


def _krotka_na_html(tekst: str) -> str:
    """Zamienia krótką wersję na bezpieczny HTML z przerwami akapitów zachowanymi w `textContent`."""
    akapity = [a.strip() for a in re.split(r"\n\s*\n", tekst.strip()) if a.strip()]
    return "\n\n".join(
        "<p>" + "<br>\n".join(list_tekst.inline(l.strip()) for l in ak.splitlines() if l.strip()) + "</p>"
        for ak in akapity
    )


def czytaj_cv_md(kat: Path, czytaj_fn) -> tuple[str, str]:
    """Zwraca `(nazwa_pliku, markdown CV)` ze źródła PDF (`cv-dopasowane*.html`), z zapasem na `.md`."""
    nazwa_html, html_cv = czytaj_fn(kat, "cv-dopasowane.html", "cv-dopasowane-en.html")
    nazwa_md, md_plik = czytaj_fn(kat, "cv-dopasowane.md", "cv-dopasowane-en.md")
    md = cv_tekst.html_do_md(html_cv) if html_cv.strip() else md_plik
    return nazwa_md or nazwa_html, md


def renderuj_list(md: str) -> str:
    """Zwraca HTML karty listu (od nagłówka do podpisu, jak PDF) i osobnej karty krótkiej wersji pod spodem."""
    bloki = list_tekst.bloki_listu_html(md, przesuniecie_naglowka=2)
    krotka = list_tekst.krotka_wersja(md)
    czesci: list[str] = []
    if bloki:
        czesci.append(f'<div class="doc-prose-card"><div class="cv-doc-md">{"\n".join(bloki)}</div></div>')
    if krotka:
        czesci.append(
            f'<article class="doc-prose-card doc-short-card" aria-label="{TYTUL_KROTKIEJ}">'
            '<div class="doc-short-head">'
            "<div>"
            f'<h3 class="doc-short-title">{TYTUL_KROTKIEJ}</h3>'
            f'<p class="doc-short-note">{OPIS_KROTKIEJ}</p>'
            "</div>"
            f'<button type="button" class="cv-btn-outline cv-btn-sm" data-kopiuj-cel="{ID_KROTKIEJ}">Kopiuj</button>'
            "</div>"
            f'<div class="cv-doc-md doc-short-body" id="{ID_KROTKIEJ}">{_krotka_na_html(krotka)}</div>'
            "</article>"
        )
    return "".join(czesci)


def panel_listu(kat: Path, tab: int, wiersz: int, wys: dict, *, firma: str, czytaj_fn, pusto_fn) -> str:
    """Składa pełną zawartość zakładki „List motywacyjny” (pasek + karta listu + ewentualna karta krótkiej wersji)."""
    _, md = czytaj_fn(kat, "list-motywacyjny.md", "list-motywacyjny-en.md")
    do_firmy = f" · dopasowany do {escape(firma)}" if firma else ""
    prawa = ""
    if wys["list_pdf"]:
        url = f"teczka/{tab}/{wiersz}/{quote(wys['list_pdf'], safe='')}"
        tip = rama.atrybuty_podpowiedzi(f"Otwiera {wys['list_pdf']} w nowej karcie.")
        prawa = (
            f'<a class="cv-btn-outline cv-btn-sm" href="{url}" target="_blank" rel="noopener"{tip}>'
            f'{ikona("download", 14)}Otwórz PDF listu</a>'
        )
    bar = f'<div class="cv-toolbar"><span><strong>List motywacyjny</strong>{do_firmy}</span>{prawa}</div>'
    if tresc := renderuj_list(md):
        return f"{bar}{tresc}"
    if wys["list_pdf"]:
        return f'{bar}<div class="doc-prose-card">{pusto_fn("Plik PDF z listem motywacyjnym jest gotowy do otwarcia powyżej.")}</div>'
    kom = "Brak listu motywacyjnego w teczce (kanał przyjmuje tylko CV)." if wys["list_pominiety"] else "Brak listu motywacyjnego w teczce."
    return f'{bar}<div class="doc-prose-card">{pusto_fn(kom)}</div>'
