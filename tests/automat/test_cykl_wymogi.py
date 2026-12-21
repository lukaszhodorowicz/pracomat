"""Krok cyklu „wymogi”: miejsce w kolejności, pula nowych ofert, statusy z podprocesu, próba na sucho, etykiety i blokowanie wyboru."""

import datetime
import json
import types
from pathlib import Path

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
import pomoc_odsiew as po
from automat import cykl, cykl_wymogi, dziennik_slowa, pula_cyklu, strona_dziennik_historia
from automat import stan as st


def test_wymogi_stoja_po_pytaniach_o_tryb_i_przed_ocena():
    assert cykl.KROKI.index("pytania_trybu") < cykl.KROKI.index("wymogi") == cykl.KROKI.index("ocena") - 1
    assert cykl.ZALEZNOSCI["wymogi"] == "pytania_trybu"
    assert cykl.ZALEZNOSCI["ocena"] == "wymogi"


def test_etykiety_kroku():
    assert dziennik_slowa.KROKI_SZUKANIA["wymogi"] == "Wyciąganie wymogów z ogłoszeń"
    assert strona_dziennik_historia.KROKI_KROTKIE["wymogi"] == "Wymogi"


class Kon(types.SimpleNamespace):
    def __getitem__(self, klucz):
        return self.dane["sciezki"][klucz.split(".", 1)[1]]


def pobrano(godzin_temu):
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=godzin_temu)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def kon(tmp_path):
    kat = po.konfiguracja([
        po.wiersz(5, pobrano=pobrano(1), triaz="KANDYDAT"),
        po.wiersz(6, pobrano="2026-08-01T10:00:00Z", triaz="KANDYDAT"),  # już w bazie: nie przeliczamy
        po.wiersz(8, pobrano="2026-08-02T10:00:00Z", triaz="KANDYDAT"),  # stara, ale przywrócona przez ocenę trybu
    ], katalog=tmp_path)
    return Kon(
        dane={"magazyn": "sqlite", "sqlite": {"plik": str(kat / "oferty.db"), "tabele": [625, 624]},
              "sciezki": {"stan_db": str(tmp_path / "stan.db")}, "auto_odrzut_powody": []},
        tabele=[625, 624], poziom=1,
    )


def test_pula_to_okno_nowych_i_oferty_przywrocone_przez_ocene_trybu(kon):
    assert pula_cyklu.pula_wymogow(kon, 24) == {625: {5}, 624: set()}
    stan = st.Stan(kon["sciezki.stan_db"])
    stan.przejdz(625, 8, st.NOWA, st.ZRODLO_PRZELICZENIA_TRYBU)
    stan.przejdz(625, 6, st.NOWA, "odsiew")
    stan.zamknij()
    assert pula_cyklu.pula_wymogow(kon, 24) == {625: {5, 8}, 624: set()}


def test_brak_bazy_ofert_to_pusta_pula(kon, tmp_path):
    kon.dane["sqlite"]["plik"] = str(tmp_path / "brak.db")
    assert pula_cyklu.pula_wymogow(kon, 24) == {}


class Podproces:
    def __init__(self, wynik=None, kod=0):
        self.wynik, self.kod, self.arg = wynik, kod, None

    def __call__(self, arg):
        self.arg = arg
        if self.wynik is not None:
            Path(arg[arg.index("--wynik-json") + 1]).write_text(json.dumps(self.wynik), encoding="utf-8")
        return self.kod


@pytest.fixture
def atrapa_cyklu(tmp_path, monkeypatch):
    monkeypatch.setattr(cykl_wymogi, "pula_wymogow", lambda kon, godziny: {625: {3, 1}, 624: set()})
    return types.SimpleNamespace(
        kon=None, tmp=tmp_path, okno_godzin=lambda: 24, odsiew_toml=tmp_path / "odsiew.toml",
        a=types.SimpleNamespace(config=str(tmp_path / "automat.toml"), na_sucho=False),
    )


def zegar(*chwile):
    return iter(chwile).__next__


@pytest.mark.parametrize("status, kod", [("ok", 0), ("pominiety", 0), ("ostrzezenie", 3), ("blad", 1)])
def test_krok_przekazuje_pule_i_status_z_liczba_ofert_i_czasem(atrapa_cyklu, status, kod):
    p = Podproces({"status": status, "uwagi": "zapisano wymogi dla ofert: 2"}, kod)
    wynik = cykl_wymogi.krok_cyklu(atrapa_cyklu, p, zegar(10.0, 52.4))
    assert wynik == (status, kod, "zapisano wymogi dla ofert: 2; ofert z okna nowych: 2, wróciły: 0, czas: 42 s")
    assert p.arg[0] == "odsiew.wymogi_uruchom" and "--na-sucho" not in p.arg
    assert p.arg[p.arg.index("--config-automatu") + 1] == str(atrapa_cyklu.tmp / "automat.toml")
    assert json.loads(Path(p.arg[p.arg.index("--tylko-id") + 1]).read_text(encoding="utf-8")) == {"625": [1, 3], "624": []}


def test_na_sucho_przekazuje_tryb(atrapa_cyklu):
    atrapa_cyklu.a.na_sucho = True
    p = Podproces({"status": "na_sucho", "uwagi": "ofert do odczytu wymogów: 2"})
    assert cykl_wymogi.krok_cyklu(atrapa_cyklu, p, zegar(0.0, 1.0))[0] == "na_sucho"
    assert "--na-sucho" in p.arg


def test_podproces_bez_wyniku_to_blad(atrapa_cyklu):
    status, kod, uwagi = cykl_wymogi.krok_cyklu(atrapa_cyklu, Podproces(kod=1), zegar(0.0, 1.0))
    assert (status, kod) == ("blad", 1) and "bez wyniku" in uwagi


@pytest.mark.parametrize("status, ocena", [
    ("blad", "zalezny"), ("pominiety", "ok"), ("ostrzezenie", "ok"), ("na_sucho", "ok"),
])
def test_tylko_blad_wymogow_blokuje_ocene(status, ocena):
    c = cykl.Cykl.__new__(cykl.Cykl)
    c.statusy, c.a, wiersze = {"pytania_trybu": "ok"}, types.SimpleNamespace(na_sucho=True), []
    c.zapisz = lambda krok, status, *_: wiersze.append((krok, status))
    c.krok("wymogi", lambda: (status, "-", ""))
    c.krok("ocena", lambda: ("ok", 0, ""))
    assert wiersze == [("wymogi", status), ("ocena", ocena)]


def test_stan_bez_schematu_nie_ma_ofert_przywroconych(kon):
    import sqlite3
    sqlite3.connect(kon["sciezki.stan_db"]).execute("create table cykle (id integer)").connection.close()
    assert pula_cyklu.pula_wymogow(kon, 24) == {625: {5}, 624: set()}
