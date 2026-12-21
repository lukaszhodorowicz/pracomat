"""Jedyne miejsce decyzji o zgodności trybu pracy z Profilem."""

import json
import re

from automat.preferencje_trybu import TRYBY, profil
from czujka.posrednik import portal_dla_adresu
from odsiew import filtry_zrodla, tryb_tresc, tryb_zdania
from odsiew import ustawienia as ust
from odsiew.tryb_tresc import pole_oferty as _pole
from odsiew.wzorce import czysc, szukaj
from automat import slad
from odsiew import slad_zdan
from odsiew.tryb_dowod import _opis, _tresc, _zawiera

POLE = 'Ocena trybu pracy'
KLUCZ = 'ocena_trybu'
TRYB_TRIAZ = 'DO_POTWIERDZENIA_TRYB'
PASUJE = 'pasuje'
NIE_PASUJE = 'nie_pasuje'
NIEPEWNE = 'niepewne'


def odczytaj(o):
    w = o.get(KLUCZ) or o.get(POLE) or ''
    try:
        w = w if isinstance(w, dict) else json.loads(w)
    except (TypeError, ValueError):
        return {}
    return w if isinstance(w, dict) else {}


def zapisz(wynik):
    return json.dumps(wynik, ensure_ascii=False)


def _wynik(p, werdykt=NIEPEWNE, cytat='', zrodlo='', pewnosc='niska', **dane):
    return dict(profil=p, werdykt=werdykt, cytat=cytat, zrodlo=zrodlo, pewnosc=pewnosc, **dane)


def _portal(oferta):
    if zrodlo := filtry_zrodla.portal(oferta):
        return zrodlo
    try:
        return portal_dla_adresu(_pole(oferta, 'Job URL', 'url'))
    except ValueError:
        return ''


@slad_zdan.tabela
def _rozpoznaj(zdania, nadpisane, *, oczekiwane=frozenset(), potwierdzone=frozenset(), metadane=()):
    mozliwe = {}
    wykluczone = {}
    jednoznaczne = {}
    sprzecznosc = konflikt_deklaracji = False
    deklaracje = set()
    zanegowane = set()
    etykiety = list(metadane)
    zakazy_etykiet = {}
    zestawienie = [] if slad.aktywny() else None
    for zdanie in zdania:
        with slad_zdan.zdanie(zestawienie):
            if pola := tryb_tresc.etykiety(zdanie, nadpisane):
                etykiety.append(pola)
                slad_zdan.wiersz(zestawienie, zdanie, pola, {})
                continue
            if pole := szukaj('formula_pracuj_nie', zdanie, nadpisane.get('formula_pracuj_nie')):
                slad_zdan.trafienie('formula_pracuj_nie', nadpisane.get('formula_pracuj_nie'), pole)
                zakazy_etykiet['zdalna'] = pole.group()
            tryby, zakazy, sprzeczne, przeczenia, pewne, rownorzedne = tryb_zdania.dowody_zdania(zdanie, nadpisane)
            jednoznaczne.update({t: zakazy[t] for t in pewne})
            zanegowane.update(przeczenia)
            za = tryby.keys() & oczekiwane
            if za and not rownorzedne and (za & pewne or (sprzeczne and tryby.keys() - oczekiwane)):
                zakazy.update(dict.fromkeys(za, zdanie))
                tryby = {t: m for t, m in tryby.items() if t not in za}
                sprzeczne = False
            slad_zdan.wiersz(zestawienie, zdanie, tryby, zakazy)
            wykluczone.update(zakazy)
            sprzecznosc |= sprzeczne
            konflikt_deklaracji |= rownorzedne
            if tryby:
                deklaracje.add(frozenset(tryby))
                mozliwe.update({t: m.group(m.lastgroup) if m.lastgroup in TRYBY or m.lastgroup == 'tryb'
                                else m.group() for t, m in tryby.items()})
    if etykiety:
        deklaracje_etykiet = [set(pola) for pola in etykiety]
        etykiety_trybu = {t: cytat for pola in reversed(etykiety) for t, cytat in pola.items()}
        konflikt = konflikt_deklaracji or any(a.isdisjoint(b) for a in deklaracje_etykiet for b in deklaracje_etykiet)
        konflikt |= bool(etykiety_trybu.keys() & (jednoznaczne.keys() | zakazy_etykiet.keys()))
        konflikt |= any(d.isdisjoint(etykiety_trybu) for d in deklaracje)
        if konflikt:
            dowody = etykiety_trybu | {t: c for t, c in mozliwe.items() if t not in etykiety_trybu}
            return dowody, {**jednoznaczne, **zakazy_etykiet}, True, jednoznaczne
        return etykiety_trybu, {}, False, jednoznaczne
    sprzecznosc |= any(not (a <= b or b <= a) for a in deklaracje for b in deklaracje)
    sprzecznosc |= bool(zanegowane & oczekiwane and (mozliwe.keys() | potwierdzone) & oczekiwane)
    return mozliwe, wykluczone, sprzecznosc or bool(wykluczone.keys() & mozliwe.keys()), jednoznaczne


@slad.wezel('Tryb pracy: reguły zdań → wynik oferty')
def ocen(oferta, kandydat):
    """Lokalna ocena na podstawie pełnej treści i pól zapisanych przez źródło."""
    p = profil(kandydat)
    portal = _portal(oferta)
    nadpisane = ust.WZORCE_PORTALI.get(portal, {})
    pola, zdania = tryb_tresc.podziel(_opis(oferta), nadpisane)
    url = _pole(oferta, 'Job URL', 'url')
    oczekiwane = set(p['tryby'])
    metadane = tryb_tresc.tryby_metadanych(oferta, nadpisane, portal)
    mozliwe, wykluczone, sprzecznosc, jednoznaczne = _rozpoznaj(zdania, nadpisane, oczekiwane=oczekiwane,
                                                               metadane=[*metadane, *pola])
    if sprzecznosc:
        return _wynik(p, cytat=_cytaty_sprzecznosci(mozliwe, wykluczone), zrodlo=url, sprzecznosc=True)
    if not mozliwe:
        cytat = ' / '.join(dict.fromkeys(wykluczone.values()))
        if oczekiwane <= jednoznaczne.keys():
            return _wynik(p, NIE_PASUJE, ' / '.join(dict.fromkeys(jednoznaczne.values())), url, 'wysoka')
        return _wynik(p, cytat=cytat, zrodlo=url)
    lokalizacja = _pole(oferta, 'Location', 'location', 'lokalizacja')
    miasto = lokalizacja.split(',')[0].strip().casefold()
    miejsca = tryb_zdania.miejsca_pracy(zdania, nadpisane)
    if miasto:
        miejsca.setdefault(miasto, lokalizacja)
    szukane_miasto = p.get('miasto', '').casefold()
    if szukane_miasto and mozliwe.keys() & set(p['tryby']) - {'zdalna'}:
        adresy = tryb_zdania.miejsca_pracy(zdania, nadpisane, tylko_adresy=True)
        if adresy.keys() - {szukane_miasto}:
            return _wynik(p, cytat=' / '.join(adresy.values()), zrodlo=url, sprzecznosc=True)
    for t in p['tryby']:
        if t not in mozliwe:
            continue
        cytat = mozliwe[t]
        if t == 'zdalna' or not szukane_miasto or miejsca.keys() == {szukane_miasto}:
            return _wynik(p, PASUJE, cytat, url, 'wysoka')
        if szukane_miasto in miejsca:
            return _wynik(p, cytat=' / '.join(miejsca.values()), zrodlo=url, sprzecznosc=True)
    cytat = next(iter(mozliwe.values()))
    if not (mozliwe.keys() & oczekiwane):
        cytat = next((jednoznaczne[t] for t in p['tryby'] if t in jednoznaczne), cytat)
        return _wynik(p, NIE_PASUJE, cytat, url, 'wysoka')
    return _wynik(p, cytat=cytat, zrodlo=url)


@slad.wezel('Tryb pracy: reguły zdań, potem agent')
def rozstrzygnij(oferta, kandydat, agent):
    wynik = ocen(oferta, kandydat)
    if wynik['werdykt'] != NIEPEWNE:
        return wynik
    return agent(oferta, wynik)


@slad.wezel('Tryb pracy: kod sprawdza odpowiedź agenta')
def z_dowodow(wstepny, dane, pobierz, *, oferta=None, inne_tytuly=()):
    """Zatwierdza tylko udokumentowane ustalenia agenta, a granicę dojazdu liczy z Profilu."""
    niski = {**wstepny, 'agent': True}
    cytat = str(dane.get('cytat') or '').strip()
    url = str(dane.get('zrodlo') or '').strip()
    p = wstepny['profil']
    oferta = oferta or {}
    url_oferty = _pole(oferta, 'Job URL', 'url')
    strona = tryb_zdania.sekcja_roli(_tresc(url, pobierz), _pole(oferta, 'Job Title', 'title', 'tytul'),
                                    _pole(oferta, 'Company', 'company', 'firma'),
                                    strona_oferty=url == url_oferty, inne_tytuly=inne_tytuly)
    if not _zawiera(cytat, strona):
        return niski
    niski['dowod_agenta'] = {'cytat': cytat, 'zrodlo': url}
    if not niski['cytat']:
        niski.update(cytat=cytat, zrodlo=url)
    if dane.get('pewnosc') != 'wysoka':
        return niski
    tryby = dane.get('tryby')
    if not isinstance(tryby, list) or not tryby or any(t not in TRYBY for t in tryby):
        return niski
    tryby = set(tryby)
    nadpisane = ust.WZORCE_PORTALI.get(_portal(oferta), {})
    pola, zdania_strony = tryb_tresc.podziel(strona, nadpisane)
    oczekiwane = tryby | set(p['tryby'])
    tryby_strony, zakazy_strony, sprzecznosc_strony, _ = _rozpoznaj(zdania_strony, nadpisane,
                                                                  oczekiwane=oczekiwane, metadane=pola)
    nierozstrzygniety = {**niski, 'werdykt': NIEPEWNE, 'pewnosc': 'niska', 'sprzecznosc': True}
    if sprzecznosc_strony:
        return {**nierozstrzygniety,
                'dowod_oferty': {'cytat': _cytaty_sprzecznosci(tryby_strony, zakazy_strony), 'zrodlo': url}}
    if set(tryby_strony) != tryby or not _cytat_potwierdza_tryby(cytat, pola, zdania_strony, tryby, nadpisane):
        return niski
    for metadane in tryb_tresc.tryby_metadanych(oferta, nadpisane, _portal(oferta)):
        if tryby.isdisjoint(metadane):
            return {**nierozstrzygniety,
                    'dowod_oferty': {'cytat': ' / '.join(metadane.values()), 'zrodlo': url_oferty}}
    cytaty_strony = tryb_zdania.miejsca_pracy(zdania_strony, nadpisane)
    miejsca_strony = set(cytaty_strony)
    lokalizacja = _pole(oferta, 'Location', 'location', 'lokalizacja')
    tresci_oferty = [(url_oferty, _opis(oferta))]
    if url != url_oferty:
        tresci_oferty.append((url_oferty, _tresc(url_oferty, pobierz)))
    for zrodlo, tresc in tresci_oferty:
        konflikt = _sprzeczny_dowod(tresc, tryby, miejsca_strony, nadpisane, oczekiwane)
        if not konflikt and lokalizacja and miejsca_strony and tryby - {'zdalna'}:
            if lokalizacja.split(',')[0].strip().casefold() not in miejsca_strony:
                konflikt = lokalizacja
        if konflikt:
            return {**nierozstrzygniety,
                    'dowod_oferty': {'cytat': konflikt, 'zrodlo': zrodlo},
                    'dowod_agenta': {'cytat': ' / '.join([cytat, *cytaty_strony.values()]), 'zrodlo': url}}
    szukane_miasto = p.get('miasto', '').casefold()
    if szukane_miasto and tryby - {'zdalna'}:
        for zrodlo, zdania in [(url, zdania_strony), *(
            (zrodlo, tryb_tresc.zdania(tresc, nadpisane)) for zrodlo, tresc in tresci_oferty
        )]:
            adresy = tryb_zdania.miejsca_pracy(zdania, nadpisane, tylko_adresy=True)
            if adresy.keys() - {szukane_miasto}:
                return {**nierozstrzygniety,
                        'dowod_oferty': {'cytat': ' / '.join(adresy.values()), 'zrodlo': zrodlo}}
    wspolne = tryby & set(p['tryby'])
    if not wspolne:
        werdykt = NIE_PASUJE
    elif 'zdalna' in wspolne or not p.get('miasto'):
        werdykt = PASUJE
    else:
        miasta = dane.get('miasta')
        if not isinstance(miasta, list) or not miasta or any(not isinstance(m, str) or not m for m in miasta):
            return niski
        cytat_miasta = str(dane.get('cytat_miejsca') or '')
        oczekiwane = {miasto.strip().casefold() for miasto in miasta}
        z_cytatu = tryb_zdania.miejsca_pracy(tryb_tresc.zdania(cytat_miasta, nadpisane), nadpisane)
        if oczekiwane != z_cytatu.keys() or any(
            not any(_zawiera(z_cytatu[m], zdanie)
                    and m in tryb_zdania.miejsca_pracy([zdanie], nadpisane) for zdanie in zdania_strony)
            for m in oczekiwane
        ):
            return niski
        if miejsca_strony - oczekiwane:
            return {**nierozstrzygniety,
                    'dowod_oferty': {'cytat': ' / '.join(cytaty_strony[m] for m in cytaty_strony
                                                       if m not in oczekiwane), 'zrodlo': url},
                    'dowod_agenta': {'cytat': ' / '.join([cytat, cytat_miasta]), 'zrodlo': url}}
        if p['miasto'].casefold() in oczekiwane:
            if len(oczekiwane) > 1:
                return niski
            werdykt = PASUJE
        elif not p['maks_dojazd_km']:
            werdykt = NIE_PASUJE
        else:
            km = dane.get('km')
            mapa = str(dane.get('zrodlo_km') or '')
            cytat_km = str(dane.get('cytat_km') or '')
            if type(km) not in (int, float) or not 0 < km < float('inf') or not _zawiera(cytat_km, _tresc(mapa, pobierz)):
                return niski
            if not any(re.search(r'(?<![\d.,])' + re.escape(w) + r'\s*km\b', cytat_km, re.I)
                       for w in (f'{km:g}', f'{km:g}'.replace('.', ','))):
                return niski
            trasa = cytat_km.casefold()
            if p['miasto'].casefold() not in trasa or not any(m.casefold() in trasa for m in miasta):
                return niski
            if km > p['maks_dojazd_km'] and len(miasta) > 1:
                return niski  # jedna trasa nie dowodzi, że wszystkie biura są za daleko
            werdykt = PASUJE if km <= p['maks_dojazd_km'] else NIE_PASUJE
            return _wynik(p, werdykt, cytat, url, 'wysoka', agent=True, miasta=miasta,
                          km=km, cytat_km=cytat_km, zrodlo_km=mapa)
    return _wynik(p, werdykt, cytat, url, 'wysoka', agent=True)


def _cytaty_sprzecznosci(tryby, zakazy):
    return ' / '.join(dict.fromkeys([*tryby.values(), *zakazy.values()]))


def _sprzeczny_dowod(tresc, tryby, miejsca, nadpisane, oczekiwane):
    pola, zdania = tryb_tresc.podziel(tresc, nadpisane)
    stwierdzone, zakaz, sprzecznosc, _ = _rozpoznaj(zdania, nadpisane, oczekiwane=oczekiwane,
                                                    potwierdzone=tryby, metadane=pola)
    if sprzecznosc or (stwierdzone and set(stwierdzone) != tryby):
        return _cytaty_sprzecznosci(stwierdzone, zakaz)
    if zakazy := zakaz.keys() & tryby:
        return ' / '.join(dict.fromkeys(zakaz[t] for t in TRYBY if t in zakazy))
    etykiety = tryb_zdania.miejsca_pracy(zdania, nadpisane)
    if etykiety.keys() - miejsca and miejsca:
        return ' / '.join(etykiety.values())
    return ''


def _cytat_potwierdza_tryby(cytat, pola, zdania, tryby, nadpisane):
    cytat = czysc(cytat)
    if any(tryby == pole.keys() and all(v.casefold() == cytat.casefold() for v in pole.values()) for pole in pola):
        return True
    mozliwe, _, sprzecznosc, _ = _rozpoznaj([cytat], nadpisane, oczekiwane=tryby)
    if sprzecznosc or set(mozliwe) != tryby:
        return False
    # Sprawdzamy też całe zdania, aby cytat nie kończył się tuż przed zaprzeczeniem.
    dowody = [_rozpoznaj([zdanie], nadpisane, oczekiwane=tryby) for zdanie in zdania
              if cytat.casefold() in zdanie.casefold()]
    return bool(dowody) and all(tryby <= set(m) and not sprzeczne for m, _, sprzeczne, _ in dowody)
