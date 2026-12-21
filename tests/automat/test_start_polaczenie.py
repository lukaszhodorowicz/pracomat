"""„Połącz” z kroku 3 kreatora (`automat/start_polaczenie.py`): od instalacji programu do próbnej odpowiedzi, na atrapach.

Praca biegnie w procesie testu; prawdziwy wątek ma tylko test czekania na kod, a jego etapy sygnalizują zdarzenia.
"""

import contextlib
import io
import threading
from types import SimpleNamespace

import pytest
import atrapa_claude as ac
import pomoc_ustawienia as pu
import tomllib

from automat import agent_ai_test, instaluj, konfiguracja
from automat import logowanie_claude as lc
from automat import start_polaczenie as sp
from automat import start_stan as ss

DZIALA = agent_ai_test.Wynik("dziala", "Działa. Abonament Claude, model domyślny konta, odpowiedź po 2 s.")
LOGOWANIE = agent_ai_test.Wynik("logowanie", agent_ai_test.BRAK_LOGOWANIA)
BLAD = agent_ai_test.Wynik("blad", "Połączenie nie działa. Komunikat dostawcy: przerwa techniczna")


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for zmienna in pu.ZMIENNE:
        monkeypatch.delenv(zmienna, raising=False)
    with contextlib.redirect_stdout(io.StringIO()):
        instaluj.main(["--katalog-config", str(tmp_path / "config"), "--bez-serwera", "--port", "0"])
    kon = konfiguracja.wczytaj(str(tmp_path / "config" / "automat.toml"))
    sp._PRACE.clear()
    return SimpleNamespace(kon=kon, token=kon["strona.token"], aktywna=True)


def dostawca(w) -> str:
    return tomllib.loads((w.kon.katalog / "modele.toml").read_text(encoding="utf-8"))["model"]["dostawca"]


class Proby:
    """Kolejne wyniki próbnej odpowiedzi; zapamiętuje, o którego dostawcę pytano."""

    def __init__(self, *wyniki):
        self.wyniki, self.pytania = list(wyniki), []

    def __call__(self, kon, nadpisz=None):
        self.pytania.append(nadpisz["dostawca"])
        return self.wyniki.pop(0)


def zaleznosci(proby, **inne) -> sp.Zaleznosci:
    podstawa = {
        "znajdz_claude": lambda: "/dom/.local/bin/claude", "codex_jest": lambda: True, "codex_zalogowany": lambda: True,
        "zapisz_token": lambda token: pytest.fail("token nie powinien być zapisywany"), "spij": lambda s: None,
    }
    return sp.Zaleznosci(proba=proby, **{**podstawa, **inne})


def test_zalogowane_konto_claude_laczy_sie_od_razu_i_zalicza_droge(w):
    proby = Proby(DZIALA)
    assert sp.rozpocznij(w, "claude-cli", zaleznosci(proby), w_tle=False)
    praca = sp.stan(w.kon)
    assert (praca.faza, praca.opis) == ("polaczone", DZIALA.zdanie)
    assert proby.pytania == ["claude-cli"]
    assert sp.polaczony(w.kon, "claude-cli") and not sp.polaczony(w.kon, "api")


def test_brak_programu_claude_uruchamia_instalacje_przed_proba(w):
    kolejnosc = []
    z = zaleznosci(
        lambda kon, nadpisz=None: kolejnosc.append("proba") or DZIALA,
        znajdz_claude=lambda: "", zainstaluj_claude=lambda: kolejnosc.append("instalacja"),
    )
    sp.rozpocznij(w, "claude-cli", z, w_tle=False)
    assert kolejnosc == ["instalacja", "proba"]
    assert sp.stan(w.kon).faza == "polaczone"


def test_nieudana_instalacja_konczy_sie_zdaniem_i_nie_zalicza_drogi(w):
    def instalacja():
        raise lc.BladLogowania("Nie udało się zainstalować programu Claude (brak sieci).")

    sp.rozpocznij(w, "claude-cli", zaleznosci(Proby(), znajdz_claude=lambda: "", zainstaluj_claude=instalacja), w_tle=False)
    praca = sp.stan(w.kon)
    assert praca.faza == "blad" and "brak sieci" in praca.opis
    assert not sp.polaczony(w.kon, "claude-cli")


def test_niezalogowane_konto_claude_przechodzi_link_kod_token_i_druga_probe(w):
    """Główna droga: próba mówi „zaloguj się” → link na ekranie → kod z panelu → token w pliku → próba działa."""
    proby, zapisane, terminal = Proby(LOGOWANIE, DZIALA), [], ac.AtrapaTerminala()
    z = zaleznosci(proby, logowanie_claude=lambda: lc.Logowanie(terminal), zapisz_token=zapisane.append)
    assert sp.rozpocznij(w, "claude-cli", z)
    praca = sp.stan(w.kon)
    assert praca.czeka_na_kod.wait(10), "praca nie doszła do czekania na kod"
    assert (praca.faza, praca.link) == ("kod", ac.LINK)
    assert not sp.rozpocznij(w, "api", z)  # druga praca nie rusza, póki pierwsza czeka na kod
    assert sp.podaj_kod(w.kon, ac.KOD)
    praca.watek.join(10)
    assert (praca.faza, praca.link) == ("polaczone", "")
    assert zapisane == [ac.TOKEN] and terminal.zakonczony
    assert proby.pytania == ["claude-cli", "claude-cli"]
    assert sp.polaczony(w.kon, "claude-cli") and dostawca(w) == "claude-cli"


def test_zly_kod_konczy_prace_bledem_a_token_nie_powstaje(w):
    terminal = ac.AtrapaTerminala()

    class Logowanie(lc.Logowanie):
        def link(self):
            adres = super().link()
            sp.stan(w.kon).kody.put("zly-kod-9999#innyStan")  # kod wklejony od razu po pokazaniu linku
            return adres

    z = zaleznosci(Proby(LOGOWANIE), logowanie_claude=lambda: Logowanie(terminal))
    sp.rozpocznij(w, "claude-cli", z, w_tle=False)
    praca = sp.stan(w.kon)
    assert praca.faza == "blad" and "odrzucił kod" in praca.opis
    assert terminal.zakonczony and not sp.polaczony(w.kon, "claude-cli")


def test_kod_niewklejony_na_czas_konczy_prace_zdaniem(w):
    z = zaleznosci(Proby(LOGOWANIE), logowanie_claude=lambda: lc.Logowanie(ac.AtrapaTerminala()), limit_kodu_s=0)
    sp.rozpocznij(w, "claude-cli", z, w_tle=False)
    assert "nie został wklejony na czas" in sp.stan(w.kon).opis


def test_podaj_kod_bez_czekajacej_pracy_nic_nie_robi(w):
    assert not sp.podaj_kod(w.kon, ac.KOD)
    sp.rozpocznij(w, "claude-cli", zaleznosci(Proby(DZIALA)), w_tle=False)
    assert not sp.podaj_kod(w.kon, ac.KOD)


def test_chatgpt_instaluje_codex_loguje_kodem_i_pyta_model(w):
    kolejnosc, zalogowany = [], threading.Event()

    def logowanie(widok, praca, spij):
        kolejnosc.append("logowanie")
        zalogowany.set()

    z = zaleznosci(
        lambda kon, nadpisz=None: kolejnosc.append(f"proba:{nadpisz['dostawca']}") or DZIALA,
        codex_jest=lambda: False, zainstaluj_codex=lambda: kolejnosc.append("instalacja"),
        codex_zalogowany=zalogowany.is_set, logowanie_chatgpt=logowanie,
    )
    sp.rozpocznij(w, "chatgpt", z, w_tle=False)
    assert kolejnosc == ["instalacja", "logowanie", "proba:chatgpt"]
    assert sp.polaczony(w.kon, "chatgpt") and dostawca(w) == "chatgpt"


def test_instalacja_codex_bez_npm_mowi_o_node(w):
    with pytest.raises(lc.BladLogowania, match="Node.js"):
        sp._zainstaluj_codex(ktory=lambda nazwa: None)


def test_instalacja_codex_wola_npm_z_paczka_openai():
    wywolania = []
    sp._zainstaluj_codex(
        uruchom=lambda polecenie, **o: wywolania.append(polecenie) or SimpleNamespace(returncode=0), ktory=lambda n: "/usr/bin/npm"
    )
    assert wywolania == [["npm", "install", "-g", "@openai/codex"]]


@pytest.mark.parametrize("droga", sorted(sp.DROGI))
def test_nieudana_proba_odpowiedzi_nie_zalicza_drogi_i_nie_zmienia_dostawcy(w, droga):
    przed = dostawca(w)
    sp.rozpocznij(w, droga, zaleznosci(Proby(BLAD)), w_tle=False)
    praca = sp.stan(w.kon)
    assert (praca.faza, praca.opis) == ("blad", BLAD.zdanie)
    assert not sp.polaczony(w.kon, droga) and dostawca(w) == przed
    assert 3 not in ss.zrobione(w.kon)


def test_udane_polaczenie_inna_droga_zastepuje_poprzednie(w):
    sp.rozpocznij(w, "claude-cli", zaleznosci(Proby(DZIALA)), w_tle=False)
    sp.rozpocznij(w, "chatgpt", zaleznosci(Proby(DZIALA)), w_tle=False)
    assert sp.polaczony(w.kon, "chatgpt") and not sp.polaczony(w.kon, "claude-cli")


def test_nieznana_droga_to_blad_programisty(w):
    with pytest.raises(ValueError):
        sp.rozpocznij(w, "ollama", zaleznosci(Proby()))
