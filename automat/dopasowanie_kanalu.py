"""Rozpoznawanie firmy i tytułu na konkretnej stronie ogłoszenia."""

import json
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from automat import teczka


_DOMENY_ATS = ("ashbyhq.com", "lever.co", "workable.com", "greenhouse.io")


def host(url):
    try:
        adres = urlsplit(url)
        return (adres.hostname or "").removeprefix("www.") if adres.scheme in ("https", "http") else ""
    except ValueError:
        return ""


def w_domenie(adres, domena):
    return adres == domena or adres.endswith("." + domena)


def slowa(tekst):
    return re.findall(r"[^\W_]+", (tekst or "").casefold())


def tytul_pasuje(oczekiwany, znaleziony, firma=""):
    """Porównuje pełny tytuł, dopuszczając nazwę pracodawcy na jednym końcu."""
    cel = slowa(oczekiwany)
    nazwa, rola = slowa(firma), slowa(znaleziony)
    return bool(cel and rola in (cel, nazwa + cel, cel + nazwa))


def konkretna_sciezka(url):
    """Odrzuca adresy główne i adresy samych kont w znanych ATS."""
    if not (domena := host(url)):
        return False
    sciezka = urlsplit(url).path.strip("/").lower()
    czesci = sciezka.split("/")
    if not sciezka:
        return False
    if any(w_domenie(domena, d) for d in _DOMENY_ATS):
        return len(czesci) >= 2
    return True


def pracodawca_jsonld(organizacja):
    """Nazwa z `hiringOrganization` zapisanego jako napis, obiekt z `name` albo lista takich wpisów."""
    if isinstance(organizacja, list):
        return next(filter(None, map(pracodawca_jsonld, organizacja)), "")
    nazwa = organizacja.get("name") if isinstance(organizacja, dict) else organizacja
    return " ".join(nazwa.split()) if isinstance(nazwa, str) else ""


_PUSTE = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Strona(HTMLParser):
    def __init__(self):
        super().__init__()
        self.element = ""
        self.bufor = []
        self.naglowki = []
        self.tytuly = []
        self.oferty = []
        self.linki = []
        self.href = ""
        self.tekst_linku = []
        self.opisy_linku = ()
        self.pracodawcy_naglowka = []
        self.naglowek_firmy = None  # [znacznik, głębokość, tekst] nagłówka pracodawcy pracuj.pl

    def handle_starttag(self, tag, attrs):
        atrybuty = dict(attrs)
        if self.naglowek_firmy and tag not in _PUSTE:
            self.naglowek_firmy[1] += 1
        elif atrybuty.get("data-test") == "text-employerName":
            self.naglowek_firmy = [tag, 0, []]
        if tag == "a" and (href := atrybuty.get("href")):
            self.href, self.tekst_linku = href, []
            self.opisy_linku = (atrybuty.get("title"), atrybuty.get("aria-label"))
        if tag in ("title", "h1") or (tag == "script" and atrybuty.get("type") == "application/ld+json"):
            self.element, self.bufor = tag, []

    def handle_data(self, tekst):
        if self.naglowek_firmy and not self.naglowek_firmy[1]:
            self.naglowek_firmy[2].append(tekst)
        if self.href:
            self.tekst_linku.append(tekst)
        if self.element:
            self.bufor.append(tekst)

    def handle_endtag(self, tag):
        if self.naglowek_firmy and tag not in _PUSTE:
            if self.naglowek_firmy[1]:
                self.naglowek_firmy[1] -= 1
            else:
                self.pracodawcy_naglowka.append(" ".join("".join(self.naglowek_firmy[2]).split()))
                self.naglowek_firmy = None
        if tag == "a" and self.href:
            self.linki.append((self.href, "".join(self.tekst_linku), *self.opisy_linku))
            self.href = ""
        if self.element != tag:
            return
        tekst = " ".join("".join(self.bufor).split())
        self.element = ""
        if tag == "h1":
            self.naglowki.append(tekst)
        elif tag == "title":
            self.tytuly.append(tekst)
        else:
            try:
                self._dane(json.loads(tekst))
            except ValueError:
                pass

    def _dane(self, dane):
        if isinstance(dane, list):
            for wpis in dane:
                self._dane(wpis)
        elif isinstance(dane, dict):
            typ = dane.get("@type")
            if typ == "JobPosting" or (isinstance(typ, list) and "JobPosting" in typ):
                tytul = dane.get("title")
                self.oferty.append((tytul if isinstance(tytul, str) else "",
                                    pracodawca_jsonld(dane.get("hiringOrganization"))))
            self._dane(dane.get("@graph"))


def _tozsamosc_adresu(url):
    adres = urlsplit(url)
    return host(url), adres.port, adres.path.rstrip("/"), adres.query


def _slug_pasuje(tytul, slug):
    cel = slowa(tytul)
    pozycja = 0
    for slowo in slowa(slug):
        if pozycja < len(cel) and slowo == cel[pozycja]:
            pozycja += 1
        elif not slowo.isdecimal():
            return False
    return bool(cel and pozycja == len(cel))


def _linki_do_roli(linki, url, tytul, firma):
    """Rozpoznaje listę po odsyłaczach do roli niezależnie od systemu i ścieżki."""
    biezacy = _tozsamosc_adresu(url)
    odwiedzone = {biezacy}
    for link, *opisy in linki:
        try:
            adres = urljoin(url, link)
            if not host(adres):
                continue
            docelowy = _tozsamosc_adresu(adres)
        except ValueError:
            continue
        if docelowy in odwiedzone:
            continue
        slug = unquote(docelowy[2].rsplit("/", 1)[-1])
        if _slug_pasuje(tytul, slug) or any(tytul_pasuje(tytul, opis, firma) for opis in opisy):
            odwiedzone.add(docelowy)
            yield urlsplit(adres)._replace(fragment="").geturl()


def ogloszenie_html(html, url, tytul, firma, *, odsylacze=None):
    """Zwraca tytuł, zgodność roli, jawnego pracodawcę i odsyłacze z listy."""
    strona = _Strona()
    strona.feed(html)
    if linki := list(_linki_do_roli(strona.linki if odsylacze is None else odsylacze, url, tytul, firma)):
        return "", False, "", linki
    pracodawcy = list(dict.fromkeys(nazwa for _, nazwa in strona.oferty if nazwa))
    if not pracodawcy and w_domenie(host(url), "pracuj.pl"):
        pracodawcy = list(dict.fromkeys(filter(None, strona.pracodawcy_naglowka)))
    # Jawna sprzeczność obowiązuje także wtedy, gdy tytuł roli pochodzi z H1.
    pracodawca = next((nazwa for nazwa in pracodawcy if not ta_sama_firma(firma, nazwa)),
                      next(iter(pracodawcy), ""))
    tytuly = [rola for rola, _ in strona.oferty if rola] + strona.naglowki + strona.tytuly
    for rola in tytuly:
        if any(tytul_pasuje(tytul, rola, nazwa) for nazwa in (firma, *pracodawcy)):
            return rola, True, pracodawca, []
    return next(iter(tytuly), ""), False, pracodawca, []


SZUM_FIRMY = re.compile(
    r"-(sp-z-o-o|sp-k|s-a|spolka-z-o-o|inc|ltd|llc|gmbh|group|co|hq|polska|poland|careers|jobs)\b"
)


def ta_sama_firma(a: str, b: str) -> bool:
    """Firma z wiersza i ze strony (albo konto tablicy w adresie): bez form prawnych i myślników porównujemy
    pełne nazwy, z tolerancją przyrostka HQ („acmehq” ~ „Acme”, „Studio Próbne Polska” ~ „Studio Próbne”, „zupelnie-inna-firma” ≁ „Alfa”)."""
    x, y = (SZUM_FIRMY.sub("", teczka.slug(n)).replace("-", "") for n in (a, b))
    return bool(x and y and (x == y or x + "hq" == y or y + "hq" == x))
