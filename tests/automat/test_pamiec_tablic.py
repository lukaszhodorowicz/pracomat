"""Pamięć tablic firm w szukaniu adresu oferty (D-2026-12-16-07): zmyślone firmy, atrapa sieci i modelu."""

import json
import sqlite3
import threading
import zlib
from unittest.mock import Mock

import pytest

import pomoc  # noqa: F401
from automat import kroki_bramki, kroki_kanal, pamiec_tablic, zwiad_api, zwiad_pamieci
from odsiew import tryb_pracodawcy, zwiad as odsiew_zwiad

FIRMA = "Nordwind Robotics"
TABLICA = "https://nwr.breezy.hr/"
ROLE = ["Data Engineer", "Platform Engineer", "QA Analyst", "Product Owner", "Scrum Master"]


def _adres(rola):
    return f"https://nwr.breezy.hr/p/{zlib.crc32(rola.encode()) % 10**6:06d}-{rola.lower().replace(' ', '-')}"


def _strona(tytul, firma=FIRMA):
    ld = {"@type": "JobPosting", "title": tytul, "hiringOrganization": {"name": firma}}
    return f'<script type="application/ld+json">{json.dumps(ld)}</script><h1>{tytul}</h1>'


def _wykaz(role, firma=FIRMA):
    return json.dumps([{"name": r, "url": _adres(r), "company": {"name": firma}} for r in role])


class Siec:
    """Atrapa sieci: słownik adres -> (kod, treść); reszta to 404; licznik pobrań."""

    def __init__(self, strony):
        self.strony, self.pobrane = dict(strony), []

    def __call__(self, url, timeout=None):
        self.pobrane.append(url)
        kod, tresc, *koncowy = self.strony.get(url, (404, ""))
        return kod, tresc, (koncowy or [url])[0]  # trzeci element: adres po przekierowaniu


@pytest.fixture
def skrypt(monkeypatch):
    repo = pomoc.KORZEN
    kroki_bramki.Narzedzia(repo)
    modul = kroki_bramki._modul(repo / "bin/zwiad-kanal-bez-ai.py", "zwiad_pamiec_testy")
    monkeypatch.setattr(modul, "kod", lambda url: (404, url))
    monkeypatch.setattr(modul, "z_mapy", lambda *a, **kw: [])
    monkeypatch.setattr(zwiad_api, "zwiad", lambda _: None)
    monkeypatch.setattr(odsiew_zwiad, "warstwy", modul)
    monkeypatch.setattr(tryb_pracodawcy, "_domyslny_crawl4ai", lambda: None)
    return modul


def _siec(skrypt, monkeypatch, strony):
    siec = Siec(strony)
    monkeypatch.setattr(skrypt, "pobierz", siec)
    return siec


def _strony_tablicy(role, na_tablicy=None, firma=FIRMA):
    strony = {_adres(r): (200, _strona(r, firma)) for r in role}
    strony["https://nwr.breezy.hr/json"] = (200, _wykaz(role if na_tablicy is None else na_tablicy, firma))
    return strony


def _model(monkeypatch, odpowiedz):
    model = Mock(side_effect=odpowiedz)
    monkeypatch.setattr(odsiew_zwiad, "kanal_recon_modelem", model)
    return model


def _oferta(rola, numer=1, firma=FIRMA):
    return {"id": numer, "company": firma, "title": rola, "url": "https://www.linkedin.com/jobs/view/1", "desc": ""}


def test_piec_stanowisk_jednej_firmy_to_najwyzej_jedno_wywolanie_modelu(skrypt, monkeypatch, tmp_path):
    _siec(skrypt, monkeypatch, _strony_tablicy(ROLE))
    model = _model(monkeypatch, lambda o, tablica="": {"kanal_url": _adres(o["title"]), "ats": "Breezy HR",
                                                       "zyje": True})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        wyniki = [odsiew_zwiad.kanal_recon(_oferta(r, i)) for i, r in enumerate(ROLE)]
        wpis = pamiec.odczytaj(FIRMA)
    assert model.call_count <= 1
    assert [w["kanal_url"] for w in wyniki] == [_adres(r) for r in ROLE]
    assert len({w["kanal_url"] for w in wyniki}) == 5
    assert [w["_grupa"] for w in wyniki] == ["chatgpt"] + ["pamiec"] * 4
    assert wpis["tablica"] == TABLICA and wpis["system"] == "Breezy HR" and wpis["firma"] == "nordwind robotics"


def test_stanowisko_nieobecne_na_tablicy_idzie_do_modelu_z_adresem_tablicy(skrypt, monkeypatch, tmp_path):
    _siec(skrypt, monkeypatch, _strony_tablicy(ROLE, na_tablicy=ROLE[1:]))
    model = _model(monkeypatch, lambda o, tablica="": {"kanal_url": None, "ats": None, "zyje": "NIEPEWNE"})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        assert pamiec.odczytaj(FIRMA)["tablica"] == TABLICA
    model.assert_called_once()
    assert model.call_args.kwargs["tablica"] == TABLICA
    assert wynik["kanal_url"] is None and wynik["_grupa"] == "brak"


def test_prompt_modelu_dostaje_tablice_jako_punkt_startu():
    from odsiew.prompty import prompt_kanal

    assert TABLICA in prompt_kanal("{}", 1, tablica=TABLICA).tresc
    assert "PUNKT STARTU" not in prompt_kanal("{}", 1).tresc


LISTA_Z_PARAMETREM = "https://nordwind-robotics.test/careers?source=foo"
WYSZUKIWARKA_UKG = "https://recruiting9.ultipro.com/NWR1000/JobBoard/0a1b-2c3d/?q=DATA0001"


@pytest.mark.parametrize("od_modelu", [TABLICA, "https://nwr.breezy.hr", "https://nordwind-robotics.test/",
                                       LISTA_Z_PARAMETREM, WYSZUKIWARKA_UKG, "https://nordwind-robotics.test/jobs/search?q=data"])
def test_strona_ogolna_nigdy_nie_staje_sie_adresem_oferty(skrypt, monkeypatch, tmp_path, od_modelu):
    strony = _strony_tablicy(ROLE, na_tablicy=ROLE[1:])
    strony[od_modelu] = (200, _strona(ROLE[0]))  # nawet strona z tytułem roli nie czyni listy adresem oferty
    _siec(skrypt, monkeypatch, strony)
    _model(monkeypatch, lambda o, tablica="": {"kanal_url": od_modelu, "ats": "Breezy HR", "zyje": True})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
    assert (wynik["kanal_url"], wynik["ats"], wynik["_grupa"]) == (None, None, "brak")


@pytest.mark.parametrize("zrodlo", ["skrypt", "model"])
@pytest.mark.parametrize("adres, strona", [
    (_adres(ROLE[1]), _strona(ROLE[1])),                     # adres innego stanowiska tej samej firmy
    ("https://nwr.breezy.hr/p/7-stary", _strona(ROLE[0])),  # przekierowanie na stronę ogólną tablicy
    (LISTA_Z_PARAMETREM, _strona(ROLE[0])),                  # lista z parametrem
    (WYSZUKIWARKA_UKG, _strona(ROLE[0])),                    # wyszukiwarka tablicy z parametrem roli
    ("https://nwr.breezy.hr/p/8-bez-tytulu", "<p>Apply</p>"),  # strona bez tytułu stanowiska
])
def test_kazdy_zapis_wymaga_potwierdzenia_stanowiska_i_firmy(skrypt, monkeypatch, tmp_path, zrodlo, adres, strona):
    """Bez potwierdzenia: „nie znaleziono” bez adresu i bez systemu, pamięć pusta, także przy niepustym `ats`."""
    strony = {adres: (200, strona), "https://nwr.breezy.hr/p/7-stary": (200, "<p>Lista</p>", TABLICA)}
    _siec(skrypt, monkeypatch, strony)
    ats = {"kanal_url": adres, "ats": "Breezy HR", "zyje": True}
    monkeypatch.setattr(skrypt, "zwiad", lambda *a, **kw: dict(ats, zrodlo="wykaz") if zrodlo == "skrypt" else {})
    model = _model(monkeypatch, lambda o, tablica="": dict(ats) if zrodlo == "model" else None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0])) or {}
        assert pamiec.odczytaj(FIRMA) is None or pamiec.odczytaj(FIRMA)["system"] == "UKG"
    assert (wynik.get("kanal_url"), wynik.get("ats")) == (None, None)
    assert model.call_count == 1


def test_adres_od_modelu_po_potwierdzeniu_bierze_adres_koncowy(skrypt, monkeypatch, tmp_path):
    koncowy = _adres(ROLE[0])
    _siec(skrypt, monkeypatch, {"https://nwr.breezy.hr/p/stary": (200, _strona(ROLE[0]), koncowy)})
    _model(monkeypatch, lambda o, tablica="": {"kanal_url": "https://nwr.breezy.hr/p/stary", "ats": None, "zyje": True})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        assert pamiec.odczytaj(FIRMA)["tablica"] == TABLICA
    assert (wynik["kanal_url"], wynik["_grupa"]) == (koncowy, "chatgpt")


def test_pozycja_tablicy_z_innym_stanowiskiem_nie_jest_adresem_oferty(skrypt, monkeypatch, tmp_path):
    strony = _strony_tablicy(ROLE)
    strony[_adres(ROLE[0])] = (200, _strona("Senior Data Engineer Lead"))
    _siec(skrypt, monkeypatch, strony)
    model = _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        assert odsiew_zwiad.kanal_recon(_oferta(ROLE[0])) is None
    assert model.call_args.kwargs["tablica"] == TABLICA


@pytest.mark.parametrize("kod, kod_tablicy, zostaje", [
    (404, 404, False), (410, 410, False),  # nie ma samej tablicy: wpis znika
    (0, 200, True), (503, 200, True),      # chwilowy błąd sieci: wpis zostaje i jest punktem startu
    (404, 200, True), (410, 200, True),    # 404/410 tylko pomocniczego API, tablica działa: wpis zostaje
])
def test_404_usuwa_wpis_a_blad_sieci_nie(skrypt, monkeypatch, tmp_path, kod, kod_tablicy, zostaje):
    strony = _strony_tablicy(ROLE)
    strony["https://nwr.breezy.hr/json"] = (kod, "")
    strony[TABLICA] = (kod_tablicy, "<p>Oferty pracy</p>")
    _siec(skrypt, monkeypatch, strony)
    model = _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        assert (pamiec.odczytaj(FIRMA) is not None) is zostaje
    assert model.call_args.kwargs["tablica"] == (TABLICA if zostaje else "")


def test_tablica_innej_firmy_znika_z_pamieci(skrypt, monkeypatch, tmp_path):
    _siec(skrypt, monkeypatch, _strony_tablicy(ROLE, firma="Kestrel Freight"))
    _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        assert odsiew_zwiad.kanal_recon(_oferta(ROLE[0])) is None
        assert pamiec.odczytaj(FIRMA) is None


def test_dwie_firmy_o_podobnej_nazwie_nie_dziela_wpisu(skrypt, monkeypatch, tmp_path):
    _siec(skrypt, monkeypatch, _strony_tablicy(ROLE))
    model = _model(monkeypatch, lambda o, tablica="": None)
    pamiec = pamiec_tablic.PamiecTablic(tmp_path / "stan.db")
    pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
    assert pamiec.odczytaj("Nordwind") is None
    assert pamiec.odczytaj("Nordwind Robotics Labs") is None
    assert pamiec.odczytaj("Nordwind Robotics Sp. z o.o.")["tablica"] == TABLICA
    with pamiec_tablic.uzyj(tmp_path / "stan.db"):
        assert odsiew_zwiad.kanal_recon(_oferta(ROLE[0], firma="Nordwind")) is None
    assert model.call_args.kwargs["tablica"] == ""


def test_druga_oferta_tej_samej_firmy_czeka_na_pierwsza_i_bierze_pamiec(skrypt, monkeypatch, tmp_path):
    _siec(skrypt, monkeypatch, _strony_tablicy(ROLE))
    w_modelu, puszczony, czeka = threading.Event(), threading.Event(), threading.Event()
    monkeypatch.setattr(pamiec_tablic, "ZAMEK", pamiec_tablic.ZamekFirm(przy_czekaniu=lambda _k: czeka.set()))

    def model(o, tablica=""):
        w_modelu.set()
        assert puszczony.wait(5)
        return {"kanal_url": _adres(o["title"]), "ats": "Breezy HR", "zyje": True}

    m = _model(monkeypatch, model)
    wyniki = {}

    def szukaj(rola):
        with pamiec_tablic.uzyj(tmp_path / "stan.db"):
            wyniki[rola] = odsiew_zwiad.kanal_recon(_oferta(rola))

    pierwszy = threading.Thread(target=szukaj, args=(ROLE[0],))
    pierwszy.start()
    assert w_modelu.wait(5)
    drugi = threading.Thread(target=szukaj, args=(ROLE[1],))
    drugi.start()
    assert czeka.wait(5)  # drugi wątek wszedł w Condition.wait przy zamku tej samej firmy
    assert ROLE[1] not in wyniki
    puszczony.set()
    pierwszy.join(5)
    drugi.join(5)
    assert m.call_count == 1
    assert wyniki[ROLE[1]]["kanal_url"] == _adres(ROLE[1]) and wyniki[ROLE[1]]["_grupa"] == "pamiec"


def test_adres_ze_skryptu_zapisuje_tablice_bez_stanowiska(skrypt, monkeypatch, tmp_path):
    strony = {"https://nordwindrobotics.breezy.hr/json": (200, json.dumps([{"name": ROLE[0], "url": "https://nordwindrobotics.breezy.hr/p/1-data"}])),
              "https://nordwindrobotics.breezy.hr/p/1-data": (200, _strona(ROLE[0]))}
    _siec(skrypt, monkeypatch, strony)
    model = _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        wpis = pamiec.odczytaj(FIRMA)
    model.assert_not_called()
    assert wynik["kanal_url"] == "https://nordwindrobotics.breezy.hr/p/1-data" and wynik["_grupa"] == "skrypt"
    assert (wpis["tablica"], wpis["zrodlo"]) == ("https://nordwindrobotics.breezy.hr/", "skrypt")


def test_bez_bazy_stanu_pamiec_nie_dziala(skrypt, monkeypatch):
    _siec(skrypt, monkeypatch, {})
    model = _model(monkeypatch, lambda o, tablica="": None)
    assert odsiew_zwiad.kanal_recon(_oferta(ROLE[0])) is None
    model.assert_called_once()


def test_pierwsze_uruchomienie_wypelnia_pamiec_z_bazy_ofert(tmp_path):
    wiersze = [
        {"Company": FIRMA, "Kanał URL": _adres(ROLE[0]), "Kanał": "Breezy HR", "Pobrano": "2026-12-01"},
        {"Company": "Kestrel Freight", "Kanał URL": "https://justjoin.it/job-offer/kestrel-qa", "Kanał": "justjoin.it"},
        {"Company": "Orla Systems", "Kanał URL": "https://www.linkedin.com/jobs/view/5", "Kanał": "LinkedIn"},
        {"Company": "Jaskier Talent", "Kanał URL": "https://wrzos-staffing.breezy.hr/p/9-va",
         "Kanał": "Breezy HR | kanał pośrednika — pogłębić w sesji"},
        # Pośrednik z nazwą w adresie też nie trafia do pamięci.
        {"Company": "Mewa VA", "Kanał URL": "https://mewava.breezy.hr/p/3-va",
         "Kanał": "Breezy HR | kanał pośrednika — pogłębić w sesji. Bezpłatny formularz"},
        # Strony kariery bez znanego systemu: ta sama reguła co zwykły zapis (lista ofert z nazwą firmy).
        {"Company": "Wilga Labs", "Kanał URL": "https://wilga.example.test/kariera/qa-analyst", "Kanał": "strona"},
        {"Company": "Czapla Tech", "Kanał URL": "https://kariera.czapla.test/praca/qa-analyst/", "Kanał": "Czapla Kariera"},
        {"Company": "Bocian Group", "Kanał URL": "https://bocian-dg.test/vacancies/product-director/", "Kanał": "Careers"},
        {"Company": "Puszczyk", "Kanał URL": "https://jobs.puszczyk.test/en_US/jobs/FolderDetail/QA-Expert/309",
         "Kanał": "Avature"},
        {"Company": "Sowa Data", "Kanał URL": "https://sowa.wd3.myworkdayjobs.com/en-US/ext/job/Krakow/QA_R1",
         "Kanał": "Workday", "Pobrano": "2026-12-02"},
        # Wyszukiwarka UKG z parametrem roli: tablica bez parametru.
        {"Company": "Dudek Foods", "Kanał URL": WYSZUKIWARKA_UKG, "Kanał": "UKG Recruiting (UltiPro)"},
    ]
    pamiec = pamiec_tablic.PamiecTablic(tmp_path / "stan.db")
    assert pamiec_tablic.wypelnij_z_ofert(pamiec, wiersze) == 7
    oczekiwane = {
        FIRMA: TABLICA, "Wilga Labs": "https://wilga.example.test/kariera",
        "Czapla Tech": "https://kariera.czapla.test/praca", "Bocian Group": "https://bocian-dg.test/vacancies",
        "Puszczyk": "https://jobs.puszczyk.test/en_US/jobs", "Sowa Data": "https://sowa.wd3.myworkdayjobs.com/en-US/ext",
        "Dudek Foods": "https://recruiting9.ultipro.com/NWR1000/JobBoard/0a1b-2c3d/",
    }
    assert {f: (pamiec.odczytaj(f) or {}).get("tablica") for f in oczekiwane} == oczekiwane
    assert pamiec.odczytaj("Sowa Data")["zrodlo"] == "baza ofert"
    for firma in ("Kestrel Freight", "Orla Systems", "Jaskier Talent", "Mewa VA"):
        assert pamiec.odczytaj(firma) is None
    pamiec.usun(FIRMA)
    assert pamiec_tablic.wypelnij_z_ofert(pamiec, wiersze) == 0
    assert pamiec.odczytaj(FIRMA) is None


def test_przygotuj_czyta_wiersze_magazynu(tmp_path):
    magazyn = Mock()
    magazyn.wiersze_kopii.return_value = [{"Company": FIRMA, "Kanał URL": _adres(ROLE[0]), "Kanał": "Breezy HR"}]
    assert pamiec_tablic.przygotuj(tmp_path / "stan.db", magazyn, [625]) == 1
    assert pamiec_tablic.przygotuj(tmp_path / "stan.db", magazyn, [625]) == 0
    assert pamiec_tablic.przygotuj(None, magazyn, [625]) == 0


def test_adres_wybrany_przez_wlasciciela_trafia_do_pamieci(tmp_path):
    narzedzia = Mock()
    narzedzia.zwiad_api.return_value = None
    kon = {"sciezki.stan_db": str(tmp_path / "stan.db")}
    k = kroki_kanal.Kontekst(kon, None, narzedzia, tmp_path, Mock(), {"firma": FIRMA, "tytul": ROLE[0]})
    k.dane["wlasny_kanal_url"] = _adres(ROLE[0])
    kroki_kanal._zapisz_kanal(k, _adres(ROLE[0]), {})
    wpis = pamiec_tablic.PamiecTablic(tmp_path / "stan.db").odczytaj(FIRMA)
    assert (wpis["tablica"], wpis["zrodlo"]) == (TABLICA, "właściciel")
    with sqlite3.connect(tmp_path / "stan.db") as db:
        assert db.execute("SELECT count(*) FROM pamiec_tablic").fetchone() == (1,)


def test_podsumowanie_kroku_podaje_grupy_i_czas():
    m = {}
    for k in ({"kanal_url": "a", "_grupa": "pamiec", "_czas_s": 1.0}, {"kanal_url": "b", "_grupa": "pamiec", "_czas_s": 2.0},
              {"kanal_url": "c", "_grupa": "skrypt", "_czas_s": 8.0}, {"kanal_url": "d", "_grupa": "chatgpt", "_czas_s": 100.0},
              {"kanal_url": None, "_grupa": "brak", "_czas_s": 120.0}):
        zwiad_pamieci.dolicz(m, k)
    zwiad_pamieci.dolicz(m, None, 30.0)
    tekst = tryb_pracodawcy.uwagi_kanalu(5, 0, opis_adresow=zwiad_pamieci.opis(m))
    assert ("adresy: z pamięci 2 (3 s), ze skryptu 1 (8 s), od ChatGPT 1 (100 s), bez wyniku 2 (150 s)") in tekst
    assert zwiad_pamieci.opis({}) == ""


@pytest.mark.parametrize("adres", ["https://wrzos-staffing.breezy.hr/p/9-data-engineer",
                                   "https://nordwindrobotics.breezy.hr/p/9-data-engineer"])
def test_kanal_posrednika_nie_trafia_do_pamieci_nawet_z_nazwa_firmy(skrypt, monkeypatch, tmp_path, adres):
    _siec(skrypt, monkeypatch, {adres: (200, _strona(ROLE[0]))})
    _model(monkeypatch, lambda o, tablica="": {"kanal_url": adres, "ats": "Breezy HR", "zyje": True,
                                              "uwagi": "kanał pośrednika — pogłębić w sesji"})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        assert odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))["kanal_url"] == adres
        assert pamiec.odczytaj(FIRMA) is None


def test_formularz_bez_tablicy_zapamietuje_strone_z_odsylaczem(tmp_path):
    pamiec = pamiec_tablic.PamiecTablic(tmp_path / "stan.db")
    formularz = "https://system.erecruiter.pl/FormTemplates/RecruitmentForm.aspx?webid=ABC"
    assert not pamiec.zapamietaj_adres("Sowa Data", formularz, "skrypt")
    assert pamiec.zapamietaj_adres("Sowa Data", formularz, "skrypt", tablica="https://kariera.sowa.test/oferty")
    wpis = pamiec.odczytaj("Sowa Data")
    assert (wpis["system"], wpis["tablica"]) == ("strona", "https://kariera.sowa.test/oferty")
    assert not pamiec.zapamietaj_adres("Orla Systems", formularz, "skrypt", tablica="https://justjoin.it/firma/orla")


@pytest.mark.parametrize("firma, url, lista", [
    ("Sowa Data", "https://kariera.sowa.test/praca/qa-analyst/", "https://kariera.sowa.test/praca"),
    ("Sowa Data", "https://sowa.test/en/careers/qa-analyst", "https://sowa.test/en/careers"),
    ("Orla Systems", "https://kariera.sowa.test/praca/qa-analyst", ""),
    ("Sowa Data", "https://careers.sowa.test/global/en/job/R_1/qa-analyst", ""),
    ("Sowa Data", "https://sowa.test/projects/qa-program/", ""),
])
def test_lista_ofert_nieznanego_systemu_tylko_z_nazwa_firmy(tmp_path, firma, url, lista):
    pamiec = pamiec_tablic.PamiecTablic(tmp_path / "stan.db")
    assert pamiec.zapamietaj_adres(firma, url, "chatgpt") is bool(lista)
    assert (pamiec.odczytaj(firma) or {}).get("tablica", "") == lista


def test_seria_ofert_firmy_czyta_wykaz_raz_i_nie_zapamietuje_bledu(skrypt, monkeypatch, tmp_path):
    """Publiczny wykaz odpowiada 429 na powtórki: kolejne oferty firmy biorą udany odczyt, błędu się nie trzyma."""
    strony = _strony_tablicy(ROLE)
    siec = _siec(skrypt, monkeypatch, strony)
    model = _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        pierwszy = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        strony["https://nwr.breezy.hr/json"] = (429, "")
        siec.strony = dict(strony)
        reszta = [odsiew_zwiad.kanal_recon(_oferta(r, i)) for i, r in enumerate(ROLE[1:], 1)]
    assert [w["kanal_url"] for w in [pierwszy, *reszta]] == [_adres(r) for r in ROLE]
    assert {w["_grupa"] for w in [pierwszy, *reszta]} == {"pamiec"}
    assert siec.pobrane.count("https://nwr.breezy.hr/json") == 1
    assert model.call_count == 0
    druga_siec = Siec({"https://nwr.breezy.hr/json": (429, "")})
    zwiad_pamieci.czytaj_raz("Breezy HR", TABLICA, ROLE[0], pobierz=druga_siec)
    zwiad_pamieci.czytaj_raz("Breezy HR", TABLICA, ROLE[0], pobierz=druga_siec)
    assert druga_siec.pobrane.count("https://nwr.breezy.hr/json") == 2


def test_wykaz_z_wyszukiwania_po_tytule_nie_sluzy_innemu_tytulowi():
    """Odczyt po tytule (np. zapasowa wyszukiwarka Workable) nie zastępuje pełnego wykazu przy innej roli."""
    widzet = "https://apply.workable.com/api/v1/widget/accounts/kestrel?details=true"
    siec = Siec({widzet: (429, "")})
    wyslane = []

    def wyslij(url, dane):
        wyslane.append(dane["query"])
        return 200, json.dumps({"results": [{"shortcode": "A1", "title": dane["query"]}]})

    for rola in ("QA Analyst", "Data Engineer", "QA Analyst"):
        w = zwiad_pamieci.czytaj_raz("Workable", "https://apply.workable.com/kestrel/", rola, pobierz=siec, wyslij=wyslij)
        assert [o["tytul"] for o in w.oferty] == [rola]
    assert wyslane == ["QA Analyst", "Data Engineer"]
