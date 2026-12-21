"""Proces odsiewu bierze ustawienia LinkedIna z czujka.toml wybranego przez cykl (przegląd 0f3bd9e cv-match-246, punkt 2).

`zapytan_naraz`, `przerwa_po_odmowie_s` i `odmow_pod_rzad` ustawione w panelu działają w każdym procesie odsiewu cyklu
po kolei (zwykły odsiew, same opisy, ponowienie po pytaniach o tryb), także gdy cykl dostał inny plik przez `--czujka`
albo `sciezki.czujka`, i bez zmiennych środowiskowych. Testy wołają funkcje w procesie testu; sieć i usypianie są atrapami.
"""

from __future__ import annotations

import contextlib
import io
import json

import pytest

from automat import cykl, przelicz_pytania_trybu
from odsiew import opisy_linkedin, uruchom as odsiew_uruchom, ustawienia as ust, wiersze
from test_pula_linkedin_odsiew import _cykl, magazyn, przerwy, siec  # noqa: F401 — fikstury atrapy sieci i magazynu

ZMIENNE = ("CV_CZUJKA_CONFIG", "CV_MATCH_ODSIEW", "CV_MATCH_CONFIG")


@pytest.fixture(autouse=True)
def bez_zmiennych(monkeypatch):
    for z in ZMIENNE:
        monkeypatch.delenv(z, raising=False)


def _czujka(katalog, naraz=2, przerwa=11, odmow=4, posrednik=""):
    katalog.mkdir(parents=True, exist_ok=True)
    plik = katalog / "czujka.toml"
    plik.write_text(
        f'[portale.linkedin]\nzapytan_naraz = {naraz}\nprzerwa_po_odmowie_s = {przerwa}\nodmow_pod_rzad = {odmow}\n'
        f'posrednik = "{posrednik}"\n',
        encoding="utf-8",
    )
    return plik


@pytest.mark.parametrize("droga", ["odsiew", "same opisy", "pytania o tryb"])
def test_cykl_po_kolei_przekazuje_odsiewowi_swoj_plik_czujki(tmp_path, monkeypatch, droga):
    _, c = _cykl(tmp_path)
    c.tmp = tmp_path
    c.czujka_toml = _czujka(tmp_path / "inny")  # np. `--czujka` albo `sciezki.czujka` spoza katalogu automat.toml
    wywolania = []

    def podproces(arg):
        if arg[0] == "odsiew.uruchom":
            wywolania.append(arg[arg.index("--czujka") + 1])
        if arg[0] == "automat.przelicz_pytania_trybu":
            with open(arg[arg.index("--wynik-json") + 1], "w", encoding="utf-8") as f:
                json.dump({"przed": 1, "zamkniete": 1, "zostaje": 0, "do_triazu": {"625": [1]}}, f)
        return 0

    monkeypatch.setattr(cykl, "podproces", podproces)
    monkeypatch.setattr(cykl, "pula_do_triazu", lambda _kon, _h: {625: {1}} if droga == "odsiew" else {})
    monkeypatch.setattr(cykl, "pula_ponowien", lambda *_: {})
    monkeypatch.setattr(cykl, "pula_pustego_triazu", lambda *_: {})
    monkeypatch.setattr(cykl, "sa_dawniej_uciete_opisy", lambda _kon: True)
    monkeypatch.setattr(cykl.logowanie_chatgpt, "wylogowany", lambda _d: False)
    if droga == "pytania o tryb":
        przelicz_pytania_trybu.krok_cyklu(c, podproces)
    else:
        c.odsiew()
    assert wywolania == [str(c.czujka_toml.absolute())]


@pytest.mark.parametrize("skad", ["--czujka", "sciezki.czujka konta"])
def test_odsiew_uruchom_uzywa_ustawien_z_tego_pliku(tmp_path, magazyn, siec, przerwy, skad):  # noqa: F811
    """Ustawienia 2/11/4: cztery próby i trzy przerwy po 11 s zamiast domyślnych 20 prób po 3 s."""
    from czujka.http import Blokada

    magazyn("nowa").zamknij()
    wiersze.MAG = None
    plik = _czujka(tmp_path / "inny")
    arg = ["--config", str(tmp_path / "odsiew.toml"), "--tylko-opisy", "--linkedin-json", str(tmp_path / "linkedin.json")]
    if skad == "--czujka":
        arg += ["--czujka", str(plik)]
        wczytaj = ust.wczytaj
    else:  # konto wskazuje plik: `ust.wczytaj` z automat.toml ustawia go w `CZUJKA_TOML`
        stare_wczytaj = ust.wczytaj

        def wczytaj(*a, **kw):
            stare_wczytaj(*a, **kw)
            ust.CZUJKA_TOML = plik

    siec.odpowiedzi = [Blokada("HTTP 429") for _ in range(30)]
    with pytest.MonkeyPatch.context() as mp, contextlib.redirect_stdout(io.StringIO()):
        mp.setattr(ust, "wczytaj", wczytaj)
        odsiew_uruchom.main(arg)
    assert len(siec.adresy) == 4
    assert przerwy == [11.0] * 3


def test_wczytanie_konta_wskazuje_plik_czujki_z_ustawien(tmp_path):
    _, c = _cykl(tmp_path)
    ust.wczytaj(str(c.odsiew_toml), sciezka_automatu=str(c.a.config))
    from automat import ustawienia_schemat

    assert ust.CZUJKA_TOML == ustawienia_schemat.sciezki_plikow(c.kon)["C"]


def test_dociagacz_cyklu_rownoleglego_bierze_posrednika_z_pliku_cyklu(tmp_path):
    plik = _czujka(tmp_path, posrednik="http://127.0.0.1:3128")
    d = opisy_linkedin.Dociagacz(czujka=plik)
    assert (d.pula.naraz, d.pula.przerwa_po_odmowie_s, d.pula.odmow_pod_rzad) == (2, 11, 4)
    assert d.http.posrednik == "http://127.0.0.1:3128"
    assert opisy_linkedin.Dociagacz().pula.naraz == 5  # bez pliku i zmiennych: wartości domyślne
