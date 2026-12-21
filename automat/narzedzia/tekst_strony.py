"""Zamienia HTML strony na tekst, opcjonalnie zachowując nagłówki i pogrubienia."""

import html
import re
from html.parser import HTMLParser


class _TekstZNaglowkami(HTMLParser):
    """Zachowuje nagłówki, pogrubione wiersze i pogrubione etykiety na ich początku."""

    _NAGLOWKI = {f"h{poziom}": "#" * poziom for poziom in range(1, 7)}
    _BLOKI = {
        "address", "article", "aside", "blockquote", "body", "br", "caption", "center",
        "dd", "details", "dialog", "dir", "div", "dl", "dt", "fieldset", "figcaption",
        "figure", "footer", "form", "header", "hgroup", "hr", "legend", "li", "main",
        "menu", "nav", "ol", "p", "pre", "search", "section", "summary", "table",
        "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
    }
    _PUSTE = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
              "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.wiersze = []
        self.fragmenty = []
        self.prefiks = ""
        self.elementy = []
        self.poczatek_zwyklego = None

    @staticmethod
    def _waga_fontu(tag, styl, odziedziczona):
        wynik = max(700, odziedziczona) if tag in ("b", "strong", "th") else odziedziczona
        wazny = False
        for deklaracja in styl.split(";"):
            nazwa, _, wartosc = deklaracja.partition(":")
            if nazwa.strip().lower() != "font-weight":
                continue
            dopasowanie = re.fullmatch(
                r"\s*(normal|bold|bolder|inherit|[0-9]+(?:\.[0-9]+)?)\s*(!\s*important)?\s*",
                wartosc, flags=re.I,
            )
            if not dopasowanie or (wazny and not dopasowanie[2]):
                continue
            waga = dopasowanie[1].lower()
            wazny = bool(dopasowanie[2])
            if waga == "bolder":
                wynik = 400 if odziedziczona < 350 else 700 if odziedziczona < 550 else 900
                wynik = max(wynik, odziedziczona)
            elif waga == "inherit":
                wynik = odziedziczona
            elif waga in ("normal", "bold"):
                wynik = 400 if waga == "normal" else 700
            else:
                wynik = float(waga)
        return wynik

    def _zakoncz_wiersz(self):
        tekst = " ".join("".join(self.fragmenty).split())
        if tekst:
            if self.prefiks:
                tekst = f"{self.prefiks} {tekst}"
            elif self.poczatek_zwyklego is None:
                tekst = f"**{tekst}**"
            else:
                etykieta = " ".join("".join(self.fragmenty[:self.poczatek_zwyklego]).split())
                if etykieta:
                    reszta = " ".join("".join(self.fragmenty[self.poczatek_zwyklego:]).split())
                    tekst = f"**{etykieta}** {reszta}"
            self.wiersze.append(tekst)
        self.fragmenty.clear()
        self.poczatek_zwyklego = None

    def handle_starttag(self, tag, attrs):
        if tag in self._NAGLOWKI:
            self._zakoncz_wiersz()
            self.prefiks = self._NAGLOWKI[tag]
        elif tag in self._BLOKI:
            self._zakoncz_wiersz()
        if tag not in self._PUSTE:
            odziedziczona = self.elementy[-1][1] if self.elementy else 400
            styl = dict(attrs).get("style") or ""
            self.elementy.append((tag, self._waga_fontu(tag, styl, odziedziczona)))

    def handle_endtag(self, tag):
        if tag in self._NAGLOWKI:
            self._zakoncz_wiersz()
            self.prefiks = ""
        elif tag in self._BLOKI:
            self._zakoncz_wiersz()
        for i in range(len(self.elementy) - 1, -1, -1):
            if self.elementy[i][0] == tag:
                del self.elementy[i:]
                break

    def handle_data(self, data):
        if (self.poczatek_zwyklego is None and data.strip()
                and not (self.elementy and self.elementy[-1][1] >= 600)):
            self.poczatek_zwyklego = len(self.fragmenty)
        self.fragmenty.append(data)

    def tekst(self, kod_html):
        self.feed(kod_html)
        self.close()
        self._zakoncz_wiersz()
        return "\n".join(self.wiersze)


def tekst_ze_strony(kod_html: str, *, zachowaj_naglowki=False) -> tuple:
    """(tytuł, tekst) z HTML: bez skryptów i stylów, znaczniki zamienione na spacje."""
    m = re.search(r"<title[^>]*>(.*?)</title\s*>", kod_html, re.I | re.S)
    tytul = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip() if m else ""
    t = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1\s*>", " ", kod_html, flags=re.I | re.S)
    if zachowaj_naglowki:
        return tytul, _TekstZNaglowkami().tekst(t)
    t = re.sub(r"</(p|div|li|h[1-6]|tr|br)\s*>|<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = "\n".join(re.sub(r"[ \t\r\f\v]+", " ", x).strip() for x in t.splitlines())
    return tytul, re.sub(r"\n{3,}", "\n\n", t).strip()
