"""Limit konta modelu: termin z komunikatu dostawcy, brama bez wywołań do terminu, Pisz CV i zdanie panelu.

Fałszywy Codex działa w procesie testu (podmiana `model_codex_proces.wykonaj`), zegar limitu jest podmieniony,
więc nic nie czeka na prawdziwy czas i nie startuje żaden proces.
"""

from __future__ import annotations

import datetime
import json
import locale
import subprocess
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import pomoc

sys.path.insert(0, str(pomoc.KORZEN / "vps"))

from automat import cykl_pula_modelu, limit_konta, odswiez_trasy  # noqa: E402
from automat.cykl_pula_modelu import opoznienie  # noqa: E402

import model  # noqa: E402
import model_codex as mc  # noqa: E402
import model_ustawienia as mu  # noqa: E402

KOMUNIKAT = (
    "You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
    "https://chatgpt.com/settings/usage to purchase more credits or try again at Dec 23rd, 2026 8:25 PM."
)
TERAZ = datetime.datetime(2026, 12, 19, 12, 9).timestamp()
TERMIN = datetime.datetime(2026, 12, 23, 20, 25).timestamp()
ZDANIE = "ChatGPT jest niedostępny do 23.12 20:25 (limit konta). Oceny i CV czekają."


@contextmanager
def _lc_time(nazwa):
    stary = locale.setlocale(locale.LC_TIME)
    for wariant in (nazwa, nazwa.replace("UTF-8", "utf8"), nazwa.split(".")[0]):
        try:
            locale.setlocale(locale.LC_TIME, wariant)
            break
        except locale.Error:
            continue
    else:
        pytest.skip(f"brak ustawień języka {nazwa} na tym komputerze (zastępczo: test z polskim strptime niżej)")
    try:
        yield
    finally:
        locale.setlocale(locale.LC_TIME, stary)


@pytest.mark.parametrize("jezyk", ["pl_PL.UTF-8", "en_US.UTF-8", "C"])
@pytest.mark.parametrize("tekst", [KOMUNIKAT, KOMUNIKAT.replace(", 2026", "")], ids=["z_rokiem", "bez_roku"])
def test_termin_z_komunikatu_codex_bez_zaleznosci_od_jezyka_systemu(jezyk, tekst):
    with _lc_time(jezyk):
        assert TERAZ + opoznienie(None, tekst, teraz=TERAZ) == TERMIN


def test_termin_nie_korzysta_z_nazw_miesiecy_jezyka_systemu(monkeypatch):
    """Na polskim systemie `strptime("%b %p")` nie zna „Dec” ani „PM”; odczyt terminu nie może od tego zależeć."""

    class PolskiDatetime(datetime.datetime):
        @classmethod
        def strptime(cls, tekst, wzor):
            raise ValueError(f"time data {tekst!r} does not match format {wzor!r}")

    monkeypatch.setattr(cykl_pula_modelu, "datetime", PolskiDatetime)
    assert TERAZ + opoznienie(None, KOMUNIKAT, teraz=TERAZ) == TERMIN


@pytest.mark.parametrize(("dzien", "przyrostek"), [(1, "st"), (2, "nd"), (3, "rd"), (4, "th"), (22, "nd"), (23, "")])
def test_termin_z_przyrostkami_dnia(dzien, przyrostek):
    tekst = f"try again at Dec {dzien}{przyrostek}, 2027 9:05 AM."
    oczekiwany = datetime.datetime(2027, 12, dzien, 9, 5).timestamp()
    assert TERAZ + opoznienie(None, tekst, teraz=TERAZ) == oczekiwany


def test_termin_bez_roku_z_poczatku_roku_dotyczy_nastepnego_roku():
    assert TERAZ + opoznienie(None, "try again at Jan 2nd 12:30 AM", teraz=TERAZ) == datetime.datetime(2027, 1, 2, 0, 30).timestamp()


@pytest.mark.parametrize("tekst", ["try again at Foo 23rd, 2026 8:25 PM", "try again at Feb 31st, 2027 8:25 PM", "try again later"])
def test_nieczytelny_termin_zostaje_przy_60_sekundach(tekst):
    assert opoznienie(None, tekst, teraz=TERAZ) == 60


@pytest.fixture
def codex(tmp_path, monkeypatch):
    """Fałszywy Codex w procesie testu: login status przechodzi, `exec` zwraca limit konta albo odpowiedź."""
    program = tmp_path / "atrapa-codex"
    program.write_text("", encoding="utf-8")
    dom = tmp_path / "logowanie"
    dom.mkdir()
    (dom / "auth.json").write_text(json.dumps({"tokens": {"account_id": "konto-a"}}), encoding="utf-8")
    monkeypatch.setenv("CODEX_BIN", str(program))
    monkeypatch.setenv("CV_MATCH_CODEX_HOME", str(dom))
    monkeypatch.setenv(limit_konta.ZMIENNA, str(tmp_path / "stan" / "stan.db"))
    for k, v in mu.DOMYSLNE.items():
        monkeypatch.setitem(mu.USTAWIENIA, k, v)
    monkeypatch.setitem(mu.USTAWIENIA, "dostawca", "chatgpt")
    monkeypatch.setattr(mc, "_pauza", lambda _s: None)
    zegar = SimpleNamespace(t=TERAZ)
    monkeypatch.setattr(limit_konta, "zegar", lambda: zegar.t)
    monkeypatch.setattr(limit_konta, "spij", lambda s: setattr(zegar, "t", zegar.t + s))
    stan = SimpleNamespace(exec=0, limit=True, zegar=zegar, dom=dom, odpowiedz='{"ok": true}')

    def wykonaj(cmd, *, timeout, input=None, **_kw):
        if cmd[1:3] == ["login", "status"]:
            return subprocess.CompletedProcess(cmd, 0, "", "Logged in using ChatGPT")
        stan.exec += 1
        if stan.limit:
            zdarzenia = [{"type": "error", "message": KOMUNIKAT}, {"type": "turn.failed", "error": {"message": KOMUNIKAT}}]
            kod = 1
        else:
            zdarzenia = [{"type": "item.completed", "item": {"type": "agent_message", "text": stan.odpowiedz}},
                         {"type": "turn.completed", "usage": {}}]
            kod = 0
        return subprocess.CompletedProcess(cmd, kod, "\n".join(json.dumps(z) for z in zdarzenia), "")

    monkeypatch.setattr(mc.proces_codex, "wykonaj", wykonaj)
    return stan


def test_poza_cyklem_do_terminu_jedno_wywolanie_codex(codex):
    with pytest.raises(model.BladModelu):
        model.zapytaj_model("System.", "Treść.", rodzaj="inne")
    assert codex.exec == 1
    assert limit_konta.termin("chatgpt") == TERMIN
    for _ in range(5):
        with pytest.raises(limit_konta.CzekaNaLimit) as e:
            model.zapytaj_model("System.", "Treść.", rodzaj="inne")
        assert str(e.value) == ZDANIE
    assert codex.exec == 1, "brama przepuściła wywołanie przed terminem"
    codex.zegar.t = TERMIN + 1
    codex.limit = False
    assert model.zapytaj_model("System.", "Treść.", rodzaj="inne") == '{"ok": true}'
    assert codex.exec == 2


def test_termin_w_stan_db_obowiazuje_nowy_proces_a_zmiana_konta_lub_dostawcy_go_znosi(codex, monkeypatch):
    limit_konta.zapisz(TERMIN - TERAZ, "chatgpt")
    limit_konta.wyczysc_pamiec()  # następny proces zna termin tylko z bazy
    with pytest.raises(limit_konta.CzekaNaLimit):
        model.zapytaj_model("System.", "Treść.", rodzaj="inne")
    assert codex.exec == 0
    (codex.dom / "auth.json").write_text(json.dumps({"tokens": {"account_id": "konto-b"}}), encoding="utf-8")
    codex.limit = False
    assert model.zapytaj_model("System.", "Treść.", rodzaj="inne") == '{"ok": true}'
    assert codex.exec == 1
    (codex.dom / "auth.json").write_text(json.dumps({"tokens": {"account_id": "konto-a"}}), encoding="utf-8")
    assert limit_konta.termin("chatgpt") == TERMIN
    monkeypatch.setitem(mu.USTAWIENIA, "dostawca", "claude-cli")
    assert limit_konta.termin() is None


def test_nieczytelny_termin_bez_wywolan_czesciej_niz_co_60_sekund(codex):
    codex_tekst = "You've hit your usage limit. Try again later."
    limit_konta.zapisz(opoznienie(None, codex_tekst, teraz=TERAZ), "chatgpt")
    codex.limit = False
    assert model.zapytaj_model("System.", "Treść.", rodzaj="inne") == '{"ok": true}'
    assert codex.exec == 1
    assert codex.zegar.t >= TERAZ + 60, "wywołanie przed upływem 60 s od odmowy"


def test_pula_cyklu_nie_czeka_do_dalekiego_terminu_tylko_konczy_odmowa(codex):
    pula = cykl_pula_modelu.PulaModelu(3, horyzont=900)
    token = limit_konta.ustaw_czekanie(900)
    try:
        limit_konta.zacznij_krok()
        with pytest.raises(limit_konta.CzekaNaLimit):
            pula.oferta(lambda: cykl_pula_modelu.wywolaj(model.zapytaj_model, "System.", "Treść.", rodzaj="ocena"))
        status, kod, uwagi = limit_konta.wynik_kroku("blad", 1, "błąd")
    finally:
        limit_konta.reset_czekania(token)
    assert codex.exec == 1
    assert (status, kod) == (limit_konta.STATUS, 0)
    assert uwagi.startswith(ZDANIE)


def test_pisz_cv_przed_terminem_nie_pyta_modelu_a_oferta_czeka(codex, tmp_path, monkeypatch):
    import pomoc_ustawienia as pu
    from automat import potok, stan as st, uruchom_potok
    from automat.brama import Brama

    kon = _kon(tmp_path)
    stan = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    try:
        oferta = {"tab": 625, "id": 77, "firma": "Firma Przykładowa", "tytul": "AI Lead", "url": "https://example.com/job/77"}
        stan.przejdz(625, 77, st.WYBRANA, "test", "start", oferta)
        p = potok.Potok(kon, pu.AtrapaMagazynu(), stan, Brama(kon, model=model), narzedzia=None)

        def krok_z_modelem(k):
            k.model = "gpt-6.1-sol"
            k.brama.zapytaj("kanal", "System.", "Treść.", k.model, 30)

        monkeypatch.setattr(potok, "KROKI_ZWIADU", (("kanal", krok_z_modelem),))
        monkeypatch.setattr("automat.bezpiecznik.wolna_pamiec_mb", lambda: 5000)
        monkeypatch.setattr("automat.bezpiecznik.obciazenie", lambda: 1.0)
        assert p.przetworz(625, 77) == "czeka"
        assert codex.exec == 1
        assert stan.stan_wiersza(625, 77) == st.CV_W_TOKU
        assert stan.aplikacja(625, 77)["powod"] == limit_konta.POWOD
        stan.przejdz(625, 78, st.WYBRANA, "test", "start")
        assert p.przetworz(625, 78) == "czeka"
        assert stan.stan_wiersza(625, 78) == st.WYBRANA
        assert codex.exec == 1
        a = SimpleNamespace(na_sucho=False)
        assert uruchom_potok.potok(a, kon, pu.AtrapaMagazynu(), stan) == 0
        assert codex.exec == 1
    finally:
        stan.zamknij()


def _kon(tmp_path):
    import shutil

    from automat import konfiguracja

    kat = tmp_path / "inst"
    kat.mkdir(exist_ok=True)
    (kat / "modele.toml").write_text('[model]\ndostawca = "chatgpt"\nmodel = "default"\n', encoding="utf-8")
    (kat / "automat.toml").write_text(
        f'poziom = 1\n[sciezki]\ndane = "{pomoc.KORZEN / "dane" / "przyklad"}"\nwyniki = "{kat}/wyniki"\n'
        f'stan_db = "{tmp_path}/stan/stan.db"\n[strona]\nbind = "127.0.0.1"\nport = 8898\n'
        f'token = "wylosowany-token-0123456789abcd"\n[sqlite]\nplik = "{kat}/oferty.db"\ntabele = [625]\n',
        encoding="utf-8",
    )
    shutil.copy(pomoc.KORZEN / "config" / "przyklad" / "systemy.toml", kat / "systemy.toml")
    return konfiguracja.wczytaj(str(kat / "automat.toml"))


def test_panel_pokazuje_zdanie_do_terminu_i_chowa_je_po_terminie(codex, tmp_path, monkeypatch):
    from automat import dzis_ekran, limit_konta_panel, stan as st, strona_dziennik
    from automat.strona_widok import Widok

    kon = _kon(tmp_path)
    monkeypatch.delenv(limit_konta.ZMIENNA)  # panel czyta bazę z konfiguracji, nie ze zmiennej procesu
    w = SimpleNamespace(kon=kon)
    assert ZDANIE not in odswiez_trasy.fragment(w, ["limit-konta"])["html"]
    monkeypatch.setenv(limit_konta.ZMIENNA, kon["sciezki.stan_db"])
    limit_konta.zapisz(TERMIN - TERAZ, "chatgpt")
    limit_konta.wyczysc_pamiec()
    monkeypatch.delenv(limit_konta.ZMIENNA)
    dane = odswiez_trasy.fragment(w, ["limit-konta"])
    assert ZDANIE in dane["html"] and dane["dalej"] is True
    stan = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    try:
        widok = Widok(kon, stan, "zn", True)
        for html in (dzis_ekran.strona(widok), strona_dziennik.strona_dziennik(widok)):
            assert f'data-odswiez="{limit_konta_panel.ADRES}"' in html
            assert ZDANIE in html
        codex.zegar.t = TERMIN + 1
        dane = odswiez_trasy.fragment(w, ["limit-konta"])
        assert ZDANIE not in dane["html"] and dane["dalej"] is True
        assert ZDANIE not in dzis_ekran.strona(widok)
    finally:
        stan.zamknij()
