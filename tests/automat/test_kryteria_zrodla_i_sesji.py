"""Kryteria konta w triażu ręcznym, filtrach źródłowych i ocenie stawki."""

import pomoc_ustawienia as pu

from automat import konfiguracja, reguly_sesji, ustawienia_zapis as uz
from automat.kryteria_kod import ocen_stawke
from automat.polityka_stawki import ustawienia_mapy
from odsiew import bramki, filtry_zrodla, raport, tryb_zapis, ustawienia as ust


def test_sesja_czyta_te_same_pliki_co_panel(tmp_path):
    kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(tmp_path)))
    odsiew = tmp_path / "odsiew.toml"
    kandydat = tmp_path / "kandydat.toml"
    przed = reguly_sesji.eksport(kon)
    assert "triaż" not in przed
    assert "osobny_werdykt_szkoleniowy" not in przed
    assert "DO_POTWIERDZENIA_KRYTERIUM" in przed["odsiew"]
    assert "{{KATALOG_KOSZYKOW}}" in przed["ocena"]
    assert "automat/dopasowanie_wymogow.py" in przed["ocena"]

    uz.zapisz(odsiew, {
        ("odsiew_skrypt", "tryb", "slowa_zdalna"): ["zdalnie-wlasne*"],
        ("odsiew", "obszary_pasuja"): ["Obszar pasujący konta"],
        ("odsiew", "oferta_do_potwierdzenia"): "kolejka",
    }, litera="O")
    uz.zapisz(kandydat, {
        ("preferencje", "forma_umowy"): ["B2B"],
        ("preferencje", "prog_stawki"): 18000,
    }, litera="K")
    wynik = reguly_sesji.eksport(kon)
    assert "zdalnie-wlasne*" in wynik["odsiew"]
    assert "Obszar pasujący konta" in wynik["odsiew"]
    assert "B2B" in wynik["odsiew"]
    assert "18 000" in wynik["odsiew"]
    assert "DO_POTWIERDZENIA_KRYTERIUM" not in wynik["odsiew"]
    assert "kolejka" in wynik["odsiew"]
    assert "triaż" not in wynik
    assert "osobny_werdykt_szkoleniowy" not in wynik


def test_nadpisania_zrodla_zmieniaja_stare_blokady(monkeypatch):
    zrodlo = {"zrodlo": "czujka:pracuj"}
    monkeypatch.setattr(ust, "WZORCE_PORTALI", {
        "pracuj": {"blokada_3b": ["blokada portalu"]}
    })
    oferta = {"Triaż": "DO_POTWIERDZENIA", "Powód odsiewu": "blokada portalu"}
    assert tryb_zapis.gotowa_do_triazu({**oferta, **zrodlo}, oferta["Triaż"])
    assert not tryb_zapis.gotowa_do_triazu(oferta, oferta["Triaż"])


def test_alarm_ai_ma_filtry_zrodla_i_zachowuje_zero(monkeypatch):
    monkeypatch.setattr(ust, "ALARM_AI", {"tytul": ["tytuł wspólny"], "tresc": ["tekst wspólny"]})
    monkeypatch.setattr(ust, "PROG_AI_TRESC", 1)
    monkeypatch.setattr(ust, "DANE", {"alarm_ai_portali": {
        "pracuj": {"tytul": ["tytuł lokalny"], "tresc": ["tekst lokalny"], "prog_tresc": 0},
        "jobicy": {"tytul": [], "tresc": ["tekst lokalny"], "prog_tresc": 2},
    }})
    monkeypatch.setattr(raport, "ALARM_AI", [])
    raport.zbierz_alarm_ai({"_zrodlo": "czujka:pracuj", "title": "tytuł wspólny", "desc": "tekst lokalny"})
    raport.zbierz_alarm_ai({"_zrodlo": "czujka:pracuj", "title": "tytuł lokalny"})
    raport.zbierz_alarm_ai({"_zrodlo": "czujka:jobicy", "title": "tytuł wspólny", "desc": "tekst lokalny"})
    raport.zbierz_alarm_ai({"_zrodlo": "czujka:jobicy", "title": "Inna rola", "desc": "tekst lokalny i tekst lokalny"})
    assert [t for t, _ in raport.ALARM_AI] == ["tytuł lokalny", "Inna rola"]


def test_normalizacja_i_koniec_widelek_konta():
    oferta = {"zrodlo": "czujka:jobicy", "Salary": "100–200 PLN / godz."}
    dane_czujki = {"portale": {"jobicy": {"filtry": {"porownywana_stawka": "dolna"}}}}
    assert ocen_stawke(oferta, 15_000)["werdykt"] == "tak"
    stawka = ustawienia_mapy(oferta, {"stawka": {"godziny_miesiaca": 100}}, dane_czujki)
    assert ocen_stawke(oferta, 15_000, **stawka)["werdykt"] == "nie"
    dzienna = {"Salary": "1000 PLN / dzień"}
    assert ocen_stawke(dzienna, 15_000)["werdykt"] == "tak"
    assert ocen_stawke(dzienna, 15_000, normalizacja={"dni_miesiaca": 10})["werdykt"] == "nie"
    assert ocen_stawke({"Salary": "700 USD / miesiąc"}, 3000,
                       normalizacja={"kursy_pln": {"usd": 5}})["werdykt"] == "tak"


def test_klucze_duplikatu_z_ustawien(monkeypatch):
    from odsiew import duble

    oferta = {"id": 13, "Job ID": "ag_13", "Job Title": "Nowy tytuł", "Company": "Firma"}
    wyslana = {**oferta, "id": 7, "Job Title": "Dawny tytuł", "Status aplikacji": "WYSŁANE"}
    monkeypatch.setattr(ust, "DANE", {})
    assert bramki.duplikat_wyslanego(oferta, [wyslana]) is None
    monkeypatch.setattr(ust, "DANE", {"wzorce": {"klucze_duplikatu": {
        "odsiew_wyslane": ["id"], "odsiew_ocena": ["url"],
    }}})
    assert bramki.duplikat_wyslanego(oferta, [wyslana]) == 7
    wzorce = duble.Wzorce()
    assert wzorce.dodaj(625, 7, "Firma", "Dawny tytuł", "80%", url="https://example.com/oferta")
    assert wzorce.znajdz(625, 13, "Inna firma", "Nowy tytuł", url="https://example.com/oferta").id == 7


def test_koncowki_i_puste_nadpisanie_wzorcow(monkeypatch):
    monkeypatch.setattr(ust, "KONCOWKI_FIRM", ["Polska"])
    monkeypatch.setattr(ust, "WZORCE_PORTALI", {
        "pracuj": {"koncowki_firm": [], "firmy_blokowane": []},
        "jobicy": {"koncowki_firm": ["Oddział"]},
    })
    oferta = {"Job Title": "Inżynier", "Company": "Firma Polska"}
    wyslana = {"id": 7, "Job Title": "Inżynier", "Company": "Firma", "Status aplikacji": "WYSŁANE"}
    assert bramki.duplikat_wyslanego(oferta, [wyslana]) == 7
    assert bramki.duplikat_wyslanego({**oferta, "zrodlo": "czujka:pracuj"}, [wyslana]) is None
    assert filtry_zrodla.wzorce({"zrodlo": "czujka:pracuj"})["firmy_blokowane"] == []
    assert bramki.duplikat_wyslanego({**oferta, "Company": "Firma Oddział", "zrodlo": "czujka:jobicy"}, [wyslana]) == 7


def test_pakiet_jest_pelny_a_wygaszanie_uzywa_progu_zrodla(monkeypatch):
    from odsiew import opisy, worek

    monkeypatch.setattr(ust, "DANE", {"progi_portali": {
        "pracuj": {"limit_desc_do_modelu": 100, "dni_wygaszenia": 3},
    }})
    monkeypatch.setattr(ust, "DNI_WYGASZENIA", 21)
    monkeypatch.setattr(worek, "wiek_dni", lambda _: 10)
    przypadek = {"id": 1, "zrodlo": "czujka:pracuj", "Job Description": "a" * 500, "Triaż": "DO_POTWIERDZENIA"}
    drugi = {**przypadek, "zrodlo": "czujka:linkedin", "id": 2}
    assert len(opisy.pakiet(przypadek)["desc"]) == 500
    assert len(opisy.pakiet(drugi)["desc"]) == 500
    zapis = []
    monkeypatch.setattr(worek, "zapisz", lambda _, wpisy, **kwargs: zapis.extend(wpisy))
    assert worek.wygaszanie(625, [przypadek, drugi], True) == 1
    assert [r["id"] for r in zapis] == [1]


def test_zewnetrzny_json_nie_zmienia_blokad_odsiewu(monkeypatch, tmp_path):
    plik = tmp_path / "firmy.json"
    monkeypatch.setattr(ust, "SCIEZKI", {"firmy_blokowane": str(plik)})
    monkeypatch.setattr(ust, "FIRMY_BLOKOWANE", ["Firma konta"])
    przed = bramki.firmy_blokowane()
    plik.write_text('{"firmy": [{"wzorzec": "^Firma z pliku$"}]}')
    assert bramki.firmy_blokowane() == przed
    assert any(rx.search("Firma konta") for rx, _, _ in przed)


def test_zapis_domyslnej_normalizacji_zachowuje_zapisane_widelki():
    oferta = {"Salary": "do negocjacji", "Stawka od": 18_000, "Stawka do": 20_000}
    przed = ocen_stawke(oferta, 19_000)
    assert przed["werdykt"] == "tak"
    assert ocen_stawke(oferta, 19_000, normalizacja={"godziny_miesiaca": 168}) == przed


def test_powrot_do_domyslnych_godzin_przelicza_zapisane_widelki():
    oferta = {"Salary": "100–110 PLN / godz.", "Stawka od": 10_000, "Stawka do": 11_000}
    assert ocen_stawke(oferta, 15_000, normalizacja={"godziny_miesiaca": 100})["werdykt"] == "nie"
    domyslne = ocen_stawke(oferta, 15_000, normalizacja={"godziny_miesiaca": 168})
    assert domyslne["werdykt"] == "tak"
    assert ocen_stawke(oferta, 15_000) == domyslne


def test_nieparsowalne_salary_zachowuje_widelki_przy_wlasnej_normalizacji():
    oferta = {"Salary": "do negocjacji", "Stawka do": 20_000}
    assert ocen_stawke(oferta, 19_000, normalizacja={"godziny_miesiaca": 100})["werdykt"] == "tak"


def test_wspolna_ocena_kandydata_stosuje_ustawienia_konta(monkeypatch):
    from odsiew import przebieg

    monkeypatch.setattr(ust, "DANE", {})
    zwiad = {"zyje": False, "ats": "ATS"}
    monkeypatch.setattr(przebieg, "kanal_recon", lambda _: zwiad)
    oferta = {"id": 13, "title": "Rola"}

    monkeypatch.setattr(ust, "AUTO_ODRZUT_PO_ZWIADZIE", ["wygasla"])
    wpis, _ = przebieg.ocen_kandydata(oferta, {}, "KANDYDAT", "Powód")
    assert "Ocena wstępna" not in wpis
    assert "Status aplikacji" not in wpis

    zwiad["dowody"] = ["Rola wygasła"]
    wpis, _ = przebieg.ocen_kandydata(oferta, {}, "KANDYDAT", "Powód")
    assert wpis["Status aplikacji"].startswith("ODRZUCONE")

    monkeypatch.setattr(ust, "AUTO_ODRZUT_PO_ZWIADZIE", [])
    wpis, _ = przebieg.ocen_kandydata(oferta, {}, "KANDYDAT", "Powód")
    assert "Status aplikacji" not in wpis
