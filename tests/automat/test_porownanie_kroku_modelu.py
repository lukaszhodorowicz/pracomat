"""Trzy skrócone rekordy z próby, bez nazw firm i danych kontaktowych."""

from odsiew.model_decyzje import TRYB
from odsiew.model_pol.szablon import przyklady_odsiewu, szablon_i_przyklady
from odsiew.model_porownanie_zapytan import ostatni_tekst, porownaj_zapytania
from odsiew.model_porownanie_kroku import porownaj
from odsiew.skrypt_przebieg import przebieg_skryptu
from odsiew.skrypt_ustawienia import kandydat_z_prototypu, z_prototypu, z_ustawieniami


def test_przeliczenie_trzech_ofert():
    rekordy = [
        {"oferta": "625/13442", "tytul": "Senior HR Operations Specialist", "lokalizacja": "Poland",
         "opis": "Remote-first work arrangement. Employment contract."},
        {"oferta": "625/13444", "tytul": "Senior HR Operations Analyst Lead", "lokalizacja": "Poland",
         "opis": "FlexBase program supporting work at home, in an office, or a combination of both"},
        {"oferta": "625/13448", "tytul": "Head of Marketing", "zrodlo": "remoterocketship", "lokalizacja": "United States, Canada, United Kingdom, Germany, France, Netherlands, Spain",
         "opis": "Fully remote and flexible work schedule. 150000-300000 USD/annual",
         "widelki_od": "150000-300000 USD/annual"},
    ]
    proto = {
        "bramki": {"prog_opisu_znakow": 0},
        "tryb": {"tryby": ["zdalna"], "slowa_zdalnosci": ["fully remote", "remote-first"]},
        "kraj": {"kod_kraju": "PL", "kraj_zamieszkania": "Polska"},
        "umowa": {"formy": ["UoP"]},
        "pensja": {"bez_widelek": "przechodzi", "prog_miesieczny": 25000},
        "stanowisko": {"przyklady_obszaru": {"625/13444": "obszar"}, "tytul_pasuje": ["hr", "marketing"]},
    }
    przypadki = [
        ({}, []),
        ({"work_mode": "hybrydowa", "work_mode_quote": rekordy[1]["opis"]},
         [("tryb pracy", "nie wiem", "odpada"), ("forma umowy", "nie wiem", None)]),
        ({"candidate_allowed_countries": ["US", "CA"], "contract_type": ["umowa o pracę"]},
         [("kraj zamieszkania", "odpada", None), ("forma umowy", "nie wiem", "przechodzi")]),
    ]
    wzorzec = {
        r["oferta"]: {"krok8_wartosci": w, "odsiew": [
            {"krok": 8, "kryterium": k, "decyzja": d, "decyzja_modelu": m} for k, d, m in oceny
        ]} for r, (w, oceny) in zip(rekordy, przypadki)
    }
    dane = z_prototypu(proto)
    assert dane["odsiew"]["przyklady_obszaru"] == proto["stanowisko"]["przyklady_obszaru"]
    with z_ustawieniami(dane, kandydat_z_prototypu(proto)):
        pozycje = przebieg_skryptu(rekordy)["oferty"]
        raport = porownaj(pozycje, wzorzec)
    assert raport["roznice"] == []
    assert raport["decyzje"] == {"nie wiem": 3, "odpada": 1}
    assert raport["zmiany_dowodu"] == {"tryb pracy": 1, "forma umowy": 1}
    assert raport["triaz"] == {
        "czeka": {"DO_POTWIERDZENIA_KRYTERIUM": 1, "KANDYDAT": 1},
        "kolejka": {"KANDYDAT": 2},
    }


def test_tekst_s8_i_zastepstwo_prototypem():
    obserwacje = [
        {"name": "S8. ostatni", "startTime": "2026-12-12T12:00:00Z",
         "input": '{"tekst dla modelu": "tekst\u0020S8"}'},
        {"name": "S8. poprzedni", "startTime": "2026-12-12T11:00:00Z", "input": {"tekst dla modelu": "stary"}},
        {"name": "S9. następny", "input": {"tekst dla modelu": "niewłaściwy"}},
    ]
    wynik, blad = porownaj_zapytania(
        {"1": "tekst S8", "2": "dokładnie\n"},
        {"1": {"langfuse": "ślad"}, "2": {"rekord": {"opis": "dokładnie"}}},
        lambda _: ostatni_tekst(obserwacje), lambda r: r["opis"],
    )
    assert blad is None
    assert wynik == [
        {"oferta": "1", "zrodlo": "Langfuse", "zgodne": True, "pierwsza_roznica": None},
        {"oferta": "2", "zrodlo": "krok8_model.py", "zgodne": False, "pierwsza_roznica": 9},
    ]


def test_przyklady_osobno_i_sprzecznosc_trybu():
    pozycje = [{"oferta": i, "rekord": {}, "do_modelu": [TRYB], "odsiew": [], "status": "w grze"}
               for i in ("624/206", "625/13344", "inna")]
    stare = {"kryterium": TRYB, "decyzja": "nie wiem", "krok": 8}
    nowe = {"kryterium": TRYB, "decyzja": "odpada", "powod": "cytat"}
    wzorzec = {p["oferta"]: {"odsiew": [stare], "krok8_wartosci": {"work_mode": "zdalna"}} for p in pozycje}
    wartosci = {p["oferta"]: ({"work_mode": "hybrydowa"}, [nowe]) for p in pozycje}
    wzorzec["624/206"]["odsiew"] = [{**nowe, "krok": 8, "decyzja_modelu": "przechodzi"}]
    prawda = {p["oferta"]: ["Zdalna", "fragment"] for p in pozycje}
    raport = porownaj(pozycje, wzorzec, wartosci, prawda)

    assert raport["zgodnosc_klas"] == {"porownane": 1, "zgodne": 0}
    assert [r["oferta"] for r in raport["roznice_klas"]] == ["inna"]
    assert [r["oferta"] for r in raport["przyklady"]] == ["624/206", "625/13344"]
    assert len(raport["roznice"]) == 3
    assert raport["roznice_w_kryteriach"] == {TRYB: 2}
    assert len(raport["sprzecznosci_trybu"]) == 3

def test_etykieta_przykladu_z_prototypu_zmienia_zapytanie():
    przyklad = przyklady_odsiewu()["625/13344"]
    proto = {"stanowisko": {"obszary_pasuja": ["obszar próby"], "obszary_odpadaja": [],
                            "przyklady_obszaru": {"625/13344": "obszar próby"}}}
    with z_ustawieniami(z_prototypu(proto)):
        pola, przyklady = szablon_i_przyklady()
    assert pola["obszar_roli"] == ["obszar próby"]
    assert przyklady == [(przyklad["wejscie"], {**przyklad["odpowiedz"], "obszar_roli": "obszar próby"})]
