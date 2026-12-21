"""Przebieg odsiewu skryptem (kroki 1-7) na krótkich, zmyślonych ofertach: kolejność kroków, stany i „do weryfikacji”."""

import json

import pytest

from automat import ustawienia_klucze, ustawienia_schemat, ustawienia_zapis
from odsiew import skrypt_porownanie as porownanie
from odsiew import skrypt_porownanie_calosc as calosc
from odsiew import skrypt_przebieg as sp
from odsiew import skrypt_ustawienia as su
from odsiew import ustawienia

WYPELNIACZ = "Zadania: przygotowanie kampanii, raportów i materiałów dla zespołu marketingu. " * 8


@pytest.fixture(autouse=True)
def konto(monkeypatch):
    for nazwa in su.POLA:
        monkeypatch.setattr(ustawienia, nazwa, getattr(ustawienia, nazwa))
    su.zastosuj({}, {"kraj": "Polska", "preferencje": {"tryb_pracy": ["zdalna"], "forma_umowy": ["UoP"]}})


def _oferta(oferta, tytul="Marketing Automation Specialist", opis="Praca zdalna. " + WYPELNIACZ, **pola):
    return {"oferta": oferta, "tytul": tytul, "firma": "Przykład", "opis": opis, "lokalizacja": "Polska",
            "rodzaj_umowy": "Umowa o pracę", **pola}


def _pozycja(wynik, oferta):
    return next(p for p in wynik["oferty"] if p["oferta"] == oferta)


def _kroki(pozycja):
    return sorted({o["krok"] for o in pozycja["odsiew"]})


def test_odrzucona_w_kroku_5_nie_trafia_do_kroku_6():
    wynik = sp.przebieg_skryptu([_oferta("1", tytul="German-Speaking Marketing Specialist")])
    p = _pozycja(wynik, "1")
    assert p["status"] == "odpadła w kroku 5"
    assert _kroki(p) == [1, 2, 3, 4, 5]
    z = {z["krok"]: z for z in wynik["zestawienie"]}
    assert (z[5]["weszlo"], z[5]["odpada"], z[6]["weszlo"], z[7]["weszlo"]) == (1, 1, 0, 0)


def test_nie_wiem_w_kroku_4_idzie_do_kroku_5():
    p = _pozycja(sp.przebieg_skryptu([_oferta("1", lokalizacja="France")]), "1")
    kraj = next(o for o in p["odsiew"] if o["kryterium"] == "kraj zamieszkania")
    assert kraj["decyzja"] == "nie wiem"
    assert _kroki(p) == [1, 2, 3, 4, 5, 6, 7]
    assert p["status"] == "w grze"
    assert "kraj zamieszkania" in p["do_modelu"]
    assert sp.klasa_oferty(p) == "nie wiem"


def test_tryb_oferty_z_kroku_2_trafia_do_kroku_3():
    p = _pozycja(sp.przebieg_skryptu([_oferta("1")]), "1")
    assert p["tryb_oferty"] == "zdalna"
    miasto = next(o for o in p["odsiew"] if o["kryterium"] == "miasto")
    assert miasto["decyzja"] == "przechodzi"
    assert sp.klasa_oferty(p) == "pewna"


def test_odrzucenie_umowy_przy_domyslnej_liscie_idzie_do_weryfikacji():
    p = _pozycja(sp.przebieg_skryptu([_oferta("1", rodzaj_umowy="Kontrakt B2B")]), "1")
    umowa = next(o for o in p["odsiew"] if o["kryterium"] == "forma umowy")
    assert (umowa["decyzja"], umowa["decyzja_skryptu"]) == ("do weryfikacji", "odpada")
    assert umowa["powod"].startswith("skrypt odrzuca: ")
    assert p["status"] == "w grze"
    assert _kroki(p) == [1, 2, 3, 4, 5, 6, 7]
    assert sp.klasa_oferty(p) == "do weryfikacji"
    assert p["do_modelu"] == ["forma umowy"]


@pytest.mark.parametrize(("lista", "stan"), [
    (["forma umowy", "pensja"], "w grze"),
    (["pensja"], "odpadła w kroku 6"),
    ([], "odpadła w kroku 6"),
])
def test_lista_weryfikacji_z_ustawien_zmienia_stan(lista, stan):
    wynik = sp.przebieg_skryptu([_oferta("1", rodzaj_umowy="Kontrakt B2B")], {"odsiew_skrypt": {"weryfikuj_odrzucenia": lista}})
    p = _pozycja(wynik, "1")
    assert p["status"] == stan
    umowa = next(o for o in p["odsiew"] if o["kryterium"] == "forma umowy")
    assert umowa["decyzja"] == ("do weryfikacji" if "forma umowy" in lista else "odpada")
    assert "decyzja_skryptu" in umowa if "forma umowy" in lista else "decyzja_skryptu" not in umowa
    assert _kroki(p) == ([1, 2, 3, 4, 5, 6, 7] if stan == "w grze" else [1, 2, 3, 4, 5, 6])


def test_pole_panelu_zmienia_stan_oferty(monkeypatch, tmp_path):
    """Zapis pola przez panel do odsiew.toml i odczyt jak przy starcie biegu: oferta B2B odpada zamiast iść do modelu."""
    nazwa = "odsiew_skrypt.weryfikuj_odrzucenia"
    klucz = next(k for k in ustawienia_klucze.KLUCZE if k.nazwa == nazwa)
    assert (klucz.typ, klucz.plik, klucz.domyslna) == ("podzbior", "O", ["forma umowy", "pensja"])
    assert {w for w, _ in klucz.opcje} == {"tryb pracy", "kraj zamieszkania", "język", "forma umowy", "pensja", "stanowisko"}
    oferty = [_oferta("1", rodzaj_umowy="Kontrakt B2B")]
    assert _pozycja(sp.przebieg_skryptu(oferty), "1")["status"] == "w grze"
    zmiany, bledy = ustawienia_schemat.zbierz_zmiany([klucz], {nazwa: ["pensja"]}, {"O": {}})
    assert not bledy
    plik = tmp_path / "odsiew.toml"
    plik.write_text("", encoding="utf-8")
    ustawienia_zapis.zapisz(plik, zmiany["O"], litera="O")
    dane, _ = ustawienia_schemat.wczytaj(plik)
    monkeypatch.setattr(ustawienia, "DANE", dane)
    assert sp.lista_weryfikacji() == ["pensja"]
    assert _pozycja(sp.przebieg_skryptu(oferty), "1")["status"] == "odpadła w kroku 6"


def test_odrzucenie_trybu_do_weryfikacji_gdy_zaznaczone():
    oferta = _oferta("1", opis="Praca stacjonarna w biurze. " + WYPELNIACZ)
    assert _pozycja(sp.przebieg_skryptu([oferta]), "1")["status"] == "odpadła w kroku 2"
    wynik = sp.przebieg_skryptu([oferta], {"odsiew_skrypt": {"weryfikuj_odrzucenia": ["tryb pracy"]}})
    assert _pozycja(wynik, "1")["status"] == "w grze"


def test_krotki_opis_konczy_przebieg_do_sprawdzenia():
    wynik = sp.przebieg_skryptu([{"rekord": _oferta("1", opis="Praca zdalna.")}])
    p = _pozycja(wynik, "1")
    assert p["status"] == "do sprawdzenia"
    assert _kroki(p) == [1]
    assert [z["weszlo"] for z in wynik["zestawienie"]] == [1, 0, 0, 0, 0, 0, 0]
    assert wynik["zestawienie"][0]["do sprawdzenia"] == 1
    assert sp.klasa_oferty(p) == "do sprawdzenia"


def test_pusta_pula():
    wynik = sp.przebieg_skryptu([])
    assert wynik["oferty"] == []
    assert [z["krok"] for z in wynik["zestawienie"]] == list(range(1, 8))
    assert all(z["weszlo"] == 0 for z in wynik["zestawienie"])


def test_porownanie_calosci_wykrywa_roznice():
    oferty = [_oferta("1", rodzaj_umowy="Kontrakt B2B"), _oferta("2", tytul="German-Speaking Marketing Specialist")]
    wzorzec = sp.przebieg_skryptu(oferty)
    linie, roznic = calosc.porownaj_calosc(oferty, wzorzec)
    assert roznic == 0
    assert any(linia.startswith("ocen: ") and "skrót całości" in linia for linia in linie)
    _pozycja(wzorzec, "2")["status"] = "w grze"
    wzorzec["oferty"][0]["odsiew"][-1] = {**wzorzec["oferty"][0]["odsiew"][-1], "decyzja": "nie wiem"}
    wzorzec["zestawienie"][4]["odpada"] = 0
    linie, roznic = calosc.porownaj_calosc(oferty, wzorzec)
    assert roznic == 4  # wiersz tylko w skrypcie, wiersz tylko we wzorcu, stan oferty 2, zestawienie kroku 5
    assert any("stan 2" in linia for linia in linie)


WYSLANA = {
    "id": 41,
    "Status aplikacji": "WYSŁANE 2026-12-01",
    "Job Title": "Marketing Automation Specialist",
    "Company": "Studio Alfa",
    "Job ID": "",
    "Job URL": "https://example.test/oferta/41",
}


def _ocena(pozycja, kryterium):
    return next(o for o in pozycja["odsiew"] if o["kryterium"] == kryterium)


@pytest.mark.parametrize(("przypadek", "oferta_pola", "wyslane_lista", "ustawienia_a", "ustawienia_b",
                          "kryterium", "decyzja_a", "decyzja_b", "kandydat_extra"), [
    ("duplikat_klucze",
     {"firma": "Studio Alfa"}, [WYSLANA],
     {"wzorce": {"klucze_duplikatu": {"odsiew_wyslane": []}}},
     {"wzorce": {"klucze_duplikatu": {"odsiew_wyslane": ["ft"]}}},
     "duplikat wysłanej", "przechodzi", "odpada", {}),
    ("duplikat_koncowki_zrodla",
     {"firma": "Studio Alfa OddzialX", "zrodlo": "justjoin"}, [WYSLANA],
     {"wzorce_portali": {"justjoin": {"koncowki_firm": ["OddzialX"]}}},
     {"wzorce_portali": {"justjoin": {"koncowki_firm": []}}},
     "duplikat wysłanej", "odpada", "przechodzi", {}),
    ("czarna_lista",
     {"firma": "Studio Beta"}, [],
     {"wzorce": {"firmy_blokowane": ["Studio Beta"]}},
     {"wzorce": {"firmy_blokowane": []}},
     "czarna lista firm", "odpada", "przechodzi", {}),
    ("czarna_lista_zrodla",
     {"firma": "Studio Beta", "zrodlo": "justjoin"}, [],
     {"wzorce_portali": {"justjoin": {"firmy_blokowane": ["Studio Beta"]}}},
     {"wzorce_portali": {"linkedin": {"firmy_blokowane": ["Studio Beta"]}}},
     "czarna lista firm", "odpada", "przechodzi", {}),
    ("dlugosc_opisu",
     {"opis": "Praca zdalna. " + "a" * 615}, [],
     {"progi": {"prog_opisu_znakow": 999}},
     {"progi": {"prog_opisu_znakow": 400}},
     "długość opisu", "do sprawdzenia", "przechodzi", {}),
    ("dlugosc_opisu_zrodla",
     {"opis": "Praca zdalna. " + "a" * 615, "zrodlo": "justjoin"}, [],
     {"progi": {"prog_opisu_znakow": 100}, "progi_portali": {"justjoin": {"prog_opisu_znakow": 999}}},
     {"progi": {"prog_opisu_znakow": 100}, "progi_portali": {"linkedin": {"prog_opisu_znakow": 999}}},
     "długość opisu", "do sprawdzenia", "przechodzi", {}),
    ("tryb_sito",
     {"opis": "Tylko z siedziby biura. " + WYPELNIACZ}, [],
     {"odsiew_skrypt": {"tryb": {"slowa_stacjonarna": ["siedziby biura"]}}},
     {"odsiew_skrypt": {"tryb": {"slowa_stacjonarna": ["biuro stacjonarne"]}}},
     "tryb pracy", "odpada", "nie wiem", {}),
    ("tryb_sito_zrodla",
     {"opis": "Tylko z siedziby biura. " + WYPELNIACZ, "zrodlo": "justjoin"}, [],
     {"odsiew_skrypt_portali": {"justjoin": {"tryb": {"slowa_stacjonarna": ["siedziby biura"]}}}},
     {"odsiew_skrypt_portali": {"linkedin": {"tryb": {"slowa_stacjonarna": ["siedziby biura"]}}}},
     "tryb pracy", "odpada", "nie wiem", {}),
    ("kraj",
     {"lokalizacja": "KrainaX"}, [],
     {"odsiew_skrypt": {"kraj": {"regiony_dopuszczone": ["Polska", "KrainaX"]}}},
     {"odsiew_skrypt": {"kraj": {"regiony_dopuszczone": ["Polska"]}}},
     "kraj zamieszkania", "przechodzi", "nie wiem", {}),
    ("kraj_zrodla",
     {"lokalizacja": "KrainaX", "zrodlo": "justjoin"}, [],
     {"odsiew_skrypt_portali": {"justjoin": {"kraj": {"regiony_dopuszczone": ["Polska", "KrainaX"]}}}},
     {"odsiew_skrypt_portali": {"linkedin": {"kraj": {"regiony_dopuszczone": ["Polska", "KrainaX"]}}}},
     "kraj zamieszkania", "przechodzi", "nie wiem", {}),
    ("jezyk_dopuszczone",
     {"tytul": "German-Speaking Marketing Specialist"}, [],
     {"triaz": {"jezyk": {"dopuszczone": ["polski", "angielski", "niemiecki"]}}},
     {"triaz": {"jezyk": {"dopuszczone": ["polski", "angielski"]}}},
     "język", "przechodzi", "odpada", {}),
    ("jezyk_katalog_zrodla",
     {"tytul": "Elvish-Speaking Marketing Specialist", "zrodlo": "justjoin"}, [],
     {"odsiew_skrypt_portali": {"justjoin": {"jezyk": {"katalog": ["elficki: elvish"]}}}},
     {"odsiew_skrypt_portali": {"linkedin": {"jezyk": {"katalog": ["elficki: elvish"]}}}},
     "język", "odpada", "przechodzi", {}),
    ("umowa",
     {"rodzaj_umowy": "kontrakt specjalny"}, [],
     {"odsiew_skrypt": {"umowa": {"wartosci_pola": ["kontrakt specjalny=UoP"]}}},
     {"odsiew_skrypt": {"umowa": {"wartosci_pola": ["Umowa o pracę=UoP"]}}},
     "forma umowy", "przechodzi", "nie wiem", {}),
    ("umowa_zrodla",
     {"rodzaj_umowy": "kontrakt specjalny", "zrodlo": "justjoin"}, [],
     {"odsiew_skrypt_portali": {"justjoin": {"umowa": {"wartosci_pola": ["kontrakt specjalny=UoP"]}}}},
     {"odsiew_skrypt_portali": {"linkedin": {"umowa": {"wartosci_pola": ["kontrakt specjalny=UoP"]}}}},
     "forma umowy", "przechodzi", "nie wiem", {}),
    ("pensja_bez_widelek",
     {}, [],
     {"odsiew_skrypt": {"pensja": {"bez_widelek": "nie wiem"}}},
     {"odsiew_skrypt": {"pensja": {"bez_widelek": "przechodzi"}}},
     "pensja", "nie wiem", "przechodzi", {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"}),
    ("pensja_bez_widelek_zrodla",
     {"zrodlo": "justjoin"}, [],
     {"odsiew_skrypt_portali": {"justjoin": {"pensja": {"bez_widelek": "nie wiem"}}}},
     {"odsiew_skrypt_portali": {"linkedin": {"pensja": {"bez_widelek": "nie wiem"}}}},
     "pensja", "nie wiem", "przechodzi", {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"}),
    ("pensja_przeliczenie",
     {"widelki_od": 25, "widelki_do": 30, "waluta": "EUR", "okres_stawki": "HOUR"}, [],
     {"stawka": {"godziny_miesiaca": 200, "kursy_pln": {"eur": 5.0}}},
     {"stawka": {"godziny_miesiaca": 168, "kursy_pln": {"eur": 4.26}}},
     "pensja", "przechodzi", "do weryfikacji",
     {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"}),
    ("weryfikuj_odrzucenia",
     {"rodzaj_umowy": "Kontrakt B2B"}, [],
     {"odsiew_skrypt": {"weryfikuj_odrzucenia": []}},
     {"odsiew_skrypt": {"weryfikuj_odrzucenia": ["forma umowy"]}},
     "forma umowy", "odpada", "do weryfikacji", {}),
])
def test_przebieg_stosuje_przekazane_ustawienia_bez_wycieku(
    monkeypatch, przypadek, oferta_pola, wyslane_lista, ustawienia_a, ustawienia_b,
    kryterium, decyzja_a, decyzja_b, kandydat_extra,
):
    if kandydat_extra:
        pref = {**ustawienia.KANDYDAT["preferencje"], **kandydat_extra}
        monkeypatch.setattr(ustawienia, "KANDYDAT", {**ustawienia.KANDYDAT, "preferencje": pref})
    monkeypatch.setattr(ustawienia, "DANE_CZUJKI", {"filtry": {"tytul_rdzen": ["marketing"]}})
    przed = {pole: getattr(ustawienia, pole) for pole in su.POLA}

    oferty = [_oferta("1", **oferta_pola)]
    wynik_a = sp.przebieg_skryptu(oferty, ustawienia_a, wyslane=wyslane_lista)
    assert _ocena(_pozycja(wynik_a, "1"), kryterium)["decyzja"] == decyzja_a
    # Brak wycieku do ustawień globalnych po pierwszym biegu.
    assert {pole: getattr(ustawienia, pole) for pole in su.POLA} == przed

    wynik_b = sp.przebieg_skryptu(oferty, ustawienia_b, wyslane=wyslane_lista)
    assert _ocena(_pozycja(wynik_b, "1"), kryterium)["decyzja"] == decyzja_b
    assert {pole: getattr(ustawienia, pole) for pole in su.POLA} == przed


@pytest.mark.parametrize("podzbior", [
    [],
    ["tryb pracy"],
    ["kraj zamieszkania"],
    ["język"],
    ["forma umowy"],
    ["pensja"],
    ["stanowisko"],
    ["forma umowy", "pensja"],
    list(sp.KRYTERIA_WERYFIKACJI),
])
def test_z_prototypu_i_porownywarka_zachowuja_weryfikuj_odrzucenia(tmp_path, capsys, podzbior):
    proto = {
        "tryb": {"tryby": ["zdalna"]},
        "kraj": {"kraj_zamieszkania": "Polska"},
        "jezyk": {"jezyki": ["polski", "angielski"]},
        "umowa": {"formy": ["UoP"]},
        "pensja": {"prog_miesieczny": 25000, "waluta": "PLN", "rozliczenie": "netto"},
        "stanowisko": {"tytul_odpada": ["*developer*"], "tytul_wyjatki": [], "tytul_pasuje": ["marketing"]},
        "model": {"weryfikuj_odrzucenia": podzbior},
    }
    dane = su.z_prototypu(proto)
    assert dane["odsiew_skrypt"]["weryfikuj_odrzucenia"] == podzbior

    oferty = [
        _oferta("1", opis="Praca stacjonarna w biurze. " + WYPELNIACZ),
        _oferta("2", lokalizacja="United States"),
        _oferta("3", tytul="German-Speaking Marketing Specialist"),
        _oferta("4", rodzaj_umowy="Kontrakt B2B"),
        _oferta("5", widelki_od=10000, widelki_do=15000, waluta="PLN", okres_stawki="MONTH"),
        _oferta("6", tytul="Backend Developer"),
    ]
    with su.z_ustawieniami(dane, su.kandydat_z_prototypu(proto)):
        wzorzec = sp.przebieg_skryptu(oferty)
    assert sum(1 for p in wzorzec["oferty"] if p["status"] == sp.W_GRZE) == len(podzbior)

    plik_ofert = tmp_path / "oferty.json"
    plik_wzorca = tmp_path / "wzorzec.json"
    plik_proto = tmp_path / "proto.toml"
    plik_ofert.write_text(json.dumps([{"rekord": o} for o in oferty]), encoding="utf-8")
    plik_wzorca.write_text(json.dumps(wzorzec), encoding="utf-8")
    lista_toml = json.dumps(podzbior, ensure_ascii=False)
    plik_proto.write_text(
        '[tryb]\ntryby = ["zdalna"]\n'
        '[kraj]\nkraj_zamieszkania = "Polska"\n'
        '[jezyk]\njezyki = ["polski", "angielski"]\n'
        '[umowa]\nformy = ["UoP"]\n'
        '[pensja]\nprog_miesieczny = 25000\nwaluta = "PLN"\nrozliczenie = "netto"\n'
        '[stanowisko]\ntytul_odpada = ["*developer*"]\ntytul_wyjatki = []\ntytul_pasuje = ["marketing"]\n'
        f"[model]\nweryfikuj_odrzucenia = {lista_toml}\n",
        encoding="utf-8",
    )
    baza_argv = ["--oferty", str(plik_ofert), "--wzorzec", str(plik_wzorca), "--ustawienia-prototypu", str(plik_proto)]
    assert porownanie.main(baza_argv + ["--caly-przebieg"]) == 0
    assert porownanie.main(baza_argv) == 0

    # Zmiana [model].weryfikuj_odrzucenia na [] wobec wzorca z ["forma umowy", "pensja"] daje kod 1 w obu trybach.
    if podzbior == ["forma umowy", "pensja"]:
        plik_puste = tmp_path / "proto-puste.toml"
        plik_puste.write_text(
            plik_proto.read_text(encoding="utf-8").replace(lista_toml, "[]"),
            encoding="utf-8",
        )
        argv_puste = ["--oferty", str(plik_ofert), "--wzorzec", str(plik_wzorca),
                      "--ustawienia-prototypu", str(plik_puste)]
        assert porownanie.main(argv_puste + ["--caly-przebieg"]) == 1
        wydruk = capsys.readouterr().out
        assert "w grze 0" in wydruk
        assert porownanie.main(argv_puste) == 1


@pytest.mark.parametrize("zrodlo_wyslanych", [
    lambda lista: lista,
    lambda lista: iter(lista),
    lambda lista: (w for w in lista),
])
def test_iterator_i_generator_nie_wyczerpuja_sie_dla_kolejnych_ofert(zrodlo_wyslanych):
    historia = [WYSLANA]
    oferty = [
        _oferta("1", firma="Studio Alfa"),
        _oferta("2", firma="Studio Gamma"),
        _oferta("3", firma="Studio Alfa"),
        _oferta("4", firma="Studio Alfa sp. z o.o."),
    ]
    wzorzec = sp.przebieg_skryptu(oferty, wyslane=historia)
    wynik = sp.przebieg_skryptu((o for o in oferty), wyslane=zrodlo_wyslanych(historia))
    assert wynik == wzorzec
    assert [_pozycja(wynik, nr)["status"] for nr in ("1", "2", "3", "4")] == [
        "odpadła w kroku 1", "w grze", "odpadła w kroku 1", "odpadła w kroku 1",
    ]
    # Ten sam warunek dla listy kryteriów w `weryfikuj` przekazanej jako generator.
    oceny = [
        {"kryterium": "forma umowy", "decyzja": "odpada", "powod": "a", "cytat": "", "krok": 6},
        {"kryterium": "pensja", "decyzja": "odpada", "powod": "b", "cytat": "", "krok": 6},
    ]
    po = sp.weryfikuj(oceny, (k for k in ["forma umowy", "pensja"]))
    assert [o["decyzja"] for o in po] == ["do weryfikacji", "do weryfikacji"]


@pytest.mark.parametrize(("przypadek", "oferta_pola", "ustawienia_dane", "kandydat_extra",
                          "oczekiwany_status", "oczekiwane_do_modelu", "zachowane_niepewne"), [
    ("odpada_krok_5_po_nie_wiem_w_kroku_2",
     {"tytul": "German-Speaking Marketing Specialist", "opis": WYPELNIACZ},
     None, {}, "odpadła w kroku 5", [], [("tryb pracy", "nie wiem")]),
    ("odpada_krok_5_po_nie_wiem_w_kroku_4",
     {"tytul": "German-Speaking Marketing Specialist", "lokalizacja": "France"},
     None, {}, "odpadła w kroku 5", [], [("kraj zamieszkania", "nie wiem")]),
    ("odpada_krok_6_rownoczesne_do_weryfikacji",
     {"rodzaj_umowy": "Kontrakt B2B", "widelki_od": 10000, "widelki_do": 15000,
      "waluta": "PLN", "okres_stawki": "MONTH"},
     {"odsiew_skrypt": {"weryfikuj_odrzucenia": ["forma umowy"]}},
     {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"},
     "odpadła w kroku 6", [], [("forma umowy", "do weryfikacji")]),
    ("odpada_krok_6_rownoczesne_nie_wiem",
     {"rodzaj_umowy": "", "widelki_od": 10000, "widelki_do": 15000,
      "waluta": "PLN", "okres_stawki": "MONTH"},
     {"odsiew_skrypt": {"weryfikuj_odrzucenia": []}},
     {"prog_stawki": 25000, "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"},
     "odpadła w kroku 6", [], [("forma umowy", "nie wiem")]),
    ("odpada_krok_7_po_do_weryfikacji_w_kroku_6",
     {"tytul": "Backend Developer", "rodzaj_umowy": "Kontrakt B2B"},
     None, {}, "odpadła w kroku 7", [], [("forma umowy", "do weryfikacji")]),
    ("do_sprawdzenia_krok_1",
     {"opis": "Krótki opis."},
     None, {}, "do sprawdzenia", [], []),
    ("w_grze_zachowuje_do_modelu",
     {"lokalizacja": "France", "rodzaj_umowy": "Kontrakt B2B"},
     None, {}, "w grze", ["kraj zamieszkania", "forma umowy"],
     [("kraj zamieszkania", "nie wiem"), ("forma umowy", "do weryfikacji")]),
])
def test_do_modelu_tylko_dla_ofert_w_grze(
    monkeypatch, przypadek, oferta_pola, ustawienia_dane, kandydat_extra,
    oczekiwany_status, oczekiwane_do_modelu, zachowane_niepewne,
):
    if kandydat_extra:
        pref = {**ustawienia.KANDYDAT["preferencje"], **kandydat_extra}
        monkeypatch.setattr(ustawienia, "KANDYDAT", {**ustawienia.KANDYDAT, "preferencje": pref})
    wynik = sp.przebieg_skryptu([_oferta("1", **oferta_pola)], ustawienia_dane)
    p = _pozycja(wynik, "1")
    assert p["status"] == oczekiwany_status
    assert p["do_modelu"] == oczekiwane_do_modelu
    for kryterium, decyzja in zachowane_niepewne:
        assert _ocena(p, kryterium)["decyzja"] == decyzja
