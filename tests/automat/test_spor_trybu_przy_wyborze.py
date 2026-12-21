"""Spór portalu z opisem o tryb pracy (D-2026-12-16-09): od zapisu odsiewu do pytania z przyciskami przy wyborze oferty.

Dane zmyślone; oceny liczy kod odsiewu, a wybór działa na bazach w pamięci, bez modelu i bez procesów.
"""

import json
from types import SimpleNamespace
from unittest import mock

import pytest

import pomoc
from test_tryb_z_portalu import BEZ_SLOW, DWA_TRYBY, JEDNO_HYBRID, ZDALNIE, Z, konto, wiersz  # noqa: F401  konto: fixture

from automat import przelicz_pytania_trybu, rozstrzygniecia as roz, stan as st, teczka, uruchom, wybor, wybor_trybu
from odsiew import przelicz_tryb, skrypt_ocena as so, skrypt_tryb, skrypt_zapis, tryb_pracy
from odsiew.oferta_format import ujednolic
from odsiew.po_odsiewie import powod_odsiewu, triaz_po_odsiewie

NIECZYTELNA = "nieczytelna"


def zapis(opis, work_mode, model):
    """Zapis odsiewu po kroku skryptu i modelu: `model` to (tryb, cytat), None bez modelu albo odpowiedź nieczytelna."""
    w = wiersz(opis, work_mode)
    wynik = {"odsiew": [], "status": "w grze", "profil": {"tryby": [Z]}}
    if isinstance(model, tuple):
        wynik["model"] = {"wartosci": {"work_mode": model[0], "work_mode_quote": model[1]}, "pewnosc": {"work_mode": {"min": 0.8}}}
    w[skrypt_zapis.POLE] = json.dumps(wynik)
    wynik["odsiew"] = przelicz_tryb.nowe_oceny(625, w)[0]
    if model == NIECZYTELNA:
        wynik["odsiew"].append(so.ocena(skrypt_tryb.TRYB, so.NIE_WIEM, "odpowiedź modelu nieczytelna", krok="model"))
    return wynik


def oferta(opis=ZDALNIE, work_mode="hybrid", model=None, **pola):
    z = zapis(opis, work_mode, model)
    return pomoc.oferta(**{"id": 77, "triaz": triaz_po_odsiewie(z, {}), "powod_odsiewu": powod_odsiewu(z), "opis": opis,
                           "work_mode": work_mode, "ocena_trybu": "", "odsiew_skryptem": json.dumps(z), "posted": "",
                           "pobrano": pomoc.DZIS.isoformat(), **pola})


@pytest.fixture
def swiat(konto, tmp_path):  # noqa: F811
    s = st.Stan(":memory:", 2, wyniki=tmp_path)
    yield SimpleNamespace(stan=s, wyniki=tmp_path,
                          kon=pomoc.kon(2, sciezki={"wyniki": str(tmp_path), "dane": "dane/przyklad", "stan_db": ":memory:"}))
    s.zamknij()


def wybierz(swiat, o, magazyn=None):
    return wybor_trybu.zatrzymaj(None, magazyn, swiat.stan, swiat.wyniki, o, "strona", dzis=pomoc.DZIS)


def pytania(swiat):
    return roz.otwarte(teczka.znajdz(swiat.wyniki, 625, 77), "tryb", wstrzymuje=True)


SPORY = [
    pytest.param(ZDALNIE, "hybrid", None, "w pełni zdalnie", id="bez modelu"),
    pytest.param(ZDALNIE, "hybrid", ("zdalna", "Pracujesz w pełni zdalnie"), "w pełni zdalnie", id="model przeczy portalowi"),
    pytest.param(ZDALNIE, "hybrid", (None, None), "w pełni zdalnie", id="model nie podał trybu"),
    pytest.param(ZDALNIE, "hybrid", NIECZYTELNA, "w pełni zdalnie", id="odpowiedź nieczytelna"),
    pytest.param(ZDALNIE, "office", None, "w pełni zdalnie", id="portal office"),
    pytest.param(JEDNO_HYBRID, "remote", ("hybrydowa", "Our hybrid cloud platform"), "hybrid cloud", id="portal remote"),
    pytest.param(DWA_TRYBY, "office", ("hybrydowa", "2 dni zdalnie"), "2 dni zdalnie", id="trzeci tryb w portalu"),
]


@pytest.mark.parametrize(("opis", "work_mode", "model", "z_opisu"), SPORY)
def test_spor_daje_pytanie_z_przyciskami_i_oboma_cytatami(swiat, opis, work_mode, model, z_opisu):
    o = oferta(opis, work_mode, model)
    assert wybierz(swiat, o) == wybor_trybu.PYTANIE
    assert swiat.stan.stan_wiersza(625, 77) == st.DECYZJA
    r, = pytania(swiat)
    cytat = r["z_czym_sie_kloci"]["cytat_strony"]
    assert f"ortal podaje „{work_mode}”" in cytat and z_opisu in cytat
    assert not any(x in cytat for x in ("→", "pewność modelu", "słowa kilku trybów"))
    assert [x["dzialanie"] for x in r["odpowiedzi"]] == ["zdalna", "nie_zdalna"]
    assert wybierz(swiat, o) == wybor_trybu.PYTANIE  # bez odpowiedzi wybór dalej stoi, bez drugiego pytania
    assert pytania(swiat) == [r]


@pytest.mark.parametrize(("opis", "work_mode", "model"), [
    (BEZ_SLOW, "", (None, None)), (DWA_TRYBY, "", ("hybrydowa", "2 dni zdalnie")), (BEZ_SLOW, "remote", None),
    (DWA_TRYBY, "remote", None), (JEDNO_HYBRID, "remote", ("zdalna", "")),
], ids=["portal milczy", "portal milczy, dwa tryby", "portal zdalny", "zgodne", "model zgodny z portalem"])
def test_bez_sporu_wybor_dziala_jak_dotad(swiat, opis, work_mode, model):
    assert wybierz(swiat, oferta(opis, work_mode, model)) == ""
    assert pytania(swiat) == []


def test_zgoda_wlasciciela_przepuszcza_i_nie_pyta_ponownie(swiat):
    o = oferta()
    assert wybierz(swiat, o) == wybor_trybu.PYTANIE
    kat = teczka.znajdz(swiat.wyniki, 625, 77)
    lista = roz.wczytaj(kat)
    lista[0]["odpowiedz"] = "zdalna"
    roz.zapisz(kat, lista)
    assert wybierz(swiat, o) == ""


@pytest.mark.parametrize(("ocena", "wynik"), [
    ({"werdykt": tryb_pracy.PASUJE, "cytat": "zdalnie"}, wybor_trybu.PYTANIE),
    ({"werdykt": tryb_pracy.NIEPEWNE, "cytat": ""}, wybor_trybu.PYTANIE),
    ({"werdykt": tryb_pracy.NIE_PASUJE, "cytat": "biuro"}, "tryb pracy nie pasuje do Profilu"),
])
def test_spor_wobec_starszej_oceny_agenta(swiat, ocena, wynik):
    assert wybierz(swiat, oferta(ocena_trybu=tryb_pracy.zapisz(ocena))) == wynik


@pytest.mark.parametrize("ustawienie", ["osobno", "kolejka"])
def test_bieg_automatu_pyta_zamiast_wybierac(swiat, ustawienie):
    o = oferta(model=("zdalna", "Pracujesz w pełni zdalnie"))
    if ustawienie == "kolejka":
        o["triaz"] = "KANDYDAT"
    z_kolejki = {k: v for k, v in o.items() if k != "odsiew_skryptem"}  # lista do wyboru nie ma wyniku odsiewu
    magazyn = SimpleNamespace(wiersz=lambda tab, nr: {**o, "tab": tab})
    uruchom.zapisz_wynik(swiat.stan, wybor.wybierz([z_kolejki], [], [], swiat.kon, dzis=pomoc.DZIS), magazyn=magazyn)
    assert swiat.stan.stan_wiersza(625, 77) == st.DECYZJA
    assert len(pytania(swiat)) == 1


def test_bieg_automatu_nie_pyta_o_oferte_bez_sporu(swiat):
    o = oferta(BEZ_SLOW, "", (None, None))
    uruchom.zapisz_wynik(swiat.stan, wybor.wybierz([o], [], [], swiat.kon, dzis=pomoc.DZIS))
    assert swiat.stan.stan_wiersza(625, 77) != st.DECYZJA


def test_ponowna_ocena_pytan_nie_rozstrzyga_sporu_za_wlasciciela(swiat):
    wybierz(swiat, oferta())
    agent = mock.Mock(side_effect=AssertionError("agent nie rozstrzyga sporu"))
    magazyn = mock.Mock()
    magazyn.wiersze_odsiewu.return_value = [{**wiersz(ZDALNIE, "hybrid", id_=77), "Triaż": "DO_POTWIERDZENIA_KRYTERIUM"}]
    liczby = przelicz_pytania_trybu.przelicz(magazyn, swiat.stan, swiat.wyniki, {}, agent)
    assert liczby == {"przed": 0, "zamkniete": 0, "zostaje": 0}
    assert len(pytania(swiat)) == 1 and swiat.stan.stan_wiersza(625, 77) == st.DECYZJA


def test_pracuj_zachowuje_tryb_ze_strony_i_z_listy():
    kol = {"tab": 624, "id": 5, "zrodlo": "czujka:pracuj", "url": "https://example.test/o", "tytul": "Specjalista",
           "firma": "Studio Gamma", "lokalizacja": "", "work_mode": "Praca hybrydowa"}
    _, r = ujednolic(kol, "Strona", {"jobposting": {"@type": "JobPosting", "jobLocationType": "TELECOMMUTE"}})
    assert r["tryb_z_portalu"] == "zdalna (TELECOMMUTE), Praca hybrydowa"
