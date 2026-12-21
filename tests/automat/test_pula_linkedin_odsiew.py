"""LinkedIn w odsiewie i w Dzienniku (D-2026-12-17-02): bez przerwy po sukcesie, jeden stop na proces i cykl, pięć miar w obu trybach.

Testy wołają funkcje w procesie testu; sieć zastępuje atrapa `Http.tekst`, a zegar i usypianie są podmienione.
"""

from __future__ import annotations

import contextlib
import io
import json
from types import SimpleNamespace

import pytest

import pomoc_odsiew as po
from automat import cykl, cykl_linkedin, cykl_rownolegly, konfiguracja, przelicz_pytania_trybu
from automat.magazyn_sqlite import MagazynSqlite
from czujka.http import Blokada
from czujka.oferta import Wynik
from czujka.uruchom import liczby_portali
from odsiew import koszty, opisy, opisy_linkedin, strumien, uruchom as odsiew_uruchom, ustawienia as ust, wiersze
from odsiew.oferta_rekord import POLE_OFERTA_POLA, ZNACZNIK_STARY
from test_cykl_rownolegly import SterowanyZegar, _atrapy_modeli, _przygotuj_srodowisko

STRONA = f'<div class="show-more-less-html__markup">{"Pełny opis stanowiska. " * 60}</div>'
MIARY = ("zapytań: ", "odmów: ", "najdłuższa seria odmów: ", "czas list: ", "czas opisów: ")


def _linkedin(id_: int, **inne) -> dict:
    return po.wiersz(id_, opis="", url=f"https://www.linkedin.com/jobs/view/{440000 + id_}", job_id=str(440000 + id_), **inne)


@pytest.fixture
def siec(monkeypatch):
    """Atrapa sieci LinkedIna: `odpowiedzi` po kolei, potem zawsze strona z opisem; `adresy` to wysłane zapytania."""
    s = SimpleNamespace(odpowiedzi=[], adresy=[])

    def tekst(_self, url, **_):
        s.adresy.append(url)
        odp = s.odpowiedzi.pop(0) if s.odpowiedzi else STRONA
        if isinstance(odp, Exception):
            raise odp
        return odp

    monkeypatch.setattr(opisy_linkedin.Http, "tekst", tekst)
    return s


@pytest.fixture
def przerwy(monkeypatch):
    lista: list[float] = []
    monkeypatch.setattr(opisy.time, "sleep", lista.append)  # ten sam moduł `time` co w dociąganiu i puli
    return lista


@pytest.fixture
def magazyn(tmp_path, monkeypatch):
    """Trzy oferty LinkedIna bez opisu; `rodzaj` ustala, którą drogą odsiewu idą."""
    def zaloz(rodzaj: str):
        po.konfiguracja([_linkedin(i, zrodlo="czujka:linkedin") for i in (1, 2, 3)], katalog=tmp_path)
        mag = MagazynSqlite(ust.KON)
        if rodzaj == "stara":
            mag.zapisz_odsiew(625, [{"id": i, POLE_OFERTA_POLA: ZNACZNIK_STARY} for i in (1, 2, 3)])
        if rodzaj == "ponawiana":
            nieudany = SimpleNamespace(opis_z_dlugoscia=lambda _r: (None, "BŁĄD sieci", 0), uzyte=0)
            for r in mag.wiersze_odsiewu(625):
                mag.zapisz_odsiew(625, [opisy.opisy_nowe.oferta_pobranie.pobierz_i_zloz_wpis(r, dociagacz=nieudany)[1]])
            assert all(opisy.opisy_nowe.do_ponowienia(r) for r in mag.wiersze_odsiewu(625))
        wiersze.MAG = mag
        return mag

    with po.osobna_pula():
        yield zaloz


@pytest.mark.parametrize("odmowy", [0, 2])
@pytest.mark.parametrize("droga", ["strumień cyklu", "krok 0 odsiewu"])
@pytest.mark.parametrize("rodzaj", ["nowa", "ponawiana", "stara"])
def test_odsiew_nie_spi_po_udanym_opisie_z_linkedina(magazyn, siec, przerwy, rodzaj, droga, odmowy):
    mag = magazyn(rodzaj)
    siec.odpowiedzi = [Blokada("HTTP 429") for _ in range(odmowy)]
    if droga == "krok 0 odsiewu":
        with contextlib.redirect_stdout(io.StringIO()):
            assert opisy.dociagnij_opisy()["ok"] == 3
    else:
        ctx = SimpleNamespace(dociagacz_li=opisy_linkedin.Dociagacz(), strona_fn=None, przerwa_fn=None, opisy_ok=0, opisy_blad=0,
                              bieg=SimpleNamespace(dry_run=False))
        for r in mag.wiersze_odsiewu(625):
            strumien._uzupelnij_opis_oferty(mag, 625, r, ctx)
        assert (ctx.opisy_ok, ctx.opisy_blad) == (3, 0)
    assert len(siec.adresy) == 3 + odmowy
    assert przerwy == [3.0] * odmowy


def test_limit_odmow_zatrzymuje_wszystkie_tabele_procesu_i_przechodzi_plikiem_do_nastepnego(tmp_path, magazyn, siec, przerwy):
    magazyn("nowa")
    plik = tmp_path / "linkedin.json"
    wiersz = {"Job URL": "https://www.linkedin.com/jobs/view/440001", "Job ID": "440001"}
    siec.odpowiedzi = [Blokada("HTTP 429") for _ in range(20)]
    with opisy_linkedin.bieg_procesu(plik):
        for _tabela in (625, 624):
            assert opisy_linkedin.Dociagacz().opis(wiersz)[0] is None
    assert len(siec.adresy) == 20
    zapis = opisy_linkedin.odczytaj_bieg(plik)
    assert zapis["zatrzymany"] == "HTTP 429" and "zapytań: 20, odmów: 20, najdłuższa seria odmów: 20" in zapis["podsumowanie"]
    with opisy_linkedin.bieg_procesu(plik):  # następny proces tego samego cyklu
        assert opisy_linkedin.Dociagacz().opis(wiersz)[0] is None
    assert len(siec.adresy) == 20
    assert opisy_linkedin.odczytaj_bieg(plik) == {"podsumowanie": "", "zatrzymany": "HTTP 429"}
    with opisy_linkedin.bieg_procesu():  # nowy cykl pyta od nowa
        assert opisy_linkedin.Dociagacz().opis(wiersz)[0]


def _cykl(tmp_path, oferty=(), **pola):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path, [(625, o) for o in oferty])
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml), na_sucho=False, portal=[],
                           wymus=True, po_kolei=False, **pola)
    return kat, cykl.Cykl(args, konfiguracja.wczytaj(str(automat_toml)), kat / "stan" / "biegi-cyklu.jsonl")


def test_dziennik_cyklu_rownoleglego_ma_miary_dociagania(tmp_path, monkeypatch, siec):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    kat, c = _cykl(tmp_path, [_linkedin(1, zrodlo="czujka:linkedin", pobrano=po_dzis())])
    zegar = SterowanyZegar(0.0)
    siec.odpowiedzi = [Blokada("HTTP 429")]
    c.automat = lambda *_: ("ok", 0, "")
    c._ustawienia_biegu = cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=lambda *_: ([], 0), **_atrapy_modeli(zegar)[1])
    with contextlib.redirect_stdout(io.StringIO()):
        c.uruchom()
    wpisy = [json.loads(w) for w in (kat / "stan" / "biegi-cyklu.jsonl").read_text(encoding="utf-8").splitlines()]
    uwagi = next(w["uwagi"] for w in wpisy if w["krok"] == "odsiew")
    assert "LinkedIn: zapytań: 2, odmów: 1, najdłuższa seria odmów: 1, czas list: 0 s, czas opisów: 0 s" in uwagi


def po_dzis() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_cykl_po_kolei_podaje_miary_czujki_i_odsiewu_oraz_przekazuje_zatrzymanie(tmp_path, monkeypatch):
    _, c = _cykl(tmp_path)
    c.tmp = tmp_path
    miary = "zapytań: 9, odmów: 4, najdłuższa seria odmów: 3, czas list: 8 s, czas opisów: 2 s"
    wejscia_odsiewu = []

    def podproces(arg):
        if arg[0] == "czujka.uruchom":
            w = Wynik("linkedin", podsumowanie=f"LinkedIn: strona 1 z 2 fraz; {miary}", zatrzymany="HTTP 429")
            with open(arg[arg.index("--portale-json") + 1], "w", encoding="utf-8") as f:
                json.dump(liczby_portali([w]), f)
        if arg[0] == "odsiew.uruchom":
            plik = arg[arg.index("--linkedin-json") + 1]
            wejscia_odsiewu.append(opisy_linkedin.odczytaj_bieg(plik)["zatrzymany"])
            opisy_linkedin.zapisz_bieg(plik, miary, "HTTP 429")
        if arg[0] == "automat.przelicz_pytania_trybu":
            with open(arg[arg.index("--wynik-json") + 1], "w", encoding="utf-8") as f:
                json.dump({"przed": 1, "zamkniete": 1, "zostaje": 0, "do_triazu": {"625": [1]}}, f)
        return 0

    monkeypatch.setattr(cykl, "podproces", podproces)
    monkeypatch.setattr(cykl, "pula_do_triazu", lambda _kon, _h: {625: {1}})
    monkeypatch.setattr(cykl, "pula_ponowien", lambda *_: {})
    monkeypatch.setattr(cykl, "pula_pustego_triazu", lambda *_: {})
    monkeypatch.setattr(cykl.logowanie_chatgpt, "wylogowany", lambda _d: False)
    uwagi = [c.czujka()[2], c.odsiew()[2], przelicz_pytania_trybu.krok_cyklu(c, podproces)[2]]
    for u in uwagi:
        assert miary in u and all(m in u for m in MIARY)
    assert wejscia_odsiewu == ["HTTP 429"] * 2
    assert cykl_linkedin.z_miarami(tmp_path, "bez zapytań") == "bez zapytań"  # miary zużyte przez swój krok


def test_proces_odsiewu_bierze_pule_z_argumentu_cyklu(tmp_path, magazyn, siec, przerwy):
    """`odsiew.uruchom --linkedin-json`: zatrzymanie z czujki blokuje dociąganie, a wynik wraca do pliku."""
    magazyn("nowa").zamknij()
    wiersze.MAG = None
    plik = tmp_path / "linkedin.json"
    arg = ["--config", str(tmp_path / "odsiew.toml"), "--tylko-opisy", "--linkedin-json", str(plik)]
    opisy_linkedin.zapisz_bieg(plik, "", "HTTP 429")
    with contextlib.redirect_stdout(io.StringIO()):
        assert odsiew_uruchom.main(arg) == 0
    assert siec.adresy == []
    opisy_linkedin.zapisz_bieg(plik, "", "")
    with contextlib.redirect_stdout(io.StringIO()):
        assert odsiew_uruchom.main(arg) == 0
    assert len(siec.adresy) == 3 and przerwy == []
    assert "zapytań: 3, odmów: 0" in opisy_linkedin.odczytaj_bieg(plik)["podsumowanie"]
