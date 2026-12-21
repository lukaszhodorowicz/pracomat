"""Logowanie do konta Claude z panelu (`automat/logowanie_claude.py`) na atrapie `claude setup-token`.

Logika (link, kod, token, odmowa, limit czasu, instalacja) idzie na terminalu w pamięci. Jeden test uruchamia mały
program w prawdziwym pseudoterminalu, bo tematem jest właśnie rozmowa z programem wymagającym terminala.
"""

import os
import stat
import subprocess
from types import SimpleNamespace

import pytest
import atrapa_claude as ac

from automat import logowanie_claude as lc

import model_cli  # noqa: E402 — katalog bramy modelu trafia na ścieżkę przy imporcie pakietu automat


@pytest.fixture
def dom(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for zmienna in ("CLAUDE_BIN", "CLAUDE_CODE_OAUTH_TOKEN", "ODSIEW_CLAUDE_TOKEN_PLIK"):
        monkeypatch.delenv(zmienna, raising=False)
    return tmp_path


def test_link_wychodzi_czysty_mimo_sekwencji_sterujacych_i_kawalkow():
    logowanie = lc.Logowanie(ac.AtrapaTerminala())
    assert logowanie.link() == ac.LINK


def test_dobry_kod_daje_token_a_program_dostaje_kod_z_enterem():
    terminal = ac.AtrapaTerminala()
    logowanie = lc.Logowanie(terminal)
    logowanie.link()
    assert logowanie.wymien(f"  {ac.KOD}\n") == ac.TOKEN
    assert terminal.wpisane == [ac.KOD + "\r"]


def test_zly_kod_to_zdanie_o_odrzuceniu_bez_tokenu():
    logowanie = lc.Logowanie(ac.AtrapaTerminala())
    logowanie.link()
    with pytest.raises(lc.BladLogowania, match="odrzucił kod"):
        logowanie.wymien("zly-kod-9999#innyStan")


@pytest.mark.parametrize("kod", ["", "krótki", "ze spacją w środku kodu ale za mało znaków ascii ąę"])
def test_tekst_ktory_nie_jest_kodem_nie_trafia_do_programu(kod):
    terminal = ac.AtrapaTerminala()
    logowanie = lc.Logowanie(terminal)
    logowanie.link()
    with pytest.raises(lc.BladLogowania, match="nie wygląda na kod"):
        logowanie.wymien(kod)
    assert terminal.wpisane == []


def test_program_ktory_konczy_bez_linku_to_blad_a_nie_zawieszenie():
    terminal = ac.AtrapaTerminala(powitanie="Welcome\r\n")
    terminal._koniec = True
    with pytest.raises(lc.BladLogowania, match="bez wyniku"):
        lc.Logowanie(terminal).link()


def test_milczacy_program_konczy_sie_po_limicie_na_zegarze_testu():
    czas = iter(range(0, 10_000, 10))
    with pytest.raises(lc.BladLogowania, match="nie odpowiedział"):
        lc.Logowanie(ac.AtrapaTerminala(powitanie=""), zegar=lambda: next(czas)).link()


def test_token_laduje_w_pliku_0600_i_czyta_go_brama_modelu(dom):
    plik = lc.zapisz_token(ac.TOKEN)
    assert plik == dom / ".config" / "cv-match" / "claude-token"
    assert stat.S_IMODE(plik.stat().st_mode) == 0o600
    assert stat.S_IMODE(plik.parent.stat().st_mode) == 0o700
    assert model_cli._srodowisko_cli()["CLAUDE_CODE_OAUTH_TOKEN"] == ac.TOKEN
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in lc.srodowisko()  # nowe logowanie nie dziedziczy starego tokenu


def test_bez_pliku_tokenu_brama_nie_ustawia_zmiennej(dom):
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in model_cli._srodowisko_cli()


@pytest.mark.parametrize("katalog", [".local/bin", ".npm-global/bin", ".nvm/versions/node/v22.1.0/bin", ".claude/local"])
def test_program_jest_znajdowany_poza_path(dom, monkeypatch, katalog):
    monkeypatch.setenv("PATH", str(dom / "pusty"))
    program = dom / katalog / "claude"
    program.parent.mkdir(parents=True)
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    assert model_cli.znajdz_program("claude", dom) == ""  # plik bez prawa wykonania to nie program
    program.chmod(0o755)
    assert model_cli.znajdz_program("claude", dom) == str(program)


def test_instalacja_idzie_oficjalnym_instalatorem(dom):
    wywolania = []

    def uruchom(polecenie, **opcje):
        wywolania.append((polecenie, opcje.get("input")))
        return SimpleNamespace(returncode=0)

    program = lc.zainstaluj(pobierz=lambda adres: b"#!/bin/bash\n", uruchom=uruchom, znajdz_fn=lambda: "/dom/.local/bin/claude")
    assert program == "/dom/.local/bin/claude"
    assert wywolania == [(["bash", "-s"], b"#!/bin/bash\n")]


def test_gdy_instalator_zawiedzie_instalacja_probuje_npm():
    wywolania, stan = [], {"jest": False}

    def uruchom(polecenie, **opcje):
        wywolania.append(polecenie)
        stan["jest"] = polecenie[0] == "npm"
        return SimpleNamespace(returncode=0 if polecenie[0] == "npm" else 1)

    program = lc.zainstaluj(
        pobierz=lambda adres: b"", uruchom=uruchom, znajdz_fn=lambda: "/x/claude" if stan["jest"] else "", ktory=lambda n: f"/usr/bin/{n}"
    )
    assert program == "/x/claude"
    assert wywolania == [["bash", "-s"], ["npm", "install", "-g", lc.PACZKA_NPM]]


def test_nieudana_instalacja_to_zdanie_z_przyczyna():
    def pobierz(adres):
        raise OSError("brak sieci")

    with pytest.raises(lc.BladLogowania, match="Nie udało się zainstalować"):
        lc.zainstaluj(pobierz=pobierz, uruchom=subprocess.run, znajdz_fn=lambda: "", ktory=lambda n: None)


def test_rozpocznij_bez_programu_mowi_o_braku_programu(dom, monkeypatch):
    monkeypatch.setattr(lc, "znajdz", lambda: "")
    with pytest.raises(lc.BladLogowania, match="Nie znalazłem programu Claude"):
        lc.rozpocznij()


def test_rozpocznij_uruchamia_setup_token_w_terminalu(dom):
    logowanie = lc.rozpocznij("/dom/.local/bin/claude", terminal=ac.AtrapaTerminala)
    assert logowanie._t.polecenie == ["/dom/.local/bin/claude", "setup-token"]
    assert logowanie._t.env["BROWSER"] == "true"  # program nie otwiera przeglądarki na komputerze panelu


@pytest.mark.skipif(os.name != "posix", reason="pseudoterminal jest na Macu i Linuksie")
def test_prawdziwy_pseudoterminal_od_linku_do_tokenu(dom):
    program = dom / "claude"
    program.write_text(ac.PROGRAM, encoding="utf-8")
    program.chmod(0o755)
    logowanie = lc.rozpocznij(str(program))
    try:
        assert logowanie.link() == ac.LINK
        assert logowanie.wymien(ac.KOD) == ac.TOKEN
    finally:
        logowanie.zakoncz()
