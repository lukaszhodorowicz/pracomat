"""Krok wymaganego języka na krótkich, zmyślonych fragmentach ofert."""

import pytest

from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz
from automat.ustawienia_odsiew_widok import widok_odsiew
from odsiew import skrypt_jezyk as sj
from odsiew import skrypt_ustawienia as su
from odsiew import ustawienia as ust


# Wypełniacz odsuwa nagłówek poza otoczenie zapisu (80 znaków), żeby decydowała sekcja, a nie zwrot obok.
LISTA = "- praca w zespole\n- doświadczenie w obsłudze klienta\n- samodzielność w działaniu\n- dobra organizacja pracy\n"


@pytest.fixture(autouse=True)
def puste_ustawienia(monkeypatch):
    monkeypatch.setattr(ust, "DANE", {})


def _decyzja(tytul="", opis=""):
    wynik = sj.jezyk({"tytul": tytul, "opis": opis})
    assert (wynik["krok"], wynik["kryterium"]) == (5, "język")
    return wynik["decyzja"]


@pytest.mark.parametrize(("tytul", "opis", "decyzja"), [
    ("German-Speaking Support", "", "odpada"),
    ("Konsultant z j. niemieckim", "", "odpada"),
    ("Specjalista z językiem niderlandzkim", "", "odpada"),
    ("Analyst with fluent French", "", "odpada"),
    ("Support Specialist", "Requirements: German: at least C1.", "odpada"),
    ("Support Specialist", "Bardzo dobra znajomość języka niemieckiego.", "odpada"),
    ("Support Specialist", "Fluent German is a plus.", "przechodzi"),
    ("Support Specialist", "Mile widziane:\n" + LISTA + "- biegła znajomość języka niemieckiego", "przechodzi"),
    ("Support Specialist", "Mile widziane:\n- coś\nWymagania:\n" + LISTA + "- biegła znajomość języka niemieckiego", "odpada"),
    ("English-speaking Support", "Fluent English, C1. Native Polish.", "przechodzi"),
    ("Support Specialist", "Fluent English. We work with teams in many countries.", "przechodzi"),
    ("", "Speak German fluently", "odpada"),
    ("", "Fluently speaking German", "odpada"),
    ("", "German fluency", "odpada"),
    ("", "Extremelyproficient German", "odpada"),
    ("", "Germanisation requires C1", "przechodzi"),
    ("", "Fluent proGerman", "przechodzi"),
    ("", "German: at least XC1 or C2X", "przechodzi"),
    ("", "German: at least C1+", "odpada"),
    ("", "Business\nlevel German", "przechodzi"),
    ("", "German business  level", "przechodzi"),
    ("", "Bardzo\tdobra niemiecki", "przechodzi"),
    ("", "Business-level German", "odpada"),
    ("", "Fluent German is a pluspoint", "przechodzi"),
    ("", "Fluent German is\na plus", "przechodzi"),
    ("", "Nice to-have:\n" + LISTA + "Fluent German", "przechodzi"),
    ("", "Nice-to have:\n" + LISTA + "Fluent German", "przechodzi"),
    ("", "Nice\nto have:\n" + LISTA + "Fluent German", "odpada"),
    ("", "Nice  to have:\n" + LISTA + "Fluent German", "odpada"),
    ("", "Extrasnice to have:\n" + LISTA + "Fluent German", "przechodzi"),
    ("", "Nice to have:\nNonrequirements:\n" + LISTA + "Fluent German", "odpada"),
    ("", "Nice to have:\nMust\nhave:\n" + LISTA + "Fluent German", "przechodzi"),
    ("Analyst with Germanic focus", "", "odpada"),
    ("Analyst herewith German", "", "odpada"),
    ("Analyst z\tjęzykiem fluent German", "", "odpada"),
    ("Support multilingualGerman-speaking", "", "odpada"),
    ("Praca z klientem niemieckim", "", "przechodzi"),
    ("Jazz German Band", "", "przechodzi"),
    ("Praca z niemieckim", "", "odpada"),
])
def test_decyzja(tytul, opis, decyzja):
    assert _decyzja(tytul, opis) == decyzja


def test_jezyk_dodany_do_akceptowanych(monkeypatch):
    rekord = ("German-Speaking Support", "Requirements: German: at least C1.")
    assert _decyzja(*rekord) == "odpada"
    monkeypatch.setattr(ust, "DANE", {"triaz": {"jezyk": {"dopuszczone": ["polski", "angielski", "niemiecki"]}}})
    assert _decyzja(*rekord) == "przechodzi"


def test_angielski_spoza_listy_odpada(monkeypatch):
    monkeypatch.setattr(ust, "DANE", {"triaz": {"jezyk": {"dopuszczone": ["polski"]}}})
    assert _decyzja("Support", "Fluent English is required.") == "odpada"


def test_wylaczona_blokada(monkeypatch):
    monkeypatch.setattr(ust, "DANE", {"triaz": {"jezyk": {"blokuj_wymagany_poza_lista": False}}})
    wynik = sj.jezyk({"tytul": "German-Speaking Support", "opis": "German: at least C1."})
    assert wynik["decyzja"] == "przechodzi"
    assert "kryterium wyłączone" in wynik["powod"]


@pytest.mark.parametrize(("pole", "wartosci", "tytul", "opis", "przed", "po"), [
    ("katalog", ["niemiecki: deutsch"], "German-Speaking Support", "", "odpada", "przechodzi"),
    ("katalog", ["baskijski: basque"], "Basque-speaking Support", "", "przechodzi", "odpada"),
    ("poziomy", ["native"], "Support", "German: at least C1.", "odpada", "przechodzi"),
    ("nieobowiazkowe", ["optional"], "Support", "Fluent German is a plus.", "przechodzi", "odpada"),
    ("nieobowiazkowe", ["is a plus", "optional"], "Support", "Fluent German, optional.", "odpada", "przechodzi"),
    ("naglowki_mile", ["extras"], "Support", "Mile widziane:\n" + LISTA + "- fluent German", "przechodzi", "odpada"),
    ("naglowki_mile", ["extras"], "Support", "Extras:\n" + LISTA + "- fluent German", "odpada", "przechodzi"),
    ("naglowki_wymogi", ["extras"], "Support", "Mile widziane:\n- coś\nExtras:\n" + LISTA + "- fluent German", "przechodzi", "odpada"),
    ("zwroty_w_tytule", ["-speak*"], "Analyst with German", "", "odpada", "przechodzi"),
    ("zwroty_w_tytule", ["with", "for"], "Support for German market", "", "przechodzi", "odpada"),
    ("zwroty_w_tytule", ["with"], "German-Speaking Support", "", "odpada", "przechodzi"),
    ("znakow_poziom_przed", 0, "", "Fluent German", "odpada", "przechodzi"),
    ("znakow_poziom_po", 0, "", "German fluent", "odpada", "przechodzi"),
    ("znakow_otoczenia", 0, "", "Fluent German is a plus", "przechodzi", "odpada"),
    ("znakow_naglowka", 0, "", "Nice to have:\n" + LISTA + "Fluent German", "przechodzi", "odpada"),
])
@pytest.mark.parametrize("portal", [None, "pracuj"])
def test_zapis_panelu(monkeypatch, tmp_path, pole, wartosci, tytul, opis, przed, po, portal):
    sciezka = ("odsiew_skrypt_portali", portal, "jezyk", pole) if portal else ("odsiew_skrypt", "jezyk", pole)
    klucz = next(k for k in uk.dla_zakladki("odsiew") if k.sciezka == sciezka)
    typ = "liczba" if isinstance(wartosci, int) else "lista"
    assert (klucz.plik, klucz.typ, klucz.sekcja, klucz.zwiniete) == ("O", typ, "Odsiew skryptem: język", True)
    rekord = {"tytul": tytul, "opis": opis, "zrodlo": "pracuj"}
    assert sj.jezyk(rekord)["decyzja"] == przed
    assert sj.jezyk(rekord)["decyzja"] == przed
    formularz = [str(wartosci)] if typ == "liczba" else wartosci
    zmiany, bledy = us.zbierz_zmiany([klucz], {klucz.nazwa: formularz}, {"O": {}})
    assert not bledy
    plik = tmp_path / "odsiew.toml"
    plik.write_text("", encoding="utf-8")
    uz.zapisz(plik, zmiany["O"], litera="O")
    dane, _ = us.wczytaj(plik)
    monkeypatch.setattr(ust, "DANE", dane)
    assert sj.jezyk(rekord)["decyzja"] == po
    assert sj.jezyk(rekord)["decyzja"] == po
    if portal:
        assert sj.jezyk({**rekord, "zrodlo": ""})["decyzja"] == przed


def test_najwieksza_odleglosc_z_panelu_nie_przepelnia_wzorca(monkeypatch):
    nazwa = "odsiew_skrypt.jezyk.znakow_poziom_przed"
    klucz = next(k for k in uk.dla_zakladki("odsiew") if k.nazwa == nazwa)
    assert klucz.max is not None
    _, bledy = us.zbierz_zmiany([klucz], {nazwa: [str(klucz.max + 1)]}, {"O": {}})
    assert nazwa in bledy
    zmiany, bledy = us.zbierz_zmiany([klucz], {nazwa: [str(klucz.max)]}, {"O": {}})
    assert not bledy
    wartosc = zmiany["O"][klucz.sciezka]
    monkeypatch.setattr(ust, "DANE", {"odsiew_skrypt": {"jezyk": {"znakow_poziom_przed": wartosc}}})
    assert _decyzja(opis="Fluent " + "x" * 50 + " German") == "odpada"


def test_wartosci_poczatkowe_z_prototypu():
    katalog = dict(sj.katalog(sj.DOMYSLNE["katalog"]))
    assert len(katalog) == 19
    assert katalog["niemiecki"] == ("german", "deutsch", "niemieck*")
    assert katalog["chiński"] == ("chinese", "mandarin", "chińsk*")
    assert {"B1", "B2", "C1", "C2"} <= set(sj.DOMYSLNE["poziomy"])
    assert sj.DOMYSLNE["zwroty_w_tytule"] == ["z", "with", "z językiem", "z j.", "-speak*"]


def test_tlumaczenie_ustawien_prototypu():
    assert su.z_prototypu({"jezyk": {"jezyki": ["polski"]}})["triaz"] == {"jezyk": {"dopuszczone": ["polski"]}}
    assert "triaz" not in su.z_prototypu({})


def test_widok_zawiera_grupe_jezyka():
    html = widok_odsiew(uk.dla_zakladki("odsiew"), {"O": {}}, None, {}, {}, sekcja="odsiew_skrypt")
    assert "Odsiew skryptem: język" in html
    for pole in sj.DOMYSLNE:
        assert f'name="odsiew_skrypt.jezyk.{pole}"' in html
        assert f'name="odsiew_skrypt_portali.pracuj.jezyk.{pole}"' in html
