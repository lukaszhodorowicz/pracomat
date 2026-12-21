"""Obserwacje po odsiewie eksportowane bez sieci."""
from types import SimpleNamespace

import pytest

from automat import (
    kanal_zrodla, kroki_bramki, kroki_kanal, ocena_z_wymogow, potok, przebieg_wysylki,
    rozstrzygniecia, serwer_strony, slad, slad_etapy, stan, stan_odpowiedzi, strona,
    strona_baza_pytania, teczka, weryfikacja, wybor, wybor_trybu,
)


SPIS_FUNKCJI_DECYZJI = (
    wybor._kanal,
    wybor._dubel,
    wybor.wybierz,
    wybor_trybu.zatrzymaj,
    serwer_strony.obsluz_klik,
    strona_baza_pytania.obsluz,
    stan_odpowiedzi.obsluz_post,
    potok.Potok.przetworz,
    potok.Potok._krok,
    potok.Potok._zakoncz,
    kroki_bramki.Narzedzia.zwiad_kanalu,
    kroki_bramki.Narzedzia.sprawdz_link_kanalu,
    kroki_kanal._adres,
    kroki_kanal._wynik_adresu,
    kroki_kanal._zapisz_kanal,
    kroki_kanal._bez_linku,
    kanal_zrodla._research,
    kanal_zrodla._kandydat,
    kanal_zrodla.odkryj,
    kanal_zrodla._wynik_kandydatow,
    kanal_zrodla.ponow_po_researchu,
    ocena_z_wymogow.bramka,
    weryfikacja.runda,
    weryfikacja._filtr,
    rozstrzygniecia.utworz,
    rozstrzygniecia.odpowiedz,
    teczka.Pytania.dodaj,
    teczka.do_wysylki,
    przebieg_wysylki.Przebieg.uruchom,
)


@pytest.mark.parametrize("funkcja", SPIS_FUNKCJI_DECYZJI)
def test_spis_funkcji_decyzji_ma_sledzenie(funkcja):
    assert hasattr(funkcja, "__wrapped__") or hasattr(funkcja, "__slad__"), f"{funkcja} bez dekoratora śladu"


@pytest.mark.parametrize("nazwa,funkcja", potok.KROKI_ZWIADU + potok.KROKI_CV)
def test_kazdy_krok_ma_wezel(nazwa, funkcja, tmp_path, monkeypatch):
    eksport = []
    k = SimpleNamespace(oferta={"tab": 7, "id": 3}, kat=tmp_path, dane={"a": 1})
    runner = potok.Potok({"modele": {}}, None, None, None, None)
    monkeypatch.setattr(potok.sk, "rozpocznij", lambda *a, **kw: "krok")
    monkeypatch.setattr(potok.sk, "zakoncz", lambda *a, **kw: None)
    monkeypatch.setattr(potok.sk, "prog", lambda kon: 1)

    def wykonaj(kontekst):
        kontekst.dane["a"] = 2
        (kontekst.kat / "wynik.md").write_text("Wynik", encoding="utf-8")

    assert getattr(__import__(funkcja.__module__, fromlist=[funkcja.__name__]), funkcja.__name__) is funkcja
    with slad.bieg("Potok", eksportuj=lambda *args: eksport.append(args)), slad.oferta(7, 3):
        runner._krok(k, "bieg", nazwa, wykonaj)

    sesja, _, _, (wezel,) = eksport[0]
    assert sesja == "7/3"
    assert wezel.nazwa == f"Potok: {nazwa}"
    assert wezel.wejscie["dane_biegu"] == {"a": 1}
    assert wezel.wyjscie["dane_biegu"]["a"] == {"przed": 1, "po": 2}
    assert wezel.wyjscie["pliki"]["wynik.md"]["po"] == "Wynik"


@pytest.mark.parametrize("funkcja,args,kwargs", [
    (wybor._kanal, ({"kanal_url": ""}, {}, ["brak_adresu"]), {}),
    (wybor._dubel, (dict(job_id="", url="", firma="Studio", tytul="Projektant"), set(), [], set()), {}),
    (kanal_zrodla._kandydat, ({"adres": "https://example.org"}, "Studio", "Projektant"), {"zapisany": ""}),
    (ocena_z_wymogow.bramka, (SimpleNamespace(kon={"potok": {"prog_oceny": 70}}, dane={}), 82, "", []), {}),
])
def test_decyzja_eksportuje_wejscie_i_powod(funkcja, args, kwargs):
    eksport = []
    with slad.bieg("próba", eksportuj=lambda *args: eksport.append(args)), slad.oferta(7, 3):
        funkcja(*args, **kwargs)
    (w,) = eksport[0][3]
    assert w.wejscie
    assert w.wyjscie["powód"]


def _wezly(wezly):
    for w in wezly:
        yield w
        yield from _wezly(w.dzieci)


def test_zrodla_kanalu_i_pytanie_o_sprzecznosc(tmp_path, monkeypatch):
    from automat import kroki_formularz

    url = "https://example.test/rola"
    inny = "https://example.org/rola"
    k = SimpleNamespace(
        kat=tmp_path, stan=None, dane={}, kon={"potok": {}, "kraj": "Polska"},
        oferta={"tab": 7, "id": 3, "url": url, "firma": "Studio", "tytul": "Projektant", "kanal_url": url},
        narzedzia=SimpleNamespace(
            sprawdz_link_kanalu=lambda url, firma, tytul: dict(adres=url, kanal_url=url, firma=firma),
            zwiad_kanalu=lambda firma, tytul, url: {},
        ),
    )
    k.pytania = teczka.Pytania(tmp_path)
    monkeypatch.setattr(kroki_kanal, "_platny", lambda *a: None)
    monkeypatch.setattr(kroki_kanal, "krok_kanal", lambda k: k.dane.update(kanal_url=inny))
    monkeypatch.setattr(kroki_formularz, "krok_formularz", lambda k: None)
    eksport = []
    with slad.bieg("Potok", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 3):
        assert kroki_kanal._adres(k) == url
        (tmp_path / "research-firmy.md").write_text(f"Pracodawca: Inne Studio\n{inny}", encoding="utf-8")
        wynik = kanal_zrodla.odkryj(k, "", tylko_research=True)
        assert wynik["kandydaci"]
        k.oferta["kanal_url"] = ""
        k.dane["kanal_url"] = url
        k.dane["brak_linku_wysylki"] = {"powod": "brak"}
        kanal_zrodla.ponow_po_researchu(k)
        rozstrzygniecia.utworz(
            id="k-1", krok="kanal", dokument="ogłoszenie", sporna_rzecz=inny,
            z_czym_sie_kloci={"cytat_strony": "Inne Studio"},
            odpowiedzi=rozstrzygniecia.odpowiedzi_dla_deklaracji(),
        )
        teczka.do_wysylki(tmp_path, "ashby (Studio)", url, "CV.pdf", None)
    wezly = list(_wezly(eksport[0][3]))
    assert {
        "Kanał: adres z oferty", "Kanał: decyzja o adresie",
        "Kanał: odkrywanie źródeł", "Kanał: odczyt researchu", "Kanał: kandydat",
        "Kanał: ocena źródła kandydata", "Kanał: zestawienie kandydatów",
        "Kanał: ponowienie po researchu", "Pytanie do właściciela: rozstrzygnięcie",
        "Wyjście: adres wysyłki",
    } <= {w.nazwa for w in wezly}
    assert [w.wejscie["tylko_research"] for w in wezly if w.nazwa == "Kanał: odkrywanie źródeł"] == [False, True, True]
    ponowienie = next(w for w in wezly if w.nazwa == "Kanał: ponowienie po researchu")
    assert ponowienie.wyjscie["dane_biegu"]["kanal_url"] == {"przed": url, "po": inny}
    oceny = [w.wyjscie for w in wezly if w.nazwa == "Kanał: ocena źródła kandydata"]
    assert any(o["powód"] and o["adres"] == inny for o in oceny)
    pytanie = next(w.wyjscie for w in wezly if w.nazwa == "Pytanie do właściciela: rozstrzygnięcie")
    assert pytanie["krok"] == "kanal" and len(pytanie["odpowiedzi"]) >= 2
    wyjscie = next(w.wyjscie for w in wezly if w.nazwa == "Wyjście: adres wysyłki")
    assert wyjscie["kanal_url"] == url


def test_polecenia_formularza_w_generacji(monkeypatch):
    from automat import narzedzia_agenta, slad_podproces

    eksport = []
    monkeypatch.setenv(narzedzia_agenta.ZMIENNA, "/bieg.json")
    monkeypatch.setattr(narzedzia_agenta, "Bieg", lambda _: SimpleNamespace(
        dziennik=lambda *a: None, safari=SimpleNamespace(js=lambda _: {"tekst": "Pełny opis " * 120})
    ))
    with slad.bieg("Wysyłka", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 3):
        with slad.obserwacja("Agent"), slad_podproces.odbierz({}) as env:
            monkeypatch.setenv("CVM_SLAD_STRON", env["CVM_SLAD_STRON"])
            with slad.obserwacja("Model", typ="generation"):
                assert narzedzia_agenta.main(["tekst"]) == 0
                assert narzedzia_agenta.main(["klik"]) == 3
    (agent,) = eksport[0][3]
    (model,) = agent.dzieci
    tekst, odmowa = model.dzieci
    assert tekst.typ == odmowa.typ == "tool"
    assert tekst.wejscie["polecenie"] == "tekst"
    assert "Pełny opis " * 120 in tekst.wyjscie
    assert odmowa.wejscie["polecenie"] == "klik"
    assert "brak selektora" in odmowa.wyjscie["odmowa"]


def test_weryfikacja_zachowuje_wezly_z_watkow(tmp_path, monkeypatch):
    from contextlib import nullcontext

    @slad.wezel("Model filtra", typ="generation")
    def agent(nazwa, *a, **kw):
        return "Uwaga techniczna.\nWERDYKT: OK BEZ ZMIAN", {}

    eksport = []
    k = SimpleNamespace(
        kat=tmp_path, narzedzia=SimpleNamespace(repo=tmp_path), limit=lambda _: 10,
        kon={"potok": {"filtry_rownolegle": 2}, "sciezki": {}},
        brama=SimpleNamespace(agent=agent, BladModelu=RuntimeError),
    )
    monkeypatch.setattr(weryfikacja.fu, "wlaczony", lambda *a: True)
    monkeypatch.setattr(weryfikacja.fu, "zapisz_koszt", lambda *a: None)
    monkeypatch.setattr(weryfikacja.fu, "model_filtra", lambda *a: "model")
    monkeypatch.setattr(weryfikacja, "licz", lambda *a: None)
    monkeypatch.setattr(weryfikacja, "etap", lambda *a: nullcontext())
    monkeypatch.setattr(weryfikacja, "katalog_danych", lambda k: tmp_path)
    monkeypatch.setattr(weryfikacja, "_zadanie", lambda *a: "Sprawdź dokument")
    monkeypatch.setattr(weryfikacja, "uprawnienia", lambda *a: SimpleNamespace(narzedzia="", dozwolone=()))

    with slad.bieg("Potok", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 3):
        assert len(weryfikacja.runda(k, 1, ["fakty", "styl"], [])) == 2

    (runda,) = eksport[0][3]
    assert {w.wejscie["nazwa"] for w in runda.dzieci} == {"fakty", "styl"}
    for w in runda.dzieci:
        assert w.nazwa == "Weryfikacja: filtr"
        assert w.wyjscie["werdykt"] == "OK"
        assert "Uwaga techniczna" in w.wyjscie["uwagi"]
        assert w.dzieci[0].typ == "generation"


@pytest.mark.parametrize("akcja,oczekiwany", [("napisz", "WYBRANA"), ("odrzuc", "ODRZUCONA")])
def test_klik_i_kolejka_maja_sesje_oferty(akcja, oczekiwany, tmp_path, monkeypatch):
    from pomoc import DZIS, kon, oferta
    from pomoc_serwer import AtrapaMagazynu

    ustawienia = kon(1, sciezki={"wyniki": str(tmp_path)})
    monkeypatch.setattr(serwer_strony.potok_w_tle, "uruchom", lambda *a: True)
    eksport = []
    stan_ofert = stan.Stan(":memory:")
    o = oferta(id=1)
    pola = {"tab": str(o["tab"]), "wiersz": "1", "akcja": akcja,
            "znacznik": strona.znacznik(ustawienia["strona.token"]), "seria": "1"}
    try:
        with slad.bieg("próba", eksportuj=lambda *a: eksport.append(a)):
            wynik = wybor.wybierz([o], [], [], ustawienia, dzis=DZIS)
            stan_ofert.zapisz_bieg(wynik)
            kod, _ = serwer_strony.obsluz_klik(ustawienia, AtrapaMagazynu(), stan_ofert, pola, DZIS)
        assert kod == 303
    finally:
        stan_ofert.zamknij()

    sesja, _, _, wezly = eksport[0]
    assert sesja == f'{o["tab"]}/1'
    po_nazwie = {w.nazwa: w for w in wezly}
    assert po_nazwie["Wybór: kolejka dnia"].wyjscie["pozycja"] == 1
    w = po_nazwie[f"Panel: {akcja}"]
    assert w.wejscie["pola"]["akcja"] == akcja
    assert "znacznik" not in w.wejscie["pola"]
    assert w.wyjscie["stan"]["stan"]["po"] == oczekiwany


def test_slad_wysylki_czyta_langfuse_z_automat_toml(tmp_path, monkeypatch):
    konfig = tmp_path / "automat.toml"
    konfig.write_text('[langfuse]\nadres = "https://lf.test"\nklucz_publiczny = "pk"\nklucz_tajny = "sk"\n', encoding="utf-8")
    wywolania = []
    monkeypatch.setattr(slad, "bieg", lambda etap, *, plik=None, ustawienia=None, eksportuj=None: wywolania.append((etap, plik, ustawienia)))
    kon_mac = SimpleNamespace(dane={}, katalog=tmp_path)
    slad_etapy.bieg(kon_mac, "Wysyłka")
    assert wywolania == [("Wysyłka", konfig, None)]
