"""Odsyłacze do aplikowania z treści HTML i techniczne ścieżki systemów ATS."""

import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urldefrag, urljoin, urlsplit

from automat.dopasowanie_kanalu import host, konkretna_sciezka, w_domenie


_DOMENA_ATS = re.compile(
    r'(?:^|\.)(?:erecruiter\.pl|traffit\.com|peopleforce\.io|recruitee\.com'
    r'|greenhouse\.io|ashbyhq\.com|workable\.com|lever\.co|smartrecruiters\.com'
    r'|bamboohr\.com|zohorecruit\.(?:com|eu|in|com\.au|jp|ca)|teamtailor\.com'
    r'|recruitify\.ai|softgarden\.(?:de|io|com)|myworkdayjobs\.com'
    r'|successfactors\.(?:com|eu)|icims\.com|jobvite\.com)$'
)
_POZA_TRESCIA = {'head', 'header', 'footer', 'nav', 'aside', 'template'}
_ROLE_POZA_TRESCIA = {'banner', 'contentinfo', 'navigation', 'complementary'}
_TAGI_PUSTE = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
              'meta', 'param', 'source', 'track', 'wbr'}
_PRZYCISK_APLIKACJI = re.compile(r'^(?:aplikuj|apply|formularz (?:aplikacyjny|zgłoszeniowy))(?:\b|$)', re.I)
_DOMENY_SPOLECZNOSCIOWE = (
    'facebook.com', 'fb.com', 'instagram.com', 'linkedin.com', 'tiktok.com',
    'twitter.com', 'x.com', 'youtube.com', 'youtu.be', 'threads.net',
)
_DOMENY_MAP = ('maps.app.goo.gl', 'openstreetmap.org', 'maps.apple.com')
_DOMENA_GOOGLE = re.compile(r'(?:^|\.)google\.(?:com|[a-z]{2}|(?:com|co)\.[a-z]{2})$')
_GRAFIKA = re.compile(r'\.(?:avif|bmp|gif|ico|jpe?g|png|svgz?|tiff?|webp)$', re.I)


def domena_ats(url):
    return bool(_DOMENA_ATS.search(host(url)))


def adres_ats(url):
    """Wybiera kandydatów do pobrania, używając znanych formatów adresów ATS."""
    domena = host(url)
    if not domena_ats(url) or not konkretna_sciezka(url):
        return False
    adres = urlsplit(url)
    sciezka = unquote(adres.path).strip('/').lower()
    if w_domenie(domena, 'erecruiter.pl'):
        formularz = sciezka.rsplit('/', 1)[-1] in {'offer.aspx', 'offeradd.aspx', 'recruitmentform.aspx'}
        return formularz and bool(parse_qs(adres.query.lower()).get('webid'))
    if w_domenie(domena, 'traffit.com'):
        return bool(re.fullmatch(r'public/(?:an|form/a)/[^/]+', sciezka))
    if w_domenie(domena, 'workable.com'):
        return domena == 'apply.workable.com' and bool(
            re.fullmatch(r'[^/]+/j/[a-z0-9]+(?:/apply)?', sciezka)
        )
    if w_domenie(domena, 'lever.co'):
        return bool(re.fullmatch(r'[^/]+/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?:/apply)?', sciezka))
    if w_domenie(domena, 'smartrecruiters.com'):
        return bool(re.fullmatch(r'[^/]+/\d+(?:-[^/]+)?(?:/apply)?', sciezka))
    return True


class _Tresc(HTMLParser):
    def __init__(self, *, tylko_glowna=False):
        super().__init__()
        self.tylko_glowna = tylko_glowna
        self.glowna = []
        self.poza_trescia = []
        self.linki = []
        self.link = None
        self.typy_pol = None
        self.metoda_post = False
        self.tekst_przycisku = None
        self.przycisk_aplikacji = False
        self.ma_pole_pliku = False
        self.ma_aplikacje_z_emailem = False

    def handle_starttag(self, tag, attrs):
        atrybuty = dict(attrs)
        role = (atrybuty.get('role') or '').lower().split()
        if self.poza_trescia or tag in _POZA_TRESCIA or _ROLE_POZA_TRESCIA.intersection(role):
            if tag not in _TAGI_PUSTE:
                self.poza_trescia.append(tag)
            return
        if self.tylko_glowna:
            if not self.glowna and tag != 'main' and 'main' not in role:
                return
            if tag not in _TAGI_PUSTE:
                self.glowna.append(tag)
        if tag == 'a' and (href := atrybuty.get('href')):
            opisy = [atrybuty.get(k) or '' for k in ('aria-label', 'title')]
            self.link = (href, atrybuty.get('data-test') == 'anchor-apply', opisy)
        if tag == 'form':
            self.typy_pol = set()
            self.metoda_post = (atrybuty.get('method') or '').strip().lower() == 'post'
            self.przycisk_aplikacji = False
            if akcja := atrybuty.get('action'):
                self.linki.append((akcja, False, ()))
        if self.typy_pol is not None:
            typ = (atrybuty.get('type') or '').strip().lower()
            etykieta = atrybuty.get('aria-label') or atrybuty.get('title') or ''
            if tag == 'input':
                self.typy_pol.add(typ)
                if typ == 'submit':
                    self._sprawdz_przycisk(etykieta, atrybuty.get('value') or '')
            elif tag == 'button' and typ in ('', 'submit'):
                self._sprawdz_przycisk(etykieta)
                self.tekst_przycisku = []

    def _sprawdz_przycisk(self, *etykiety):
        self.przycisk_aplikacji |= any(_PRZYCISK_APLIKACJI.match(tekst.strip()) for tekst in etykiety)

    def handle_data(self, dane):
        if self.poza_trescia:
            return
        if self.link:
            self.link[2].append(dane)
        if self.tekst_przycisku is not None:
            self.tekst_przycisku.append(dane)

    def handle_endtag(self, tag):
        if self.poza_trescia:
            for indeks in range(len(self.poza_trescia) - 1, -1, -1):
                if self.poza_trescia[indeks] == tag:
                    del self.poza_trescia[indeks:]
                    break
            return
        if self.tylko_glowna:
            if tag not in self.glowna:
                return
            while self.glowna.pop() != tag:
                pass
        if tag == 'form' and self.typy_pol is not None:
            self.ma_pole_pliku |= 'file' in self.typy_pol
            self.ma_aplikacje_z_emailem |= (
                self.metoda_post and self.przycisk_aplikacji
                and 'email' in self.typy_pol and 'password' not in self.typy_pol
            )
            self.typy_pol = None
            self.tekst_przycisku = None
        elif tag == 'button' and self.tekst_przycisku is not None:
            self._sprawdz_przycisk(''.join(self.tekst_przycisku))
            self.tekst_przycisku = None
        elif tag == 'a' and self.link:
            self.linki.append(self.link)
            self.link = None


def _tresc(html, *, tylko_glowna=False):
    strona = _Tresc(tylko_glowna=tylko_glowna)
    strona.feed(html)
    return strona


def formularz_aplikacji(html, url):
    """Rozpoznaje formularz na bieżącej stronie."""
    if _bezposredni_formularz_ats(url):
        return True
    strona = _tresc(html)
    return strona.ma_pole_pliku or strona.ma_aplikacje_z_emailem


def formularze_z_karty(html, url):
    """Zwraca cele przycisków i odsyłacze do znanych ścieżek formularzy z karty ATS."""
    return [
        adres for adres, jawny, _ in _adresy(_tresc(html), url)
        if jawny or _bezposredni_formularz_ats(adres)
    ]


def _bezposredni_formularz_ats(url):
    if not adres_ats(url):
        return False
    sciezka = unquote(urlsplit(url).path).lower().strip('/')
    return (
        w_domenie(host(url), 'erecruiter.pl')
        or sciezka.startswith('public/form/a/')
        or sciezka.split('/')[-1] in ('apply', 'applynow', 'application', 'job_app')
    )


def odsylacze(html, url, *, tylko_glowna=False):
    """Zwraca linki do ofert i formularzy ATS."""
    return dict.fromkeys(
        adres for adres, _, _ in _adresy(_tresc(html, tylko_glowna=tylko_glowna), url) if adres_ats(adres)
    )


def _zewnetrzny_pracuj(adres):
    return not w_domenie(host(adres), 'pracuj.pl')


def _link_pomocniczy(adres):
    domena = host(adres)
    sciezka = unquote(urlsplit(adres).path)
    return (
        any(w_domenie(domena, d) for d in (*_DOMENY_SPOLECZNOSCIOWE, *_DOMENY_MAP))
        or bool(_DOMENA_GOOGLE.search(domena) and (
            domena.startswith('maps.') or sciezka == '/maps' or sciezka.startswith('/maps/')
        ))
        or bool(_GRAFIKA.search(sciezka))
    )


def odnosniki_aplikacji(html, url, *, tylko_glowna=False, pracuj=False):
    """Zwraca unikalne adresy kandydatów w kolejności wystąpienia."""
    adresy = {}
    for adres, jawny, _ in _adresy(_tresc(html, tylko_glowna=tylko_glowna), url):
        if pracuj and _zewnetrzny_pracuj(adres):
            if _link_pomocniczy(adres):
                continue
        elif not (jawny or _bezposredni_formularz_ats(adres)):
            continue
        adresy[adres] = None
    return adresy


def odnosniki_do_listy(html, url, *, agregator=False, ma_formularz=False, pracuj=False):
    """Na stronie formularza również przycisk aplikacji może wskazywać kartę z listy ofert."""
    return (
        (adres, *opisy) for adres, jawny, opisy in _adresy(_tresc(html, tylko_glowna=agregator), url)
        if opisy and not (pracuj and _zewnetrzny_pracuj(adres)) and (ma_formularz or (
            not jawny and not _bezposredni_formularz_ats(adres) and not (agregator and adres_ats(adres))
        ))
    )


def _adresy(strona, url):
    for href, przycisk, opisy in strona.linki:
        try:
            adres = urldefrag(urljoin(url, href)).url
        except ValueError:
            continue
        if not host(adres) or adres == urldefrag(url).url:
            continue
        opisy = (*opisy[:2], ''.join(opisy[2:])) if opisy else ()
        jawny = przycisk or any(_PRZYCISK_APLIKACJI.match(opis.strip()) for opis in opisy)
        yield adres, jawny, opisy
