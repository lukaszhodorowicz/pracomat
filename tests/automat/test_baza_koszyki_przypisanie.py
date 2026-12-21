"""Przebieg K4 i K5 na fikcyjnej bazie, bez wywołań modelu."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from automat import baza_koszyki_kontrola as kontrola
from automat import baza_koszyki_przypisanie as przypisanie
from automat import baza_koszyki_zdania, obca_tresc
from automat.brama import BladOdpowiedzi
from test_baza_koszyki_katalog import Atrapa


KATALOG = {"zatwierdzony": "2026-12-13", "pozycje": [
    {"nr": nr, "nazwa": f"Obszar {nr}", "opis": f"Opis {nr}", "rodzaj": "tematyczny"}
    for nr in range(1, 4)
] + [{"nr": 4, "nazwa": "Wykształcenie", "opis": "Szkoły", "rodzaj": "wyksztalcenie"}]}


@pytest.fixture
def zdania():
    dane = Path(__file__).resolve().parents[2] / "dane" / "przyklad"
    wynik = baza_koszyki_zdania.zdania(dane)[:14]
    assert len(wynik) >= 12
    return wynik


def k4(koszyk, *numery):
    return {"koszyk": f"Obszar {koszyk}", "zdania": list(numery)}


def decyzja(nr, pewnosc):
    return {"nr": nr, "najlepszy_koszyk": 2, "pewnosc": pewnosc,
            "dopisane": pewnosc > 5, "powod": "Opis pasuje do obszaru."}


def k5(zdania):
    return {"zdania": [decyzja(z["nr"], 6 if z["nr"] == 2 else 5) for z in zdania if z["nr"] != 1]}


def tekst(wywolanie):
    return wywolanie[2].split("\n---\n", 1)[1].rsplit(f"\n{obca_tresc.KONIEC}", 1)[0]


def test_kolejnosc_i_prog(tmp_path, zdania):
    brama = Atrapa(k4(1, 1), k4(2), k4(3), k5(zdania))
    wynik = przypisanie.przypisz(None, zdania, KATALOG, dane=tmp_path, brama=brama)
    assert tekst(brama.wywolania[0]) == "".join(f"{z['nr']}. {z['tekst']}\n" for z in zdania)
    for wywolanie in brama.wywolania[1:]:
        assert tekst(wywolanie) == tekst(brama.wywolania[0]).split("\n", 1)[1]
    assert "2. Obszar 2: Opis 2" in brama.wywolania[-1][1]
    assert "Wykształcenie" not in brama.wywolania[-1][1]
    assert wynik == {"koszyki": {1: [1], 2: [2], 3: []}, "przypisane_k4": 1,
                     "dopisane_k5": 1, "bez_koszyka": [z["nr"] for z in zdania[2:]]}
    assert json.loads((tmp_path / "koszyki/wyniki/k5.json").read_text()) == k5(zdania)


def test_przerwanie_i_wznowienie(tmp_path, zdania):
    brama = Atrapa(k4(1, 1))
    with pytest.raises(StopIteration):
        przypisanie.przypisz(None, zdania, KATALOG, dane=tmp_path, brama=brama)
    plik = tmp_path / "koszyki/wyniki/k4-01.json"
    assert json.loads(plik.read_text()) == k4(1, 1)

    wznowienie = Atrapa(k4(2), k4(3), k5(zdania))
    wynik = przypisanie.przypisz(None, zdania, KATALOG, dane=tmp_path, brama=wznowienie)
    assert len(wznowienie.wywolania) == 3
    assert "Obszar 2" in wznowienie.wywolania[0][1]
    assert przypisanie.przypisz(None, zdania, KATALOG, dane=tmp_path, brama=Atrapa()) == wynik


def test_bledny_numer_zatrzymuje_po_powtorzeniu(tmp_path, zdania):
    brama = Atrapa(k4(1, 999), k4(1, 999))
    stan = Mock()
    with pytest.raises(BladOdpowiedzi, match=r"K4.*999.*wejści") as blad:
        przypisanie.przypisz(None, zdania, KATALOG, dane=tmp_path, brama=brama, stan=stan)
    assert len(brama.wywolania) == 2
    assert stan.zapisz_krok.call_args.args[2]["powod"] == str(blad.value)
    assert not (tmp_path / "koszyki/wyniki/k4-01.json").exists()


def test_kontrola_wykrywa_dwa_koszyki():
    with pytest.raises(BladOdpowiedzi, match=r"K4.*7.*koszyk"):
        kontrola.sprawdz_rozlacznosc({1: [7], 2: [7]}, "K4")


@pytest.mark.parametrize(("zmiana", "powod"), [
    ({"nr": 99}, "99.*wejści"),
    ({"nr": True}, "numer"),
    ({"najlepszy_koszyk": 4}, "koszyk"),
    ({"pewnosc": 0}, "pewność"),
    ({"pewnosc": True}, "pewność"),
    ({"dopisane": True}, "progiem"),
    ({"dopisane": 0}, "progiem"),
    ({"powod": ""}, "powód"),
])
def test_umowa_k5(zmiana, powod):
    with pytest.raises(BladOdpowiedzi, match="K5.*" + powod):
        kontrola.sprawdz_dopisanie({"zdania": [{**decyzja(1, 5), **zmiana}]}, {1}, 3)


@pytest.mark.parametrize(("decyzje", "powod"), [
    ([], "brak.*1"),
    ([decyzja(1, 5), decyzja(1, 5)], "1.*powtórz"),
])
def test_k5_jedna_decyzja_na_zdanie(decyzje, powod):
    with pytest.raises(BladOdpowiedzi, match="K5.*" + powod):
        kontrola.sprawdz_dopisanie({"zdania": decyzje}, {1}, 3)
