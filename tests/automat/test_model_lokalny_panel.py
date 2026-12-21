"""Karta „Model lokalny” w Ustawieniach i kreatorze: trzy stany, przyciski, fragment odświeżania i POST bez serwera HTTP."""

import contextlib
import io
import json
from pathlib import Path

import pytest

import pomoc_ustawienia as pu
from automat import instaluj, konfiguracja, odswiez_trasy, stan as st, strona, strona_start, strona_ustawienia
from automat import model_lokalny as ml
from automat import model_lokalny_panel as mlp
from automat import start_stan as ss
from automat.strona_widok import Widok

DZIALA = ml.Stan("dziala", usluga=True)
POBIERANIE = ml.Stan("pobieranie", procent=37, trwa=True)
NIE_DZIALA = ml.Stan("nie_dziala", "Nie jest zainstalowany na tym komputerze.")


@pytest.fixture
def widok(tmp_path, monkeypatch):
    for zmienna in pu.ZMIENNE:
        monkeypatch.delenv(zmienna, raising=False)
    config = tmp_path / "config"
    with contextlib.redirect_stdout(io.StringIO()):
        instaluj.main(["--katalog-config", str(config), "--bez-serwera", "--port", "0"])
    kon = konfiguracja.wczytaj(str(config / "automat.toml"))
    stan = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    yield Widok(kon, stan, strona.znacznik(kon["strona.token"]), True)
    stan.zamknij()


@pytest.mark.parametrize(
    "stan, tekst, kropka",
    [
        (DZIALA, "Model lokalny: działa", 'class="status-dot-sm"'),
        (NIE_DZIALA, "Model lokalny: nie działa", 'class="status-dot-sm red"'),
        (POBIERANIE, "Model lokalny: pobieranie 37%", 'class="status-dot-sm amber"'),
    ],
)
def test_karta_pokazuje_stan_i_oba_przyciski(widok, stan, tekst, kropka):
    html = mlp.sekcja(widok, stan_fn=lambda plik: stan)
    assert tekst in html and kropka in html
    assert 'name="model_lokalny" value="zainstaluj"' in html and ">Zainstaluj</button>" in html
    assert 'name="model_lokalny" value="uruchom"' in html and ">Uruchom ponownie</button>" in html
    assert 'data-odswiez="fragment/model-lokalny" data-co="3"' in html
    assert mlp.fragment_odswiezania(widok, stan_fn=lambda plik: stan) == {"html": mlp.stan_html(stan), "dalej": True}


def test_karta_czyta_adres_z_pliku_modeli_panelu(widok):
    pliki = []
    mlp.sekcja(widok, stan_fn=lambda plik: pliki.append(plik) or DZIALA)
    assert pliki == [Path(widok.kon.katalog) / "modele.toml"]


def test_ustawienia_i_kreator_pokazuja_karte_a_fragment_ten_sam_stan(widok, monkeypatch):
    monkeypatch.setattr(ml, "stan", lambda plik: POBIERANIE)
    ustawienia = strona_ustawienia.strona(widok, "modele", {})
    for n in (1, 2):
        ss.oznacz(widok.kon, n)
    kreator = strona_start.strona(widok, 3)
    for html, powrot in ((ustawienia, "ustawienia/modele"), (kreator, "start/3")):
        assert html.count('id="ust-model-lokalny"') == 1
        assert "Model lokalny: pobieranie 37%" in html
        assert f'name="powrot" value="{powrot}"' in html
    kod, tresc, _ = odswiez_trasy.obsluz(widok, ["fragment", "model-lokalny"])
    assert kod == 200 and "Model lokalny: pobieranie 37%" in json.loads(tresc)["html"]
    monkeypatch.setattr(ml, "stan", lambda plik: DZIALA)
    assert "Model lokalny: działa" in json.loads(odswiez_trasy.obsluz(widok, ["fragment", "model-lokalny"])[1])["html"]


def test_bez_atrapy_karta_pokazuje_nie_dziala_na_swiezej_instalacji(widok, monkeypatch):
    monkeypatch.setattr(ml.platform, "system", lambda: "Linux")
    monkeypatch.setattr(ml.platform, "machine", lambda: "x86_64")
    html = mlp.sekcja(widok)
    assert "Model lokalny: nie działa" in html and "Nie jest zainstalowany na tym komputerze." in html


def _post(widok, akcja, fragment=True, powrot="ustawienia/modele", **zaleznosci):
    pola = {"znacznik": [widok.zn], "model_lokalny": [akcja], "powrot": [powrot]}
    return mlp.odpowiedz(widok, pola, strona_ustawienia.Odp, fragment, spij=lambda s: None, **zaleznosci)


def test_zainstaluj_startuje_instalacje_w_tle_i_odswieza_karte(widok, monkeypatch):
    wywolania, trwa = [], []
    monkeypatch.setattr(ml, "stan", lambda plik: POBIERANIE)
    o = _post(widok, "zainstaluj", w_tle=lambda *a: (wywolania.append(a), trwa.append(1)), trwa=lambda: bool(trwa))
    assert wywolania == [("zainstaluj", Path(widok.kon.katalog) / "modele.toml")]
    assert o.kod == 200 and 'data-podmien="ust-model-lokalny"' in o.tresc
    assert "Model lokalny: pobieranie 37%" in o.tresc


def test_druga_instalacja_z_panelu_dostaje_komunikat(widok):
    o = _post(widok, "zainstaluj", w_tle=lambda *a: pytest.fail("druga instalacja"), trwa=lambda: True)
    assert o.kod == 409 and "już trwa" in o.tresc


def test_uruchom_ponownie_restartuje_usluge_albo_mowi_co_zrobic(widok, monkeypatch):
    monkeypatch.setattr(ml, "stan", lambda plik: DZIALA)
    wywolania = []
    o = _post(widok, "uruchom", fragment=False, powrot="start/3", ponownie=lambda: wywolania.append(1), trwa=lambda: False)
    assert wywolania == [1]
    assert (o.kod, o.location) == (303, f"/{widok.token}/start/3")

    def brak_uslugi():
        raise ml.BladInstalacji("Model lokalny nie jest zainstalowany jako usługa cv-match. Użyj „Zainstaluj”.")

    o = _post(widok, "uruchom", ponownie=brak_uslugi, trwa=lambda: False)
    assert o.kod == 409 and "Użyj „Zainstaluj”" in o.tresc


def test_post_ustawien_kieruje_przycisk_do_karty_i_pilnuje_znacznika(widok, monkeypatch):
    wywolania = []
    monkeypatch.setattr(mlp, "obsluz", lambda w, akcja, **k: (wywolania.append(akcja), (303, ""))[1])
    pola = {"znacznik": [widok.zn], "model_lokalny": ["uruchom"], "powrot": ["https://obcy.invalid/"]}
    o = strona_ustawienia.obsluz_post(widok, ["modele"], pola)
    assert wywolania == ["uruchom"]
    assert (o.kod, o.location) == (303, f"/{widok.token}/ustawienia/modele")
    o = strona_ustawienia.obsluz_post(widok, ["modele"], {**pola, "znacznik": ["zly"]})
    assert o.kod == 403 and wywolania == ["uruchom"]
