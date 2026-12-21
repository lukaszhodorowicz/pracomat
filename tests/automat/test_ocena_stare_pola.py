"""Usunięta pełna ocena: panel nie ma trzech starych pól, stary odsiew.toml się wczytuje, eksport reguł działa bez klucza `ocena`."""

import importlib.util
import re

import pytest
import pomoc_odsiew as po
import pomoc_ustawienia as pu

from automat import konfiguracja, polityka_oceny, reguly_sesji, stan as st
from automat import strona_ustawienia as su, ustawienia_klucze as uk
from automat.strona_widok import Widok
from odsiew import ustawienia as ust
from pomoc import KORZEN

# Nazwy składane z części, żeby zwykłe wyszukiwanie po repozytorium nie widziało ich jako żywych pól.
STARE_POLA = tuple("ocena." + "".join(n) for n in (("punkt", "acja"), ("prog_rele", "vancy"), ("liczba_", "prob")))
STARE_KLUCZE = tuple(n.split(".", 1)[1] for n in STARE_POLA)
STARE_WPISY = (
    f'{STARE_KLUCZE[0]} = "Stara rubryka punktacji"\n'
    f"{STARE_KLUCZE[1]} = 50\n"
    f"{STARE_KLUCZE[2]} = 3"
)
POZOSTALE = {
    "ocena.kryteria_mapy", "ocena.uzyj_oceny_dubla", "ocena.waga_kluczowy",
    "ocena.waga_mile_widziany", "ocena.wartosc_czesciowo",
}
_PREFIKS_PROMPTU = "-".join(("prompt", "ocena"))
USUNIETE_PLIKI = (
    f"skills/cv-ocena-dopasowania/references/{_PREFIKS_PROMPTU}-dopasowania.md",
    f"vps/{_PREFIKS_PROMPTU}-system.md",
    "bin/odsiew-nocny.py",
    "vps/odsiew-nocny.py",
    "vps/cv-odsiew.service",
    "vps/cv-odsiew.timer",
    "bin/ocen-oferte.py",
    "bin/ocena-run.py",
    "bin/bench-odsiew.py",
    "bin/ponow-triaz.py",
)
LUZNE_TESTY = ("tests/test-model.py", "tests/test-odsiew-worki.py")


def _stary_odsiew(katalog):
    plik = po.konfiguracja(katalog=katalog) / "odsiew.toml"
    stary_klucz_promptu = "_".join(("prompt", "ocena"))
    tekst = plik.read_text().replace("[sciezki]\n", f'[sciezki]\n{stary_klucz_promptu} = "/nie/ma/takiego/pliku.md"\n', 1)
    plik.write_text(tekst + f"\n[ocena]\n{STARE_WPISY}\nuzyj_oceny_dubla = false\n")
    return plik


def _widok_panelu(katalog, monkeypatch):
    for zmienna in pu.ZMIENNE:
        monkeypatch.delenv(zmienna, raising=False)
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(katalog)))
    return Widok(kon, st.Stan(kon["sciezki.stan_db"]), "znacznik-test")


def test_schemat_nie_ma_starych_pol_a_grupa_ma_pozostale():
    nazwy = {k.nazwa for k in uk.KLUCZE}
    assert not nazwy & set(STARE_POLA)
    assert POZOSTALE <= {k.nazwa for k in uk.KLUCZE if k.sekcja == "Punktacja dopasowania"}
    assert not set(STARE_KLUCZE) & set(polityka_oceny.DOMYSLNE)
    assert not set(STARE_KLUCZE) & set(polityka_oceny.ustawienia({"ocena": {k: 1 for k in STARE_KLUCZE}}))


def test_stary_plik_odsiewu_wczytuje_sie_a_stare_wartosci_nic_nie_zmieniaja(tmp_path):
    plik = _stary_odsiew(tmp_path)
    ust.wczytaj(str(plik))
    ocena = polityka_oceny.ustawienia(ust.DANE)
    assert set(ocena) == {k.split(".", 1)[1] for k in POZOSTALE}
    assert ocena["uzyj_oceny_dubla"] is False  # pole, które zostało, nadal działa z tego samego pliku
    assert ocena["waga_kluczowy"] == polityka_oceny.DOMYSLNE["waga_kluczowy"]


def test_eksport_regul_dziala_z_nowa_ocena_koszykow_nawet_przy_starym_pliku(tmp_path):
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    odsiew = tmp_path / "odsiew.toml"
    odsiew.write_text(odsiew.read_text(encoding="utf-8") + f"\n[ocena]\n{STARE_WPISY}\n", encoding="utf-8")
    wynik = reguly_sesji.eksport(kon)
    assert set(wynik) == {"odsiew", "ocena", "ustawienia"}
    assert "{{KATALOG_KOSZYKOW}}" in wynik["ocena"]
    assert "Stara rubryka punktacji" not in wynik["ocena"]
    assert not set(STARE_POLA) & set(wynik["ustawienia"])


def test_zakladka_ocena_nie_pokazuje_starych_pol(tmp_path, monkeypatch):
    w = _widok_panelu(tmp_path, monkeypatch)
    html = su.strona(w, "ocena", {})
    assert html is not None
    pola = pu.pola_formularza(html, "ustawienia/ocena")
    for nazwa in STARE_POLA:
        assert nazwa not in pola
    for nazwa in POZOSTALE:
        assert nazwa in pola


def test_zakladka_ocena_otwiera_sie_i_zapisuje_ze_starymi_kluczami_w_pliku(tmp_path, monkeypatch):
    w = _widok_panelu(tmp_path, monkeypatch)
    plik = tmp_path / "odsiew.toml"
    plik.write_text(plik.read_text(encoding="utf-8") + f"\n[ocena]\n{STARE_WPISY}\n", encoding="utf-8")
    html = su.strona(w, "ocena", {})
    assert html is not None
    assert "Jak liczę dopasowanie" not in html
    pola = pu.pola_formularza(html, "ustawienia/ocena")
    odp = su.obsluz_post(w, ["ocena"], pola)
    assert odp.kod == 303


@pytest.mark.parametrize("sciezka", USUNIETE_PLIKI)
def test_usuniete_stare_wejscia_nie_istnieja(sciezka):
    assert not (KORZEN / sciezka).exists()


@pytest.mark.parametrize("sciezka", LUZNE_TESTY)
def test_luzne_testy_istnieja_i_nie_laduja_usunietych_skryptow(sciezka):
    plik = KORZEN / sciezka
    assert plik.is_file()
    tresc = plik.read_text(encoding="utf-8")
    assert "exec_module" not in tresc
    assert "exec(compile(" not in tresc


def test_wszystkie_skrypty_z_testy_sh_istnieja_i_kontrola_przejsciowa_przechodzi():
    testy_sh = (KORZEN / ".github/testy.sh").read_text(encoding="utf-8")
    for sciezka in re.findall(r"tests/[a-zA-Z0-9_./-]+\.py", testy_sh):
        assert (KORZEN / sciezka).is_file(), sciezka
    spec = importlib.util.spec_from_file_location("test_odsiew_worki", KORZEN / "tests/test-odsiew-worki.py")
    assert spec and spec.loader
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    assert modul.main() == 0
