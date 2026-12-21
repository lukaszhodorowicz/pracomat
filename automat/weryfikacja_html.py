"""Widoczny tekst CV i mapa pozwalająca zmienić go z zachowaniem struktury HTML."""

import html
import re
from html.parser import HTMLParser

from automat.cv_tekst import BLOKI

_BLOKI = BLOKI | {"br", "hr", "h5", "h6", "main", "header", "footer", "table", "tr", "td", "th"}
_FORMATOWANIE = {"a", "b", "em", "i", "mark", "small", "span", "strong", "sub", "sup", "u"}
_NIEWIDOCZNE = {"head", "script", "style", "template", "title"}


class WidokHTML(HTMLParser):
    def __init__(self, surowy: str):
        super().__init__(convert_charrefs=False)
        self.surowy = surowy
        self.poczatki_linii = [0, *(m.end() for m in re.finditer("\n", surowy))]
        self.znaki = []
        self.pozycje = []
        self.otwarte = []
        self.pary = []
        self.ukryte = []
        self.feed(surowy)
        self.close()
        self.tekst = "".join(self.znaki)

    def _pozycja(self):
        linia, kolumna = self.getpos()
        return self.poczatki_linii[linia - 1] + kolumna

    def _separator(self):
        self.znaki.append("\n")
        self.pozycje.append(None)

    def handle_starttag(self, tag, attrs):
        if tag in _NIEWIDOCZNE:
            self.ukryte.append(tag)
        if self.ukryte:
            return
        if tag in _BLOKI:
            self._separator()
        if tag in _FORMATOWANIE:
            start = self._pozycja()
            self.otwarte.append((tag, len(self.znaki), (start, start + len(self.get_starttag_text()))))

    def handle_endtag(self, tag):
        if self.ukryte:
            if tag == self.ukryte[-1]:
                self.ukryte.pop()
            return
        if tag in _BLOKI:
            self._separator()
        if self.otwarte and self.otwarte[-1][0] == tag:
            _, poczatek, otwarcie = self.otwarte.pop()
            start = self._pozycja()
            zamkniecie = (start, self.surowy.index(">", start) + 1)
            self.pary.append((poczatek, len(self.znaki), otwarcie, zamkniecie))

    def handle_data(self, data):
        if self.ukryte:
            return
        start = self._pozycja()
        self.znaki.extend(" " if znak.isspace() else znak for znak in data)
        self.pozycje.extend((i, i + 1) for i in range(start, start + len(data)))

    def handle_entityref(self, name):
        self._encja("&" + name)

    def handle_charref(self, name):
        self._encja("&#" + name)

    def _encja(self, encja):
        if self.ukryte:
            return
        start = self._pozycja()
        koniec = start + len(encja)
        if self.surowy[koniec:koniec + 1] == ";":
            koniec += 1
        znaki = html.unescape(self.surowy[start:koniec])
        self.znaki.extend(" " if znak.isspace() else znak for znak in znaki)
        self.pozycje.extend([(start, koniec)] * len(znaki))

    def podmien(self, start: int, koniec: int, nowy: str) -> str:
        """Podmienia zakres tekstu i usuwa znaczniki formatujące opróżnione przez edycję."""
        usuwane = {p for p in self.pozycje[start:koniec] if p is not None}
        wstaw = min(usuwane)[0]
        for lewo, prawo, otwarcie, zamkniecie in self.pary:
            if start <= lewo < prawo <= koniec:
                usuwane.update((otwarcie, zamkniecie))
        fragmenty = []
        kursor = 0
        for lewo, prawo in sorted(usuwane):
            fragmenty.append(self.surowy[kursor:lewo])
            if lewo == wstaw:
                fragmenty.append(html.escape(nowy, quote=False))
            kursor = prawo
        fragmenty.append(self.surowy[kursor:])
        return "".join(fragmenty)
