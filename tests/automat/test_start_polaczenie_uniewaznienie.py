"""„Połączone” i „Dalej” w kroku 3 dotyczą bieżących danych: ponowna próba i zmiana klucza API unieważniają poprzednią.

Funkcje kreatora wołane w procesie testu, próbna odpowiedź modelu to atrapa; serwer HTTP nie startuje.
"""

import contextlib
import io
import threading
from types import SimpleNamespace

import pytest
import pomoc_ustawienia as pu

from automat import agent_ai_test, instaluj, konfiguracja
from automat import start_krok3 as k3
from automat import start_polaczenie as sp
from automat import start_stan as ss
from automat import start_zapis as sz

DZIALA = agent_ai_test.Wynik("dziala", "Działa. Odpowiedź po 1 s.")
BLAD = agent_ai_test.Wynik("blad", "Połączenie nie działa. Komunikat dostawcy: przerwa techniczna")
KLUCZ_A = "sk-ant-test-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
KLUCZ_B = "sk-ant-test-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"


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


def zaleznosci(*wyniki, przed_proba=None) -> sp.Zaleznosci:
    kolejka = list(wyniki)

    def proba(kon, nadpisz=None):
        if przed_proba:
            przed_proba()
        return kolejka.pop(0)

    return sp.Zaleznosci(
        proba=proba, znajdz_claude=lambda: "/dom/.local/bin/claude", codex_jest=lambda: True,
        codex_zalogowany=lambda: True, spij=lambda s: None,
    )


def polacz(w, droga, z, klucz=KLUCZ_A, w_tle=False):
    """„Połącz” tak jak z formularza; przy kluczu API klucz najpierw trafia do pliku prywatnego."""
    if droga == "api":
        assert sz.zapisz(w.kon, 3, {"model.dostawca": ["api"], "klucz_api": [klucz]}) == {}
    assert sp.rozpocznij(w, droga, z, w_tle=w_tle)


def dalej(w, droga, klucz=""):
    return k3.blad_dalej(w.kon, {"model.dostawca": [droga], "klucz_api": [klucz]})


@pytest.mark.parametrize("droga", sorted(sp.DROGI))
def test_nieudana_ponowna_proba_kasuje_polaczone_i_zatrzymuje_dalej(w, droga):
    polacz(w, droga, zaleznosci(DZIALA))
    assert sp.polaczony(w.kon, droga) and dalej(w, droga) == {}
    polacz(w, droga, zaleznosci(BLAD))
    assert sp.stan(w.kon).faza == "blad"
    assert not sp.polaczony(w.kon, droga)
    assert dalej(w, droga) == {"": k3.BRAK_POLACZENIA}
    html, _ = k3.wnetrze(w)
    assert f"{sp.DROGI[droga]}: Nie udało się" in html and f"{sp.DROGI[droga]}: Połączone" not in html


@pytest.mark.parametrize("droga", sorted(sp.DROGI))
def test_w_trakcie_ponownej_proby_dalej_czeka_na_jej_wynik(w, droga):
    """Kontrprzykład kolejności: unieważnienie zapada przy starcie próby, nie dopiero po jej wyniku."""
    w_trakcie, pusc = threading.Event(), threading.Event()
    polacz(w, droga, zaleznosci(DZIALA))

    def czekaj():
        w_trakcie.set()
        assert pusc.wait(10), "test nie puścił próby"

    polacz(w, droga, zaleznosci(DZIALA, przed_proba=czekaj), w_tle=True)
    assert w_trakcie.wait(10)
    assert not sp.polaczony(w.kon, droga) and dalej(w, droga) == {"": k3.BRAK_POLACZENIA}
    pusc.set()
    sp.stan(w.kon).watek.join(10)
    assert sp.polaczony(w.kon, droga) and dalej(w, droga) == {}


def test_po_udanej_probie_klucza_a_niesprawdzony_klucz_b_nie_przechodzi_dalej(w):
    polacz(w, "api", zaleznosci(DZIALA), klucz=KLUCZ_A)
    assert dalej(w, "api") == {} and dalej(w, "api", KLUCZ_A) == {}  # ten sam albo zapisany klucz: dalej
    assert dalej(w, "api", KLUCZ_B) == {"": k3.BRAK_POLACZENIA}
    assert sp.polaczony(w.kon, "api")  # odmowa „Dalej” nie zapisała klucza B
    polacz(w, "api", zaleznosci(DZIALA), klucz=KLUCZ_B)
    assert dalej(w, "api", KLUCZ_B) == {} and dalej(w, "api", KLUCZ_A) == {"": k3.BRAK_POLACZENIA}


def test_klucz_zmieniony_poza_kreatorem_unieważnia_probe(w):
    polacz(w, "api", zaleznosci(DZIALA), klucz=KLUCZ_A)
    sz.zapisz_klucz(KLUCZ_B)  # ten sam plik prywatny, inny klucz (np. zmiana w Ustawieniach)
    assert not sp.polaczony(w.kon, "api") and dalej(w, "api") == {"": k3.BRAK_POLACZENIA}


def test_stan_nie_przechowuje_klucza_tylko_odcisk(w):
    polacz(w, "api", zaleznosci(DZIALA), klucz=KLUCZ_A)
    zapis = ss.plik_stanu(w.kon).read_text(encoding="utf-8")
    assert KLUCZ_A not in zapis and sp.odcisk(KLUCZ_A) in zapis
