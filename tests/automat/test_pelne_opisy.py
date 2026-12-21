"""Pełna treść ogłoszenia i strony dociera do odbiorców."""

import io
import json
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pomoc_odsiew import konfiguracja, wiersz
from automat.magazyn_sqlite import MagazynSqlite
from automat.narzedzia import czytaj_strone
from czujka.zapis import zapisz
from odsiew import opisy, tryb_agent, ustawienia as ust, wiersze
from odsiew.oferta_rekord import POLE_OFERTA_POLA, ZNACZNIK_STARY
from odsiew.tryb_pracy import ocen


@pytest.mark.parametrize("etap", ["czujka", "agent"])
def test_pelne_ogloszenie(tmp_path, monkeypatch, etap):
    konfiguracja(katalog=tmp_path)
    zdanie = "This role is fully remote."
    opis = "a" * 14998 + ". " + zdanie + " " + "b" * (4999 - len(zdanie))
    assert len(opis) == 20000 and opis.index(zdanie) == 15000
    oferta = {"id": 1, "Job Description": opis, "Job Title": "Specjalista"}
    if etap == "czujka":
        mag = MagazynSqlite(ust.KON)
        try:
            wynik = SimpleNamespace(wstrzymany=False, portal="test", tabela=625, nowe=[
                {"opis": opis, "tytul": "Specjalista", "url": "https://example.test/1", "job_id": "j1"}
            ])
            assert zapisz(mag, [wynik]) == {"test": 1}
            zapisany = mag.wiersze_odsiewu(625)[0]["Job Description"]
        finally:
            mag.zamknij()
        assert zapisany == opis
    else:
        model = Mock(return_value="{}")
        monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", model)
        tryb_agent.AgentTrybu()(oferta, ocen(oferta, {}))
        assert opis in model.call_args.args[0]


@pytest.mark.parametrize("crawl_url", ["", "https://crawler.example.test/crawl"])
def test_czytnik_pelnej_strony(monkeypatch, crawl_url):
    tresc = "a" * 99999 + "z"
    if crawl_url:
        dane = {"results": [{"success": True, "markdown": {"raw_markdown": tresc}}]}
        odpowiedz = io.BytesIO(json.dumps(dane).encode())
    else:
        odpowiedz = io.BytesIO(f"<html><body><p>{tresc}</p></body></html>".encode())
    odpowiedz.headers = Message()
    odpowiedz.headers["Content-Type"] = "text/html; charset=utf-8"
    monkeypatch.setattr(czytaj_strone.urllib.request, "urlopen", Mock(return_value=odpowiedz))
    assert czytaj_strone.czytaj("https://example.test/1", crawl_url)["markdown"] == tresc


def test_agent_trybu_dostaje_wszystkie_pasujace_fragmenty(tmp_path, monkeypatch):
    konfiguracja(katalog=tmp_path)
    zdania = [f"Fully remote position with international responsibilities in team {nr}." for nr in range(25)]
    opis = "\n".join(zdania)
    oferta = {"id": 1, "Job Description": opis, "Job Title": "Specjalista"}
    model = Mock(return_value="{}")
    monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", model)
    tryb_agent.AgentTrybu()(oferta, ocen(oferta, {}))
    linia = next(l for l in model.call_args.args[0].splitlines() if l.startswith('{"Job URL"'))
    fragmenty_trybu, _ = json.loads(linia)["fragmenty"]
    assert fragmenty_trybu.split(" · ") == zdania


def test_stare_opisy_dociagaja_sie_takze_poza_oknem_cyklu(tmp_path, monkeypatch):
    zrodlo = "https://www.linkedin.com/jobs/view/123449"
    konfiguracja([
        wiersz(1, opis="a" * 8000, url=zrodlo),
        wiersz(2, opis="b" * 12000, url=zrodlo.replace("449", "450")),
        wiersz(3, opis="c" * 8000, url=zrodlo.replace("449", "451")),
        wiersz(4, opis="d" * 8001, url=zrodlo.replace("449", "452")),
    ], katalog=tmp_path)
    mag = MagazynSqlite(ust.KON)
    mag.zapisz_odsiew(625, [{"id": i, POLE_OFERTA_POLA: ZNACZNIK_STARY} for i in range(1, 5)])
    mag.zapisz_odsiew(625, [{"id": 3, "Status aplikacji": "ODRZUCONE"}])
    monkeypatch.setattr(wiersze, "MAG", mag)
    monkeypatch.setattr(wiersze, "NA_SUCHO", False)
    monkeypatch.setattr(wiersze, "TYLKO_ID", {})
    monkeypatch.setattr(wiersze, "SCISLE_ID", False)
    monkeypatch.setattr(wiersze, "ZAREZERWOWANE_DLA_PYTAN", set())
    monkeypatch.setattr(opisy.time, "sleep", Mock())
    opis = "e" * 20000
    html = f'<div class="show-more-less-html__markup">{opis}</div>'
    http = Mock(return_value=html)
    monkeypatch.setattr(opisy.opisy_linkedin.Http, "tekst", http)
    try:
        assert opisy.dociagnij_opisy()["ok"] == 2
        zapisane = {r["id"]: r["Job Description"] for r in mag.wiersze_odsiewu(625)}
        assert zapisane == {1: opis, 2: opis, 4: "d" * 8001}
        assert http.call_count == 2
    finally:
        mag.zamknij()


def test_stare_klucze_sa_pomijane_i_logowane_raz(tmp_path, monkeypatch, capsys):
    from functools import lru_cache

    from odsiew import wycofane_progi

    monkeypatch.setattr(wycofane_progi, "_ostrzez", lru_cache()(wycofane_progi._ostrzez.__wrapped__))
    konfiguracja(katalog=tmp_path, limit_zapisanego_opisu='"wycofany"', limit_desc_do_modelu=1)
    plik = tmp_path / "odsiew.toml"
    with plik.open("a") as strumien:
        strumien.write("\n[progi_portali.linkedin]\nlimit_desc_do_modelu = 1\n")
    ust.wczytaj(str(plik))
    ust.wczytaj(str(plik))
    log = capsys.readouterr().err
    assert log.count("progi.limit_zapisanego_opisu jest wycofany") == 1
    assert log.count("progi.limit_desc_do_modelu jest wycofany") == 1
    assert log.count("progi_portali.linkedin.limit_desc_do_modelu jest wycofany") == 1
    assert ust.DANE["progi_portali"]["linkedin"] == {}
