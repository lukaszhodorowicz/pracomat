"""Kontrakt wspólnej oceny trybu pracy."""

from pathlib import Path
import re

import pytest


@pytest.fixture(autouse=True)
def wzorce_domyslne(monkeypatch):
    from odsiew import ustawienia as ust
    from odsiew.wzorce import DOMYSLNE_PROGI, DOMYSLNE_WZORCE

    monkeypatch.setattr(ust, 'WZORCE', DOMYSLNE_WZORCE)
    monkeypatch.setattr(ust, 'WZORCE_PORTALI', {})
    monkeypatch.setattr(ust, 'OKNO_ALTERNATYWY', DOMYSLNE_PROGI['okno_alternatywy_znakow'])


@pytest.mark.parametrize(('tryby', 'opis', 'lokalizacja', 'miasto', 'werdykt'), [
    (['zdalna'], 'Benefits: Work entirely remotely', '', '', 'pasuje'),
    (['hybrydowa'], 'Tryb pracy: praca hybrydowa', 'Kraków', 'Kraków', 'pasuje'),
    (['stacjonarna'], 'Tryb pracy: praca stacjonarna', 'Łódź', 'Łódź', 'pasuje'),
    (['stacjonarna'], 'Benefits: Work entirely remotely', '', 'Łódź', 'nie_pasuje'),
    (['hybrydowa'], 'Tryb pracy: praca hybrydowa', '', 'Kraków', 'niepewne'),
    (['zdalna'], 'Praca w pełni zdalna: nie', '', '', 'nie_pasuje'),
    (['hybrydowa'], 'Praca w pełni zdalna: nie', '', 'Łódź', 'niepewne'),
])
def test_ocena_trybu(tryby, opis, lokalizacja, miasto, werdykt):
    from odsiew.tryb_pracy import ocen

    wynik = ocen({'Job Description': opis, 'Location': lokalizacja}, {'preferencje': {
        'tryb_pracy': tryby, 'miasto_pracy': miasto, 'maks_dojazd_km': 20,
    }})
    assert wynik['werdykt'] == werdykt
    if werdykt != 'niepewne':
        assert wynik['cytat'] in opis


def test_tylko_jeden_oceniajacy():
    repo = Path(__file__).resolve().parents[2]
    for katalog in ('automat', 'odsiew', 'czujka'):
        for plik in (repo / katalog).rglob('*.py'):
            if plik.name == 'tryb_pracy.py':
                continue
            assert not re.search(r'bramka-zdalna\.py|dowod_zdalnosci|stacjonarna_wprost|\.get\(["\']tytul_hybryda|def ocen_tryb_pracy', plik.read_text()), plik
    prompty = [repo / 'automat/prompty/reguly-odsiewu.md', *sorted((repo / 'automat/agenci').glob('*.md'))]
    regula = re.compile(r'pełn\w* zdaln|fully remote|blokada.? [„"]tryb|bramka-zdalna\.py', re.I)
    for prompt in prompty:
        assert not regula.search(prompt.read_text()), prompt


@pytest.mark.parametrize('opis', ['Praca stacjonarna lub zdalnie.', 'On-site or remote.'])
def test_alternatywa_nie_uniewaznia_biurowego_trybu(opis):
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'url': 'https://alfa.example/role'}
    wynik = ocen({**oferta, 'opis': opis}, {})
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')
    assert wynik['cytat'] == opis
    dane = {'tryby': ['zdalna', 'stacjonarna'], 'cytat': opis,
            'zrodlo': oferta['url'], 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: opis, oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')


@pytest.mark.parametrize(('limit', 'wynik'), [(15, 'nie_pasuje'), (20, 'pasuje')])
def test_agent_potwierdza_odleglosc_i_kod_stosuje_prog(monkeypatch, limit, wynik):
    import json
    from types import SimpleNamespace
    from unittest.mock import Mock

    from odsiew import tryb_agent, tryb_pracy, ustawienia as ust

    monkeypatch.setattr(ust, 'KON', SimpleNamespace(dane={}))
    oferta = {'Job Description': 'Tryb pracy: praca hybrydowa', 'Job URL': 'https://alfa.example/jobs/1',
              'Job Title': 'Analityk AI',
              'Company': 'Alfa', 'Location': 'Wieliczka'}
    p = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków', 'maks_dojazd_km': limit}}
    kariera = 'https://alfa.example/kariera/1'
    mapa = 'https://mapy.example/krakow-wieliczka'
    odpowiedz = {'tryby': ['hybrydowa'], 'cytat': 'Praca hybrydowa', 'zrodlo': kariera, 'pewnosc': 'wysoka',
                 'miasta': ['Wieliczka'], 'cytat_miejsca': 'Miejsce pracy: Wieliczka', 'km': 17,
                 'zrodlo_km': mapa, 'cytat_km': 'Trasa Kraków – Wieliczka: 17 km'}
    wywolanie = Mock(return_value=json.dumps(odpowiedz))
    monkeypatch.setattr(ust.brama_modelu, 'uruchom_agenta', wywolanie)
    monkeypatch.setitem(ust.brama_modelu.USTAWIENIA, 'limit_agentow_3b', 1)
    monkeypatch.setattr(tryb_agent, '_pobierz', {
        oferta['Job URL']: oferta['Job Description'],
        kariera: '# Alfa — Analityk AI\n' + odpowiedz['cytat'] + '\n' + odpowiedz['cytat_miejsca'], mapa: odpowiedz['cytat_km'],
    }.__getitem__)
    agent = tryb_agent.AgentTrybu()
    w = tryb_pracy.rozstrzygnij(oferta, p, agent)
    assert (w['werdykt'], w['cytat'], w['zrodlo'], w['pewnosc']) == (wynik, 'Praca hybrydowa', kariera, 'wysoka')
    assert w['km'] == 17
    assert oferta['Job URL'] in wywolanie.call_args.args[0]
    assert 'stronę kariery' in wywolanie.call_args.args[0]
    assert 'czytaj_strone.py' in str(wywolanie.call_args.kwargs['dozwolone'])
    oczekuje = tryb_pracy.rozstrzygnij(oferta, p, agent)
    assert oczekuje['werdykt'] == 'niepewne' and not oczekuje.get('agent')
    wywolanie.assert_called_once()


def test_falszywy_cytat_nie_staje_sie_pewnym_werdyktem():
    from odsiew.tryb_pracy import ocen, z_dowodow

    w = ocen({'opis': 'Aplikuj już dziś.'}, {})
    w = z_dowodow(w, {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': 'https://alfa.example',
                      'pewnosc': 'wysoka'}, lambda _: 'Aplikuj już dziś.')
    assert w['werdykt'] == 'niepewne' and w['agent'] and w['pewnosc'] == 'niska'


def test_goła_strona_kariery_nie_potwierdza_trybu_tej_roli():
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': 'https://alfa.example/oferta'}
    w = z_dowodow(ocen(oferta, {}), {'tryby': ['zdalna'], 'cytat': 'Fully remote',
                                   'zrodlo': 'https://alfa.example/kariera', 'pewnosc': 'wysoka'},
                  lambda _: 'Alfa: Fully remote. Sprawdź nasze aktualne oferty.', oferta=oferta)
    assert w['werdykt'] == 'niepewne' and w['agent']


@pytest.mark.parametrize('triaz', ['DO_POTWIERDZENIA_TRYB', 'KANDYDAT'])
def test_ponowienie_usuwa_tylko_blokade_trybu(triaz):
    from odsiew.tryb_pracy import ocen
    from odsiew.tryb_zapis import wpis

    oferta = {'id': 12952, 'Triaż': triaz, 'Job Description': 'Benefits: Work entirely remotely'}
    zmiany = wpis(oferta, ocen(oferta, {}))
    if triaz == 'DO_POTWIERDZENIA_TRYB':
        assert zmiany['Triaż'] == ''
        assert zmiany['Powód odsiewu'] == ''
    else:
        assert 'Triaż' not in zmiany
        assert 'Powód odsiewu' not in zmiany


def test_odleglosc_dotyczy_miasta_dojazdu_i_miejsca_pracy():
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'Job URL': 'https://alfa.example/oferta', 'Job Description': 'Praca hybrydowa'}
    profil = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków', 'maks_dojazd_km': 20}}
    mapa = 'https://mapy.example/trasa'
    odpowiedz = {'tryby': ['hybrydowa'], 'cytat': 'Praca hybrydowa', 'zrodlo': oferta['Job URL'],
                 'pewnosc': 'wysoka', 'miasta': ['Wieliczka'], 'cytat_miejsca': 'Biuro: Wieliczka',
                 'km': 17, 'zrodlo_km': mapa, 'cytat_km': 'Trasa Kraków – Skawina: 17 km'}
    strony = {oferta['Job URL']: 'Praca hybrydowa. Biuro: Wieliczka', mapa: odpowiedz['cytat_km']}
    w = z_dowodow(ocen(oferta, profil), odpowiedz, strony.__getitem__, oferta=oferta)
    assert w['werdykt'] == 'niepewne'


def test_sprzeczny_tryb_na_stronie_i_w_ogloszeniu_wymaga_decyzji():
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'Job URL': 'https://alfa.example/oferta', 'Job Description': 'Praca hybrydowa'}
    profil = {'preferencje': {'tryb_pracy': ['zdalna', 'hybrydowa'], 'miasto_pracy': 'Kraków'}}
    wstepny = ocen(oferta, profil)
    assert wstepny['werdykt'] == 'niepewne'
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': oferta['Job URL'], 'pewnosc': 'wysoka'}
    wynik = z_dowodow(wstepny, dane, lambda _: 'Fully remote', oferta=oferta)
    assert wynik['werdykt'] == 'niepewne'
    assert wynik['agent'] and wynik['sprzecznosc']
    assert wynik['dowod_agenta'] == {'cytat': 'Fully remote', 'zrodlo': oferta['Job URL']}


@pytest.mark.parametrize(('miasto', 'wzmianka', 'cytat'), [
    ('Krakowie', 'Nasz klient ma siedzibę w Krakowie.', 'Nasz klient ma siedzibę w Krakowie.'),
    ('Kraków', 'Klient — Biuro: Kraków.', 'Biuro: Kraków.'),
    ('Kraków', 'Our client has an office in Kraków.', 'Our client has an office in Kraków.'),
])
def test_miasto_klienta_nie_jest_miejscem_pracy(miasto, wzmianka, cytat):
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = 'Praca hybrydowa. ' + wzmianka
    url = 'https://alfa.example/oferta'
    oferta = {'Job URL': url, 'Job Description': opis}
    profil = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': miasto}}
    wynik = ocen(oferta, profil)
    assert wynik['werdykt'] == 'niepewne'
    dane = {'tryby': ['hybrydowa'], 'cytat': 'Praca hybrydowa', 'zrodlo': url,
            'pewnosc': 'wysoka', 'miasta': [miasto], 'cytat_miejsca': cytat}
    wynik = z_dowodow(wynik, dane, lambda _: opis, oferta=oferta)
    assert wynik['werdykt'] == 'niepewne'


@pytest.mark.parametrize(('cytat', 'opis'), [
    ('Praca stacjonarna', 'Praca stacjonarna.'),
    ('Fully remote', 'Fully remote: no.'),
    ('Fully remote', 'Fully remote. This role is on-site.'),
])
def test_agent_nie_potwierdza_zdalnosci_cytatem_o_biurze(cytat, opis):
    from odsiew.tryb_pracy import ocen, z_dowodow

    url = 'https://alfa.example/oferta'
    oferta = {'Job URL': url}
    dane = {'tryby': ['zdalna'], 'cytat': cytat, 'zrodlo': url, 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: opis, oferta=oferta)
    assert wynik['werdykt'] == 'niepewne'


@pytest.mark.parametrize('werdykt', ['pasuje', 'nie_pasuje', 'niepewne'])
@pytest.mark.parametrize('triaz', ['DO_POTWIERDZENIA_WYMOG', 'ODRZUC', 'NIEOCENIONA'])
def test_ponowienie_zachowuje_niezalezny_checkpoint(triaz, werdykt):
    from odsiew.tryb_zapis import wpis

    oferta = {'id': 12952, 'Triaż': triaz, 'Powód odsiewu': 'Brak wymaganego uprawnienia',
              'ocena_trybu': {'werdykt': 'nie_pasuje'}}
    zmiany = wpis(oferta, {'werdykt': werdykt, 'cytat': 'cytat', 'agent': True})
    assert 'Triaż' not in zmiany
    assert 'Powód odsiewu' not in zmiany


@pytest.mark.parametrize('separator', ['. ', '\n', '<br>'])
def test_alternatywa_nie_przechodzi_do_nastepnego_zdania(separator):
    from odsiew.tryb_pracy import ocen

    opis = separator.join(('Praca stacjonarna', 'Rozmowa odbywa się w biurze lub zdalnie'))
    assert ocen({'opis': opis}, {})['werdykt'] == 'nie_pasuje'


@pytest.mark.parametrize('kariera_tresc', [
    '# Alfa\n## Analityk AI\nAplikuj już dziś.\n## Programista\nFully remote',
    'Alfa\nAnalityk AI\nAplikuj już dziś.\nProgramista\nFully remote',
])
def test_cytat_z_innej_roli_na_stronie_kariery_nie_potwierdza_trybu(kariera_tresc):
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': 'https://alfa.example/oferta'}
    kariera = 'https://alfa.example/kariera'
    strony = {
        oferta['Job URL']: 'Aplikuj już dziś.',
        kariera: kariera_tresc,
    }
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': kariera, 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, strony.get, oferta=oferta)
    assert wynik['werdykt'] == 'niepewne' and wynik['agent']


@pytest.mark.parametrize('zrodlo_sprzecznosci', ['opis_zapisany', 'strona_oferty'])
def test_agent_nie_nadpisuje_miasta_biura_z_ogloszenia(zrodlo_sprzecznosci):
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = 'Praca hybrydowa'
    warszawa = opis + '\nBiuro: Warszawa'
    url = 'https://alfa.example/oferta'
    kariera = 'https://alfa.example/kariera/analityk'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url,
              'Job Description': warszawa if zrodlo_sprzecznosci == 'opis_zapisany' else opis}
    strony = {url: warszawa if zrodlo_sprzecznosci == 'strona_oferty' else opis,
              kariera: '# Alfa — Analityk AI\n' + opis + '\nBiuro: Kraków'}
    profil = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków'}}
    dane = {'tryby': ['hybrydowa'], 'cytat': opis, 'zrodlo': kariera, 'pewnosc': 'wysoka',
            'miasta': ['Kraków'], 'cytat_miejsca': 'Biuro: Kraków'}
    wynik = z_dowodow(ocen(oferta, profil), dane, strony.get, oferta=oferta)
    assert wynik['werdykt'] == 'niepewne' and wynik['agent'] and wynik['sprzecznosc']

    assert wynik['dowod_oferty'] == {'cytat': 'Biuro: Warszawa', 'zrodlo': url}
    assert wynik['dowod_agenta'] == {'cytat': 'Praca hybrydowa / Biuro: Kraków', 'zrodlo': kariera}

    from types import SimpleNamespace
    from automat.rozstrzygniecia_kroki import rozstrzygniecie_trybu

    pytanie = rozstrzygniecie_trybu(SimpleNamespace(oferta={}), wynik['cytat'], wynik=wynik)
    cytaty = pytanie['z_czym_sie_kloci']['cytat_strony']
    assert 'Biuro: Warszawa' in cytaty and 'Biuro: Kraków' in cytaty


@pytest.mark.parametrize(('html_role', 'werdykt'), [
    ('<h2>Analityk AI</h2><p>Fully remote</p><h2>Programista</h2><p>Praca stacjonarna</p>', 'pasuje'),
    ('<h2>Analityk AI</h2><p>Aplikuj</p><h2>Programista</h2><p>Fully remote</p>', 'niepewne'),
])
def test_weryfikacja_zachowuje_naglowki_zwyklej_strony_html(monkeypatch, html_role, werdykt):
    from automat.narzedzia import czytaj_strone
    from odsiew import tryb_agent, ustawienia as ust
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': 'https://alfa.example/oferta'}
    kariera = 'https://alfa.example/kariera'
    strony = {oferta['Job URL']: '<p>Aplikuj</p>', kariera: '<h1>Alfa</h1>' + html_role}
    monkeypatch.setattr(ust, 'OPISY', {})
    monkeypatch.setattr(czytaj_strone, 'pobierz', strony.__getitem__)
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': kariera, 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, tryb_agent._pobierz, oferta=oferta)
    assert wynik['werdykt'] == werdykt


@pytest.mark.parametrize('znacznik', ['b', 'strong'])
@pytest.mark.parametrize(('fragment', 'werdykt'), [
    ('<p>Aplikuj</p><p><{tag}>Programista</{tag}></p><p>Fully remote</p>', 'niepewne'),
    ('<p>Aplikuj</p><div><{tag}><span>Programista</span></{tag}></div><p>Fully remote</p>', 'niepewne'),
    ('<p>Aplikuj</p><p><span><{tag}>Programista</{tag}></span></p><p>Fully remote</p>', 'niepewne'),
    ('<p>Aplikuj</p><{tag}>Programista</{tag}><br>Fully remote', 'niepewne'),
    ('<p>Aplikuj</p><section><{tag}>Programista</{tag}></section><p>Fully remote</p>', 'niepewne'),
    ('<p>Fully remote</p><p><{tag}>Programista</{tag}></p><p>Aplikuj</p>', 'pasuje'),
    ('<p>Work <{tag}>entirely</{tag}> remotely</p><p>Fully remote</p>', 'pasuje'),
])
def test_weryfikacja_cytatu_na_stronie_oferty_z_pogrubieniem_html(monkeypatch, znacznik, fragment, werdykt):
    from automat.narzedzia import czytaj_strone
    from odsiew import tryb_agent, ustawienia as ust
    from odsiew.tryb_pracy import ocen, z_dowodow

    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    strony = {url: '<h1>Analityk AI</h1>' + fragment.format(tag=znacznik)}
    monkeypatch.setattr(ust, 'OPISY', {})
    monkeypatch.setattr(czytaj_strone, 'pobierz', strony.__getitem__)
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}

    wynik = z_dowodow(ocen(oferta, {}), dane, tryb_agent._pobierz, oferta=oferta)

    assert (wynik['werdykt'], wynik['pewnosc']) == (werdykt, 'niska' if werdykt == 'niepewne' else 'wysoka')
    if werdykt == 'niepewne':
        assert wynik['cytat'] != dane['cytat']


@pytest.mark.parametrize('opakowanie', ['p', 'div', 'section', 'li', 'td', 'span', ''])
@pytest.mark.parametrize('naglowek', [
    '<strong>Programista</strong>',
    '<b>Programista</b>',
    '<h2>Programista</h2>',
    '<span style="font-weight:700">Programista</span>',
])
@pytest.mark.parametrize('przelamanie', ['<br>', ''])
def test_agent_odrzuca_cytat_spod_zagniezdzonego_naglowka_html(
    monkeypatch, opakowanie, naglowek, przelamanie,
):
    from automat.narzedzia import czytaj_strone
    from odsiew import tryb_agent, ustawienia as ust
    from odsiew.tryb_pracy import ocen, z_dowodow

    if opakowanie:
        naglowek = f'<{opakowanie}>{naglowek}</{opakowanie}>'
    html = f'<h1>Analityk AI</h1><p>Aplikuj</p>{naglowek}{przelamanie}<p>Fully remote</p>'
    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    monkeypatch.setattr(ust, 'OPISY', {})
    monkeypatch.setattr(czytaj_strone, 'pobierz', {url: html}.__getitem__)
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}

    wynik = z_dowodow(ocen(oferta, {}), dane, tryb_agent._pobierz, oferta=oferta)

    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')
    assert wynik['cytat'] != dane['cytat']


@pytest.mark.parametrize(('opis', 'werdykt'), [
    ('This is not a fully remote role.', 'nie_pasuje'),
    ('This is a non-fully remote role.', 'nie_pasuje'),
    ('No fully remote work.', 'nie_pasuje'),
    ('To nie jest praca w pełni zdalna.', 'nie_pasuje'),
    ('Praca stacjonarna, rozmowa w biurze lub zdalnie.', 'nie_pasuje'),
    ('Work entirely remotely. Praca stacjonarna, rozmowa w biurze lub zdalnie.', 'niepewne'),
    ('Work entirely remotely. 3 dni w biurze.', 'niepewne'),
    ('Work entirely remotely, 3 dni w biurze.', 'nie_pasuje'),
    ('We are a fully remote company.', 'niepewne'),
    ('Work entirely remotely. Nasze biuro znajduje się w Warszawie.', 'niepewne'),
    ('Work entirely remotely. Office address: 12 Main Street, Warsaw.', 'niepewne'),
    ('Work entirely remotely. Rekrutacja w pełni zdalna.', 'pasuje'),
])
def test_zdania_za_przeciw_i_neutralne(opis, werdykt):
    from odsiew.tryb_pracy import ocen

    wynik = ocen({'opis': opis}, {})
    assert wynik['werdykt'] == werdykt
    assert wynik['pewnosc'] == ('niska' if werdykt == 'niepewne' else 'wysoka')


@pytest.mark.parametrize('adres', [
    'Nasze biuro znajduje się w Warszawie.',
    'Adres biura: ul. Prosta 1, Warszawa.',
    'Office: Warsaw.',
    'Siedziba: Warszawa, ul. Prosta 1.',
])
@pytest.mark.parametrize('zrodlo_sprzecznosci', ['opis_zapisany', 'strona_oferty', 'strona_kariery', 'metadane'])
def test_adres_biura_sprzeczny_z_lokalizacja_roli(adres, zrodlo_sprzecznosci):
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = 'Praca hybrydowa.'
    url = 'https://alfa.example/role'
    kariera = 'https://alfa.example/kariera/role'
    krakow = 'Miejsce pracy: Kraków'
    oferta = {'url': url, 'Job Title': 'Analityk AI', 'Company': 'Alfa',
              'opis': opis + '\n' + adres if zrodlo_sprzecznosci == 'opis_zapisany' else opis}
    if zrodlo_sprzecznosci == 'metadane':
        oferta['Location'] = 'Warszawa'
    strony = {url: opis + '\n' + adres if zrodlo_sprzecznosci == 'strona_oferty' else opis,
              kariera: f'# Alfa — Analityk AI\n{opis}\n{krakow}'}
    if zrodlo_sprzecznosci == 'strona_kariery':
        strony[kariera] += '\n' + adres
    p = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków'}}
    dane = {'tryby': ['hybrydowa'], 'cytat': 'Praca hybrydowa', 'zrodlo': kariera,
            'pewnosc': 'wysoka', 'miasta': ['Kraków'], 'cytat_miejsca': krakow}
    wynik = z_dowodow(ocen(oferta, p), dane, strony.get, oferta=oferta)
    assert wynik['werdykt'] == 'niepewne'
    assert wynik['pewnosc'] == 'niska'
    assert wynik['sprzecznosc']


@pytest.mark.parametrize('adres', [
    'Nasze biuro znajduje się w Warszawie.',
    'Office: Warsaw.',
    'Siedziba: Warszawa, ul. Prosta 1.',
])
def test_lokalny_werdykt_uwzglednia_kazda_lokalizacje_biura(adres):
    from odsiew.tryb_pracy import ocen

    opis = f'Praca hybrydowa. Miejsce pracy: Kraków. {adres}'
    p = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków'}}
    wynik = ocen({'opis': opis}, p)
    assert wynik['werdykt'] == 'niepewne'
    assert wynik['sprzecznosc']


@pytest.mark.parametrize('opis', ['This is not a fully remote role.',
                                'Praca stacjonarna, rozmowa w biurze lub zdalnie.'])
def test_agent_nie_moze_potwierdzic_zdalnosci_w_zdaniu_przeciw(opis):
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'url': 'https://alfa.example/role'}
    dane = {'tryby': ['zdalna'], 'cytat': opis, 'zrodlo': oferta['url'], 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: opis, oferta=oferta)
    assert wynik['werdykt'] == 'niepewne'
    assert wynik['pewnosc'] == 'niska'


@pytest.mark.parametrize(('cytat', 'sygnal'), [
    ('Praca w pełni zdalna', 'Wymagana obecność w biurze raz w tygodniu.'),
    ('Fully remote', 'Hybrid work (2 days/week in office).'),
    ('Fully remote', 'You will work from our office in Warsaw 3 days a week.'),
    ('Fully remote', 'Hybrid.'),
    ('Fully remote', 'In-office role.'),
    ('100% remote', 'We meet in the office every Monday.'),
    ('Fully remote', 'Not remote for the first 3 months.'),
    ('Fully remote', 'This role is office-based.'),
    ('Fully remote', 'Praca z biura 3dni w tygodniu.'),
    ('Fully remote', 'Non remote position.'),
    ('Fully remote', 'Remote not possible.'),
    ('Fully remote', 'Hybrydowo.'),
    ('Fully remote', 'Model hybrydowy.'),
    ('Fully remote', 'Stacjonarnie 2 dni.'),
    ('Fully remote', '2 dni w tygodniu w siedzibie firmy.'),
    ('Fully remote', 'Office presence: 3 days.'),
    ('Fully remote', '3 days/week at HQ.'),
    ('Fully remote', 'Office attendance required on Fridays.'),
    ('Fully remote', "Twice a month you'll visit our Warsaw office."),
    ('Fully remote', 'Must be able to commute to our Kraków office.'),
    ('Fully remote', 'Office: Warsaw.'),
    ('Fully remote', 'Siedziba: Warszawa, ul. Prosta 1.'),
    ('Fully remote', 'Zespół spotyka się w BIURACH.'),
    ('Fully remote', 'Siedzibę przeniesiono.'),
    ('Fully remote', 'Pracujemy w oddziale.'),
    ('Fully remote', 'HEADQUARTERS are in Warsaw.'),
    ('Fully remote', 'On-site.'),
    ('Fully remote', 'Onsite.'),
    ('Fully remote', 'On site.'),
    ('Fully remote', 'In-person.'),
    ('Fully remote', 'Adres: ul. Prosta 1.'),
    ('Fully remote', 'Hybridized schedule.'),
    ('Fully remote', 'Wymóg obecności.'),
    ('Fully remote', 'Attendance required.'),
    ('Fully remote', 'Presence required.'),
    ('Fully remote', 'Must commute.'),
    ('Fully remote', 'Zwrot kosztów dojazdu.'),
    ('Fully remote', 'Trzeba dojeżdżać.'),
    ('Fully remote', '2 dni w tygodniu.'),
    ('Fully remote', '2 dni w miesiącu.'),
    ('Fully remote', '3 days/week.'),
    ('Fully remote', '3 days a week.'),
    ('Fully remote', 'Twice a month.'),
    ('Fully remote', 'Three days a week.'),
    ('Fully remote', 'Trzy dni w miesiącu.'),
    ('Fully remote', 'Commuting required.'),
    ('Fully remote', 'Remote is not supported.'),
    ('Fully remote', 'Non-remote position.'),
    ('Fully remote', 'No working remotely.'),
    ('Fully remote', 'Zdalnie nie.'),
    ('Fully remote', 'Zdalność niemożliwa.'),
    ('Fully remote', 'Rozmowa odbywa się w biurze lub zdalnie.'),
])
def test_sygnal_biurowy_blokuje_pewna_zdalnosc_lokalnie_i_u_agenta(cytat, sygnal):
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = f'{cytat}. {sygnal}'
    url = 'https://alfa.example/role'
    oferta = {'url': url}
    lokalny = ocen({**oferta, 'opis': opis}, {})
    assert (lokalny['werdykt'], lokalny['pewnosc']) == ('niepewne', 'niska')
    assert lokalny['cytat']

    dane = {'tryby': ['zdalna'], 'cytat': cytat, 'zrodlo': url, 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: opis, oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')


@pytest.mark.parametrize(('opis', 'werdykt'), [
    ('Praca zdalna.', 'pasuje'),
    ('Praca zdalna. Nasze biuro znajduje się w Warszawie.', 'niepewne'),
    ('Remote-first company. This role is office-based.', 'nie_pasuje'),
    ('Remote first company.', 'niepewne'),
    ('Fully remote, 2 days/week in office.', 'nie_pasuje'),
    ('Fully remote, not remote during onboarding.', 'nie_pasuje'),
    ('Remote work is not available.', 'nie_pasuje'),
    ('Praca zdalna jest niedostępna.', 'nie_pasuje'),
])
def test_werdykt_zalezy_od_deklaracji_roli_i_granicy_zdania(opis, werdykt):
    from odsiew.tryb_pracy import ocen

    wynik = ocen({'opis': opis}, {})
    assert wynik['werdykt'] == werdykt
    assert wynik['pewnosc'] == ('niska' if werdykt == 'niepewne' else 'wysoka')


def test_zrodlo_moze_ustawic_wlasny_sygnal_przeciw(monkeypatch):
    from odsiew import ustawienia, tryb_pracy
    from odsiew.wzorce import DOMYSLNE_WZORCE

    ustawienia_portalu = [*DOMYSLNE_WZORCE['zdalna_nie'], 'cotygodniowy zjazd']
    monkeypatch.setattr(ustawienia, 'WZORCE_PORTALI', {'portal': {'zdalna_nie': ustawienia_portalu}})
    oferta = {'opis': 'Fully remote. Cotygodniowy zjazd.'}
    assert tryb_pracy.ocen(oferta, {})['werdykt'] == 'pasuje'
    assert tryb_pracy.ocen({**oferta, 'zrodlo': 'czujka:portal'}, {})['werdykt'] == 'niepewne'


@pytest.mark.parametrize('pole,wartosci,opis', [
    ('sygnaly_biurowe', ['centrum operacyjne'], 'Fully remote. Spotkanie: centrum operacyjne.'),
    ('sygnaly_hybrydy', ['tryb wahadłowy'], 'Fully remote. Tryb wahadłowy.'),
    ('wzmianka_zdalnosci', ['telework'], 'Fully remote. No telework.'),
])
def test_wlasne_wzorce_zrodla_dzialaja_tez_u_agenta(monkeypatch, pole, wartosci, opis):
    from odsiew import ustawienia, tryb_pracy

    monkeypatch.setattr(ustawienia, 'WZORCE_PORTALI', {'portal': {pole: wartosci}})
    url = 'https://alfa.example/role'
    oferta = {'url': url, 'zrodlo': 'czujka:portal'}
    assert tryb_pracy.ocen({'opis': opis}, {})['werdykt'] == 'pasuje'
    assert tryb_pracy.ocen({**oferta, 'opis': opis}, {})['werdykt'] == 'niepewne'
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}
    wynik = tryb_pracy.z_dowodow(tryb_pracy.ocen(oferta, {}), dane, lambda _: opis, oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')


@pytest.mark.parametrize('sygnal', [
    'Our offices are in Warsaw.',
    '1 day a week.',
    '1day.',
    '4 dniach.',
    'Once per month.',
    'Visitors must check in.',
    'Located in Warsaw.',
    'Jesteśmy zlokalizowani w Warszawie.',
    'Headquarter moved.',
])
def test_dodatkowe_formy_rodzin_sygnalow(sygnal):
    test_sygnal_biurowy_blokuje_pewna_zdalnosc_lokalnie_i_u_agenta('Fully remote', sygnal)


@pytest.mark.parametrize('tryby,cytat,sygnal,werdykt', [
    (['hybrydowa'], 'Praca hybrydowa', 'Nasze biuro jest zlokalizowane w Warszawie.', 'niepewne'),
    (['stacjonarna'], 'Praca stacjonarna', 'Nasze biuro jest zlokalizowane w Warszawie.', 'niepewne'),
    (['hybrydowa'], 'Praca hybrydowa', 'Our offices are in Warsaw.', 'niepewne'),
    (['hybrydowa'], 'Praca hybrydowa', 'The office is based in Warsaw.', 'niepewne'),
    (['hybrydowa'], 'Praca hybrydowa', 'Nasze biuro w Warszawie.', 'niepewne'),
    (['hybrydowa'], 'Praca hybrydowa', 'Pracujemy przy ul. Prostej 1.', 'niepewne'),
    (['stacjonarna'], 'Praca stacjonarna', 'Nasza siedziba mieści się w Warszawie.', 'niepewne'),
    (['hybrydowa'], 'Praca hybrydowa', 'Biuro: Wieliczka.', 'niepewne'),
    (['hybrydowa', 'stacjonarna'], 'Praca stacjonarna', 'Model hybrydowy.', 'niepewne'),
    (['stacjonarna'], 'Praca stacjonarna', 'Model hybrydowy.', 'niepewne'),
    (['hybrydowa'], 'Praca hybrydowa', 'Stacjonarnie 2 dni.', 'niepewne'),
    (['hybrydowa'], 'Hybrid work', 'Hybrid work is not possible.', 'niepewne'),
    (['stacjonarna'], 'On-site role', 'On-site is not possible.', 'niepewne'),
    (['hybrydowa'], 'Hybrid work', 'Hybrid work is not possible.', 'nie_pasuje'),
])
def test_przeciw_dla_trybow_z_dojazdem(tryby, cytat, sygnal, werdykt):
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'url': 'https://alfa.example/role'}
    opis = sygnal if werdykt == 'nie_pasuje' else f'{cytat}. {sygnal}'
    p = {'preferencje': {'tryb_pracy': tryby, 'miasto_pracy': 'Kraków'}}
    lokalny = ocen({**oferta, 'opis': opis, 'Location': 'Kraków'}, p)
    assert lokalny['werdykt'] == werdykt
    dane = {'tryby': [tryby[0]], 'cytat': cytat, 'zrodlo': oferta['url'], 'pewnosc': 'wysoka',
            'miasta': ['Kraków'], 'cytat_miejsca': 'Miejsce pracy: Kraków'}
    wynik = z_dowodow(ocen(oferta, p), dane, lambda _: opis + '\nMiejsce pracy: Kraków', oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')


@pytest.mark.parametrize(('tryby', 'tryby_agenta', 'cytat', 'opis'), [
    (['zdalna', 'stacjonarna'], ['stacjonarna'], 'On-site role',
     'On-site role. Remote work is not possible.'),
    (['zdalna'], ['zdalna', 'stacjonarna'], 'Praca stacjonarna lub zdalnie; model hybrydowy',
     'Praca stacjonarna lub zdalnie; model hybrydowy.'),
    (['hybrydowa'], ['hybrydowa'], 'Praca hybrydowa', 'Praca hybrydowa. Nasze biuro pracuje w Warszawie.'),
    (['hybrydowa'], ['hybrydowa'], 'Praca hybrydowa', 'Praca hybrydowa. Our office operates in Warsaw.'),
])
def test_sprzeczny_sygnal_nie_pozwala_potwierdzic_trybu(tryby, tryby_agenta, cytat, opis):
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'url': 'https://alfa.example/role', 'Location': 'Kraków'}
    p = {'preferencje': {'tryb_pracy': tryby, 'miasto_pracy': 'Kraków'}}
    lokalny = ocen({**oferta, 'opis': opis}, p)
    assert (lokalny['werdykt'], lokalny['pewnosc']) == ('niepewne', 'niska')

    dane = {'tryby': tryby_agenta, 'cytat': cytat, 'zrodlo': oferta['url'], 'pewnosc': 'wysoka',
            'miasta': ['Kraków'], 'cytat_miejsca': 'Miejsce pracy: Kraków'}
    wynik = z_dowodow(ocen(oferta, p), dane, lambda _: opis + '\nMiejsce pracy: Kraków', oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')


def test_przeczenie_trybu_z_profilu_w_innym_zrodle_blokuje_potwierdzenie_agenta():
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = 'Remote work is not possible.'
    oferta = {'url': 'https://alfa.example/role', 'opis': opis}
    p = {'preferencje': {'tryb_pracy': ['zdalna', 'stacjonarna'], 'miasto_pracy': 'Kraków'}}
    dane = {'tryby': ['stacjonarna'], 'cytat': 'On-site role', 'zrodlo': oferta['url'], 'pewnosc': 'wysoka',
            'miasta': ['Kraków'], 'cytat_miejsca': 'Miejsce pracy: Kraków'}

    wynik = z_dowodow(ocen(oferta, p), dane, lambda _: 'On-site role. Miejsce pracy: Kraków.', oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')
    assert wynik['dowod_oferty'] == {'cytat': opis, 'zrodlo': oferta['url']}


@pytest.mark.parametrize('adres', [
    'Our Warsaw office hosts this role.',
    'Our Kraków office hosts this role.',
    'Warsaw office hosts this role.',
    'Kraków office hosts this role.',
    'New York office hosts this role.',
])
def test_miasto_przed_nazwa_biura_jest_dowodem_lokalizacji(adres):
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'url': 'https://alfa.example/role'}
    profil = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków'}}
    opis = f'Praca hybrydowa.\nMiejsce pracy: Kraków\n{adres}'
    oczekiwany = ('pasuje', 'wysoka') if 'Kraków' in adres else ('niepewne', 'niska')
    lokalny = ocen({**oferta, 'opis': opis}, profil)
    assert (lokalny['werdykt'], lokalny['pewnosc']) == oczekiwany
    dane = {'tryby': ['hybrydowa'], 'cytat': 'Praca hybrydowa', 'zrodlo': oferta['url'],
            'pewnosc': 'wysoka', 'miasta': ['Kraków'], 'cytat_miejsca': 'Miejsce pracy: Kraków'}
    agent = z_dowodow(ocen(oferta, profil), dane, lambda _: opis, oferta=oferta)
    assert (agent['werdykt'], agent['pewnosc']) == oczekiwany
    if oczekiwany[0] == 'niepewne':
        assert agent['dowod_oferty']['cytat'] == adres


def test_alternatywa_sposobu_szkolenia_nie_jest_alternatywa_trybu_pracy():
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = 'Praca stacjonarna, szkolenia u klienta lub zdalnie.'
    oferta = {'url': 'https://alfa.example/role'}
    assert ocen({**oferta, 'opis': opis}, {})['werdykt'] == 'nie_pasuje'
    dane = {'tryby': ['zdalna', 'stacjonarna'], 'cytat': opis, 'zrodlo': oferta['url'], 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: opis, oferta=oferta)
    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')


@pytest.mark.parametrize(('strona', 'werdykt', 'jest_html'), [
    ('# Analityk AI\nAplikuj już dziś.\n# Programista\nFully remote', 'niepewne', False),
    ('# Analityk AI\nFully remote\n# Programista\nAplikuj już dziś.', 'pasuje', False),
    ('**Programista**\nFully remote', 'niepewne', False),
    ('**Analityk AI**\nAplikuj już dziś.\n**Programista**\nFully remote', 'niepewne', False),
    ('**Analityk AI**\nFully remote\n**Programista**\nAplikuj już dziś.', 'pasuje', False),
    ('<h2>Programista</h2><p>Fully remote</p>', 'niepewne', True),
    ('<h2>Analityk AI</h2><p>Aplikuj</p><h3>Programista</h3><p>Fully remote</p>', 'niepewne', True),
    ('<h2>Analityk AI</h2><p>Fully remote</p><h3>Programista</h3><p>Aplikuj</p>', 'pasuje', True),
    ('# Programista\nFully remote', 'niepewne', False),
    ('Programista\n===========\nFully remote', 'niepewne', False),
    ('Analityk AI\n===========\nAplikuj już dziś.\nProgramista\n-----------\nFully remote', 'niepewne', False),
    ('Analityk AI\n===========\nFully remote\nProgramista\n-----------\nAplikuj już dziś.', 'pasuje', False),
    ('# Analityk AI\nAplikuj już dziś.\nProgramista\n-----------\nFully remote', 'niepewne', False),
])
def test_url_oferty_nie_potwierdza_cytatu_spod_naglowka_innej_roli(strona, werdykt, jest_html):
    from automat.narzedzia.czytaj_strone import tekst_ze_strony
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': 'https://alfa.example/role'}
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': oferta['Job URL'], 'pewnosc': 'wysoka'}
    if jest_html:
        _, strona = tekst_ze_strony(strona, zachowaj_naglowki=True)
    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: strona, oferta=oferta)
    assert wynik['werdykt'] == werdykt
    assert wynik['agent']


@pytest.mark.parametrize('cytat', [
    'Praca hybrydowa (2 dni zdalnie, 3 w biurze).',
    'Praca hybrydowa, częściowo zdalnie.',
    'Hybrid work model: remote with 2 office days per week.',
])
@pytest.mark.parametrize('druga_deklaracja', ['', 'Fully remote.', 'Praca stacjonarna.'])
def test_zdalnosc_w_opisie_hybrydy(cytat, druga_deklaracja):
    from odsiew.tryb_pracy import ocen, z_dowodow

    opis = f'{cytat}\n{druga_deklaracja}\nMiejsce pracy: Kraków'
    oferta = {'url': 'https://alfa.example/role', 'opis': opis, 'Location': 'Kraków'}
    dane = {'tryby': ['hybrydowa'], 'cytat': cytat, 'zrodlo': oferta['url'], 'pewnosc': 'wysoka',
            'miasta': ['Kraków'], 'cytat_miejsca': 'Miejsce pracy: Kraków'}
    profil = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków'}}
    lokalny = ocen(oferta, profil)
    agent = z_dowodow(ocen({}, profil), dane, lambda _: opis, oferta=oferta)
    oczekiwany = ('niepewne', 'niska') if druga_deklaracja else ('pasuje', 'wysoka')
    assert (lokalny['werdykt'], lokalny['pewnosc']) == oczekiwany
    assert (agent['werdykt'], agent['pewnosc']) == oczekiwany

    zdalna = ocen(oferta, {})
    zdalna_agent = z_dowodow(ocen({}, {}), dane, lambda _: opis, oferta=oferta)
    assert zdalna['werdykt'] in {'nie_pasuje', 'niepewne'}
    assert zdalna_agent['werdykt'] in {'nie_pasuje', 'niepewne'}


@pytest.mark.parametrize(('fragment', 'werdykt'), [
    ('<p><strong>Programista</strong> <a href="#">aplikuj</a></p><p>Fully remote</p>', 'niepewne'),
    ('<ul><li><strong>Programista</strong> Fully remote</li></ul>', 'niepewne'),
    ('<p><strong>Programista:</strong> Fully remote</p>', 'niepewne'),
    ('<p>Programista</p><p>Fully remote</p>', 'niepewne'),
    ('<div><strong>Programista</strong>Fully remote</div>', 'niepewne'),
    ('<p>PROGRAMISTA — aplikuj</p><p>Fully remote</p>', 'niepewne'),
    ('<p>Stanowisko: Programista</p><p>Fully remote</p>', 'niepewne'),
    ('<p>Inne oferty: Programista</p><p>Fully remote</p>', 'niepewne'),
    ('<p>Stanowisko: Programista — Fully remote</p>', 'niepewne'),
    ('<p>Stanowisko: ProgramistaTester</p><p>Fully remote</p>', 'pasuje'),
    ('<p><strong>Projektant:</strong> Fully remote</p>', 'niepewne'),
    ('<table><tr><th>Projektant</th></tr></table><p>Fully remote</p>', 'niepewne'),
    ('<p><span style="font-weight:bolder">Projektant</span></p><p>Fully remote</p>', 'niepewne'),
    ('<p>Fully remote</p><p>Programista</p>', 'pasuje'),
    ('<p>Fully remote</p><p>Programista — aplikuj</p>', 'pasuje'),
])
def test_agent_wiaze_cytat_z_rola_przez_tytuly_z_magazynu(monkeypatch, tmp_path, fragment, werdykt):
    import json
    from types import SimpleNamespace

    from automat.magazyn_sqlite import MagazynSqlite
    from automat.narzedzia import czytaj_strone
    from odsiew import tryb_agent, ustawienia as ust
    from odsiew.tryb_pracy import rozstrzygnij

    kon = SimpleNamespace(dane={'magazyn': 'sqlite', 'sqlite': {'plik': str(tmp_path / 'oferty.db')}},
                          tabele=[625, 624])
    magazyn = MagazynSqlite(kon)
    try:
        magazyn.wstaw(624, [{'tytul': 'Programista', 'url': 'https://alfa.example/inna-oferta'}])
    finally:
        magazyn.zamknij()
    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    html = '<h1>Analityk AI</h1><p>Aplikuj</p>' + fragment
    odpowiedz = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}
    monkeypatch.setattr(ust, 'KON', kon)
    monkeypatch.setattr(ust, 'OPISY', {})
    monkeypatch.setattr(czytaj_strone, 'pobierz', {url: html}.__getitem__)
    monkeypatch.setitem(ust.brama_modelu.USTAWIENIA, 'limit_agentow_3b', 1)
    monkeypatch.setattr(ust.brama_modelu, 'uruchom_agenta', lambda *a, **k: json.dumps(odpowiedz))

    wynik = rozstrzygnij(oferta, {}, tryb_agent.AgentTrybu())

    assert (wynik['werdykt'], wynik['pewnosc']) == (werdykt, 'niska' if werdykt == 'niepewne' else 'wysoka')
    if werdykt == 'niepewne':
        assert 'dowod_agenta' not in wynik
        assert wynik['cytat'] != odpowiedz['cytat']


@pytest.mark.parametrize(('strona', 'werdykt'), [
    ('Aplikuj\nFully remote\nProgramista', 'niepewne'),
    ('Analityk AI\nAplikuj\n- [Programista](/inna) Fully remote', 'niepewne'),
    ('Programista\nAplikuj\nAnalityk AI\nFully remote', 'pasuje'),
])
def test_agent_wymaga_jednoznacznej_sekcji_na_stronie_bez_naglowkow(strona, werdykt):
    from odsiew.tryb_pracy import ocen, z_dowodow

    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}

    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: strona, oferta=oferta, inne_tytuly={'programista'})

    assert (wynik['werdykt'], wynik['pewnosc']) == (werdykt, 'niska' if werdykt == 'niepewne' else 'wysoka')


def test_agent_weryfikuje_naglowki_z_renderowanego_html(monkeypatch):
    import io
    import json

    from automat.narzedzia import czytaj_strone
    from odsiew import tryb_agent, ustawienia as ust
    from odsiew.tryb_pracy import ocen, z_dowodow

    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    odpowiedz = {'results': [{
        'success': True,
        'markdown': {'raw_markdown': '# Analityk AI\nAplikuj\nProjektant\nFully remote'},
        'html': '<h1>Analityk AI</h1><p>Aplikuj</p><p><strong>Projektant:</strong> Fully remote</p>',
    }]}
    monkeypatch.setattr(ust, 'OPISY', {'crawl4ai_url': 'https://crawl.example/crawl'})
    monkeypatch.setattr(czytaj_strone.urllib.request, 'urlopen',
                        lambda *a, **k: io.BytesIO(json.dumps(odpowiedz).encode()))
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}

    wynik = z_dowodow(ocen(oferta, {}), dane, tryb_agent._pobierz, oferta=oferta)

    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')
    assert 'dowod_agenta' not in wynik


@pytest.mark.parametrize('znacznik', ['br', 'div', 'span', 'p'])
@pytest.mark.parametrize('w_sekcji_roli', [True, False])
def test_agent_zachowuje_sekcje_po_odczytaniu_encji_html(monkeypatch, znacznik, w_sekcji_roli):
    from automat.narzedzia import czytaj_strone
    from odsiew import tryb_agent, ustawienia as ust
    from odsiew.tryb_pracy import ocen, z_dowodow

    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}
    naglowek = '<h2>Programista</h2>'
    cytat = '<p>Fully remote</p>'
    fragment = cytat + naglowek if w_sekcji_roli else naglowek + cytat
    monkeypatch.setattr(ust, 'OPISY', {})

    wyniki = []
    for encja in ('', f'&lt;{znacznik}&gt;'):
        html = f'<p>Kariera w Alfa</p><h1>Analityk AI</h1><p>Aplikuj. Znasz {encja}?</p>{fragment}'
        monkeypatch.setattr(czytaj_strone, 'pobierz', {url: html}.__getitem__)
        strona = tryb_agent._pobierz(url)
        assert [wiersz for wiersz in strona.splitlines() if wiersz.startswith('#')] == [
            '# Analityk AI', '## Programista',
        ]
        if encja:
            assert f'<{znacznik}>' in strona
        wyniki.append(z_dowodow(ocen(oferta, {}), dane, tryb_agent._pobierz, oferta=oferta,
                                inne_tytuly={'programista'}))

    oczekiwany = ('pasuje', 'wysoka') if w_sekcji_roli else ('niepewne', 'niska')
    assert [(wynik['werdykt'], wynik['pewnosc']) for wynik in wyniki] == [oczekiwany, oczekiwany]
    if w_sekcji_roli:
        assert all(wynik['cytat'] == dane['cytat'] for wynik in wyniki)
    else:
        assert all('dowod_agenta' not in wynik for wynik in wyniki)


def test_agent_czyta_setext_z_doslownymi_znacznikami():
    from odsiew.tryb_pracy import ocen, z_dowodow

    url = 'https://alfa.example/oferta'
    oferta = {'Job Title': 'Analityk AI', 'Company': 'Alfa', 'Job URL': url}
    dane = {'tryby': ['zdalna'], 'cytat': 'Fully remote', 'zrodlo': url, 'pewnosc': 'wysoka'}
    strona = 'Analityk AI\n===\nAplikuj <b>teraz</b>\n\nProgramista\n---\nFully remote'

    wynik = z_dowodow(ocen(oferta, {}), dane, lambda _: strona, oferta=oferta,
                      inne_tytuly={'programista'})

    assert (wynik['werdykt'], wynik['pewnosc']) == ('niepewne', 'niska')
    assert 'dowod_agenta' not in wynik


def _oferty_cv_match_142():
    import json

    plik = Path(__file__).with_name('fixtures') / 'tryb-pracy-cv-match-142.json'
    return json.loads(plik.read_text(encoding='utf-8'))


@pytest.mark.parametrize('oferta', _oferty_cv_match_142(), ids=lambda o: str(o['id']))
def test_zdalne_oferty_z_grudniowego_pomiaru(oferta):
    from odsiew.tryb_pracy import ocen

    wynik = ocen(oferta, {})
    assert wynik['werdykt'] != 'nie_pasuje'
    assert wynik['werdykt'] == 'pasuje'
    assert ocen({**oferta, 'lokalizacja': ''}, {})['werdykt'] == 'pasuje'


@pytest.mark.parametrize('opis,werdykt', [
    ('Tryb pracy: zdalnie, biuro: Warszawa', 'pasuje'),
    ('Start: od zaraz Tryb pracy: zdalna Required skills Office 365', 'pasuje'),
    ('Work mode: Remote, office in Warsaw', 'pasuje'),
    ('Praca zdalna', 'pasuje'),
    ('Location: Remote Employment Type: Full-Time', 'pasuje'),
    ('Praca zdalna jest niedostępna.', 'nie_pasuje'),
    ('Tryb pracy: zdalnie\nPraca stacjonarna.', 'niepewne'),
    ('Work mode: Remote\nOffice attendance required on Fridays.', 'niepewne'),
    ('Programujemy rozwiązania AI. Office location: Warszawa, ul. Prosta 1.', 'niepewne'),
    ('Programujemy rozwiązania AI. Administratorem danych jest firma z siedzibą przy ul. Prostej.', 'niepewne'),
    ('Programujemy rozwiązania AI. Similar offers Praca stacjonarna', 'niepewne'),
    ('Programujemy rozwiązania AI. Recommended Fully remote', 'niepewne'),
    ('Programujemy rozwiązania AI. ADVERTISEMENT Praca stacjonarna', 'niepewne'),
    ('Wyszukiwanie hybrydowe i modele hybrydowe.', 'niepewne'),
    ('Search uses hybrid search with embeddings.', 'niepewne'),
    ('Fully remote. We build hybrid search tools.', 'pasuje'),
    ('Mamy biuro w Warszawie.', 'niepewne'),
    ('Travel for customer work and on-site deployments.', 'niepewne'),
    ('Work mode: Remote\nTravel for customer work and on-site deployments.', 'pasuje'),
    ('Office location: Warszawa, ul. Prosta 1.\nTryb pracy: zdalnie', 'pasuje'),
    ('Fully remote. Recommended qualifications include office software.', 'niepewne'),
    ('Praca stacjonarna.', 'nie_pasuje'),
])
def test_etykiety_otoczka_i_jednoznaczny_dowod(opis, werdykt):
    from odsiew.tryb_pracy import ocen

    assert ocen({'opis': opis}, {})['werdykt'] == werdykt


@pytest.mark.parametrize('metadane', [
    {'lokalizacja': 'Poland (remote)'},
    {'Work Mode': 'Remote'},
    {'work_mode': 'Praca zdalna'},
    {'work_mode': 'Praca hybrydowa, Praca zdalna'},
])
def test_zdalne_metadane_sa_dowodem_i_wykrywaja_sprzecznosc(metadane):
    from odsiew.tryb_pracy import ocen

    oferta = {'zrodlo': 'czujka:justjoin', **metadane}
    assert ocen(oferta, {})['werdykt'] == 'pasuje'
    wynik = ocen({**oferta, 'opis': 'Praca stacjonarna.'}, {})
    assert (wynik['werdykt'], wynik['sprzecznosc']) == ('niepewne', True)


@pytest.mark.parametrize('portal', ['justjoin', 'rocketjobs', 'nofluffjobs', 'pracuj', 'linkedin'])
def test_samodzielne_pole_remote_na_stronie_i_nawigacja(portal):
    from odsiew.tryb_pracy import ocen

    oferta = {'zrodlo': f'czujka:{portal}',
              'opis': '<nav>Praca stacjonarna</nav><div>Remote</div><footer>Praca stacjonarna</footer>'}
    assert ocen(oferta, {})['werdykt'] == 'pasuje'


def test_pakiet_odsiewu_zachowuje_podzial_wierszy_dla_oceny_trybu():
    from odsiew.opisy import pakiet
    from odsiew.tryb_pracy import ocen

    wiersz = {'id': 42, 'Job Description': 'Tryb pracy: zdalnie\nPraca stacjonarna.'}
    wynik = ocen(pakiet(wiersz), {})
    assert (wynik['werdykt'], wynik['sprzecznosc']) == ('niepewne', True)


def test_agent_widzi_sprzecznosc_z_metadanymi_zrodla():
    from odsiew.tryb_pracy import ocen, z_dowodow

    oferta = {'url': 'https://alfa.example/role', '_zrodlo': 'czujka:justjoin',
              'lokalizacja': 'Poland (remote)', 'opis': 'Mamy biuro w Warszawie.'}
    cytat = 'Praca stacjonarna.'
    dane = {'cytat': cytat, 'zrodlo': oferta['url'], 'tryby': ['stacjonarna'], 'pewnosc': 'wysoka'}
    wynik = z_dowodow(ocen({}, {}), dane, lambda _: cytat, oferta=oferta)
    assert (wynik['werdykt'], wynik['sprzecznosc']) == ('niepewne', True)
    assert wynik['dowod_oferty']['cytat'] == oferta['lokalizacja']


def test_pobierz_dowod_wysyla_token_z_pliku(monkeypatch, tmp_path):
    import io
    import urllib.request

    from odsiew import tryb_agent, ustawienia as ust

    plik = tmp_path / 'crawl4ai'
    plik.write_text('CRAWL4AI_TOKEN=testowy-token==\n')
    endpoint = 'https://crawl.example/crawl'
    monkeypatch.setattr(ust, 'OPISY', {
        'crawl4ai_url': endpoint, 'crawl4ai_klucz': f'plik:{plik}',
    })

    def odpowiedz(req, *, timeout):
        assert req.full_url == endpoint
        assert req.get_header('Authorization') == 'Bearer testowy-token=='
        return io.BytesIO(b'{"results":[{"success":true,"html":"<h1>Oferta</h1><p>Praca zdalna.</p>"}]}')

    monkeypatch.setattr(urllib.request, 'urlopen', odpowiedz)
    assert 'Praca zdalna.' in tryb_agent._pobierz('https://kariera.example/oferta')


@pytest.mark.parametrize('kod', [401, 403])
def test_czytnik_loguje_odmowe_crawl4ai_przed_pobraniem(monkeypatch, caplog, kod):
    from urllib.error import HTTPError

    from automat import slad
    from automat.narzedzia import czytaj_strone

    strona = 'https://kariera.example/oferta'

    def odmowa(req, *, timeout):
        raise HTTPError(req.full_url, kod, 'Odmowa', {}, None)

    def zwykle_pobranie(url):
        assert any(f'HTTP {kod}' in wpis.message and url in wpis.message for wpis in caplog.records)
        return '<h1>Oferta</h1>'

    monkeypatch.setattr(czytaj_strone.urllib.request, 'urlopen', odmowa)
    monkeypatch.setattr(czytaj_strone, 'pobierz', zwykle_pobranie)
    slady = []
    with slad.bieg('odsiew', eksportuj=lambda *args: slady.append(args)), slad.oferta(7, 1, 'Studio'):
        wynik = czytaj_strone.czytaj(strona, 'https://crawl.example/crawl', 'testowy-token')
    assert wynik['status'] == 'ok'
    assert 'Oferta' in wynik['markdown']
    [(_, _, _, [wezel])] = slady
    assert wezel.wyjscie['adres'] == strona
    assert wezel.wyjscie['Crawl4AI']['kod'] == kod
    assert wezel.wyjscie['droga'] == 'zwykłe pobranie'
    assert wezel.wyjscie['treść'] == wynik['markdown']
    assert wezel.wyjscie['długość'] == len(wynik['markdown'])
