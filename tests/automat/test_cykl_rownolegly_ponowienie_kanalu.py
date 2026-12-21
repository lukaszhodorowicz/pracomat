"""Błąd zwiadu kanału w bieżącym cyklu zostawia ofertę NIEOCENIONA do następnego cyklu (cv-match-226, przegląd 0c42572).

Reguła: odsiew nie wybiera drugi raz w tym samym cyklu oferty, której zwiad kanału właśnie padł, i nie nadpisuje
jej NIEOCENIONA werdyktem, w obu kolejnościach zdarzeń (pełny `Cykl.uruchom`, SQLite, atrapy modeli):

- `kanal_przed_odsiewem`: zaległa oferta z werdyktem bez kanału; kanał zapisuje NIEOCENIONA, dopiero potem odsiew
  przegląda pulę (czujka kończy się po zapisie kanału), a wolny limit ponowień pozwoliłby ją wziąć od nowa;
- `odsiew_przed_kanalem`: odsiew wybrał ofertę (zmieniony profil) przed błędem kanału i zapisuje werdykt po nim.

Kolejność wymuszają zdarzenia `threading.Event`, bez czekania na czas. Ponowienia z poprzedniego cyklu działają
jak dotąd: w drugim cyklu ta sama oferta wraca do odsiewu i dostaje adres wysyłki.
"""

from __future__ import annotations

import datetime
import json
import threading
from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import cykl, cykl_rownolegly, konfiguracja
from automat.magazyn_sqlite import MagazynSqlite
from czujka.oferta import Wynik
from odsiew import kanal_uruchom, koszty, skrypt_tabela, skrypt_zapis, strumien
from odsiew.nieocenione import NIEOCENIONA
from odsiew.ustawienia import brama_modelu
from test_cykl_rownolegly import OPIS_OK, SterowanyZegar, _atrapy_modeli, _oferta_czujki, _przygotuj_srodowisko, _wiersze_db

POWOD_PONOWIENIA = "Zwiad kanału czeka na ponowienie"
CZEKAJ_S = 5.0  # tylko limit awaryjny; kolejność wyznaczają zdarzenia


@pytest.fixture(autouse=True)
def _bez_sieci_nbp(monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))


def _zalegla_z_werdyktem(kat, automat_toml, *, profil_zmieniony: bool) -> None:
    kon = konfiguracja.wczytaj(str(automat_toml))
    mag = MagazynSqlite(kon)
    try:
        teraz = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        mag.wstaw(625, [{
            "job_id": "zal-1", "tytul": "Zalegla AI PM", "firma": "Firma Zalegla", "lokalizacja": "Remote, Poland",
            "poziom": "Senior", "wynagrodzenie": "25000 PLN", "url": "https://example.test/himalayas/zal-1",
            "opis": OPIS_OK, "posted": datetime.date.today().isoformat(), "pobrano": teraz,
            "tryb": "Remote", "zrodlo": "czujka:himalayas",
        }])
        zapis = {"status": skrypt_zapis.W_GRZE, "odsiew": []}
        if profil_zmieniony:
            zapis["profil"] = {"tryby": ["profil sprzed zmiany"]}
        mag.zapisz_odsiew(625, [
            {"id": w["id"], "Triaż": "KANDYDAT", "Powód odsiewu": "werdykt z poprzedniego cyklu", skrypt_zapis.POLE: json.dumps(zapis)}
            for w in mag.wiersze_odsiewu(625)
        ])
    finally:
        mag.zamknij()


def _cykl(kat, automat_toml, czujka_toml, odsiew_toml, ustawienia) -> cykl.Cykl:
    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.automat = lambda _polecenie, _nazwa, _na_sucho_ok: ("ok", 0, "")
    c._ustawienia_biegu = ustawienia
    return c


@pytest.mark.parametrize("kolejnosc", ["kanal_przed_odsiewem", "odsiew_przed_kanalem"])
def test_blad_zwiadu_w_tym_cyklu_zostawia_nieoceniona_do_nastepnego_cyklu(tmp_path, monkeypatch, kolejnosc):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    _zalegla_z_werdyktem(kat, automat_toml, profil_zmieniony=(kolejnosc == "odsiew_przed_kanalem"))
    zegar = SterowanyZegar(0.0)

    kanal_zapisal = threading.Event()
    odsiew_wybral = threading.Event()
    odsiew_po_kanale: list[str] = []

    oryg_szukaj = kanal_uruchom.szukaj_kanalu_oferty

    def szukaj_z_sygnalem(magazyn, tab, wiersz, **kw):
        wynik = oryg_szukaj(magazyn, tab, wiersz, **kw)
        if wynik[0] == "nieoceniona":
            kanal_zapisal.set()
        return wynik

    monkeypatch.setattr(kanal_uruchom, "szukaj_kanalu_oferty", szukaj_z_sygnalem)

    oryg_wynik = skrypt_tabela._wynik

    def wynik_z_bariera(tab, row, **kw):
        if row.get("Company") == "Firma Zalegla":
            if kanal_zapisal.is_set():
                odsiew_po_kanale.append(str(row.get("Triaż") or ""))
            elif kolejnosc == "odsiew_przed_kanalem":
                odsiew_wybral.set()
                assert kanal_zapisal.wait(CZEKAJ_S), "kanał nie zapisał błędu zwiadu"
        return oryg_wynik(tab, row, **kw)

    monkeypatch.setattr(strumien.skrypt_tabela, "_wynik", wynik_z_bariera)

    stan_atrap, atrapy = _atrapy_modeli(zegar)
    oryg_zwiad = atrapy["zwiad_kanalu"]

    def zwiad_z_bledem(o):
        if o.get("_job_id") == "zal-1":
            if kolejnosc == "odsiew_przed_kanalem":
                assert odsiew_wybral.wait(CZEKAJ_S), "odsiew nie wybrał oferty przed zwiadem"
            raise brama_modelu.BladModelu("HTTP 429 agenta")
        return oryg_zwiad(o)

    atrapy["zwiad_kanalu"] = zwiad_z_bledem

    def czujka_po_kanale(sesja, _kon, _a, _z):
        # Czujka kończy się dopiero po zapisie kanału, więc odsiew przegląda pulę jeszcze raz po błędzie zwiadu.
        assert kanal_zapisal.wait(CZEKAJ_S), "kanał nie zapisał błędu zwiadu"
        w = Wynik("himalayas", tabela=625, pobrane=1, oferty=[_oferta_czujki("himalayas", "nowa-1", "Nowa AI PM", "Firma Nowa")])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    c1 = _cykl(kat, automat_toml, czujka_toml, odsiew_toml,
               cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=czujka_po_kanale, **atrapy))
    assert c1.uruchom() == 0
    assert kanal_zapisal.is_set()
    assert c1.statusy["kanal"] == "ostrzezenie"

    wiersze1 = {r["job_id"]: r for r in _wiersze_db(kat).values()}
    zal = wiersze1["zal-1"]
    assert zal["triaz"] == NIEOCENIONA, zal["powod_odsiewu"]
    assert zal["powod_odsiewu"] == POWOD_PONOWIENIA
    assert zal["kanal"] == ""
    assert odsiew_po_kanale == [], "odsiew wybrał ofertę drugi raz po błędzie zwiadu w tym samym cyklu"
    assert wiersze1["nowa-1"]["kanal"] == "greenhouse"

    # Następny cykl: ponowienie z poprzedniego cyklu działa jak dotąd, oferta dostaje werdykt i adres wysyłki.
    stan2, atrapy2 = _atrapy_modeli(zegar)
    c2 = _cykl(kat, automat_toml, czujka_toml, odsiew_toml,
               cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=lambda _s, _k, _a, _z: ([], 0), **atrapy2))
    assert c2.uruchom() == 0
    zal2 = {r["job_id"]: r for r in _wiersze_db(kat).values()}["zal-1"]
    assert zal2["triaz"] == "KANDYDAT"
    assert zal2["kanal"] == "greenhouse"
