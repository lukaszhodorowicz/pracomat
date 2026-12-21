"""Cykl z fałszywym Codexem, który zwraca limit konta z terminem: jedno wywołanie, „czeka na limit”, koniec cyklu.

Ocena idzie przez prawdziwą bramę modelu (`zapytaj_model` → `model_codex`), a fałszywy Codex działa w procesie testu.
Następny cykl przed terminem nie woła dostawcy, cykl po terminie (zegar limitu przesunięty) ocenia czekające oferty.
"""

from __future__ import annotations

import json
import subprocess
import sys
from types import SimpleNamespace

import pomoc
from test_cykl_rownolegly import SterowanyZegar, _atrapy_modeli, _oferta_czujki, _przygotuj_srodowisko
from test_limit_konta import KOMUNIKAT, TERAZ, TERMIN, ZDANIE

sys.path.insert(0, str(pomoc.KORZEN / "vps"))

from automat import bezpiecznik, cykl, cykl_rownolegly, konfiguracja, limit_konta  # noqa: E402
from automat.magazyn import Magazyn  # noqa: E402
from czujka.oferta import Wynik  # noqa: E402
from odsiew import dopasowanie_magazyn, koszty, tryb_pracodawcy  # noqa: E402

import model  # noqa: E402
import model_codex as mc  # noqa: E402


def _cykl(kon, kat, tmp_path, pliki, atrapy, czujka):
    automat_toml, czujka_toml, odsiew_toml = pliki
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml), na_sucho=False, portal=[])
    bieg = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    bieg.tmp = tmp_path
    try:
        return cykl_rownolegly.uruchom(bieg, ustawienia=cykl_rownolegly.UstawieniaBiegu(czujka_fn=czujka, **atrapy))
    finally:
        bieg.baza.zamknij()


def _procenty(kon):
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        return [dopasowanie_magazyn.odczytaj(w) for w in magazyn.wiersze_odsiewu(625)]
    finally:
        magazyn.zamknij()


def test_limit_konta_w_cyklu_jedno_wywolanie_czeka_na_limit_i_nastepny_cykl_po_terminie(tmp_path, monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    monkeypatch.setattr(tryb_pracodawcy, "odczytaj_dla_kanalu", lambda *a, **kw: None)
    monkeypatch.setattr(bezpiecznik, "obciazenie", lambda: 0)
    monkeypatch.setattr(bezpiecznik, "wolna_pamiec_mb", lambda: 10000)
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    (kat / "modele.toml").write_text(
        '[model]\ndostawca = "chatgpt"\nmodel = "default"\npula_ofert = 1\n\n'
        '[model_pol]\nadres = "http://127.0.0.1:1"\nlimit_czasu_s = 5\n',
        encoding="utf-8",
    )
    kon = konfiguracja.wczytaj(str(automat_toml))
    monkeypatch.setenv(limit_konta.ZMIENNA, str(kon["sciezki.stan_db"]))

    program = tmp_path / "atrapa-codex"
    program.write_text("", encoding="utf-8")
    dom = tmp_path / "logowanie"
    dom.mkdir()
    (dom / "auth.json").write_text(json.dumps({"tokens": {"account_id": "konto-a"}}), encoding="utf-8")
    monkeypatch.setenv("CODEX_BIN", str(program))
    monkeypatch.setenv("CV_MATCH_CODEX_HOME", str(dom))
    monkeypatch.setattr(mc, "_pauza", lambda _s: None)
    zegar_limitu = SimpleNamespace(t=TERAZ)
    monkeypatch.setattr(limit_konta, "zegar", lambda: zegar_limitu.t)
    monkeypatch.setattr(limit_konta, "spij", lambda s: setattr(zegar_limitu, "t", zegar_limitu.t + s))
    dostawca = SimpleNamespace(wywolania=0, limit=True)

    def wykonaj(cmd, *, timeout, input=None, **_kw):
        if cmd[1:3] == ["login", "status"]:
            return subprocess.CompletedProcess(cmd, 0, "", "Logged in using ChatGPT")
        dostawca.wywolania += 1
        if dostawca.limit:
            zdarzenia = [{"type": "error", "message": KOMUNIKAT}, {"type": "turn.failed", "error": {"message": KOMUNIKAT}}]
            return subprocess.CompletedProcess(cmd, 1, "\n".join(map(json.dumps, zdarzenia)), "")
        zdarzenia = [{"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}, {"type": "turn.completed", "usage": {}}]
        return subprocess.CompletedProcess(cmd, 0, "\n".join(map(json.dumps, zdarzenia)), "")

    monkeypatch.setattr(mc.proces_codex, "wykonaj", wykonaj)

    stan, atrapy = _atrapy_modeli(SterowanyZegar(0))
    ocen_atrapa = atrapy["ocen_wymogi"]

    def ocen_przez_codex(wymogi, koszyki, katalog, model_oceny, **kw):
        model.zapytaj_model("Oceń wymogi.", json.dumps(wymogi, ensure_ascii=False), rodzaj="ocena")
        return ocen_atrapa(wymogi, koszyki, katalog, model_oceny, **kw)

    atrapy["ocen_wymogi"] = ocen_przez_codex
    oferty = [_oferta_czujki("himalayas", f"limit-{i}", "Senior AI Product Manager", f"Firma Przykładowa {i}") for i in range(3)]

    def czujka(sesja, *_):
        wynik = Wynik("himalayas", tabela=625, pobrane=len(oferty), oferty=oferty)
        sesja.zapisz_porcje(wynik, oferty)
        return [wynik], 0

    def bez_nowych(sesja, *_):
        return [Wynik("himalayas", tabela=625, pobrane=0, oferty=[])], 0

    pliki = (automat_toml, czujka_toml, odsiew_toml)

    wyniki = _cykl(kon, kat, tmp_path, pliki, atrapy, czujka)
    assert dostawca.wywolania == 1, "do terminu dostawca dostał więcej niż jedno wywołanie"
    assert wyniki["ocena"][0] == limit_konta.STATUS, wyniki
    assert ZDANIE in wyniki["ocena"][2]
    assert limit_konta.termin("chatgpt") == TERMIN
    assert all(w is None for w in _procenty(kon)), "oferty mają czekać na ocenę"

    zegar_limitu.t = TERAZ + 3600
    limit_konta.wyczysc_pamiec()  # następny cykl z harmonogramu to nowy proces: termin tylko w stan.db
    wyniki = _cykl(kon, kat, tmp_path, pliki, atrapy, bez_nowych)
    assert dostawca.wywolania == 1, "cykl przed terminem zapytał dostawcę"
    assert wyniki["ocena"][0] == limit_konta.STATUS, wyniki
    assert all(w is None for w in _procenty(kon))

    zegar_limitu.t = TERMIN + 60
    dostawca.limit = False
    wyniki = _cykl(kon, kat, tmp_path, pliki, atrapy, bez_nowych)
    assert wyniki["ocena"][0] == "ok", wyniki
    oceny = _procenty(kon)
    assert len(oceny) == 3 and all(w and w["stan"] == "ok" for w in oceny), oceny
    assert dostawca.wywolania >= 2
