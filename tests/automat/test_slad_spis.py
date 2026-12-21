"""Spis węzłów sprawdzany przez wykonanie kroków i eksport do pamięci."""
from contextlib import contextmanager
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

from automat import slad


@contextmanager
def eksport(etap, oczekiwane):
    zachowane = []

    def nazwy(wezly):
        for w in wezly:
            yield w.nazwa
            yield from nazwy(w.dzieci)

    with slad.bieg(etap, eksportuj=lambda *args: zachowane.append(args)), slad.oferta(7, 1, "Studio"):
        yield
    [(_, _, _, wezly)] = zachowane
    assert set(oczekiwane) <= set(nazwy(wezly))


def test_spis_czujki():
    from czujka import filtry, slad_etapu, tytuly
    from czujka.zrodla import linkedin, linkedin_parser

    lista = [
        "Czujka: pobranie strony ogłoszenia", "Czujka: parser strony ogłoszenia", "Czujka: wiersz oferty",
        "Czujka: filtr ogłoszenia", "Czujka: filtr tytułu", "Czujka: filtr firmy", "Czujka: zapis do bazy ofert",
    ]
    url = "https://example.test/1"
    karta = dict(tytul="Designer", firma="Studio", job_id="1", job_url=url, miejsce="", data="", widelki="")
    magazyn = Mock()
    magazyn.wiersze_odsiewu.return_value = [{"Job ID": "1", "Job URL": url, "id": 1}]
    with eksport("czujka", lista):
        html = slad_etapu.strona(lambda _: "<html><p>Design products.</p></html>", url)
        opis = linkedin_parser.parsuj_oferte(html)
        wiersz = linkedin.wiersz(karta, opis)
        filtry.powod_odrzucenia("Designer", None, {}, 0, {})
        tytuly.powod_tytulu("Designer", {})
        tytuly.firma_zablokowana("Studio", [])
        slad_etapu.zapis(magazyn, 7, [wiersz])


def test_spis_trybu_i_weryfikacji_cytatu(monkeypatch):
    from automat.narzedzia import czytaj_strone
    from odsiew import slad_etapu, tryb_pracy, tryb_zapis
    from odsiew.tryb_agent import AgentTrybu
    from odsiew import ustawienia as ust

    url = "https://example.test/1"
    tekst = "Work entirely remotely."
    oferta = {"id": 1, "Job Description": "Design products.", "Job URL": url}
    monkeypatch.setattr(ust, "KANDYDAT", {})
    monkeypatch.setattr(ust, "WZORCE", {})
    monkeypatch.setattr(ust, "WZORCE_PORTALI", {})
    agent = AgentTrybu()
    agent.tytuly_ofert = frozenset()
    monkeypatch.setitem(ust.brama_modelu.USTAWIENIA, "limit_agentow_3b", 10)
    monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", lambda *a, **k:
                        '{"tryby":["zdalna"],"pewnosc":"wysoka","cytat":"Work entirely remotely.",'
                        '"zrodlo":"https://example.test/1"}')
    monkeypatch.setattr(czytaj_strone, "pobierz", lambda _: f"<p>{tekst}</p>")
    monkeypatch.setattr(ust, "OPISY", {})
    lista = [
        "Odsiew: czarna lista pracodawców", "Odsiew: próg długości opisu", "Tryb pracy: ocena oferty",
        "Tryb pracy: reguły zdań, potem agent", "Tryb pracy: reguły zdań → wynik oferty",
        "Tryb pracy: opis podzielony na zdania", "Tryb pracy: tabela zdań", "Agent trybu pracy",
        "Tryb pracy: kod sprawdza odpowiedź agenta", "Pobranie strony do sprawdzenia cytatu",
        "Czytnik strony dla agenta trybu", "Czytnik stron (Crawl4AI albo zwykłe pobranie)",
        "Część strony dla tej roli", "Czy cytat agenta jest w pobranej stronie",
        "Tryb pracy: przygotowanie zapisu", "Tryb pracy: dopuszczenie do triażu",
    ]
    with eksport("odsiew", lista):
        slad_etapu.czarna_lista(oferta, [])
        slad_etapu._opis_powyzej_progu(oferta)
        wynik = tryb_zapis.ocen_wiersz(oferta, agent)
        assert wynik["werdykt"] == tryb_pracy.PASUJE
        tryb_zapis.wpis(oferta, wynik)
        assert tryb_zapis.gotowa_do_triazu(oferta, "")


def test_spis_oceny_i_zwiadu(monkeypatch):
    from odsiew import przebieg, ustawienia as ust, zwiad

    oferta = {"id": 1, "company": "Studio", "title": "Designer", "desc": "Design products."}
    monkeypatch.setattr(zwiad, "warstwy", None)
    monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", lambda *a, **k: '{"ats":"próba"}')
    zapytaj = Mock(side_effect=AssertionError("odsiew nie woła modelu oceny wstępnej"))
    monkeypatch.setattr(ust.brama_modelu, "zapytaj_model", zapytaj)
    lista = [
        "Odsiew: kryteria i szukanie kanału", "Szukanie kanału", "Szukanie kanału agentem",
    ]
    with eksport("odsiew", lista):
        wpis, kanal = przebieg.ocen_kandydata(oferta, {}, "KANDYDAT", "rola")
        assert kanal == "próba"
        assert "Ocena wstępna" not in wpis


def test_spis_warstw_zwiadu(monkeypatch):
    from odsiew import zwiad

    skrypt = zwiad.warstwy

    class Odpowiedz(io.BytesIO):
        status = 200

    def otworz(req, **kw):
        odp = Odpowiedz(b"{}")
        odp.url = req.full_url
        return odp

    monkeypatch.setattr(skrypt.urllib.request, "urlopen", otworz)
    lista = [
        "Kanał: warstwy bez modelu", "Kanał: lista ofert workable", "Kanał: lista ofert greenhouse",
        "Kanał: lista ofert lever", "Kanał: lista ofert ashby", "Kanał: lista ofert recruitee",
        "Kanał: lista ofert peopleforce", "Kanał: domena firmy", "Kanał: mapa strony", "Kanał: linki ze strony",
        "Kanał: sprawdzenie adresu", "Kanał: kod HTTP adresu", "Kanał: pobranie adresu",
    ]
    with eksport("odsiew", lista):
        skrypt.zwiad("Studio", "Designer")
        skrypt.z_mapy("https://example.test")
        skrypt.linki_ats("https://example.test")
        skrypt.sprawdz_link("https://example.test/1", "Studio", "Designer")


def test_spis_pytan_o_tryb(monkeypatch, tmp_path):
    from automat import przelicz_pytania_trybu as pytania
    from odsiew import tryb_pracy

    oferta = {"id": 1}
    ocena = {"werdykt": tryb_pracy.NIE_PASUJE, "cytat": "On-site only."}
    aplikacja = {"tab": 7, "wiersz": 1, "zmieniono": "dziś"}
    otwarte = [{"pytanie": "Jaki jest tryb pracy?"}]
    magazyn = Mock()
    magazyn.zapisz_odsiew.return_value = 0
    stan = SimpleNamespace(aplikacja=lambda *a: aplikacja, przejdz=Mock())
    monkeypatch.setattr(pytania, "_pytania", lambda _: (otwarte, otwarte))
    monkeypatch.setattr(pytania.roz, "zapisz", Mock())
    lista = [
        "Pytania o tryb: treść pytania", "Pytania o tryb: odpowiedź",
        "Pytania o tryb: zapis ponownego sprawdzenia", "Pytania o tryb: zapis pytania i stanu",
    ]
    with eksport("pytania o tryb", lista):
        pytania._zapisz_sprawdzenie(tmp_path, otwarte, otwarte)
        wpis = pytania._wpis_po_ocenie(oferta, ocena, {})
        assert pytania._zastosuj(magazyn, stan, aplikacja, tmp_path, wpis, ocena)

def test_spis_dostawcow_i_narzedzi(monkeypatch):
    from odsiew.ustawienia import brama_modelu
    import model_funkcje

    api, zgodny, mcp = brama_modelu.model_api, brama_modelu.model_zgodny, brama_modelu.model_mcp
    odpowiedz = {"model": "claude-test", "usage": {"input_tokens": 10, "cache_read_input_tokens": 30}}
    monkeypatch.setattr(api.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(odpowiedz).encode()))
    monkeypatch.setattr(zgodny, "_json", lambda *a, **k: {
        "choices": [{"finish_reason": "stop", "message": {"content": "OK"}}],
    })
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout='{"result":"dane strony"}'))
    lista = [
        "Anthropic: wywołanie modelu", "API zgodne z OpenAI: wywołanie modelu",
        "Wywołanie narzędzia", "Narzędzie MCP",
    ]
    with eksport("odsiew", lista):
        api._wyslij("klucz testowy", {"system": "Instrukcja"}, 5)
        zgodny._tura("openai", "klucz testowy", "gpt-test", {"messages": []}, 5, "test", "")
        model_funkcje._wykonaj(lambda nazwa, argumenty: argumenty, "czytaj", {"url": "https://example.test"})
        mcp.wywolaj({"command": "python3", "args": []}, "tools/call", {"name": "czytaj"}, {}, 5)


def test_spis_modelu_odczytu_pol(monkeypatch):
    from odsiew.model_pol import klient

    odpowiedz = {"content": '{"work_mode": "zdalna"}', "timings": {"prompt_n": 3, "cache_n": 40}}

    class Odpowiedz(io.BytesIO):
        status = 200

    monkeypatch.setattr(klient, "ustawienia", lambda sciezka=None: {"adres": "http://127.0.0.1:8904", "limit_czasu_s": 5})
    monkeypatch.setattr(klient, "build_opener", lambda *a: SimpleNamespace(
        open=lambda *a, **k: Odpowiedz(json.dumps(odpowiedz).encode())))
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(7, 1, "Studio"):
        klient.rozgrzej("przedrostek")
        klient.zapytaj("pełny tekst zapytania")
    [(_, _, _, wezly)] = zachowane
    assert [w.nazwa for w in wezly] == ["Odsiew: model lokalny: odczyt pól"] * 2
    assert all(w.typ == "generation" for w in wezly)
    assert wezly[1].wejscie["tekst"] == "pełny tekst zapytania"
    assert wezly[1].wyjscie["odpowiedz"] == odpowiedz["content"]
    assert wezly[1].wyjscie["timings"] == odpowiedz["timings"] and "sekundy" in wezly[1].wyjscie


def test_spis_kroku_modelu_kryteria_otwarte(monkeypatch):
    from odsiew import model_krok, skrypt_zapis, ustawienia as ust
    from odsiew.model_pol import klient
    from odsiew.skrypt_ocena import NIE_WIEM, ocena

    odpowiedz = {"content": '{"obszar_roli": "marketing automation, CRM, martech"}', "completion_probabilities": [], "timings": {"prompt_n": 3}}

    class Odpowiedz(io.BytesIO):
        status = 200

    monkeypatch.setattr(klient, "ustawienia", lambda sciezka=None: {"adres": "http://127.0.0.1:8904", "limit_czasu_s": 5})
    monkeypatch.setattr(klient, "build_opener", lambda *a: SimpleNamespace(
        open=lambda *a, **k: Odpowiedz(json.dumps(odpowiedz).encode())))
    monkeypatch.setattr(ust, "DANE", {})
    monkeypatch.setattr(ust, "KANDYDAT", {"preferencje": {"tryb_pracy": ["zdalna"]}})

    wiersz = {
        "id": 1, "Company": "Studio", "Job Title": "Specialist", "Job Description": "Praca w zespole produktu.",
        skrypt_zapis.POLE: json.dumps({"status": "w grze", "odsiew": [ocena("stanowisko", NIE_WIEM, "brak", krok=7)]}),
    }
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)):
        model_krok.krok_modelu([wiersz], ust, tab=7)
    [(_, _, _, wezly)] = zachowane
    nazwy = [w.nazwa for w in wezly]
    assert "Odsiew: model lokalny: odczyt pól" in nazwy
    assert "Odsiew: model lokalny: kryteria otwarte" in nazwy
    [wezel] = [w for w in wezly if w.nazwa == "Odsiew: model lokalny: kryteria otwarte"]
    assert wezel.wejscie["kryteria_otwarte"] == ["stanowisko"]
    assert "ustawienia" in wezel.wejscie
    assert wezel.wyjscie["wynik_kroku"] == "przechodzi"
    assert len(wezel.wyjscie["oceny"]) == 1


def test_spis_przebiegu_tabeli(monkeypatch):
    from odsiew import przebieg, ustawienia as ust

    oferty = [{"id": i, "Company": "Studio"} for i in (1, 2, 3)]
    monkeypatch.setattr(przebieg, "pobierz_pule", lambda tab: oferty)
    monkeypatch.setattr(przebieg, "ogranicz", lambda tab, pula: pula)
    monkeypatch.setattr(przebieg, "duplikat_wyslanego", lambda r, _: 12 if r["id"] == 1 else None)
    monkeypatch.setattr(przebieg, "czarna_lista", lambda r, _: ("Studio", "powód") if r["id"] == 2 else None)
    monkeypatch.setattr(ust, "DANE", {})
    monkeypatch.setattr(ust, "PROG_OPISU", 20)
    bieg = przebieg.Bieg()
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)):
        przebieg.tabela(7, bieg)
    assert [sesja for sesja, *_ in zachowane] == ["7/1", "7/2", "7/3"]
    for oferta, wpis, (_, _, _, wezly) in zip(oferty, bieg.patches[7], zachowane):
        [wezel] = [w for w in wezly if w.nazwa == "Odsiew: przebieg tabeli"]
        assert wezel.wejscie == {"tabela": 7, "oferta": oferta}
        assert wezel.wyjscie["wpis"] == wpis
    assert any(w.nazwa == "Odsiew skryptem: długość opisu" for w in zachowane[2][3])


def test_spis_oferty_w_jednym_formacie():
    from odsiew.oferta_format import ujednolic

    wiersz = {"tab": 7, "id": 1, "tytul": "Designer", "firma": "Studio", "lokalizacja": "", "zrodlo": "czujka:justjoin",
              "url": "https://example.test/1"}
    surowe = {"jobposting": {"title": "Designer", "description": "<p>Design &amp; build.</p>"}}
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(7, 1, "Studio"):
        ujednolic(wiersz, "Strona", surowe)
    [(_, _, _, [wezel])] = zachowane
    assert wezel.nazwa == "Oferta: jeden format pól"
    assert wezel.wejscie == {"surowe": surowe}
    assert wezel.wyjscie["opis"] == "Design & build." and wezel.wyjscie["oferta"] == "7/1"
    [czysc] = wezel.dzieci
    assert czysc.nazwa == "Oferta: oczyszczenie z HTML"
    assert czysc.wejscie == {"opis surowy": "<p>Design &amp; build.</p>", "znaków": 26}
    assert czysc.wyjscie == {"opis czysty": "Design & build.", "znaków": 15, "znaczników w surowym": 2}


def test_spis_pobrania_danych_ogloszenia():
    from odsiew import oferta_pobranie

    wiersz = {"tab": 7, "id": 1, "tytul": "Designer", "firma": "Studio", "zrodlo": "czujka:jobicy",
              "url": "https://jobicy.com/jobs/1", "opis": "Stary opis"}
    blok = {"@type": "JobPosting", "title": "Designer", "description": "<p>Design.</p>"}
    strona = f'<script type="application/ld+json">{json.dumps(blok)}</script>'
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(7, 1, "Studio"):
        oferta_pobranie.pobierz(wiersz, strona=lambda url: strona)
        oferta_pobranie.pobierz(wiersz, strona=lambda url: None)
    [(_, _, _, [udane, nieudane])] = zachowane
    assert udane.nazwa == nieudane.nazwa == "Oferta: pobranie danych ogłoszenia"
    assert udane.wejscie == {"adres": "https://jobicy.com/jobs/1", "źródło": "jobicy"}
    assert udane.wyjscie == {"metoda": "Strona (tylko blok JobPosting schema.org)", "znaków strony": len(strona),
                             "surowe dane": {"jobposting": blok}, "błąd": None}
    assert udane.poziom == "" and nieudane.poziom == "WARNING" and not nieudane.blad
    assert nieudane.wyjscie["błąd"] == "ValueError: strona nie pobrana"
    assert nieudane.wyjscie["metoda"] == "Baza cv-match (pobranie nieudane: ValueError: strona nie pobrana)"


def test_spis_adresow_oferty():
    from odsiew.oferta_adresy_pola import pola_adresow

    rekord = {"opis": "Aplikuj: https://jobs.lever.co/studio/1", "firma": "Studio", "zrodlo": "justjoin"}
    with eksport("odsiew", ["Oferta: adresy www w danych", "Oferta: pola adresów"]):
        pola, _ = pola_adresow(rekord, {"jobposting": {"hiringOrganization": {"sameAs": "https://studio.test"}}})
    assert pola["strona_firmy"] == "https://studio.test"


def test_spis_oceny_wymogow(tmp_path):
    from odsiew import ocena_wymogow

    kat_koszykow = tmp_path / "koszyki"
    kat_koszykow.mkdir()
    (kat_koszykow / "01-analityka.json").write_text('{"koszyk": "Analityka", "zdania": {"1": "SQL"}}', encoding="utf-8")
    surowy = json.dumps([{"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"}], ensure_ascii=False)

    class Brama:
        def uruchom_agenta(self, zadanie, narzedzia="", **kw):
            (kw["katalog"] / "ocena.json").write_text(surowy, encoding="utf-8")
            return "ok"

    zachowane = []
    with slad.bieg("ocena_wymogow", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(7, 1, "Studio"):
        ocena_wymogow.ocen(
            [{"typ": "kluczowy", "tekst": "Znajomość SQL"}],
            [{"plik": "01-analityka.json", "opis": "Pomiar i SQL."}],
            kat_koszykow,
            "claude-sonnet-5-5",
            brama=Brama(),
        )
    [(_, _, etap, [wezel])] = zachowane
    assert etap == "ocena_wymogow"
    assert wezel.nazwa == "Odsiew: ocena dopasowania wymogów"
    assert "polecenie" in wezel.wejscie and "01-analityka.json" in wezel.wejscie["polecenie"]
    assert wezel.wyjscie["wynik_plik"] == surowy
    assert wezel.wyjscie["procent"] == 100
    assert "powod" in wezel.wyjscie


def test_spis_krokow_odsiewu_skryptem(monkeypatch):
    from odsiew import skrypt_tabela, ustawienia as ust

    monkeypatch.setattr(ust, "DANE", {})
    monkeypatch.setattr(ust, "DANE_CZUJKI", {})
    monkeypatch.setattr(ust, "KANDYDAT", {})
    monkeypatch.setattr(ust, "PROG_OPISU", 20)
    oferta = {"id": 1, "Company": "Studio", "Job Description": "Tworzenie makiet i analiza ankiet."}
    lista = [
        "Odsiew skryptem: długość opisu", "Odsiew skryptem: tryb pracy", "Odsiew skryptem: miasto",
        "Odsiew skryptem: kraj zamieszkania", "Odsiew skryptem: język", "Odsiew skryptem: forma umowy",
        "Odsiew skryptem: pensja", "Odsiew skryptem: stanowisko",
    ]
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *args: zachowane.append(args)):
        skrypt_tabela.ocen_pule(7, [oferta])
    [(sesja, _, _, wezly)] = zachowane
    assert sesja == "7/1"
    assert [w.nazwa for w in wezly if w.nazwa.startswith("Odsiew skryptem: ")] == lista


def test_spis_wymogow(monkeypatch):
    from odsiew import wymogi_uruchom
    from odsiew.model_pol import klient
    from test_wymogi_uruchom import Magazyn

    monkeypatch.setattr(klient, "ustawienia", lambda _: {"adres": "http://127.0.0.1:8904", "limit_czasu_s": 2400})
    monkeypatch.setattr(klient, "parametry_serwera", lambda _: ("test", 32768))
    monkeypatch.setattr(klient, "licz_tokeny", lambda *_: 100)
    monkeypatch.setattr(klient, "generuj", lambda *a, **k: {"content": '{"required_qualifications":[]}'})
    monkeypatch.setattr(wymogi_uruchom.bezpiecznik, "sprawdz", lambda _: "")
    with eksport("wymogi", ["Wymogi i pola (NuExtract3 test)"]):
        assert wymogi_uruchom.bieg(Magazyn(), [7], potok={}, limit=1)[0] == "ok"
