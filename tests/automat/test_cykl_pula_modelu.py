"""Wspólny limit modelu i izolacja ofert w procesie cyklu."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock

import pytest

from automat.cykl_pula_modelu import LimitDostawcy, PulaModelu, katalog_oferty


@pytest.mark.parametrize("limit", [1, 3])
def test_wspolny_limit_i_katalogi(limit):
    pula = PulaModelu(limit)
    wejscie = Barrier(limit + 1)
    koniec = Event()
    zamek = Lock()
    katalogi = set()

    def model():
        with zamek:
            katalogi.add(katalog_oferty.get())
            pierwsza_grupa = len(katalogi) <= limit
        if pierwsza_grupa:
            wejscie.wait(3)
            assert koniec.wait(3)
        return katalog_oferty.get()

    with ThreadPoolExecutor(6) as executor:
        wyniki = [executor.submit(pula.oferta, pula.wywolaj, model) for _ in range(6)]
        try:
            wejscie.wait(3)
            assert len(katalogi) == limit
        finally:
            koniec.set()
        assert len({w.result() for w in wyniki}) == 6


def test_limit_dostawcy_i_blad_jednej_oferty():
    czas = [0]
    dziennik = []
    pula = PulaModelu(3, zegar=lambda: czas[0], log=dziennik.append)

    def odczekaj(sekundy):
        czas[0] += sekundy

    pula.odczekaj = odczekaj
    proby = iter([LimitDostawcy(75), ValueError("oferta"), 41])

    def model():
        wynik = next(proby)
        if isinstance(wynik, Exception):
            raise wynik
        return wynik

    with pytest.raises(ValueError):
        pula.oferta(pula.wywolaj, model)
    assert pula.limit == 1
    assert czas == [75]
    assert len(dziennik) == 1
    assert pula.oferta(pula.wywolaj, model) == 41


@pytest.mark.parametrize(("dostawca", "wybrane", "oczekiwane"), [
    ("chatgpt", 1, 1),
    ("chatgpt", 3, 3),
    ("claude-cli", 8, 8),
    ("ollama", 8, 1),
])
def test_zapis_ustawienia_zmienia_limit_biegu(tmp_path, dostawca, wybrane, oczekiwane):
    from automat import konfiguracja, ustawienia_klucze, ustawienia_typy, ustawienia_zapis

    plik = tmp_path / "modele.toml"
    plik.write_text(f'[model]\ndostawca = "{dostawca}"\nmodel = "default"\n', encoding="utf-8")
    klucz = ustawienia_klucze.po_nazwie()["model.pula_ofert"]
    wartosc = ustawienia_typy.parsuj(klucz, [str(wybrane)], klucz.domyslna)
    ustawienia_zapis.zapisz(plik, {klucz.sciezka: wartosc}, litera="M")
    ustawienia = konfiguracja.modele_plik.wczytaj(plik)
    assert PulaModelu.dla_biegu(ustawienia).limit == oczekiwane


def test_szesc_blizniakow_dostaje_jeden_wynik(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from test_cykl_rownolegly import _atrapy_modeli, _oferta_czujki, _przygotuj_srodowisko, SterowanyZegar
    from automat import bezpiecznik, cykl, cykl_rownolegly, konfiguracja
    from automat.magazyn import Magazyn
    from czujka.oferta import Wynik
    from odsiew import dopasowanie_magazyn, koszty, tryb_pracodawcy

    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    monkeypatch.setattr(tryb_pracodawcy, "odczytaj_dla_kanalu", lambda *a, **kw: None)
    monkeypatch.setattr(bezpiecznik, "obciazenie", lambda: 0)
    monkeypatch.setattr(bezpiecznik, "wolna_pamiec_mb", lambda: 10000)
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    stan, atrapy = _atrapy_modeli(SterowanyZegar(0))
    oferty = [
        {**_oferta_czujki("himalayas", f"kopia-{i}", "Senior AI Product Manager", "Fikcyjna Spółka"),
         "lokalizacja": f"Miasto {i}, Polska"}
        for i in range(6)
    ]

    def czujka(sesja, *_):
        wynik = Wynik("himalayas", tabela=625, pobrane=6, oferty=oferty)
        sesja.zapisz_porcje(wynik, oferty)
        return [wynik], 0

    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[])
    bieg = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    bieg.tmp = tmp_path
    try:
        wyniki = cykl_rownolegly.uruchom(bieg, ustawienia=cykl_rownolegly.UstawieniaBiegu(czujka_fn=czujka, **atrapy))
    finally:
        bieg.baza.zamknij()
    assert wyniki["ocena"][0] == "ok", wyniki
    assert len(stan["ocena_wywolania"]) == 1
    magazyn = Magazyn(kon, tylko_odczyt=True)
    try:
        wyniki = [dopasowanie_magazyn.odczytaj(w) for w in magazyn.wiersze_odsiewu(625)]
    finally:
        magazyn.zamknij()
    assert len(wyniki) == 6 and all(w and w["stan"] == "ok" for w in wyniki)
    assert sum(bool(w.get("skopiowano_z")) for w in wyniki) == 5
    assert len({w["procent"] for w in wyniki}) == 1


@pytest.mark.parametrize(("komunikat", "naglowki", "http", "sekundy"), [
    ("", {"retry-after": "120"}, True, 120),
    ("You've hit your usage limit. Try again in 2 minutes.", None, False, 120),
    ("rate limit reached, retry after 1.5s", None, False, 1.5),
])
def test_odmowa_dostawcy_przekazuje_czas_do_kolejki(komunikat, naglowki, http, sekundy):
    from automat.cykl_pula_modelu import sprawdz_odmowe

    pula = PulaModelu(3)
    with pytest.raises(LimitDostawcy) as e:
        pula.oferta(lambda: sprawdz_odmowe(komunikat, naglowki, http_429=http))
    assert e.value.sekundy == sekundy


def test_po_odmowie_wszystkie_oferty_koncza_sie_pojedynczo():
    czas = [0]
    dziennik = []
    pula = PulaModelu(3, zegar=lambda: czas[0], log=dziennik.append)
    pierwsza = Event()
    odmowa = Event()
    rozpoczal = Event()
    aktywne = 0

    def odczekaj(sekundy):
        if sekundy == 42:
            czas[0] += sekundy
        else:
            rzeczywiste_czekanie(sekundy)

    rzeczywiste_czekanie = pula.odczekaj
    pula.odczekaj = odczekaj

    def model(nr):
        nonlocal aktywne
        if not pierwsza.is_set():
            pierwsza.set()
            raise LimitDostawcy(42)
        aktywne += 1
        try:
            assert aktywne == pula.limit == 1
            if nr == 0:
                odmowa.set()
                assert rozpoczal.wait(3)
            return nr
        finally:
            aktywne -= 1

    def oferta(nr):
        if nr:
            rozpoczal.set()
        return pula.oferta(pula.wywolaj, lambda: model(nr))

    with ThreadPoolExecutor(6) as executor:
        pierwszy = executor.submit(oferta, 0)
        assert odmowa.wait(3)
        inne = [executor.submit(oferta, nr) for nr in range(1, 6)]
        assert [f.result() for f in [pierwszy, *inne]] == list(range(6))
    assert len(dziennik) == 1
    assert czas == [42]


def test_slad_i_koszt_naleza_do_wlasciwej_oferty(monkeypatch):
    from automat import slad
    from automat.cykl_pula_modelu import PraceOfert
    from odsiew.ustawienia import brama_modelu

    koszty = brama_modelu.model_koszty
    monkeypatch.setattr(koszty, "UZYCIE", dict.fromkeys(koszty.UZYCIE, 0))
    monkeypatch.setattr(koszty, "RODZAJE", {})
    eksport = {}

    def model(nr):
        with slad.oferta(1, nr), slad.obserwacja("model", typ="generation"):
            koszty.zapisz("ocena", {"usage": {"input_tokens": nr}, "total_cost_usd": nr / 8}, 1, False)

    with slad.bieg("ocena", eksportuj=lambda sesja, _n, _e, wezly: eksport.update({sesja: wezly[0]})):
        with PraceOfert(PulaModelu(3)) as kolejka:
            list(kolejka.wykonaj(model, range(1, 7)))
    assert koszty.UZYCIE["usd"] == 21 / 8
    for nr in range(1, 7):
        assert eksport[f"1/{nr}"].tokeny["input"] == nr
        assert eksport[f"1/{nr}"].koszt_usd == nr / 8
