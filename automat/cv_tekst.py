"""Podgląd CV w Markdown wyprowadzany kodem z `cv-dopasowane.html`, czyli z pliku, z którego powstaje PDF.

Filtry czytają `cv-dopasowane.md`, a PDF robi `bin/zrob-pdf.py` z HTML-a. Gdy oba pisał model
osobno, filtr mógł zatwierdzić tekst, którego nie ma w PDF (przegląd 04.11, KW1). Teraz model
pisze tylko HTML, a podgląd jest jego wiernym tłumaczeniem; HTML dostaje późniejszą datę zmiany,
bo `zrob-pdf.py` odmawia, gdy podgląd jest nowszy.
"""

from __future__ import annotations

import os
import time
from html.parser import HTMLParser
from pathlib import Path

NAGLOWKI = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### "}
BLOKI = {"p", "li", "section", "article", "ul", "ol", "div", "time", *NAGLOWKI}


class _Md(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linie, self.biezaca, self.przedrostek = [], [], ""

    def _zamknij(self):
        tekst = " ".join("".join(self.biezaca).split())
        if tekst:
            self.linie.append(self.przedrostek + tekst)
        self.biezaca, self.przedrostek = [], ""

    def handle_starttag(self, tag, attrs):
        if tag in BLOKI:
            self._zamknij()
            self.przedrostek = NAGLOWKI.get(tag, "- " if tag == "li" else "")
        elif tag in ("strong", "b"):
            self.biezaca.append("**")
        elif tag in ("em", "i"):
            self.biezaca.append("*")
        elif tag == "br":
            self._zamknij()

    def handle_endtag(self, tag):
        if tag in BLOKI:
            self._zamknij()
        elif tag in ("strong", "b"):
            self.biezaca.append("**")
        elif tag in ("em", "i"):
            self.biezaca.append("*")

    def handle_data(self, data):
        self.biezaca.append(data)


def html_do_md(html: str) -> str:
    """Tekst HTML-a CV jako Markdown: nagłówki, punkty, akapity, pogrubienia; bez dopisanych treści."""
    p = _Md()
    p.feed(html or "")
    p.close()
    p._zamknij()
    wynik = []
    for linia in p.linie:
        if linia.startswith("#") and wynik:
            wynik.append("")
        wynik.append(linia)
    return "\n".join(wynik) + "\n"


def zapisz_cv(kat: Path, html: str) -> None:
    """HTML do teczki, podgląd z HTML-a, potem HTML dostaje późniejszą datę zmiany niż podgląd."""
    (kat / "cv-dopasowane.html").write_text(
        html if html.endswith("\n") else html + "\n", encoding="utf-8"
    )
    (kat / "cv-dopasowane.md").write_text(html_do_md(html), encoding="utf-8")
    teraz = time.time() + 1
    os.utime(kat / "cv-dopasowane.html", (teraz, teraz))
