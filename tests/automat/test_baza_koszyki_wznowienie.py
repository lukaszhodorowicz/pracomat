"""Zatwierdzenie katalogu, wznawianie wywołań z limitem jednej poprawki, podgląd i zegar kroku."""

import json
import shutil
from pathlib import Path

import pytest

from automat import baza_koszyki as koszyki
from automat import baza_koszyki_proby
from automat.baza_koszyki_podglad import Podglad, pokaz
from automat.brama import BladOdpowiedzi


@pytest.fixture
def dane(tmp_path):
    return shutil.copytree(Path(__file__).resolve().parents[2] / "dane/przyklad", tmp_path / "dane")


class Przerwanie(RuntimeError):
    """Urwanie procesu tuż po zapisie próby, przed zapisem wyniku kroku."""


class Brama(Podglad):
    """Odpowiada jak podgląd, z dwoma koszykami tematycznymi; wybrane wywołania dostają zły kształt."""

    def __init__(self, dane, zle=()):
        super().__init__(dane)
        self.zle = dict(zle) if isinstance(zle, dict) else {k: None for k in zle}
        self.etykiety = []

    def zapytaj(self, etap, system, tresc, *args, **kwargs):
        krok = koszyki.stan(self.dane)["krok"]
        self.etykiety.append(krok)
        if krok in self.zle:
            pozostalo = self.zle[krok]
            if pozostalo is None or pozostalo > 0:
                if pozostalo is not None:
                    self.zle[krok] = pozostalo - 1
                return "{}", {}
        return super().zapytaj(etap, system, tresc, *args, **kwargs)

    def odpowiedz(self, krok, system, numery):
        if krok == "K2":
            return {"katalog": [{"nazwa": n, "opis": "Opis."} for n in ("Analiza", "Sprzedaż")]}
        return super().odpowiedz(krok, system, numery)


def _do_konca(dane, brama):
    if koszyki.bieg(None, dane, brama=brama)["stan"] == "do zatwierdzenia":
        koszyki.zatwierdz(dane, data="2026-12-13")
        return koszyki.bieg(None, dane, brama=brama)
    return koszyki.stan(dane)


def _przerwij_po_zapisie(monkeypatch, krok, wynik, po_ilu=1):
    oryginal = baza_koszyki_proby.Proby.zapisz_krok
    zapisane = 0

    def zapisz_krok(self, uid, tabela, wpis):
        nonlocal zapisane
        oryginal(self, uid, tabela, wpis)
        if self.postep.krok == krok and wpis["wynik"] == wynik:
            zapisane += 1
            if zapisane == po_ilu:
                monkeypatch.setattr(baza_koszyki_proby.Proby, "zapisz_krok", oryginal)
                raise Przerwanie(krok)

    monkeypatch.setattr(baza_koszyki_proby.Proby, "zapisz_krok", zapisz_krok)


@pytest.mark.parametrize("wartosc", [
    pytest.param(..., id="brak-pola"), True, "true", "2026-02-31", "13.12.2026", "20261213", 1, None,
])
def test_k4_czeka_na_prawidlowa_date(dane, wartosc, capsys):
    brama = Brama(dane)
    assert koszyki.bieg(None, dane, brama=brama)["stan"] == "do zatwierdzenia"
    plik = dane / "koszyki/katalog.json"
    lista = koszyki.odczytaj(plik)
    del lista["zatwierdzony"]
    if wartosc is not ...:
        lista["zatwierdzony"] = wartosc
    koszyki.zapisz(plik, lista)
    assert koszyki.bieg(None, dane, brama=brama)["stan"] == "do zatwierdzenia"
    assert brama.etykiety == ["K2"]
    pierwsze = koszyki.zatwierdz(dane, data="2026-12-13")
    drugie = koszyki.zatwierdz(dane, data="2026-12-14")
    assert pierwsze == drugie == koszyki.odczytaj(plik)
    assert pierwsze["zatwierdzony"] == "2026-12-13"
    assert [k["rodzaj"] for k in pierwsze["pozycje"]] == [
        "tematyczny", "tematyczny", "doswiadczenie", "osiagniecia", "wyksztalcenie"]


def test_zatwierdzenie_nie_dubluje_stalych_i_odrzuca_zla_date(dane, capsys):
    koszyki.bieg(None, dane, brama=Brama(dane))
    with pytest.raises(ValueError, match="data"):
        koszyki.zatwierdz(dane, data="2026-02-31")
    plik = dane / "koszyki/katalog.json"
    koszyki.zatwierdz(dane, data="2026-12-13")
    lista = koszyki.odczytaj(plik)
    koszyki.zapisz(plik, {**lista, "zatwierdzony": True})
    assert len(koszyki.zatwierdz(dane, data="2026-12-14")["pozycje"]) == 5


ETYKIETY = ["K2", "K4, koszyk 2", "K5", "K7, koszyk 2", "K9, koszyk 2"]


@pytest.mark.parametrize("krok", ETYKIETY)
def test_przerwanie_po_poprawnej_odpowiedzi_nie_powtarza_wywolania(dane, tmp_path, monkeypatch, krok, capsys):
    wzor = shutil.copytree(dane, tmp_path / "wzor")
    _do_konca(wzor, Brama(wzor))
    _przerwij_po_zapisie(monkeypatch, krok, "ok")
    brama = Brama(dane)
    with pytest.raises(Przerwanie):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 1
    assert _do_konca(dane, brama)["stan"] == "gotowe"
    assert brama.etykiety.count(krok) == 1
    assert len(brama.etykiety) == len(set(brama.etykiety)) == 3 * 2 + 4
    wynik, oczekiwany = (koszyki.odczytaj(d / "koszyki/koszyki.json") for d in (dane, wzor))
    assert wynik["koszyki"] == oczekiwany["koszyki"]


@pytest.mark.parametrize("krok", ETYKIETY)
def test_limit_jednej_poprawki_obejmuje_proby_sprzed_przerwania(dane, monkeypatch, krok, capsys):
    _przerwij_po_zapisie(monkeypatch, krok, "blad")
    brama = Brama(dane, zle=[krok])
    with pytest.raises(Przerwanie):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 1
    with pytest.raises(BladOdpowiedzi):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 2
    stan = koszyki.stan(dane)
    assert stan["stan"] == "błąd" and stan["blad"]
    # Po zatrzymaniu z powodem kolejny bieg zaczyna nową serię z nowym limitem jednej poprawki.
    with pytest.raises(BladOdpowiedzi):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 4
    stan = koszyki.stan(dane)
    assert stan["stan"] == "błąd" and stan["blad"]


@pytest.mark.parametrize("krok", ETYKIETY)
def test_wznowienie_po_dwoch_blednych_odpowiedziach_i_na_sucho(dane, krok, capsys):
    brama = Brama(dane, zle={krok: 3})
    with pytest.raises(BladOdpowiedzi):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 2
    stan = koszyki.stan(dane)
    assert stan["stan"] == "błąd" and stan["blad"]

    capsys.readouterr()
    assert koszyki.main(["na-sucho", "--dane", str(dane)]) == 0
    wydruk = capsys.readouterr().out
    assert f"=== {krok} ===" in wydruk
    ostatni = "=== K9, koszyk 4 ===" if krok == "K2" else "=== K9, koszyk 5 ==="
    assert ostatni in wydruk
    assert koszyki.stan(dane)["stan"] == "błąd"

    # Nowy bieg dostaje świeży limit jednej poprawki: 3. zła odpowiedź, potem 4. poprawna kończy bieg.
    wynik = _do_konca(dane, brama)
    assert wynik["stan"] == "gotowe"
    assert brama.etykiety.count(krok) == 4
    assert koszyki.stan(dane)["stan"] == "gotowe"


@pytest.mark.parametrize("krok", ETYKIETY)
def test_przerwanie_po_drugiej_blednej_odpowiedzi_najpierw_zglasza_blad_potem_wznawia(dane, monkeypatch, krok, capsys):
    _przerwij_po_zapisie(monkeypatch, krok, "blad", po_ilu=2)
    brama = Brama(dane, zle={krok: 2})
    with pytest.raises(Przerwanie):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 2

    with pytest.raises(BladOdpowiedzi):
        _do_konca(dane, brama)
    assert brama.etykiety.count(krok) == 2
    stan = koszyki.stan(dane)
    assert stan["stan"] == "błąd" and stan["krok"] == krok and stan["blad"]

    assert _do_konca(dane, brama)["stan"] == "gotowe"
    assert brama.etykiety.count(krok) == 3


def test_poprawka_po_przerwaniu_konczy_bieg(dane, monkeypatch, capsys):
    krok = "K7, koszyk 2"
    _przerwij_po_zapisie(monkeypatch, krok, "blad")
    brama = Brama(dane, zle=[krok])
    with pytest.raises(Przerwanie):
        _do_konca(dane, brama)
    brama.zle.clear()
    assert _do_konca(dane, brama)["stan"] == "gotowe"
    assert brama.etykiety.count(krok) == 2


def test_na_sucho_po_stanie_gotowe_nie_pokazuje_wywolan(dane, capsys):
    _do_konca(dane, Brama(dane))
    shutil.rmtree(dane / "koszyki/wyniki")
    capsys.readouterr()
    pokaz(dane)
    wydruk = capsys.readouterr().out
    assert "0 wywołań" in wydruk and "===" not in wydruk


@pytest.mark.parametrize("do_k7", [False, True])
def test_czas_kroku_obejmuje_wywolania_do_konca(dane, monkeypatch, do_k7, capsys):
    zegar = iter(range(10_000))
    monkeypatch.setattr(koszyki, "monotonic", lambda: float(next(zegar)))
    brama = Brama(dane)
    koszyki.bieg(None, dane, brama=brama)
    koszyki.zatwierdz(dane, data="2026-12-13")
    stan = koszyki.bieg(None, dane, brama=brama, do_k7=do_k7)
    ostatni = "K7" if do_k7 else "K9"
    assert stan["stan"] == "gotowe" and stan["krok"] == ostatni
    wywolania = sum(e.startswith(ostatni) for e in brama.etykiety)
    assert stan["czas_kroku_s"] >= wywolania >= 3
    assert json.loads((dane / "koszyki/stan.json").read_text())["czas_kroku_s"] == stan["czas_kroku_s"]
