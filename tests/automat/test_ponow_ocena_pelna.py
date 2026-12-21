"""Testy ręcznej ponownej oceny (4 kroki, bez sieci) i rozszerzonych pul cyklu (cv-match-219)."""

from __future__ import annotations

import datetime
import json
import types
from pathlib import Path
from unittest import mock

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
import pomoc_odsiew as po
from automat import (
    blokada,
    cykl,
    cykl_ocena,
    cykl_wymogi,
    konfiguracja,
    oferta_ekran,
    oferty_magazyn as om,
    oferty_stan,
    oferty_wszystkie,
    ponow_triaz,
    ponow_triaz_panel,
    ponow_triaz_wynik as wynik_mod,
    pula_cyklu,
    stan as st,
    strona,
)
from automat.magazyn_sqlite import MagazynSqlite
from automat.oferty_filtry import Filtry
from automat.strona_widok import Widok
from odsiew import dopasowanie_magazyn as dm, ocena_uruchom, wymogi_magazyn, wymogi_uruchom
from odsiew.nieocenione import NIEOCENIONA, POWOD
from odsiew.wymogi_wynik import WERSJA_ZAPYTANIA, hash_wejscia_tekstu

W_GRZE = json.dumps({"status": "w grze", "odsiew": [{"kryterium": "tryb pracy", "decyzja": "przechodzi", "krok": 1}]})
POLA_OK = json.dumps({"metoda": "Strona (tylko blok JobPosting schema.org)", "pola": {}})
WYMOGI_OK = json.dumps({
    "stan": "ok",
    "wersja_zapytania": WERSJA_ZAPYTANIA,
    "hash_wejscia": "h",
    "kluczowe": ["Automatyzacja procesów", "Integracje API"],
    "mile_widziane": [],
})
DOP_OK = json.dumps({
    "stan": "ok",
    "procent": 82,
    "liczby": {"mocne": 2, "czesciowe": 0, "braki": 0, "nie_dotyczy": 0},
    "pozycje": [],
    "hash_wymogow": dm.skrot([
        {"typ": "kluczowy", "tekst": "Automatyzacja procesów"},
        {"typ": "kluczowy", "tekst": "Integracje API"},
    ]),
    "wersja_koszykow": "v1",
    "model": "test-model",
})


def _pobrano_dni_temu(dni: int) -> str:
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=dni)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _dzien_temu(dni: int) -> str:
    return (datetime.date.today() - datetime.timedelta(days=dni)).isoformat()


class _Kon(types.SimpleNamespace):
    def __getitem__(self, k: str):
        return self.dane[k] if "." not in k else self.dane[k.split(".", 1)[0]][k.split(".", 1)[1]]


def _kon(tmp_path: Path, *, okno_dni: int = 7, limit_ponowien: int = 50):
    cfg = tmp_path / "automat.toml"
    odsiew_toml = tmp_path / "odsiew.toml"
    odsiew_toml.write_text("[progi]\nokno_nowych_h = 24\n", encoding="utf-8")
    dane = {
        **konfiguracja.DOMYSLNE,
        "poziom": 1,
        "magazyn": "sqlite",
        "okno_dni": okno_dni,
        "limit_ponowien_triazu": limit_ponowien,
        "sqlite": {"plik": str(tmp_path / "oferty.db"), "tabele": [625, 624]},
        "sciezki": {
            "repo": str(tmp_path),
            "dane": str(tmp_path / "dane"),
            "wyniki": str(tmp_path / "wyniki"),
            "stan_db": str(tmp_path / "stan.db"),
            "odsiew": str(odsiew_toml),
        },
        "strona": {"token": "tok"},
        "auto_odrzut_powody": [],
    }
    cfg.write_text('magazyn = "sqlite"\n', encoding="utf-8")
    return _Kon(
        plik=cfg,
        katalog=tmp_path,
        dane=dane,
        tabele=[625, 624],
        poziom=1,
        systemy={},
    )


def _wstaw(kon, wiersze: list[dict]) -> None:
    mag = MagazynSqlite(kon)
    try:
        for tab, w in wiersze:
            mag.wstaw(tab, [w], zachowaj_id=True)
            nadpisz = {}
            for pole, kol in (
                ("oferta_pola", "Oferta pola"),
                ("odsiew_skryptem", "odsiew_skryptem"),
                ("wymogi", "Wymogi"),
                ("dopasowanie", "Dopasowanie wymogów"),
            ):
                if pole in w:
                    nadpisz[kol] = w[pole]
            if nadpisz:
                mag.zapisz_odsiew(tab, [{"id": w["id"], **nadpisz}])
    finally:
        mag.zamknij()


def _widok(kon, stan_db: st.Stan) -> Widok:
    return Widok(kon=kon, s=stan_db, zn=strona.znacznik("tok"), aktywna=True)


@pytest.mark.parametrize(
    ("oferta", "stan", "oczekiwane"),
    [
        ({"triaz": NIEOCENIONA, "powod_odsiewu": POWOD, "status": ""}, st.NOWA, True),
        ({"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": "bezpiecznik: limit", "status": ""}, st.NOWA, True),
        ({"triaz": "", "powod_odsiewu": "", "status": ""}, st.NOWA, True),
        (
            {"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": "brak/za krótki opis — oceń ręcznie", "status": ""},
            st.NOWA,
            True,
        ),
        ({"triaz": "KANDYDAT", "ocena": "", "status": ""}, st.NOWA, True),
        ({"triaz": "SZKOLENIE_AI", "ocena": "", "status": ""}, st.NOWA, True),
        ({"triaz": "DO_POTWIERDZENIA_KRYTERIUM", "odsiew_skryptem": W_GRZE, "ocena": "", "status": ""}, st.NOWA, True),
        (
            {"triaz": "KANDYDAT", "ocena": "", "dopasowanie": json.dumps({"stan": "blad_oceny"}), "status": ""},
            st.NOWA,
            True,
        ),
        ({"triaz": "KANDYDAT", "ocena": "", "status": ""}, st.POMINIETA, True),
        # Niekwalifikujące się:
        ({"triaz": "KANDYDAT", "ocena": "82% (z wymogów: 2 pełnych)", "status": ""}, st.NOWA, False),
        ({"triaz": "KANDYDAT", "ocena": "", "dopasowanie": DOP_OK, "status": ""}, st.NOWA, False),
        ({"triaz": "ODRZUC", "powod_odsiewu": "tryb nie pasuje", "status": ""}, st.NOWA, False),
        ({"triaz": "DO_POTWIERDZENIA_TRYB", "powod_odsiewu": "opis zapowiada elastyczną", "status": ""}, st.NOWA, False),
        ({"triaz": "DO_POTWIERDZENIA_WYMOG", "powod_odsiewu": "brak narzędzia", "status": ""}, st.NOWA, False),
        ({"triaz": "", "status": "WYSŁANE 2026-12-10"}, st.NOWA, False),
        ({"triaz": NIEOCENIONA, "status": "ODRZUCONE 2026-12-10"}, st.NOWA, False),
        ({"triaz": NIEOCENIONA, "status": ""}, st.ODRZUCONA, False),
        ({"triaz": NIEOCENIONA, "status": ""}, st.WYBRANA, False),
        ({"triaz": NIEOCENIONA, "status": ""}, st.CV_W_TOKU, False),
        ({"triaz": NIEOCENIONA, "status": ""}, st.CV_GOTOWE, False),
        ({"triaz": NIEOCENIONA, "status": ""}, st.WYSLANA, False),
        ({"triaz": NIEOCENIONA, "status": ""}, st.DECYZJA, False),
        (None, st.NOWA, False),
    ],
)
def test_jedna_funkcja_kwalifikuje_oferty(oferta, stan, oczekiwane):
    assert ponow_triaz.kwalifikuje(oferta, stan) is oczekiwane


def test_oferta_5_dni_stara_po_kliknieciu_ma_procent_i_zwykle_zdania(tmp_path, monkeypatch):
    kon = _kon(tmp_path)
    _wstaw(kon, [(625, {
        "id": 101,
        "tytul": "Automatyzacja AI",
        "firma": "Syntetyczna Sp. z o.o.",
        "url": "https://example.test/625/101",
        "opis": "Pełny opis roli zdalnej z automatyzacją procesów i integracjami API.",
        "pobrano": _pobrano_dni_temu(5),
        "posted": _dzien_temu(5),
        "triaz": NIEOCENIONA,
        "powod_odsiewu": POWOD,
        "oferta_pola": POLA_OK,
    })])
    stan_db = st.Stan(kon["sciezki.stan_db"])
    etapy_widziane = []

    def atrapa_etapu(kon_arg, etap, klucze, katalog):
        etapy_widziane.append((etap, list(klucze)))
        mag = MagazynSqlite(kon_arg)
        try:
            if etap == "odsiew":
                mag.zapisz_odsiew(625, [{"id": 101, "Triaż": "KANDYDAT", "odsiew_skryptem": W_GRZE}])
                return 0, None, 0.01
            if etap == "wymogi":
                mag.zapisz_odsiew(625, [{"id": 101, "Wymogi": WYMOGI_OK}])
                return 0, {"status": "ok", "uwagi": "zapisano wymogi dla ofert: 1"}, 0.01
            if etap == "ocena":
                mag.zapisz_odsiew(625, [{
                    "id": 101,
                    "Dopasowanie wymogów": DOP_OK,
                    "Ocena wstępna": "82% (z wymogów: 2 pełnych, 0 częściowych, 0 braków)",
                }])
                return 0, {"status": "ok", "ocenione": 1, "bez_procentu": 0}, 0.01
        finally:
            mag.zamknij()
        return 0, None, 0.0

    monkeypatch.setattr(ponow_triaz, "_wykonaj_etap", atrapa_etapu)
    try:
        kod, odp = ponow_triaz.uruchom(kon, stan_db, [{"tab": 625, "wiersz": 101}], w_tle=False)
        assert kod == 202
        postep = ponow_triaz.postep(kon, odp["bieg_id"])
        assert postep["trwa"] is False
        assert postep["kod"] == 0
        assert postep["komunikat"] == "Dopasowanie 82%"
        assert [e for e, _ in etapy_widziane] == ["odsiew", "wymogi", "ocena"]
        assert stan_db.aplikacja(625, 101) is None  # nie zleca pisania CV
        po_ocenie = om.oferta(kon, 625, 101)
        assert "82%" in po_ocenie["ocena"]
        assert ponow_triaz.kwalifikuje(po_ocenie) is False
    finally:
        stan_db.zamknij()


def test_oferta_z_pustym_triazem_ma_przycisk_w_karcie_decyzji_i_na_liscie(tmp_path):
    kon = _kon(tmp_path)
    _wstaw(kon, [(625, {
        "id": 201,
        "tytul": "Specjalista operacji",
        "firma": "Firma Testowa",
        "url": "https://example.test/625/201",
        "opis": "Pełny opis stanowiska z wymaganiami technicznymi.",
        "pobrano": _pobrano_dni_temu(2),
        "triaz": "",
        "powod_odsiewu": "",
        "oferta_pola": POLA_OK,
    })])
    stan_db = st.Stan(kon["sciezki.stan_db"])
    try:
        w = _widok(kon, stan_db)
        html_oferty = oferta_ekran.strona_oferta(w, 625, 201)
        assert html_oferty is not None
        karta_start = html_oferty.index('id="oferta-decyzja"')
        karta_koniec = html_oferty.index("</section>", karta_start)
        karta_html = html_oferty[karta_start:karta_koniec]
        assert 'id="ponow-triaz-jedna"' in karta_html
        assert "Oceń ponownie" in karta_html
        assert "cv-btn-outline cv-act-btn" in karta_html
        assert 'data-ponow-wynik' in karta_html

        lista = [oferty_stan.ze_stanem(o, st.NOWA) for o in om.oferty(kon)]
        html_listy = oferty_wszystkie.sekcja(w, Filtry(), lista)
        assert "Oceń ponownie zaznaczone" in html_listy
        assert 'value="625/201"' in html_listy

        # Także oferta niegotowa (po odsiewie i wymogach, bez procentu) ma przycisk w karcie „Decyzja i wysyłka”
        _wstaw(kon, [(625, {
            "id": 202,
            "tytul": "Rola po wymogach",
            "firma": "Firma Testowa",
            "url": "https://example.test/625/202",
            "opis": "Pełny opis stanowiska.",
            "pobrano": _pobrano_dni_temu(2),
            "triaz": "KANDYDAT",
            "oferta_pola": POLA_OK,
            "odsiew_skryptem": W_GRZE,
            "wymogi": WYMOGI_OK,
        })])
        html_niegotowej = oferta_ekran.strona_oferta(w, 625, 202)
        assert html_niegotowej is not None
        ks = html_niegotowej.index('id="oferta-decyzja"')
        kk = html_niegotowej.index("</section>", ks)
        assert 'id="ponow-triaz-jedna"' in html_niegotowej[ks:kk]
        assert "Oceń ponownie" in html_niegotowej[ks:kk]
    finally:
        stan_db.zamknij()


def test_postep_etapow_mowi_zwyklym_zdaniem_bez_surowych_linii():
    assert wynik_mod.ETAPY_OPIS == {
        "opisy": "Pobieram treść",
        "odsiew": "Sprawdzam, czy pasuje do ustawień",
        "wymogi": "Czytam wymogi",
        "ocena": "Liczę dopasowanie",
    }
    assert "nowych: 1, wróciły: 2" in cykl_ocena._opis(
        {"status": "ok", "ocenione": 3, "bez_procentu": 0, "nowe": 1, "wrocily": 2}, 4.0
    )


def test_oferta_odpadajaca_w_odsiewie_nie_wola_wymogow_ani_oceny(tmp_path, monkeypatch):
    kon = _kon(tmp_path)
    _wstaw(kon, [(625, {
        "id": 301,
        "tytul": "Praca w biurze",
        "firma": "Firma Stacjonarna",
        "url": "https://example.test/625/301",
        "opis": "Praca wyłącznie w biurze przez 5 dni w tygodniu.",
        "pobrano": _pobrano_dni_temu(3),
        "triaz": "",
        "oferta_pola": POLA_OK,
    })])
    stan_db = st.Stan(kon["sciezki.stan_db"])
    wywolane = []

    def atrapa_etapu(kon_arg, etap, klucze, katalog):
        wywolane.append(etap)
        if etap == "odsiew":
            mag = MagazynSqlite(kon_arg)
            try:
                mag.zapisz_odsiew(625, [{
                    "id": 301,
                    "Triaż": "ODRZUC",
                    "Status aplikacji": "ODRZUCONE 2026-12-15 (odsiew skryptem: tryb pracy: praca w biurze)",
                    "Powód odsiewu": "odsiew skryptem: tryb pracy: praca stacjonarna (w Profilu: zdalna)\nCYTAT: wyłącznie w biurze",
                }])
            finally:
                mag.zamknij()
        return 0, None, 0.01

    monkeypatch.setattr(ponow_triaz, "_wykonaj_etap", atrapa_etapu)
    try:
        kod, odp = ponow_triaz.uruchom(kon, stan_db, [{"tab": 625, "wiersz": 301}], w_tle=False)
        assert kod == 202
        assert wywolane == ["odsiew"]
        postep = ponow_triaz.postep(kon, odp["bieg_id"])
        assert postep["komunikat"].startswith("Odpada: ")
        assert "CYTAT:" not in postep["komunikat"]
        assert "odsiew skryptem:" not in postep["komunikat"]
    finally:
        stan_db.zamknij()


def test_wskazanie_dwoch_ofert_nie_rusza_trzeciej(tmp_path, monkeypatch):
    kon = _kon(tmp_path)
    _wstaw(kon, [
        (625, {"id": 401, "tytul": "A", "url": "https://example.test/401", "pobrano": _pobrano_dni_temu(2), "triaz": NIEOCENIONA, "powod_odsiewu": POWOD, "oferta_pola": POLA_OK}),
        (625, {"id": 402, "tytul": "B", "url": "https://example.test/402", "pobrano": _pobrano_dni_temu(2), "triaz": "", "oferta_pola": POLA_OK}),
        (625, {"id": 403, "tytul": "C", "url": "https://example.test/403", "pobrano": _pobrano_dni_temu(2), "triaz": NIEOCENIONA, "powod_odsiewu": POWOD, "oferta_pola": POLA_OK}),
    ])
    stan_db = st.Stan(kon["sciezki.stan_db"])
    klucze_etapow = {}

    def atrapa_etapu(kon_arg, etap, klucze, katalog):
        klucze_etapow[etap] = list(klucze)
        mag = MagazynSqlite(kon_arg)
        try:
            if etap == "odsiew":
                mag.zapisz_odsiew(625, [
                    {"id": 401, "Triaż": "KANDYDAT", "odsiew_skryptem": W_GRZE},
                    {"id": 402, "Triaż": "ODRZUC", "Powód odsiewu": "odsiew skryptem: kraj: tylko USA"},
                ])
            elif etap == "wymogi":
                mag.zapisz_odsiew(625, [{"id": 401, "Wymogi": WYMOGI_OK}])
                return 0, {"status": "ok", "uwagi": "zapisano wymogi dla ofert: 1"}, 0.01
            elif etap == "ocena":
                mag.zapisz_odsiew(625, [{"id": 401, "Dopasowanie wymogów": DOP_OK, "Ocena wstępna": "82% (z wymogów)"}])
                return 0, {"status": "ok", "ocenione": 1, "bez_procentu": 0}, 0.01
        finally:
            mag.zamknij()
        return 0, None, 0.01

    monkeypatch.setattr(ponow_triaz, "_wykonaj_etap", atrapa_etapu)
    try:
        kod, odp = ponow_triaz.uruchom(
            kon, stan_db, [{"tab": 625, "wiersz": 401}, {"tab": 625, "wiersz": 402}], w_tle=False
        )
        assert kod == 202
        assert klucze_etapow["odsiew"] == [(625, 401), (625, 402)]
        assert klucze_etapow["wymogi"] == [(625, 401)]
        assert klucze_etapow["ocena"] == [(625, 401)]
        assert om.oferta(kon, 625, 403)["triaz"] == NIEOCENIONA
        postep = ponow_triaz.postep(kon, odp["bieg_id"])
        assert postep["podsumowanie"]["z_procentem"] == 1
        assert postep["podsumowanie"]["odpadlo"] == 1
        assert postep["podsumowanie"]["nie_udalo_sie"] == 0
        assert "1" in postep["komunikat"]
    finally:
        stan_db.zamknij()


def test_blad_w_wymogach_daje_czytelny_komunikat_i_zwalnia_blokade(tmp_path, monkeypatch):
    kon = _kon(tmp_path)
    _wstaw(kon, [(625, {
        "id": 501,
        "tytul": "Rola testowa",
        "url": "https://example.test/501",
        "pobrano": _pobrano_dni_temu(2),
        "triaz": "KANDYDAT",
        "odsiew_skryptem": W_GRZE,
        "oferta_pola": POLA_OK,
    })])
    stan_db = st.Stan(kon["sciezki.stan_db"])
    wywolane = []

    def atrapa_etapu(kon_arg, etap, klucze, katalog):
        wywolane.append(etap)
        if etap == "wymogi":
            return 1, {"status": "blad", "uwagi": "serwer modelu lokalnego nie odpowiada"}, 0.02
        return 0, None, 0.01

    monkeypatch.setattr(ponow_triaz, "_wykonaj_etap", atrapa_etapu)
    try:
        kod, odp = ponow_triaz.uruchom(kon, stan_db, [{"tab": 625, "wiersz": 501}], w_tle=False)
        assert kod == 202
        assert wywolane == ["wymogi"]  # po błędzie wymogów ocena nie rusza
        postep = ponow_triaz.postep(kon, odp["bieg_id"])
        assert postep["trwa"] is False
        assert postep["kod"] == 1
        assert postep["komunikat"].startswith("Nie udało się: ")
        assert "modelu lokalnego" in postep["komunikat"]
        # Blokada cyklu została zwolniona!
        uchwyt = blokada.zajmij(Path(kon["sciezki.stan_db"]).parent / "cykl.lock")
        assert uchwyt is not None
        uchwyt.close()
    finally:
        stan_db.zamknij()


def test_zajeta_blokada_mowi_co_trwa_i_ze_mozna_sprobowac_pozniej(tmp_path):
    kon = _kon(tmp_path)
    _wstaw(kon, [(625, {"id": 601, "tytul": "T", "url": "https://example.test/601", "pobrano": _pobrano_dni_temu(1), "triaz": ""})])
    stan_db = st.Stan(kon["sciezki.stan_db"])
    zamek = blokada.zajmij(Path(kon["sciezki.stan_db"]).parent / "cykl.lock")
    assert zamek is not None
    blokada.opisz(zamek, "2026-12-15T12:00:00+01:00")
    try:
        kod, odp = ponow_triaz.uruchom(kon, stan_db, [{"tab": 625, "wiersz": 601}])
        assert kod == 409
        assert "cykl" in odp["blad"].lower()
        assert "później" in odp["blad"].lower()
    finally:
        blokada.opisz(zamek, "")
        zamek.close()
        stan_db.zamknij()


def test_zly_znacznik_zadania_daje_403(tmp_path):
    kon = _kon(tmp_path)
    odpowiedzi = []

    class AtrapaHandlera:
        def _odpowiedz(self, kod, tresc, typ):
            odpowiedzi.append((kod, json.loads(tresc), typ))

    ponow_triaz_panel.obsluz_post(
        AtrapaHandlera(),
        kon,
        "tajny-token",
        b"znacznik=zly-znacznik&oferta=625/101",
        tylko_odczyt=False,
    )
    assert len(odpowiedzi) == 1
    assert odpowiedzi[0][0] == 403
    assert "blad" in odpowiedzi[0][1]


def test_cykl_nieoceniona_5_dni_dostaje_wymogi_i_procent_8_dni_pominieta_gotowa_nie_przeliczana(tmp_path):
    kat = po.konfiguracja([
        # 1: nieoceniona sprzed 5 dni -> wraca do odsiewu, po przejściu dostaje wymogi i procent
        po.wiersz(1, pobrano=_pobrano_dni_temu(5), posted=_dzien_temu(5), triaz=NIEOCENIONA, powod_odsiewu=POWOD),
        # 2: pusty triaż sprzed 4 dni -> wchodzi do odsiewu
        po.wiersz(2, pobrano=_pobrano_dni_temu(4), posted=_dzien_temu(4), triaz=""),
        # 3: sprzed 5 dni, przeszła odsiew wcześniej, bez procentu -> wchodzi do wymogów i oceny
        po.wiersz(3, pobrano=_pobrano_dni_temu(5), posted=_dzien_temu(5), triaz="KANDYDAT"),
        # 4: sprzed 5 dni, ma już gotowy wynik -> NIE jest liczona ponownie
        po.wiersz(4, pobrano=_pobrano_dni_temu(5), posted=_dzien_temu(5), triaz="KANDYDAT", ocena="82% (z wymogów)"),
        # 5: sprzed 8 dni (nieoceniona) -> pominięta
        po.wiersz(5, pobrano=_pobrano_dni_temu(8), posted=_dzien_temu(8), triaz=NIEOCENIONA, powod_odsiewu=POWOD),
        # 6: sprzed 8 dni (pusty triaż) -> pominięta
        po.wiersz(6, pobrano=_pobrano_dni_temu(8), posted=_dzien_temu(8), triaz=""),
        # 7: sprzed 8 dni (przeszła odsiew bez procentu) -> pominięta
        po.wiersz(7, pobrano=_pobrano_dni_temu(8), posted=_dzien_temu(8), triaz="KANDYDAT"),
        # 8: nowa sprzed 2 godzin -> okno nowych
        po.wiersz(8, pobrano=_pobrano_dni_temu(0), posted=_dzien_temu(0), triaz="KANDYDAT"),
    ], katalog=tmp_path)
    kon = _kon(tmp_path, okno_dni=7, limit_ponowien=50)
    kon.dane["sqlite"]["plik"] = str(kat / "oferty.db")

    mag = MagazynSqlite(kon)
    try:
        mag.zapisz_odsiew(625, [
            {"id": 3, "odsiew_skryptem": W_GRZE, "Oferta pola": POLA_OK},
            {"id": 4, "odsiew_skryptem": W_GRZE, "Oferta pola": POLA_OK, "Wymogi": WYMOGI_OK, "Dopasowanie wymogów": DOP_OK},
            {"id": 7, "odsiew_skryptem": W_GRZE, "Oferta pola": POLA_OK, "Wymogi": WYMOGI_OK},
            {"id": 8, "odsiew_skryptem": W_GRZE, "Oferta pola": POLA_OK},
        ])
    finally:
        mag.zamknij()

    # 1. Odsiew: pusty triaż z okno_dni łapie #2 (4 dni), pomija #6 (8 dni)
    assert pula_cyklu.pula_pustego_triazu(kon, 7) == {625: {2}, 624: set()}
    assert pula_cyklu.pula_ponowien(kon, 7, 50) == {625: {1}, 624: set()}

    # Symulacja przejścia odsiewu przez #1 (nieoceniona sprzed 5 dni)
    mag = MagazynSqlite(kon)
    try:
        mag.zapisz_odsiew(625, [{"id": 1, "Triaż": "KANDYDAT", "odsiew_skryptem": W_GRZE, "Oferta pola": POLA_OK}])
    finally:
        mag.zamknij()

    # 2. Wymogi: nowe = {#8}, wróciły = {#1, #3}; #4 (gotowy wynik) i #5/#6/#7 (8 dni) pominięte!
    nowe, wrocily = pula_cyklu.pula_wymogow_podzial(kon, 24, 7, ponowione={625: {1}})
    assert nowe == {625: {8}, 624: set()}
    assert wrocily == {625: {1, 3}, 624: set()}
    assert pula_cyklu.pula_wymogow(kon, 24, 7, ponowione={625: {1}}) == {625: {1, 3, 8}, 624: set()}

    # 3. Raport kroku wymogi podaje osobno nowe i te, które wróciły
    cykl_atrapa = types.SimpleNamespace(
        kon=kon,
        tmp=tmp_path,
        okno_godzin=lambda: 24,
        odsiew_toml=tmp_path / "odsiew.toml",
        ponowione_w_odsiewie={625: {1}},
        a=types.SimpleNamespace(config=str(tmp_path / "automat.toml"), na_sucho=False),
    )

    def atrapa_podprocesu(arg):
        Path(arg[arg.index("--wynik-json") + 1]).write_text(
            json.dumps({"status": "ok", "uwagi": "zapisano wymogi dla ofert: 3"}), encoding="utf-8"
        )
        return 0

    status, kod, uwagi = cykl_wymogi.krok_cyklu(cykl_atrapa, atrapa_podprocesu, iter((0.0, 5.0)).__next__)
    assert (status, kod) == ("ok", 0)
    assert "ofert z okna nowych: 1" in uwagi
    assert "wróciły: 2" in uwagi

    # 4. Ocena w cyklu (--okno-dni 7): bierze #1 (5 dni), #3 (5 dni), #8 (nowa); pomija #4 (gotowa) i #7 (8 dni)!
    mag = MagazynSqlite(kon)
    try:
        mag.zapisz_odsiew(625, [
            {"id": 1, "Wymogi": WYMOGI_OK},
            {"id": 3, "Wymogi": WYMOGI_OK},
            {"id": 8, "Wymogi": WYMOGI_OK},
        ])
        wiersze = {t: mag.wiersze_odsiewu(t) for t in kon.tabele}
    finally:
        mag.zamknij()

    cele = ocena_uruchom._cele(wiersze, None, okno_dni=7, godziny=24)
    assert sorted(w["id"] for _, w in cele) == [1, 3, 8]
