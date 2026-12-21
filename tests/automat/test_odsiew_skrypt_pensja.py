"""Krok „pensja” odsiewu skryptem: widełki, przeliczenie na miesiąc, próg z Profilu i pola panelu."""

import pytest

from automat import ustawienia_klucze, ustawienia_schemat, ustawienia_zapis
from odsiew import skrypt_porownanie, skrypt_ustawienia, ustawienia
from odsiew.skrypt_pensja import pensja
from odsiew.skrypt_widelki import miesiecznie, przeliczenie, widelki

PROFIL = {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"}


@pytest.fixture(autouse=True)
def profil_25000(monkeypatch):
    monkeypatch.setattr(ustawienia, "DANE", {})
    monkeypatch.setattr(ustawienia, "KANDYDAT", {"preferencje": dict(PROFIL)})


def _profil(monkeypatch, **zmiany):
    monkeypatch.setattr(ustawienia, "KANDYDAT", {"preferencje": {**PROFIL, **zmiany}})


def _surowa(rekord):
    return skrypt_porownanie.decyzja_porownania(pensja(rekord))


def _pola(od, do, waluta="PLN", okres="MONTH"):
    return {"widelki_od": od, "widelki_do": do, "waluta": waluta, "okres_stawki": okres}


@pytest.mark.parametrize(("rekord", "surowa"), [
    (_pola(20000, 30000), "przechodzi"),
    (_pola(15000, 20000), "odpada"),
    ({"opis": "Wynagrodzenie: 20 000 - 30 000 PLN miesięcznie."}, "przechodzi"),
    ({"opis": "Wynagrodzenie: 15 000 - 20 000 zł / mies."}, "odpada"),
    ({"opis": "Stawka 150 PLN/h na fakturze."}, "przechodzi"),
    ({"opis": "Stawka 100 PLN/h na fakturze."}, "odpada"),
    ({"opis": "Pensja 300 000 PLN rocznie."}, "przechodzi"),
    ({"opis": "Pensja 240 000 PLN rocznie."}, "odpada"),
    (_pola(8000, 9000, waluta="CHF"), "nie wiem"),
    ({"opis": "Wynagrodzenie do 30 000 PLN."}, "nie wiem"),
])
def test_gorny_koniec_widelek_wobec_progu(rekord, surowa):
    wynik = pensja(rekord)
    assert wynik["krok"] == 6
    assert skrypt_porownanie.decyzja_porownania(wynik) == surowa
    assert wynik["decyzja"] == surowa  # zamianę na „do weryfikacji” robi przebieg (test_odsiew_skrypt_przebieg.py)


def test_przeliczenie_godzin_i_roku():
    p = przeliczenie("PLN")
    assert miesiecznie({"do": 100, "waluta": "PLN", "okres": "HOUR"}, p) == 16800
    assert miesiecznie({"do": 300000, "waluta": "PLN", "okres": "YEAR"}, p) == 25000
    assert miesiecznie({"do": 9000, "waluta": "CHF", "okres": "MONTH"}, p) is None
    assert miesiecznie({"do": 9000, "waluta": "PLN", "okres": None}, p) is None


def test_przychod_nie_jest_widelkami():
    rekord = {"opis": "Firma ma revenue 50 000 000 PLN rocznie i rośnie."}
    assert widelki(rekord) == ([], "")
    assert widelki(rekord, [])[0][0]["do"] == 50000000


def test_sekcja_podobnych_ofert_jest_odcieta():
    rekord = {"opis": "Opis roli bez kwot.\nPodobne oferty\nInna rola 10 000 PLN miesięcznie."}
    assert widelki(rekord) == ([], "")


@pytest.mark.parametrize("bez_widelek", ["przechodzi", "nie wiem"])
def test_oferta_bez_widelek(monkeypatch, bez_widelek):
    monkeypatch.setattr(ustawienia, "DANE", {"odsiew_skrypt": {"pensja": {"bez_widelek": bez_widelek}}})
    wynik = pensja({"opis": "Zespół marketingu, praca zdalna."})
    assert wynik["decyzja"] == bez_widelek
    assert "bez widełek" in wynik["powod"]


def test_prog_zero_wylacza_kryterium(monkeypatch):
    _profil(monkeypatch, prog_stawki=0)
    wynik = pensja(_pola(1000, 2000))
    assert wynik["decyzja"] == "przechodzi"
    assert "kryterium wyłączone" in wynik["powod"]


@pytest.mark.parametrize(("rekord", "profil", "stawka", "przed", "po"), [
    (_pola(20000, 30000), {"prog_stawki": 31000}, {}, "przechodzi", "odpada"),
    (_pola(20000, 30000), {"waluta_stawki": "EUR"}, {}, "przechodzi", "odpada"),
    ({"opis": "Stawka 100 PLN/h."}, {}, {"godziny_miesiaca": 250}, "odpada", "przechodzi"),
    ({"opis": "Stawka 1000 PLN/day."}, {}, {"dni_miesiaca": 25}, "odpada", "przechodzi"),
    (_pola(5000, 6000, waluta="EUR"), {}, {"kursy_pln": {"eur": 4.0}}, "przechodzi", "odpada"),
    (_pola(5000, 6000, waluta="GBP"), {}, {"kursy_pln": {"gbp": 4.0}}, "przechodzi", "odpada"),
    (_pola(6000, 7000, waluta="USD"), {}, {"kursy_pln": {"usd": 3.0}}, "przechodzi", "odpada"),
])
def test_profil_i_pola_stawki_zmieniaja_wynik(monkeypatch, rekord, profil, stawka, przed, po):
    assert _surowa(rekord) == przed
    _profil(monkeypatch, **profil)
    monkeypatch.setattr(ustawienia, "DANE", {"stawka": stawka})
    assert _surowa(rekord) == po


def _zapisz_pole(monkeypatch, tmp_path, nazwa, wartosc):
    klucz = next(k for k in ustawienia_klucze.dla_zakladki("odsiew") if k.nazwa == nazwa)
    assert (klucz.plik, klucz.sekcja) == ("O", "Odsiew skryptem: pensja")
    zmiany, bledy = ustawienia_schemat.zbierz_zmiany([klucz], {nazwa: wartosc}, {"O": {}})
    assert not bledy
    plik = tmp_path / "odsiew.toml"
    plik.write_text("", encoding="utf-8")
    ustawienia_zapis.zapisz(plik, zmiany["O"], litera="O")
    dane, _ = ustawienia_schemat.wczytaj(plik)
    monkeypatch.setattr(ustawienia, "DANE", dane)
    return klucz


@pytest.mark.parametrize("portal", [False, True])
def test_pole_bez_widelek_zmienia_wynik(monkeypatch, tmp_path, portal):
    prefiks = "odsiew_skrypt_portali.linkedin" if portal else "odsiew_skrypt"
    rekord = {"opis": "Zespół marketingu."}
    assert pensja(rekord)["decyzja"] == "przechodzi"
    klucz = _zapisz_pole(monkeypatch, tmp_path, f"{prefiks}.pensja.bez_widelek", ["nie wiem"])
    assert klucz.typ == "wybor"
    assert pensja(rekord)["decyzja"] == ("przechodzi" if portal else "nie wiem")
    assert pensja({**rekord, "zrodlo": "linkedin"})["decyzja"] == "nie wiem"


@pytest.mark.parametrize("portal", [False, True])
def test_lista_slow_nie_o_placy_zmienia_wynik(monkeypatch, tmp_path, portal):
    prefiks = "odsiew_skrypt_portali.linkedin" if portal else "odsiew_skrypt"
    rekord = {"opis": "Premia roczna 10 000 PLN miesięcznie za wyniki."}
    assert _surowa(rekord) == "odpada"
    klucz = _zapisz_pole(monkeypatch, tmp_path, f"{prefiks}.pensja.slowa_nie_o_placy", ["premi*"])
    assert (klucz.typ, klucz.zwiniete) == ("lista", True)
    assert _surowa(rekord) == ("odpada" if portal else "przechodzi")
    assert _surowa({**rekord, "zrodlo": "linkedin"}) == "przechodzi"


def test_porownanie_tlumaczy_sekcje_pensji(monkeypatch):
    proto = {"pensja": {"prog_miesieczny": 25000, "waluta": "PLN", "rozliczenie": "netto", "godzin_w_miesiacu": 160,
                        "dni_w_miesiacu": 20, "kursy_pln": {"EUR": 4.3, "USD": 3.7, "GBP": 5.0},
                        "bez_widelek": "nie wiem"}}
    dane = skrypt_ustawienia.z_prototypu(proto)
    kandydat = skrypt_ustawienia.kandydat_z_prototypu(proto)
    assert dane["stawka"] == {"godziny_miesiaca": 160, "dni_miesiaca": 20,
                              "kursy_pln": {"eur": 4.3, "usd": 3.7, "gbp": 5.0}}
    assert dane["odsiew_skrypt"]["pensja"] == {"bez_widelek": "nie wiem"}
    assert kandydat["preferencje"] == {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"}
    monkeypatch.setattr(ustawienia, "DANE", dane)
    monkeypatch.setattr(ustawienia, "KANDYDAT", kandydat)
    rekord = {"oferta": "1", "opis": "Stawka 150 PLN/h. " + "Zadania w zespole. " * 40}
    wiersz = {"oferta": "1", "kryterium": "pensja", "decyzja": "do weryfikacji", "decyzja_skryptu": "odpada"}
    wynik = skrypt_porownanie.porownaj([rekord], skrypt_porownanie._decyzje([wiersz]), kryteria=["pensja"])
    assert wynik["pensja"]["roznice"] == []
