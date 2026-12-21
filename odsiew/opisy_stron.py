"""Widoczne sekcje opisu na stronach ofert agregatorów."""

from html.parser import HTMLParser
from urllib.parse import urlsplit


SEKCJE = {
    "workingnomads.com": ("class", "jd-description"),
    "weworkremotely.com": ("class", "lis-container__job__content__description"),
    "jobicy.com": ("id", "jv-full-description"),
    "remoteok.com": ("itemprop", "description"),
}
UKRYTE = {"script", "style", "template"}


class _SekcjaOpisu(HTMLParser):
    def __init__(self, atrybut, wartosc):
        super().__init__()
        self.atrybut, self.wartosc = atrybut, wartosc
        self.glebokosc = 0
        self.ukryte = []
        self.fragmenty = []
        self.opis = ""

    def handle_starttag(self, tag, attrs):
        if self.opis:
            return
        if tag in UKRYTE:
            self.ukryte.append(tag)
        if self.ukryte:
            return
        if tag == "div":
            if self.glebokosc or self.wartosc in (dict(attrs).get(self.atrybut) or "").split():
                self.glebokosc += 1
        if self.glebokosc:
            self.fragmenty.append(" ")

    def handle_endtag(self, tag):
        if self.ukryte:
            if tag == self.ukryte[-1]:
                self.ukryte.pop()
            return
        if not self.glebokosc:
            return
        self.fragmenty.append(" ")
        if tag == "div":
            self.glebokosc -= 1
            if not self.glebokosc:
                self.opis = " ".join("".join(self.fragmenty).split())
                self.fragmenty.clear()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data):
        if self.glebokosc and not self.ukryte:
            self.fragmenty.append(data)


def widoczny_opis(url: str, html: str) -> str:
    """Zwraca tekst sekcji opisu, z pominięciem otaczającej strony i alternatywnych układów."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    sekcja = SEKCJE.get(host)
    if not sekcja:
        return ""
    parser = _SekcjaOpisu(*sekcja)
    parser.feed(html)
    parser.close()
    return parser.opis
