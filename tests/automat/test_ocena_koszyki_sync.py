"""Testy wyrównywania koszyków z bazą faktów przed biegiem oceny wymogów (`odsiew.ocena_uruchom`)."""

from __future__ import annotations

import datetime
import json
import shutil
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from automat import baza_koszyki as bieg
from automat import baza_koszyki_nowe as nowe
from automat import baza_zapis, cykl_ocena
from automat.baza_koszyki_podglad import Podglad, _nazwa, rozpakuj
from odsiew import dopasowanie_magazyn as zapis
from odsiew import ocena_koszyki_sync as sync_mod
from odsiew import ocena_uruchom as ocena_bieg
from odsiew import ocena_wymogow

UMIEJETNOSCI = "10-umiejetnosci/analityka-pomiar.md"
NOWY_FAKT = "**Projektowałem** systemy monitoringu pomp ciepła i paneli solarnych."
DRUGI_FAKT = "**Wdrażam** analizy telemetryczne czujników przemysłowych."


@pytest.fixture(scope="module")
def _baza_z_koszykami(tmp_path_factory):
    dane = shutil.copytree(
        Path(__file__).resolve().parents[2] / "dane/przyklad",
        tmp_path_factory.mktemp("ocena-sync") / "dane",
    )
    brama = Podglad(dane)
    bieg.bieg(None, dane, brama=brama)
    bieg.zatwierdz(dane, data="2026-12-13")
    bieg.bieg(None, dane, brama=brama)
    return dane


class BramaKoszyki:
    """Atrapa bramy dopisującej nowe zdania do koszyka 1, z opcjonalnym błędem lub blokadą."""

    BladModelu = RuntimeError

    def __init__(self, *, blad=None, czekaj_na: Event | None = None, weszla: Event | None = None):
        self.blad = blad
        self.czekaj_na = czekaj_na
        self.weszla = weszla
        self.wejscia: list[tuple[str, str]] = []

    def zapytaj(self, etap, system, tresc, *args, **kwargs):
        assert etap == "baza_koszyki"
        tekst = rozpakuj(tresc)
        nr = int(tekst.split(". ", 1)[0])
        self.wejscia.append((system, tekst))
        if self.weszla is not None:
            self.weszla.set()
        if self.czekaj_na is not None:
            assert self.czekaj_na.wait(3), "test nie zwolnił bramy koszyków"
        if self.blad is not None:
            raise self.blad
        if "Wypisz te, które" in system:
            odp = {"koszyk": _nazwa(system), "zdania": [nr]}
        else:
            odp = {
                "zdania": [{
                    "nr": nr,
                    "najlepszy_koszyk": 1,
                    "pewnosc": 8,
                    "dopisane": True,
                    "powod": "Pasuje do koszyka.",
                }]
            }
        return json.dumps(odp, ensure_ascii=False), {}


class BramaOceny:
    """Atrapa bramy oceny wymogów (pierwsze i drugie sprawdzenie)."""

    def __init__(self, akcje_agenta=(), odpowiedzi_drugie=()):
        self._agenta = list(akcje_agenta)
        self._drugie = list(odpowiedzi_drugie)
        self.wywolania_agenta: list[dict] = []
        self.wywolania_drugie: list[dict] = []

    def uruchom_agenta(self, zadanie, narzedzia="", *, katalog, model=None, wysilek=None, rodzaj="", **kw):
        idx = len(self.wywolania_agenta)
        self.wywolania_agenta.append({"zadanie": zadanie, "model": model, "katalog": katalog})
        akcja = self._agenta[idx]
        if isinstance(akcja, Exception):
            raise akcja
        tresc = akcja if isinstance(akcja, str) else json.dumps(akcja, ensure_ascii=False)
        (Path(katalog) / "ocena.json").write_text(tresc, encoding="utf-8")
        return "Zapisano."

    def zapytaj_model(self, system, tresc, model=None, wysilek=None, system_staly="", **kw):
        idx = len(self.wywolania_drugie)
        self.wywolania_drugie.append({"system": system, "tresc": tresc, "system_staly": system_staly})
        odp = self._drugie[idx]
        if isinstance(odp, Exception):
            raise odp
        return odp if isinstance(odp, str) else json.dumps(odp, ensure_ascii=False)


class MagazynProbny:
    def __init__(self, wiersze):
        self.wiersze = {r["id"]: dict(r) for r in wiersze}
        self.zapisy = []

    def wiersze_odsiewu(self, tab):
        return list(self.wiersze.values())

    def zapisz_odsiew(self, tab, wpisy):
        for wpis in wpisy:
            self.zapisy.append(wpis)
            self.wiersze[wpis["id"]].update(wpis)
        return 0


def _oferta(nr=1, wymog="Projektowanie systemów monitoringu pomp ciepła", **zmiany):
    dzis = datetime.date.today().isoformat()
    return {
        "id": nr,
        "Company": f"Pracodawca {nr}",
        "Job Title": f"Rola {nr}",
        "Posted": dzis,
        "Pobrano": dzis,
        "odsiew_skryptem": json.dumps({"status": "w grze"}),
        "Wymogi": json.dumps({"stan": "ok", "kluczowe": [wymog], "mile_widziane": []}, ensure_ascii=False),
        "Powód odsiewu": "Oferta przeszła odsiew.",
        **zmiany,
    }


def _dopasowanie_stare(wymog: str, znak: str, wersja: str, koszyk_plik: str) -> dict:
    wymogi = [{"typ": "kluczowy", "tekst": wymog}]
    oceny = [{"nr": 1, "koszyk": koszyk_plik, "ocena": znak}]
    wyliczenie = ocena_wymogow.policz(wymogi, oceny)
    return zapis.wynik_oceny(wymogi, {**wyliczenie, "oceny": oceny}, wersja, "m")


def _migawka(dane: Path) -> dict[Path, bytes]:
    return {p.relative_to(dane): p.read_bytes() for p in (dane / "koszyki").rglob("*") if p.is_file()}


def _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, wiersze):
    dane = shutil.copytree(_baza_z_koszykami, tmp_path / "dane")
    mag = MagazynProbny(wiersze)
    kon = SimpleNamespace(
        dane={"okno_dni": 7, "sciezki": {"dane": str(dane)}},
        tabele=[625],
        plik=tmp_path / "automat.toml",
    )
    plik_modeli = tmp_path / "modele.toml"
    plik_modeli.write_text('[model]\ndostawca = "claude-cli"\nmodel = "claude-sonnet-5-5"\n', encoding="utf-8")
    monkeypatch.setenv("CV_MATCH_MODELE", str(plik_modeli))
    import model_ustawienia
    from odsiew.ustawienia import brama_modelu

    ust = model_ustawienia.USTAWIENIA.copy()
    monkeypatch.setattr(model_ustawienia, "USTAWIENIA", ust)
    monkeypatch.setattr(model_ustawienia, "PLIK_MODELI", None)
    monkeypatch.setattr(brama_modelu, "USTAWIENIA", ust)
    monkeypatch.setattr(ocena_bieg, "_konfiguracja", lambda a: (kon, dane, {}, tmp_path / "odsiew.toml"))
    monkeypatch.setattr(ocena_bieg.bezpiecznik, "sprawdz", lambda _: "")
    monkeypatch.setattr(ocena_bieg, "Magazyn", lambda *args, **kwargs: mag)
    return dane, mag, kon


def _pierwszy_koszyk_plik(dane: Path) -> str:
    _, koszyki, _ = bieg.dla_oceny(dane, z_wersja=True)
    from automat.ocena_wymogow_zadanie import slug

    return f"01-{slug(koszyki[0]['koszyk'])}.json"


def test_nowe_zdanie_trafia_do_koszyka_i_ponawia_oferte_w_tym_samym_biegu(tmp_path, monkeypatch, _baza_z_koszykami):
    stara_wersja = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["skrot_zdan"]
    maks_przed = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["maks_nr"]
    koszyk_plik = _pierwszy_koszyk_plik(_baza_z_koszykami)
    wymog = "Projektowanie systemów monitoringu pomp ciepła"
    w1 = _oferta(1, wymog=wymog, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymog, "⚠️", stara_wersja, koszyk_plik), ensure_ascii=False)})
    dane, mag, _ = _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, [w1])

    baza_zapis.dodaj(dane, UMIEJETNOSCI, NOWY_FAKT, zloz=False)
    nowy_nr = maks_przed + 1
    brama_sync = BramaKoszyki()
    brama_oceny = BramaOceny([], [{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [nowy_nr]}]}])

    wynik = ocena_bieg.uruchom([], brama=brama_oceny, brama_koszyki=brama_sync)

    assert wynik["status"] == "ok"
    assert wynik["dopisane_zdania"] == 1
    assert wynik["ponowione_oferty"] == 1
    assert wynik["poprawione_oferty"] == 1
    assert wynik["poprawione_wymogi"] == 1
    assert "blad_koszykow" not in wynik
    assert not any(nowe.roznice(dane).values())
    assert len(brama_sync.wejscia) == 2
    assert len(brama_oceny.wywolania_drugie) == 1
    caly_system = "\n".join(brama_oceny.wywolania_drugie[0]["system_staly"]) + "\n" + brama_oceny.wywolania_drugie[0]["system"]
    assert "monitoringu pomp ciepła" in caly_system
    nowa_wersja = bieg.odczytaj(dane / "koszyki/koszyki.json")["skrot_zdan"]
    assert nowa_wersja != stara_wersja
    dop = zapis.odczytaj(mag.wiersze[1])
    assert dop["procent"] == 100
    assert dop["wersja_koszykow"] == nowa_wersja

    # Drugi bieg bez różnic nie woła modelu dopisującego ani oceniającego i nie pokazuje 0.
    brama_sync2 = BramaKoszyki()
    brama_oceny2 = BramaOceny([], [])
    wynik2 = ocena_bieg.uruchom([], brama=brama_oceny2, brama_koszyki=brama_sync2)
    assert wynik2["status"] == "ok"
    assert "dopisane_zdania" not in wynik2
    assert brama_sync2.wejscia == []
    assert brama_oceny2.wywolania_agenta == []
    assert brama_oceny2.wywolania_drugie == []


def test_bez_roznic_nie_wola_modelu_dopisujacego_przy_nowej_ofercie(tmp_path, monkeypatch, _baza_z_koszykami):
    koszyk_plik = _pierwszy_koszyk_plik(_baza_z_koszykami)
    w1 = _oferta(1)
    dane, mag, _ = _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, [w1])
    brama_sync = BramaKoszyki()
    brama_oceny = BramaOceny([[{"nr": 1, "koszyk": koszyk_plik, "ocena": "✅"}]], [])

    wynik = ocena_bieg.uruchom([], brama=brama_oceny, brama_koszyki=brama_sync)

    assert wynik["status"] == "ok"
    assert wynik["ocenione"] == 1
    assert "dopisane_zdania" not in wynik
    assert brama_sync.wejscia == []
    assert len(brama_oceny.wywolania_agenta) == 1
    assert zapis.odczytaj(mag.wiersze[1])["procent"] == 100


def test_blad_dopisywania_ocenia_na_starych_koszykach_i_nastepny_bieg_ponawia(tmp_path, monkeypatch, _baza_z_koszykami):
    stara_wersja = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["skrot_zdan"]
    maks_przed = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["maks_nr"]
    koszyk_plik = _pierwszy_koszyk_plik(_baza_z_koszykami)
    wymog = "Projektowanie systemów monitoringu pomp ciepła"
    w1 = _oferta(1, wymog=wymog)
    w2 = _oferta(2, wymog=wymog, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymog, "⚠️", stara_wersja, koszyk_plik), ensure_ascii=False)})
    dane, mag, _ = _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, [w1, w2])
    baza_zapis.dodaj(dane, UMIEJETNOSCI, NOWY_FAKT, zloz=False)

    brama_blad = BramaKoszyki(blad=RuntimeError("limit konta"))
    brama_oceny = BramaOceny([[{"nr": 1, "koszyk": koszyk_plik, "ocena": "✅"}]], [])

    wynik = ocena_bieg.uruchom([], brama=brama_oceny, brama_koszyki=brama_blad)

    assert wynik["status"] == "ok"
    assert wynik["ocenione"] == 1
    assert wynik["ponowione_oferty"] == 0
    assert "dopisane_zdania" not in wynik
    assert "nie trafiły do koszyków" in wynik["blad_koszykow"]
    assert "limit konta" in wynik["blad_koszykow"]
    assert zapis.odczytaj(mag.wiersze[1])["wersja_koszykow"] == stara_wersja
    assert len(nowe.roznice(dane)["nowe"]) == 1

    # Następny bieg ponawia dopisywanie mimo statusu „błąd” w stan.json.
    nowy_nr = maks_przed + 1
    brama_ok = BramaKoszyki()
    brama_oceny2 = BramaOceny([], [{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [nowy_nr]}]}])
    wynik2 = ocena_bieg.uruchom([], brama=brama_oceny2, brama_koszyki=brama_ok)

    assert wynik2["status"] == "ok"
    assert wynik2["dopisane_zdania"] == 1
    assert "blad_koszykow" not in wynik2
    assert wynik2["ponowione_oferty"] == 1
    assert wynik2["poprawione_oferty"] == 1
    assert not any(nowe.roznice(dane).values())


def test_zajeta_blokada_czeka_bez_limitu_i_nie_dubluje_biegu(tmp_path, monkeypatch, _baza_z_koszykami):
    stara_wersja = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["skrot_zdan"]
    maks_przed = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["maks_nr"]
    koszyk_plik = _pierwszy_koszyk_plik(_baza_z_koszykami)
    wymog = "Projektowanie systemów monitoringu pomp ciepła"
    w1 = _oferta(1, wymog=wymog, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymog, "⚠️", stara_wersja, koszyk_plik), ensure_ascii=False)})
    dane, mag, _ = _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, [w1])
    baza_zapis.dodaj(dane, UMIEJETNOSCI, NOWY_FAKT, zloz=False)

    weszla_pierwsza = Event()
    zwolnij_pierwsza = Event()
    czeka_druga = Event()
    oryginal_czekaj = sync_mod.czekaj_na_blokade

    def sledz_czekanie(cel):
        czeka_druga.set()
        oryginal_czekaj(cel)

    monkeypatch.setattr(sync_mod, "czekaj_na_blokade", sledz_czekanie)

    brama_pierwsza = BramaKoszyki(czekaj_na=zwolnij_pierwsza, weszla=weszla_pierwsza)
    brama_druga = BramaKoszyki()
    brama_oceny = BramaOceny([], [{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [maks_przed + 1]}]}])

    bledy_watku = []
    wynik_box: list[dict] = []

    def watek_sync():
        try:
            nowe.synchronizuj(None, dane, brama=brama_pierwsza)
        except BaseException as exc:  # noqa: BLE001
            bledy_watku.append(exc)

    def watek_oceny():
        wynik_box.append(ocena_bieg.uruchom([], brama=brama_oceny, brama_koszyki=brama_druga))

    t1 = Thread(target=watek_sync)
    t1.start()
    assert weszla_pierwsza.wait(2), "pierwszy bieg nie przejął blokady"

    t2 = Thread(target=watek_oceny)
    t2.start()
    assert czeka_druga.wait(2), "ocena nie weszła w oczekiwanie na blokadę"
    assert t2.is_alive() and not wynik_box

    zwolnij_pierwsza.set()
    t1.join(timeout=3)
    t2.join(timeout=3)
    assert not t1.is_alive() and not t2.is_alive()
    assert not bledy_watku
    assert len(wynik_box) == 1
    wynik = wynik_box[0]
    assert wynik["status"] == "ok"
    assert brama_druga.wejscia == []
    assert len(brama_pierwsza.wejscia) == 2
    assert wynik["ponowione_oferty"] == 1
    assert wynik["poprawione_oferty"] == 1
    assert zapis.odczytaj(mag.wiersze[1])["procent"] == 100


def test_zajeta_blokada_po_bledzie_innego_procesu_nie_dubluje_i_raportuje(tmp_path, monkeypatch, _baza_z_koszykami):
    stara_wersja = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["skrot_zdan"]
    koszyk_plik = _pierwszy_koszyk_plik(_baza_z_koszykami)
    w1 = _oferta(1)
    dane, mag, _ = _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, [w1])
    baza_zapis.dodaj(dane, UMIEJETNOSCI, NOWY_FAKT, zloz=False)

    weszla = Event()
    zwolnij = Event()
    czeka = Event()
    oryginal_czekaj = sync_mod.czekaj_na_blokade

    def sledz(cel):
        czeka.set()
        oryginal_czekaj(cel)

    monkeypatch.setattr(sync_mod, "czekaj_na_blokade", sledz)
    brama_pierwsza = BramaKoszyki(blad=RuntimeError("awaria API"), czekaj_na=zwolnij, weszla=weszla)
    brama_druga = BramaKoszyki()
    brama_oceny = BramaOceny([[{"nr": 1, "koszyk": koszyk_plik, "ocena": "✅"}]], [])
    wynik_box: list[dict] = []

    def watek_sync():
        try:
            nowe.synchronizuj(None, dane, brama=brama_pierwsza)
        except RuntimeError:
            pass

    t1 = Thread(target=watek_sync)
    t1.start()
    assert weszla.wait(2)
    t2 = Thread(target=lambda: wynik_box.append(ocena_bieg.uruchom([], brama=brama_oceny, brama_koszyki=brama_druga)))
    t2.start()
    assert czeka.wait(2)
    zwolnij.set()
    t1.join(timeout=3)
    t2.join(timeout=3)
    assert not t1.is_alive() and not t2.is_alive()
    wynik = wynik_box[0]
    assert wynik["status"] == "ok"
    assert wynik["ocenione"] == 1
    assert brama_druga.wejscia == []
    assert "nie trafiły do koszyków" in wynik["blad_koszykow"]
    assert "awaria API" in wynik["blad_koszykow"]
    assert zapis.odczytaj(mag.wiersze[1])["wersja_koszykow"] == stara_wersja


def test_na_sucho_nie_zmienia_koszykow_i_podaje_zdania_oraz_oferty_do_ponowienia(
    tmp_path, monkeypatch, _baza_z_koszykami, capsys
):
    stara_wersja = bieg.odczytaj(_baza_z_koszykami / "koszyki/koszyki.json")["skrot_zdan"]
    koszyk_plik = _pierwszy_koszyk_plik(_baza_z_koszykami)
    wymog = "Projektowanie systemów monitoringu pomp ciepła"
    wiersze = [
        _oferta(1, wymog=wymog),  # nowa oferta do oceny
        _oferta(2, wymog=wymog, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymog, "⚠️", stara_wersja, koszyk_plik), ensure_ascii=False)}),
        _oferta(3, wymog=wymog, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymog, "❌", stara_wersja, koszyk_plik), ensure_ascii=False)}),
        _oferta(4, wymog=wymog, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymog, "✅", stara_wersja, koszyk_plik), ensure_ascii=False)}),
    ]
    dane, mag, _ = _przygotuj(tmp_path, monkeypatch, _baza_z_koszykami, wiersze)
    baza_zapis.dodaj(dane, UMIEJETNOSCI, NOWY_FAKT, zloz=False)
    baza_zapis.dodaj(dane, UMIEJETNOSCI, DRUGI_FAKT, zloz=False)

    przed = _migawka(dane)
    brama_sync = BramaKoszyki()
    brama_oceny = BramaOceny([], [])

    wynik = ocena_bieg.uruchom(["--na-sucho"], brama=brama_oceny, brama_koszyki=brama_sync)
    wyjscie = capsys.readouterr().out

    assert wynik == {
        "status": "na_sucho",
        "oferty": 1,
        "zdania_do_dopisania": 2,
        "oferty_do_ponowienia": 2,
    }
    assert _migawka(dane) == przed
    assert brama_sync.wejscia == []
    assert brama_oceny.wywolania_agenta == []
    assert brama_oceny.wywolania_drugie == []
    assert not mag.zapisy
    assert "2" in wyjscie


@pytest.mark.parametrize(("dopisane", "oczekiwane"), [
    (0, None),
    (1, "dopisano do koszyków: 1 zdanie"),
    (3, "dopisano do koszyków: 3 zdania"),
    (13, "dopisano do koszyków: 13 zdań"),
])
def test_dziennik_cyklu_podaje_dopisane_zdania_bez_zera(dopisane, oczekiwane):
    wynik = {"status": "ok", "ocenione": 0, "bez_procentu": 0}
    if dopisane:
        wynik["dopisane_zdania"] = dopisane
    opis = cykl_ocena._opis(wynik, 5.0)
    if oczekiwane is None:
        assert "dopisano do koszyków" not in opis
    else:
        assert oczekiwane in opis


def test_dziennik_cyklu_podaje_blad_koszykow_i_na_sucho():
    opis_bledu = cykl_ocena._opis(
        {
            "status": "ok",
            "ocenione": 2,
            "bez_procentu": 0,
            "blad_koszykow": "Nowe zdania nie trafiły do koszyków: limit konta.",
        },
        7.0,
    )
    assert "oceniono: 2" in opis_bledu
    assert "Nowe zdania nie trafiły do koszyków: limit konta." in opis_bledu

    opis_sucho = cykl_ocena._opis(
        {"status": "na_sucho", "oferty": 1, "zdania_do_dopisania": 4, "oferty_do_ponowienia": 9},
        1.0,
    )
    assert "ofert do oceny: 1" in opis_sucho
    assert "zdań do dopisania: 4" in opis_sucho
    assert "ofert do drugiego sprawdzenia: 9" in opis_sucho
