"""Kryteria zapisane w ustawieniach są używane przez model w następnym biegu."""

import hashlib
from pathlib import Path

import pytest

from automat import polityka_oceny, reguly_odsiewu
from odsiew import ustawienia as ust

KORZEN = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("pole", "wartosc", "oczekiwany"), [
    ("odsiew_skrypt.tryb.slowa_zdalna", ["zdalnie-po-zmianie*"], "zdalnie-po-zmianie*"),
    ("odsiew_skrypt.tryb.slowa_zdalnosci", ["*zdalnosc-po-zmianie*"], "*zdalnosc-po-zmianie*"),
    ("odsiew.obszary_pasuja", ["Obszar po zmianie"], "Obszar po zmianie"),
    ("odsiew.obszary_odpadaja", ["Wykluczenie po zmianie"], "Wykluczenie po zmianie"),
    ("wzorce.firmy_blokowane", ["Firma po zmianie"], "Firma po zmianie"),
    ("odsiew.oferta_do_potwierdzenia", "kolejka", "kolejka"),
])
def test_eksport_uzywa_zapisanej_polityki(tmp_path, pole, wartosc, oczekiwany):
    from pomoc_ustawienia import kopia_wzorow
    from automat import konfiguracja, reguly_sesji, ustawienia_zapis

    kon = konfiguracja.wczytaj(str(kopia_wzorow(tmp_path)))
    ustawienia_zapis.zapisz(tmp_path / "odsiew.toml", {tuple(pole.split(".")): wartosc}, litera="O")
    instrukcja = reguly_sesji.eksport(kon)["odsiew"]
    assert oczekiwany in instrukcja
    assert "{{" + pole + "}}" not in instrukcja


@pytest.mark.parametrize(("kraj_skrypt", "jezyk", "oczekiwany"), [
    ({"regiony_dopuszczone": ["DACH"]}, {}, "DACH"),
    ({"kraje_z_jawnym_dopuszczeniem": ["Australia"]}, {}, "Australia"),
    ({}, {"dopuszczone": ["niemiecki"]}, "niemiecki"),
])
def test_geo_i_jezyk_z_konta(kraj_skrypt, jezyk, oczekiwany):
    wynik = reguly_odsiewu.renderuj(
        {"odsiew_skrypt": {"kraj": kraj_skrypt}, "triaz": {"jezyk": jezyk}},
        {"kraj": "Niemcy", "kraj_kod": "DE"},
    )
    assert "Niemcy" in wynik
    assert "DE" in wynik
    assert oczekiwany in wynik


def test_mozna_wylaczyc_blokade_jezyka():
    domyslny = reguly_odsiewu.renderuj({}, {})
    wylaczony = reguly_odsiewu.renderuj({"triaz": {"jezyk": {"blokuj_wymagany_poza_lista": False}}}, {})
    assert "Blokuj obowiązkowy biegły język spoza listy akceptowanych: `tak`" in domyslny
    assert "Blokuj obowiązkowy biegły język spoza listy akceptowanych: `nie`" in wylaczony



def test_zwiad_czyta_polityke_i_kraj_konta(monkeypatch):
    from odsiew.prompty import prompt_kanal

    monkeypatch.setattr(ust, "DANE", {"kanal": {"polityka_zwiadu": "Preferuj firmę w {kraj}."}})
    monkeypatch.setattr(ust, "KANDYDAT", {"kraj": "Hiszpania"})
    assert "Preferuj firmę w kraju „Hiszpania”." in prompt_kanal("{}", 1).tresc


def test_mapa_oceny_uzywa_wybranych_kryteriow():
    from automat import kryteria

    kandydat = {"preferencje": {"forma_umowy": ["B2B"], "prog_stawki": 12000}}
    # „Angielski” to nazwa kryterium usuniętego z mapy: zapisana na starym koncie jest pomijana.
    ustawienia = polityka_oceny.ustawienia({"ocena": {"kryteria_mapy": ["Angielski", "Stawka"]}})
    assert [k["klucz"] for k in kryteria.zloz({}, kandydat, mapa=ustawienia["kryteria_mapy"])] == ["stawka"]
    assert polityka_oceny.DOMYSLNE["kryteria_mapy"] == ["Stanowisko", "Tryb pracy", "Forma umowy", "Stawka"]


def test_potok_uzywa_ograniczen_i_platnych_kanalow_konta(tmp_path):
    import pytest
    from types import SimpleNamespace
    from automat import konfiguracja, kroki_kanal

    (tmp_path / "kandydat.toml").write_text('kraj = "Czechy"\n')
    plik = tmp_path / "odsiew.toml"
    plik.write_text("""[wzorce]
regiony_kanalu_ok = ["Morawy"]
ograniczenia_kanalu = ["Wyłącznie (.+)"]
platne_kanaly = ["premium.example"]
opis_platnego_kanalu = ["za opłatą"]
[kanal]
brak_dowodu_geo = "pomin"
[progi]
pewnosc_kanalu = 0.9
""")
    kon = konfiguracja.Konfiguracja({"sciezki": {}}, katalog=tmp_path)
    pytania = []
    k = SimpleNamespace(kon=kon, dane={"opis": "Wyłącznie Morawy"}, pytania=SimpleNamespace(dodaj=lambda *a: pytania.append(a)),
                        oferta={"kanal": "formularz"})
    kroki_kanal._kraj(k, ["Warszawa"])
    assert not pytania
    k.dane["opis"] = "Wyłącznie Polska"
    with pytest.raises(kroki_kanal.Zatrzymanie, match="Czechy"):
        kroki_kanal._kraj(k, [])
    with pytest.raises(kroki_kanal.Zatrzymanie, match="kanał płatny"):
        kroki_kanal._platny(k, "https://premium.example")
    k.oferta["kanal"] = "za opłatą"
    with pytest.raises(kroki_kanal.Zatrzymanie, match="kanał płatny"):
        kroki_kanal._platny(k, "https://firma.example")
    assert kroki_kanal.polityka_kanalu.prog_pewnosci(kon) == 0.9


def test_prog_dociagania_pracuj_z_konta(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from automat.kroki_bramki import krok_wiersz

    wiersz = {"tab": 624, "id": 7, "status": "", "opis": "Wymagania roli od pracodawcy."}
    magazyn = Mock()
    magazyn.wiersz.return_value = wiersz
    narzedzia = Mock()
    narzedzia.dociagnij.return_value = ("Rozszerzone wymagania roli i obowiązki od pracodawcy.", "")
    potok = {"min_dlugosc_opisu": 10, "min_opis_potoku": 10}
    k = SimpleNamespace(kon={"potok": potok}, magazyn=magazyn, narzedzia=narzedzia, kat=tmp_path,
                        oferta=wiersz.copy(), dane={})

    krok_wiersz(k)
    narzedzia.dociagnij.assert_not_called()
    potok["min_dlugosc_opisu"] = 100
    krok_wiersz(k)
    narzedzia.dociagnij.assert_called_once_with(wiersz)
    assert k.dane["opis"].startswith("Rozszerzone wymagania")


def test_dociaganie_opisow_z_konta(monkeypatch, tmp_path):
    import pomoc_odsiew as pomoc
    from odsiew import opisy, opisy_linkedin

    pomoc.konfiguracja(katalog=tmp_path, dociagnij_opis_ponizej=6, min_pobrany_opis=12,
                       limit_zapisanego_opisu=15, limit_opisow_linkedin=0)
    wiersze = [
        {"id": 1, "Job Description": "krótko", "Job URL": "https://www.pracuj.pl/praca/rola,1"},
        {"id": 2, "Job Description": "Dłuższy opis", "Job URL": "https://www.pracuj.pl/praca/rola,2"},
        {"id": 3, "Job Description": "", "Job URL": "https://www.linkedin.com/jobs/view/123449"},
    ]
    pobrane = []
    zapisane = []

    def pobierz(url):
        pobrane.append(url)
        return "pełny opis do zapisania"

    monkeypatch.setattr(opisy, "pobierz_strone", pobierz)
    monkeypatch.setattr(opisy, "ekstr_pracuj", lambda opis: opis)
    monkeypatch.setattr(opisy, "ogranicz", lambda tab, rows: rows)
    monkeypatch.setattr(opisy, "pobierz_pule", lambda tab, *, do_opisow: wiersze)
    monkeypatch.setattr(opisy, "zapisz", lambda tab, wpisy, **kwargs: zapisane.extend(wpisy))
    monkeypatch.setattr(opisy_linkedin, "posrednik_dla_adresu", lambda url, plik=None: "")
    opisy.dociagnij_opisy()
    assert pobrane == [wiersze[0]["Job URL"]]
    assert zapisane == [{"id": 1, "Job Description": "pełny opis do zapisania"}]
    monkeypatch.setattr(opisy, "pobierz_strone", lambda url: "krótki opis")
    opis, powod = opisy.opis_dla(wiersze[0])
    assert opis is None and powod.startswith("ekstrakcja za krótka")
