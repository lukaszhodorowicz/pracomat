"""Kontrola filtrów na teczkach produkcji (`potok/kontrola_filtrow.py`): osobno od testów scalania, zgłasza sprawę.

Próbę pytest i polecenie zgłoszenia podmienia atrapa `uruchom`, więc test nie startuje procesów ani nie czyta produkcji.
"""

from __future__ import annotations

import io
import json
import subprocess

import pytest

from potok import kontrola_filtrow as kf

PADLO = (
    "..F\n=========================== short test summary info ============================\n"
    "FAILED tests/automat/test_filtry_na_produkcji.py::test_filtr_na_wszystkich_zdaniach_z_produkcji[strona_baza_pytania._ludzki]"
    " - strona_baza_pytania._ludzki: 6 pozostałości w 91 zdaniach, np. ['wyniki/firma/pytania.md:10: numer_wiersza']\n"
    "FAILED tests/automat/test_filtry_na_produkcji.py::test_ekran_rozstrzygniec_z_produkcji_bez_nazw_plikow_i_numerow_linii"
    " - 7 pozostałości w 454 rozstrzygnięciach\n2 failed, 180 passed in 40.00s\n"
)


class Atrapa:
    def __init__(self, *, kod_proby=1, wydruk=PADLO, kod_zgloszenia=0):
        self.kod_proby, self.wydruk, self.kod_zgloszenia = kod_proby, wydruk, kod_zgloszenia
        self.wywolania: list[tuple[list[str], dict]] = []

    def __call__(self, polecenie, **opcje):
        self.wywolania.append((polecenie, opcje))
        if "pytest" in polecenie:
            return subprocess.CompletedProcess(polecenie, self.kod_proby, self.wydruk, "")
        return subprocess.CompletedProcess(polecenie, self.kod_zgloszenia)

    @property
    def zgloszenia(self) -> list[list[str]]:
        return [p for p, _ in self.wywolania if "pytest" not in p]


def _bieg(tmp_path, atrapa, *dalsze):
    wyjscie = io.StringIO()
    argv = ["--wydanie", str(tmp_path), "--stan", str(tmp_path / "stan" / "kontrola.json"), *dalsze]
    kod = kf.main([*argv, "--zglos", "zglos", "--projekt", "cv-match", "--zdanie"], wyjscie, atrapa)
    return kod, json.loads(wyjscie.getvalue())


def test_proba_biegnie_na_danych_produkcji_z_jawnym_wlaczeniem(tmp_path):
    atrapa = Atrapa(kod_proby=0, wydruk="182 passed\n")
    kod, wynik = _bieg(tmp_path, atrapa, "--baza-stanu", str(tmp_path / "stan.db"), "--python", "py-testow")
    polecenie, opcje = atrapa.wywolania[0]
    assert (kod, wynik["wynik"]) == (0, "czysto") and not atrapa.zgloszenia
    assert polecenie[:4] == ["py-testow", "-m", "pytest", kf.PROBA] and "-rf" in polecenie
    assert kf.PROBA_PACZKI in polecenie
    assert opcje["env"]["CV_MATCH_KONTROLA_PRODUKCJI"] == "1"
    assert int(opcje["env"]["COLUMNS"]) >= 1000  # bez tego pytest ucina opis pozostałości
    assert opcje["env"]["CV_MATCH_KOPIA_PRODUKCJI"] == str(tmp_path)
    assert opcje["env"]["CV_MATCH_KOPIA_STANU"] == str(tmp_path / "stan.db")


def test_pozostalosci_ida_do_dyspozytora_jednym_zdaniem(tmp_path):
    atrapa = Atrapa()
    kod, wynik = _bieg(tmp_path, atrapa)
    assert (kod, wynik["wynik"]) == (0, "zgłoszono")
    [zgloszenie] = atrapa.zgloszenia
    assert zgloszenie[:4] == ["zglos", "--projekt", "cv-match", "--zdanie"]
    zdanie = zgloszenie[4]
    assert "2 próbach" in zdanie and "strona_baza_pytania._ludzki" in zdanie and zdanie.endswith(".")
    assert "pytania.md" not in zdanie  # położenia zdań zostają w dzienniku usługi, nie w tytule sprawy
    assert wynik["opisy"][0].startswith("strona_baza_pytania._ludzki: 6 pozostałości")


def test_ta_sama_sprawa_nie_wraca_az_kontrola_przejdzie_czysto(tmp_path):
    atrapa = Atrapa()
    _bieg(tmp_path, atrapa)
    kod, wynik = _bieg(tmp_path, atrapa)
    assert (kod, wynik["wynik"], len(atrapa.zgloszenia)) == (0, "pozostałości już zgłoszone", 1)
    atrapa.kod_proby, atrapa.wydruk = 0, "182 passed\n"
    assert _bieg(tmp_path, atrapa)[1]["wynik"] == "czysto"
    atrapa.kod_proby, atrapa.wydruk = 1, PADLO
    assert _bieg(tmp_path, atrapa)[1]["wynik"] == "zgłoszono" and len(atrapa.zgloszenia) == 2


def test_padniete_zgloszenie_wraca_przy_nastepnym_biegu(tmp_path):
    atrapa = Atrapa(kod_zgloszenia=3)
    assert _bieg(tmp_path, atrapa)[0] == 1
    atrapa.kod_zgloszenia = 0
    assert _bieg(tmp_path, atrapa)[1]["wynik"] == "zgłoszono"


@pytest.mark.parametrize(("kod_proby", "wydruk"), [(2, "Interrupted: 1 error during collection\n"), (1, "1 failed\n"), (5, "")])
def test_proba_bez_wyniku_to_blad_bez_zgloszenia(tmp_path, kod_proby, wydruk):
    atrapa = Atrapa(kod_proby=kod_proby, wydruk=wydruk)
    kod, wynik = _bieg(tmp_path, atrapa)
    assert kod == 1 and wynik["wynik"].startswith("próba nie przeszła do końca") and not atrapa.zgloszenia


def test_blad_paczki_ma_opis_bez_wartosci_z_danych(tmp_path):
    atrapa = Atrapa(wydruk=f"FAILED {kf.PROBA_PACZKI} - Trafienie w automat/przyklad.py\n")
    kod, wynik = _bieg(tmp_path, atrapa)
    assert (kod, wynik["wynik"]) == (0, "zgłoszono")
    [zgloszenie] = atrapa.zgloszenia
    assert "prywatności paczki wydania" in zgloszenie[-1]
    assert "automat/przyklad.py" not in zgloszenie[-1]
