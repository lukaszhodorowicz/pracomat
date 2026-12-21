"""Równoległe kroki zapisujące `Powód odsiewu` nie nadpisują swoich zmian wyścigiem odczyt-zapis (cv-match-226).

Reguła z przeglądu e9e40d4: kanał (NIEOCENIONA przy `BladModelu`, odrzucenie `WYGASŁA` i `geo BLOKADA`),
ocena dopasowania i drugie sprawdzenie (`wykonaj_ponowne`) czytają bieżący wiersz, sprawdzają stan oferty
i zapisują pod wspólnym zamkiem `KoordynatorCyklu.zamek_oferty`. Każdy przypadek sprawdzany jest w obu
kolejnościach: krok wstrzymany barierą `threading.Event` tuż po odczycie wiersza, drugi krok rusza w tej chwili.
Test nie czeka na czas: drugi krok próbuje przejąć prawdziwy zamek bez blokowania i sygnalizuje zdarzeniem,
że zastał go zajętego (D-2026-12-05-51).
"""

from __future__ import annotations

import threading

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat.cykl_kolejka import KoordynatorCyklu
from automat.dopasowanie_wymogow import BRAK
from odsiew import dopasowanie_magazyn as dop_zapis
from odsiew import kanal_uruchom, ocena_uruchom_ponowne as ponowne_mod, zapis_oceny
from odsiew.nieocenione import NIEOCENIONA
from odsiew.ustawienia import brama_modelu

TAB, ID = 1, 7
POWOD_ODSIEWU = "Senior PM w produkcie AI, zdalnie z Polski."


class ZamekZSygnalem:
    """Prawdziwy zamek koordynatora; wejście najpierw próbuje go przejąć bez czekania i sygnalizuje, gdy jest zajęty."""

    def __init__(self, zamek):
        self._zamek = zamek
        self.zastal_zajety = threading.Event()

    def __enter__(self):
        if not self._zamek.acquire(blocking=False):
            self.zastal_zajety.set()
            self._zamek.acquire()
        return self

    def __exit__(self, *_exc):
        self._zamek.release()


class MagazynZBariera:
    """Magazyn w pamięci; wątek o nazwie `wstrzymaj` zatrzymuje się w `wiersz()` po odczycie, aż test go zwolni."""

    def __init__(self, wiersz: dict):
        self.wiersze = {(TAB, ID): dict(wiersz)}
        self._zamek = threading.Lock()
        self.wstrzymaj: str | None = None
        self.odczytano = threading.Event()
        self.zwolnij = threading.Event()

    def wiersz(self, tab: int, row_id: int) -> dict:
        with self._zamek:
            w = dict(self.wiersze[(tab, row_id)])
        if threading.current_thread().name == self.wstrzymaj:
            self.odczytano.set()
            assert self.zwolnij.wait(5.0)
        return {
            "id": row_id, "tab": tab, "triaz": w.get("Triaż", ""), "powod_odsiewu": w.get("Powód odsiewu", ""),
            "status": w.get("Status aplikacji", ""),
        }

    def zapisz_odsiew(self, tab: int, wpisy: list[dict]) -> list:
        with self._zamek:
            for wpis in wpisy:
                self.wiersze[(tab, wpis["id"])].update({k: v for k, v in wpis.items() if k != "id"})
        return []

    @property
    def stan(self) -> dict:
        return self.wiersze[(TAB, ID)]


def _wiersz_po_odsiewie() -> dict:
    return {"id": ID, "Triaż": "KANDYDAT", "Powód odsiewu": POWOD_ODSIEWU, "Status aplikacji": "", "Company": "Firma Testowa"}


def _wynik_oceny(procent: int = 80) -> dict:
    return {
        "stan": "ok", "procent": procent,
        "liczby": {"mocne": 1, "czesciowe": 0, "braki": 1, "nie_dotyczy": 0},
        "pozycje": [
            {"nr": 1, "typ": "wymagane", "wymog": "Roadmapa produktu", "koszyk": "Produkt AI", "znak": BRAK},
        ],
        "hash_wymogow": "h", "wersja_koszykow": "w1", "model": "atrapa",
    }


def _zwiad(rodzaj: str):
    def zwiad(_o):
        if rodzaj == "nieoceniona":
            raise brama_modelu.BladModelu("limit agenta 600 s")
        if rodzaj == "wygasla":
            return {"zyje": False, "dowody": ["ogłoszenie zamknięte"], "ats": "pracuj"}
        return {"zyje": True, "geo": "BLOKADA", "dowody": ["tylko kandydaci z USA"], "ats": "greenhouse"}
    return zwiad


def _krok_kanalu(mag, wiersz, rodzaj, zamek):
    kanal_uruchom.szukaj_kanalu_oferty(
        mag, TAB, wiersz, zwiad_fn=_zwiad(rodzaj), dzis="2026-12-17",
        auto_odrzut={"wygasla", "blokada_geo"}, zamek=zamek,
    )


def _krok_oceny(mag, wiersz, zamek):
    wynik = _wynik_oceny()
    zapis_oceny.zapisz_ocene(mag, TAB, wiersz, wynik, dop_zapis.tekst_oceny(wynik), zamek=zamek)


def _krok_ponowny(mag, wiersz, zamek, monkeypatch):
    monkeypatch.setattr(ponowne_mod.bezpiecznik, "sprawdz", lambda _p: None)
    monkeypatch.setattr(ponowne_mod, "sprawdz_wymogi", lambda *a, **k: {1: {"znak": BRAK}})
    monkeypatch.setattr(ponowne_mod, "_przelicz", lambda poz, _p: {"procent": 75, "liczby": {}})
    stary = _wynik_oceny(60)
    zrzut = dict(wiersz)
    zrzut[dop_zapis.KOLUMNA] = dop_zapis.wpis(stary, dop_zapis.tekst_oceny(stary), POWOD_ODSIEWU)[dop_zapis.KOLUMNA]
    zrzut["Powód odsiewu"] = POWOD_ODSIEWU
    brama = type("Brama", (), {"zapytaj_model": staticmethod(lambda *a, **k: "")})()
    kon = type("Kon", (), {"dane": {}})()
    ponowne_mod.wykonaj_ponowne(
        mag, [(TAB, zrzut)], kon, {1: {"tekst": "Prowadziłem roadmapę."}}, "w2", "atrapa", brama, {}, zamek=zamek,
    )


def _sprawdz_niezmienniki(stan: dict, rodzaj: str, ocena_przed_kanalem: bool) -> None:
    powod = stan["Powód odsiewu"]
    if rodzaj == "nieoceniona":
        assert stan["Triaż"] == NIEOCENIONA
        assert powod == "Zwiad kanału czeka na ponowienie"
        return
    dowod = "Kanał: ogłoszenie zamknięte" if rodzaj == "wygasla" else "Geo: tylko kandydaci z USA"
    assert stan["Status aplikacji"].startswith("ODRZUCONE")
    assert powod.startswith(POWOD_ODSIEWU)
    assert dowod in powod, powod
    if ocena_przed_kanalem:
        assert "Ocena: " in powod, powod
        assert powod.index("Ocena: ") < powod.index(dowod)


@pytest.mark.parametrize("krok_oceny", ["ocena", "ponowne"])
@pytest.mark.parametrize(
    ("wstrzymany", "rodzaj"),
    # zapis NIEOCENIONA nie czyta wiersza, więc kanału nie ma czego wstrzymać po odczycie
    [("ocena", "nieoceniona"), ("ocena", "wygasla"), ("ocena", "geo_blokada"), ("kanal", "wygasla"), ("kanal", "geo_blokada")],
)
def test_kanal_ocena_i_drugie_sprawdzenie_nie_nadpisuja_powodu_odsiewu(monkeypatch, krok_oceny, rodzaj, wstrzymany):
    wiersz = _wiersz_po_odsiewie()
    mag = MagazynZBariera(wiersz)
    zamek = ZamekZSygnalem(KoordynatorCyklu("cykl-test", na_sucho=True).zamek_oferty)
    mag.wstrzymaj = wstrzymany

    def ocena():
        if krok_oceny == "ocena":
            _krok_oceny(mag, wiersz, zamek)
        else:
            _krok_ponowny(mag, wiersz, zamek, monkeypatch)

    watki = {
        "ocena": threading.Thread(target=ocena, name="ocena"),
        "kanal": threading.Thread(target=_krok_kanalu, args=(mag, wiersz, rodzaj, zamek), name="kanal"),
    }
    drugi = "kanal" if wstrzymany == "ocena" else "ocena"
    watki[wstrzymany].start()
    assert mag.odczytano.wait(5.0), "wstrzymany krok nie doszedł do odczytu wiersza"
    przed = dict(mag.stan)
    watki[drugi].start()
    assert zamek.zastal_zajety.wait(5.0), "drugi krok nie próbował wejść pod zamek trzymany przez pierwszy"
    assert mag.stan == przed, "drugi krok zapisał ofertę, gdy pierwszy trzymał odczytany wiersz"
    mag.zwolnij.set()
    for w in watki.values():
        w.join(5.0)
        assert not w.is_alive()

    _sprawdz_niezmienniki(mag.stan, rodzaj, ocena_przed_kanalem=(wstrzymany == "ocena"))
    if wstrzymany == "kanal" and rodzaj != "nieoceniona":
        # oferta odrzucona przez kanał nie dostaje oceny, tak jak po kolei (ocena pomija oferty ze statusem)
        assert "Ocena: " not in mag.stan["Powód odsiewu"]
        assert dop_zapis.KOLUMNA not in mag.stan


@pytest.mark.parametrize("krok_oceny", ["ocena", "ponowne"])
def test_ocena_po_nieocenionej_zachowuje_powod_ponowienia(monkeypatch, krok_oceny):
    """Kanał zapisał NIEOCENIONA przed oceną: ocena zapisuje procent, ale nie nadpisuje powodu ponowienia."""
    wiersz = _wiersz_po_odsiewie()
    mag = MagazynZBariera(wiersz)
    zamek = KoordynatorCyklu("cykl-test", na_sucho=True).zamek_oferty
    _krok_kanalu(mag, wiersz, "nieoceniona", zamek)
    if krok_oceny == "ocena":
        _krok_oceny(mag, wiersz, zamek)
    else:
        _krok_ponowny(mag, wiersz, zamek, monkeypatch)
    assert mag.stan["Triaż"] == NIEOCENIONA
    assert mag.stan["Powód odsiewu"] == "Zwiad kanału czeka na ponowienie"
    assert dop_zapis.KOLUMNA in mag.stan


def test_zapisz_ocene_bez_zamka_dla_krokow_osobnych():
    """Kroki uruchamiane osobno (bez koordynatora) zapisują ocenę jak dotąd, dopisując ją do bieżącego powodu."""
    wiersz = _wiersz_po_odsiewie()
    mag = MagazynZBariera(wiersz)
    wynik = _wynik_oceny()
    assert zapis_oceny.zapisz_ocene(mag, TAB, wiersz, wynik, dop_zapis.tekst_oceny(wynik)) == zapis_oceny.ZAPISANA
    assert mag.stan["Powód odsiewu"].startswith(POWOD_ODSIEWU + "\n\nOcena: ")
