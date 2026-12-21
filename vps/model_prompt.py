"""Składanie stałego początku zapytania niezależnie od dostawcy."""

from hashlib import sha256
from html import unescape
from html.parser import HTMLParser

from model_obca_tresc import REGULA, opakuj


class _TekstOgloszenia(HTMLParser):
    BLOKI = frozenset(("p", "div", "br", "li", "ul", "ol", "section", "h1", "h2", "h3", "h4", "tr", "td"))
    UKRYTE = frozenset(("script", "style", "template", "head"))

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.wynik = []
        self.ukryte = []
        self.html = False
        self.link = ""

    def handle_starttag(self, tag, attrs):
        self.html = True
        if tag in self.UKRYTE:
            self.ukryte.append(tag)
        elif tag in self.BLOKI and not self.ukryte:
            self.wynik.append("\n")
        elif tag == "a" and not self.ukryte:
            adres = dict(attrs).get("href") or ""
            if adres.startswith(("https://", "http://", "mailto:", "tel:")):
                self.link = adres

    def handle_endtag(self, tag):
        if self.ukryte and self.ukryte[-1] == tag:
            self.ukryte.pop()
        elif tag in self.BLOKI and not self.ukryte:
            self.wynik.append("\n")

        elif tag == "a" and self.link and not self.ukryte:
            if not self.wynik or self.link != self.wynik[-1]:
                self.wynik.append(f" ({self.link})")
            self.link = ""

    def handle_data(self, data):
        if not self.ukryte:
            self.wynik.append(data)

    def handle_entityref(self, name):
        self.handle_data(unescape(f"&{name};"))

    def handle_charref(self, name):
        self.handle_entityref(f"#{name}")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)


def normalizuj_ogloszenie(tekst):
    """Zachowuje tekst i kolejność wierszy, usuwa powtórzone wiersze i techniczny HTML."""
    parser = _TekstOgloszenia()
    parser.feed(tekst)
    parser.close()
    if parser.html:
        tekst = "".join(parser.wynik)
    return "\n".join(dict.fromkeys(linia.strip() for linia in tekst.splitlines() if linia.strip()))


def opakuj_stale(tekst, zrodlo):
    """Oznaczenie zależy od danych. `opakuj` nadal neutralizuje znaczniki w samej treści."""
    znacznik = sha256(tekst.encode("utf-8")).hexdigest()[:12]
    return opakuj(tekst, zrodlo, znacznik=znacznik)


def prefiks(*, baza="", cv="", ogloszenie=""):
    """Każdy blok można zapisać osobno. Ogłoszenie jest blokiem danych spoza systemu."""
    wspolny = [REGULA]
    if cv:
        wspolny.append(f"# Bazowe CV kandydata\n\n{cv}")
    if baza:
        wspolny.append(f"# Baza faktów\n\n{baza}")
    bloki = ["\n\n".join(wspolny)]
    if ogloszenie:
        bloki.append(opakuj_stale(normalizuj_ogloszenie(ogloszenie), "ogłoszenie"))
    return tuple(bloki)


def bloki_prefiksu(staly):
    """Zachowuje obsługę jednego bloku podawanego przez dotychczasowych klientów bramy."""
    if isinstance(staly, str):
        return (staly,) if staly else ()
    return tuple(staly)


def polacz(staly, zmienny):
    return "\n\n".join(filter(None, (*bloki_prefiksu(staly), zmienny)))


class ZadanieAgenta(str):
    """Pełny tekst zadania z wydzielonym systemem dla klientów obsługujących tę rolę."""

    def __new__(cls, stale, zmienne):
        obj = super().__new__(cls, polacz(stale, zmienne))
        obj.bloki = bloki_prefiksu(stale)
        obj.system = polacz(obj.bloki, "")
        obj.tresc = zmienne
        return obj


def czesci_zadania(zadanie):
    if isinstance(zadanie, ZadanieAgenta):
        return zadanie.system, zadanie.tresc
    return "", zadanie
