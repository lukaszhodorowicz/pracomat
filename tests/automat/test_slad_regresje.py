"""Kontrakt danych eksportowanych przez decyzje i transporty etapów 0, 1 i 1b."""
import io
import json
from types import SimpleNamespace

import pytest

from automat import slad, zwiad_api
from czujka import filtry, tytuly
from odsiew import bramki
from odsiew.tryb_pracy import _rozpoznaj


@pytest.mark.parametrize("wywolaj,nazwa,wynik", [
    (lambda: tytuly.powod_tytulu("Designer", {}), "Czujka: filtr tytułu", None),
    (lambda: filtry.powod_odrzucenia("Designer", None, {}, 0, {}), "Czujka: filtr ogłoszenia", None),
    (lambda: tytuly.firma_zablokowana("Studio", []), "Czujka: filtr firmy", None),
    (lambda: bramki.duplikat_wyslanego({}, []), "Odsiew: czy to duplikat wysłanego", None),
    (lambda: bramki.duplikat_wyslanego({"Job Title": "Designer", "Company": "Studio"}, []),
     "Odsiew: czy to duplikat wysłanego", None),
])
def test_decyzja_przepuszczajaca(wywolaj, nazwa, wynik):
    eksport = []
    with slad.bieg("próba", eksportuj=lambda *args: eksport.append(args)), slad.oferta(7, 1, "Firma"):
        assert wywolaj() == wynik
    [wezel] = eksport[0][-1]
    assert wezel.nazwa == nazwa
    assert wezel.wyjscie["wynik"] is wynik
    assert wezel.wyjscie["powód"]


@pytest.mark.parametrize("zdanie,nadpisane,listy", [
    ("Need an office.", {"sygnaly_biurowe": [], "adres_biura": []}, set()),
    ("Need an office.", {"sygnaly_biurowe": ["office"], "adres_biura": ["need an office"]},
     {"sygnaly_biurowe", "adres_biura"}),
    ("Remote", {"etykieta_zdalna": ["remote"], "sygnaly_biurowe": ["remote"],
                "adres_biura": ["remote"]}, {"etykieta_zdalna"}),
])
def test_tabela_uzywa_wzorcow_aktywnych_w_galezi_decyzji(zdanie, nadpisane, listy):
    eksport = []
    with slad.bieg("odsiew", eksportuj=lambda *args: eksport.append(args)), slad.oferta(7, 1, "Firma"):
        _rozpoznaj([zdanie], nadpisane, oczekiwane={"zdalna"})
    [wezel] = eksport[0][-1]
    [wiersz] = wezel.wyjscie["zdania"]
    assert {f["lista"] for f in wiersz["trafione frazy"]} == listy


class _Odpowiedz(io.BytesIO):
    status = 200


@pytest.mark.parametrize("system,adresy", [
    ("ashby", ["posting-api/job-board/", "non-user-graphql"]),
    ("greenhouse", ["questions=true"]),
    ("lever", ["api.lever.co/"]),
    ("workable", ["widget/accounts/"]),
])
def test_zwiad_eksportuje_kazde_zadanie_weryfikacyjne(monkeypatch, system, adresy):
    urls = {
        "ashby": "https://jobs.ashbyhq.com/studio/00000000-0000-0000-0000-000000000001",
        "greenhouse": "https://boards.greenhouse.io/studio/jobs/123",
        "lever": "https://jobs.lever.co/studio/00000000-0000-0000-0000-000000000001",
        "workable": "https://apply.workable.com/studio/j/ABC/",
    }
    monkeypatch.setattr(zwiad_api.urllib.request, "urlopen", lambda *a, **k: _Odpowiedz(b'{"jobs":[]}'))
    eksport = []
    with slad.bieg("odsiew", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 1, "Firma"):
        zwiad_api.zwiad(urls[system])
    assert [w.nazwa for w in eksport[0][-1]] == ["Kanał: żądanie weryfikacyjne ATS"] * len(adresy)
    for w, fragment in zip(eksport[0][-1], adresy):
        assert fragment in w.wejscie["url"]
        assert w.wyjscie == [200, {"jobs": []}]
        if "graphql" in fragment:
            assert w.wejscie["dane"]["operationName"] == "ApiJobPosting"


@pytest.mark.parametrize("zrodlo_modelu", ["json", "diagnostyka", "brak"])
@pytest.mark.parametrize("rodzaj,agent", [("tryb_pracy", True), ("pytania_trybu", True), ("triaz", False)])
def test_codex_eksportuje_rzeczywisty_model_i_tokeny(monkeypatch, tmp_path, rodzaj, agent, zrodlo_modelu):
    from vps import model

    codex = model.model_codex
    monkeypatch.setitem(model.USTAWIENIA, "dostawca", "chatgpt")
    monkeypatch.setattr(codex, "sprawdz_logowanie", lambda: None)
    monkeypatch.setattr(codex, "katalog_logowania", lambda: tmp_path)
    monkeypatch.setattr(codex, "srodowisko", dict)
    # Runner CI nie ma programu `codex`; test sprawdza ślad, nie wyszukiwanie programu.
    monkeypatch.setattr(codex, "sciezka_codex", lambda: "codex")
    diagnostyka = "DEBUG codex_core::session::session: Configuring session: model=gpt-test; provider=OpenAI"
    zdarzenia = [
        {"type": "item.completed", "item": {"type": "agent_message", "text": "odpowiedź"}},
        {"type": "turn.completed", "usage": {"input_tokens": 40, "cached_input_tokens": 30, "output_tokens": 5}},
    ]
    if zrodlo_modelu == "json":
        zdarzenia.insert(0, {"type": "thread.started", "model": "gpt-test"})

    def wykonaj(*args, env, **kwargs):
        assert "codex_core::session::session=debug" in env["RUST_LOG"]
        return SimpleNamespace(
            stdout="\n".join(map(json.dumps, zdarzenia)),
            stderr=diagnostyka if zrodlo_modelu == "diagnostyka" else "",
            returncode=0,
        )

    monkeypatch.setattr(codex.proces_codex, "wykonaj", wykonaj)
    eksport = []
    with slad.bieg("odsiew", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 1, "Firma"):
        if agent:
            wynik = model.uruchom_agenta("zadanie", model="claude-sonnet-4-6", rodzaj=rodzaj)
        else:
            wynik = model.zapytaj_model("system", "treść", model="claude-sonnet-4-6", rodzaj=rodzaj)
    assert wynik == "odpowiedź"
    [brama] = eksport[0][-1]
    assert brama.typ == "span"
    [generacja] = brama.dzieci
    assert generacja.typ == "generation"
    assert generacja.model == ("gpt-test" if zrodlo_modelu != "brak" else None)
    assert generacja.tokeny == {"input": 10, "cache_read_input_tokens": 30, "output": 5, "total": 45}


@pytest.mark.parametrize("system", ["workable", "greenhouse", "lever", "ashby", "recruitee", "peopleforce"])
@pytest.mark.parametrize("scenariusz,powod", [
    ("odmowa", "HTTP 404"), ("pusta", "brak ofert"), ("inna", "tytuł"),
    ("sporna", "potwierdzenia"), ("zgodna", "potwierdzono"),
])
def test_wykaz_ats_eksportuje_adres_i_powod_decyzji(monkeypatch, system, scenariusz, powod):
    from odsiew import zwiad

    skrypt = zwiad.warstwy
    fun = next(f for nazwa, f in skrypt.SYSTEMY if nazwa.lower() == system)
    monkeypatch.setattr(skrypt, "SYSTEMY", [(system, fun)])
    url = "https://example.test/careers/v/1-designer"
    tytul = "Inżynier" if scenariusz == "inna" else "Designer"
    if scenariusz == "inna" and system == "peopleforce":
        url = "https://example.test/careers/v/1-inzynier"
    rekord = dict(title=tytul, text=tytul, url=url, absolute_url=url, hostedUrl=url,
                  jobUrl=url, careers_url=url)
    lista = [] if scenariusz == "pusta" else [rekord]
    tresc = (
        "" if not lista else f'<a href="/careers/v/{url.rsplit("/", 1)[-1]}">'
    ) if system == "peopleforce" else json.dumps(
        lista if system == "lever" else {"jobs": lista, "offers": lista}
    )
    kod = 404 if scenariusz == "odmowa" else 200

    def pobierz(adres):
        return kod, tresc, adres

    def sprawdz(adres, *args, **kwargs):
        return {"adres": adres, "kanal_url": adres if scenariusz == "zgodna" else None,
                "wymaga_potwierdzenia": scenariusz == "sporna"}

    monkeypatch.setattr(skrypt, "pobierz", pobierz)
    monkeypatch.setattr(skrypt, "sprawdz_link", sprawdz)
    monkeypatch.setattr(skrypt, "zgadnij_domene", lambda *a: ([], []))
    eksport = []
    with slad.bieg("odsiew", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 1, "Studio"):
        skrypt.zwiad("Studio", "Designer")
    [warstwy] = eksport[0][-1]
    [wezel] = [w for w in warstwy.dzieci if w.nazwa == f"Kanał: lista ofert {system}"]
    assert wezel.wyjscie["adres"].startswith("https://")
    assert powod in wezel.wyjscie["powód"]


@pytest.mark.parametrize("kod", [0, 404, 200])
def test_warstwy_odkrywania_podaja_powod_dla_sprawdzonego_adresu(monkeypatch, kod):
    from odsiew import zwiad

    skrypt = zwiad.warstwy
    monkeypatch.setattr(skrypt, "pobierz", lambda url: (kod, "<html></html>" if kod == 200 else "", url))
    monkeypatch.setattr(skrypt, "kod", lambda url: (kod, url))
    eksport = []
    adres = "https://studio.test"
    with slad.bieg("odsiew", eksportuj=lambda *a: eksport.append(a)), slad.oferta(7, 1, "Studio"):
        skrypt.z_mapy(adres)
        skrypt.linki_ats(adres)
        skrypt.zgadnij_domene("Studio", "")
    mapa, linki, domena = eksport[0][-1]
    assert mapa.wyjscie["próby"][0]["adres"] == f"{adres}/sitemap.xml"
    assert mapa.wyjscie["próby"][0]["powód"]
    assert linki.wyjscie["adres"] == adres
    assert linki.wyjscie["powód"]
    assert all(w["adres"] and w["powód"] for w in domena.wyjscie["próby"])
    assert domena.wyjscie["próby"]
