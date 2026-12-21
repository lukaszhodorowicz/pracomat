"""Synchronizacja ułożonych koszyków na zmyślonej bazie i atrapie bramy."""

import json
import shutil
from pathlib import Path

import pytest

from automat import baza_czytaj, baza_koszyki as bieg, baza_koszyki_nowe as nowe, baza_zapis
from automat.baza_koszyki_podglad import Podglad, _nazwa, rozpakuj
from automat.brama import BladOdpowiedzi

FAKT = "**Zbudowałem** rejestr części do rowerów."
UMIEJETNOSCI = "10-umiejetnosci/analityka-pomiar.md"
DOSWIADCZENIE = "00-rdzen/doswiadczenie.md"
EDUKACJA = "00-rdzen/edukacja-certyfikaty.md"
PROFIL = "00-rdzen/profil.md"


@pytest.fixture(scope="module")
def _baza_z_koszykami(tmp_path_factory):
    dane = shutil.copytree(
        Path(__file__).resolve().parents[2] / "dane/przyklad",
        tmp_path_factory.mktemp("koszyki") / "dane",
    )
    brama = Podglad(dane)
    bieg.bieg(None, dane, brama=brama)
    bieg.zatwierdz(dane, data="2026-12-13")
    bieg.bieg(None, dane, brama=brama)
    return dane


@pytest.fixture
def dane(_baza_z_koszykami, tmp_path):
    return shutil.copytree(_baza_z_koszykami, tmp_path / "dane")


class Brama:
    BladModelu = RuntimeError

    def __init__(self, pewnosc=6, osiagniecie=True, bledy=None, przerwij=None):
        self.pewnosc = pewnosc
        self.osiagniecie = osiagniecie
        self.bledy = bledy or {}
        self.przerwij = przerwij
        self.wejscia = []

    def zapytaj(self, etap, system, tresc, *args, **kwargs):
        assert etap == "baza_koszyki"
        tekst = rozpakuj(tresc)
        nr = int(tekst.split(". ", 1)[0])
        self.wejscia.append((system, tekst))
        if len(self.wejscia) == self.przerwij:
            raise KeyboardInterrupt
        if "Wypisz te, które" in system:
            odp = {"koszyk": _nazwa(system), "zdania": [nr] if self.osiagniecie else []}
            odp.update(self.bledy.get("osiagniecia", {}))
        else:
            decyzja = {"nr": nr, "najlepszy_koszyk": 1, "pewnosc": self.pewnosc,
                       "dopisane": self.pewnosc > 5, "powod": "Pasuje do opisu."}
            decyzja.update(self.bledy.get("dopisanie", {}))
            odp = {"zdania": [decyzja]}
        return json.dumps(odp), {}


def odczytaj(dane, nazwa="koszyki"):
    return bieg.odczytaj(dane / f"koszyki/{nazwa}.json")


def koszyk(wynik, rodzaj):
    return next(k for k in wynik["koszyki"] if k["rodzaj"] == rodzaj)


def dodaj(dane, plik=UMIEJETNOSCI, fakt=FAKT, **opcje):
    return baza_zapis.dodaj(dane, plik, fakt, zloz=False, **opcje)


def migawka(dane):
    return {p.relative_to(dane): p.read_bytes() for p in (dane / "koszyki").rglob("*") if p.is_file()}


def sprawdz_bez_koszyka(dane, wynik):
    zdania = odczytaj(dane, "zdania")
    w_koszykach = {nr for k in wynik["koszyki"] for nr in k["zdania"]}
    oczekiwane = [z["nr"] for z in zdania if z["nr"] not in w_koszykach]
    assert set(wynik["bez_koszyka"]).isdisjoint(w_koszykach)
    assert wynik["bez_koszyka"] == oczekiwane == bieg.bez_koszyka(zdania, wynik["koszyki"])


def test_brak_zmian_nie_pisze_i_nie_pyta(dane):
    przed = migawka(dane)
    brama = Brama()
    assert nowe.roznice(dane) == {"nowe": [], "zniknely": [], "zmiana_sekcji": []}
    nowe.synchronizuj(None, dane, brama=brama)
    assert brama.wejscia == []
    assert migawka(dane) == przed


@pytest.mark.parametrize(("plik", "pewnosc", "osiagniecie", "wywolania"), [
    (UMIEJETNOSCI, 6, True, 2), (UMIEJETNOSCI, 6, False, 2),
    (UMIEJETNOSCI, 5, True, 1), (EDUKACJA, 5, True, 1),
    (DOSWIADCZENIE, 5, True, 2), (DOSWIADCZENIE, 6, True, 2),
])
def test_przydzial_i_osiagniecia(dane, plik, pewnosc, osiagniecie, wywolania, capsys):
    przed = odczytaj(dane)
    katalog = (dane / "koszyki/katalog.json").read_bytes()
    nr = przed["maks_nr"] + 1
    dodaj(dane, plik)
    zapisy = migawka(dane)
    assert nowe.main([str(dane), "--na-sucho"]) == 0
    podglad = capsys.readouterr().out
    assert migawka(dane) == zapisy
    brama = Brama(pewnosc, osiagniecie)
    nowe.synchronizuj(None, dane, brama=brama)
    assert len(brama.wejscia) == wywolania
    for system, tekst in brama.wejscia:
        assert tekst == f"{nr}. {FAKT}\n"
        assert system.strip() in podglad and tekst in podglad
    tematyczny = koszyk(przed, "tematyczny")
    system = brama.wejscia[0][0]
    assert f"1. {tematyczny['nazwa']}: {tematyczny['opis']}" in system
    assert all(f"{k['nr']}. {k['nazwa']}:" not in system for k in przed["koszyki"][1:])
    po = odczytaj(dane)
    assert po["maks_nr"] == nr and po["skrot_zdan"] != przed["skrot_zdan"]
    assert (dane / "koszyki/katalog.json").read_bytes() == katalog
    assert (nr in koszyk(po, "tematyczny")["zdania"]) == (pewnosc > 5)
    assert (nr in po["bez_koszyka"]) == (pewnosc <= 5 and plik not in (DOSWIADCZENIE, EDUKACJA))
    assert (nr in koszyk(po, "wyksztalcenie")["zdania"]) == (plik == EDUKACJA and pewnosc <= 5)
    sprawdz_bez_koszyka(dane, po)
    praca = koszyk(po, "doswiadczenie")
    assert (nr in praca["zdania"]) == (plik == DOSWIADCZENIE)
    if plik == DOSWIADCZENIE:
        zdanie = odczytaj(dane, "zdania")[-1]
        assert any(nr in s["zdania"] and s["naglowek"] == zdanie["sekcja"] for s in praca["sekcje"])
    if wywolania == 2:
        zrodlo = tematyczny if pewnosc > 5 else praca
        assert _nazwa(brama.wejscia[1][0]) == zrodlo["nazwa"]
    wyniki = koszyk(po, "osiagniecia")
    if osiagniecie and wywolania == 2:
        assert nr in wyniki["zdania"] and wyniki["z_koszykow"][str(nr)] == [zrodlo["nr"]]
    else:
        assert wyniki == koszyk(przed, "osiagniecia")


@pytest.mark.parametrize(("plik", "pewnosc", "osiagniecie", "w_bez_koszyka"), [
    (UMIEJETNOSCI, 6, True, False),
    (UMIEJETNOSCI, 6, False, False),
    (UMIEJETNOSCI, 5, True, True),
    (PROFIL, 6, False, False),
    (PROFIL, 5, True, True),
    (EDUKACJA, 6, True, False),
    (EDUKACJA, 5, True, False),
    (DOSWIADCZENIE, 6, True, False),
    (DOSWIADCZENIE, 5, True, False),
    (DOSWIADCZENIE, 5, False, False),
])
def test_bez_koszyka_tylko_zdania_poza_wszystkimi_koszykami(dane, plik, pewnosc, osiagniecie, w_bez_koszyka):
    przed = odczytaj(dane)
    sprawdz_bez_koszyka(dane, przed)
    skrot = dodaj(dane, plik)
    nowe.synchronizuj(None, dane, brama=Brama(pewnosc, osiagniecie))
    po = odczytaj(dane)
    nr = po["maks_nr"]
    assert (nr in po["bez_koszyka"]) == w_bez_koszyka
    sprawdz_bez_koszyka(dane, po)
    baza_zapis.usun(dane, skrot, zloz=False)
    nowe.synchronizuj(None, dane, brama=Brama(pewnosc, osiagniecie))
    po_usun = odczytaj(dane)
    assert nr not in po_usun["bez_koszyka"]
    sprawdz_bez_koszyka(dane, po_usun)


@pytest.mark.parametrize(("krok", "pola", "powod"), [
    ("dopisanie", {"nr": -1}, "spoza wejścia"),
    ("dopisanie", {"najlepszy_koszyk": 2}, "numer koszyka"),
    ("dopisanie", {"pewnosc": 11}, "od 1 do 10"),
    ("dopisanie", {"dopisane": False}, "niezgodne z progiem"),
    ("osiagniecia", {"koszyk": "Inny"}, "nazwę tego koszyka"),
    ("osiagniecia", {"zdania": [-1]}, "spoza wejścia"),
])
def test_bledna_odpowiedz_ma_jedna_powtorke(dane, krok, pola, powod):
    dodaj(dane)
    przed = odczytaj(dane)
    brama = Brama(bledy={krok: pola})
    with pytest.raises(BladOdpowiedzi, match=powod):
        nowe.synchronizuj(None, dane, brama=brama)
    assert len(brama.wejscia) == (2 if krok == "dopisanie" else 3)
    stan = bieg.stan(dane)
    assert stan["stan"] == "błąd" and powod in stan["blad"]
    assert odczytaj(dane) == przed


@pytest.mark.parametrize("znacznik", [None, "⛔", "⚠", ""])
def test_usuniecie_oznaczenie_lub_poprawka(dane, znacznik):
    skrot = dodaj(dane, DOSWIADCZENIE)
    nowe.synchronizuj(None, dane, brama=Brama())
    nr = odczytaj(dane)["maks_nr"]
    if znacznik is None:
        baza_zapis.usun(dane, skrot, zloz=False)
    else:
        baza_zapis.zastap(dane, skrot, FAKT if znacznik else "Skorygowany fakt.", znacznik=znacznik)
    assert [z["nr"] for z in nowe.roznice(dane)["zniknely"]] == [nr]
    brama = Brama()
    nowe.synchronizuj(None, dane, brama=brama)
    assert len(brama.wejscia) == (2 if znacznik == "" else 0)
    wynik = odczytaj(dane)
    assert all(nr not in k["zdania"] and str(nr) not in k.get("z_koszykow", {})
               for k in wynik["koszyki"])
    assert nr not in wynik["bez_koszyka"]
    sprawdz_bez_koszyka(dane, wynik)
    assert all(z["nr"] != nr for z in odczytaj(dane, "zdania"))
    dodaj(dane)
    nowe.synchronizuj(None, dane, brama=brama)
    assert odczytaj(dane)["maks_nr"] == nr + (2 if znacznik == "" else 1)


def test_przesuniecie_linii_adnotacja_i_zmiana_sekcji(dane):
    wpis = next(w for w in baza_czytaj.wpisy(dane) if w["plik"] == DOSWIADCZENIE and w["sekcja"])
    sciezka = dane / "baza-nowa" / DOSWIADCZENIE
    sciezka.write_text("\n" + sciezka.read_text().replace(
        wpis["adnotacja"], "_(potw. 2026-12-13, test)_"), encoding="utf-8")
    assert not any(nowe.roznice(dane).values())
    sekcja = wpis["sekcja"] + " (2020–2021)"
    baza_zapis.zmien_naglowek(dane, DOSWIADCZENIE, wpis["sekcja"], sekcja)
    zmiany = nowe.roznice(dane)
    assert not zmiany["nowe"] and not zmiany["zniknely"] and zmiany["zmiana_sekcji"]
    brama = Brama()
    nowe.synchronizuj(None, dane, brama=brama)
    assert not brama.wejscia
    assert sekcja in [s["naglowek"] for s in koszyk(odczytaj(dane), "doswiadczenie")["sekcje"]]


def test_wznowienie_od_przerwanego_wywolania(dane):
    dodaj(dane, fakt=FAKT)
    dodaj(dane, fakt="Zbudowałem sto stojaków.")
    brama = Brama(przerwij=4)
    nr = odczytaj(dane)["maks_nr"] + 1
    with pytest.raises(KeyboardInterrupt):
        nowe.synchronizuj(None, dane, brama=brama)
    assert odczytaj(dane)["maks_nr"] == nr
    assert bieg.stan(dane)["blad"]
    nowe.synchronizuj(None, dane, brama=brama)
    assert len(brama.wejscia) == 5
    assert brama.wejscia[-1] == brama.wejscia[-2]
    assert odczytaj(dane)["maks_nr"] == nr + 1


@pytest.mark.parametrize("usun", [False, True])
def test_przerwanie_pomiedzy_podmianami_plikow(dane, monkeypatch, usun):
    skrot = dodaj(dane)
    if usun:
        nowe.synchronizuj(None, dane, brama=Brama())
        baza_zapis.usun(dane, skrot, zloz=False)
    brama = Brama()
    oryginal = bieg.zapisz

    def zapisz(plik, wynik):
        if plik.name == "koszyki.json":
            raise KeyboardInterrupt
        oryginal(plik, wynik)

    with monkeypatch.context() as m:
        m.setattr(bieg, "zapisz", zapisz)
        with pytest.raises(KeyboardInterrupt):
            nowe.synchronizuj(None, dane, brama=brama)

    assert not any(nowe.roznice(dane).values())
    _, wejscia = bieg.dla_oceny(dane)
    assert ("Zbudowałem rejestr części do rowerów." in wejscia[0]["zdania"].values()) == (not usun)
    assert nowe.synchronizuj(None, dane, brama=brama)["stan"] == "gotowe"
    assert len(brama.wejscia) == (0 if usun else 2)
    assert not (dane / "koszyki" / bieg.TRANSAKCJA_SYNCHRONIZACJI).exists()
