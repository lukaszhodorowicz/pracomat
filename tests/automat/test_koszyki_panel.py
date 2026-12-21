"""Bieg z formularzy importu, zatwierdzenie i synchronizacja koszyków w tle."""

import json
import shutil
from pathlib import Path
from threading import Event

import pytest

from automat import baza_koszyki, baza_koszyki_nowe, baza_zapis, koszyki_panel, serwer_baza, strona
from test_baza_koszyki_wznowienie import Brama

PLIK = "00-rdzen/profil.md"
NOWY = "Przygotowałam harmonogram przeglądów oświetlenia."
TRASY = [("baza", "zapisz"), ("start", "5", "zapisz")]


class Atrapa(Brama):
    """Blokuje pierwsze wywołanie na żądanie i przypisuje nowy fakt do koszyka 1."""

    def __init__(self, dane):
        super().__init__(dane)
        self.weszla = Event()
        self.zwolnij = Event()
        self.zwolnij.set()

    def zapytaj(self, *args, **kwargs):
        self.weszla.set()
        assert self.zwolnij.wait(3), "test nie zwolnił bramy"
        return super().zapytaj(*args, **kwargs)

    def odpowiedz(self, krok, system, numery):
        if krok.endswith(", przydział"):
            return {"zdania": [{"nr": numery[0], "najlepszy_koszyk": 1, "pewnosc": 8,
                                "dopisane": True, "powod": "Przykład."}]}
        if krok.endswith(", osiągnięcie"):
            return {"koszyk": "Analiza", "zdania": numery}
        return super().odpowiedz(krok, system, numery)


class Kon(dict):
    """Konfiguracja jako słownik z katalogiem instalacji (jak `konfiguracja.Konfiguracja.katalog`)."""


@pytest.fixture
def konto(tmp_path, monkeypatch):
    dane = shutil.copytree(Path(__file__).resolve().parents[2] / "dane/przyklad", tmp_path / "dane")
    kon = Kon({"sciezki": {"dane": str(dane), "stan_db": str(tmp_path / "stan.db")},
               "sciezki.repo": str(tmp_path), "strona.token": "test"})
    kon.katalog = tmp_path  # zapis faktów w kreatorze kasuje szkic kroku 5 w stanie kreatora obok konfiguracji
    brama = Atrapa(dane)
    monkeypatch.setattr(baza_koszyki, "brama_etapu", lambda *_: (brama, "test", ""))
    monkeypatch.setattr(baza_koszyki_nowe, "brama_etapu", lambda *_: (brama, "test", ""))
    watki = []
    klasa = koszyki_panel.Thread

    def watek(*args, **kwargs):
        nowy = klasa(*args, **kwargs)
        watki.append(nowy)
        return nowy

    monkeypatch.setattr(koszyki_panel, "Thread", watek)
    yield dane, kon, brama, watki
    brama.zwolnij.set()
    czekaj(watki)


def czekaj(watki):
    for watek in watki:
        watek.join(timeout=3)
        assert not watek.is_alive()


def importuj(dane, kon, trasa, tekst=NOWY):
    id_ = "fedcba9876543210"
    plik = dane / "_wyciag" / f"{id_}.json"
    plik.parent.mkdir(exist_ok=True)
    plik.write_text(json.dumps({"pewne": [{"plik": PLIK, "tresc": tekst}]}), encoding="utf-8")
    return serwer_baza.obsluz(kon, None, list(trasa), {
        "znacznik": strona.znacznik("test"), "wyciag": id_, "f0": "ok"
    })


@pytest.mark.parametrize("trasa", TRASY)
def test_import_nie_czeka_na_model_i_odrzuca_drugi_start(konto, trasa):
    dane, kon, brama, watki = konto
    (dane / "cv-bazowe.md").unlink()
    brama.zwolnij.clear()
    powrot = "start/5" if trasa[0] == "start" else "baza"  # kreator wraca do swojego kroku, żeby pokazać „Dalej”
    assert importuj(dane, kon, trasa) == (303, "", f"{powrot}?zapisano=1")
    assert brama.weszla.wait(2)
    assert (dane / "cv-bazowe.md").exists()
    assert koszyki_panel.stan(kon)["stan"] == "w toku"
    assert not koszyki_panel.uruchom_reczne(kon)
    assert not koszyki_panel.po_zmianie_bazy(kon)
    brama.zwolnij.set()
    czekaj(watki)
    assert koszyki_panel.stan(kon)["stan"] == "do zatwierdzenia"
    assert not koszyki_panel.po_zmianie_bazy(kon)
    assert brama.etykiety == ["K2"]
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)
    assert koszyki_panel.stan(kon)["stan"] == "gotowe"
    assert not koszyki_panel.po_zmianie_bazy(kon)
    assert importuj(dane, kon, trasa, "Zmierzyłam czas działania czujnika.")[0] == 303
    czekaj(watki)
    assert brama.etykiety.count("K2") == 1
    assert brama.etykiety[-1].endswith(", osiągnięcie")


def test_dopisuje_zmiane_z_czasu_biegu_i_nowe_fakty(konto):
    dane, kon, brama, watki = konto
    assert not koszyki_panel.po_zmianie_bazy(kon)
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    brama.weszla.clear()
    brama.zwolnij.clear()
    assert koszyki_panel.zatwierdz(kon)
    assert brama.weszla.wait(2)
    baza_zapis.dodaj(dane, PLIK, NOWY)
    assert not koszyki_panel.po_zmianie_bazy(kon)
    brama.zwolnij.set()
    czekaj(watki)
    zdania, wynik = baza_koszyki.migawka(dane / "koszyki")
    nr = zdania[-1]["nr"]
    assert zdania[-1]["tekst"] == NOWY
    assert nr in wynik["koszyki"][0]["zdania"]
    baza_zapis.dodaj(dane, PLIK, "Sprawdziłam poprawność odczytów.")
    assert koszyki_panel.po_zmianie_bazy(kon)
    czekaj(watki)
    assert baza_koszyki.migawka(dane / "koszyki")[0][-1]["nr"] == nr + 1


def test_blad_i_wznowienie_od_niewykonanego_wywolania(konto):
    dane, kon, brama, watki = konto
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    krok = "K4, koszyk 2"
    brama.zle[krok] = 2
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)
    zapis = baza_koszyki.stan(dane)
    assert zapis["stan"] == "błąd" and zapis["krok"] == krok and zapis["blad"]
    assert brama.etykiety.count(krok) == 2
    assert not koszyki_panel.po_imporcie(kon)
    assert not koszyki_panel.po_zmianie_bazy(kon)
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    assert brama.etykiety.count("K4, koszyk 1") == 1
    assert brama.etykiety.count(krok) == 3
    assert koszyki_panel.stan(kon)["stan"] == "gotowe"


@pytest.mark.parametrize("zywy", [False, True])
def test_przerwany_bieg(konto, zywy):
    from contextlib import nullcontext

    dane, kon, _, _ = konto
    cel = dane / "koszyki"
    with baza_koszyki.blokada(cel) if zywy else nullcontext():
        baza_koszyki.zapisz(cel / "stan.json", {
            "stan": "w toku", "poczatek": "2000-01-01T10:00:00+00:00" if zywy else baza_koszyki.dziennik.teraz(),
        })
        wynik = koszyki_panel.stan(kon)
        if zywy:
            assert wynik["stan"] == "w toku"
            assert not koszyki_panel.uruchom_reczne(kon)
        else:
            assert wynik["stan"] == "zatrzymane" and "przerwane" in wynik["blad"]
            assert wynik["koniec"]
    if not zywy:
        assert koszyki_panel.stan(kon) == baza_koszyki.stan(dane)


def test_bieg_koszykow_konczy_sie_niezaleznie_od_czasu(konto, monkeypatch):
    assert not hasattr(koszyki_panel, "LIMIT_BIEGU_S")
    dane, kon, brama, watki = konto
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    assert not koszyki_panel.uruchom_reczne(kon)
    wejdz = brama.zapytaj
    zegar = 0

    def zapytaj(etap, system, tresc, model, limit, **opcje):
        nonlocal zegar
        odpowiedz = wejdz(etap, system, tresc, model, limit, **opcje)
        zegar += 86_400
        return odpowiedz

    monkeypatch.setattr(baza_koszyki, "monotonic", lambda: zegar)
    monkeypatch.setattr(brama, "zapytaj", zapytaj)
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)
    assert koszyki_panel.stan(kon)["stan"] == "gotowe"
    assert brama.etykiety.count("K4, koszyk 1") == 1


def test_zapis_asystenta_i_otwarcie_bazy_wykrywaja_roznice(konto, monkeypatch):
    from types import SimpleNamespace

    from automat import api_agenta_zapis, serwer_trasy

    dane, kon, _, watki = konto
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)

    kod, odpowiedz = api_agenta_zapis.obsluz_baza_post(
        kon, None, {"nazwa": "test"}, "dodaj",
        {"plik": PLIK, "tresc": NOWY, "uzasadnienie": "Próba zapisu"}, "decyduje_sam",
    )
    assert kod == 200 and odpowiedz["zastosowano"]
    czekaj(watki)
    assert baza_koszyki.migawka(dane / "koszyki")[0][-1]["tekst"] == NOWY

    tekst = "Ułożyłam plan prób szczelności."
    baza_zapis.dodaj(dane, PLIK, tekst)
    monkeypatch.setattr(serwer_trasy.strona_baza, "trasa", lambda *_: "strona bazy")
    widok = SimpleNamespace(kon=kon, aktywna=True)
    assert serwer_trasy.strona(widok, ["baza"], {}) == "strona bazy"
    czekaj(watki)
    assert baza_koszyki.migawka(dane / "koszyki")[0][-1]["tekst"] == tekst
