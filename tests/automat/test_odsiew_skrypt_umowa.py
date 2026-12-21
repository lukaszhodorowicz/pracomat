"""Ocena formy umowy, odczyt list z panelu i porównanie decyzji skryptu."""

import pytest

from automat import ustawienia_klucze, ustawienia_schemat, ustawienia_zapis
from odsiew import skrypt_porownanie, skrypt_ustawienia, ustawienia
from odsiew.skrypt_umowa import formy, umowa


@pytest.fixture(autouse=True)
def profil_uop(monkeypatch):
    monkeypatch.setattr(ustawienia, "DANE", {})
    monkeypatch.setattr(ustawienia, "KANDYDAT", {"preferencje": {"forma_umowy": ["UoP"]}})


@pytest.mark.parametrize(("pole", "opis", "decyzja", "znalezione"), [
    ("Umowa o pracę", "", "przechodzi", {"UoP"}),
    ("Kontrakt B2B", "", "odpada", {"B2B"}),
    ("", "UoP / B2B", "przechodzi", {"UoP", "B2B"}),
    ("", "", "nie wiem", set()),
    ("", "Analizujesz rynek B2B.", "nie wiem", set()),
    ("FULL_TIME, CONTRACTOR", "", "odpada", {"B2B"}),
    ("Umowa zlecenie", "Podpiszemy umowę o pracę.", "przechodzi", {"UZ", "UoP"}),
    ("", "Forma współpracy: do wyboru B2B", "odpada", {"B2B"}),
    ("", "Forma współpracy. Do wyboru B2B", "nie wiem", set()),
    ("", "Contract:B2B", "odpada", {"B2B"}),
    ("", "Umowa\nzlecenia", "odpada", {"UZ"}),
])
def test_forma_umowy(pole, opis, decyzja, znalezione):
    rekord = {"rodzaj_umowy": pole, "opis": opis}
    wykryte, cytaty = formy(rekord)
    assert wykryte == znalezione
    wynik = umowa(rekord)
    assert wynik["krok"] == 6
    assert wynik["decyzja"] == decyzja
    assert skrypt_porownanie.decyzja_porownania(wynik) == decyzja
    if znalezione:
        assert wynik["cytat"] == " | ".join(cytaty)
        if pole and pole != "FULL_TIME, CONTRACTOR":
            assert cytaty[0] == f"pole portalu: {pole}"


@pytest.mark.parametrize(("przed", "po", "elastyczny"), [
    ("Based", "on\tB2B", False),
    ("Based", "on a\nB2B", False),
    ("B2B\ttype", "of contract", False),
    ("B2B\ttype of", "contract", False),
    ("na", "fakturze", False),
    ("Based on", "B2B", True),
    ("Based on", "a B2B", True),
    ("Based on a", "B2B", True),
    ("B2B", "type of contract", True),
    ("na", "B2B", True),
])
@pytest.mark.parametrize("odstep", [" ", "\n", "\t", "\u00a0", "  "])
def test_odstepy_we_frazach_b2b(przed, po, elastyczny, odstep):
    opis = przed + odstep + po
    rekord = {"opis": opis}
    wykryto = elastyczny or odstep == " "
    oczekiwane = ({"B2B"}, [" ".join(opis.split())]) if wykryto else (set(), [])
    assert formy(rekord) == oczekiwane
    assert skrypt_porownanie.decyzja_porownania(umowa(rekord)) == ("odpada" if wykryto else "nie wiem")


def test_pusty_profil_wylacza_kryterium(monkeypatch):
    monkeypatch.setattr(ustawienia, "KANDYDAT", {"preferencje": {"forma_umowy": []}})
    wynik = umowa({"rodzaj_umowy": "Kontrakt B2B"})
    assert wynik["decyzja"] == "przechodzi"
    assert "kryterium wyłączone" in wynik["powod"]


@pytest.mark.parametrize(("pole", "wpis", "rekord", "forma"), [
    ("wartosci_pola", "Etat=UoP", {"rodzaj_umowy": "ETAT"}, "UoP"),
    ("zwroty_uop", "zatrudnienie etatow*", {"opis": "Zatrudnienie etatowe."}, "UoP"),
    ("zwroty_uz", r"\bzlecenie okresowe\b", {"opis": "Zlecenie okresowe."}, "UZ"),
    ("zwroty_b2b", "współpraca fakturowana", {"opis": "Współpraca fakturowana."}, "B2B"),
])
@pytest.mark.parametrize("portal", [False, True])
def test_lista_panelu_zmienia_wynik(monkeypatch, tmp_path, pole, wpis, rekord, forma, portal):
    prefiks = "odsiew_skrypt_portali.linkedin" if portal else "odsiew_skrypt"
    nazwa = f"{prefiks}.umowa.{pole}"
    klucz = next(k for k in ustawienia_klucze.dla_zakladki("odsiew") if k.nazwa == nazwa)
    assert (klucz.plik, klucz.typ, klucz.sekcja, klucz.zwiniete) == (
        "O", "lista", "Odsiew skryptem: forma umowy", True,
    )
    assert umowa(rekord)["decyzja"] == "nie wiem"
    zmiany, bledy = ustawienia_schemat.zbierz_zmiany([klucz], {nazwa: [wpis]}, {"O": {}})
    assert not bledy
    plik = tmp_path / "odsiew.toml"
    plik.write_text("", encoding="utf-8")
    ustawienia_zapis.zapisz(plik, zmiany["O"], litera="O")
    dane, _ = ustawienia_schemat.wczytaj(plik)
    monkeypatch.setattr(ustawienia, "DANE", dane)
    if portal:
        assert umowa(rekord)["decyzja"] == "nie wiem"
    rekord = {**rekord, "zrodlo": "linkedin"}
    assert formy(rekord)[0] == {forma}
    assert umowa(rekord)["decyzja"] == ("przechodzi" if forma == "UoP" else "odpada")


@pytest.mark.parametrize("preferencje", [[], ["UoP"]])
def test_porownanie_czyta_profil_i_surowa_decyzje(monkeypatch, preferencje):
    kandydat = skrypt_ustawienia.kandydat_z_prototypu({"umowa": {"formy": preferencje}})
    assert kandydat["preferencje"]["forma_umowy"] == preferencje
    monkeypatch.setattr(ustawienia, "KANDYDAT", kandydat)
    rekord = {"oferta": "1", "opis": "Zadania w zespole. " * 60, "rodzaj_umowy": "Kontrakt B2B"}
    wiersz = {"oferta": "1", "kryterium": "forma umowy", "decyzja": "przechodzi"}
    if preferencje:
        wiersz.update(decyzja="do weryfikacji", decyzja_skryptu="odpada")
    wynik = skrypt_porownanie.porownaj([rekord], skrypt_porownanie._decyzje([wiersz]), kryteria=["forma umowy"])
    assert wynik["forma umowy"]["roznice"] == []


@pytest.mark.parametrize(("lista", "pole", "znalezione"), [
    (["Etat=UoP"], "b2b / full_time", {"B2B"}),  # własny wpis konta nie kasuje wartości początkowych
    (["Etat=UoP"], "ETAT", {"UoP"}),
    (["permanent="], "permanent / full_time", set()),  # „wartość=” wyłącza wartość początkową
    (["permanent=B2B"], "permanent", {"B2B"}),  # wpis konta ma pierwszeństwo przed początkowym
    ([], "b2b", set()),  # pusta lista wspólna wyłącza pole portalu
])
def test_lista_pola_z_panelu_uzupelnia_wartosci_poczatkowe(monkeypatch, lista, pole, znalezione):
    monkeypatch.setattr(ustawienia, "DANE", {"odsiew_skrypt": {"umowa": {"wartosci_pola": lista}}})
    assert formy({"rodzaj_umowy": pole})[0] == znalezione
