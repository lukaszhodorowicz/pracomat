"""Pełny bieg koszyków na fikcyjnej bazie, bez uruchamiania procesów i modeli."""

import json
import shutil
from pathlib import Path

import pytest

from automat import baza_koszyki as koszyki
from automat import baza_koszyki_zdania, stan
from automat.brama import BladOdpowiedzi


@pytest.fixture
def dane(tmp_path):
    return shutil.copytree(Path(__file__).resolve().parents[2] / "dane/przyklad", tmp_path / "dane")


class Atrapa:
    class BladModelu(RuntimeError):
        pass

    def __init__(self):
        self.wywolania = []
        self.przerwij = None

    def zapytaj(self, etap, system, tresc, *args, **kwargs):
        self.wywolania.append((system, tresc))
        nr = len(self.wywolania)
        if nr == self.przerwij:
            raise self.BladModelu("przerwanie testowe")
        if nr == 1:
            wynik = {"katalog": [{"nazwa": n, "opis": "Opis."} for n in ("A", "B")]}
        elif nr in (2, 4):
            wynik = {"koszyk": "A" if nr == 2 else "B", "zdania": [nr]}
        elif nr == 5:
            wynik = {"zdania": [
                {"nr": n, "najlepszy_koszyk": 1, "pewnosc": 1, "dopisane": False, "powod": "Próba."}
                for n in numery(tresc)
            ]}
        elif nr in (6, 7, 8):
            wynik = {"koszyk": ("A", "B", "Doświadczenie zawodowe")[nr - 6], "zdania": numery(tresc)[:1]}
        else:
            wynik = {"decyzje": [{"nr": n, "koszyk": (1, 2, 5)[nr - 9]} for n in numery(tresc)]}
        return json.dumps(wynik), {}


def numery(tresc):
    wejscie = tresc.split("\n---\n", 1)[1].rsplit("\n<<<", 1)[0]
    return [int(linia.split(". ", 1)[0]) for linia in wejscie.splitlines()]


def test_bieg_wznawia_i_uzywa_zamrozonych_zdan(dane):
    zdania = baza_koszyki_zdania.zdania(dane)
    brama = Atrapa()
    assert koszyki.bieg(None, dane, brama=brama)["stan"] == "do zatwierdzenia"
    assert len(brama.wywolania) == 1
    koszyki.zatwierdz(dane)
    brama.przerwij = 3
    with pytest.raises(brama.BladModelu, match="przerwanie"):
        koszyki.bieg(None, dane, brama=brama)
    assert "przerwanie" in koszyki.stan(dane)["blad"]
    shutil.rmtree(dane / "baza-nowa")
    assert koszyki.bieg(None, dane, brama=brama)["stan"] == "gotowe"
    assert koszyki.stan(dane)["postep"] == "10 z 10"
    assert len(brama.wywolania) == 11
    assert numery(brama.wywolania[2][1]) == numery(brama.wywolania[3][1])
    assert numery(brama.wywolania[3][1]) == [z["nr"] for z in zdania if z["nr"] != 2]
    wynik = koszyki.odczytaj(dane / "koszyki/koszyki.json")
    assert wynik["bez_koszyka"] == koszyki.bez_koszyka(zdania, wynik["koszyki"])
    assert set(wynik["bez_koszyka"]).isdisjoint({nr for k in wynik["koszyki"] for nr in k["zdania"]})
    assert wynik["skrot_zdan"] == koszyki.odcisk(wynik)
    assert len(koszyki.dla_oceny(dane)[1]) == 5
    wynik["koszyki"][0]["zdania"].append(3)
    assert wynik["skrot_zdan"] != koszyki.odcisk(wynik)
    wynik["koszyki"][0]["zdania"].pop()
    wynik["koszyki"][2]["sekcje"][0]["naglowek"] += " (zmiana)"
    assert wynik["skrot_zdan"] != koszyki.odcisk(wynik)
    koszyki.bieg(None, dane, brama=brama)
    assert len(brama.wywolania) == 11


def test_blokada_i_bledna_odpowiedz(dane):
    class Bledna(Atrapa):
        def zapytaj(self, *args, **kwargs):
            self.wywolania.append(args)
            with pytest.raises(koszyki.BiegJuzTrwa):
                koszyki.bieg(None, dane, brama=self)
            return "{}", {}

    brama = Bledna()
    db = stan.Stan(":memory:")
    try:
        with pytest.raises(BladOdpowiedzi, match="katalog"):
            koszyki.bieg(None, dane, brama=brama, stan_db=db)
        assert [(w["bieg"], w["wynik"]) for w in db.kroki_oferty(0, 0)] == [("baza", "blad")] * 2
    finally:
        db.zamknij()
    proby = sorted((dane / "koszyki/wyniki/proby").glob("*.json"))
    assert [koszyki.odczytaj(p)["odpowiedz"] for p in proby] == ["{}", "{}"]
    assert len(brama.wywolania) == 2
    assert "katalog" in koszyki.stan(dane)["blad"]


def test_odtworzenie_i_wczytanie(dane, tmp_path, capsys):
    from automat.baza_koszyki_odtworzenie import main, odtworz
    from automat.baza_koszyki_podglad import Podglad, rozpakuj

    wzorzec = tmp_path / "archiwum"
    wejscia = wzorzec / "wejscia"
    wejscia.mkdir(parents=True)
    zdania = baza_koszyki_zdania.zdania(dane)
    koszyki.zapisz(wzorzec / "zdania.json", zdania)
    pliki = {
        "K2": (f"krok2-cv-{len(zdania)}.txt", None),
        "K4, koszyk 1": ("krok4-cv-pozostale-01.txt", "k4/koszyk-01.json"),
        "K7, koszyk 1": ("krok6-koszyk-01.txt", "k7/osiagniecia-01.json"),
        "K7, koszyk 2": ("krok6-koszyk-02.txt", "k7/osiagniecia-02.json"),
        "K9, koszyk 1": ("krok7-koszyk-01.txt", "k9/decyzje-01.json"),
        "K9, koszyk 4": ("krok7-koszyk-04.txt", "k9/decyzje-04.json"),
    }

    class ZapisPrototypu(Podglad):
        def zapytaj(self, etap, system, tresc, *args, **kwargs):
            krok = koszyki.stan(self.dane)["krok"]
            nr = numery(tresc)
            odpowiedz = self.odpowiedz(krok, system, nr)
            if krok == "K5":
                wejscie, plik = f"krok5-zdania-{len(nr)}.txt", "k5.json"
                archiwum = [{k: v for k, v in d.items() if k != "powod"} for d in odpowiedz["zdania"]]
            else:
                wejscie, plik = pliki[krok]
                archiwum = odpowiedz.get("decyzje", odpowiedz)
            (wejscia / wejscie).write_text(rozpakuj(tresc), encoding="utf-8")
            if plik:
                koszyki.zapisz(wzorzec / "wyniki" / plik, archiwum)
            return json.dumps(odpowiedz), {}

    brama = ZapisPrototypu(dane)
    koszyki.bieg(None, dane, brama=brama)
    katalog = koszyki.zatwierdz(dane)
    koszyki.zapisz(wzorzec / "katalog-v2.json", [
        {"nazwa": k["nazwa"], "opis": k["opis"]} for k in katalog["pozycje"]
    ])
    koszyki.bieg(None, dane, brama=brama)
    cel = dane / "koszyki"
    przed = koszyki.odczytaj(cel / "wyniki/przed-porzadkowaniem.json")
    koncowe = koszyki.odczytaj(cel / "koszyki.json")["koszyki"]
    for folder, kolekcja in (("przed-porzadkowaniem", przed), ("koncowe", koncowe)):
        for k in kolekcja:
            koszyki.zapisz(wzorzec / folder / f"koszyk-{k['nr']:02}.json", {**k, "koszyk": k["nazwa"]})
    shutil.copyfile(cel / "przeniesienia.json", wzorzec / "przeniesienia.json")

    docelowy = tmp_path / "import"
    dla_oceny = odtworz(dane, wzorzec, zapisz_do=docelowy)
    assert dla_oceny == koszyki.dla_oceny(docelowy) == koszyki.dla_oceny(dane)
    assert koszyki.stan(docelowy)["stan"] == "gotowe"
    assert koszyki.odczytaj(docelowy / "koszyki/katalog.json")["zatwierdzony"] == "2026-12-13"
    assert koszyki.odczytaj(docelowy / "koszyki/zdania.json") == zdania
    assert "Tylko we wzorcu" in capsys.readouterr().out

    pierwsze = wejscia / f"krok2-cv-{len(zdania)}.txt"
    pierwsze.write_text(pierwsze.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    niezgodny = tmp_path / "niezgodny"
    assert main(["--dane", str(dane), "--wzorzec", str(wzorzec), "--zapisz-do", str(niezgodny)]) == 1
    assert not niezgodny.exists()


def test_na_sucho_pelne_zapytania_bez_zapisu(dane, capsys):
    assert koszyki.main(["na-sucho", "--dane", str(dane)]) == 0
    wydruk = capsys.readouterr().out
    for krok in ("K2", "K4", "K5", "K7", "K9"):
        assert f"=== {krok}" in wydruk
    assert "<<<OBCA_TRESC" in wydruk
    assert not (dane / "koszyki").exists()
