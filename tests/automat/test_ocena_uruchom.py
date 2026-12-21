"""Sprawdza wybór ofert i wznawialny zapis oceny na syntetycznych wymogach."""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from automat import oferty_magazyn
from automat.magazyn import Magazyn
from automat.magazyn_wspolne import POLA
from odsiew import dopasowanie_magazyn as zapis
from odsiew import ocena_uruchom as bieg


def oferta(nr=1, **zmiany):
    return {
        "id": nr,
        "Company": "Pracodawca syntetyczny",
        "Job Title": "Tester",
        "odsiew_skryptem": json.dumps({"status": "w grze"}),
        "Wymogi": json.dumps({"stan": "ok", "kluczowe": ["Pomiary"], "mile_widziane": []}),
        "Powód odsiewu": "Oferta przeszła odsiew.",
        **zmiany,
    }


@pytest.mark.parametrize("zmiany", [
    {"Wymogi": ""},
    {"Wymogi": '{"stan":"blad_odpowiedzi"}'},
    {"odsiew_skryptem": ""},
    {"Status aplikacji": "WYSŁANE"},
])
def test_pomija_oferte(zmiany):
    assert zapis.do_oceny([oferta(**zmiany)]) == []


class Brama:
    def __init__(self, odpowiedzi):
        self.odpowiedzi = iter(odpowiedzi)
        self.modele = []

    def uruchom_agenta(self, zadanie, narzedzia, *, katalog, model, **kwargs):
        self.modele.append(model)
        odpowiedz = next(self.odpowiedzi)
        if isinstance(odpowiedz, Exception):
            raise odpowiedz
        if odpowiedz:
            znaki = [odpowiedz] if isinstance(odpowiedz, str) else list(odpowiedz)
            dane = [{"nr": nr, "koszyk": "01-pomiary.json", "ocena": z} for nr, z in enumerate(znaki, 1)]
            (katalog / "ocena.json").write_text(json.dumps(dane), encoding="utf-8")


class MagazynProbny:
    def __init__(self, wiersze):
        self.wiersze = {r["id"]: r for r in wiersze}
        self.zapisy = []

    def wiersze_odsiewu(self, tab):
        return list(self.wiersze.values())

    def zapisz_odsiew(self, tab, wpisy):
        for wpis in wpisy:
            self.zapisy.append(wpis)
            self.wiersze[wpis["id"]].update(wpis)
        return 0


@pytest.fixture
def srodowisko(tmp_path, monkeypatch):
    magazyn = MagazynProbny([oferta()])
    dane = tmp_path / "dane"
    cel = dane / "koszyki"
    cel.mkdir(parents=True)
    for nazwa, tresc in {
        "katalog.json": {"zatwierdzony": "2026-01-01"},
        "zdania.json": [{"nr": 1, "tekst": "Wykonuję pomiary."}],
        "koszyki.json": {"skrot_zdan": "wersja", "koszyki": [
            {"nr": 1, "nazwa": "Pomiary", "opis": "Praca z miarami", "zdania": [1]},
        ]},
    }.items():
        (cel / nazwa).write_text(json.dumps(tresc), encoding="utf-8")
    kon = SimpleNamespace(dane={}, tabele=[625], plik=tmp_path / "automat.toml")
    plik = tmp_path / "modele.toml"
    plik.write_text('[model]\ndostawca = "claude-cli"\nmodel = "claude-sonnet-5-5"\n', encoding="utf-8")
    monkeypatch.setenv("CV_MATCH_MODELE", str(plik))
    import model_ustawienia
    from odsiew.ustawienia import brama_modelu

    ustawienia = model_ustawienia.USTAWIENIA.copy()
    monkeypatch.setattr(model_ustawienia, "USTAWIENIA", ustawienia)
    monkeypatch.setattr(model_ustawienia, "PLIK_MODELI", None)
    monkeypatch.setattr(brama_modelu, "USTAWIENIA", ustawienia)
    monkeypatch.setattr(bieg, "_konfiguracja", lambda a: (kon, dane, {}, tmp_path / "odsiew.toml"))
    monkeypatch.setattr(bieg.bezpiecznik, "sprawdz", lambda _: "")
    monkeypatch.setattr(bieg, "Magazyn", lambda *args, **kwargs: magazyn)
    return magazyn, plik


def _zmien_model_w_panelu(plik):
    from automat import strona_chatgpt_codex, ustawienia_agent_widok, ustawienia_modele
    from automat import ustawienia_schemat as schemat
    from automat.ustawienia_klucze import KLUCZE

    klucz = next(k for k in KLUCZE if k.nazwa == "nadpisania.ocena_wymogow")
    dane, czas = schemat.wczytaj(plik)
    html = ustawienia_agent_widok.modele([klucz], {"M": dane}, {}, {}, {})
    assert '<span class="control-label">Ocena dopasowania do wymogów</span>' in html
    assert 'name="nadpisania.ocena_wymogow"' in html
    pola = {"_grupuj_modele": ["1"], klucz.nazwa: ["claude-haiku-5-5"]}
    zmiany, bledy, _, _ = ustawienia_modele.zbierz_zmiany([klucz], pola, {"M": dane}, klucz.nazwa)
    assert not bledy
    assert zmiany == {"M": {("nadpisania", "ocena_wymogow"): "claude-haiku-5-5"}}
    strona_chatgpt_codex.zapisz_modele({"M": plik}, zmiany, {"M": czas}, dane)


def test_zapis_i_zmiana_wymogow(srodowisko):
    mag, plik = srodowisko
    agent = Brama(["✅", "⚠️"])
    wynik = bieg.uruchom([], brama=agent)
    assert wynik["status"] == "ok", wynik
    assert mag.wiersze[1]["Ocena wstępna"] == "100% (z wymogów: 1 pełnych, 0 częściowych, 0 braków)"
    assert zapis.odczytaj(mag.wiersze[1])["wersja_koszykow"] == "wersja"
    assert bieg.uruchom([], brama=agent)["status"] == "ok"
    assert len(mag.zapisy) == 1
    mag.wiersze[1]["Wymogi"] = oferta()["Wymogi"].replace("Pomiary", "Obliczenia")
    _zmien_model_w_panelu(plik)
    assert bieg.uruchom([], brama=agent)["status"] == "ok"
    assert agent.modele == ["claude-sonnet-5-5", "claude-haiku-5-5"]
    assert zapis.odczytaj(mag.wiersze[1])["procent"] == 50
    assert mag.wiersze[1]["Powód odsiewu"].count("Ocena:") == 1


@pytest.mark.parametrize(("odpowiedzi", "stan", "poczatek"), [
    (["➖"], "brak_procentu", "brak oceny: "),
    ([None, None], "blad_oceny", ""),
])
def test_brak_procentu_i_ponowienie(srodowisko, odpowiedzi, stan, poczatek):
    mag, _ = srodowisko
    bieg.uruchom([], brama=Brama(odpowiedzi))
    assert zapis.odczytaj(mag.wiersze[1])["stan"] == stan
    assert mag.wiersze[1]["Ocena wstępna"].startswith(poczatek)
    if stan == "blad_oceny":
        assert mag.wiersze[1]["Ocena wstępna"] == ""
        bieg.uruchom([], brama=Brama(["✅"]))
        assert zapis.odczytaj(mag.wiersze[1])["stan"] == "ok"


def test_awaria_modelu_po_zapisie(srodowisko):
    mag, _ = srodowisko
    mag.wiersze[2] = oferta(2, **{"Job Title": "Inna rola"})
    agent = Brama(["✅", bieg.BladModelu("limit konta")])
    assert bieg.uruchom([], brama=agent)["status"] == "blad"
    assert [w["id"] for w in mag.zapisy] == [1]


@pytest.mark.parametrize(("wlaczone", "dopisany", "liczba"), [
    (True, True, 1), (True, False, 1), (False, True, 2), (False, False, 2),
])
def test_blizniaki(srodowisko, monkeypatch, wlaczone, dopisany, liczba):
    mag, _ = srodowisko
    kon, dane, _, plik = bieg._konfiguracja(None)
    monkeypatch.setattr(bieg, "_konfiguracja", lambda a: (
        kon, dane, {"ocena": {"uzyj_oceny_dubla": wlaczone}}, plik,
    ))
    ocena = "100% (dubel wiersza 625/1)" if dopisany else ""
    mag.wiersze[2] = oferta(2, **{"Ocena wstępna": ocena})
    agent = Brama(["✅"] * liczba)
    assert bieg.uruchom([], brama=agent)["status"] == "ok"
    assert len(agent.modele) == liczba
    assert zapis.odczytaj(mag.wiersze[2])["procent"] == 100
    assert ("dubel wiersza" in mag.wiersze[2]["Ocena wstępna"]) == wlaczone


@pytest.mark.parametrize("dopisany", [False, True])
def test_blizniak_z_identycznymi_wymogami_kopiuje_bez_agenta(srodowisko, dopisany):
    mag, _ = srodowisko
    assert bieg.uruchom([], brama=Brama(["✅"]))["zapisane"] == 1
    skrot_wzorca = zapis.odczytaj(mag.wiersze[1])["hash_wymogow"]
    ocena = "100% (dubel wiersza 625/1)" if dopisany else ""
    mag.wiersze[2] = oferta(2, **{"Ocena wstępna": ocena})
    agent = Brama([])
    wynik = bieg.uruchom([], brama=agent)
    assert wynik["status"] == "ok"
    assert len(agent.modele) == 0
    assert wynik["duble"] == 1
    dop = zapis.odczytaj(mag.wiersze[2])
    assert dop["procent"] == 100
    assert dop["hash_wymogow"] == skrot_wzorca
    assert "dubel wiersza 625/1" in mag.wiersze[2]["Ocena wstępna"]


@pytest.mark.parametrize("dopisany", [False, True])
@pytest.mark.parametrize(("kluczowe", "odpowiedz"), [
    (["Pomiary", "Raporty"], ["✅", "❌"]),
    (["Pomiary szczegółowe"], "⚠️"),
])
def test_blizniak_z_innymi_wymogami_idzie_do_agenta(srodowisko, dopisany, kluczowe, odpowiedz):
    from odsiew.wymogi_wynik import jako_lista

    mag, _ = srodowisko
    assert bieg.uruchom([], brama=Brama(["✅"]))["zapisane"] == 1
    skrot_wzorca = zapis.odczytaj(mag.wiersze[1])["hash_wymogow"]
    nowe_wymogi = {"stan": "ok", "kluczowe": kluczowe, "mile_widziane": []}
    ocena = "100% (dubel wiersza 625/1)" if dopisany else ""
    mag.wiersze[2] = oferta(2, Wymogi=json.dumps(nowe_wymogi), **{"Ocena wstępna": ocena})
    agent = Brama([odpowiedz])
    wynik = bieg.uruchom([], brama=agent)
    assert wynik["status"] == "ok"
    assert len(agent.modele) == 1
    assert wynik["duble"] == 0
    dop = zapis.odczytaj(mag.wiersze[2])
    assert dop["procent"] == 50
    assert dop["hash_wymogow"] == zapis.skrot(jako_lista(nowe_wymogi))
    assert dop["hash_wymogow"] != skrot_wzorca
    assert "dubel wiersza" not in mag.wiersze[2]["Ocena wstępna"]
    assert mag.wiersze[2]["Ocena wstępna"].startswith("50%")


def test_trzeci_blizniak_dopasowuje_drugi_wzorzec_po_skrocie(srodowisko):
    mag, _ = srodowisko
    inne = json.dumps({"stan": "ok", "kluczowe": ["Inne pomiary"], "mile_widziane": []})
    mag.wiersze[2] = oferta(2, Wymogi=inne)
    mag.wiersze[3] = oferta(3, Wymogi=inne, **{"Ocena wstępna": "100% (dubel wiersza 625/1)"})
    agent = Brama(["✅", "⚠️"])
    wynik = bieg.uruchom([], brama=agent)
    assert wynik["status"] == "ok"
    assert len(agent.modele) == 2
    assert wynik["duble"] == 1
    assert zapis.odczytaj(mag.wiersze[3])["procent"] == 50
    assert zapis.odczytaj(mag.wiersze[3])["hash_wymogow"] == zapis.odczytaj(mag.wiersze[2])["hash_wymogow"]
    assert "dubel wiersza 625/2" in mag.wiersze[3]["Ocena wstępna"]


def test_proba_na_sucho_i_cala_pula_niezaleznie_od_czasu(srodowisko, monkeypatch, tmp_path):
    import time

    mag, _ = srodowisko
    mag.wiersze[2] = oferta(2)
    plik = tmp_path / "wynik.json"
    proba = bieg.uruchom(["--na-sucho", "--wynik-json", str(plik)], brama=Brama([]))
    assert proba == {"status": "na_sucho", "oferty": 2, "zdania_do_dopisania": 0, "oferty_do_ponowienia": 0}
    assert json.loads(plik.read_text(encoding="utf-8")) == proba
    assert not mag.zapisy
    assert not hasattr(bieg, "LIMIT_BIEGU_S")
    czas = [0.0]

    def monotonic_doba():
        czas[0] += 86_400.0
        return czas[0]

    monkeypatch.setattr(time, "monotonic", monotonic_doba)
    wynik = bieg.uruchom(["--wynik-json", str(plik)], brama=Brama(["✅", "✅"]))
    assert wynik["status"] == "ok"
    assert (wynik["ocenione"], wynik["bez_procentu"]) == (2, 0)
    assert json.loads(plik.read_text(encoding="utf-8")) == wynik


def test_sqlite_odczyt_starego_schematu_i_bramka_statusu(tmp_path):
    plik = tmp_path / "oferty.db"
    with sqlite3.connect(plik) as db:
        db.execute("CREATE TABLE oferty (tab, id, status_aplikacji, firma)")
        db.execute("INSERT INTO oferty VALUES (625, 1, 'WYSŁANE', 'Pracodawca syntetyczny')")
    kon = SimpleNamespace(dane={"magazyn": "sqlite", "sqlite": {"plik": str(plik)}}, tabele=[625])
    mag = Magazyn(kon, tylko_odczyt=True)
    assert zapis.odczytaj(mag.wiersz(625, 1)) is None
    mag.zamknij()
    mag = Magazyn(kon)
    assert mag.zapisz_odsiew(625, [{"id": 1, **zapis.wpis({}, "100%", "")}]) == 1
    assert zapis.odczytaj(mag.wiersz(625, 1)) is None
    with sqlite3.connect(plik) as db:
        assert "Dopasowanie wymogów" in {r[1] for r in db.execute("PRAGMA table_info(oferty)")}
    mag.zamknij()
    assert "dopasowanie" not in POLA


@pytest.mark.parametrize("odczyt_panelu", [
    pytest.param(lambda kon: oferty_magazyn.oferta(kon, 625, 1), id="oferta"),
    pytest.param(lambda kon: oferty_magazyn.oferty(kon)[0], id="oferty"),
    pytest.param(
        lambda kon: oferty_magazyn.oferty_widoku(SimpleNamespace(kon=kon))[0],
        id="oferty_widoku",
    ),
])
def test_panel_czyta_dopasowanie_z_sqlite(tmp_path, odczyt_panelu):
    from pomoc_odsiew import wiersz

    plik = tmp_path / "oferty.db"
    kon = SimpleNamespace(dane={"magazyn": "sqlite", "sqlite": {"plik": str(plik)}}, tabele=[625])
    mag = Magazyn(kon)
    mag.wstaw(625, [wiersz(1, firma="", opis="Przygotujesz krótkie raporty.")], zachowaj_id=True)
    mag.zamknij()
    with sqlite3.connect(plik) as db:
        db.execute(f'ALTER TABLE oferty DROP COLUMN "{zapis.KOLUMNA}"')

    assert odczyt_panelu(kon)["dopasowanie"] == ""
    with sqlite3.connect(f"{plik.as_uri()}?mode=ro", uri=True) as db:
        assert zapis.KOLUMNA not in {r[1] for r in db.execute("PRAGMA table_info(oferty)")}

    wynik = {"stan": "ok", "procent": 70}
    mag = Magazyn(kon)
    assert mag.zapisz_odsiew(625, [{"id": 1, **zapis.wpis(wynik, "70%", "")}]) == 0
    mag.zamknij()
    odczytana = odczyt_panelu(kon)
    assert odczytana["ocena"] == "70%"
    assert zapis.odczytaj(odczytana) == wynik


def test_baserow_ostrzega_raz(caplog):
    from atrapa_baserow import AtrapaBaserow, wiersz_baserow
    from pomoc import kon

    http = AtrapaBaserow({625: [wiersz_baserow({"id": i}) for i in (1, 2)]})
    mag = Magazyn(kon(), otworz=http)
    for i in (1, 2):
        mag.zapisz_odsiew(625, [{"id": i, **zapis.wpis({}, "100%", "")}])
    assert len(http.zapisy()) == 2
    assert all(zapis.KOLUMNA not in patch[2]["items"][0] for patch in http.zapisy())
    assert len([r for r in caplog.records if zapis.KOLUMNA in r.message]) == 1


@pytest.mark.parametrize("brak", ["katalog.json", "koszyki.json"])
def test_brak_konfiguracji_koszykow(srodowisko, brak):
    mag, plik = srodowisko
    (plik.parent / "dane" / "koszyki" / brak).unlink()
    wynik = bieg.uruchom([], brama=Brama([]))
    assert wynik["status"] == "blad"
    assert brak in wynik["powod"]
    assert not mag.zapisy


def test_puste_wymogi_i_brak_wzorca(srodowisko):
    mag, _ = srodowisko
    mag.wiersze[1]["Wymogi"] = json.dumps({"stan": "ok", "kluczowe": [], "mile_widziane": []})
    mag.wiersze[2] = oferta(2, **{"Ocena wstępna": "85% (dubel wiersza 625/3)"})
    agent = Brama(["⚠️"])
    assert bieg.uruchom([], brama=agent)["status"] == "ok"
    assert len(agent.modele) == 1
    assert mag.wiersze[1]["Ocena wstępna"] == "brak oceny: ogłoszenie bez wymogów"
    assert zapis.odczytaj(mag.wiersze[2])["procent"] == 50
    assert "dubel wiersza" not in mag.wiersze[2]["Ocena wstępna"]


def test_bezpiecznik(srodowisko, monkeypatch):
    mag, _ = srodowisko
    monkeypatch.setattr(bieg.bezpiecznik, "sprawdz", lambda _: "czeka: serwer zajęty")
    assert bieg.uruchom([], brama=Brama([]))["status"] == "pominiety"
    assert not mag.zapisy


def test_wzorzec_z_poprzedniego_biegu_i_zmiana_wersji_koszykow(srodowisko):
    mag, plik = srodowisko
    assert bieg.uruchom([], brama=Brama(["✅"]))["zapisane"] == 1
    koszyki = plik.parent / "dane" / "koszyki" / "koszyki.json"
    dane = json.loads(koszyki.read_text(encoding="utf-8"))
    dane["skrot_zdan"] = "nowa wersja"
    koszyki.write_text(json.dumps(dane), encoding="utf-8")
    mag.wiersze[2] = oferta(2)
    agent = Brama(["⚠️"])
    assert bieg.uruchom([], brama=agent)["zapisane"] == 1
    assert len(agent.modele) == 1
    assert [w["id"] for w in mag.zapisy] == [1, 2]
    assert zapis.odczytaj(mag.wiersze[2])["wersja_koszykow"] == "nowa wersja"


def _probka(nr):
    """Wiersz próby prototypu (karta e6-1) jako wymogi oferty i znaki odpowiedzi agenta."""
    from pomoc import KORZEN

    proba = json.loads((KORZEN / "tests/automat/fixtures/dopasowanie-wymogow-27.json").read_text(encoding="utf-8"))
    wiersz = next(o for o in proba if o["nr"] == nr)
    teksty = {t: [f"wymóg {i}" for i, x in enumerate(wiersz["typy"], 1) if x == t] for t in ("kluczowy", "mile_widziany")}
    wymogi = {"stan": "ok", "kluczowe": teksty["kluczowy"], "mile_widziane": teksty["mile_widziany"]}
    return json.dumps(wymogi), wiersz["znaki"]


class BramaProby:
    def __init__(self, znaki):
        self.znaki = znaki

    def uruchom_agenta(self, zadanie, narzedzia, *, katalog, model, **kwargs):
        dane = [{"nr": i, "koszyk": "01-pomiary.json", "ocena": z} for i, z in enumerate(self.znaki, 1)]
        (katalog / "ocena.json").write_text(json.dumps(dane), encoding="utf-8")


def _ustaw_w_panelu(nazwa, tekst):
    """Zamienia wpis z formularza panelu na wartość w sekcji [ocena] odsiew.toml."""
    from automat.ustawienia_klucze import po_nazwie
    from automat.ustawienia_typy import parsuj

    klucz = po_nazwie()[nazwa]
    return {klucz.sciezka[0]: {klucz.sciezka[1]: parsuj(klucz, [tekst], None)}}


@pytest.mark.parametrize(("nr", "nazwa", "tekst", "przed", "po"), [
    (18, "ocena.waga_kluczowy", "1", 46, 35),
    (18, "ocena.waga_mile_widziany", "3", 46, 35),
    (2, "ocena.wartosc_czesciowo", "0,25", 65, 47),
    (2, "ocena.wartosc_czesciowo", "0.25", 65, 47),
])
@pytest.mark.skip(reason="wersja publiczna: brak ocen wymogów 27 ofert dla profilu autora")
def test_punktacja_z_panelu_zmienia_procent(srodowisko, monkeypatch, nr, nazwa, tekst, przed, po):
    mag, _ = srodowisko
    wymogi, znaki = _probka(nr)
    mag.wiersze[1]["Wymogi"] = wymogi
    assert bieg.uruchom([], brama=BramaProby(znaki))["zapisane"] == 1
    assert zapis.odczytaj(mag.wiersze[1])["procent"] == przed
    kon, dane, _, plik = bieg._konfiguracja(None)
    ustawienia = _ustaw_w_panelu(nazwa, tekst)
    monkeypatch.setattr(bieg, "_konfiguracja", lambda a: (kon, dane, ustawienia, plik))
    mag.wiersze[2] = oferta(2, Wymogi=wymogi, **{"Job Title": "Inna rola", "Company": "Inny pracodawca"})
    assert bieg.uruchom([], brama=BramaProby(znaki))["zapisane"] == 1
    assert zapis.odczytaj(mag.wiersze[2])["procent"] == po
