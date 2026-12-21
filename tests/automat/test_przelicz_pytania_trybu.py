from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import pomoc
from automat import rozstrzygniecia as roz, rozstrzygniecia_kroki as rk, stan as st, teczka, wybor_trybu
from odsiew import tryb_pracy as tryb


@pytest.fixture(autouse=True)
def modele_kandydata(monkeypatch):
    from odsiew import przebieg

    zwiad = Mock(return_value={'ats': 'ATS', 'kanal_url': 'https://firma.test/kariera'})
    monkeypatch.setattr(przebieg, 'kanal_recon', zwiad)
    return zwiad


def test_przelicza_otwarte_pytania_i_zachowuje_odpowiedz(tmp_path):
    from automat import przelicz_pytania_trybu as przelicz

    stan = st.Stan(tmp_path / 'stan.db')
    oferty, pytania = [], []
    for i, opis in enumerate(('Work entirely remotely.', 'On-site only.', 'Create reports.', 'On-site only.'), 1):
        o = pomoc.oferta(id=i, opis=opis)
        oferty.append(o)
        kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
        r = rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), '', nr=1)
        if i == 4:
            r.update(odpowiedz='zdalna', zastosowano=True)
        roz.zapisz(kat, [r])
        pytania.append(kat)
        stan.przejdz(o['tab'], i, st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [
        {'id': o['id'], 'Job Description': o['opis'], 'Triaż': 'KANDYDAT'} for o in oferty
    ]
    magazyn.zapisz_odsiew.return_value = 0
    agent = Mock(side_effect=lambda o, wynik: {**wynik, 'agent': True})

    proba = przelicz.przelicz(magazyn, stan, tmp_path, {}, agent, na_sucho=True)
    assert proba == dict(przed=3, zamkniete=2, zostaje=1)
    assert all(stan.stan_wiersza(o['tab'], o['id']) == st.DECYZJA for o in oferty)
    assert all(roz.otwarte(kat, 'tryb') for kat in pytania[:3])
    magazyn.zapisz_odsiew.assert_not_called()
    agent.reset_mock()

    wynik = przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)
    assert wynik.pop('adresy').startswith('adresy: ')  # zwiad po ocenie liczy się w podsumowaniu kroku
    assert wynik == proba
    agent.assert_called_once()
    assert [stan.stan_wiersza(oferty[0]['tab'], i) for i in range(1, 5)] == [
        st.NOWA, st.POMINIETA, st.DECYZJA, st.DECYZJA,
    ]
    assert [bool(roz.otwarte(kat, 'tryb')) for kat in pytania] == [False, False, True, False]
    assert roz.wczytaj(pytania[3])[0]['odpowiedz'] == 'zdalna'
    for kat in pytania[:2]:
        assert roz.wczytaj(kat)[0]['ocena_trybu']['cytat']
    assert 'On-site' in stan.aplikacja(oferty[0]['tab'], 2)['powod']
    for zapis in magazyn.zapisz_odsiew.call_args_list:
        assert 'Status aplikacji' not in zapis.args[1][0]


@pytest.mark.parametrize('tekst, oczekiwany, tryb_strony', [
    ('Work entirely remotely.', tryb.PASUJE, 'zdalna'),
    ('On-site only.', tryb.NIE_PASUJE, 'stacjonarna'),
])
@pytest.mark.parametrize('ze_strony', [False, True])
def test_nowa_oferta_z_pewnym_wynikiem_nie_dostaje_pytania(tmp_path, tekst, oczekiwany, tryb_strony, ze_strony):
    from odsiew import tryb_zapis

    def agent(oferta, wstepny):
        url = oferta['Job URL']
        return tryb.z_dowodow(wstepny, {
            'tryby': [tryb_strony], 'cytat': tekst, 'zrodlo': url, 'pewnosc': 'wysoka',
        }, lambda _: tekst, oferta=oferta)

    o = pomoc.oferta(opis='Create reports.' if ze_strony else tekst)
    sprawdz = Mock(side_effect=agent)
    wiersz = {'id': o['id'], 'Job URL': o['url'], 'Job Description': o['opis']}
    wynik = tryb.rozstrzygnij(wiersz, {}, sprawdz)
    assert sprawdz.called == ze_strony
    assert wynik['werdykt'] == oczekiwany
    o['ocena_trybu'] = tryb_zapis.wpis(wiersz, wynik)[tryb.POLE]
    stan = st.Stan(tmp_path / 'stan.db')
    powod = wybor_trybu.zatrzymaj(None, None, stan, tmp_path, o, 'automat')
    assert bool(powod) == (oczekiwany == tryb.NIE_PASUJE)
    assert stan.stan_wiersza(o['tab'], o['id']) == st.NOWA
    assert teczka.znajdz(tmp_path, o['tab'], o['id']) is None


def test_odpowiedz_zapisana_podczas_sprawdzania_ma_pierwszenstwo(tmp_path):
    from automat import przelicz_pytania_trybu as przelicz

    stan = st.Stan(tmp_path / 'stan.db')
    o = pomoc.oferta()
    tab, wiersz = o['tab'], o['id']
    kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
    r = rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), '', nr=1)
    roz.zapisz(kat, [r])
    stan.przejdz(tab, wiersz, st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [{'id': wiersz, 'Triaż': 'KANDYDAT'}]

    def agent(oferta, wstepny):
        roz.odpowiedz(stan, kat, tab, wiersz, {r['id']: ('zdalna', '')}, kto='strona')
        return {**wstepny, 'werdykt': tryb.NIE_PASUJE, 'cytat': 'On-site only.'}

    przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)
    assert roz.wczytaj(kat)[0]['odpowiedz'] == 'zdalna'
    assert stan.stan_wiersza(tab, wiersz) == st.DECYZJA
    magazyn.zapisz_odsiew.assert_not_called()


@pytest.mark.parametrize('triaz, powod, przeliczony', [
    (tryb.TRYB_TRIAZ, '', False),
    (tryb.TRYB_TRIAZ, 'Rola obejmuje budowę automatyzacji.\nCYTAT: Poland\n'
     'ZADANIE: Sprawdź, czy rolę można wykonywać zdalnie.', False),
    (tryb.TRYB_TRIAZ, 'Stanowisko obejmuje koordynację wdrożeń i analizę procesów, z dużym udziałem '
     'utrzymania aplikacji, baz danych i obsługi incydentów.\nCYTAT: ogłoszenie milczy o trybie\n'
     'ZADANIE: Sprawdź na stronie kariery Monnari, czy stanowisko dopuszcza pełną pracę zdalną spoza Łodzi.', False),
    (tryb.TRYB_TRIAZ, 'Miejsce pracy nie przesądza o trybie.\nCYTAT: Warszawa\nElastyczny model pracy\n'
     'ZADANIE: Zapytaj rekrutera, czy stanowisko dopuszcza pracę w pełni zdalną spoza Warszawy.', False),
    (tryb.TRYB_TRIAZ, 'Oferta marketingowa B2B dopuszcza pracę z dowolnej lokalizacji i wymaga dostępności '
     'w godzinach biurowych w Singapurze.\nCYTAT: 100% online work with freedom to work from any location, '
     'provided you are available during office hours in Singapore\n'
     'ZADANIE: Zapytaj rekrutera, w jakich godzinach czasu polskiego pracownik musi być dostępny.', False),
    (tryb.TRYB_TRIAZ, 'blokada: tryb pracy', False),
    ('DO_POTWIERDZENIA', 'blokada: tryb', False),
    ('DO_POTWIERDZENIA', 'blokada: tryb', True),
    ('DO_POTWIERDZENIA', 'blokada: tryb pracy', True),
    ('DO_POTWIERDZENIA', 'Brak potwierdzenia trybu pracy\nCYTAT: brak', True),
    ('DO_POTWIERDZENIA', 'Brak informacji o trybie pracy\nCYTAT: brak', True),
])
def test_stary_worek_wraca_do_wyboru_i_stara_teczka_go_nie_blokuje(tmp_path, triaz, powod, przeliczony, modele_kandydata):
    from automat import przelicz_pytania_trybu as przelicz
    from odsiew import tryb_zapis

    stan = st.Stan(tmp_path / 'stan.db')
    o = pomoc.oferta()
    tab, wiersz = o['tab'], o['id']
    kat = teczka.zaloz(tmp_path, o, 'starszy-potok', pomoc.DZIS)
    teczka.zapisz_stan_biegu(kat, ['wiersz'], 'tryb')
    roz.zapisz(kat, [rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), '')])
    stan.przejdz(tab, wiersz, st.DECYZJA, 'test', 'czeka na decyzję (tryb)', o)
    magazyn = Mock()
    wiersz_odsiewu = {
        'id': wiersz, 'Triaż': triaz, 'Powód odsiewu': powod, 'Job Description': 'Work entirely remotely.',
    }
    if przeliczony:
        ocena = tryb.ocen(wiersz_odsiewu, {})
        wiersz_odsiewu.update(tryb_zapis.wpis(wiersz_odsiewu, ocena, sam_tryb=True))
    magazyn.wiersze_odsiewu.return_value = [wiersz_odsiewu]
    magazyn.zapisz_odsiew.return_value = 0
    agent = Mock()
    assert przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)['zamkniete'] == 1
    assert stan.stan_wiersza(tab, wiersz) == st.NOWA
    assert magazyn.zapisz_odsiew.call_args.args[1][0]['Triaż'] == 'KANDYDAT'
    assert wybor_trybu.teczka_pytania(kat)
    agent.assert_not_called()

    from automat import pula_cyklu, uruchom
    from odsiew.nieocenione import NIEOCENIONA
    from odsiew.tryb_zapis import gotowa_do_triazu

    stary = {'id': wiersz, 'Pobrano': '2020-01-01'}
    zapisany = stary | magazyn.zapisz_odsiew.call_args.args[1][0]
    magazyn.wiersze_odsiewu.return_value = [zapisany]
    assert pula_cyklu.pula_po_pytaniu_o_tryb([tab], stan, magazyn) == {}
    kon = pomoc.kon(limit_cv_dziennie=1, sciezki={'wyniki': str(tmp_path), 'stan_db': ':memory:'})
    assert 'Ocena wstępna' not in zapisany
    assert zapisany['Kanał URL'] == 'https://firma.test/kariera'
    modele_kandydata.assert_called_once()
    magazyn.kandydaci.return_value = [o | {
        'triaz': zapisany['Triaż'], 'ocena': '',
        'kanal': zapisany['Kanał'], 'kanal_url': zapisany['Kanał URL'],
    }]
    magazyn.wyslane.return_value = []
    assert uruchom.policz(kon, magazyn, stan, pomoc.DZIS)['kolejka'] == []
    magazyn.kandydaci.return_value[0]['ocena'] = '90% (z wymogów: 3 pełnych, 0 częściowych, 0 braków)'
    wynik = uruchom.policz(kon, magazyn, stan, pomoc.DZIS)
    assert [r['id'] for r in wynik['kolejka']] == [wiersz]

    # Cykl nadal obsłuży wpis przerwany po zapisie przez poprzednią wersję kroku.
    zapisany['Triaż'] = NIEOCENIONA
    assert pula_cyklu.pula_po_pytaniu_o_tryb([tab], stan, magazyn) == {tab: [wiersz]}
    assert gotowa_do_triazu(zapisany, zapisany['Triaż'])


def test_powtorzenie_dokancza_przejscie_po_zapisaniu_zamkniecia(tmp_path):
    from automat import przelicz_pytania_trybu as przelicz

    stan = st.Stan(tmp_path / 'stan.db')
    o = pomoc.oferta()
    tab, wiersz = o['tab'], o['id']
    kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
    roz.zapisz(kat, [rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), '')])
    stan.przejdz(tab, wiersz, st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [
        {'id': wiersz, 'Triaż': 'KANDYDAT', 'Job Description': 'Work entirely remotely.'}
    ]
    magazyn.zapisz_odsiew.return_value = 0
    agent = Mock()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(stan, 'przejdz', Mock(side_effect=OSError('symulacja przerwania zapisu')))
        with pytest.raises(OSError):
            przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)
    assert not roz.otwarte(kat, 'tryb')
    przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)
    assert stan.stan_wiersza(tab, wiersz) == st.NOWA
    magazyn.zapisz_odsiew.assert_called_once()
    agent.assert_not_called()


def test_agent_trybu_dzieli_limit_miedzy_procesami(tmp_path, monkeypatch):
    from odsiew import ustawienia as ust
    from odsiew.tryb_agent import AgentTrybu

    uruchom = Mock(side_effect=ust.brama_modelu.BladModelu('brak odpowiedzi'))
    monkeypatch.setattr(ust.brama_modelu, 'uruchom_agenta', uruchom)
    monkeypatch.setitem(ust.brama_modelu.USTAWIENIA, 'limit_agentow_3b', 1)
    budzet = tmp_path / 'budzet'
    odsiew = AgentTrybu(budzet)
    pytania = AgentTrybu(budzet)
    wstepny = tryb.ocen({'id': 1}, {})
    odsiew({'id': 1}, wstepny)
    assert pytania({'id': 2}, wstepny) == wstepny
    assert (odsiew.uzyto, pytania.uzyto) == (1, 0)
    uruchom.assert_called_once()


@pytest.mark.parametrize('przerwany_zapis', [False, True])
def test_niezgodny_tryb_blokuje_wznowienie_odpowiedzia_o_kanal(tmp_path, monkeypatch, przerwany_zapis):
    from automat import potok_w_tle, przelicz_pytania_trybu as przelicz

    kon = pomoc.kon(sciezki={'wyniki': str(tmp_path), 'stan_db': ':memory:'})
    stan = st.Stan(tmp_path / 'stan.db')
    o = pomoc.oferta()
    tab, wiersz = o['tab'], o['id']
    kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
    k = SimpleNamespace(oferta=o)
    kanal = rk.rozstrzygniecie_kanalu(k, 'Inny link', 'Inny tytuł', {}, o['url'])
    roz.zapisz(kat, [rk.rozstrzygniecie_trybu(k, ''), kanal])
    stan.przejdz(tab, wiersz, st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [
        {'id': wiersz, 'Triaż': 'KANDYDAT', 'Job Description': 'On-site only.'}
    ]
    magazyn.zapisz_odsiew.return_value = 0
    start = Mock()
    monkeypatch.setattr(potok_w_tle, 'uruchom', start)
    agent = Mock()
    if przerwany_zapis:
        with monkeypatch.context() as patch:
            patch.setattr(stan, 'przejdz', Mock(side_effect=OSError('symulacja przerwania zapisu')))
            with pytest.raises(OSError):
                przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)
    else:
        assert przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)['zamkniete'] == 1
        assert stan.stan_wiersza(tab, wiersz) == st.POMINIETA

    kod, _ = wybor_trybu.zapisz_odpowiedz(
        kon, stan, tab, wiersz, {f"odp_{kanal['id']}": 'ta_sama_oferta'}, o, kto='strona',
    )
    assert kod == 409
    start.assert_not_called()
    if przerwany_zapis:
        przelicz.przelicz(magazyn, stan, tmp_path, {}, agent)
    assert stan.stan_wiersza(tab, wiersz) == st.POMINIETA
    assert 'CYTAT: On-site only' in stan.aplikacja(tab, wiersz)['powod']
    assert [r['id'] for r in roz.otwarte(kat)] == [kanal['id']]
    magazyn.zapisz_odsiew.assert_called_once()
    assert 'Status aplikacji' not in magazyn.zapisz_odsiew.call_args.args[1][0]


@pytest.mark.parametrize('triaz, powod, oczekiwany, pozostaly', [
    (tryb.TRYB_TRIAZ, 'Brak potwierdzenia trybu pracy\nCYTAT: brak', 'KANDYDAT', None),
    (tryb.TRYB_TRIAZ, 'Niejasny tryb pracy i wymagany certyfikat.\nCYTAT: certyfikat wymagany\n'
     'ZADANIE: Sprawdź, czy rolę można wykonywać zdalnie.',
     'DO_POTWIERDZENIA', 'Niejasny tryb pracy i wymagany certyfikat.\nCYTAT: certyfikat wymagany\n'
     'ZADANIE: Sprawdź, czy rolę można wykonywać zdalnie.'),
    (tryb.TRYB_TRIAZ, 'Wymagany certyfikat.\nCYTAT: certyfikat wymagany\nZADANIE: sprawdź certyfikat',
     'DO_POTWIERDZENIA', 'Wymagany certyfikat.\nCYTAT: certyfikat wymagany\nZADANIE: sprawdź certyfikat'),
    (tryb.TRYB_TRIAZ, 'Niejasny tryb pracy i wymagany certyfikat.\nCYTAT: certyfikat wymagany\n'
     'ZADANIE: Zapytaj rekrutera, czy certyfikat jest obowiązkowy przy pracy zdalnej.',
     'DO_POTWIERDZENIA', 'Niejasny tryb pracy i wymagany certyfikat.\nCYTAT: certyfikat wymagany\n'
     'ZADANIE: Zapytaj rekrutera, czy certyfikat jest obowiązkowy przy pracy zdalnej.'),
    (tryb.TRYB_TRIAZ, 'Tryb pracy i certyfikat do sprawdzenia.\nCYTAT: certyfikat wymagany\n'
     'ZADANIE: Zapytaj rekrutera, czy stanowisko dopuszcza pracę zdalną i czy certyfikat jest obowiązkowy.',
     'DO_POTWIERDZENIA', 'Tryb pracy i certyfikat do sprawdzenia.\nCYTAT: certyfikat wymagany\n'
     'ZADANIE: Zapytaj rekrutera, czy stanowisko dopuszcza pracę zdalną i czy certyfikat jest obowiązkowy.'),
    (tryb.TRYB_TRIAZ, 'Rola obejmuje budowę automatyzacji.\nCYTAT: ogłoszenie milczy o trybie\n'
     'ZADANIE: Zapytaj rekrutera, czy stanowisko dopuszcza pracę w pełni zdalną.\n'
     'blokada: wymagany certyfikat\nCYTAT: certyfikat wymagany',
     'DO_POTWIERDZENIA', 'blokada: wymagany certyfikat\nCYTAT: certyfikat wymagany'),
    (tryb.TRYB_TRIAZ, 'blokada: tryb\nblokada: wymagany certyfikat',
     'DO_POTWIERDZENIA', 'blokada: wymagany certyfikat'),
    ('DO_POTWIERDZENIA', 'Wymagany certyfikat', 'DO_POTWIERDZENIA', 'Wymagany certyfikat'),
    ('DO_POTWIERDZENIA', 'blokada: tryb\nblokada: wymagany certyfikat',
     'DO_POTWIERDZENIA', 'blokada: wymagany certyfikat'),
    (tryb.TRYB_TRIAZ, 'blokada: tryb pracy\nCYTAT: brak\nZADANIE: sprawdź\n'
     'blokada: wymagany certyfikat\nCYTAT: certyfikat wymagany',
     'DO_POTWIERDZENIA', 'blokada: wymagany certyfikat\nCYTAT: certyfikat wymagany'),
    (tryb.TRYB_TRIAZ, 'blokada: tryb pracy\nCYTAT: brak\n'
     'blokada: wymagany certyfikat do pracy zdalnej\nCYTAT: certyfikat wymagany',
     'DO_POTWIERDZENIA', 'blokada: wymagany certyfikat do pracy zdalnej\nCYTAT: certyfikat wymagany'),
    (tryb.TRYB_TRIAZ, 'Agent nie potwierdził trybu pracy\nCYTAT: brak\n'
     'Wymagany certyfikat do pracy zdalnej\nZADANIE: sprawdź certyfikat',
     'DO_POTWIERDZENIA', 'Wymagany certyfikat do pracy zdalnej\nZADANIE: sprawdź certyfikat'),
    (tryb.TRYB_TRIAZ, 'Rola obejmuje budowę automatyzacji.\nCYTAT: Poland\n'
     'ZADANIE: Sprawdź, czy rolę można wykonywać zdalnie.\n'
     'blokada: wymagany certyfikat do pracy zdalnej\nCYTAT: certyfikat wymagany',
     'DO_POTWIERDZENIA', 'blokada: wymagany certyfikat do pracy zdalnej\nCYTAT: certyfikat wymagany'),
])
def test_zgodny_tryb_zamyka_tylko_swoje_pytanie(tmp_path, triaz, powod, oczekiwany, pozostaly):
    from automat import przelicz_pytania_trybu as przelicz

    stan = st.Stan(tmp_path / 'stan.db')
    o = pomoc.oferta()
    tab, wiersz = o['tab'], o['id']
    kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
    k = SimpleNamespace(oferta=o)
    kanal = rk.rozstrzygniecie_kanalu(k, 'Inny link', 'Inny tytuł', {}, o['url'])
    roz.zapisz(kat, [rk.rozstrzygniecie_trybu(k, ''), kanal])
    stan.przejdz(tab, wiersz, st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)
    aplikacja = stan.aplikacja(tab, wiersz)
    magazyn = Mock()
    rekord = {'id': wiersz, 'Triaż': triaz, 'Powód odsiewu': powod, 'Job Description': 'Work entirely remotely.'}
    magazyn.wiersze_odsiewu.return_value = [rekord]
    magazyn.zapisz_odsiew.return_value = 0

    assert przelicz.przelicz(magazyn, stan, tmp_path, {}, Mock())['zamkniete'] == 1
    zapis = rekord | magazyn.zapisz_odsiew.call_args.args[1][0]
    assert zapis['Triaż'] == oczekiwany
    if pozostaly:
        assert zapis['Powód odsiewu'] == pozostaly
    assert stan.aplikacja(tab, wiersz) == aplikacja
    assert roz.otwarte(kat) == [kanal]
    assert roz.rozstrzygniete(kat, 'tryb')[0]['ocena_trybu']['cytat'] == 'Work entirely remotely'


@pytest.mark.parametrize('na_sucho', [False, True])
def test_stara_tabela_nie_przerywa_przeliczenia(tmp_path, na_sucho):
    from automat import przelicz_pytania_trybu as przelicz
    from automat.magazyn import OdmowaZapisu

    stan = st.Stan(tmp_path / 'stan.db')
    for tab in (100, 625):
        o = pomoc.oferta(tab=tab, id=1)
        kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
        roz.zapisz(kat, [rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), '')])
        stan.przejdz(tab, o['id'], st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)

    def wiersze(tab):
        if tab == 100:
            raise OdmowaZapisu('tabela 100 nie jest na liście tabel magazynu')
        return [{'id': o['id'], 'Triaż': 'KANDYDAT', 'Job Description': 'Work entirely remotely.'}]

    magazyn = Mock()
    magazyn.wiersze_odsiewu.side_effect = wiersze
    magazyn.zapisz_odsiew.return_value = 0
    liczby = przelicz.przelicz(magazyn, stan, tmp_path, {}, Mock(), na_sucho=na_sucho)
    assert bool(liczby.pop('adresy', '')) is not na_sucho  # zwiad po ocenie tylko poza próbą na sucho
    assert liczby == dict(przed=2, zamkniete=1, zostaje=1, pominiete_stara_tabela=1)
    assert 'pominięte: stara tabela 1' in przelicz.podsumowanie(liczby)
    assert stan.stan_wiersza(100, o['id']) == st.DECYZJA
    assert stan.stan_wiersza(625, o['id']) == (st.DECYZJA if na_sucho else st.NOWA)
    assert bool(roz.otwarte(teczka.znajdz(tmp_path, 625, o['id']), 'tryb')) == na_sucho
    assert roz.otwarte(teczka.znajdz(tmp_path, 100, o['id']), 'tryb')


def test_awaria_zwiadu_pozostawia_oferte_do_ponowienia(tmp_path, modele_kandydata):
    from automat import przelicz_pytania_trybu as przelicz
    from odsiew.ustawienia import brama_modelu

    stan = st.Stan(tmp_path / 'stan.db')
    o = pomoc.oferta()
    tab, wiersz = o['tab'], o['id']
    kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
    roz.zapisz(kat, [rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), '')])
    stan.przejdz(tab, wiersz, st.DECYZJA, 'test', wybor_trybu.PYTANIE, o)
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [{
        'id': wiersz, 'Triaż': tryb.TRYB_TRIAZ, 'Job Description': 'Work entirely remotely.',
    }]
    magazyn.zapisz_odsiew.return_value = 0
    modele_kandydata.side_effect = [
        brama_modelu.BladModelu('limit'),
        {'ats': 'ATS', 'kanal_url': 'https://firma.test/kariera'},
    ]

    assert przelicz.przelicz(magazyn, stan, tmp_path, {}, Mock())['zamkniete'] == 0
    assert stan.stan_wiersza(tab, wiersz) == st.DECYZJA
    assert roz.otwarte(kat, 'tryb')
    magazyn.zapisz_odsiew.assert_not_called()

    assert przelicz.przelicz(magazyn, stan, tmp_path, {}, Mock())['zamkniete'] == 1
    assert stan.stan_wiersza(tab, wiersz) == st.NOWA
    assert magazyn.zapisz_odsiew.call_args.args[1][0]['Kanał'] == 'ATS'
    assert 'Ocena wstępna' not in magazyn.zapisz_odsiew.call_args.args[1][0]
