"""Testy ekranu „Koszyki umiejętności” (`/baza/koszyki`) na kopii `dane/przyklad` z atrapą bramy."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from threading import Event

import pytest

from pomoc import KORZEN, kon as zrob_kon
from test_baza_koszyki_wznowienie import Brama
from test_koszyki_panel import Atrapa, czekaj

from automat import (
    baza_koszyki,
    baza_koszyki_katalog,
    baza_koszyki_nowe,
    baza_koszyki_zdania,
    baza_zapis,
    koszyki_panel,
    odswiez_trasy,
    serwer_baza,
    serwer_fragmenty,
    stan as st,
    strona,
    strona_baza,
)
from automat.strona_widok import Widok

PLIK_FAKTOW = "00-rdzen/profil.md"
NOWY_FAKT = "Zebrałam wyniki przeglądów technicznych z pięciu oddziałów."
ZAKAZANE_W_TEKSCIE = (
    "koszyki.json",
    "zdania.json",
    "katalog.json",
    "stan.json",
    "doswiadczenie.md",
    "edukacja-certyfikaty.md",
    "baza-nowa",
    "proto-bar",
    "Podgląd stanów",
    "⛔",
    "⚠",
)
RX_KROK_TECHNICZNY = re.compile(r"\bK[1-9]\b")


def _widoczny_tekst(html: str) -> str:
    bez_blokow = re.sub(r"<(?:style|script)\b[^>]*>.*?</(?:style|script)>", " ", html, flags=re.S | re.I)
    bez_tagow = re.sub(r"<[^>]+>", " ", bez_blokow)
    return re.sub(r"\s+", " ", bez_tagow).strip()


def _czy_fragment(html: str) -> bool:
    low = html.lstrip().lower()
    return "<" in html and not low.startswith("<!doctype") and not re.search(r"<(html|head|body)\b", low)


def _sprawdz_czystosc(html: str) -> None:
    widoczny = _widoczny_tekst(html)
    for fraza in ZAKAZANE_W_TEKSCIE:
        assert fraza not in html, f"zakazana fraza w HTML: {fraza}"
    assert not RX_KROK_TECHNICZNY.search(widoczny), f"techniczny kod kroku w widocznym tekście: {widoczny}"
    assert "<select" not in html.lower()
    assert 'type="text"' not in html.lower()
    assert "<textarea" not in html.lower()


@pytest.fixture
def srodowisko(tmp_path, monkeypatch):
    dane = shutil.copytree(KORZEN / "dane/przyklad", tmp_path / "dane")
    k = zrob_kon(1)
    k.dane["sciezki"].update({"dane": str(dane), "stan_db": str(tmp_path / "stan.db")})
    db = st.Stan(tmp_path / "stan.db")
    zn = strona.znacznik(k["strona.token"])
    brama = Atrapa(dane)
    monkeypatch.setattr(baza_koszyki, "brama_etapu", lambda *_: (brama, "model-test", ""))
    monkeypatch.setattr(baza_koszyki_nowe, "brama_etapu", lambda *_: (brama, "model-test", ""))
    watki = []
    klasa = koszyki_panel.Thread

    def watek(*args, **kwargs):
        nowy = klasa(*args, **kwargs)
        watki.append(nowy)
        return nowy

    monkeypatch.setattr(koszyki_panel, "Thread", watek)

    def widok(*, aktywna: bool = True) -> Widok:
        return Widok(k, db, zn, aktywna=aktywna)

    def get_koszyki(*, aktywna: bool = True) -> str:
        html = strona_baza.trasa(widok(aktywna=aktywna), ["baza", "koszyki"], {})
        assert html is not None
        return html

    def post_koszyki(akcja: str, *, aktywna: bool = True, **pola):
        return serwer_baza.obsluz(
            k, db, ["baza", "koszyki"], {"znacznik": zn, "akcja": akcja, **pola}, aktywna=aktywna
        )

    yield dane, k, brama, watki, widok, get_koszyki, post_koszyki
    brama.zwolnij.set()
    czekaj(watki)
    db.zamknij()


def _wersja_formularza(html, akcja):
    formularz = next(f for f in re.findall(r"<form\b.*?</form>", html, re.S)
                     if f'name="akcja" value="{akcja}"' in f)
    wersja = re.search(r'name="wersja_katalogu" value="([^"]+)"', formularz)
    assert wersja is not None
    return wersja.group(1)


def _zapisz_katalog(dane: Path, ile: int, *, zatwierdzony: str | None = None) -> dict:
    pozycje = [
        {"nr": i, "nazwa": f"Obszar {i}", "opis": f"Opis obszaru kompetencji nr {i}.", "rodzaj": "tematyczny"}
        for i in range(1, ile + 1)
    ]
    if zatwierdzony:
        pozycje = baza_koszyki_katalog.dopisz_stale(pozycje)
    kat = {"zatwierdzony": zatwierdzony, "pozycje": pozycje}
    baza_koszyki.zapisz(dane / "koszyki/katalog.json", kat)
    return kat


def test_wszystkie_stany_renderuja_wlasciwe_napisy_bez_nazw_plikow(srodowisko):
    dane, kon, brama, watki, _, get_koszyki, _ = srodowisko
    cel = dane / "koszyki"

    # 1. Jeszcze nie ułożone
    html = get_koszyki()
    _sprawdz_czystosc(html)
    assert 'data-stan="brak"' in html
    assert "Jeszcze nie ułożone" in html
    assert "Ułóż koszyki" in html
    assert 'id="cv-koszyki" data-odswiez="fragment/koszyki" data-co="2"' in html
    assert 'href="ustawienia/modele"' in html
    assert "Ustawienia → Agent AI" in html
    assert 'href="baza/koszyki"' in html and 'aria-current="page"' in html

    # 2. Układam katalog (trwający bieg z blokadą)
    with baza_koszyki.blokada(cel):
        baza_koszyki.zapisz(cel / "stan.json", {
            "stan": "w toku", "krok": "K2", "postep": "0 z 1",
            "poczatek": baza_koszyki.dziennik.teraz(),
        })
        html = get_koszyki()
    _sprawdz_czystosc(html)
    assert 'data-stan="katalog"' in html
    assert "Układam katalog" in html
    assert 'data-odswiez="fragment/koszyki"' in html

    # 3. Czeka na Twoje zatwierdzenie katalogu
    _zapisz_katalog(dane, 5)
    baza_koszyki.zapisz(cel / "stan.json", {"stan": "do zatwierdzenia", "krok": "K3", "postep": "1 z 19"})
    html = get_koszyki()
    _sprawdz_czystosc(html)
    assert 'data-stan="zatwierdzenie"' in html
    assert "Czeka na Twoje zatwierdzenie katalogu" in html
    assert "Obszar 1" in html and "Opis obszaru kompetencji nr 1." in html
    assert "Zatwierdź katalog" in html
    assert "Ułóż katalog od nowa" in html
    assert '<strong id="wywolania">18</strong>' in html

    # 4. Układam: krok x z y
    _zapisz_katalog(dane, 5, zatwierdzony="2026-12-14")
    with baza_koszyki.blokada(cel):
        baza_koszyki.zapisz(cel / "stan.json", {
            "stan": "w toku", "krok": "K4, koszyk 2", "postep": "2 z 19",
            "poczatek": baza_koszyki.dziennik.teraz(),
        })
        html = get_koszyki()
    _sprawdz_czystosc(html)
    assert 'data-stan="ukladanie"' in html
    assert "Układam: krok 2 z 19" in html
    assert '<progress value="2" max="19"' in html

    # 5. Dopisuję nowe fakty: x z y
    with baza_koszyki.blokada(cel):
        baza_koszyki.zapisz(cel / "stan.json", {
            "stan": "w toku", "krok": f"{baza_koszyki_nowe.KROK}, zdanie 99 (abcd), przydział",
            "postep": "2 z 5", "poczatek": baza_koszyki.dziennik.teraz(),
        })
        html = get_koszyki()
    _sprawdz_czystosc(html)
    assert 'data-stan="dopisywanie"' in html
    assert "Dopisuję nowe fakty: 2 z 5" in html
    assert '<progress value="2" max="5"' in html

    # 6. Zatrzymane: <powód> (zarówno „zatrzymane”, jak i „błąd”)
    for status_zapisu in ("zatrzymane", "błąd"):
        baza_koszyki.zapisz(cel / "stan.json", {
            "stan": status_zapisu, "krok": "K4, koszyk 2",
            "blad": "K4, koszyk 2: model AI nie odpowiedział na czas",
        })
        html = get_koszyki()
        _sprawdz_czystosc(html)
        assert 'data-stan="zatrzymane"' in html
        assert "Zatrzymane: model AI nie odpowiedział na czas" in html
        assert "Spróbuj ponownie" in html

    # 7. Gotowe (prawdziwy wynik biegu z atrapą na dane/przyklad)
    shutil.rmtree(cel)
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)
    html = get_koszyki()
    _sprawdz_czystosc(html)
    assert 'data-stan="gotowe"' in html
    assert "Gotowe" in html
    assert "Koszyki i przypisane zdania" in html
    assert 'id="bez-koszyka"' in html
    assert "Zdania bez koszyka" in html
    # Nazwa sekcji (<span class="source">) pojawia się WYŁĄCZNIE przy Doświadczeniu
    bloki = re.findall(r"<details data-koszyk[^>]*>.*?</details>", html, re.S)
    assert len(bloki) == 5  # 2 tematyczne z atrapy + 3 stałe
    for blok in bloki:
        jest_doswiadczenie = "Doświadczenie" in re.search(r'<span class="name">([^<]+)</span>', blok).group(1)
        assert ('class="source"' in blok) == jest_doswiadczenie


@pytest.mark.parametrize("n, oczekiwane", [(1, 6), (5, 18), (20, 63)])
def test_liczba_wywolan_po_zatwierdzeniu_rowna_3n_plus_3(srodowisko, n, oczekiwane):
    dane, _, _, _, _, get_koszyki, _ = srodowisko
    _zapisz_katalog(dane, n)
    baza_koszyki.zapisz(dane / "koszyki/stan.json", {"stan": "do zatwierdzenia", "krok": "K3", "postep": f"1 z {3 * n + 4}"})
    html = get_koszyki()
    assert f'<strong id="wywolania">{oczekiwane}</strong>' in html


def test_uloz_koszyki_startuje_bieg_i_nie_startuje_drugiego_w_trakcie(srodowisko):
    dane, kon, brama, watki, _, get_koszyki, post_koszyki = srodowisko
    brama.zwolnij.clear()

    assert post_koszyki("start") == (303, "", "baza/koszyki")
    assert brama.weszla.wait(2)
    assert koszyki_panel.stan(kon)["stan"] == "w toku"
    assert "Układam katalog" in get_koszyki()

    # Drugi klik w trakcie biegu nie uruchamia drugiego wątku
    liczba_watkow = len(watki)
    assert post_koszyki("start") == (303, "", "baza/koszyki")
    assert len(watki) == liczba_watkow

    brama.zwolnij.set()
    czekaj(watki)
    assert koszyki_panel.stan(kon)["stan"] == "do zatwierdzenia"
    assert brama.etykiety == ["K2"]


def test_zatwierdz_katalog_wola_zatwierdz_zapisuje_date_i_konczy_bieg(srodowisko, monkeypatch):
    dane, kon, brama, watki, _, get_koszyki, post_koszyki = srodowisko
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    assert koszyki_panel.stan(kon)["stan"] == "do zatwierdzenia"

    wywolano = []
    oryginal = koszyki_panel.zatwierdz

    def sledz(k, **kw):
        wywolano.append(k)
        return oryginal(k, **kw)

    monkeypatch.setattr(koszyki_panel, "zatwierdz", sledz)
    wersja = _wersja_formularza(get_koszyki(), "zatwierdz")
    assert post_koszyki("zatwierdz", wersja_katalogu=wersja) == (303, "", "baza/koszyki")
    czekaj(watki)

    assert len(wywolano) == 1
    katalog = baza_koszyki.odczytaj(dane / "koszyki/katalog.json")
    assert baza_koszyki_katalog.zatwierdzony(katalog)
    assert koszyki_panel.stan(kon)["stan"] == "gotowe"
    assert "Gotowe" in get_koszyki()


def test_uloz_katalog_od_nowa_kasuje_wyniki_po_k2_i_wola_k2_ponownie(srodowisko):
    dane, kon, brama, watki, _, get_koszyki, post_koszyki = srodowisko
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    cel = dane / "koszyki"
    # Dopisujemy artefakty kroków po K2, żeby sprawdzić ich usunięcie.
    stary_k4 = cel / "wyniki/k4-01.json"
    stary_przydzial = cel / "wyniki/przypisanie.json"
    stare_koszyki = cel / "koszyki.json"
    stare_przeniesienia = cel / "przeniesienia.json"
    for plik in (stary_k4, stary_przydzial, stare_koszyki, stare_przeniesienia):
        baza_koszyki.zapisz(plik, {"stare": True})

    wersja = _wersja_formularza(get_koszyki(), "od-nowa")
    assert post_koszyki("od-nowa", wersja_katalogu=wersja) == (303, "", "baza/koszyki")
    czekaj(watki)

    for plik in (stary_k4, stary_przydzial, stare_koszyki, stare_przeniesienia):
        assert not plik.exists(), f"nie usunięto {plik.name}"
    assert koszyki_panel.stan(kon)["stan"] == "do zatwierdzenia"
    assert brama.etykiety.count("K2") == 2


def test_fragment_stanu_zmienia_sie_bez_przeladowania(srodowisko):
    dane, kon, brama, watki, widok, get_koszyki, post_koszyki = srodowisko
    zn = strona.znacznik(kon["strona.token"])
    brama.zwolnij.clear()

    # POST z symulacją X-Fragment: 1 (wzór test_panel_akcje_bez_przeladowania.py)
    kod, tresc, adres = post_koszyki("start")
    f_kod, f_html, _ = serwer_fragmenty.fragment_po_bazie(
        widok(), ["baza", "koszyki"], {"znacznik": zn, "akcja": "start"}, kod, tresc, adres, "baza/koszyki"
    )
    assert f_kod == 200
    assert _czy_fragment(f_html)
    assert 'data-podmien="cv-koszyki"' in f_html
    assert "Układam katalog" in f_html

    # Odświeżanie fragmentu w toku zwraca dalej=True
    odp_trwa = odswiez_trasy.fragment(widok(), ["koszyki"])
    assert odp_trwa is not None and odp_trwa["dalej"] is True
    assert "Układam katalog" in odp_trwa["html"]

    # Po zakończeniu K2 fragment przechodzi do „Czeka na Twoje zatwierdzenie katalogu” bez przeładowania
    brama.zwolnij.set()
    czekaj(watki)
    odp_po = odswiez_trasy.fragment(widok(), ["koszyki"])
    assert odp_po is not None and odp_po["dalej"] is False
    assert "Czeka na Twoje zatwierdzenie katalogu" in odp_po["html"]

    frag_get = serwer_fragmenty.fragment_get(["baza", "koszyki"], get_koszyki())
    assert _czy_fragment(frag_get)
    assert 'data-podmien="cv-koszyki"' in frag_get
    assert "Czeka na Twoje zatwierdzenie katalogu" in frag_get


def test_sprobuj_ponownie_wznawia_po_zatrzymaniu_a_podglad_odrzuca_zapis(srodowisko):
    dane, kon, brama, watki, _, get_koszyki, post_koszyki = srodowisko
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    brama.zle["K4, koszyk 2"] = 2
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)
    assert "Zatrzymane:" in get_koszyki()

    # Tryb tylko do odczytu blokuje POST i wyłącza przycisk
    assert post_koszyki("ponow", aktywna=False)[0] == 403
    assert " disabled" in get_koszyki(aktywna=False)

    assert post_koszyki("ponow") == (303, "", "baza/koszyki")
    czekaj(watki)
    assert koszyki_panel.stan(kon)["stan"] == "gotowe"
    assert "Gotowe" in get_koszyki()


def test_dopisywanie_nowego_faktu_przechodzi_do_gotowe_i_zwieksza_koszyk(srodowisko):
    dane, kon, brama, watki, _, get_koszyki, _ = srodowisko
    assert koszyki_panel.uruchom_reczne(kon)
    czekaj(watki)
    assert koszyki_panel.zatwierdz(kon)
    czekaj(watki)
    przed = len(baza_koszyki.migawka(dane / "koszyki")[1]["koszyki"][0]["zdania"])

    brama.weszla.clear()
    brama.zwolnij.clear()
    baza_zapis.dodaj(dane, PLIK_FAKTOW, NOWY_FAKT)
    assert koszyki_panel.po_zmianie_bazy(kon)
    assert brama.weszla.wait(2)
    html_w_toku = get_koszyki()
    assert 'data-stan="dopisywanie"' in html_w_toku
    assert "Dopisuję nowe fakty: 0 z 1" in html_w_toku

    brama.zwolnij.set()
    czekaj(watki)
    html_gotowe = get_koszyki()
    assert 'data-stan="gotowe"' in html_gotowe
    assert 'id="cv-koszyki" data-odswiez="fragment/koszyki" data-co="2"' in html_gotowe
    assert NOWY_FAKT in html_gotowe
    po = len(baza_koszyki.migawka(dane / "koszyki")[1]["koszyki"][0]["zdania"])
    assert po == przed + 1


@pytest.mark.parametrize("akcja", ["zatwierdz", "od-nowa"])
def test_akcja_katalogu_odrzuca_nieaktualna_lub_brakujaca_wersje(srodowisko, akcja):
    dane, _, brama, watki, _, get_koszyki, post_koszyki = srodowisko
    cel = dane / "koszyki"
    _zapisz_katalog(dane, 2)
    baza_koszyki.zapisz(cel / "stan.json", {"stan": "do zatwierdzenia", "krok": "K3"})
    wersja_a = _wersja_formularza(get_koszyki(), akcja)
    with baza_koszyki.blokada(cel):
        katalog_b = _zapisz_katalog(dane, 2)
        katalog_b["pozycje"][0]["opis"] = "Przeglądy techniczne"
        baza_koszyki.zapisz(cel / "katalog.json", katalog_b)
        baza_koszyki.zapisz(cel / "wyniki/k4-01.json", {"wynik": "zachowaj"})
    przed = {p: p.read_bytes() for p in cel.rglob("*.json")}

    for pola in ({"wersja_katalogu": wersja_a}, {}):
        kod, komunikat, _ = post_koszyki(akcja, **pola)
        assert kod == 409
        assert "Przejrzyj aktualny katalog" in komunikat
        assert {p: p.read_bytes() for p in cel.rglob("*.json")} == przed
        assert not watki
        assert not brama.etykiety


@pytest.mark.parametrize(("koncowka", "oczekiwana"), [
    (" (`dzial/plik.md`).", "."),
    (" (plik.md:61).", "."),
    (" (dzial/plik.md:7–9).", "."),
    (" (plik.md, wiersz 12).", "."),
    (" (plik.md:5, inny.md:6).", "."),
    (" (<dział prób/plik testowy.md#L12-L14>).", "."),
    (" (`C:\\Baza\\plik.md:22`).", "."),
    (" (źródło: /tmp/baza/plik.json:19).", "."),
    (" (linia 29).", "."),
    (" (linii 5).", "."),
    (" (wiersz 12).", "."),
    (" (zob. wiersz 12).", "."),
    (" (zob. :86).", "."),
    (" (zob.:86).", "."),
    (" :86.", "."),
    (" z linii 5 i zatwierdzono kosztorys (zob. linia 10).", " i zatwierdzono kosztorys."),
    (" w `dzial/plik.md`.", "."),
    (" (l.41).", "."),
    (" (zob. l. 41).", "."),
    (" (w. 12).", "."),
    (" (wiersze 3–5).", "."),
    (" (linie 3-5).", "."),
    (" (w wierszach 3—5).", "."),
    (" (z l.44).", "."),
    (" (przegląd 9.12.2026, l.41), a uwaga z l.44 dotyczy budżetu.",
     " (przegląd 9.12.2026), a uwaga dotyczy budżetu."),
    (" (l.41, „Przegląd kosztów”).", " („Przegląd kosztów”)."),
    (", w. 12.", "."),
    (" (plik.md, linie 3–5).", "."),
    (" (zob. l.41, w. 12).", "."),
    (" według l.p. 12.", " według l.p. 12."),
    (" z końca XX w.", " z końca XX w."),
    (" (zob. dzial/plik.md, „Przegląd kosztów”).", " („Przegląd kosztów”)."),
    (" (zob., „Przegląd kosztów”).", " („Przegląd kosztów”)."),
    (" (zob. ).", "."),
    (" o 10:30 i sprawdzono 12 pomiarów.", " o 10:30 i sprawdzono 12 pomiarów."),
])
def test_wynik_ukrywa_odwolania_we_wszystkich_listach(srodowisko, monkeypatch, koncowka, oczekiwana):
    dane, _, _, _, _, get_koszyki, _ = srodowisko
    baza_koszyki.zapisz(dane / "koszyki/stan.json", {"stan": "gotowe"})
    tresc = f"Zebrano **5 raportów**{koncowka} Wysłano wyniki."
    zdania = [{"nr": 1, "tekst": tresc}, {"nr": 2, "tekst": tresc}]
    koszyki = [
        {"nazwa": "Obszar", "rodzaj": "tematyczny", "zdania": [1]},
        {"nazwa": "Doświadczenie", "rodzaj": "doswiadczenie", "zdania": [1],
         "sekcje": [{"naglowek": f"Rola (plik.md:23){koncowka}", "zdania": [1]}]},
        {"nazwa": "Osiągnięcia", "rodzaj": "osiagniecia", "zdania": [1]},
        {"nazwa": "Wykształcenie", "rodzaj": "wyksztalcenie", "zdania": [1]},
    ]
    monkeypatch.setattr(baza_koszyki, "migawka", lambda _: (zdania, {"koszyki": koszyki, "bez_koszyka": [2]}))
    html = get_koszyki().split('<section data-stan="gotowe">', 1)[1]
    assert html.count(f"Zebrano <strong>5 raportów</strong>{oczekiwana} Wysłano wyniki.") == 5
    assert f'<span class="source">Rola{oczekiwana}</span>' in html
    assert not re.search(r"\.(md|json)\b|#L12", html)
