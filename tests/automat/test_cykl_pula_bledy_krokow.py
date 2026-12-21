"""Błąd dostawcy modelu kończy krok statusem „blad” przy każdym ustawieniu puli, jak przed liczeniem kilku ofert naraz.

Zwykły błąd jednej oferty (np. ValueError z odpowiedzi modelu) nie zatrzymuje pozostałych ofert kroku.
Sprawdzane kroki: ocena (pierwsze sprawdzenie procentu), drugie sprawdzenie i pytania o tryb.
"""

from threading import Barrier, Event, Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import pomoc
from automat import cykl_pula_modelu
from automat.cykl_pula_modelu import PraceOfert, PulaModelu
from odsiew.ustawienia import brama_modelu

BladModelu = brama_modelu.BladModelu
POWOD = "model nie odpowiedział po 3 próbach"


def _bieg_oceny(tmp_path, monkeypatch, limit, blad):
    """Cykl z atrapami modeli; druga ocena procentu rzuca `blad`. Zwraca wyniki kroków i procenty ofert."""
    from test_cykl_rownolegly import _atrapy_modeli, _oferta_czujki, _przygotuj_srodowisko, SterowanyZegar
    from automat import bezpiecznik, cykl, cykl_rownolegly, konfiguracja
    from automat.magazyn import Magazyn
    from czujka.oferta import Wynik
    from odsiew import dopasowanie_magazyn, koszty, tryb_pracodawcy

    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    monkeypatch.setattr(tryb_pracodawcy, "odczytaj_dla_kanalu", lambda *a, **kw: None)
    monkeypatch.setattr(bezpiecznik, "obciazenie", lambda: 0)
    monkeypatch.setattr(bezpiecznik, "wolna_pamiec_mb", lambda: 10000)
    monkeypatch.setattr(cykl_rownolegly.PulaModelu, "dla_biegu", classmethod(
        lambda cls, ust, rownolegle=True, **kw: cls(limit if rownolegle else 1, **kw)))
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    stan, atrapy = _atrapy_modeli(SterowanyZegar(0))
    oferty = [_oferta_czujki("himalayas", f"o-{i}", f"Senior AI Product Manager {i}", f"Fikcyjna Spółka {i}") for i in range(4)]
    ocen = atrapy["ocen_wymogi"]
    zamek = Lock()
    wywolania = []

    def ocen_z_bledem(*a, **kw):
        with zamek:
            wywolania.append(1)
            nr = len(wywolania)
        if nr == 2:
            raise blad
        return ocen(*a, **kw)

    def czujka(sesja, *_):
        wynik = Wynik("himalayas", tabela=625, pobrane=len(oferty), oferty=oferty)
        sesja.zapisz_porcje(wynik, oferty)
        return [wynik], 0

    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[])
    bieg = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    bieg.tmp = tmp_path
    try:
        wyniki = cykl_rownolegly.uruchom(
            bieg, ustawienia=cykl_rownolegly.UstawieniaBiegu(czujka_fn=czujka, **{**atrapy, "ocen_wymogi": ocen_z_bledem}),
        )
    finally:
        bieg.baza.zamknij()
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        oceny = [dopasowanie_magazyn.odczytaj(w) for w in magazyn.wiersze_odsiewu(625)]
    finally:
        magazyn.zamknij()
    return wyniki, oceny, len(wywolania)


@pytest.mark.parametrize("limit", [1, 3])
def test_ocena_blad_dostawcy_konczy_krok_statusem_blad(tmp_path, monkeypatch, limit):
    wyniki, oceny, wywolania = _bieg_oceny(tmp_path, monkeypatch, limit, BladModelu(POWOD))
    status, kod, uwagi = wyniki["ocena"][:3]
    assert (status, kod) == ("blad", 1), wyniki["ocena"]
    assert POWOD in uwagi
    assert wywolania <= limit + 1  # po błędzie krok nie bierze nowych ofert, tylko kończy trwające
    assert not any(o and o.get("stan") == "blad_oceny" for o in oceny)  # oferta bez błędnej oceny wraca w następnym cyklu


@pytest.mark.parametrize("limit", [1, 3])
def test_ocena_blad_jednej_oferty_nie_zatrzymuje_pozostalych(tmp_path, monkeypatch, limit):
    wyniki, oceny, wywolania = _bieg_oceny(tmp_path, monkeypatch, limit, ValueError("zła odpowiedź"))
    assert wyniki["ocena"][0] == "ok", wyniki["ocena"]
    assert wywolania == 4
    assert sum(bool(o) and o.get("stan") == "ok" for o in oceny) == 3


def _drugie_sprawdzenie(monkeypatch, pula, model):
    """Uruchamia drugie sprawdzenie sześciu ofert z atrapą modelu; zwraca wynik i zapisane oferty."""
    from odsiew import ocena_uruchom_ponowne as ponowne

    zapisane = []
    monkeypatch.setattr(ponowne.zapis, "odczytaj", lambda w: {"pozycje": [
        {"nr": 1, "typ": "wymagany", "wymog": f"Wymóg oferty {w['id']}", "znak": "⚠️"}]})
    monkeypatch.setattr(ponowne, "sprawdz_wymogi", lambda paczka, *_a, **_kw: model(int(paczka[0]["wymog"].split()[-1])))
    monkeypatch.setattr(ponowne, "zastosuj_wyniki", lambda pozycje, wyniki, _i: (pozycje, 1))
    monkeypatch.setattr(ponowne, "_przelicz", lambda *_a: {})
    monkeypatch.setattr(ponowne.zapis, "zaktualizuj_wynik", lambda *_a, **_kw: {})
    monkeypatch.setattr(ponowne.zapis, "tekst_oceny", lambda _w: "")

    def zapisz(_mag, _tab, w, *_a, **_kw):
        zapisane.append(w["id"])
        return ponowne.zapis_oceny.ZAPISANA

    monkeypatch.setattr(ponowne.zapis_oceny, "zapisz_ocene", zapisz)
    brama = SimpleNamespace(zapytaj_model=lambda *a, **kw: None, BladModelu=BladModelu)
    cele = [(625, {"id": i, "Company": f"Firma {i}"}) for i in range(6)]
    wynik = ponowne.wykonaj_ponowne(
        None, cele, SimpleNamespace(dane={}), {1: {}}, "w2", "model", brama, {},
        sprawdz_serwer=lambda: "", pula=pula,
    )
    return wynik, sorted(zapisane)


@pytest.mark.parametrize("pula", [None, 1, 3], ids=["poza-cyklem", "naraz-1", "naraz-3"])
def test_drugie_sprawdzenie_blad_dostawcy_daje_status_blad(monkeypatch, pula):
    """Przy puli 3 oferty 0 i 1 trwają, aż pula zapisze błąd oferty 2 (sygnał zdarzeniem, nie zegarem).

    Bez tego wątki ofert 0 i 1 mogły skończyć i wziąć 3, 4 i 5, zanim wątek oferty 2 zdążył rzucić błąd,
    a wynik testu zależał od kolejności wątków.
    """
    blad_zapisany = Event()
    po_pracy = PraceOfert._po_pracy

    def po_pracy_z_sygnalem(self, f):
        po_pracy(self, f)
        if self.blad is not None:
            blad_zapisany.set()

    monkeypatch.setattr(PraceOfert, "_po_pracy", po_pracy_z_sygnalem)

    def model(nr):
        if nr == 2:
            raise BladModelu(POWOD)
        if pula == 3:
            assert blad_zapisany.wait(10), "pula nie zapisała błędu oferty 2 (zakleszczenie)"
        return {1: {"ocena": "✅"}}

    wynik, zapisane = _drugie_sprawdzenie(monkeypatch, pula and PulaModelu(pula), model)
    assert wynik["status"] == "blad" and wynik["powod"] == POWOD
    assert zapisane == [0, 1]  # trwające się kończą, po błędzie żadna nowa oferta nie rusza


def test_drugie_sprawdzenie_po_bledzie_konczy_trwajace_i_nie_bierze_nowych(monkeypatch):
    start = Barrier(3)
    zwolnij = Event()
    wywolania = []
    dokoncz = PraceOfert.dokoncz

    def dokoncz_po_bledzie(self):
        zwolnij.set()
        return dokoncz(self)

    monkeypatch.setattr(PraceOfert, "dokoncz", dokoncz_po_bledzie)

    def model(nr):
        wywolania.append(nr)
        start.wait(3)
        if nr == 0:
            raise BladModelu(POWOD)
        assert zwolnij.wait(3)
        return {1: {"ocena": "✅"}}

    wynik, zapisane = _drugie_sprawdzenie(monkeypatch, PulaModelu(3), model)
    assert wynik["status"] == "blad" and wynik["powod"] == POWOD
    assert sorted(wywolania) == [0, 1, 2]
    assert zapisane == [1, 2]


@pytest.mark.parametrize("pula", [None, 1, 3], ids=["poza-cyklem", "naraz-1", "naraz-3"])
def test_drugie_sprawdzenie_zla_odpowiedz_jednej_oferty_nie_zatrzymuje_pozostalych(monkeypatch, pula):
    def model(nr):
        if nr == 2:
            raise ValueError("zła odpowiedź")
        return {1: {"ocena": "✅"}}

    wynik, zapisane = _drugie_sprawdzenie(monkeypatch, pula and PulaModelu(pula), model)
    assert wynik["status"] == "ok" and wynik["ponowione_oferty"] == 5
    assert zapisane == [0, 1, 3, 4, 5]


def _krok_pytan(tmp_path, monkeypatch, limit, agent):
    """Krok pytań o tryb cyklu dla czterech ofert z otwartym pytaniem; zwraca zapisany wynik kroku."""
    from automat import cykl_etap_czujka, logowanie_chatgpt, pula_cyklu, rozstrzygniecia as roz
    from automat import rozstrzygniecia_kroki as rk, stan as st, teczka, wybor_trybu
    from odsiew import przebieg, tryb_agent

    monkeypatch.setattr(przebieg, "kanal_recon", Mock(return_value={"ats": "ATS", "kanal_url": "https://firma.test/kariera"}))
    monkeypatch.setattr(logowanie_chatgpt, "wylogowany", lambda *_a: False)
    monkeypatch.setattr(pula_cyklu, "_przywrocone_przez_tryb", lambda _kon: set())
    monkeypatch.setattr(tryb_agent, "AgentTrybu", lambda _budzet: agent)
    stan = st.Stan(tmp_path / "stan.db")
    oferty = []
    for i in range(1, 5):
        o = pomoc.oferta(id=i, opis="Create reports.")
        oferty.append(o)
        kat = teczka.zaloz(tmp_path, o, wybor_trybu.BIEG, pomoc.DZIS)
        roz.zapisz(kat, [rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=o), "", nr=1)])
        stan.przejdz(o["tab"], i, st.DECYZJA, "test", wybor_trybu.PYTANIE, o)
    stan.zamknij()
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [
        {"id": o["id"], "Job Description": o["opis"], "Triaż": "KANDYDAT"} for o in oferty
    ]
    magazyn.zapisz_odsiew.return_value = 0
    kon = type("Kon", (), {"dane": {}, "poziom": None,
                           "__getitem__": lambda _s, k: {"sciezki": {"stan_db": str(tmp_path / "stan.db"), "wyniki": str(tmp_path)}}[k]})()
    cykl = SimpleNamespace(a=SimpleNamespace(na_sucho=False), kon=kon, tmp=tmp_path)
    zapis = {}
    koord = SimpleNamespace(
        rozpocznij_krok=lambda _k: None, zegar=lambda: 0.0, powiadom_nowe=lambda *a, **kw: None,
        pula_modelu=PulaModelu(limit),
        zapisz_wynik_kroku=lambda _c, _w, krok, *wynik: zapis.update({krok: wynik}),
    )
    cykl_etap_czujka.watek_pytania_trybu(cykl, magazyn, koord, SimpleNamespace(pytania_trybu_fn=None), {}, set())
    return zapis["pytania_trybu"]


def _agent_trybu(blad):
    def agent(oferta, wynik):
        if oferta["id"] == 2:
            raise blad
        return {**wynik, "agent": True}

    return Mock(side_effect=agent, uzyto=0)


@pytest.mark.parametrize("limit", [1, 3])
def test_pytania_trybu_blad_dostawcy_konczy_krok_statusem_blad(tmp_path, monkeypatch, limit):
    status, kod, uwagi, *_ = _krok_pytan(tmp_path, monkeypatch, limit, _agent_trybu(BladModelu(POWOD)))
    assert (status, kod) == ("blad", 1)
    assert POWOD in uwagi


@pytest.mark.parametrize("limit", [1, 3])
def test_pytania_trybu_blad_jednej_oferty_nie_zatrzymuje_pozostalych(tmp_path, monkeypatch, limit):
    agent = _agent_trybu(ValueError("zła odpowiedź"))
    status, kod, uwagi, *_ = _krok_pytan(tmp_path, monkeypatch, limit, agent)
    assert (status, kod) == ("ok", 0)
    assert agent.call_count == 4
    assert uwagi.startswith("pytań o tryb: przed 4")


def test_kolejka_nie_ma_osobnej_sciezki_dla_jednej_oferty():
    """Ustawienie 1 liczy w wątku kroku, bez puli wątków, a wyjątek oferty trafia od razu do kroku."""
    with PraceOfert(cykl_pula_modelu.PulaModelu(1)) as prace:
        assert prace.executor is None
        with pytest.raises(BladModelu):
            list(prace.wykonaj(lambda nr: (_ for _ in ()).throw(BladModelu(POWOD)) if nr == 1 else nr, range(3)))
