#!/usr/bin/env python3
"""Dociąga pełne opisy ofert z pięciu źródeł do Baserow.

Moduł jest wywoływany jako krok 0 przez ``odsiew-nocny.py`` na VPS. Może też
działać z CLI na Macu podczas testów i uzupełniania starszych ofert.

Przykłady:
    python3 bin/dociagnij-opisy.py --dry-run --limit 10
    python3 bin/dociagnij-opisy.py --zrodlo nofluff --tempo 0.8

Szczegóły integracji źródeł: docs/integracja-zrodel-runbook.md
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from odsiew.filtry_zrodla import prog_opisu
from odsiew.wycofane_progi import pomin_limity_tekstu
from automat import polityka_oceny, sekret  # noqa: E402  (odczyt tokenów: plik:/env:/keychain:)
from opis_jsonld import ekstr_jsonld  # noqa: E402  (EU Remote Jobs, D-2026-10-08)
# Strona oferty idzie przez pośrednika portalu, do którego należy jej adres (`[portale.<nazwa>] posrednik` w czujka.toml).
from czujka.posrednik import dla_flaresolverra, otworz_dla_adresu, posrednik_dla_adresu  # noqa: E402


UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36')
PREFIKSY = ('nofluff_', 'justjoin_', 'rocketjobs_', 'n8njobs_', 'eurj_')
# pracuj.pl nie ma `Job ID` w Baserow — rozpoznajemy je po adresie oferty (D-2026-07-28-03)
PRACUJ = 'pracuj_'
ZRODLA = PREFIKSY + (PRACUJ,)

# pracuj.pl blokuje ruch serwerowy (Cloudflare 403 dla adresów serwerów), więc treść można
# pobierać przez Crawl4AI (headless Chromium). Adres i klucz są opcjonalne: zmienne CRAWL4AI_URL
# i CRAWL4AI_KLUCZ (plik:/env:/keychain:) albo `[opisy]` w konfiguracji (ustawia je automat).
# Bez adresu strona idzie zwykłym pobraniem HTTP.
CRAWL4AI_URL = os.environ.get('CRAWL4AI_URL', '')
CRAWL4AI_KLUCZ = os.environ.get('CRAWL4AI_KLUCZ', '')
# Baserow (tylko CLI i zapis do bazy): adres i wskazanie tokenu ze zmiennych CV_MATCH_BASEROW_URL
# i CV_MATCH_BASEROW_TOKEN albo z `[baserow]` automat.toml (`--config`).
BASEROW_URL = os.environ.get('CV_MATCH_BASEROW_URL', '').rstrip('/')
BASEROW_TOKEN = os.environ.get('CV_MATCH_BASEROW_TOKEN', '')

_TOKEN_BASEROW = None
_TOKEN_CRAWL4AI = None


def token_baserow():
    global _TOKEN_BASEROW
    if _TOKEN_BASEROW is not None:
        return _TOKEN_BASEROW
    try:
        token = sekret.odczytaj(BASEROW_TOKEN)
    except sekret.BladSekretu as e:
        raise RuntimeError(f'token Baserow: {e}') from None
    _TOKEN_BASEROW = token
    return token


def token_crawl4ai():
    """Token Crawl4AI ze wskazania CRAWL4AI_KLUCZ; puste wskazanie to brak tokenu (pusty tekst)."""
    global _TOKEN_CRAWL4AI
    if _TOKEN_CRAWL4AI is not None:
        return _TOKEN_CRAWL4AI
    if not CRAWL4AI_KLUCZ:
        return ''
    try:
        _TOKEN_CRAWL4AI = sekret.odczytaj(CRAWL4AI_KLUCZ)
    except sekret.BladSekretu as e:
        raise RuntimeError(f'token Crawl4AI: {e}') from None
    return _TOKEN_CRAWL4AI


# Strony za Cloudflare: Crawl4AI dostaje wyzwanie JS i zwraca HTTP 500 „Blocked by
# anti-bot protection" — także w trybie `undetected` (pomiar 20.08.2026: 20 udanych
# pobrań, potem 38 błędów z rzędu, a po odcięciu 0 z 42). Wyzwanie przechodzi
# FlareSolverr: 10 z 10 ofert, średnio 4 s, komunikat „Challenge not detected".
# Dlatego te domeny idą przez FlareSolverr, cała reszta zostaje na Crawl4AI.
DOMENY_FLARESOLVERR = ('pracuj.pl',)
FLARESOLVERR_URL = os.environ.get('FLARESOLVERR_URL', 'http://localhost:8191/v1')
TEMPO_FLARESOLVERR = 2.0      # sekundy między ofertami zza Cloudflare


def czy_flaresolverr(url):
    return any(d in (url or '') for d in DOMENY_FLARESOLVERR)


def fetch_flaresolverr(url, timeout=150):
    """Zwraca HTML strony zza Cloudflare pobrany przez FlareSolverr albo None."""
    try:
        dane = json.dumps({'cmd': 'request.get', 'url': url, 'maxTimeout': 90000,
                           **dla_flaresolverra(posrednik_dla_adresu(url))}).encode('utf-8')
        req = urllib.request.Request(
            FLARESOLVERR_URL, data=dane,
            headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=timeout) as odp:
            wynik = json.load(odp)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError,
            OSError, json.JSONDecodeError):
        return None
    if wynik.get('status') != 'ok':
        return None
    rozw = wynik.get('solution') or {}
    if rozw.get('status') != 200:
        return None
    return rozw.get('response') or ''


def fetch_crawl4ai(url, timeout=150):
    """Zwraca surowy HTML strony pobrany przez Crawl4AI albo None.

    Domeny z DOMENY_FLARESOLVERR obsługuje FlareSolverr — Crawl4AI ich nie przechodzi.
    """
    if czy_flaresolverr(url):
        return fetch_flaresolverr(url, timeout=timeout)
    if not CRAWL4AI_URL or posrednik_dla_adresu(url):
        # bez Crawl4AI albo gdy portal ma pośrednika (Crawl4AI poszedłby z adresu serwera): pobranie HTTP przez pośrednika
        return fetch_txt(url, timeout=min(timeout, 30))
    try:
        ladunek = {'urls': [url], 'priority': 10}
        dane = json.dumps(ladunek).encode('utf-8')
        req = urllib.request.Request(
            CRAWL4AI_URL, data=dane,
            headers={**({'Authorization': 'Bearer ' + token_crawl4ai()} if token_crawl4ai() else {}),
                     'Content-Type': 'application/json'},
            method='POST')
        with urllib.request.urlopen(req, timeout=timeout) as odp:
            wynik = json.load(odp)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError,
            OSError, json.JSONDecodeError, subprocess.CalledProcessError,
            RuntimeError):
        return None

    wyniki = wynik.get('results') or []
    if not wyniki or not wyniki[0].get('success'):
        return None
    return wyniki[0].get('html') or ''


def adres_baserow(sciezka):
    """Adres API Baserow; bez ustawionego adresu wyjątek z nazwą zmiennej."""
    if not BASEROW_URL:
        raise RuntimeError('brak adresu Baserow: ustaw CV_MATCH_BASEROW_URL albo --config z sekcją [baserow]')
    return f'{BASEROW_URL}/api/database/rows/table/{sciezka}'


def brow(metoda, url, body=None):
    dane = json.dumps(body).encode('utf-8') if body is not None else None
    req = urllib.request.Request(
        url, data=dane,
        headers={'Authorization': 'Token ' + token_baserow(),
                 'User-Agent': UA, 'Accept': 'application/json',
                 'Content-Type': 'application/json'},
        method=metoda)
    with urllib.request.urlopen(req, timeout=60) as odp:
        return json.load(odp)


def pobierz_pule(table):
    rows = []
    url = (adres_baserow(f'{table}/') +
           f'?user_field_names=true&size=200&filter__Status+aplikacji__empty')
    while url:
        dane = brow('GET', url)
        rows += dane['results']
        url = dane['next']
    return rows


def zapisz(table, items):
    for i in range(0, len(items), 50):
        brow(
            'PATCH',
            adres_baserow(f'{table}/batch/') + '?user_field_names=true',
            {'items': items[i:i + 50]})


def fetch_txt(url, timeout=30):
    naglowki = {
        'User-Agent': UA,
        'Accept': 'application/json,text/html,application/xhtml+xml,'
                  'application/xml;q=0.9,*/*;q=0.8',
    }
    for proba in range(2):
        try:
            req = urllib.request.Request(url, headers=naglowki, method='GET')
            with otworz_dla_adresu(url)(req, timeout=timeout) as odp:
                return odp.read().decode('utf-8', 'replace')
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
            if proba == 0:
                time.sleep(3)
    return None


def fetch_json(url):
    tekst = fetch_txt(url)
    if tekst is None:
        return None
    try:
        return json.loads(tekst)
    except (json.JSONDecodeError, TypeError):
        return None


def czysc_html(t):
    t = str(t or '')
    t = re.sub(r'<script\b[^>]*>.*?</script\s*>', ' ', t,
               flags=re.I | re.S)
    t = re.sub(r'<style\b[^>]*>.*?</style\s*>', ' ', t,
               flags=re.I | re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', html.unescape(t)).strip()


def _url_obrazka(t):
    t = t.strip().lower()
    if not re.match(r'https?://', t):
        return False
    return bool(
        re.search(r'\.(?:png|jpe?g|gif|webp|svg|avif)(?:[?#]|$)', t)
        or re.search(r'/(?:images?|img)/', t)
        or 'logo' in t
    )


def _dodaj_stringi(wartosc, wynik, minimum=1):
    if isinstance(wartosc, str):
        if _url_obrazka(wartosc):
            return
        tekst = czysc_html(wartosc)
        if len(tekst) >= minimum and tekst not in wynik:
            wynik.append(tekst)
    elif isinstance(wartosc, list):
        for element in wartosc:
            _dodaj_stringi(element, wynik, minimum)
    elif isinstance(wartosc, dict):
        for element in wartosc.values():
            _dodaj_stringi(element, wynik, minimum)


def ekstr_nofluff(j, *, min_opis):
    if not isinstance(j, dict):
        return ''

    fragmenty = []
    _dodaj_stringi(j.get('title'), fragmenty)

    wymagania = j.get('requirements') or {}
    if isinstance(wymagania, dict):
        _dodaj_stringi(wymagania.get('description'), fragmenty)
        _dodaj_stringi(wymagania.get('musts'), fragmenty)
        _dodaj_stringi(wymagania.get('nices'), fragmenty)
        _dodaj_stringi(wymagania.get('languages'), fragmenty)

    specs = j.get('specs') or {}
    if isinstance(specs, dict):
        _dodaj_stringi(specs.get('dailyTasks'), fragmenty)

    korzysci = j.get('benefits') or {}
    if isinstance(korzysci, dict):
        for pole in ('benefits', 'equipment', 'officePerks'):
            _dodaj_stringi(korzysci.get(pole), fragmenty)

    basics = j.get('basics') or {}
    if isinstance(basics, dict):
        _dodaj_stringi(basics.get('category'), fragmenty)
        _dodaj_stringi(basics.get('seniority'), fragmenty)

    _dodaj_stringi(j.get('essentials'), fragmenty)
    _dodaj_stringi(j.get('details'), fragmenty)
    opis = ' '.join(fragmenty)

    if len(opis) < min_opis:
        wszystkie = []
        _dodaj_stringi(j, wszystkie, minimum=4)
        opis = ' '.join(wszystkie)
    return opis


def ekstr_n8n(j):
    if not isinstance(j, dict):
        return ''
    post_stream = j.get('post_stream') or {}
    posty = post_stream.get('posts') or []
    if not posty or not isinstance(posty[0], dict):
        return ''
    return czysc_html(posty[0].get('cooked'))


# nazwy sekcji ogłoszenia pracuj.pl (pole `sectionType` w __NEXT_DATA__)
SEKCJE_PRACUJ = {
    'about-project': 'O projekcie',
    'responsibilities': 'Twój zakres obowiązków',
    'requirements-expected': 'Nasze wymagania',
    'requirements-optional': 'Mile widziane',
    'technologies-expected': 'Technologie wymagane',
    'technologies-optional': 'Technologie mile widziane',
    'work-organization': 'Organizacja pracy',
    'development-practices': 'Praktyki rozwoju',
    'offered': 'To oferujemy',
    'benefits': 'Benefity',
    'recruitment-stages': 'Etapy rekrutacji',
    'about-us-description': 'O firmie',
}


def ekstr_pracuj(html_strony, *, wymagaj_sekcji=False):
    """Wyciąga treść ogłoszenia pracuj.pl z JSON-a `__NEXT_DATA__` w HTML.

    Aktor Apify zapisuje do Baserow wyłącznie ucięte `attributes.description`
    (mediana 246 zn.). Tu składamy pełne sekcje: zakres obowiązków, wymagania,
    technologie, tryb pracy i wynagrodzenie.

    Gdy wymagaj_sekcji=True, brak lub uszkodzenie danych zgłasza wyjątek.
    Pusta lista textSections jest poprawna i może dać pusty tekst.
    """
    dopasowanie = re.search(
        r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script\s*>',
        html_strony or '', re.S)
    if not dopasowanie:
        if wymagaj_sekcji:
            raise ValueError('na stronie nie ma danych __NEXT_DATA__')
        return ''
    try:
        dane = json.loads(dopasowanie.group(1))
    except (json.JSONDecodeError, TypeError):
        if wymagaj_sekcji:
            raise
        return ''

    zapytania = (dane.get('props', {}).get('pageProps', {})
                 .get('dehydratedState', {}).get('queries') or [])
    oferta = {}
    for zapytanie in zapytania:
        kandydat = (zapytanie.get('state') or {}).get('data') or {}
        if not isinstance(kandydat, dict):
            continue
        sekcje = kandydat.get('textSections')
        znaleziono_sekcje = isinstance(sekcje, list) if wymagaj_sekcji else bool(sekcje)
        if znaleziono_sekcje:
            if sekcje:
                oferta = kandydat
                break
            if not oferta:
                oferta = kandydat
    if not oferta:
        if wymagaj_sekcji:
            raise ValueError('dane strony nie mają poprawnej listy sekcji ogłoszenia (textSections)')
        return ''

    fragmenty = []
    atrybuty = oferta.get('attributes') or {}
    if atrybuty.get('jobTitle'):
        fragmenty.append(czysc_html(atrybuty['jobTitle']))
    if atrybuty.get('displayEmployerName'):
        fragmenty.append('Pracodawca: ' + czysc_html(atrybuty['displayEmployerName']))

    miejsca = [czysc_html(m.get('displayAddress') or '')
               for m in (atrybuty.get('workplaces') or [])]
    miejsca = [m for m in miejsca if m]
    if miejsca:
        fragmenty.append('Miejsce pracy: ' + ', '.join(miejsca))

    zatrudnienie = atrybuty.get('employment') or {}
    tryby = [czysc_html(t.get('name') or '')
             for t in (zatrudnienie.get('workModes') or [])]
    if tryby:
        fragmenty.append('Tryb pracy: ' + ', '.join([t for t in tryby if t]))
    if zatrudnienie.get('entirelyRemoteWork') is not None:
        fragmenty.append('Praca w pełni zdalna: '
                         + ('tak' if zatrudnienie['entirelyRemoteWork'] else 'nie'))
    poziomy = [czysc_html(p.get('name') or '')
               for p in (zatrudnienie.get('positionLevels') or [])]
    if poziomy:
        fragmenty.append('Poziom stanowiska: ' + ', '.join([p for p in poziomy if p]))

    umowy = []
    for umowa in (zatrudnienie.get('typesOfContracts') or []):
        nazwa = czysc_html(umowa.get('name') or '')
        stawka = umowa.get('salary') or {}
        widelki = ''
        if isinstance(stawka, dict):
            od = stawka.get('from') or stawka.get('amountFrom')
            do = stawka.get('to') or stawka.get('amountTo')
            waluta = ''
            if isinstance(stawka.get('currency'), dict):
                waluta = czysc_html(stawka['currency'].get('code') or '')
            if od and do:
                widelki = f' ({od}-{do} {waluta})'.replace(' )', ')')
            elif od:
                widelki = f' (od {od} {waluta})'.replace(' )', ')')
            elif do:
                widelki = f' (do {do} {waluta})'.replace(' )', ')')
        if nazwa:
            umowy.append(nazwa + widelki)
    if umowy:
        fragmenty.append('Rodzaj umowy: ' + ', '.join(umowy))

    for sekcja in (oferta.get('textSections') or []):
        typ = str(sekcja.get('sectionType') or '')
        elementy = []
        _dodaj_stringi(sekcja.get('textElements'), elementy, minimum=2)
        if not elementy:
            continue
        naglowek = SEKCJE_PRACUJ.get(typ, typ.replace('-', ' ').strip().capitalize())
        fragmenty.append(naglowek + ': ' + ' · '.join(elementy))

    return re.sub(r'\s+', ' ', ' \n'.join(fragmenty)).strip()


def _prefiks(job_id):
    for prefiks in PREFIKSY:
        if job_id.startswith(prefiks):
            return prefiks
    return ''


def zrodlo_wiersza(row):
    """Prefiks źródła: z `Job ID` (agregatory) albo z adresu (pracuj.pl)."""
    prefiks = _prefiks(str(row.get('Job ID') or ''))
    if prefiks:
        return prefiks
    if 'pracuj.pl' in str(row.get('Job URL') or '').lower():
        return PRACUJ
    return ''


def opis_dla(row, *, min_opis=None, zachowaj_html=None):
    if min_opis is None:
        min_opis = prog_opisu(row, "min_pobrany_opis", dane=polityka_oceny.wczytaj_dane_konta())
    job_id = str(row.get('Job ID') or '')
    prefiks = zrodlo_wiersza(row)

    if prefiks == PRACUJ:
        job_url = str(row.get('Job URL') or '').strip()
        if not job_url:
            return None, 'brak Job URL'
        html_strony = fetch_crawl4ai(job_url)
        if html_strony is None:
            return None, 'BŁĄD Crawl4AI'
        opis = ekstr_pracuj(html_strony)
    elif prefiks == 'nofluff_':
        slug = job_id[len(prefiks):]
        dane = fetch_json('https://nofluffjobs.com/api/posting/' + slug)
        if dane is None:
            return None, 'BŁĄD http'
        opis = ekstr_nofluff(dane, min_opis=min_opis)
    elif prefiks in ('justjoin_', 'rocketjobs_'):
        job_url = str(row.get('Job URL') or '').strip()
        if not job_url:
            return None, 'brak Job URL'
        tekst = fetch_txt(job_url)
        if tekst is None:
            return None, 'BŁĄD http'
        # tylko opis z bloku JobPosting, nie cały tekst strony z menu i stopką (cv-match-156)
        if zachowaj_html is not None:
            zachowaj_html(tekst)
        opis = ekstr_jsonld(tekst, sam_opis=True)
    elif prefiks == 'eurj_':
        # EU Remote Jobs: lista bez opisu, strona oferty ma JSON-LD JobPosting (D-2026-10-08)
        job_url = str(row.get('Job URL') or '').strip()
        if not job_url:
            return None, 'brak Job URL'
        # z VPS strona oferty dostaje wyzwanie JS Cloudflare (lista AJAX nie), więc zapas przez FlareSolverr
        tekst = fetch_txt(job_url)
        if tekst is None or 'JobPosting' not in tekst:
            tekst = fetch_flaresolverr(job_url)
        if tekst is None:
            return None, 'BŁĄD http'
        if zachowaj_html is not None:
            zachowaj_html(tekst)
        opis = ekstr_jsonld(tekst)
    elif prefiks == 'n8njobs_':
        topic_id = job_id[len(prefiks):]
        dane = fetch_json('https://community.n8n.io/t/' + topic_id + '.json')
        if dane is None:
            return None, 'BŁĄD http'
        opis = ekstr_n8n(dane)
    else:
        return None, 'BŁĄD http'

    if len(opis) < min_opis:
        return None, 'ekstrakcja za krótka|' + str(len(opis))
    return opis, 'opis'


def _normalizuj_zrodlo(zrodlo):
    if zrodlo is None:
        return None
    prefiks = str(zrodlo).strip().lower().rstrip('_') + '_'
    if prefiks not in ZRODLA:
        raise ValueError('nieznane źródło: ' + str(zrodlo))
    return prefiks


def dociagnij_opisy(dry_run=False, tab=625, limit=0, zrodlo=None,
                    tempo=0.4, log=print, *, min_opis=None, kon=None):
    dane = polityka_oceny.wczytaj_dane_konta(kon)
    pomin_limity_tekstu(dane)
    tylko_prefiks = _normalizuj_zrodlo(zrodlo)
    wiersze = pobierz_pule(tab)
    cele = []
    for row in wiersze:
        prefiks = zrodlo_wiersza(row)
        if not prefiks or (tylko_prefiks and prefiks != tylko_prefiks):
            continue
        prog = prog_opisu(row, "dociagnij_opis_ponizej", dane=dane)
        if len(czysc_html(row.get('Job Description') or '')) <= prog:
            cele.append(row)
    if limit > 0:
        cele = cele[:limit]

    wynik = {'cele': len(cele), 'ok': 0, 'blad': 0, 'krotkie': 0,
             'wyczyszczono_triaz': 0}
    patches = []


    for numer, row in enumerate(cele):
        prefiks = zrodlo_wiersza(row)
        tytul = str(row.get('Job Title') or '')[:40]
        minimum = min_opis if min_opis is not None else prog_opisu(row, "min_pobrany_opis", dane=dane)
        opis, info = opis_dla(row, min_opis=minimum)

        if opis is None:
            if info.startswith('ekstrakcja za krótka'):
                wynik['krotkie'] += 1
                czesci = info.rsplit('|', 1)
                n = int(czesci[1]) if len(czesci) == 2 else 0
                akcja = 'ekstrakcja za krótka'
            else:
                wynik['blad'] += 1
                n = 0
                akcja = info
        else:
            patch = {'id': row['id'], 'Job Description': opis}
            triaz = str(row.get('Triaż') or '').strip()
            powod = str(row.get('Powód odsiewu') or '').casefold()
            status = str(row.get('Status aplikacji') or '').strip()
            czy_powod_opisu = any(slowo in powod
                                  for slowo in ('brak', 'krótki', 'opis'))
            # Worek ma od 31.07 warianty _TRYB/_WYMOG (D-2026-07-30-25) — porównanie po prefiksie,
            # ale worek WYMOGU wyłączony: jego blokadą jest brak narzędzia u kandydata, nie brak
            # treści, a szerokie słowo „brak" w powodzie („brak doświadczenia w Klaviyo") kasowałoby
            # werdykt i wpychało wiersz w kółko do triażu (recenzja Codexa 31.07).
            if (triaz.startswith('DO_POTWIERDZENIA') and 'WYMOG' not in triaz
                    and czy_powod_opisu and not status):
                patch['Triaż'] = ''
                patch['Powód odsiewu'] = ''
                wynik['wyczyszczono_triaz'] += 1
                akcja = 'opis+triaż'
            else:
                akcja = 'opis (triaż bez zmian)'
            patches.append(patch)
            wynik['ok'] += 1
            n = len(opis)

        log(f'[dociąganie] {row["id"]} {prefiks:<11} {tytul:<40} '
            f'-> {n} zn. ({akcja})')
        if numer < len(cele) - 1:
            # Strony zza Cloudflare idą przez FlareSolverr i same w sobie trwają ~4 s,
            # więc wystarczy im spokojniejszy odstęp niż reszcie.
            if czy_flaresolverr(row.get('Job URL')):
                time.sleep(TEMPO_FLARESOLVERR)
            elif tempo > 0:
                time.sleep(tempo)

    if not dry_run and patches:
        zapisz(tab, patches)

    podsumowanie = (
        f'[dociąganie] podsumowanie: cele={wynik["cele"]}, ok={wynik["ok"]}, '
        f'błąd={wynik["blad"]}, krótkie={wynik["krotkie"]}, '
        f'wyczyszczono triaż={wynik["wyczyszczono_triaz"]}'
    )
    if dry_run:
        podsumowanie += ' (PRÓBA — bez zapisu)'
    log(podsumowanie)
    return wynik


def ustaw_z_konfiguracji(plik):
    """Adres i token Baserow oraz Crawl4AI z automat.toml (`[baserow] url`, `token` albo `token_plik`; `[opisy]`)."""
    global BASEROW_URL, BASEROW_TOKEN, CRAWL4AI_URL, CRAWL4AI_KLUCZ
    import tomllib
    from pathlib import Path

    from automat.konfiguracja import Konfiguracja

    sciezka = Path(plik).expanduser()
    with sciezka.open('rb') as f:
        kon = tomllib.load(f)
    b, o = kon.get('baserow') or {}, kon.get('opisy') or {}
    BASEROW_URL = str(b.get('url') or BASEROW_URL).rstrip('/')
    BASEROW_TOKEN = b.get('token') or (f"plik:{b['token_plik']}" if b.get('token_plik') else '') or (
        f"keychain:{b['token_keychain']}" if b.get('token_keychain') else '') or BASEROW_TOKEN
    CRAWL4AI_URL = o.get('crawl4ai_url') or CRAWL4AI_URL
    CRAWL4AI_KLUCZ = o.get('crawl4ai_klucz') or CRAWL4AI_KLUCZ
    return Konfiguracja(kon, katalog=sciezka.parent, plik=sciezka)


def main():
    parser = argparse.ArgumentParser(
        description='Dociąga brakujące opisy ofert do Baserow.')
    parser.add_argument('--dry-run', action='store_true',
                        help='pobierz opisy, ale nie zapisuj zmian')
    parser.add_argument('--tab', type=int, default=625,
                        help='numer tabeli Baserow (domyślnie: 625)')
    parser.add_argument('--limit', type=int, default=0,
                        help='maksymalna liczba ofert; 0 oznacza brak limitu')
    parser.add_argument('--zrodlo',
                        choices=('nofluff', 'justjoin', 'rocketjobs', 'n8njobs',
                                 'eurj', 'pracuj'),
                        help='ogranicz pobieranie do jednego źródła')
    parser.add_argument('--tempo', type=float, default=0.4,
                        help='przerwa między pobraniami w sekundach (domyślnie: 0.4)')
    parser.add_argument('--config',
                        help='automat.toml: adres i token Baserow z sekcji [baserow], Crawl4AI z [opisy]')
    parser.add_argument('--min-opis', type=int,
                        help='minimalna długość pobranego opisu (domyślnie z ustawień konta)')
    args = parser.parse_args()
    if args.min_opis is not None and args.min_opis < 1:
        parser.error('--min-opis musi wynosić co najmniej 1')

    try:
        kon = ustaw_z_konfiguracji(args.config) if args.config else None
        dociagnij_opisy(dry_run=args.dry_run, tab=args.tab, limit=args.limit,
                        zrodlo=args.zrodlo, tempo=args.tempo, min_opis=args.min_opis, kon=kon)
    except Exception as blad:
        print('[dociąganie] awaria Baserow: ' + str(blad), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
