"""Zmiany Profilu przed wyborem oferty i w trakcie rozstrzygnięcia triażu."""

import datetime
import json

import pytest

import pomoc_odsiew as po
from automat import pula_cyklu, rozstrzygniecia as roz, serwer_klik, stan as st, teczka, uruchom, wybor_trybu
from automat.preferencje_trybu import profil
from odsiew import przebieg, sprzecznosci_triazu, ustawienia as ust, wiersze
from pomoc import kon as konfiguracja_testowa

DZIS = datetime.date(2026, 11, 6)
BIURO = {"tryb_pracy": ["stacjonarna"], "miasto_pracy": "Kraków", "maks_dojazd_km": 10}
OPIS = "Analiza raportów i usprawnianie procesów. " * 4


@pytest.fixture
def magazyn(tmp_path, monkeypatch):
    po.konfiguracja([po.wiersz(1, tytul="Specjalista", firma="", opis=OPIS)],
                     katalog=tmp_path, prog_opisu_znakow=30)
    monkeypatch.setattr(ust.KON, "katalog", tmp_path, raising=False)
    monkeypatch.setattr(wiersze, "MAG", None)
    monkeypatch.setattr(wiersze, "TYLKO_ID", {625: {1}})
    monkeypatch.setattr(wiersze, "SCISLE_ID", True)
    wiersze.otworz(False)
    try:
        yield wiersze.MAG
    finally:
        wiersze.MAG.zamknij()


def zapisz_profil(magazyn, format_zapisu, preferencje, triaz):
    wynik = {"profil": profil({"preferencje": preferencje})}
    if format_zapisu == "skrypt":
        zapis = {"odsiew_skryptem": json.dumps({**wynik, "status": "w grze", "odsiew": []})}
    else:
        zapis = {"Ocena trybu pracy": json.dumps({**wynik, "werdykt": "pasuje"})}
    powod = "Sprzeczność triażu" if triaz == sprzecznosci_triazu.TRIAZ else "pasuje"
    wpis = {"id": 1, "Triaż": triaz, "Powód odsiewu": powod, **zapis}
    assert magazyn.zapisz_odsiew(625, [wpis]) == 0


def bieg():
    wynik = przebieg.Bieg()
    przebieg.tabela(625, wynik)
    przebieg.zapisz_reszte(wynik)
    return wynik.patches[625]


@pytest.mark.parametrize("format_zapisu", ["skrypt", "agent"])
@pytest.mark.parametrize("sciezka", ["reczna", "automatyczna"])
@pytest.mark.parametrize(("przed", "po_zmianie"), [
    ({}, BIURO),
    (BIURO, {**BIURO, "miasto_pracy": "Poznań"}),
    (BIURO, {**BIURO, "maks_dojazd_km": 20}),
])
def test_wybor_czeka_na_ponowny_odsiew(
    magazyn, tmp_path, monkeypatch, format_zapisu, sciezka, przed, po_zmianie,
):
    zapisz_profil(magazyn, format_zapisu, przed, "KANDYDAT")
    kandydat = {"preferencje": po_zmianie}
    monkeypatch.setattr(ust, "KANDYDAT", kandydat)
    monkeypatch.setattr("automat.potok.wczytaj_kandydata", lambda kon: kandydat)
    monkeypatch.setitem(ust.DANE, "odsiew", {"oferta_do_potwierdzenia": "kolejka"})
    po.atrapa_modelu_pol(monkeypatch)

    def ocena(o, kandydat, werdykt, powod):
        return {"id": o["id"], "Triaż": werdykt, "Powód odsiewu": powod}, "test"

    monkeypatch.setattr(przebieg, "ocen_kandydata", ocena)
    wyniki = tmp_path / "wyniki"
    kon = konfiguracja_testowa(sciezki={"wyniki": str(wyniki)})
    oferta = magazyn.wiersz(625, 1)
    stan = st.Stan(tmp_path / "stan.db", poziom=2, wyniki=wyniki)
    try:
        def wybierz():
            if sciezka == "reczna":
                return wybor_trybu.przy_kliku(kon, magazyn, stan, oferta, 625, 1, "panel", DZIS, "")
            uruchom._wybor_automatu(stan, {
                "data": DZIS.isoformat(), "do_potwierdzenia": [], "kolejka": [oferta],
            }, kon, magazyn)
            return stan.stan_wiersza(625, 1)

        assert wybierz() == (
            (409, "po zmianie Profilu tryb pracy czeka na ponowny odsiew")
            if sciezka == "reczna" else st.NOWA
        )
        assert pula_cyklu.pula_ponowien(ust.KON, 30, 30, DZIS)[625] == {1}
        assert [w["id"] for w in bieg()] == [1]
        odswiezona = magazyn.wiersz(625, 1)
        assert odswiezona["triaz"] == "KANDYDAT"
        assert json.loads(odswiezona["odsiew_skryptem"])["profil"] == profil(kandydat)
        assert pula_cyklu.pula_ponowien(ust.KON, 30, 30, DZIS)[625] == set()
        assert wybierz() == (None if sciezka == "reczna" else st.WYBRANA)
    finally:
        stan.zamknij()


@pytest.mark.parametrize("format_zapisu", ["skrypt", "agent"])
@pytest.mark.parametrize("scisle_id", [False, True])
def test_spor_triazu_czeka_na_odpowiedz(magazyn, tmp_path, monkeypatch, format_zapisu, scisle_id):
    if not scisle_id:
        monkeypatch.setattr(wiersze, "TYLKO_ID", None)
        monkeypatch.setattr(wiersze, "SCISLE_ID", False)
    zapisz_profil(magazyn, format_zapisu, {}, sprzecznosci_triazu.TRIAZ)
    kandydat = {"preferencje": BIURO}
    monkeypatch.setattr(ust, "KANDYDAT", kandydat)
    monkeypatch.setattr("automat.potok.wczytaj_kandydata", lambda kon: kandydat)
    monkeypatch.setattr(przebieg, "ocen_kandydata", lambda *a: pytest.fail("ocena oferty z otwartym sporem"))
    sciezki = {"wyniki": str(tmp_path / "wyniki"), "stan_db": str(tmp_path / "stan.db")}
    kon = konfiguracja_testowa(sciezki=sciezki)
    metryka = {"tab": 625, "id": 1, "firma": "", "tytul": "Specjalista"}
    kat = teczka.zaloz(tmp_path / "wyniki", metryka, "odsiew-triaz", DZIS)
    roz.zapisz(kat, [roz.utworz(
        id="triaz-1", krok="triaz", zrodlo="odsiew", rodzaj="sprzecznosc_triazu",
        dokument="CV", sporna_rzecz="SQL", z_czym_sie_kloci={"cytat_bazy": "Znam SQL."},
        odpowiedzi=[
            {"dzialanie": "kontynuuj", "etykieta": "Kontynuuj", "skutek": "Przetworzę ofertę."},
            {"dzialanie": "odrzuc", "etykieta": "Odrzuć", "skutek": "Odrzucę ofertę.", "wymaga_powodu": True},
        ],
        dodatkowe={"wybor_powodu": True},
    )])
    stan = st.Stan(sciezki["stan_db"])
    try:
        stan.przejdz(625, 1, st.DECYZJA, "odsiew", "Sprzeczność triażu", metryka)
    finally:
        stan.zamknij()
    wynik = magazyn.wiersz(625, 1)
    karta, = roz.otwarte(kat)
    assert pula_cyklu.pula_ponowien(ust.KON, 30, 30, DZIS)[625] == set()
    assert bieg() == []
    assert magazyn.wiersz(625, 1) == wynik
    assert roz.otwarte(kat) == [karta]

    starty = []
    monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda *args: starty.append(args))
    stan = st.Stan(sciezki["stan_db"])
    try:
        assert stan.stan_wiersza(625, 1) == st.DECYZJA
        pola = {f'odp_{karta["id"]}': "kontynuuj"}
        assert serwer_klik.obsluz_rozstrzygnij(kon, stan, 625, 1, pola, wynik, kto="agent")[0] == 409
        assert serwer_klik.obsluz_rozstrzygnij(kon, stan, 625, 1, pola, wynik)[0] == 303
        assert not roz.otwarte(kat)
        assert stan.stan_wiersza(625, 1) == st.WYBRANA
        assert starty == [(kon, 625, 1)]
    finally:
        stan.zamknij()


def test_wygaszanie_zachowuje_stary_worek_sprzecznosci(monkeypatch):
    from odsiew import sprzecznosci_triazu as sprzecznosci, worek

    zapis = []
    monkeypatch.setattr(worek, "wiek_dni", lambda _: ust.DNI_WYGASZENIA + 1)
    monkeypatch.setattr(worek, "zapisz", lambda tab, wpisy, **_: zapis.extend(wpisy))
    assert worek.wygaszanie(625, [
        {"id": 7, "Triaż": sprzecznosci.TRIAZ},
        {"id": 8, "Triaż": "DO_POTWIERDZENIA_KRYTERIUM"},
    ], False) == 1
    assert [w["id"] for w in zapis] == [8]


@pytest.mark.parametrize(("pole", "wpis", "cytat_bazy"), [
    ("triaz.wymogi.swiadome_braki", "SQL", "Na co dzień korzystam z SQL."),
    ("triaz.jezyk.poziomy", "niemiecki B2", "Niemiecki: A1"),
])
@pytest.mark.parametrize("cytat_strony", ["Wymagany poziom praktyczny.", ""])
def test_panel_pokazuje_zapisana_karte_sporu_triazu(tmp_path, pole, wpis, cytat_bazy, cytat_strony):
    """Karta zapisana przed usunięciem triażu (ten sam kształt) dalej ma pełny widok w panelu."""
    from automat import oferta_rozstrzygniecia

    metryka = {"tab": 625, "id": 1, "firma": "Firma", "tytul": "Specjalista"}
    kat = teczka.zaloz(tmp_path / "wyniki", metryka, "odsiew-triaz", DZIS)
    kloci = {"cytat_bazy": cytat_bazy, "uwaga_filtra": f"Pole konta {pole} jest sprzeczne z bazowym CV."}
    if cytat_strony:
        kloci["cytat_strony"] = cytat_strony
    roz.zapisz(kat, [roz.utworz(
        id="triaz-abc", krok="triaz", zrodlo="odsiew", rodzaj="sprzecznosc_triazu", dokument="CV",
        sporna_rzecz=wpis, z_czym_sie_kloci=kloci, dodatkowe={"wybor_powodu": True},
        odpowiedzi=[
            {"dzialanie": "kontynuuj", "etykieta": "Kontynuuj z tą ofertą", "skutek": "Przetworzę ofertę."},
            {"dzialanie": "odrzuc", "etykieta": "Odrzuć ofertę", "skutek": "Odrzucę ofertę.", "wymaga_powodu": True},
        ],
    )])

    panel = oferta_rozstrzygniecia.karta_rozstrzygniec(kat, 625, 1, "znacznik", True)

    assert "Wpis w ustawieniach triażu" in panel and "Co mówi bazowe CV" in panel
    assert wpis in panel and cytat_bazy in panel
    assert pole in panel
    assert ("Co mówi ogłoszenie" in panel) == bool(cytat_strony)
    if cytat_strony:
        assert cytat_strony in panel
    assert 'name="powod_triaz-abc"' in panel
    assert 'name="odp_triaz-abc" value="odrzuc"' in panel
