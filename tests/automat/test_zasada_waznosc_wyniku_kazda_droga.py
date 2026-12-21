"""Zasada z AGENTS.md (Lekcje z odrzuceń, Testy): ważność zapisanego wyniku sprawdza każda droga, która go zwraca.

Kopia ogłoszenia bierze gotowy wynik innej kopii czterema krokami (odczyt pól modelem, wymogi, kanał, procent),
a każdy krok ma kilka rzeczywistych dróg: samodzielny bieg kroku i wątek równoległego cyklu (oraz samodzielny
odsiew dla kanału i procentu). Test uruchamia każdą drogę tak jak program: droga sama czyta ustawienia, model
i szablony, sama wyznacza sygnaturę ważności i sama sięga po wynik zapisany w magazynie. W magazynie (atrapa
w pamięci) leży wzorzec z wynikiem zapisanym przy starej wersji zależności; potem zmienia się jedna zależność
i stary wynik nie może trafić do zapisu kopii. Przy niezmienionych zależnościach ta sama droga bierze gotowy
wynik bez wywołania modelu, więc test nie przechodzi przez to, że droga nigdy niczego nie bierze.

Wzorzec ma status wysłanej oferty: żaden krok nie liczy go od nowa, zostaje wyłącznie źródłem gotowego wyniku.

Stary wynik trafia do drogi każdym miejscem, z którego ją czyta: odczyt pól z indeksu zbudowanego przez drogę,
z indeksu biegu już wypełnionego przez wzorzec, z indeksu startu zbudowanego przy poprzedniej sygnaturze oraz
z wierszy magazynu (`zrodla`); procent z wzorców magazynu i z wzorców dodanych w biegu (`Wzorce.dodaj`), w ocenie
samodzielnej i w cyklu obiema gałęziami (funkcja oceny w ustawieniach biegu oraz brama modelu).

Test pada, gdy którakolwiek droga pominie porównanie choćby jednej zależności (także przez niewyznaczenie
albo nieprzekazanie sygnatury) oraz gdy sygnatura ważności zyska zależność, której nie zmienia żaden przypadek.
Dane zmyślone, atrapy modeli i magazynu w procesie testu, bez serwera, sieci i bazy.
"""

from __future__ import annotations

import datetime
import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from automat import bezpiecznik, cykl_etap_wymogi, cykl_etapy_ocena, polityka_oceny
from automat.cykl_kolejka import KoordynatorCyklu
from automat.cykl_pula_modelu import PulaModelu
from automat.cykl_rownolegly import UstawieniaBiegu
from automat.magazyn_wspolne import POLA_ODSIEWU, POLE_STATUSU
from odsiew import (
    dopasowanie_magazyn,
    duble,
    kanal_uruchom,
    kopie,
    kopie_wyniki,
    model_krok,
    ocena_uruchom,
    ocena_uruchom_ponowne,
    opisy,
    opisy_linkedin,
    po_odsiewie,
    prompty,
    skrypt_zapis,
    strumien,
    ustawienia as ust,
    wiersze as wiersze_mod,
    wymogi_magazyn,
    wymogi_uruchom,
    wymogi_wynik,
)
from odsiew.model_decyzje import STANOWISKO
from odsiew.model_pol import klient, szablon as szablon_mod
from odsiew.oferta_rekord import POLE_OFERTA_POLA, spakuj_pola
from odsiew.przebieg import Bieg
from odsiew.skrypt_ocena import ocena as ocena_kryterium
from odsiew.ustawienia import brama_modelu
from odsiew.wymogi_wynik import jako_lista

TAB = 625
ZRODLO = f"{TAB}/1"
DZIS = "2026-12-18"
POTOK = {"min_wolna_pamiec_mb": 1, "max_obciazenie": 1000.0}
OPIS = "Budujesz potoki danych w Pythonie i dbasz o ich jakość. Praca zdalna z Polski, umowa B2B. " * 3


def _wiersz(nr: int, miasto: str, **pola) -> dict:
    return {
        "id": nr,
        "Company": "Przykładowa Firma Sp. z o.o.",
        "Job Title": "Inżynier danych",
        "Job Description": OPIS,
        "Location": miasto,
        "Job URL": f"https://oferty.example.test/praca/{nr}",
        "Pobrano": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "Triaż": "KANDYDAT",
        "Powód odsiewu": "odsiew: kryteria z ustawień konta przeszły",
        POLE_OFERTA_POLA: spakuj_pola({
            "tytul": "Inżynier danych", "firma": "Przykładowa Firma Sp. z o.o.", "lokalizacja": miasto,
            "metoda_pobrania": "test",
        }),
        **pola,
    }


def _w_grze(*oceny) -> str:
    return json.dumps({"status": "w grze", "odsiew": list(oceny)}, ensure_ascii=False)


PRZESZLO = {"kryterium": STANOWISKO, "decyzja": "przechodzi", "powod": "ok", "cytat": "", "krok": "model"}
NIE_WIEM = {"kryterium": STANOWISKO, "decyzja": "nie wiem", "powod": "brak", "cytat": "", "krok": 7}


def _wzorzec(**pola) -> dict:
    """Oferta już wysłana: krok jej nie liczy, ale jej zapisany wynik jest dla kopii gotowym wynikiem."""
    return _wiersz(1, "Warszawa", **{POLE_STATUSU: "WYSŁANE 2026-12-10", skrypt_zapis.POLE: _w_grze(PRZESZLO), **pola})


def _kopia(**pola) -> dict:
    return _wiersz(2, "Kraków", **{skrypt_zapis.POLE: _w_grze(PRZESZLO), **pola})


class Magazyn:
    """Magazyn w pamięci z tym samym podziałem co prawdziwy: wiersze bez statusu do kroków, wszystkie do kopii."""

    def __init__(self, *wiersze: dict):
        self.wiersze = {w["id"]: dict(w) for w in wiersze}

    def wiersze_odsiewu(self, tab, wyslane=False):
        if wyslane or tab != TAB:
            return []
        return [dict(w) for w in self.wiersze.values() if not str(w.get(POLE_STATUSU) or "").strip()]

    def wiersze_kopii(self, tab):
        return [dict(w) for w in self.wiersze.values()] if tab == TAB else []

    def wiersz(self, tab, row_id):
        raise KeyError(row_id)  # kroki wracają wtedy do odczytanego wiersza

    def zapisz_odsiew(self, tab, wpisy):
        for wpis in wpisy:
            self.wiersze[wpis["id"]].update(wpis)
        return 0

    def kopia(self) -> dict:
        return self.wiersze[2]


class Wywolania(list):
    """Lista wywołań atrapy modelu (pusta = droga wzięła gotowy wynik)."""


def _przypadki(zmiany: dict) -> list:
    return [pytest.param(k, v, id=k) for k, v in zmiany.items()] + [pytest.param(None, None, id="bez-zmian")]


def _stare_nowe(baza: dict, zaleznosc, wartosc) -> tuple[dict, dict]:
    return baza, ({**baza, zaleznosc: wartosc} if zaleznosc else baza)


@pytest.fixture(autouse=True)
def _wspolne(monkeypatch, tmp_path):
    """Wolny serwer w odczytach bezpiecznika (logika progów zostaje) i kopie włączone w ustawieniach konta."""
    monkeypatch.setattr(bezpiecznik, "wolna_pamiec_mb", lambda: 64000)
    monkeypatch.setattr(bezpiecznik, "obciazenie", lambda: 0.1)
    monkeypatch.setattr(ust, "DZIS", DZIS, raising=False)
    monkeypatch.setattr(ust, "TABELE", [TAB], raising=False)
    monkeypatch.setattr(ust, "KATALOG", tmp_path, raising=False)
    monkeypatch.setattr(ust, "DANE_CZUJKI", {}, raising=False)
    monkeypatch.setattr(ust, "FIRMY_BLOKOWANE", [], raising=False)
    monkeypatch.setattr(wiersze_mod, "NA_SUCHO", False)


def _dane_konta(**sekcje) -> dict:
    return {"ocena": {"uzyj_oceny_dubla": True}, **sekcje}


def _cykl(tmp_path):
    kon = SimpleNamespace(dane={"potok": POTOK, "okno_dni": 7}, tabele=[TAB], katalog=tmp_path)
    return SimpleNamespace(
        kon=kon, a=SimpleNamespace(na_sucho=False), okno_godzin=lambda: 24, statusy={},
        zapisz=lambda *a, **k: None,
    )


def _koordynator(*zakonczone: str) -> KoordynatorCyklu:
    koord = KoordynatorCyklu("test-waznosc")
    koord.pula_modelu = PulaModelu(1)
    for krok in zakonczone:
        koord.zakoncz_krok(krok, "ok")
    return koord


# --- Odczyt pól modelem lokalnym.

BAZA_MODELU = {
    "szablon": {"miasto": "", "tryb": ""},
    "przyklady": [],
    "odsiew": {"prog_pewnosci": 0.5},
    "odsiew_skrypt": {"min_opis": 200},
    "kandydat": {"kraj": "Polska"},
    "adres": "http://127.0.0.1:8080",
    "nazwa": "model-a",
}
ZMIANY_MODELU = {
    "szablon": {"miasto": "", "tryb": "", "pensja": ""},
    "przyklady": [("Praca zdalna w Gdańsku.", {"miasto": "Gdańsk", "tryb": "zdalna"})],
    "odsiew": {"prog_pewnosci": 0.7},
    "odsiew_skrypt": {"min_opis": 400},
    "kandydat": {"kraj": "Niemcy"},
    "adres": "http://127.0.0.1:8081",
    "nazwa": "model-b",
}
STARE_WARTOSCI = {"miasto": "Warszawa", "tryb": "hybrydowa"}
NOWE_WARTOSCI = {"miasto": "Kraków", "tryb": "zdalna"}


def _ustaw_model(p: dict, monkeypatch) -> Wywolania:
    """Ustawienia konta, szablon i serwer modelu w stanie `p`; zwraca listę wywołań modelu."""
    wyw = Wywolania()
    monkeypatch.setattr(ust, "DANE", _dane_konta(odsiew=p["odsiew"], odsiew_skrypt=p["odsiew_skrypt"]), raising=False)
    monkeypatch.setattr(ust, "KANDYDAT", p["kandydat"], raising=False)
    monkeypatch.setattr(szablon_mod, "szablon_i_przyklady", lambda _u=ust: (p["szablon"], p["przyklady"]))
    monkeypatch.setattr(klient, "ustawienia", lambda _sciezka=None: {"adres": p["adres"]})
    monkeypatch.setattr(klient, "parametry_serwera", lambda _mp: (p["nazwa"], 16384))
    odp = {"content": json.dumps(NOWE_WARTOSCI), "completion_probabilities": [], "timings": {}, "model": p["nazwa"]}
    monkeypatch.setattr(klient, "rozgrzej", lambda _p, sciezka=None: {"content": "{", "model": p["nazwa"]})
    monkeypatch.setattr(klient, "zapytaj", lambda prompt, sciezka=None: (wyw.append(prompt), odp)[1])
    monkeypatch.setattr(
        model_krok, "ocena_modelu",
        lambda k, wartosci, _rekord, _u=ust: ocena_kryterium(k, "przechodzi", f"model: {wartosci.get('miasto')}"),
    )
    return wyw


def _magazyn_modelu(stara: dict, monkeypatch) -> Magazyn:
    """Wzorzec z odczytem pól zapisanym przy zależnościach `stara` (sygnatura tak, jak wylicza ją krok)."""
    with monkeypatch.context() as m:
        _ustaw_model(stara, m)
        sygn = kopie.sygnatura_modelu(stara["szablon"], stara["przyklady"], ust, klient.ustawienia(), stara["nazwa"])
        wzorzec = _wzorzec()
        wzorzec.update(skrypt_zapis.zapisz_model(wzorzec, STARE_WARTOSCI, {}, sygnatura=sygn))
    mag = Magazyn(wzorzec, _kopia(**{skrypt_zapis.POLE: _w_grze(NIE_WIEM)}))
    mag.stara_sygnatura = sygn
    monkeypatch.setattr(wiersze_mod, "MAG", mag)
    return mag


def _indeks_z_magazynu(_mag: Magazyn):
    """Droga sama buduje indeks z magazynu przy bieżącej sygnaturze."""
    return None


def _indeks_biegu(mag: Magazyn) -> dict:
    """Indeks w pamięci biegu, w którym wzorzec zapisał już odczyt pól (`zapisz_w_indeksie_modelu`) przy starej sygnaturze."""
    indeks: dict = {}
    w = mag.wiersze[1]
    kopie_wyniki.zapisz_w_indeksie_modelu(
        indeks, kopie.klucz_kopii(w), TAB, w["id"], STARE_WARTOSCI, {}, dict(mag.stara_sygnatura),
    )
    return indeks


def _indeks_startu_stary(mag: Magazyn) -> dict:
    """Indeks startu zbudowany z magazynu przy poprzedniej sygnaturze (np. przed zmianą ustawień w trakcie pracy)."""
    zrodla = kopie_wyniki.wiersze_z_magazynu(mag, [TAB], ze_statusem=True)
    return kopie_wyniki.zbuduj_indeks_modelu(zrodla, dict(mag.stara_sygnatura))


INDEKSY_MODELU = [
    pytest.param(_indeks_z_magazynu, id="indeks-z-magazynu"),
    pytest.param(_indeks_biegu, id="indeks-biegu"),
    pytest.param(_indeks_startu_stary, id="indeks-startu-stary"),
]


def _model_samodzielny(mag: Magazyn, indeks, _tmp_path, _monkeypatch) -> dict:
    """`odsiew.uruchom` → `model_krok.ocen_tabele`: indeks kopii z magazynu (albo już wypełniony) i krok modelu."""
    b = Bieg(dry_run=True, patches={TAB: []}, zapisane={TAB: 0})
    b.kopie_model = indeks
    kopia = mag.kopia()
    wpisy = {kopia["id"]: {"id": kopia["id"], skrypt_zapis.POLE: kopia[skrypt_zapis.POLE]}}
    model_krok.ocen_tabele(TAB, b, [kopia], wpisy, ust)
    return skrypt_zapis.odczytaj(wpisy[kopia["id"]])["model"]


class _Arbiter:
    def zajmij(self, _priorytet):
        return nullcontext(0.0)


def _model_w_cyklu(mag: Magazyn, indeks, tmp_path, monkeypatch) -> dict:
    """Równoległy cykl: `strumien.inicjalizuj_odsiew` buduje indeks startu, `_model_dla_oferty` bierze z niego."""
    monkeypatch.setattr(ust, "wczytaj", lambda *_a, **_k: None)
    monkeypatch.setattr(opisy_linkedin, "Dociagacz", lambda **_k: None)
    wyw = Wywolania()

    def model_fn(prompt, sciezka=None):
        wyw.append(prompt)
        return klient.zapytaj(prompt, sciezka=sciezka)

    ctx = strumien.inicjalizuj_odsiew(
        mag, SimpleNamespace(tabele=[TAB]), tmp_path / "odsiew.toml", tmp_path / "automat.toml", na_sucho=True,
        model_odsiew_fn=model_fn, rozgrzej_fn=lambda przedrostek: klient.rozgrzej(przedrostek),
        parametry_serwera_fn=lambda mp: klient.parametry_serwera(mp),
    )
    if indeks is not None:
        ctx.kopie_model = indeks
    kopia = mag.kopia()
    _decyzja, dane, _czekal = strumien._model_dla_oferty(TAB, kopia, [STANOWISKO], ctx, _Arbiter())
    return skrypt_zapis.odczytaj(dane[0])["model"]


@pytest.mark.parametrize("indeks", INDEKSY_MODELU)
@pytest.mark.parametrize("droga", [_model_samodzielny, _model_w_cyklu], ids=["samodzielny", "cykl"])
@pytest.mark.parametrize(("zaleznosc", "wartosc"), _przypadki(ZMIANY_MODELU))
def test_odczyt_pol_modelem(droga, indeks, zaleznosc, wartosc, monkeypatch, tmp_path):
    stara, nowa = _stare_nowe(BAZA_MODELU, zaleznosc, wartosc)
    mag = _magazyn_modelu(stara, monkeypatch)
    gotowy = indeks(mag)
    wyw = _ustaw_model(nowa, monkeypatch)
    zapis = droga(mag, gotowy, tmp_path, monkeypatch)
    if zaleznosc is None:
        assert (zapis.get("skopiowano_z"), zapis["wartosci"], len(wyw)) == (ZRODLO, STARE_WARTOSCI, 0)
    else:
        assert not zapis.get("skopiowano_z") and zapis["wartosci"] == NOWE_WARTOSCI, (
            f"po zmianie „{zaleznosc}” kopia dostała odczyt pól sprzed zmiany"
        )
        assert len(wyw) == 1


@pytest.mark.parametrize(("zaleznosc", "wartosc"), _przypadki(ZMIANY_MODELU))
def test_odczyt_pol_z_magazynu_przez_zrodla(zaleznosc, wartosc, monkeypatch):
    """`znajdz_model(..., zrodla=...)`: pusty indeks, wiersze magazynu sprawdzane przy bieżącej sygnaturze kroku."""
    stara, nowa = _stare_nowe(BAZA_MODELU, zaleznosc, wartosc)
    mag = _magazyn_modelu(stara, monkeypatch)
    _ustaw_model(nowa, monkeypatch)
    sygn = kopie.sygnatura_modelu(nowa["szablon"], nowa["przyklady"], ust, klient.ustawienia(), nowa["nazwa"])
    zrodla = kopie_wyniki.wiersze_z_magazynu(mag, [TAB], ze_statusem=True)
    traf = kopie_wyniki.znajdz_model(mag.kopia(), TAB, {}, sygn, zrodla=zrodla)
    if zaleznosc is None:
        assert traf is not None and (traf["zrodlo"], traf["wartosci"]) == (ZRODLO, STARE_WARTOSCI)
    else:
        assert traf is None, f"po zmianie „{zaleznosc}” kopia dostała odczyt pól sprzed zmiany"


# --- Wymogi.

BAZA_WYMOGOW = {
    "wzor": {"required_qualifications": [], "nice_to_have_qualifications": []},
    "przyklady": [],
    "model": "model-a",
    "adres": "http://127.0.0.1:8080",
    "wersja": wymogi_wynik.WERSJA_ZAPYTANIA,
}
ZMIANY_WYMOGOW = {
    "wzor": {"required_qualifications": [], "nice_to_have_qualifications": [], "jezyki": []},
    "przyklady": [("Wymagamy SQL.", {"required_qualifications": ["SQL"]})],
    "model": "model-b",
    "adres": "http://127.0.0.1:8081",
    "wersja": wymogi_wynik.WERSJA_ZAPYTANIA + "-nowa",
}
MODULY_Z_WERSJA = (wymogi_wynik, kopie, wymogi_uruchom, cykl_etap_wymogi)


def _ustaw_wymogi(p: dict, monkeypatch) -> Wywolania:
    wyw = Wywolania()
    for mod in MODULY_Z_WERSJA:
        monkeypatch.setattr(mod, "WERSJA_ZAPYTANIA", p["wersja"])
    monkeypatch.setattr(ust, "DANE", _dane_konta(), raising=False)
    monkeypatch.setattr(szablon_mod, "szablon_i_przyklady_wymogow", lambda: (p["wzor"], p["przyklady"]))
    monkeypatch.setattr(klient, "ustawienia", lambda _sciezka=None: {"adres": p["adres"]})
    monkeypatch.setattr(klient, "parametry_serwera", lambda _mp: (p["model"], 16384))
    monkeypatch.setattr(klient, "licz_tokeny", lambda _prompt, _mp: 10)

    def generuj(prompt, _mp, *, rozgrzewka=False):
        if not rozgrzewka:
            wyw.append(prompt)
        tresc = {"required_qualifications": ["SQL"], "nice_to_have_qualifications": []}
        return {"content": json.dumps(tresc), "timings": {}, "model": p["model"]}

    monkeypatch.setattr(klient, "generuj", generuj)
    return wyw


def _magazyn_wymogow(stara: dict, monkeypatch) -> Magazyn:
    with monkeypatch.context() as m:
        _ustaw_wymogi(stara, m)
        sygn = kopie.sygnatura_wymogow(stara["wzor"], stara["przyklady"], stara["model"], stara["adres"])
        wynik = {**sygn, "stan": "ok", "kluczowe": ["Python"], "mile_widziane": [], "pola": {}, "pewnosc": []}
        wzorzec = _wzorzec(**wymogi_magazyn.wpis(wynik))
    return Magazyn(wzorzec, _kopia())


def _wymogi_samodzielne(mag: Magazyn, _tmp_path) -> None:
    status, _kod, uwagi = wymogi_uruchom.bieg(mag, [TAB], potok=POTOK, uzywaj_kopii=True)
    assert status == "ok", uwagi


def _wymogi_w_cyklu(mag: Magazyn, tmp_path) -> None:
    wyniki: dict = {}
    ust_b = UstawieniaBiegu(model_wymogi=lambda *a, **k: klient.generuj(*a, **k))
    cykl_etap_wymogi.watek_wymogi(
        _cykl(tmp_path), mag, _koordynator("odsiew", "pytania_trybu", "kanal"), ust_b, wyniki, set(),
    )
    assert wyniki["wymogi"][0] == "ok", wyniki["wymogi"]


@pytest.mark.parametrize("droga", [_wymogi_samodzielne, _wymogi_w_cyklu], ids=["samodzielny", "cykl"])
@pytest.mark.parametrize(("zaleznosc", "wartosc"), _przypadki(ZMIANY_WYMOGOW))
def test_wymogi(droga, zaleznosc, wartosc, monkeypatch, tmp_path):
    stara, nowa = _stare_nowe(BAZA_WYMOGOW, zaleznosc, wartosc)
    mag = _magazyn_wymogow(stara, monkeypatch)
    wyw = _ustaw_wymogi(nowa, monkeypatch)
    droga(mag, tmp_path)
    zapis = wymogi_magazyn.odczytaj(mag.kopia())
    if zaleznosc is None:
        assert (zapis.get("skopiowano_z"), zapis["kluczowe"], len(wyw)) == (ZRODLO, ["Python"], 0)
    else:
        assert not zapis.get("skopiowano_z") and "Python" not in json.dumps(zapis, ensure_ascii=False), (
            f"po zmianie „{zaleznosc}” kopia dostała wymogi sprzed zmiany"
        )
        assert len(wyw) == 1


# --- Kanał.

BAZA_KANALU = {
    "model": "agent-a",
    "prompt": prompty.PROMPT_KANAL,
    "polityka": "Szukaj adresu firmy z {kraj}.",
    "kandydat": {"kraj": "Polska"},
    "auto_odrzut": ("rola wygasła",),
}
ZMIANY_KANALU = {
    "model": "agent-b",
    "prompt": prompty.PROMPT_KANAL + "\nNowe zdanie promptu.",
    "polityka": "Szukaj adresu firmy z {kraj} i z UE.",
    "kandydat": {"kraj": "Niemcy"},
    "auto_odrzut": ("rola wygasła", "geo poza pl"),
}
KANAL = {"Kanał": "ATS greenhouse", "Kanał URL": "https://boards.greenhouse.io/przyklad/jobs/1"}


def _ustaw_kanal(p: dict, monkeypatch) -> None:
    monkeypatch.setitem(brama_modelu.USTAWIENIA, "agent", p["model"])
    monkeypatch.setattr(prompty, "PROMPT_KANAL", p["prompt"])
    monkeypatch.setattr(ust, "DANE", _dane_konta(kanal={"polityka_zwiadu": p["polityka"]}), raising=False)
    monkeypatch.setattr(ust, "KANDYDAT", p["kandydat"], raising=False)
    monkeypatch.setattr(ust, "AUTO_ODRZUT_PO_ZWIADZIE", p["auto_odrzut"], raising=False)


def _magazyn_kanalu(stara: dict, monkeypatch, **pola_wzorca) -> Magazyn:
    with monkeypatch.context() as m:
        _ustaw_kanal(stara, m)
        wzorzec = _wzorzec(**KANAL, **pola_wzorca)
        wzorzec.update(skrypt_zapis.zapisz_kanal_meta(wzorzec, kopie.sygnatura_kanalu(ust)))
    mag = Magazyn(wzorzec, _kopia())
    monkeypatch.setattr(wiersze_mod, "MAG", mag)
    return mag


def _kanal_krok(mag: Magazyn, wyw: Wywolania) -> dict:
    """Krok kanału (samodzielny i w cyklu): `kanal_uruchom.szukaj_kanalu_oferty`."""
    def zwiad(o):
        wyw.append(o["id"])
        raise brama_modelu.BladModelu("atrapa: agent niedostępny")

    kanal_uruchom.szukaj_kanalu_oferty(mag, TAB, mag.kopia(), zwiad_fn=zwiad, dzis=DZIS, tabele=(TAB,))
    return mag.kopia()


def _kanal_w_odsiewie(mag: Magazyn, wyw: Wywolania) -> dict:
    """Samodzielny odsiew: `po_odsiewie._ocen` (tu powstał błąd cv-match-229)."""
    o = opisy.pakiet(mag.kopia())
    b = Bieg(dry_run=True)
    wpis = po_odsiewie._ocen(
        TAB, b, o, "KANDYDAT", "odsiew: kryteria z ustawień konta przeszły",
        lambda oferta, *_a: wyw.append(oferta["id"]), polityka_oceny.ustawienia(ust.DANE),
    )
    mag.zapisz_odsiew(TAB, [wpis])
    return mag.kopia()


@pytest.mark.parametrize("droga", [_kanal_krok, _kanal_w_odsiewie], ids=["krok-kanalu", "odsiew"])
@pytest.mark.parametrize(("zaleznosc", "wartosc"), _przypadki(ZMIANY_KANALU))
def test_kanal(droga, zaleznosc, wartosc, monkeypatch):
    stara, nowa = _stare_nowe(BAZA_KANALU, zaleznosc, wartosc)
    mag = _magazyn_kanalu(stara, monkeypatch)
    _ustaw_kanal(nowa, monkeypatch)
    wyw = Wywolania()
    zapis = droga(mag, wyw)
    meta = skrypt_zapis.odczytaj(zapis).get("kanal") or {}
    if zaleznosc is None:
        assert ({k: zapis.get(k) for k in KANAL}, meta.get("skopiowano_z"), len(wyw)) == (KANAL, ZRODLO, 0)
    else:
        assert not meta.get("skopiowano_z") and zapis.get("Kanał URL") != KANAL["Kanał URL"], (
            f"po zmianie „{zaleznosc}” kopia dostała kanał sprzed zmiany"
        )
        assert len(wyw) == 1


# --- Procent dopasowania.

SZABLON_OCENY = kopie.SZABLON_OCENY.read_text(encoding="utf-8")
SZABLON_DRUGIE = kopie.SZABLON_OCENY_DRUGIE.read_text(encoding="utf-8")


def _wymogi_ok(*kluczowe) -> dict:
    return {"stan": "ok", "kluczowe": list(kluczowe), "mile_widziane": [], "pola": {}, "pewnosc": []}


BAZA_OCENY = {
    "wersja": "koszyki-1",
    "model": "ocena-a",
    "punktacja": {"waga_kluczowy": 2, "waga_mile_widziany": 1, "wartosc_czesciowo": 0.5},
    "drugie": True,
    "szablon": SZABLON_OCENY,
    "szablon_drugie": SZABLON_DRUGIE,
    "wymogi": _wymogi_ok("Python"),
}
ZMIANY_OCENY = {
    "wersja": "koszyki-2",
    "model": "ocena-b",
    "punktacja": {"waga_kluczowy": 3, "waga_mile_widziany": 1, "wartosc_czesciowo": 0.5},
    "drugie": False,
    "szablon": SZABLON_OCENY + "\nNowe zdanie pytania o ocenę.",
    "szablon_drugie": SZABLON_DRUGIE + "\nNowe zdanie drugiego sprawdzenia.",
    "wymogi": _wymogi_ok("Python", "SQL"),
}
STARY_PROCENT, NOWY_PROCENT = 70, 41


def _ustaw_ocene(p: dict, monkeypatch, tmp_path) -> Wywolania:
    """Konto, model i szablony pytań oceny w stanie `p`; zwraca listę wywołań modelu oceny."""
    wyw = Wywolania()
    for nazwa, klucz in (("SZABLON_OCENY", "szablon"), ("SZABLON_OCENY_DRUGIE", "szablon_drugie")):
        plik = tmp_path / f"{nazwa}-{len(p[klucz])}.md"
        plik.write_text(p[klucz], encoding="utf-8")
        monkeypatch.setattr(kopie, nazwa, plik)
    monkeypatch.setattr(ust, "DANE", {"ocena": {"uzyj_oceny_dubla": True, **p["punktacja"]}}, raising=False)
    monkeypatch.setitem(brama_modelu.USTAWIENIA, "ocena_wymogow", p["model"])

    def ocen(*_a, **_k):
        wyw.append(1)
        return {"procent": NOWY_PROCENT, "liczby": {}, "oceny": []}

    monkeypatch.setattr(ocena_uruchom.ocena_wymogow, "ocen", ocen)
    monkeypatch.setattr(ocena_uruchom, "_koszyki", lambda _dane, _katalog: ({}, p["wersja"], {}))
    return wyw


def _magazyn_oceny(stara: dict, monkeypatch, tmp_path, *, zrodlo: str = "magazyn") -> Magazyn:
    """Wzorzec z procentem zapisanym przy zależnościach `stara` (hasz tak, jak wylicza go krok oceny).

    `zrodlo="magazyn"`: wynik leży w wierszu wzorca i krok wczytuje go przez `duble.wczytaj`.
    `zrodlo="bieg"`: wiersz wzorca nie ma wyniku, a wzorzec trafia do wzorców biegu przez `Wzorce.dodaj`
    zaraz po wczytaniu (jak oferta oceniona wcześniej w tym samym biegu).
    """
    with monkeypatch.context() as m:
        _ustaw_ocene(stara, m, tmp_path)
        punktacja = polityka_oceny.punktacja_wymogow(ust.DANE)
        hasz = kopie.sygnatura_oceny(stara["wersja"], stara["model"], punktacja, drugie=stara["drugie"])
        wymogi = jako_lista(stara["wymogi"])
        wynik = dopasowanie_magazyn.wynik_oceny(
            wymogi, {"procent": STARY_PROCENT}, stara["wersja"], stara["model"],
            hash_ustawien_oceny=hasz["hash_ustawien_oceny"],
        )
        tekst = dopasowanie_magazyn.tekst_oceny(wynik)
        pola_wyniku = dopasowanie_magazyn.wpis(wynik, tekst, "") if zrodlo == "magazyn" else {}
        wzorzec = _wzorzec(**KANAL, **wymogi_magazyn.wpis(stara["wymogi"]), **pola_wyniku)
    if zrodlo == "bieg":
        oryg = duble.wczytaj

        def wczytaj(*a, **k):
            wzorce = oryg(*a, **k)
            assert wzorce.dodaj(TAB, wzorzec["id"], ocena_txt=tekst, dopasowanie=wynik, **ocena_uruchom._klucze(wzorzec))
            return wzorce

        monkeypatch.setattr(duble, "wczytaj", wczytaj)
    return Magazyn(wzorzec, _kopia(**wymogi_magazyn.wpis(BAZA_OCENY["wymogi"])))


def _ocena_samodzielna(mag: Magazyn, p: dict, _tmp_path) -> None:
    """`ocena_uruchom._bieg` → `_wykonaj`: wzorce z magazynu, hasz ustawień wyznacza `_wykonaj`."""
    cele = ocena_uruchom._cele({TAB: mag.wiersze_odsiewu(TAB)}, None)
    wzorce = ocena_uruchom.duble.wczytaj([TAB], mag.wiersze_kopii, dane=ust.DANE)
    wynik = ocena_uruchom._wykonaj(
        mag, cele, wzorce, SimpleNamespace(dane={"potok": POTOK}), None, {}, p["wersja"], p["model"], None,
        polityka_oceny.punktacja_wymogow(ust.DANE), drugie=p["drugie"],
    )
    assert wynik["status"] == "ok" and wynik["zapisane"] == 1, wynik


def _watek_ocena(mag: Magazyn, tmp_path, ocen_wymogi) -> None:
    wyniki: dict = {}
    ust_b = UstawieniaBiegu(
        ocen_wymogi=ocen_wymogi,
        wyrownaj_koszyki=lambda *_a, **_k: {}, wykonaj_ponowne=lambda *_a, **_k: {"status": "ok"},
    )
    cykl_etapy_ocena.watek_ocena(_cykl(tmp_path), mag, _koordynator("wymogi", "kanal"), ust_b, wyniki, set())
    assert wyniki["ocena"][0] == "ok", wyniki["ocena"]


def _ocena_w_cyklu(mag: Magazyn, _p: dict, tmp_path) -> None:
    """Równoległy cykl: `watek_ocena` z funkcją oceny w ustawieniach biegu (gałąź `_policz_oferte`, zawsze drugie)."""
    _watek_ocena(mag, tmp_path, lambda *a, **k: ocena_uruchom.ocena_wymogow.ocen(*a, **k))


def _ocena_w_cyklu_brama(mag: Magazyn, _p: dict, tmp_path) -> None:
    """Równoległy cykl: `watek_ocena` bez funkcji oceny (gałąź `ocena_uruchom._policz` przez bramę modelu)."""
    _watek_ocena(mag, tmp_path, None)


DROGI_CYKLU = (_ocena_w_cyklu, _ocena_w_cyklu_brama)


def _stare_nowe_oceny(droga, zaleznosc, wartosc) -> tuple[dict, dict]:
    stara, nowa = _stare_nowe(BAZA_OCENY, zaleznosc, wartosc)
    if droga in DROGI_CYKLU and zaleznosc == "drugie":
        # Cykl liczy zawsze z drugim sprawdzeniem: wzorcem jest wynik samodzielnej oceny bez drugiego sprawdzenia.
        stara, nowa = nowa, stara
    return stara, nowa


@pytest.mark.parametrize("zrodlo", ["magazyn", "bieg"], ids=["wzorce-z-magazynu", "wzorce-biegu"])
@pytest.mark.parametrize(
    "droga", [_ocena_samodzielna, _ocena_w_cyklu, _ocena_w_cyklu_brama], ids=["samodzielna", "cykl", "cykl-brama"],
)
@pytest.mark.parametrize(("zaleznosc", "wartosc"), _przypadki(ZMIANY_OCENY))
def test_procent_dopasowania(droga, zrodlo, zaleznosc, wartosc, monkeypatch, tmp_path):
    stara, nowa = _stare_nowe_oceny(droga, zaleznosc, wartosc)
    mag = _magazyn_oceny(stara, monkeypatch, tmp_path, zrodlo=zrodlo)
    mag.wiersze[2].update(wymogi_magazyn.wpis(nowa["wymogi"]))
    monkeypatch.setattr(cykl_etapy_ocena, "dane_kandydata", lambda _kon: tmp_path)
    monkeypatch.setattr(cykl_etapy_ocena.logowanie_chatgpt, "wylogowany", lambda _dostawca: False)
    monkeypatch.setattr(ocena_uruchom_ponowne, "do_ponowienia", lambda *_a, **_k: [])
    wyw = _ustaw_ocene(nowa, monkeypatch, tmp_path)
    droga(mag, nowa, tmp_path)
    wynik = dopasowanie_magazyn.odczytaj(mag.kopia())
    if zaleznosc is None:
        assert (wynik.get("skopiowano_z"), wynik["procent"], len(wyw)) == (ZRODLO, STARY_PROCENT, 0)
    else:
        assert not wynik.get("skopiowano_z") and wynik["procent"] == NOWY_PROCENT, (
            f"po zmianie „{zaleznosc}” kopia dostała procent sprzed zmiany"
        )
        assert (wynik["model"], wynik["wersja_koszykow"], len(wyw)) == (nowa["model"], nowa["wersja"], 1)


@pytest.mark.parametrize(("zaleznosc", "wartosc"), _przypadki(ZMIANY_OCENY))
def test_odsiew_nie_przepisuje_procentu(zaleznosc, wartosc, monkeypatch, tmp_path):
    """Samodzielny odsiew bierze z kopii tylko kanał: procentu wzorca nie wpisuje nigdy, także bez zmian.

    Bieżący stan (konto, model, szablony, wymogi kopii) jest stały i równy `BAZA_OCENY`; zmienia się pojedynczo
    zależność, przy której wzorzec zapisał procent. W wariancie bez zmian procent wzorca byłby ważny dla kopii.
    """
    _bez_zmian, dane_wzorca = _stare_nowe(BAZA_OCENY, zaleznosc, wartosc)
    mag = _magazyn_oceny(dane_wzorca, monkeypatch, tmp_path)
    _ustaw_ocene(BAZA_OCENY, monkeypatch, tmp_path)
    mag.wiersze[2].update(wymogi_magazyn.wpis(BAZA_OCENY["wymogi"]))
    monkeypatch.setattr(wiersze_mod, "MAG", mag)
    _ustaw_kanal(BAZA_KANALU, monkeypatch)
    wzorzec = mag.wiersze[1]
    assert dopasowanie_magazyn.odczytaj(wzorzec)["procent"] == STARY_PROCENT
    assert str(STARY_PROCENT) in str(wzorzec.get(POLA_ODSIEWU["ocena"]))
    wzorzec.update(skrypt_zapis.zapisz_kanal_meta(wzorzec, kopie.sygnatura_kanalu(ust)))
    zapis = _kanal_w_odsiewie(mag, Wywolania())
    assert skrypt_zapis.odczytaj(zapis)["kanal"].get("skopiowano_z") == ZRODLO  # droga wzięła ważny kanał kopii
    assert dopasowanie_magazyn.odczytaj(zapis) is None, f"„{zaleznosc}”: odsiew wpisał dopasowanie wzorca"
    assert not zapis.get(POLA_ODSIEWU["ocena"]), f"„{zaleznosc}”: odsiew wpisał ocenę wstępną wzorca"


# --- Każda zależność sygnatury (także każdy składnik skrótu) ma przypadek, który ją zmienia.

def _sygnatura_modelu(p, m):
    _ustaw_model(p, m)
    return kopie.sygnatura_modelu(p["szablon"], p["przyklady"], ust, klient.ustawienia(), p["nazwa"])


def _sygnatura_wymogow(p, m):
    _ustaw_wymogi(p, m)
    return kopie.sygnatura_wymogow(p["wzor"], p["przyklady"], p["model"], p["adres"])


def _sygnatura_kanalu(p, m):
    _ustaw_kanal(p, m)
    return {"sygnatura": kopie.sygnatura_kanalu(ust)}


def _sygnatura_oceny(p, m, tmp_path):
    _ustaw_ocene(p, m, tmp_path)
    syg = kopie.sygnatura_oceny(p["wersja"], p["model"], polityka_oceny.punktacja_wymogow(ust.DANE), drugie=p["drugie"])
    return {**syg, "hash_wymogow": dopasowanie_magazyn.skrot(jako_lista(p["wymogi"]))}


def _skladniki(sygnatura, p, monkeypatch) -> dict:
    """Klucze sygnatury i składniki każdego skrótu `_sha_json` wyliczonego przy jej budowie."""
    skroty: list = []
    oryg = kopie._sha_json
    with monkeypatch.context() as m:
        m.setattr(kopie, "_sha_json", lambda dane: (skroty.append(dane), oryg(dane))[1])
        syg = sygnatura(p, m)
    wynik = {f"klucz:{k}": v for k, v in syg.items()}
    for i, dane in enumerate(skroty):
        wynik.update({f"skrot{i}:{k}": json.dumps(v, sort_keys=True, default=str) for k, v in dane.items()})
    return wynik


@pytest.mark.parametrize(("sygnatura", "baza", "zmiany"), [
    pytest.param(_sygnatura_modelu, BAZA_MODELU, ZMIANY_MODELU, id="model"),
    pytest.param(_sygnatura_wymogow, BAZA_WYMOGOW, ZMIANY_WYMOGOW, id="wymogi"),
    pytest.param(_sygnatura_kanalu, BAZA_KANALU, ZMIANY_KANALU, id="kanal"),
    pytest.param(_sygnatura_oceny, BAZA_OCENY, ZMIANY_OCENY, id="ocena"),
])
def test_kazdy_skladnik_sygnatury_ma_zmiane(sygnatura, baza, zmiany, monkeypatch, tmp_path):
    if sygnatura is _sygnatura_oceny:
        sygnatura = lambda p, m, f=sygnatura: f(p, m, tmp_path)  # noqa: E731
    stara = _skladniki(sygnatura, baza, monkeypatch)
    pokryte = set()
    for k, v in zmiany.items():
        nowa = _skladniki(sygnatura, {**baza, k: v}, monkeypatch)
        pokryte |= {s for s in stara if stara[s] != nowa.get(s)}
    assert pokryte == set(stara), f"składniki bez przypadku zmiany: {sorted(set(stara) - pokryte)}"
