import json
import re
from collections import Counter
from pathlib import Path

import pytest

from odsiew import ustawienia as ust
from odsiew.tryb_pracy import ocen
from odsiew.wzorce import DOMYSLNE_PROGI, DOMYSLNE_WZORCE


@pytest.fixture(autouse=True)
def wzorce_domyslne(monkeypatch):
    monkeypatch.setattr(ust, 'WZORCE', DOMYSLNE_WZORCE)
    monkeypatch.setattr(ust, 'WZORCE_PORTALI', {})
    monkeypatch.setattr(ust, 'OKNO_ALTERNATYWY', DOMYSLNE_PROGI['okno_alternatywy_znakow'])


def _profil(tryb):
    return {'preferencje': {'tryb_pracy': tryb}}


def bez_etykiet(opis):
    return re.sub(
        r'\b(Senior|Mid|Junior|Expert|Manager|Lead|C-level|Staż|Praktykant)\s+'
        r'(?:Remote|Zdalnie|Hybrid|Hybrydowo|Office|On-?site|Stacjonarnie)\b|'
        r'\b(?:Tryb pracy|Work model):\s*(?:home office work|full office work|hybrid work|'
        r'praca \w+|zdalnie|hybrydowo|onsite)|'
        r'Praca w pełni zdalna: (?:tak|nie)|Location: Remote',
        '', opis, flags=re.I,
    )


@pytest.mark.parametrize('z_etykietami', [True, False])
def test_macierz_trybu(z_etykietami):
    dane = json.loads((Path(__file__).parent / 'fixtures' / 'tryb-pracy-97.json').read_text())
    assert Counter(o['klasa'] for o in dane) == {'ZDALNA': 37, 'HYBRYDA': 30, 'STACJONARNA': 30}
    wyniki = Counter()
    for o in dane:
        opis = o['opis']
        if not z_etykietami:
            opis = bez_etykiet(opis)
        for tryb in ('zdalna', 'hybrydowa'):
            wynik = ocen({'opis': opis, 'zrodlo': o['portal']}, _profil(tryb))
            wyniki[tryb, o['klasa'], wynik['werdykt']] += 1
    assert wyniki['zdalna', 'ZDALNA', 'nie_pasuje'] == 0
    assert wyniki['hybrydowa', 'HYBRYDA', 'nie_pasuje'] == 0
    if z_etykietami:
        assert wyniki['zdalna', 'ZDALNA', 'pasuje'] == 37
        assert wyniki['hybrydowa', 'HYBRYDA', 'pasuje'] >= 29
        for tryb, klasy in (('zdalna', ('HYBRYDA', 'STACJONARNA')), ('hybrydowa', ('ZDALNA', 'STACJONARNA'))):
            assert [wyniki[tryb, klasa, 'pasuje'] for klasa in klasy] == [0, 0]


@pytest.mark.parametrize('oferta,tryb,werdykt,cytat', [
    ({'work_mode': 'Hybrid'}, 'hybrydowa', 'pasuje', 'Hybrid'),
    ({'work_mode': 'Praca hybrydowa (2 dni w tyg. stacjonarnie)'}, 'hybrydowa',
     'pasuje', 'Praca hybrydowa (2 dni w tyg. stacjonarnie)'),
    ({'url': 'https://www.linkedin.com/jobs/view/123', 'lokalizacja': 'Poland (remote)'},
     'zdalna', 'pasuje', 'Poland (remote)'),
    ({'work_mode': 'hybrydowo, 2 dni w biurze', 'opis': 'This role is fully remote.'}, 'zdalna',
     'pasuje', 'This role is fully remote'),
    ({'Work Mode': 'Office'}, 'stacjonarna', 'pasuje', 'Office'),
    ({'zrodlo': 'czujka:n8n_zlecenia', 'lokalizacja': 'Remote'}, 'zdalna', 'niepewne', ''),
    ({'zrodlo': 'czujka:justjoin', 'lokalizacja': 'Remote'}, 'zdalna', 'pasuje', 'Remote'),
    ({'opis': 'Work mode: Hybrid'}, 'hybrydowa', 'pasuje', 'Work mode: Hybrid'),
    ({'opis': 'Tryb pracy: full office work Praca w pełni zdalna: nie'}, 'stacjonarna',
     'pasuje', 'Tryb pracy: full office work'),
    ({'opis': 'Tryb pracy: hybrid work Praca w pełni zdalna: tak'}, 'hybrydowa',
     'niepewne', 'Tryb pracy: hybrid work'),
    ({'opis': 'REKLAMA: RocketJobs poleca Praca stacjonarna Opis stanowiska Fully remote.'},
     'zdalna', 'pasuje', 'Fully remote'),
    ({'opis': 'Recommended reading for engineers. Fully remote.'}, 'zdalna', 'pasuje', 'Fully remote'),
    ({'opis': 'Required skills Remote work Start: od zaraz'}, 'zdalna', 'niepewne', ''),
    ({'opis': 'Office location: Location: Remote'}, 'zdalna', 'niepewne', ''),
    ({'opis': 'Home Office Stipend. Hybrid search. MS Office.'}, 'hybrydowa', 'niepewne', ''),
    ({'opis': 'This is a remote role.'}, 'zdalna', 'pasuje', 'remote role'),
    ({'opis': 'You will work from office.'}, 'stacjonarna', 'pasuje', 'work from office'),
    ({'opis': 'Three days a month.'}, 'hybrydowa', 'pasuje', 'Three days a month'),
    ({'opis': '2 dni w tygodniu.'}, 'hybrydowa', 'pasuje', '2 dni w tygodniu'),
    *[({'opis': 'Praca w pełni zdalna z całej Polski, hybrydowa albo z biura — Ty wybierasz.'},
       tryb, 'pasuje', '') for tryb in ('zdalna', 'hybrydowa', 'stacjonarna')],
    *[({'opis': 'Wrocław hybrid or Remote (depending on location).'}, tryb, 'pasuje', '')
      for tryb in ('zdalna', 'hybrydowa')],
])
def test_dowod_trybu(oferta, tryb, werdykt, cytat):
    wynik = ocen(oferta, _profil(tryb))
    assert wynik['werdykt'] == werdykt
    assert cytat.casefold() in wynik['cytat'].casefold()


@pytest.mark.parametrize('oferta', [
    {'work_mode': 'Hybrid', 'opis': 'Praca hybrydowa. Praca stacjonarna.'},
    {'work_mode': 'Hybrid', 'opis': 'Work mode: Office'},
    {'work_mode': 'Office', 'zrodlo': 'czujka:justjoin', 'lokalizacja': 'Remote'},
])
def test_sprzeczne_dowody_trybu(oferta):
    wynik = ocen(oferta, _profil('hybrydowa'))
    assert wynik['werdykt'] == 'niepewne'
    assert wynik['sprzecznosc'] is True
    assert ' / ' in wynik['cytat']


Z, H, S = 'zdalna', 'hybrydowa', 'stacjonarna'


@pytest.mark.parametrize('opis,tryb,werdykt', [
    # Pole trybu przed opisem: osobny wiersz, pole z etykietą, chip szablonu bez słowa poziomu.
    ('Acme Full-time B2B Remote Job description We build tools.', Z, 'pasuje'),
    ('Acme\nRemote\nJob description\nWe build tools.', Z, 'pasuje'),
    ('Acme\nWork mode: Hybrid\nJob description\nWe build tools.', H, 'pasuje'),
    ('Acme Work mode: Hybrid Job description We build tools.', H, 'pasuje'),
    ('Acme Work mode: Hybrid Job description We build tools.', Z, 'nie_pasuje'),
    ('Acme Mid Hybrid 3 onsite / 2 remote Job description We build tools.', H, 'pasuje'),
    ('Acme Mid Hybrydowo 3 dni z biura, 2 dni zdalnie Opis stanowiska Budujemy narzędzia.', Z, 'nie_pasuje'),
    ('Acme Senior Office 4 488 - 5 611 EUR Job description We build tools.', S, 'pasuje'),
    ('Hybrid Cloud Architect Acme Job description We build tools.', Z, 'niepewne'),
    ('Senior Hybrid Cloud Architect Acme Job description We build tools.', Z, 'niepewne'),
    *[(f'{pole}: {wartosc}', tryb, 'pasuje') for pole in ('Work arrangement', 'Work mode', 'Workplace type', 'Tryb pracy')
      for wartosc, tryb in (('Remote', Z), ('Hybrid', H), ('Office', S))],
    ('Work arrangement: Hybrid', Z, 'nie_pasuje'),
    *[(f'Acme\n{chip}\nADVERTISEMENT Work mode: Remote\nJob description\nWe build tools.', tryb, 'pasuje')
      for chip, tryb in (('Remote', Z), ('Hybrid', H), ('Office', S), ('On-site', S))],
    *[('Work mode: On-site or Remote (depending on location)', tryb, 'pasuje') for tryb in (Z, S)],
    *[('Tryb pracy: hybrydowo z możliwością pracy zdalnej', tryb, 'pasuje') for tryb in (Z, H)],
    *[('Analityk | AI | Alfa | Remote or Hybrid | No Fluff Jobs. Budujemy narzędzia.', tryb, 'pasuje')
      for tryb in (Z, H)],
    *[(f'{marker} Work mode: Office Job description We build tools.', S, 'niepewne')
      for marker in ('ADVERTISEMENT', 'Recommended', 'REKLAMA: RocketJobs poleca')],
    ('Job description We build tools. ADVERTISEMENT Work mode: Office Responsibilities This role is fully remote.',
     Z, 'pasuje'),
    ('Job description We build tools. Required skills Work mode: Office Responsibilities This role is fully remote.',
     Z, 'pasuje'),
    ('Job description We build tools. Required skills\nWork mode: Office\nResponsibilities\nWe build tools.',
     S, 'niepewne'),
    ('Job description We build tools.\nPrivacy Policy\nWork mode: Office', S, 'niepewne'),
    ('We send Similar offers to clients and this role is fully remote.', Z, 'pasuje'),
    ('Similar offers are elsewhere on the site. This role is fully remote.', Z, 'pasuje'),
    ('Recommended certifications include basic SQL. This role is fully remote.', Z, 'pasuje'),
    ('Required skills Office basics. Work mode: Hybrid', H, 'niepewne'),
    ('We build a data controller and this role is fully remote.', Z, 'pasuje'),
    ('We work in a hybrid model.', H, 'pasuje'),
    ('We design Hybrid Work tooling.', Z, 'niepewne'),
    ('We support hybrid work models for customers.', Z, 'niepewne'),
    ('We support hybrid work models for customers and this role is fully remote.', Z, 'pasuje'),
    ('Budujemy AI. REKLAMA: RocketJobs poleca Work mode: Office Responsibilities This role is fully remote.',
     Z, 'pasuje'),
    *[(f'This role is remote or {opcja}.', tryb, 'pasuje')
      for opcja, drugi in (('hybrid', H), ('on-site', S)) for tryb in (Z, drugi)],
    ('Fully remote. Przez 2 dni w tygodniu szkolimy klientów online.', Z, 'pasuje'),
    *[('Model pracy: preferowane 3 dni w tygodniu z biura, dopuszczalna praca w 100% zdalna.',
       tryb, 'pasuje') for tryb in (Z, H)],
    # Pole wymienia kilka trybów do wyboru.
    *[('Tryb pracy: zdalnie, hybrydowo albo stacjonarnie', tryb, 'pasuje') for tryb in (Z, H, S)],
    *[('Work mode: Remote or Hybrid', tryb, 'pasuje') for tryb in (Z, H)],
    ('Work mode: Remote or Hybrid', S, 'nie_pasuje'),
    ('Work mode: Hybrid / Office', Z, 'nie_pasuje'),
    ('Tryb pracy: zdalnie, biuro: Warszawa', H, 'nie_pasuje'),
    # Reklama, nawigacja i sekcje szablonu po obu stronach opisu oraz w jego środku.
    ('ADVERTISEMENT: Recommended by Just Join IT Job description Praca stacjonarna w biurze. '
     'Acme Full-time Senior Remote Job description We build tools.', Z, 'pasuje'),
    ('REKLAMA: RocketJobs poleca Opis stanowiska Praca hybrydowa. Acme Mid Zdalnie 8 000 PLN '
     'Opis stanowiska Budujemy narzędzia. Podobne oferty Acme Stacjonarnie Stacjonarnie', Z, 'pasuje'),
    ('Oferty Stacjonarnie Hybrydowo Praca stacjonarna Opis oferty Budujemy narzędzia AI.', Z, 'niepewne'),
    ('Oferty Stacjonarnie Hybrydowo Praca stacjonarna Opis oferty Praca w pełni zdalna.', Z, 'pasuje'),
    ('Required skills\nPython\nSQL\nResponsibilities\nYou will build tools.\nThis role is fully remote.', Z, 'pasuje'),
    ('Required skills\nRemote work\nOffice\nResponsibilities\nYou will build internal tools for us.', Z, 'niepewne'),
    ('Required skills Python SQL. This role is fully remote.', Z, 'pasuje'),
    ('Acme Senior Remote Job description We build tools. Required skills\nPython\n'
     'Responsibilities\nPraca stacjonarna w biurze przez pięć dni.', Z, 'niepewne'),
    ('Office location\nWarszawa, ul. Prosta 1.\n00-001 Warszawa\n\nThis role is fully remote.', Z, 'pasuje'),
    ('Lokalizacja biura: Warszawa, ul. Prosta 1. Praca w pełni zdalna.', Z, 'pasuje'),
    ('Recommended fully remote setup experience. This role is on-site only.', Z, 'niepewne'),
    ('We build a recommended reading list. Praca stacjonarna.', Z, 'nie_pasuje'),
    ('You will design the data controller service. This role is fully remote.', Z, 'pasuje'),
    ('The data controller is Acme with its registered office in Warsaw. This role is fully remote.', Z, 'pasuje'),
    ('We send similar offers to clients. This role is fully remote.', Z, 'pasuje'),
    ('Our tech stack is modern. This role is fully remote.', Z, 'pasuje'),
    # Deklaracje w treści: odmiany, liczba i zakres dni, kontekst pracy.
    ('Oferujemy pracę w trybie stacjonarnym.', S, 'pasuje'),
    ('Oferujemy pracę w trybie stacjonarnym.', Z, 'nie_pasuje'),
    ('Pracę stacjonarną w siedzibie firmy.', S, 'pasuje'),
    ('Praca w trybie zdalnym.', Z, 'pasuje'),
    ('Oferujemy zdalny tryb pracy.', Z, 'pasuje'),
    ('Praca w trybie hybrydowym.', H, 'pasuje'),
    ('Pracę w systemie hybrydowym.', H, 'pasuje'),
    ('Oferujemy hybrydowy model pracy.', H, 'pasuje'),
    ('Pracujemy 1–3 dni w tygodniu w biurze.', H, 'pasuje'),
    ('Pracujemy 1-3 dni w tygodniu w biurze.', Z, 'nie_pasuje'),
    ('W biurze spotykamy się dwa dni w tygodniu.', H, 'pasuje'),
    ('2-3 days a week in the office.', H, 'pasuje'),
    ('You will be in the office two to three days per week.', H, 'pasuje'),
    ('This means working in-person at least 3 days per week.', H, 'pasuje'),
    ('Hybrid work from the office two days a week.', H, 'pasuje'),
    ('Hybrid work from the office two days a week.', S, 'nie_pasuje'),
    ('Hybrid work from the office two days a week.', Z, 'nie_pasuje'),
    ('This is a remote role.', Z, 'pasuje'),
    ('You will work from office.', S, 'pasuje'),
    ('Pracę zdalną lub w modelu hybrydowym w biurze w Poznaniu.', Z, 'pasuje'),
    ('Nie wymagamy studiów, oferujemy pracę zdalną lub w modelu hybrydowym w biurze.', H, 'pasuje'),
    # Słowa wieloznaczne, benefity i słownictwo techniczne nie są dowodem.
    ('Fully remote. Home Office Stipend.', Z, 'pasuje'),
    ('Praca zdalna. Chief Medical Office in Poland.', Z, 'pasuje'),
    ('Fully remote. Hybrid by design: our retrieval uses hybrid search.', Z, 'pasuje'),
    ('Praca zdalna. Znajomość MS Office i chmury hybrydowej.', Z, 'pasuje'),
    ('Home Office Stipend. Hybrid search. MS Office. Back office.', Z, 'niepewne'),
    ('Home Office Stipend. Hybrid search. MS Office. Back office.', S, 'niepewne'),
    # Lista trybów: jawny wybór obejmuje każdy wymieniony, lista zależna od projektu niczego nie przesądza.
    *[('Praca zdalna, hybrydowa lub stacjonarna.', tryb, 'pasuje') for tryb in (Z, H, S)],
    *[('Onsite, remote, or hybrid working arrangements, depending on the assignment.', tryb, 'niepewne')
      for tryb in (Z, H, S)],
    *[('Remote, hybrid or on-site work.', tryb, 'niepewne') for tryb in (Z, H, S)],
    ('No remote or hybrid.', Z, 'nie_pasuje'),
    # Przeczenie dotyczy tylko nazwanego trybu.
    ('Not a hybrid role.', Z, 'niepewne'),
    ('Not a hybrid role.', S, 'niepewne'),
    ('Not a hybrid role.', H, 'nie_pasuje'),
    ('Praca zdalna jest niedostępna.', H, 'niepewne'),
])
def test_reguly_etykiety_otoczki_i_tresci(opis, tryb, werdykt):
    assert ocen({'opis': opis}, _profil(tryb))['werdykt'] == werdykt


@pytest.mark.parametrize('opis,tryb', [
    ('This is a remote role, but hybrid work is required.', Z),
    ('This role is remote, hybrid work is required.', Z),
    ('Work mode: Remote\nThis role is remote, hybrid work is required.', Z),
    ('Fully remote, hybrid work required.', Z),
    ('Fully remote, hybrid work required.', H),
    ('100% zdalnie, praca stacjonarna w biurze.', Z),
    ('Tryb pracy: zdalnie\nPraca hybrydowa, trzy dni w biurze.', Z),
    ('Work mode: Remote or Hybrid\nThis role is on-site only.', H),
])
def test_rownorzedne_deklaracje_ida_do_rozstrzygniecia(opis, tryb):
    wynik = ocen({'opis': opis}, _profil(tryb))
    assert (wynik['werdykt'], wynik['sprzecznosc']) == ('niepewne', True)
    assert wynik['cytat']


def _zapisane(tmp_path, portal, oferty):
    """Oferty z ekstraktora czujki po zapisie czujki w magazynie, w postaci pakietu odsiewu."""
    from automat.magazyn_sqlite import MagazynSqlite
    from czujka import zapis
    from czujka.oferta import Wynik
    from odsiew.opisy import pakiet
    from pomoc import kon as konfiguracja

    kon = konfiguracja(1)
    kon.dane.update(magazyn='sqlite', sqlite={'plik': str(tmp_path / 'oferty.db'), 'tabele': [625, 624]})
    mag = MagazynSqlite(kon)
    try:
        wynik = Wynik(portal, oferty=oferty)
        zapis.wybierz_nowe([wynik], set())
        assert zapis.zapisz(mag, [wynik]) == {portal: len(oferty)}
        return [pakiet(r) for r in mag.wiersze_odsiewu(625)]
    finally:
        mag.zamknij()


def _oferta_portalu(portal, pole, numer):
    from czujka.zrodla import justjoin, nofluffjobs, pracuj

    if portal in ('justjoin', 'rocketjobs'):
        return justjoin.wiersz(portal, 'https://oferty.example.test/{slug}', {
            'title': 'Analityk', 'companyName': 'Alfa', 'city': 'Warszawa', 'slug': f'{portal}-{numer}',
            'guid': f'{portal}-{numer}', 'workplaceType': pole})
    if portal == 'nofluffjobs':
        return nofluffjobs.wiersz({'title': 'Analityk', 'name': 'Alfa', 'url': f'nfj-{numer}',
                                   'location': {'type': pole, 'places': [{'city': 'Warszawa'}]}})
    return pracuj.oferty_z_grupy({'jobTitle': 'Analityk', 'companyName': 'Alfa', 'workModes': pole, 'offers': [
        {'offerAbsoluteUri': f'https://oferty.example.test/pracuj-{numer}', 'displayWorkplace': 'Warszawa'}]})[0]


@pytest.mark.parametrize('portal,pola', [
    ('justjoin', {Z: 'remote', H: 'hybrid', S: 'office'}),
    ('rocketjobs', {Z: 'remote', H: 'hybrid', S: 'office'}),
    ('nofluffjobs', {Z: 'remote', H: 'hybrid', S: 'office'}),
    ('pracuj', {Z: ['Praca zdalna'], H: ['Praca hybrydowa'], S: ['Praca stacjonarna']}),
])
def test_pole_trybu_z_ekstraktora_portalu_rozstrzyga_po_zapisie(tmp_path, portal, pola):
    oferty = [_oferta_portalu(portal, pole, numer) for numer, pole in enumerate(pola.values())]
    zapisane = _zapisane(tmp_path, portal, oferty)
    assert [o['_zrodlo'] for o in zapisane] == [f'czujka:{portal}'] * 3
    for tryb_oferty, oferta in zip(pola, zapisane):
        for tryb in (Z, H, S):
            wynik = ocen(oferta, _profil(tryb))
            assert wynik['werdykt'] == ('pasuje' if tryb == tryb_oferty else 'nie_pasuje')
            assert wynik['cytat'] == oferta['work_mode'] != ''


def test_kilka_trybow_w_polu_pracuj_to_wybor(tmp_path):
    oferta, = _zapisane(tmp_path, 'pracuj', [_oferta_portalu('pracuj', ['Praca stacjonarna', 'Praca zdalna'], 1)])
    assert [ocen(oferta, _profil(tryb))['werdykt'] for tryb in (Z, H, S)] == ['pasuje', 'nie_pasuje', 'pasuje']


def test_linkedin_bez_pola_trybu_zostaje_do_sprawdzenia_tresci(tmp_path):
    from czujka.zrodla import linkedin
    from czujka.zrodla.linkedin_parser import parsuj_liste, parsuj_oferte

    def fx(nazwa):
        return (Path(__file__).parents[1] / 'czujka' / 'fixtures' / nazwa).read_text(encoding='utf-8')

    karta = parsuj_liste(fx('li-listing.html'))[0]
    oferta, = _zapisane(tmp_path, 'linkedin', [linkedin.wiersz(karta, {**parsuj_oferte(fx('li-oferta.html')), 'opis': 'We build tools.'})])
    # Gościnna strona LinkedIna nie podaje trybu; bez pola i deklaracji w treści ocena trafia do agenta.
    assert oferta['work_mode'] == ''
    assert ocen(oferta, _profil(Z))['werdykt'] == 'niepewne'
    assert ocen({**oferta, 'location': 'Poland (Remote)'}, _profil(Z))['werdykt'] == 'pasuje'


def _agent(opis, cytat, tryby, *, wstepny=None, strona=None, **pola):
    from odsiew.tryb_pracy import z_dowodow

    oferta = {'url': 'https://alfa.example/rola', 'opis': opis, **pola}
    wstepny = wstepny or ocen(oferta, _profil(Z))
    dane = {'cytat': cytat, 'zrodlo': oferta['url'], 'tryby': tryby, 'pewnosc': 'wysoka'}
    return z_dowodow(wstepny, dane, lambda _: strona or opis, oferta=oferta)


@pytest.mark.parametrize('opis', [
    'This role is fully remote. Our office is in Warsaw.',
    'This role is fully remote. Jesteśmy spółką z siedzibą przy ul. Prostej.',
    'Fully remote. Home Office Stipend.',
    'Fully remote. Chief Medical Office in Poland.',
    'Fully remote. We build hybrid search and on-site deployments tooling.',
    'This role is fully remote. Office location: Warszawa, ul. Prosta 1.',
    'This role is fully remote. Similar offers Acme Warszawa Hybrid Hybrid Office Office',
    'ADVERTISEMENT: Recommended by Just Join IT Praca stacjonarna Job description This role is fully remote.',
    'This role is fully remote. The data controller is Acme with its registered office in Warsaw.',
])
def test_agent_zdejmuje_sprzecznosc_z_otoczki_i_pulapki(opis):
    # Zapisana ocena wstępna pochodzi sprzed poprawki i niesie sprzeczność z otoczki albo pułapki.
    stara = {**ocen({}, _profil(Z)), 'sprzecznosc': True, 'cytat': 'Fully remote / Home Office Stipend.'}
    wynik = _agent(opis, 'fully remote', [Z], wstepny=stara, strona='This role is fully remote.')
    assert (wynik['werdykt'], wynik['pewnosc'], wynik['agent']) == ('pasuje', 'wysoka', True)
    assert 'sprzecznosc' not in wynik


@pytest.mark.parametrize('opis,pola', [
    ('This role is fully remote. Praca stacjonarna.', {}),
    ('This role is fully remote. Not a remote role.', {}),
    ('Not a remote role.', {}),
    ('Office attendance required on Fridays.', {}),
    ('This role is fully remote. Office attendance required on Fridays.', {}),
    ('This role is fully remote.', {'work_mode': 'Hybrid'}),
    ('Work mode: Office\nThis role is fully remote.', {}),
])
def test_agent_nie_zdejmuje_prawdziwej_sprzecznosci(opis, pola):
    wynik = _agent(opis, 'fully remote', [Z], strona='This role is fully remote.', **pola)
    assert (wynik['werdykt'], wynik['sprzecznosc']) == ('niepewne', True)


def test_linkedin_pola_listingu_i_szczegolow_po_zapisie(tmp_path):
    from czujka.zrodla import linkedin
    from czujka.zrodla.linkedin_parser import parsuj_liste, parsuj_oferte

    fixtures = Path(__file__).parents[1] / 'czujka' / 'fixtures'
    karta = parsuj_liste((fixtures / 'li-listing.html').read_text())[0]
    szczegoly = parsuj_oferte('''
        <li class="description__job-criteria-item">
            <h3>Workplace type</h3><span class="description__job-criteria-text">Hybrid</span>
        </li>
    ''')
    oferty = [linkedin.wiersz(karta, szczegoly),
              linkedin.wiersz({**karta, 'job_id': '99', 'job_url': 'https://www.linkedin.com/jobs/view/99',
                               'tryb_listingu': 'Remote'}, szczegoly),
              linkedin.wiersz({**karta, 'job_id': '100', 'job_url': 'https://www.linkedin.com/jobs/view/100',
                               'tryb_listingu': 'Remote'}, {**szczegoly, 'work_mode': ''})]
    zapisane = _zapisane(tmp_path, 'linkedin', oferty)
    wyniki = {o['work_mode']: ocen(o, _profil(H)) for o in zapisane}
    assert (wyniki['Hybrid']['werdykt'], wyniki['Hybrid']['cytat']) == ('pasuje', 'Hybrid')
    assert wyniki['Hybrid\nRemote']['sprzecznosc']
    assert (wyniki['Remote']['werdykt'], wyniki['Remote']['cytat']) == ('nie_pasuje', 'Remote')


@pytest.mark.parametrize('opis,cytat,tryb', [
    ('Acme\nOn-site\nADVERTISEMENT Work mode: Remote\nJob description Tools.', 'On-site', S),
    ('Analityk | AI | Alfa | Remote or Hybrid | No Fluff Jobs. Budujemy narzędzia.', 'Remote or Hybrid', Z),
    ('Acme Hybrid ADVERTISEMENT Work mode: Office Job description Tools.', 'Hybrid', H),
])
def test_cytat_pola_jest_oryginalnym_tekstem_portalu(opis, cytat, tryb):
    wynik = ocen({'opis': opis}, _profil(tryb))
    assert (wynik['werdykt'], wynik['cytat']) == ('pasuje', cytat)


@pytest.mark.parametrize('opis,tryb,werdykt,cytat,konflikt,agent', [
    *[(f'Acme Senior {chip} Similar offers Acme {obcy} Job description We build tools.',
       tryb, 'pasuje', chip, False, False)
      for chip, obcy, tryb in (('Remote', 'Office', Z), ('Hybrid', 'Remote', H), ('Office', 'Hybrid', S))],
    *[(f'ADVERTISEMENT Job description Work mode: Office. Recommended offers Acme Hybrid.\n'
       f'{pole}\nJob description We build tools.', Z, 'pasuje', pole, False, False)
      for pole in ('Remote', 'Work mode: Remote')],
    *[(f'Acme\n{chip}\nADVERTISEMENT Job description {obcy}.\n'
       'Job description We build tools.', tryb, 'pasuje', chip, False, False)
      for chip, obcy, tryb in (('Remote', 'Praca stacjonarna', Z),
                              ('Hybrid', 'Fully remote', H), ('Office', 'Praca hybrydowa', S))],
    ('Work mode: Remote or Hybrid 8000 PLN Job description Tools.', H, 'pasuje',
     'Work mode: Remote or Hybrid', False, False),
    ('Job description Tools. ADVERTISEMENT Responsibilities Work mode: Office. '
     'Responsibilities This role is fully remote.', Z, 'pasuje', 'fully remote', False, False),
    ('Job description Tools. Similar offers Work mode: Office Responsibilities This role is fully remote.',
     Z, 'pasuje', 'fully remote', False, False),
    ('Job description This role is fully remote. Privacy Policy Work mode: Office',
     Z, 'pasuje', 'fully remote', False, False),
    ('Job description Our Privacy Policy tooling is internal. This role is fully remote.',
     Z, 'pasuje', 'fully remote', False, False),
    ('Acme Mid On-site Similar offers Acme Remote Job description We build tools.',
     S, 'pasuje', 'On-site', False, False),
    *[(f'Job description This role is fully remote. {marker} Responsibilities Work mode: Office.',
       Z, 'pasuje', 'fully remote', False, False)
      for marker in ('ADVERTISEMENT', 'Similar offers', 'REKLAMA: RocketJobs poleca')],
    ('Office location: Warsaw\nLocation: Remote', Z, 'niepewne', '', False, False),
    ('Recommended Office supplies are provided. This role is fully remote.',
     Z, 'pasuje', 'fully remote', False, False),
    ('The data controller is an internal service and this role is fully remote.',
     Z, 'pasuje', 'fully remote', False, False),
    *[(opis, tryb, 'pasuje', '', False, False)
      for opis in ('This role can be on-site or hybrid.', 'Praca stacjonarna albo hybrydowa.')
      for tryb in (H, S)],
    *[(opis, tryb, 'niepewne', '', True, False)
      for opis in ('This role is on-site, but hybrid work is required.',
                   'Praca stacjonarna, ale wymagana jest praca hybrydowa.')
      for tryb in (Z, H, S)],
    ('Chief Medical Office Job description Tools.', Z, 'niepewne', '', False, False),
    *[(opis, Z, 'niepewne', '', False, False) for opis in (
        'We implement hybrid work tools and platforms.', 'Our office is based in Warsaw.',
        'Our headquarters are in Warsaw.', 'Siedziba firmy mieści się w Warszawie.',
    )],
    *[(f'This role is fully remote. {opis}', Z, 'pasuje', 'fully remote', False, True) for opis in (
        'We implement hybrid work tools and platforms.', 'Our office is based in Warsaw.',
        'Our headquarters are in Warsaw.', 'Siedziba firmy mieści się w Warszawie.',
    )],
])
def test_granica_dowodu_trybu(opis, tryb, werdykt, cytat, konflikt, agent):
    wynik = ocen({'opis': opis}, _profil(tryb))
    assert (wynik['werdykt'], wynik.get('sprzecznosc', False)) == (werdykt, konflikt)
    assert cytat.casefold() in wynik['cytat'].casefold()
    if agent:
        stara = {**ocen({}, _profil(tryb)), 'sprzecznosc': True, 'cytat': opis}
        wynik = _agent(opis, cytat, [tryb], wstepny=stara, strona='This role is fully remote.')
        assert (wynik['werdykt'], wynik['pewnosc'], wynik['agent']) == ('pasuje', 'wysoka', True)
