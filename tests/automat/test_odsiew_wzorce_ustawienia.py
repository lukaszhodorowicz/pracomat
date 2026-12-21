"""Próba zmiany zachowania odsiewu z pliku ustawień, w tym przez formularz panelu."""

import re
import tomllib
import unittest
import pytest

import pomoc_odsiew as po
from automat import serwer_baza, serwer_strony, ustawienia_klucze as uk
from odsiew import bramki, raport, tryb_pracy, wzorce, ustawienia as ust
from test_strona_ustawienia import Podstawa


_STARY_BLOKADA_3B = re.compile(r"tryb|zdaln|hybryd|geo\b|lokaliz|strefa czasow", re.I)
_STARY_TRYB = re.compile(
    r"remote|zdaln|hybryd|hybrid|on[- ]?site|stacjonarn|w biurze|in[- ]office"
    r"|home ?office|praca z domu|relocat|siedzib",
    re.I,
)
_STARY_GEO = re.compile(
    r"worldwide|anywhere|EMEA|Europe|European|Poland|Polsk|time ?zone"
    r"|strefa czasow|eligible to work|work authorization|residing|based in"
    r"|contractor|visa|sponsorship",
    re.I,
)
_STARY_ZDALNA_TAK = re.compile(
    r"(?:fully|100\s*%|completely|entirely)\s*[- ]?remote|remote[- ]first|remote\s*\(in\s+poland"
    r"|(?:this\s+)?(?:role|position|job)\s+is\s+(?:fully\s+)?remote|open\s+to\s+(?:fully\s+)?remote"
    r"|hiring\s+remotely|work\s+from\s+(?:any|home)|(?:w\s+)?pe[łl]ni\s+zdaln|100\s*%\s*zdaln"
    r"|ca[łl]kowicie\s+zdaln|wsp[óo][łl]pracujemy\s+zdaln|praca\s+w\s+pe[łl]ni\s+zdalna\s*:\s*tak"
    r"|tryb\s+pracy\s*:\s*(?:praca\s+)?zdaln|model\s+pracy\s*:\s*zdaln"
    r"|praca\s+(?:ca[łl]kowicie\s+)?zdalna\s+z\s+dowolnego",
    re.I,
)
_STARY_AI_TYTUL = re.compile(
    r"(?<!\w)(AI|A\.I\.|GenAI|LLM|GPT|ML|machine learning|artificial intelligence|"
    r"sztuczn\w+ inteligencj\w+|uczeni\w+ maszynow\w+|generative|generatywn\w+|"
    r"automation|automatyzacj\w+|automatyzacyjn\w+|agent[oó]w AI|AI agent\w*|"
    r"prompt\w*|RPA|no-code|low-code)(?!\w)",
    re.I,
)
_STARY_AI_TRESC = re.compile(
    r"(?<!\w)(AI|GenAI|LLM|GPT|machine learning|artificial intelligence|"
    r"sztuczn\w+ inteligencj\w+|generative|generatywn\w+|agent[oó]w AI|AI agent\w*|"
    r"automatyzacj\w+|automation)(?!\w)",
    re.I,
)


def _stary_alarm_ai(o: dict) -> bool:
    tyt = str(o.get("title") or "")
    tresc = str(o.get("_pelny") or o.get("desc") or "")
    return bool(_STARY_AI_TYTUL.search(tyt)) or len(_STARY_AI_TRESC.findall(tresc)) >= 5


class TestParytetDomyslnychWzorcow(unittest.TestCase):
    def setUp(self):
        po.konfiguracja(test=self)

    def test_parytet_wzorca_deklaracji_zdalnosci(self):
        opisy_probne = [
            "We are a fully remote company.",
            "Our team operates fully remotely.",
            "This is a 100% remote position.",
            "We work 100% remotely from Poland.",
            "Completely-remote team across Europe.",
            "Location: Remote (in Poland).",
            "This role is fully remote.",
            "This role is remote across EU.",
            "The position is remote within EMEA.",
            "We are open to remote candidates.",
            "Hiring remotely across EU.",
            "Work from anywhere in Poland.",
            "Work from home every day.",
            "Praca w pełni zdalna z Polski.",
            "100% zdalnie na B2B.",
            "Współpracujemy zdalnie w całym zespole.",
            "Praca w pełni zdalna: tak.",
            "Tryb pracy: praca zdalna.",
            "Model pracy: zdalny.",
            "Praca całkowicie zdalna z dowolnego miejsca.",
            # Sklejone opisy HTML bez odstępu i weryfikacja dokładnego zakresu okna ±90 znaków
            "x" * 100 + " cultureFully remote work option " + "y" * 100,
            "x" * 100 + " PerksWork from home every day " + "y" * 100,
            "x" * 100 + " KrakówTryb pracy: ZdalnieAktualnie szukamy " + "y" * 100,
            "x" * 100 + " Praca w pełni zdalna w zespole " + "y" * 100,
            "Biuro w Krakowie, zespół marketingu.",
            "Oferujemy benefity i szkolenia.",
        ]
        for opis in opisy_probne:
            m_stary = _STARY_ZDALNA_TAK.search(opis)
            m_nowy = wzorce.szukaj("zdalna_tak", opis)
            self.assertEqual(
                (m_nowy.group(0), m_nowy.start(), m_nowy.end()) if m_nowy else None,
                (m_stary.group(0), m_stary.start(), m_stary.end()) if m_stary else None,
                f"Rozbieżność zakresu zdalna_tak dla: {opis!r}",
            )
        for opis in ("We operate remote-first.", "x" * 100 + " resultsRemote-first in EU " + "y" * 100):
            self.assertIsNotNone(_STARY_ZDALNA_TAK.search(opis))
            self.assertIsNone(wzorce.szukaj("zdalna_tak", opis))

    def test_parytet_fragmenty_tryb_geo_i_blokada_3b(self):
        zdania = [
            "This role is remote-first and supports EMEA time zone.",
            "Work authorization in Poland is required, no visa sponsorship.",
            "Praca stacjonarna w siedzibie firmy w Warszawie.",
            "Zespół produktowy rozwija aplikację mobilną dla klientów.",
            "Możliwość relokacji albo praca z domu (home office).",
            "Eligible to work as a contractor based in Europe.",
        ]
        tekst = " ".join(zdania)
        self.assertEqual(
            wzorce.fragmenty(tekst, wzorce.wzorzec("tryb_pracy")),
            wzorce.fragmenty(tekst, _STARY_TRYB),
        )
        self.assertEqual(
            wzorce.fragmenty(tekst, wzorce.wzorzec("geo")),
            wzorce.fragmenty(tekst, _STARY_GEO),
        )
        for powod in ("blokada: tryb", "niejasna lokalizacja", "geo", "geografia", "strefa czasowa", "wymóg: Klaviyo"):
            self.assertEqual(
                bool(wzorce.wzorzec("blokada_3b").search(powod)),
                bool(_STARY_BLOKADA_3B.search(powod)),
                powod,
            )

    def test_parytet_alarm_ai(self):
        probki = [
            {"title": "AI Automation Specialist", "desc": "opis"},
            {"title": "A.I. Consultant", "desc": "opis"},
            {"title": "A.I.x Consultant", "desc": "opis"},
            {"title": "GenAI Product Manager", "desc": "opis"},
            {"title": "Specjalista ds. automatyzacji procesów", "desc": "opis"},
            {"title": "Lider wdrożeń sztucznej inteligencji", "desc": "opis"},
            {"title": "Inżynier uczenia maszynowego", "desc": "opis"},
            {"title": "Trener generatywnej AI", "desc": "opis"},
            {"title": "Architekt agentów AI", "desc": "opis"},
            {"title": "AI Agents Lead", "desc": "opis"},
            {"title": "Prompt Engineer", "desc": "opis"},
            {"title": "No-code Builder", "desc": "opis"},
            {"title": "Low-code Developer", "desc": "opis"},
            {"title": "RPA Specialist", "desc": "opis"},
            {"title": "Marketing Manager", "desc": "AI " * 5},
            {"title": "Marketing Manager", "desc": "AI " * 4},
            {"title": "Marketing Manager", "desc": "automation GenAI LLM GPT automatyzacja"},
            {"title": "Marketing Manager", "desc": "mailchimp paid media email"},
            {"title": "Account Executive", "desc": "email campaign management"},
        ]
        for o in probki:
            raport.ALARM_AI.clear()
            raport.zbierz_alarm_ai(o)
            self.assertEqual(
                bool(raport.ALARM_AI),
                _stary_alarm_ai(o),
                f"Rozbieżność alarm_ai dla {o!r}",
            )


def konfiguruj(katalog, dodatek='', **progi):
    plik = po.konfiguracja(katalog=katalog, **progi) / 'odsiew.toml'
    plik.write_text(plik.read_text() + '\n' + dodatek)
    ust.wczytaj(str(plik))


def test_wzorce_z_toml_zmieniaja_bramki(tmp_path):
    konfiguruj(tmp_path, '''[wzorce]
zdalna_nie = ["tylko biuro w radomiu"]
zdalna_tak = ["pelna swoboda pracy"]
koncowki_firm = ["holding"]
firmy_blokowane = ["zla korpo"]
''')
    assert tryb_pracy.ocen({'opis': 'Tylko biuro w Radomiu.'}, {})['werdykt'] == 'nie_pasuje'
    assert tryb_pracy.ocen({'opis': 'Oferujemy pelna swoboda pracy.'}, {})['werdykt'] == 'pasuje'
    assert tryb_pracy.ocen({'opis': 'Fully remote team.'}, {})['werdykt'] == 'niepewne'
    assert bramki.duplikat_wyslanego({'Job Title': 'Manager', 'Company': 'Alfa'}, [
        {'id': 99, 'Job Title': 'Manager', 'Company': 'Alfa Holding', 'Status aplikacji': 'WYSŁANE'},
    ]) == 99
    assert 'zla korpo' in [n for _, n, _ in bramki.firmy_blokowane()]


def test_alarm_ai_z_toml(tmp_path):
    konfiguruj(tmp_path, '[alarm_ai]\ntytul = ["kwantow*"]\ntresc = ["agent"]\nprog_tresc = 2\n')
    for tytul, opis, oczekiwany in (('AI Lead', 'AI ' * 6, False), ('Kwantowy Doradca', 'opis', True),
                                   ('Manager', 'agent oraz drugi agent', True)):
        raport.ALARM_AI.clear()
        raport.zbierz_alarm_ai({'title': tytul, 'desc': opis})
        assert len(raport.ALARM_AI) == int(oczekiwany)
    raport.ALARM_AI.clear()


@pytest.mark.parametrize(('okno', 'wynik_hybrydy'), [(5, 'niepewne'), (80, 'pasuje')])
def test_okno_obecnosci(tmp_path, okno, wynik_hybrydy):
    konfiguruj(tmp_path, '[wzorce]\n'
                'zdalna_nie = ["wymagana praca z biura", "# dni z biura"]\n'
                'alternatywa_zdalna = ["lub zdaln*"]\n'
                '[wzorce_portali.pracuj]\nalternatywa_zdalna = ["lub zdaln*"]\n',
                okno_alternatywy_znakow=okno)
    assert ust.OKNO_ALTERNATYWY == okno
    opis = '3 dni z biura ' + 'a' * 30 + ' lub zdalnie'
    assert tryb_pracy.ocen({'opis': opis, 'zrodlo': 'czujka:pracuj'}, {})['werdykt'] == 'nie_pasuje'
    profil = {'preferencje': {'tryb_pracy': ['hybrydowa']}}
    opis = 'Wymagana praca z biura ' + 'a' * 30 + ' 1 dzień w miesiącu'
    assert tryb_pracy.ocen({'opis': opis}, profil)['werdykt'] == wynik_hybrydy


@pytest.mark.parametrize('dodatek', ['[wzorce]\nnieznany_klucz = ["x"]\n', '[alarm_ai]\nprog_tresc = -1\n'])
def test_nieprawidlowa_konfiguracja(tmp_path, dodatek):
    with pytest.raises(SystemExit):
        konfiguruj(tmp_path, dodatek)


def test_klucze_wzorcow_i_alarmu_ai_sa_w_panelu_i_zapisuja_do_odsiew_toml(tmp_path):
    from pomoc_ustawienia import kopia_wzorow, pola_formularza
    from automat import konfiguracja, stan, strona_ustawienia
    from automat.strona_widok import Widok

    nazwy = set(uk.po_nazwie())
    for klucz in (
        "wzorce.zdalna_nie",
        "wzorce.zdalna_tak",
        "wzorce.obecnosc_symboliczna",
        "wzorce.zdalna_gdziekolwiek",
        "wzorce.formula_pracuj_nie",
        "wzorce.tryb_pracy",
        "wzorce.geo",
        "wzorce.blokada_3b",
        "wzorce.koncowki_firm",
        "wzorce.firmy_blokowane",
        "alarm_ai.tytul",
        "alarm_ai.tresc",
        "alarm_ai.prog_tresc",
        "progi.okno_alternatywy_znakow",
    ):
        assert klucz in nazwy

    kon = konfiguracja.wczytaj(str(kopia_wzorow(tmp_path)))
    baza = stan.Stan(kon["sciezki.stan_db"])
    try:
        widok = Widok(kon, baza, "znacznik")
        html = strona_ustawienia.strona(widok, "odsiew", {})
        pola = pola_formularza(html, "ustawienia/odsiew")
        pola["alarm_ai.prog_tresc"] = ["3"]
        pola["alarm_ai.tytul"] = ["AI\nGenAI\nautomatyzacj*"]
        pola["wzorce.firmy_blokowane"] = ["zla firma"]
        odpowiedz = strona_ustawienia.obsluz_post(widok, ["odsiew"], pola)
        assert odpowiedz.kod == 303, odpowiedz.tresc[:400]
        assert odpowiedz.location.endswith("/ustawienia/odsiew?zapisano=1")
    finally:
        baza.zamknij()

    dane = tomllib.loads((tmp_path / "odsiew.toml").read_text(encoding="utf-8"))
    assert dane["alarm_ai"]["prog_tresc"] == 3
    assert dane["alarm_ai"]["tytul"] == ["AI", "GenAI", "automatyzacj*"]
    assert dane["wzorce"]["firmy_blokowane"] == ["zla firma"]


class TestPanelUstawieniaOdsiewu(Podstawa):
    def test_panel_zapisuje_wzorce_i_zmienia_ocene_trybu(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        pola = self.formularz('odsiew')
        pola.update({'alarm_ai.prog_tresc': ['3'], 'alarm_ai.tytul': ['AI\nGenAI\nautomatyzacj*'],
                     'wzorce.firmy_blokowane': ['zla firma'], 'progi.okno_alternatywy_znakow': ['77'],
                     'wzorce.tryb_hybrydowy': ['praca naprzemienna'], 'wzorce.tryb_stacjonarny': ['codzienność w siedzibie'],
                     'wzorce_portali.pracuj.tryb_hybrydowy': ['model mieszany']})
        kod, tresc, nag = self.post('ustawienia/odsiew', pola)
        self.assertEqual(kod, 303, tresc[:400])
        self.assertTrue(nag['Location'].endswith('/ustawienia/odsiew?zapisano=1'))
        dane = tomllib.loads(self.plik('odsiew.toml').read_text())
        self.assertEqual(dane['alarm_ai']['prog_tresc'], 3)
        self.assertEqual(dane['alarm_ai']['tytul'], ['AI', 'GenAI', 'automatyzacj*'])
        self.assertEqual(dane['progi']['okno_alternatywy_znakow'], 77)
        self.assertEqual(dane['wzorce']['firmy_blokowane'], ['zla firma'])

        ust.wczytaj(str(plik))
        for tryb, zdanie in (('hybrydowa', 'Praca naprzemienna'), ('stacjonarna', 'Codzienność w siedzibie')):
            self.assertEqual(tryb_pracy.ocen({'opis': zdanie}, {'preferencje': {'tryb_pracy': [tryb]}})['werdykt'], 'pasuje')
        kand = {'preferencje': {'tryb_pracy': ['hybrydowa']}}
        self.assertEqual(tryb_pracy.ocen({'opis': 'Model mieszany', 'zrodlo': 'czujka:pracuj'}, kand)['werdykt'], 'pasuje')
        self.assertEqual(tryb_pracy.ocen({'opis': 'Model mieszany', 'zrodlo': 'czujka:linkedin'}, kand)['werdykt'], 'niepewne')

    def test_profil_z_panelu_zmienia_ocene_i_limit_dojazdu(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        url = 'https://alfa.example/role'
        mapa = 'https://mapy.example/trasa'
        opis = 'Praca hybrydowa. Miejsce pracy: Wieliczka.'
        oferta = {'url': url, 'opis': opis}
        zrodla = {url: opis, mapa: 'Kraków — Wieliczka: 17 km'}
        dowod = {'tryby': ['hybrydowa'], 'cytat': 'Praca hybrydowa', 'zrodlo': url,
                 'pewnosc': 'wysoka', 'miasta': ['Wieliczka'], 'cytat_miejsca': 'Miejsce pracy: Wieliczka',
                 'km': 17, 'zrodlo_km': mapa, 'cytat_km': zrodla[mapa]}
        for tryb, miasto, km, wstepny, koncowy in (
            ('zdalna', 'Kraków', '20', 'nie_pasuje', 'nie_pasuje'),
            ('hybrydowa', 'Wieliczka', '0', 'pasuje', 'pasuje'),
            ('hybrydowa', 'Kraków', '15', 'niepewne', 'nie_pasuje'),
            ('hybrydowa', 'Kraków', '20', 'niepewne', 'pasuje'),
        ):
            with self.subTest(tryb=tryb, miasto=miasto, km=km):
                pola = self.formularz('profil')
                pola.update({'preferencje.tryb_pracy': [tryb], 'preferencje.miasto_pracy': [miasto],
                             'preferencje.maks_dojazd_km': [km]})
                kod, tresc, _ = self.post('ustawienia/profil', pola)
                self.assertEqual(kod, 303, tresc[:400])
                ust.wczytaj(str(plik), sciezka_automatu=str(self.plik('automat.toml')))
                wynik = tryb_pracy.ocen(oferta, ust.KANDYDAT)
                self.assertEqual(wynik['werdykt'], wstepny)
                if wynik['werdykt'] == 'niepewne':
                    wynik = tryb_pracy.z_dowodow(wynik, dowod, zrodla.__getitem__, oferta=oferta)
                self.assertEqual(wynik['werdykt'], koncowy)

    def test_panel_zmienia_etykiete_miejsca_pracy_dla_portalu(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        oferta = {'opis': 'Praca hybrydowa. Główna baza: Kraków.', 'zrodlo': 'czujka:pracuj'}
        profil = {'preferencje': {'tryb_pracy': ['hybrydowa'], 'miasto_pracy': 'Kraków'}}
        ust.wczytaj(str(plik))
        self.assertEqual(tryb_pracy.ocen(oferta, profil)['werdykt'], 'niepewne')
        pola = self.formularz('odsiew')
        pola['wzorce_portali.pracuj.etykieta_miejsca_pracy'] = ['Główna baza:']
        kod, tresc, _ = self.post('ustawienia/odsiew', pola)
        self.assertEqual(kod, 303, tresc[:400])
        ust.wczytaj(str(plik))
        self.assertEqual(tryb_pracy.ocen(oferta, profil)['werdykt'], 'pasuje')
        self.assertEqual(tryb_pracy.ocen({**oferta, 'zrodlo': 'czujka:linkedin'}, profil)['werdykt'], 'niepewne')

    def test_panel_zmienia_dowody_trybu_osobno_dla_portalu(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        przypadki = (
            ('adres_biura', 'Punkt zbiórki:', 'Fully remote. Punkt zbiórki: Łódź.', 'niepewne'),
            ('sygnaly_biurowe', 'centrum operacyjne', 'Fully remote. Spotkanie: centrum operacyjne.', 'niepewne'),
            ('sygnaly_hybrydy', 'tryb wahadłowy', 'Fully remote. Tryb wahadłowy.', 'niepewne'),
            ('wzmianka_zdalnosci', 'telework', 'Fully remote. Excluded: telework.', 'niepewne'),
            ('zaprzeczenie_trybu', 'excluded:', 'Excluded: fully remote.', 'nie_pasuje'),
            ('kontekst_poza_rola', 'Próba techniczna:', 'Próba techniczna: fully remote.', 'niepewne'),
        )
        pola = self.formularz('odsiew')
        for klucz, fraza, _, _ in przypadki:
            pola[f'wzorce_portali.pracuj.{klucz}'] = [fraza]
        kod, tresc, _ = self.post('ustawienia/odsiew', pola)
        self.assertEqual(kod, 303, tresc[:400])
        ust.wczytaj(str(plik))
        for klucz, _, opis, werdykt in przypadki:
            with self.subTest(klucz=klucz):
                self.assertEqual(tryb_pracy.ocen({'opis': opis, 'zrodlo': 'czujka:pracuj'}, {})['werdykt'], werdykt)
                self.assertEqual(tryb_pracy.ocen({'opis': opis, 'zrodlo': 'czujka:linkedin'}, {})['werdykt'], 'pasuje')

    def test_panel_zmienia_etykiety_i_metadane_zdalnosci(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        pola = self.formularz('odsiew')
        pola['wzorce.etykieta_zdalna'] = ['flex mode: anywhere']
        pola['wzorce.metadane_zdalne'] = ['distributed']
        pola['wzorce_portali.pracuj.etykieta_zdalna'] = ['setup: distributed']
        pola['wzorce_portali.pracuj.metadane_zdalne'] = ['telework']
        kod, tresc, _ = self.post('ustawienia/odsiew', pola)
        self.assertEqual(kod, 303, tresc[:400])
        ust.wczytaj(str(plik))

        for wspolne, portalu in (
            ({'opis': 'Flex mode: Anywhere'}, {'opis': 'Setup: Distributed'}),
            ({'work_mode': 'Distributed'}, {'work_mode': 'Telework'}),
        ):
            with self.subTest(wspolne=wspolne):
                self.assertEqual(tryb_pracy.ocen(wspolne, {})['werdykt'], 'pasuje')
                self.assertEqual(tryb_pracy.ocen({**wspolne, 'zrodlo': 'czujka:pracuj'}, {})['werdykt'], 'niepewne')
                self.assertEqual(tryb_pracy.ocen({**portalu, 'zrodlo': 'czujka:pracuj'}, {})['werdykt'], 'pasuje')

    def test_limit_ciala_trasy_odsiew_miesci_formularz(self):
        self.assertGreater(serwer_baza.limit_tresci(['ustawienia', 'odsiew'], serwer_strony.MAKS_CIALO), serwer_strony.MAKS_CIALO)


    def test_panel_zmienia_nowe_wzorce_trybu(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        przypadki = [
            ('etykieta_hybrydowa', 'Tryb pracy: naprzemiennie', {'opis': 'Tryb pracy: naprzemiennie'},
             'hybrydowa', 'niepewne', 'pasuje'),
            ('etykieta_stacjonarna', 'Tryb pracy: na miejscu', {'opis': 'Tryb pracy: na miejscu'},
             'stacjonarna', 'niepewne', 'pasuje'),
            ('metadane_hybrydowe', 'naprzemiennie', {'work_mode': 'naprzemiennie'},
             'hybrydowa', 'niepewne', 'pasuje'),
            ('metadane_stacjonarne', 'na miejscu', {'work_mode': 'na miejscu'},
             'stacjonarna', 'niepewne', 'pasuje'),
            ('otoczka_trybu', 'Inne role', {'opis': 'Inne role Fully remote'}, 'zdalna', 'pasuje', 'niepewne'),
            ('sekcje_otoczki_trybu', 'Technologie', {'opis': 'Technologie Fully remote'},
             'zdalna', 'pasuje', 'niepewne'),
            ('zdania_otoczki_trybu', 'klauzula informacyjna', {'opis': 'Klauzula informacyjna: fully remote.'},
             'zdalna', 'pasuje', 'niepewne'),
            ('naglowki_opisu_trybu', 'O roli', {'opis': 'ADVERTISEMENT Praca stacjonarna O roli Fully remote'},
             'zdalna', 'niepewne', 'pasuje'),
            ('alternatywa_trybu', 'zamiennie', {'opis': 'Fully remote zamiennie praca w biurze'},
             'zdalna', 'niepewne', 'pasuje'),
            ('kontekst_techniczny_trybu', 'Office', {'opis': 'Fully remote. Office.'},
             'zdalna', 'niepewne', 'pasuje'),
        ]

        def sprawdz(zrodlo, po_zapisie):
            for klucz, _, oferta, tryb, przed, po_zmianie in przypadki:
                with self.subTest(klucz=klucz, zrodlo=zrodlo, po_zapisie=po_zapisie):
                    profil = {'preferencje': {'tryb_pracy': tryb}}
                    wynik = tryb_pracy.ocen({**oferta, 'zrodlo': zrodlo}, profil)
                    self.assertEqual(wynik['werdykt'], po_zmianie if po_zapisie else przed)

        ust.wczytaj(str(plik))
        sprawdz('czujka:pracuj', False)
        for sekcja in ('wzorce_portali.pracuj', 'wzorce'):
            pola = self.formularz('odsiew')
            for klucz, fraza, *_ in przypadki:
                pola[f'{sekcja}.{klucz}'] = [fraza]
            kod, tresc, _ = self.post('ustawienia/odsiew', pola)
            self.assertEqual(kod, 303, tresc[:400])
            ust.wczytaj(str(plik))
            sprawdz('czujka:pracuj', True)
            sprawdz('czujka:linkedin', sekcja == 'wzorce')


    def test_panel_zmienia_lacznik_etykiety_dla_zrodla(self):
        plik = po.konfiguracja(katalog=self.dir) / 'odsiew.toml'
        oferta = {'opis': 'Work mode: Hybrid bądź Remote'}
        ust.wczytaj(str(plik))
        assert tryb_pracy.ocen(oferta, {})['werdykt'] == 'nie_pasuje'

        pola = self.formularz('odsiew')
        pola['wzorce_portali.pracuj.lacznik_etykiety_trybu'] = ['* bądź *']
        kod, tresc, _ = self.post('ustawienia/odsiew', pola)
        self.assertEqual(kod, 303, tresc[:400])
        ust.wczytaj(str(plik))
        assert tryb_pracy.ocen({**oferta, 'zrodlo': 'czujka:pracuj'}, {})['werdykt'] == 'pasuje'
        assert tryb_pracy.ocen({**oferta, 'zrodlo': 'czujka:linkedin'}, {})['werdykt'] == 'nie_pasuje'
