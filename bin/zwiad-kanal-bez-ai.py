#!/usr/bin/env python3
"""Zwiad kanału aplikacji BEZ modelu — wykazy ofert i mapy stron zamiast zgadywania.

Pomysł właściciela (01.08.2026): systemy rekrutacyjne wystawiają publiczne wykazy ofert,
a firmy — mapy stron. Zamiast płacić modelowi za krążenie po stronach, pobieramy wykaz
i dopasowujemy tytuł roli zwykłym kodem. Model wchodzi dopiero tam, gdzie wykazu nie ma.

Wejście: nazwa firmy + tytuł roli (+ opcjonalnie adres ogłoszenia i domena).
Wyjście: JSON zgodny ze zwiadem modelowym — `ats`, `kanal_url`, `zyje`, `dowody`.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automat import dopasowanie_kanalu as dop  # noqa: E402
from automat import linki_kanalu, pracuj_aplikacja, tablice_ats, zwiad_api  # noqa: E402
from automat import slad, slad_zwiadu  # noqa: E402
from automat.tablice_adresy import spor as spor_do_pytania  # noqa: E402

UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
                    '(KHTML, like Gecko) Chrome/120 Safari/537.36'}
LIMIT = 25  # sekund na jedno pobranie

# słowa wycinane z nazwy firmy przy budowie identyfikatora
SZUM = re.compile(r'\b(sp\.?\s*z\s*o\.?\s*o\.?|sp\.?\s*k\.?|s\.?a\.?|spółka|spolka|z\s*ograniczoną'
                  r'|ograniczona|odpowiedzialnością|odpowiedzialnoscia|ltd|llc|inc|gmbh|group'
                  r'|poland|polska)\b', re.I)


@slad.wezel('Kanał: pobranie adresu')
def pobierz(url, timeout=LIMIT):
    """Zwraca (kod, tekst, adres_koncowy). Nigdy nie rzuca — błąd to kod 0."""
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            surowe = r.read()
            if surowe[:2] == b'\x1f\x8b':
                surowe = gzip.decompress(surowe)
            return r.status, surowe.decode('utf-8', 'replace'), r.url
    except urllib.error.HTTPError as e:
        return e.code, '', url
    except Exception:
        return 0, '', url


@slad.wezel('Kanał: kod HTTP adresu')
def kod(url, timeout=LIMIT):
    try:
        req = urllib.request.Request(url, headers=UA, method='HEAD')
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.url
    except urllib.error.HTTPError as e:
        return e.code, url
    except Exception:
        return 0, url


def identyfikatory(firma: str) -> list:
    """Kandydaci na identyfikator firmy w systemie rekrutacyjnym: acme, acme-corp…"""
    czysta = SZUM.sub(' ', firma or '').strip()
    slowa = dop.slowa(czysta)
    if not slowa:
        return []
    return list(dict.fromkeys((''.join(slowa), '-'.join(slowa))))


# ---------- wykazy ofert per system rekrutacyjny ----------

def wykaz_workable(ident):
    t = slad_zwiadu.pobierz_wykaz(pobierz, f'https://apply.workable.com/api/v1/widget/accounts/{ident}?details=true', lambda t: t.strip().startswith('{'))
    if t is None:
        return None
    d = json.loads(t)
    return [{'tytul': j.get('title', ''),
             'url': j.get('url') or f'https://apply.workable.com/{ident}/j/{j.get("shortcode", "")}/',
             'lokalizacja': (j.get('location') or {}).get('location_str', ''),
             'zdalna': (j.get('location') or {}).get('workplace_type', '')}
            for j in d.get('jobs', [])]


def wykaz_greenhouse(ident):
    t = slad_zwiadu.pobierz_wykaz(pobierz, f'https://boards-api.greenhouse.io/v1/boards/{ident}/jobs', lambda t: t.strip().startswith('{'))
    if t is None:
        return None
    d = json.loads(t)
    return [{'tytul': j.get('title', ''), 'url': j.get('absolute_url', ''),
             'lokalizacja': (j.get('location') or {}).get('name', ''), 'zdalna': ''}
            for j in d.get('jobs', [])]


def wykaz_lever(ident):
    t = slad_zwiadu.pobierz_wykaz(pobierz, f'https://api.lever.co/v0/postings/{ident}?mode=json', lambda t: t.strip().startswith('['))
    if t is None:
        return None
    d = json.loads(t)
    return [{'tytul': j.get('text', ''), 'url': j.get('hostedUrl', ''),
             'lokalizacja': (j.get('categories') or {}).get('location', ''),
             'zdalna': (j.get('workplaceType') or '')} for j in d]


def wykaz_ashby(ident):
    t = slad_zwiadu.pobierz_wykaz(pobierz, f'https://api.ashbyhq.com/posting-api/job-board/{ident}', lambda t: t.strip().startswith('{'))
    if t is None:
        return None
    d = json.loads(t)
    return [{'tytul': j.get('title', ''), 'url': j.get('jobUrl', ''),
             'lokalizacja': j.get('location', ''),
             'zdalna': 'remote' if j.get('isRemote') else (j.get('workplaceType') or '')}
            for j in d.get('jobs', []) if j.get('isListed', True)]


def wykaz_recruitee(ident):
    """Recruitee ma publiczne API ofert pod <firma>.recruitee.com/api/offers/."""
    t = slad_zwiadu.pobierz_wykaz(pobierz, f'https://{ident}.recruitee.com/api/offers/', lambda t: t.strip().startswith('{'))
    if t is None:
        return None
    d = json.loads(t)
    return [{'tytul': o.get('title', ''),
             'url': o.get('careers_url') or f'https://{ident}.recruitee.com/o/{o.get("slug", "")}',
             'lokalizacja': o.get('location', ''), 'zdalna': o.get('remote') and 'remote' or ''}
            for o in d.get('offers', [])]


def wykaz_peopleforce(ident):
    """PeopleForce nie ma API, ale strona /careers wypisuje oferty z tytułem w adresie."""
    t = slad_zwiadu.pobierz_wykaz(pobierz, f'https://{ident}.peopleforce.io/careers',
                                 lambda t: 'careers/v/' in t)
    if t is None:
        return None
    out, widziane = [], set()
    for sciezka in re.findall(r'href="(/careers/v/[^"]+)"', t):
        if sciezka in widziane:
            continue
        widziane.add(sciezka)
        slug = sciezka.rsplit('/', 1)[-1]
        out.append({'tytul': re.sub(r'^\d+-', '', slug).replace('-', ' '),
                    'url': f'https://{ident}.peopleforce.io{sciezka}',
                    'lokalizacja': '', 'zdalna': ''})
    return out or None


# agregatory, które SAME przyjmują zgłoszenie — wtedy kanałem jest po prostu adres ogłoszenia
AGREGATORY_Z_FORMULARZEM = ('rocketjobs.pl', 'pracuj.pl', 'justjoin.it', 'nofluffjobs.com',
                            'theprotocol.it')
_LIMIT_KANDYDATOW = 40


@slad.wezel('Kanał: linki ze strony')
def linki_ats(url):
    """Wyłuskuje z treści strony adresy do znanych systemów rekrutacyjnych."""
    if not url:
        return slad_zwiadu.wynik([], 'brak adresu', adres=url)
    k, t, url_koncowy = pobierz(url)
    if k != 200 or not t:
        powod = slad_zwiadu.powod_pobrania(k) if k != 200 else 'pusta treść strony'
        return slad_zwiadu.wynik([], powod, adres=url, adres_końcowy=url_koncowy)
    portal, portal_koncowy = _agregator(url), _agregator(url_koncowy)
    if portal and portal != portal_koncowy:
        return slad_zwiadu.wynik([], 'przekierowanie poza portal', adres=url, adres_końcowy=url_koncowy)
    linki = list(linki_kanalu.odsylacze(t, url_koncowy, tylko_glowna=bool(portal_koncowy)))
    return slad_zwiadu.wynik(linki, 'znaleziono odsyłacze ATS' if linki else 'brak odsyłaczy ATS',
                            adres=url, adres_końcowy=url_koncowy)


def nazwa_ats(url):
    return pracuj_aplikacja.nazwa_ats(url)


def _wykaz_z_tablicy(system, adres):
    """Wykaz systemu z konta w subdomenie (Breezy HR, BambooHR) przez czytniki `automat/tablice_ats.py`."""
    def fun(ident):
        return tablice_ats.czytaj(system, adres.format(ident=ident), '', pobierz=pobierz).oferty
    return fun


SYSTEMY = [('Workable', wykaz_workable), ('Greenhouse', wykaz_greenhouse),
           ('Lever', wykaz_lever), ('Ashby', wykaz_ashby),
           ('Recruitee', wykaz_recruitee), ('PeopleForce', wykaz_peopleforce),
           ('Breezy HR', _wykaz_z_tablicy('Breezy HR', 'https://{ident}.breezy.hr/')),
           ('BambooHR', _wykaz_z_tablicy('BambooHR', 'https://{ident}.bamboohr.com/careers'))]


def z_tablicy(link, tytul, sprawdz, domeny):
    """Odsyłacz do całej tablicy znanego systemu: wykaz ofert i sprawdzenie pozycji o tytule oferty."""
    rozp = tablice_ats.rozpoznaj(link)
    if not rozp or not tablice_ats.ogolna_strona(link):
        return {}
    wykaz = tablice_ats.czytaj(*rozp, tytul, pobierz=pobierz, wyslij=tablice_ats.wyslij_json)
    for pozycja in tablice_ats.kandydaci(wykaz, tytul):
        w = sprawdz(pozycja['url'], domeny)
        if w.get('kanal_url') or w.get('sprzeczny_formularz'):
            return {**w, 'ats': w.get('ats') or rozp[0]}
    return {}


# ---------- mapa strony ----------

def mapy_z_robots(host):
    k, t, _ = pobierz(f'{host}/robots.txt')
    out = re.findall(r'(?im)^\s*sitemap:\s*(\S+)', t) if k == 200 else []
    return out or [f'{host}/sitemap.xml']


@slad.wezel('Kanał: mapa strony')
def z_mapy(host, wzorzec=None, limit_map=8, limit_url=4000):
    """Adresy z mapy strony (obsługa indeksów map, .gz i przekierowań)."""
    znalezione, kolejka, odwiedzone = [], mapy_z_robots(host), set()
    proby = []
    while kolejka and len(odwiedzone) < limit_map:
        m = kolejka.pop(0)
        if m in odwiedzone:
            continue
        odwiedzone.add(m)
        k, t, koncowy = pobierz(m)
        if k != 200 or '<' not in t:
            powod = slad_zwiadu.powod_pobrania(k) if k != 200 else 'brak treści mapy XML'
            proby.append(slad_zwiadu.proba(m, koncowy, k, powod))
            continue
        przed = len(znalezione), len(kolejka)
        for loc in re.findall(r'<loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</loc>', t, re.S):
            loc = loc.strip()
            if loc.endswith('.xml') or loc.endswith('.xml.gz'):
                if wzorzec is None or re.search(r'job|career|kariera|praca|oferty', loc, re.I):
                    kolejka.append(loc)
            elif wzorzec is None or wzorzec.search(loc):
                znalezione.append(loc)
                if len(znalezione) >= limit_url:
                    proby.append(slad_zwiadu.proba(m, koncowy, k, 'osiągnięto limit pasujących adresów'))
                    return slad_zwiadu.wynik(znalezione, 'osiągnięto limit adresów', próby=proby)
        proby.append(slad_zwiadu.proba(m, koncowy, k, slad_zwiadu.powod_mapy(przed, znalezione, kolejka)))
    return slad_zwiadu.wynik(znalezione, 'znaleziono adresy w mapach' if znalezione else 'brak pasujących adresów',
                            próby=proby, pozostałe_mapy=kolejka)


@slad.wezel('Kanał: domena firmy')
def zgadnij_domene(firma, url_oferty, ile=3):
    """Domeny z pełnej nazwy firmy lub z własnego adresu ogłoszenia."""
    d = dop.host(url_oferty)
    identy = identyfikatory(firma)
    if d and d.split('.')[0] in identy:
        powod = f'domena z adresu ogłoszenia ({url_oferty})'
        return slad_zwiadu.wynik(([d], [powod]), powod, próby=[])
    znalezione, proby = [], []
    for ident in identy:
        for koncowka in ('.com', '.pl', '.io', '.ai', '.dev', '.co'):
            kandydat = f'{ident}{koncowka}'
            url = f'https://{kandydat}'
            k, adres = kod(url)
            dom = dop.host(adres)
            odpowiada = k in (200, 301, 302, 307, 308)
            pasuje = odpowiada and dop.w_domenie(dom, kandydat)
            powod = slad_zwiadu.powod_domeny(k, odpowiada, pasuje)
            proby.append(slad_zwiadu.proba(url, adres, k, powod))
            if pasuje:
                znalezione.append(kandydat)
                if len(znalezione) >= ile:
                    break
        if len(znalezione) >= ile and znalezione:
            break
    powod = (f'domeny z nazwy firmy: {", ".join(znalezione)}' if znalezione
             else 'nie ustalono domeny pracodawcy')
    return slad_zwiadu.wynik((znalezione, [powod]), powod, próby=proby)


def _firma_w_adresie(url, identy, domeny):
    host = dop.host(url)
    if any(dop.w_domenie(host, d) for d in domeny):
        return True
    konto = _konto_w_adresie(url)
    return bool(konto and konto in identy)


def _konto_w_adresie(url):
    host = dop.host(url)
    if any(dop.w_domenie(host, d) for d in ('ashbyhq.com', 'lever.co', 'workable.com', 'greenhouse.io')):
        return urllib.parse.urlsplit(url).path.strip('/').lower().split('/')[0]
    czesci = host.split('.')
    while len(czesci) > 2 and czesci[0] in ('careers', 'jobs'):
        czesci.pop(0)
    return czesci[0]


def _agregator(url):
    return next((d for d in AGREGATORY_Z_FORMULARZEM if dop.w_domenie(dop.host(url), d)), '')


def sprawdz_link(url, firma, tytul, domeny=(), *, agregator=''):
    """Odczytuje tytuł z konkretnego ogłoszenia oraz weryfikuje powiązanie z firmą."""
    return _sprawdz_strone(url, firma, tytul, domeny, agregator or _agregator(url), sprawdz_odsylacze=True)


@slad.wezel('Kanał: sprawdzenie adresu')
def _sprawdz_strone(url, firma, tytul, domeny, agregator, *,
                    sprawdz_odsylacze, formularz=False, sprawdz_karte=True):
    identy = identyfikatory(firma)
    domena = dop.host(url)
    if not domena or dop.w_domenie(domena, 'linkedin.com'):
        return {'powod': 'adres nie prowadzi do konkretnego ogłoszenia', 'adres': url}
    url_wejsciowy = url
    k, html, url = pobierz(url)
    domena = dop.host(url)
    if k != 200 or not domena or dop.w_domenie(domena, 'linkedin.com'):
        return {'powod': 'strona ogłoszenia niedostępna', 'adres': url, 'rola_zgodna': False}
    if agregator and not dop.w_domenie(domena, agregator):
        return {'powod': 'portal przekierował poza ogłoszenie', 'adres': url, 'wymaga_potwierdzenia': True, 'rola_zgodna': False}
    ma_formularz = not agregator and linki_kanalu.formularz_aplikacji(html, url)
    rola, zgodna_rola, pracodawca, linki = dop.ogloszenie_html(
        html, url, tytul, firma,
        odsylacze=linki_kanalu.odnosniki_do_listy(
            html, url, agregator=bool(agregator), ma_formularz=ma_formularz, pracuj=agregator == 'pracuj.pl',
        ),
    )
    if linki:
        niepewny = None
        if sprawdz_odsylacze:
            for link in linki:
                wynik = _sprawdz_strone(link, firma, tytul, domeny, agregator, sprawdz_odsylacze=False)
                if wynik.get('kanal_url') or wynik.get('sprzeczny_formularz') or spor_do_pytania(wynik, firma):
                    return wynik  # pierwsza sprzeczność zatrzymuje przegląd listy (zasada 3)
                if wynik.get('wymaga_potwierdzenia') and niepewny is None:
                    niepewny = wynik
        return niepewny or {'powod': 'lista ofert bez potwierdzonego ogłoszenia docelowego', 'adres': url, 'rola_zgodna': False}

    # API uzupełnia dane pracodawcy i formularza na końcowym adresie.
    api = None
    if zwiad_api.rozpoznaj(url) and any(
        dop.w_domenie(domena, d) for d in ('ashbyhq.com', 'lever.co', 'workable.com', 'greenhouse.io')
    ):
        api = zwiad_api.zwiad(url)
    konto = _konto_w_adresie(url)
    zgodny_adres = _firma_w_adresie(url, identy, domeny)
    firma_z_tablicy = False
    if not pracodawca and zgodny_adres:
        pracodawca = firma
    if not pracodawca and zwiad_api.rozpoznaj(url):
        pracodawca = konto
        firma_z_tablicy = True
    strona = {
        'tytul': rola, 'firma': pracodawca, 'adres': url, 'zwiad_api': api,
        'ma_formularz': ma_formularz, 'firma_z_tablicy': firma_z_tablicy,
        **({'adres_wejsciowy': url_wejsciowy} if url_wejsciowy != url else {}),
    }
    brak_w_api = api and api.get('na_liscie') is False
    if not rola:
        powod = 'brak tytułu pojedynczego ogłoszenia na stronie'
        if brak_w_api:
            powod += '; brak ogłoszenia w API'
        return {**strona, 'powod': powod, 'rola_zgodna': False}
    formularze_karty = (
        linki_kanalu.formularze_z_karty(html, url)
        if sprawdz_karte and linki_kanalu.domena_ats(url) and not ma_formularz else []
    )
    if formularz and not (ma_formularz or formularze_karty):
        return {**strona, 'powod': 'brak formularza aplikacji na stronie', 'rola_zgodna': False}
    if not (zgodna_rola or dop.tytul_pasuje(tytul, rola, pracodawca)):
        sprzeczny_formularz = formularz and (ma_formularz or bool(formularze_karty))
        return {**strona, 'powod': f'Na stronie: „{rola}”, w ofercie: „{tytul}”.',
                'wymaga_potwierdzenia': sprzeczny_formularz, 'sprzeczny_formularz': sprzeczny_formularz,
                'rola_zgodna': False}
    strona['rola_zgodna'] = True
    if brak_w_api:
        return {**strona, 'powod': 'tytuł roli pasuje na stronie, ale ogłoszenia nie ma w publicznym API',
                'wymaga_potwierdzenia': True}
    if not pracodawca:
        return {**strona, 'powod': 'brak pracodawcy na stronie',
                'wymaga_potwierdzenia': True}
    if not dop.ta_sama_firma(firma, pracodawca):
        return {**strona, 'powod': f'Na stronie: „{pracodawca}”, w ofercie: „{firma}”.',
                'wymaga_potwierdzenia': True}
    if formularze_karty:
        return _sprawdz_formularze(
            formularze_karty, firma, tytul, domeny, strona,
        ) or {**strona, 'powod': 'brak potwierdzonego formularza aplikacji na karcie ATS', 'rola_zgodna': False}
    if agregator == 'pracuj.pl' and (pracodawcy := _formularz_pracodawcy_pracuj(html, url, rola, strona)):
        return pracodawcy
    if agregator:
        zewnetrzny = _zewnetrzny_formularz(html, url, firma, tytul, domeny, strona)
        if zewnetrzny:
            return zewnetrzny
    odsylacze_formularzy = (
        list(dict.fromkeys([
            *linki_kanalu.odnosniki_aplikacji(html, url),
            *linki_kanalu.odsylacze(html, url),
        ]))
        if not agregator else []
    )
    wynik = {**strona, 'kanal_url': url, 'ats': pracuj_aplikacja.nazwa_systemu(agregator) or nazwa_ats(url) or None,
             'rola_dopasowana': rola, 'zyje': True, 'pewnosc_dopasowania': 1.0,
             'odsylacze_formularzy': odsylacze_formularzy}
    slad.dane({**wynik, 'powod': 'strona konkretnego ogłoszenia potwierdza tytuł roli i pracodawcę'})
    if not agregator and html:
        wynik['_html'] = html
    return wynik


def _formularz_pracodawcy_pracuj(html, url, rola, strona):
    """Ogłoszenie Pracuj.pl z formularzem pracodawcy: kanałem jest adres z danych strony (bez klikania i modelu)."""
    sposob = pracuj_aplikacja.sposob(html)
    if not (sposob and sposob['zewnetrzny']):
        return None
    wynik = {**strona, 'kanal_url': sposob['adres'], 'ats': sposob['system'], 'rola_dopasowana': rola,
             'zyje': True, 'pewnosc_dopasowania': 1.0, 'odsylacze_formularzy': [],
             'adres_ogloszenia': url, 'pracuj_formularz_pracodawcy': sposob,
             'powod_wyboru': f'Pracuj.pl prowadzi do formularza pracodawcy ({sposob["system"]}, {sposob["zrodlo"]}).'}
    slad.dane({**wynik, 'powod': wynik['powod_wyboru']})
    return wynik


def _zewnetrzny_formularz(html, url, firma, tytul, domeny, strona):
    return _sprawdz_formularze(
        linki_kanalu.odnosniki_aplikacji(html, url, tylko_glowna=True, pracuj=_agregator(url) == 'pracuj.pl'),
        firma, tytul, domeny, strona, sprawdz_karte=True,
    )


def _ucieta_lista(strona, liczba):
    return {
        **strona,
        'powod': f'Lista kandydatów została ucięta: znaleziono {liczba} adresów, limit to {_LIMIT_KANDYDATOW}.',
        'kanal_url': None,
        'wymaga_potwierdzenia': True,
        'sprzeczny_formularz': True,
    }


def _sprawdz_formularze(linki, firma, tytul, domeny, strona, *, sprawdz_karte=False):
    kandydaci = dict.fromkeys(linki)
    if len(kandydaci) > _LIMIT_KANDYDATOW:
        return _ucieta_lista(strona, len(kandydaci))
    potwierdzony = sprzeczny = None
    for link in kandydaci:
        wynik = _sprawdz_strone(link, firma, tytul, domeny, '',
                                sprawdz_odsylacze=False, formularz=True,
                                sprawdz_karte=sprawdz_karte)
        if _agregator(wynik['adres']):
            continue
        if wynik.get('kanal_url'):
            potwierdzony = potwierdzony or wynik
        if wynik.get('wymaga_potwierdzenia'):
            sprzeczny = sprzeczny or {**wynik, 'sprzeczny_formularz': True}
    return sprzeczny or potwierdzony


class _Sprzecznosc(Exception):
    """Pierwsza strona ze sprzecznością (formularz innej roli, ta rola u innej firmy): szukanie staje."""

    def __init__(self, wynik):
        super().__init__(wynik.get('powod') or 'sprzeczna strona ogłoszenia')
        self.wynik = wynik


@slad.wezel('Kanał: warstwy bez modelu')
def zwiad(firma, tytul, url_oferty='', domena=''):
    t0 = time.time()
    dowody, prob = [], 0
    identy = identyfikatory(firma)
    agregator = _agregator(url_oferty)

    def wynik(dane, zrodlo, tryb=''):
        return {**dane, 'tryb_z_wykazu': tryb, 'dowody': dowody, 'probowanie': prob,
                'czas_s': round(time.time() - t0, 1), 'zrodlo': zrodlo}

    sprawdzone = set()
    niepewny = None

    def sprawdz(url, domeny=(), **opcje):
        nonlocal prob, niepewny
        if url in sprawdzone:
            return {}
        sprawdzone.add(url)
        prob += 1
        w = sprawdz_link(url, firma, tytul, domeny, **opcje)
        if w.get('powod'):
            dowody.append(f'{url}: {w["powod"]}' + (f' ({w["tytul"]})' if w.get('tytul') else ''))
        if spor_do_pytania(w, firma):
            # Rzeczywista sprzeczność rozstrzyga właściciel: żaden dalszy adres, wykaz ani link jej nie zastępuje.
            raise _Sprzecznosc(w)
        if w.get('wymaga_potwierdzenia') and niepewny is None:
            niepewny = w
        return w

    def szukaj():
        nonlocal prob
        if agregator:
            w = sprawdz(url_oferty, agregator=agregator)
            return wynik({'kanal_url': None, 'ats': None, 'zyje': 'NIEPEWNE', **w}, 'adres ogłoszenia')

        if url_oferty and _firma_w_adresie(url_oferty, identy, ()):
            w = sprawdz(url_oferty)
            if w.get('kanal_url') or w.get('sprzeczny_formularz'):
                return wynik(w, 'adres ogłoszenia')

        # Wykaz publicznego API podaje tytuł i adres jednej oferty na tablicy firmy.
        for nazwa, fun in SYSTEMY:
            for ident in identy:
                prob += 1
                poczatek_dowodow = len(dowody)
                oferty, o, w = slad_zwiadu.sprawdz_wykaz(nazwa, fun, ident, firma, tytul, sprawdz)
                if oferty:
                    dowody.insert(poczatek_dowodow, f'wykaz {nazwa} dla „{ident}”: {len(oferty)} ofert')
                if w:
                    return wynik(w, 'wykaz ofert systemu rekrutacyjnego', o.get('zdalna') or o.get('lokalizacja') or '')

        domeny = [domena] if domena else []
        if not domeny:
            domeny, skad = zgadnij_domene(firma, url_oferty)
            dowody.extend(skad)

        for d in domeny:
            wzorzec = re.compile(r'/(job|jobs|career|careers|kariera|praca|oferty-pracy)(/|$|\?)', re.I)
            adresy = z_mapy(f'https://{d}', wzorzec=wzorzec)
            if not adresy:
                for subdomena in ('careers', 'jobs'):
                    adresy = z_mapy(f'https://{subdomena}.{d}', wzorzec=re.compile(r'/jobs/\d+-'))
                    if adresy:
                        break
            # Mapa i slug służą tylko do wyboru stron do pobrania.
            for url in adresy:
                slug = urllib.parse.urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]
                if not set(dop.slowa(tytul)).issubset(dop.slowa(slug)):
                    continue
                w = sprawdz(url, domeny)
                if w.get('kanal_url') or w.get('sprzeczny_formularz'):
                    if re.search(r'/jobs/\d+-', urllib.parse.urlsplit(url).path) and not w.get('ats'):
                        w['ats'] = 'Teamtailor'
                    return wynik(w, 'mapa strony pracodawcy')

        zrodla = []
        if dop.host(url_oferty) and not dop.w_domenie(dop.host(url_oferty), 'linkedin.com'):
            zrodla.append(url_oferty)
        for d in domeny:
            zrodla.extend(f'https://{d}{p}' for p in ('/kariera', '/careers', '/jobs', '/praca', '/o-nas/kariera', ''))
        for zr in zrodla[:8]:
            prob += 1
            linki = linki_ats(zr)
            if len(linki) > _LIMIT_KANDYDATOW:
                return wynik(_ucieta_lista({'adres': zr}, len(linki)), f'linki ze strony {zr}')
            for link in linki:
                w = z_tablicy(link, tytul, sprawdz, domeny) or sprawdz(link, domeny)
                if w.get('kanal_url') or w.get('sprzeczny_formularz'):
                    return wynik(w, f'link ze strony {zr}')

        if niepewny:
            return wynik({'kanal_url': None, **niepewny}, 'ogłoszenie wymagające potwierdzenia')
        return wynik({'ats': None, 'kanal_url': None, 'zyje': 'NIEPEWNE', 'rola_dopasowana': None,
                      'pewnosc_dopasowania': 0.0, 'powod': 'brak ogłoszenia z potwierdzoną firmą i tytułem roli'},
                     'brak potwierdzonego kanału')

    try:
        return szukaj()
    except _Sprzecznosc as s:
        return wynik({'kanal_url': None, **s.wynik}, 'sprzeczna strona ogłoszenia')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--firma', required=True)
    ap.add_argument('--tytul', required=True)
    ap.add_argument('--url', default='')
    ap.add_argument('--domena', default='')
    a = ap.parse_args()
    wyn = zwiad(a.firma, a.tytul, a.url, a.domena)
    wyn.pop('_html', None)
    print(json.dumps(wyn, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
