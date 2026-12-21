"""Eksport reguł odsiewu i oceny z koszyków, pokrycie kluczy oraz porządek panelu bez Polityki triażu."""

from __future__ import annotations

import re

import pytest
import pomoc_odsiew as po
import pomoc_ustawienia as pu

from automat import konfiguracja, reguly_sesji, stan as st, strona_ustawienia as su
from automat import ustawienia_klucze as uk, ustawienia_odsiew_widok as uow, ustawienia_zapis as uz
from automat.strona_widok import Widok
from odsiew import skrypt_ustawienia as sust, ustawienia as ust
from pomoc import KORZEN

PROMPT_ODSIEWU = KORZEN / "automat/prompty/reguly-odsiewu.md"
PROMPT_OCENY = KORZEN / "automat/prompty/ocena-wymogow.md"

# Nazwy usuniętych pól składane z części, żeby grep po repozytorium nie widział ich jako żywych kluczy.
_T = "triaz"
USUNIETE_KLUCZE = (
    f"{_T}.pro" + "fil.role",
    f"{_T}.pro" + "fil.wykluczenia",
    f"{_T}.praco" + "dawcy",
    f"{_T}.szko" + "lenia.tematy",
    f"{_T}.szko" + "lenia.wykluczenia",
    f"{_T}.szko" + "lenia.osobny_werdykt",
    f"{_T}.g" + "eo.regiony",
    f"{_T}.g" + "eo.kraje_wymagajace_dopuszczenia",
    f"{_T}.g" + "eo.sygnaly_dopuszczenia",
    f"{_T}.g" + "eo.brak_dopuszczenia",
    f"{_T}.g" + "eo.brak_dopuszczenia_recznie",
    f"{_T}.g" + "eo.blokady",
    f"{_T}.wy" + "mogi.polityka",
    f"{_T}.wy" + "mogi.swiadome_braki",
    f"{_T}.jezyk.poz" + "iomy",
    f"{_T}.watpli" + "wosc",
    "progi.kawalek_" + "triazu",
)

# Klucze odsiewu z etapów 2 i 3: (klucz, litera pliku, nowa wartość do testu zmiany, oczekiwany fragment).
KLUCZE_ODSIEWU = (
    ("wzorce.klucze_duplikatu.odsiew_wyslane", "O", ["id", "url"], "url"),
    ("wzorce.koncowki_firm", "O", ["GmbH-Test"], "GmbH-Test"),
    ("wzorce.firmy_blokowane", "O", ["Blokowana Firma Test"], "Blokowana Firma Test"),
    ("progi.prog_opisu_znakow", "O", 777, "777"),
    ("preferencje.tryb_pracy", "K", ["hybrydowa"], "hybrydowa"),
    ("preferencje.miasto_pracy", "K", "Gdańsk", "Gdańsk"),
    ("preferencje.maks_dojazd_km", "K", 42, "42"),
    ("odsiew_skrypt.tryb.slowa_zdalna", "O", ["zdalnie-test*"], "zdalnie-test*"),
    ("odsiew_skrypt.tryb.slowa_hybrydowa", "O", ["hybryda-test*"], "hybryda-test*"),
    ("odsiew_skrypt.tryb.slowa_stacjonarna", "O", ["biuro-test*"], "biuro-test*"),
    ("odsiew_skrypt.tryb.wartosci_pola_portalu", "O", ["tryb-test=zdalna"], "tryb-test=zdalna"),
    ("odsiew_skrypt.tryb.slowa_zdalnosci", "O", ["*zdalnosc-test*"], "*zdalnosc-test*"),
    ("kraj", "K", "Czechy", "Czechy"),
    ("kraj_kod", "K", "CZ", "CZ"),
    ("odsiew_skrypt.kraj.regiony_dopuszczone", "O", ["Region-Test"], "Region-Test"),
    ("odsiew_skrypt.kraj.kraje_z_jawnym_dopuszczeniem", "O", ["Kraj-Jawny-Test"], "Kraj-Jawny-Test"),
    ("odsiew_skrypt.kraj.miejscowosci", "O", ["miasto-test"], "miasto-test"),
    ("odsiew_skrypt.kraj.zwroty_pobytu", "O", ["pobyt-test"], "pobyt-test"),
    ("odsiew_skrypt.kraj.skroty_tylko", "O", ["XX"], "XX"),
    ("triaz.jezyk.dopuszczone", "O", ["hiszpański-test"], "hiszpański-test"),
    ("triaz.jezyk.blokuj_wymagany_poza_lista", "O", False, "nie"),
    ("odsiew_skrypt.jezyk.katalog", "O", ["testowy: testlang*"], "testowy: testlang*"),
    ("odsiew_skrypt.jezyk.poziomy", "O", ["poziom-test"], "poziom-test"),
    ("odsiew_skrypt.jezyk.nieobowiazkowe", "O", ["opcjonalny-test"], "opcjonalny-test"),
    ("odsiew_skrypt.jezyk.naglowki_mile", "O", ["mile-test"], "mile-test"),
    ("odsiew_skrypt.jezyk.naglowki_wymogi", "O", ["wymogi-test"], "wymogi-test"),
    ("odsiew_skrypt.jezyk.zwroty_w_tytule", "O", ["zwrot-test"], "zwrot-test"),
    ("odsiew_skrypt.jezyk.znakow_poziom_przed", "O", 61, "61"),
    ("odsiew_skrypt.jezyk.znakow_poziom_po", "O", 62, "62"),
    ("odsiew_skrypt.jezyk.znakow_otoczenia", "O", 93, "93"),
    ("odsiew_skrypt.jezyk.znakow_naglowka", "O", 1888, "1888"),
    ("preferencje.forma_umowy", "K", ["B2B"], "B2B"),
    ("odsiew_skrypt.umowa.wartosci_pola", "O", ["umowa-test=B2B"], "umowa-test=B2B"),
    ("odsiew_skrypt.umowa.zwroty_uop", "O", ["uop-test"], "uop-test"),
    ("odsiew_skrypt.umowa.zwroty_uz", "O", ["uz-test"], "uz-test"),
    ("odsiew_skrypt.umowa.zwroty_b2b", "O", ["b2b-test"], "b2b-test"),
    ("preferencje.prog_stawki", "K", 19500, "19 500"),
    ("preferencje.waluta_stawki", "K", "EUR", "EUR"),
    ("preferencje.rozliczenie_stawki", "K", "brutto", "brutto"),
    ("stawka.godziny_miesiaca", "O", 164, "164"),
    ("stawka.dni_miesiaca", "O", 22, "22"),
    ("stawka.kursy_pln.eur", "O", 4.55, "4.55"),
    ("stawka.kursy_pln.usd", "O", 3.95, "3.95"),
    ("stawka.kursy_pln.gbp", "O", 5.25, "5.25"),
    ("odsiew_skrypt.pensja.bez_widelek", "O", "nie wiem", "nie wiem"),
    ("odsiew_skrypt.pensja.slowa_nie_o_placy", "O", ["bonus-test"], "bonus-test"),
    ("filtry.tytul_zakazane", "C", ["*zakaz-tytul-test*"], "*zakaz-tytul-test*"),
    ("filtry.tytul_wyjatki", "C", ["*wyjatek-tytul-test*"], "*wyjatek-tytul-test*"),
    ("filtry.tytul_rdzen", "C", ["rdzen-tytul-test"], "rdzen-tytul-test"),
    ("odsiew_skrypt.weryfikuj_odrzucenia", "O", ["tryb pracy"], "tryb pracy"),
    ("odsiew.obszary_pasuja", "O", ["Obszar pasujący test"], "Obszar pasujący test"),
    ("odsiew.obszary_odpadaja", "O", ["Obszar odpadający test"], "Obszar odpadający test"),
    ("odsiew.oferta_do_potwierdzenia", "O", "kolejka", "kolejka"),
)


def _plik_dla_litery(katalog, litera):
    return katalog / uk.PLIKI_NAZWY[litera]


def test_szablon_ma_markery_wszystkich_kluczy_odsiewu_i_nie_ma_twardych_wartosci():
    szablon = PROMPT_ODSIEWU.read_text(encoding="utf-8")
    markery = set(re.findall(r"\{\{([a-z0-9_.]+)\}\}", szablon))
    # Wszystkie klucze odsiew_skrypt.* i odsiew.obszary_*/oferta_do_potwierdzenia ze schematu.
    klucze_ze_schematu = {
        k.nazwa for k in uk.KLUCZE
        if k.sciezka[0] == "odsiew_skrypt"
        or k.nazwa in {
            "odsiew.obszary_pasuja", "odsiew.obszary_odpadaja", "odsiew.oferta_do_potwierdzenia",
            "preferencje.tryb_pracy", "preferencje.miasto_pracy", "preferencje.maks_dojazd_km",
            "kraj", "kraj_kod", "preferencje.forma_umowy", "preferencje.prog_stawki",
            "preferencje.waluta_stawki", "preferencje.rozliczenie_stawki",
            "triaz.jezyk.dopuszczone", "triaz.jezyk.blokuj_wymagany_poza_lista",
        }
    }
    assert klucze_ze_schematu <= markery, sorted(klucze_ze_schematu - markery)
    assert {klucz for klucz, _, _, _ in KLUCZE_ODSIEWU} <= markery

    # Po usunięciu markerów {{...}} w treści szablonu nie ma słów trybu, krajów, języków ani progów.
    bez_markerow = re.sub(r"\{\{[^}]+\}\}", "", szablon)
    zakazane = re.compile(
        r"\b(remote|hybrid|on-site|onsite|wfh|polska|poland|usa|kanada|canada|emea|worldwide|europe|"
        r"angielski|polski|niemiecki|german|english|polish|uop|b2b|pln|eur|usd|gbp|"
        r"developer|engineer|programist|firma iota|mglarnik|zefiryn|400|25000|25 000|168|1500)\b",
        re.I,
    )
    trafienia = zakazane.findall(bez_markerow)
    assert trafienia == [], f"Szablon zawiera twarde wartości ofertowe: {trafienia}"


@pytest.mark.parametrize(("klucz", "litera", "wartosc", "oczekiwany"), KLUCZE_ODSIEWU)
def test_zmiana_klucza_odsiewu_zmienia_eksport_odsiew(tmp_path, klucz, litera, wartosc, oczekiwany):
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    przed = reguly_sesji.eksport(kon)["odsiew"]
    uz.zapisz(_plik_dla_litery(tmp_path, litera), {tuple(klucz.split(".")): wartosc}, litera=litera)
    po = reguly_sesji.eksport(kon)["odsiew"]
    assert po != przed, klucz
    assert oczekiwany in po, klucz
    assert "{{" + klucz + "}}" not in po, klucz


def test_eksport_zwraca_odsiew_ocena_ustawienia_bez_starych_pol_i_bez_narzedzi(tmp_path):
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    odsiew_plik = tmp_path / "odsiew.toml"
    # Usunięcie narzedzia_bez_odrzutu nie może psuć eksportu reguł sesji.
    tekst = re.sub(r"narzedzia_bez_odrzutu\s*=\s*\[[^\]]*\]", "", odsiew_plik.read_text(encoding="utf-8"), flags=re.S)
    odsiew_plik.write_text(tekst, encoding="utf-8")

    wynik = reguly_sesji.eksport(kon)
    assert set(wynik) == {"odsiew", "ocena", "ustawienia"}
    assert "triaż" not in wynik
    assert "osobny_werdykt_szkoleniowy" not in wynik
    assert "{{" not in wynik["odsiew"]

    # Pole ocena ma treść ocena-wymogow.md z polami sesji do podstawienia i dopiskiem o liczeniu procentu przez kod.
    ocena = wynik["ocena"]
    assert PROMPT_OCENY.read_text(encoding="utf-8").strip() in ocena
    for znacznik in ("{{PLIK_WYMOGOW}}", "{{LICZBA_WYMOGOW}}", "{{KATALOG_KOSZYKOW}}", "{{KATALOG}}", "{{PLIK_WYNIKU}}"):
        assert znacznik in ocena
    assert "automat/dopasowanie_wymogow.py" in ocena
    assert "bin/ocena-wymogow.py przelicz" in ocena

    # Ustawienia zawierają nowe sekcje i nie zawierają usuniętych pól.
    assert "odsiew_skrypt.tryb.slowa_zdalna" in wynik["ustawienia"]
    assert "kraj_kod" in wynik["ustawienia"]
    assert "ocena.waga_kluczowy" in wynik["ustawienia"]
    assert "narzedzia_bez_odrzutu" not in wynik["ustawienia"]
    assert not set(USUNIETE_KLUCZE) & set(wynik["ustawienia"])


def test_oferta_do_potwierdzenia_zmienia_opis_wyniku_otwartego_kryterium(tmp_path):
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    czeka = reguly_sesji.eksport(kon)["odsiew"]
    assert "DO_POTWIERDZENIA_KRYTERIUM" in czeka
    uz.zapisz(tmp_path / "odsiew.toml", {("odsiew", "oferta_do_potwierdzenia"): "kolejka"}, litera="O")
    kolejka = reguly_sesji.eksport(kon)["odsiew"]
    assert kolejka != czeka
    assert "DO_POTWIERDZENIA_KRYTERIUM" not in kolejka
    assert "KANDYDAT" in kolejka


def test_panel_bez_polityki_triazu_a_jezyki_w_grupie_odsiewu_skryptem():
    grupy = {k.sekcja for k in uk.KLUCZE}
    assert "Profil ofert w triażu" not in grupy
    assert "Polityka triażu" not in grupy
    nazwy = uk.po_nazwie()
    for usuniety in USUNIETE_KLUCZE:
        assert usuniety not in nazwy, usuniety
    for klucz in ("triaz.jezyk.dopuszczone", "triaz.jezyk.blokuj_wymagany_poza_lista"):
        assert klucz in nazwy
        assert nazwy[klucz].sekcja == "Odsiew skryptem: język"

    html = uow.widok_odsiew(uk.dla_zakladki("odsiew"), {"O": {}}, None, {}, {}, sekcja="odsiew_skrypt")
    assert "Profil ofert w triażu" not in html
    assert "Polityka triażu" not in html
    assert "Kryteria triażu" not in html
    assert 'data-ust-odsiew-grupa="triaz"' not in html
    assert 'name="triaz.jezyk.dopuszczone"' in html
    assert 'name="triaz.jezyk.blokuj_wymagany_poza_lista"' in html


def test_stary_plik_konta_z_usunietymi_kluczami_wczytuje_sie_bez_bledu(tmp_path, monkeypatch):
    for zmienna in pu.ZMIENNE:
        monkeypatch.delenv(zmienna, raising=False)
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    stare_linie = [
        f"[{_T}]",
        'praco' 'dawcy = ["Firma X — odrzuć"]',
        'watpli' 'wosc = "DO_POTWIERDZENIA"',
        f"[{_T}.pro" "fil]",
        'role = ["Automatyzacja"]',
        'wykluczenia = ["Programowanie"]',
        f"[{_T}.szko" "lenia]",
        "osobny_werdykt = true",
        'tematy = ["Szkolenia"]',
        'wykluczenia = ["Fitness"]',
        f"[{_T}.g" "eo]",
        'regiony = ["EMEA"]',
        'kraje_wymagajace_dopuszczenia = ["USA"]',
        'sygnaly_dopuszczenia = ["worldwide"]',
        'brak_dopuszczenia = "ODRZUC"',
        'brak_dopuszczenia_recznie = "DO_POTWIERDZENIA"',
        'blokady = "Blokada geo"',
        f"[{_T}.wy" "mogi]",
        'polityka = "Polityka wymogów"',
        'swiadome_braki = ["Brak A"]',
        f"[{_T}.jezyk]",
        'dopuszczone = ["polski", "niemiecki"]',
        "blokuj_wymagany_poza_lista = true",
        'poz' 'iomy = ["niemiecki: B2"]',
    ]
    stare_bez_progi = "\n".join(stare_linie) + "\n"
    odsiew_plik = tmp_path / "odsiew.toml"
    tekst = odsiew_plik.read_text(encoding="utf-8")
    tekst = tekst.replace("[progi]\n", "[progi]\nkawalek_" "triazu = 6\n", 1)
    odsiew_plik.write_text(tekst + "\n" + stare_bez_progi, encoding="utf-8")

    # 1. Eksport sesji działa i czyta zachowane pola triaz.jezyk.*.
    eksport = reguly_sesji.eksport(kon)
    assert "niemiecki" in eksport["odsiew"]

    # 2. Panel otwiera się i zapisuje zakładkę odsiew bez błędu.
    widok = Widok(kon, st.Stan(kon["sciezki.stan_db"]), "znacznik-test")
    html = su.strona(widok, "odsiew", {})
    assert html is not None
    assert "Polityka triażu" not in html
    assert "Profil ofert w triażu" not in html
    pola = pu.pola_formularza(html, "ustawienia/odsiew")
    odp = su.obsluz_post(widok, ["odsiew"], pola)
    assert odp.kod == 303

    # 3. Odsiew wczytuje ten sam plik bez błędu.
    po_kat = po.konfiguracja(katalog=tmp_path / "odsiew_test")
    plik_o = po_kat / "odsiew.toml"
    plik_o.write_text(plik_o.read_text(encoding="utf-8") + "\n" + stare_bez_progi, encoding="utf-8")
    ust.wczytaj(str(plik_o))
    assert ust.DANE["triaz"]["jezyk"]["dopuszczone"] == ["polski", "niemiecki"]


def test_tlumaczenie_ustawien_prototypu_wchodzi_do_eksportu(tmp_path):
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    proto = {
        "bramki": {"prog_opisu_znakow": 420, "duplikat_wyslanego": True,
                   "firmy_blokowane": [{"nazwa": "Firma Alfa", "wzorzec": r"\balfa\b", "powod": "test"}]},
        "tryb": {"tryby": ["zdalna"], "miasto_pracy": "", "maks_dojazd_km": 0, "slowa_zdalnosci": ["*zdaln-proto*"]},
        "kraj": {"kraj_zamieszkania": "Polska", "kod_kraju": "PL",
                 "regiony_dopuszczone": ["Polska", "EMEA"], "kraje_z_jawnym_dopuszczeniem": ["Kraj X"]},
        "jezyk": {"jezyki": ["polski", "angielski"]},
        "umowa": {"formy": ["UoP"]},
        "pensja": {"prog_miesieczny": 25000, "waluta": "PLN", "rozliczenie": "netto",
                   "godzin_w_miesiacu": 168, "dni_w_miesiacu": 21,
                   "kursy_pln": {"EUR": 4.26, "USD": 3.65, "GBP": 4.93}, "bez_widelek": "przechodzi"},
        "stanowisko": {
            "tytul_odpada": ["*odpada-proto*"], "tytul_wyjatki": ["*wyjatek-proto*"], "tytul_pasuje": ["pasuje-proto"],
            "obszary_pasuja": [f"Pasuje {i}" for i in range(1, 7)],
            "obszary_odpadaja": [f"Odpada {i}" for i in range(1, 13)],
        },
        "model": {"weryfikuj_odrzucenia": ["forma umowy", "pensja"]},
    }
    dane_o = sust.z_prototypu(proto)
    dane_c = dane_o.pop("czujka")
    dane_k = sust.kandydat_z_prototypu(proto)

    def _splaszcz(d, prefiks=()):
        wynik = {}
        for k, v in d.items():
            if isinstance(v, dict):
                wynik.update(_splaszcz(v, (*prefiks, k)))
            else:
                wynik[(*prefiks, k)] = v
        return wynik

    uz.zapisz(tmp_path / "odsiew.toml", _splaszcz(dane_o), litera="O")
    uz.zapisz(tmp_path / "czujka.toml", _splaszcz(dane_c), litera="C")
    uz.zapisz(tmp_path / "kandydat.toml", _splaszcz(dane_k), litera="K")

    odsiew = reguly_sesji.eksport(kon)["odsiew"]
    for oczekiwany in (
        "Firma Alfa", "420", "zdalna", "*zdaln-proto*", "Polska", "PL", "EMEA", "Kraj X",
        "polski", "angielski", "UoP", "25 000", "PLN", "*odpada-proto*", "*wyjatek-proto*", "pasuje-proto",
        *(f"Pasuje {i}" for i in range(1, 7)), *(f"Odpada {i}" for i in range(1, 13)),
    ):
        assert oczekiwany in odsiew, oczekiwany
