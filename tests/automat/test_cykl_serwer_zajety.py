"""cv-match-241: krok równoległego cyklu czeka na zajęty serwer i rusza dalej, zamiast skończyć się na resztę dnia."""

from __future__ import annotations

import json
import os
import threading
from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import bezpiecznik, cykl, cykl_kolejka, cykl_rownolegly, dziennik, konfiguracja, strona_cykl, strona_dziennik_karty
from automat.strona_dziennik_historia import _wiersz_cyklu
from czujka.oferta import Wynik
from odsiew import koszty, ocena_uruchom_ponowne
from test_cykl_rownolegly import SterowanyZegar, _atrapy_modeli, _oferta_czujki, _przygotuj_srodowisko, _wiersze_db

ZAJETY = 25.1
CZEKA = "czeka: serwer zajęty (obciążenie 25,1 > 24)"
KROKI_Z_BEZPIECZNIKIEM = ("wymogi", "ocena")


@pytest.fixture(autouse=True)
def _bez_sieci_nbp(monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))


class Serwer:
    """Atrapa obciążenia i zegara: `zajmij` krokowi N odczytów, czekanie przesuwa zegar zamiast usypiać."""

    def __init__(self, monkeypatch, zegar):
        self.zegar, self.zamek = zegar, threading.Lock()
        self.zajete: dict[str, int] = {}
        self.czekania: list[tuple[str, float]] = []
        self.przy_czekaniu = None
        monkeypatch.setattr(bezpiecznik, "obciazenie", self.obciazenie)
        monkeypatch.setattr(cykl_kolejka.KoordynatorCyklu, "odczekaj", lambda koord, s: self.odczekaj(koord, s))

    @staticmethod
    def krok() -> str:
        return threading.current_thread().name.removeprefix("cykl-")

    def zajmij(self, krok: str, odczyty: int) -> None:
        with self.zamek:
            self.zajete[krok] = odczyty

    def obciazenie(self) -> float:
        with self.zamek:
            zostalo = self.zajete.get(self.krok(), 0)
            self.zajete[self.krok()] = max(0, zostalo - 1)
        return ZAJETY if zostalo else 1.0

    def odczekaj(self, koord, sekundy: float) -> None:
        self.czekania.append((self.krok(), sekundy))
        if self.przy_czekaniu:
            self.przy_czekaniu(koord, self.krok())
        self.zegar.przesun(sekundy)


def _czujka(ile: int):
    def uruchom(sesja, _kon, _a, _zegar):
        w = Wynik("himalayas", tabela=625, pobrane=ile, oferty=[
            _oferta_czujki("himalayas", f"h-{i}", f"Senior AI PM {i}", f"Firma {i}") for i in range(ile)
        ])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0
    return uruchom


def _bieg(tmp_path, zegar, atrapy, ile=3, watki=()):
    kat, a, cz, od = _przygotuj_srodowisko(tmp_path)
    c = cykl.Cykl(
        SimpleNamespace(config=str(a), czujka=str(cz), odsiew=str(od), na_sucho=False, portal=[], wymus=True, po_kolei=False),
        konfiguracja.wczytaj(str(a)), kat / "stan" / "biegi-cyklu.jsonl",
    )
    c.tmp = tmp_path / "tmp"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(c, ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=_czujka(ile), **atrapy))
    finally:
        for t in watki:  # po przerwaniu wątki jeszcze zapisują wynik kroku do dziennika
            t.join(10)
        c.baza.zamknij()
    wpisy = [json.loads(w) for w in c.dziennik.read_text(encoding="utf-8").splitlines()]
    return kat, c, {w["krok"]: w for w in wpisy}


@pytest.mark.parametrize("krok", KROKI_Z_BEZPIECZNIKIEM)
@pytest.mark.parametrize("kiedy", ["przed_pierwsza", "w_srodku"])
def test_zajety_potem_wolny_liczy_wszystkie_oferty_po_razie(tmp_path, monkeypatch, krok, kiedy):
    zegar = SterowanyZegar(0.0)
    serwer = Serwer(monkeypatch, zegar)
    stan, atrapy = _atrapy_modeli(zegar)
    if kiedy == "przed_pierwsza":
        serwer.zajmij(krok, 4)
    else:
        nazwa = {"wymogi": "model_wymogi", "ocena": "ocen_wymogi"}[krok]
        oryg, raz = atrapy[nazwa], []

        def z_obciazeniem(*a, **kw):
            wynik = oryg(*a, **kw)
            if not kw.get("rozgrzewka") and not raz:
                raz.append(1)
                serwer.zajmij(krok, 4)
            return wynik

        atrapy[nazwa] = z_obciazeniem
    zakonczone_w_czekaniu = []
    serwer.przy_czekaniu = lambda koord, k: zakonczone_w_czekaniu.extend(x for x in {k, "ocena"} if koord.zakonczony(x))

    kat, c, wpisy = _bieg(tmp_path, zegar, atrapy)

    assert serwer.czekania == [(krok, 30)] * 4
    assert zakonczone_w_czekaniu == []
    assert c.statusy["wymogi"] == c.statusy["ocena"] == "ok"
    assert len(stan["wymogi_wywolania"]) == len(stan["ocena_wywolania"]) == 3
    assert all("85%" in r["ocena_wstepna"] for r in _wiersze_db(kat).values())
    assert wpisy[krok]["czas_czekania_s"] >= 120
    assert wpisy[krok]["czas_pracy_s"] < 120


def test_po_czekaniu_bierze_te_sama_oferte_a_odrzuconej_w_tym_czasie_nie_liczy():
    from automat.cykl_czekanie import CzekanieNaSerwer

    serwer = CzekanieNaSerwer(None, "wymogi", None)
    cele = [(625, {"id": 1}), (625, {"id": 2}), (624, {"id": 2})]
    assert serwer.kolejnosc(cele) == cele
    serwer.wstrzymana = (624, 2)
    assert serwer.kolejnosc(cele) == [cele[2], cele[0], cele[1]]
    assert serwer.kolejnosc(cele[:2]) == cele[:2]


@pytest.mark.parametrize("krok", KROKI_Z_BEZPIECZNIKIEM)
def test_przerwanie_cyklu_konczy_czekanie_od_razu(tmp_path, monkeypatch, krok):
    """Prawdziwe `odczekaj` z czekaniem bez końca: bez obudzenia przez przerwanie test by stanął."""
    zegar = SterowanyZegar(0.0)
    stan, atrapy = _atrapy_modeli(zegar)
    czeka = threading.Event()
    monkeypatch.setattr(
        bezpiecznik, "obciazenie",
        lambda: ZAJETY if threading.current_thread().name == f"cykl-{krok}" else 1.0,
    )

    def odczekaj(koord, _s):
        czeka.set()
        assert koord._przerwany.wait(10), "przerwanie nie obudziło czekającego kroku"

    monkeypatch.setattr(cykl_kolejka.KoordynatorCyklu, "odczekaj", odczekaj)
    start_watku = cykl_rownolegly._start_watku
    watki = []

    class WatekZPrzerwaniem:
        def __init__(self, t):
            self.t = t

        def join(self):
            assert czeka.wait(10)
            raise KeyboardInterrupt

    def start(nazwa, fn):
        watki.append(start_watku(nazwa, fn))
        return WatekZPrzerwaniem(watki[-1])

    monkeypatch.setattr(cykl_rownolegly, "_start_watku", start)
    with pytest.raises(KeyboardInterrupt):
        _bieg(tmp_path, zegar, atrapy, watki=watki)
    assert watki and not any(t.is_alive() for t in watki)
    assert not stan[f"{krok}_wywolania"]


def test_odczekaj_budzi_sie_po_przerwaniu():
    koord = cykl_kolejka.KoordynatorCyklu("c")
    koord.przerwij()
    koord.odczekaj(3600)
    assert koord.przerwany()


def test_dziennik_i_pasek_mowia_ze_czeka_a_potem_wracaja_do_liczb(tmp_path):
    from automat.cykl_czekanie import CzekanieNaSerwer

    start = "2026-12-17T09:15:00+00:00"
    (tmp_path / "cykl.lock").write_text(f"{os.getpid()}\n{start}\n", encoding="utf-8")
    koord = cykl_kolejka.KoordynatorCyklu(start, katalog_postepu=tmp_path)
    koord.rozpocznij_krok("wymogi")
    koord.powiadom_nowe("czujka", pobrane=7, liczba=7)
    db = dziennik.otworz(tmp_path / "stan.db")

    def widok() -> tuple[str, ...]:
        akt = strona_cykl.aktywny(db, tmp_path)
        wiersz = _wiersz_cyklu({"kroki": {}, "podsumowanie": {}}, lambda _: "", aktywny=akt)
        pasek = strona_dziennik_karty.stan_paska_cyklu(akt, None, "", lambda _: "")[2]
        return strona_cykl.wskaznik(db, tmp_path).tekst, pasek.replace("&gt;", ">"), wiersz.replace("&gt;", ">")

    odczyty = [25.1, 1.0]
    w_trakcie = []
    koord.odczekaj = lambda _s: w_trakcie.append(widok())
    kon = SimpleNamespace(dane={"potok": {"min_wolna_pamiec_mb": 1, "max_obciazenie": 24}})
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(bezpiecznik, "obciazenie", lambda: odczyty.pop(0))
            assert CzekanieNaSerwer(koord, "wymogi", kon)((625, 1)) == ""
        assert len(w_trakcie) == 1
        assert all(CZEKA in t for t in w_trakcie[0])
        assert f": {CZEKA}." in w_trakcie[0][2]  # podpowiedź kroku w Dzienniku
        assert all("czeka" not in t and "Pobrane 7" in t for t in widok())
    finally:
        db.close()


def test_drugie_sprawdzenie_w_cyklu_czeka_a_osobny_krok_konczy_sie_jak_dotad(monkeypatch):
    monkeypatch.setattr(bezpiecznik, "obciazenie", lambda: ZAJETY)
    sprawdzenia = []
    mag = SimpleNamespace(zapisz_odsiew=lambda _t, _w: True)
    brama = SimpleNamespace(zapytaj_model=lambda *a, **k: None)
    kon = SimpleNamespace(dane={})
    monkeypatch.setattr(ocena_uruchom_ponowne.zapis, "odczytaj", lambda _w: {"pozycje": []})
    monkeypatch.setattr(ocena_uruchom_ponowne, "_przelicz", lambda *_a: {})
    monkeypatch.setattr(ocena_uruchom_ponowne.zapis, "zaktualizuj_wynik", lambda *_a, **_k: {})
    monkeypatch.setattr(ocena_uruchom_ponowne.zapis, "tekst_oceny", lambda *_a: "")
    monkeypatch.setattr(ocena_uruchom_ponowne.zapis, "wpis", lambda *_a: {})
    arg = (mag, [(625, {"id": 1}), (625, {"id": 2})], kon, {1: {}}, "w", "m", brama, {})

    osobno = ocena_uruchom_ponowne.wykonaj_ponowne(*arg)
    assert osobno["status"] == "pominiety" and osobno["pozostalo"] == 2

    w_cyklu = ocena_uruchom_ponowne.wykonaj_ponowne(*arg, sprawdz_serwer=lambda: sprawdzenia.append(1) or "")
    assert w_cyklu["status"] == "ok" and len(sprawdzenia) == 2


def test_watek_oceny_podaje_drugiemu_sprawdzeniu_czekanie_i_liczy_je_jako_czekanie(tmp_path, monkeypatch):
    zegar = SterowanyZegar(0.0)
    serwer = Serwer(monkeypatch, zegar)
    _, atrapy = _atrapy_modeli(zegar)

    def ponowne(*_a, sprawdz_serwer, **_kw):
        serwer.zajmij("ocena", 10)
        assert sprawdz_serwer() == ""
        return {"status": "ok"}

    atrapy["wykonaj_ponowne"] = ponowne
    monkeypatch.setattr(ocena_uruchom_ponowne, "do_ponowienia", lambda *_a: [(625, {"id": 1})])
    _, c, wpisy = _bieg(tmp_path, zegar, atrapy, ile=1)
    assert c.statusy["ocena"] == "ok"
    assert serwer.czekania == [("ocena", 30)] * 10
    assert wpisy["ocena"]["czas_czekania_s"] >= 300 > wpisy["ocena"]["czas_pracy_s"]
