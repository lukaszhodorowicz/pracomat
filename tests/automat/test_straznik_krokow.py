"""Zdarzenia ze strażnika są widoczne również poza procesem potoku."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from automat import (
    agent_zdarzenia,
    blokada,
    brama,
    konfiguracja,
    potok,
    stan as st,
    stan_oferty_opis,
    straznik_krokow as sk,
    strona_slowa,
)
import atrapa_bramy as ab


@pytest.fixture
def bieg(tmp_path):
    plik = tmp_path / "stan.db"
    s = st.Stan(plik)
    s.przejdz(625, 7, st.WYBRANA, "panel")
    s.przejdz(625, 7, st.ZWIAD, "automat")
    try:
        yield plik, s
    finally:
        s.zamknij()


def test_prog_z_ustawien_i_jedno_zdarzenie_na_krok(bieg):
    plik, s = bieg
    kon = {"sciezki.stan_db": plik, "potok": {"alarm_kroku_min": 30}}
    start = datetime.now(timezone.utc) - timedelta(minutes=15)
    with blokada.zajmij(plik.with_name("potok.lock")):
        ident = sk.rozpocznij(s, 625, 7, "research", start.isoformat())
        sk.sprawdz(kon, s)
        assert not sk.pozycje(s)
        kon["potok"]["alarm_kroku_min"] = 10
        sk.sprawdz(kon, s)
        sk.sprawdz(kon, s)
        pozycja, = sk.pozycje(s)
        assert pozycja["od_kiedy"] == start.isoformat()
        assert pozycja["przyczyna"] == "za długo"
        assert pozycja["krok"] == "research"
        assert pozycja["oferta"] == "625/7"
        sk.zakoncz(s, ident)
        assert not sk.pozycje(s)
    zdarzenie, = [z for z in agent_zdarzenia.od_id(s, 0) if z["rodzaj"] == "oferta_utknela"]
    assert zdarzenie["oferta"] == pozycja["oferta"]


@pytest.mark.parametrize("alarm_wczesniej", [False, True])
@pytest.mark.parametrize("bieg_kroku", ["", "aktualny-bieg"])
def test_osierocony_krok_wykryty_takze_przed_uplywem_progu(bieg, alarm_wczesniej, bieg_kroku):
    plik, s = bieg
    kon = konfiguracja.Konfiguracja({"sciezki": {"stan_db": plik}, "potok": {}, "poziom": 1})
    with blokada.zajmij(plik.with_name("potok.lock")) as zamek:
        blokada.opisz(zamek, "test biegu")
        start = datetime.now(timezone.utc) - timedelta(minutes=31 if alarm_wczesniej else 0)
        ident = sk.rozpocznij(s, 625, 7, "ocena", start.isoformat(), bieg=bieg_kroku)
        sk.podkrok(s, ident, "Ocena dopasowania")
        sk.sprawdz(kon, s)
        assert bool(sk.pozycje(s)) == alarm_wczesniej
    drugi = st.Stan(plik)
    try:
        sk.sprawdz(kon, drugi)
        sk.sprawdz(kon, drugi)
        pozycja, = sk.pozycje(s)
        assert pozycja["przyczyna"] == "proces padł"
        assert pozycja["krok"] == "ocena"
        assert sum(z["rodzaj"] == "oferta_utknela" for z in agent_zdarzenia.od_id(s, 0)) == 1
        sk.sprawdz_plik(kon)
        assert s.stan_wiersza(625, 7) == st.ZATRZYMANA
        sk.sprawdz_plik(kon)
        wpis, = s.kroki_oferty(625, 7)
        assert wpis["bieg"] == (bieg_kroku or start.isoformat())
        assert wpis["poczatek"] == start.isoformat()
        assert wpis["wynik"] == "stop"
        assert wpis["powod"] == "Proces potoku został przerwany"
        assert wpis["czas_s"] >= (1800 if alarm_wczesniej else 0)
        koniec, = [z for z in agent_zdarzenia.od_id(s, 0)
                   if z["rodzaj"] == "postep_oferty" and z["stan"] == "koniec"]
        assert koniec["wynik"] == wpis["wynik"]
        assert koniec["bieg_kroku"] == ident
        assert not s.w_zamku(lambda db: db.execute("SELECT 1 FROM podkroki WHERE ident=?", (ident,)).fetchone())
        assert sk.pozycje(s)
        s.przejdz(625, 7, st.WYBRANA, "panel")
        assert not sk.pozycje(s)
    finally:
        drugi.zamknij()


@pytest.mark.parametrize(("blad", "oczekiwany_opis", "oczekiwany_wynik"), [
    (RuntimeError("Bearer tajny-token"), "RuntimeError", "blad"),
    (ab.BladModelu("HTTP 503 Bearer tajny-token"), "BladModelu", "blad"),
    (brama.BladOdpowiedzi("nie-json Bearer tajny-token"), "BladOdpowiedzi", "blad"),
    (TimeoutError("ocena: przekroczony czas (Bearer tajny-token)"), "przekroczony czas (TimeoutError)", "czas"),
    (ab.BladModelu("claude -p przekroczył limit czasu (Bearer tajny-token)"), "przekroczony czas (BladModelu)", "czas"),
    (potok.kb.Zatrzymanie("kontrola"), None, "stop"),
    (potok.roz.OczekujeNaDecyzje("ocena", 1), None, "decyzja"),
])
def test_wyjatek_kroku_bez_sekretow_i_bez_zwyklych_zatrzyman(bieg, blad, oczekiwany_opis, oczekiwany_wynik):
    _, s = bieg
    p = potok.Potok({"potok": {}}, None, s, None, None)
    k = SimpleNamespace(oferta={"tab": 625, "id": 7})

    def krok(_):
        raise blad

    with pytest.raises(type(blad)):
        p._krok(k, "bieg", "ocena", krok)
    zdarzenia = [z for z in agent_zdarzenia.od_id(s, 0) if z["rodzaj"] == "krok_blad"]
    wiersz_kroku = s.kroki_oferty(625, 7)[-1]
    assert wiersz_kroku["wynik"] == oczekiwany_wynik
    if oczekiwany_opis is not None:
        zdarzenie, = zdarzenia
        assert zdarzenie["krok"] == "ocena"
        assert zdarzenie["przyczyna"] == oczekiwany_opis
        assert zdarzenie["powod"] == oczekiwany_opis
        assert "tajny-token" not in str(zdarzenie)
        pozycja, = sk.pozycje(s)
        assert pozycja["rodzaj"] == "krok_blad"
        assert pozycja["przyczyna"] == oczekiwany_opis
        assert "tajny-token" not in str(pozycja)
        assert type(blad).__name__ in wiersz_kroku["powod"] or oczekiwany_wynik == "czas"
        assert str(blad) in wiersz_kroku["powod"]
    else:
        assert not zdarzenia
        assert not sk.pozycje(s)


@pytest.mark.parametrize(("odp_oferta", "fragment_powodu", "fragment_panelu", "znaczek", "opis_krok_blad", "sekret"), [
    (
        ab.BladModelu("HTTP 503 Bearer sekret-123"),
        "krok oferta: BladModelu: HTTP 503 Bearer sekret-123",
        "Model AI nie odpowiedział",
        "Zatrzymane: Model AI nie odpowiedział",
        "BladModelu",
        "sekret-123",
    ),
    (
        "to nie jest json sekret-456",
        "krok oferta: BladOdpowiedzi:",
        "Model AI zwrócił nieczytelną odpowiedź",
        "Zatrzymane: Błąd podczas przygotowania",
        "BladOdpowiedzi",
        "sekret-456",
    ),
    (
        TimeoutError("przekroczono czas sekret-789"),
        "krok oferta: przekroczony czas: przekroczono czas sekret-789",
        "przekroczyło limit czasu",
        "Zatrzymane: Przekroczony limit czasu",
        "przekroczony czas (TimeoutError)",
        "sekret-789",
    ),
])
def test_przetworz_zachowuje_klasyfikacje_panelu_dla_bledow(
    tmp_path, odp_oferta, fragment_powodu, fragment_panelu, znaczek, opis_krok_blad, sekret
):
    p, stan, _ = ab.zbuduj(katalog=tmp_path, brama=ab.AtrapaBramy({"oferta": odp_oferta}))
    try:
        wynik = p.przetworz(625, 7)
        app = stan.aplikacja(625, 7)
        kroki = stan.kroki_oferty(625, 7)
        assert wynik == st.ZATRZYMANA
        assert fragment_powodu in app["powod"]
        assert fragment_powodu.removeprefix("krok oferta: ") in kroki[-1]["powod"]
        assert fragment_panelu in strona_slowa.powod_zatrzymania(app["powod"])
        assert stan_oferty_opis.znaczek_zatrzymania(app["powod"]) == znaczek
        zdarzenie, = [z for z in agent_zdarzenia.od_id(stan, 0) if z["rodzaj"] == "krok_blad"]
        assert zdarzenie["krok"] == "oferta"
        assert zdarzenie["przyczyna"] == opis_krok_blad
        assert zdarzenie["powod"] == opis_krok_blad
        assert sekret not in str(zdarzenie)
    finally:
        stan.zamknij()
