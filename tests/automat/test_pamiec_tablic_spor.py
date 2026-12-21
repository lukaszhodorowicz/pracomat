"""Pamięć tablic firm: spór o adres rozstrzyga właściciel, odporność odczytu tablicy i podsumowanie w Dzienniku.

D-2026-12-16-07 i zasada 3: sprzeczna strona (formularz innej roli, ta sama rola u innej firmy) z tablicy, ze skryptu
albo od ChatGPT zatrzymuje szukanie i staje się pytaniem z przyciskami. Dane zmyślone, atrapa sieci i modelu.
"""

import json
from pathlib import Path

import pytest

import pomoc  # noqa: F401
from automat import pamiec_tablic, rozstrzygniecia as roz, spor_kanalu, stan as st, tablice_ats, teczka, zwiad_pamieci
from odsiew import kanal_uruchom, tryb_pracodawcy, zwiad as odsiew_zwiad
from test_pamiec_tablic import (  # noqa: F401  (skrypt: fiksura)
    FIRMA, ROLE, TABLICA, WYSZUKIWARKA_UKG, Siec, _adres, _model, _oferta, _siec, _strona, _strony_tablicy, skrypt,
)
from test_tryb_pracodawcy import konto, wiersz_oferty  # noqa: F401  (konto: fiksura)

INNA_FIRMA = "Kestrel Freight"
SPOR_SKRYPTU = {"kanal_url": None, "adres": "https://nwr.breezy.hr/p/5-qa/apply", "sprzeczny_formularz": True,
                "wymaga_potwierdzenia": True, "rola_zgodna": False, "tytul": "QA Lead", "firma": FIRMA,
                "powod": "Na stronie: „QA Lead”, w ofercie: „Data Engineer”.", "zrodlo": "link ze strony x"}


def _spor_tablicy(strony):
    """Pozycja tablicy z tą samą rolą, ale stroną innej firmy (sprzeczność wymagająca potwierdzenia)."""
    strony[_adres(ROLE[0])] = (200, _strona(ROLE[0], firma=INNA_FIRMA))
    return strony


@pytest.mark.parametrize("zrodlo", ["tablica", "skrypt", "model"])
def test_sprzecznosc_zatrzymuje_szukanie_i_zachowuje_dowody(skrypt, monkeypatch, tmp_path, zrodlo):
    strony = _strony_tablicy(ROLE)
    if zrodlo in ("tablica", "model"):
        _spor_tablicy(strony)
    _siec(skrypt, monkeypatch, strony)
    monkeypatch.setattr(skrypt, "zwiad", lambda *a, **kw: dict(SPOR_SKRYPTU) if zrodlo == "skrypt" else {})
    model = _model(monkeypatch, lambda o, tablica="": {"kanal_url": _adres(ROLE[0]), "ats": "Breezy HR", "zyje": True})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        if zrodlo == "tablica":
            pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        zapisane = pamiec.odczytaj(FIRMA)
    spor = wynik["spor_kanalu"]
    assert (wynik["kanal_url"], wynik["ats"], wynik["_grupa"]) == (None, None, "brak")
    assert spor["adres"].startswith("https://nwr.breezy.hr/p/") and spor["powod"]
    assert model.call_count == (1 if zrodlo == "model" else 0)  # po sporze ani skrypt, ani model nie wybierają
    assert zapisane is None or zrodlo == "tablica"
    if zrodlo != "skrypt":
        assert INNA_FIRMA in spor["powod"] and spor["firma"] == INNA_FIRMA


def test_spor_w_cyklu_zapisuje_do_potwierdzenia_i_zaklada_pytanie_z_przyciskami(konto, tmp_path):
    kon = {"sciezki.wyniki": str(tmp_path / "wyniki")}
    stan = st.Stan(tmp_path / "stan.db")
    wiersz = wiersz_oferty(id_=9, tytul="Data Engineer")
    wynik = {**zwiad_pamieci.wynik_sporu({"id": 9}, SPOR_SKRYPTU), "_grupa": "brak", "_czas_s": 2.0}
    zapisy, zgloszone, metryki = [], [], {}
    magazyn = type("M", (), {"zapisz_odsiew": lambda s, t, w: zapisy.extend(w) or 0, "wiersz": lambda s, t, i: {}})()
    kat, info = kanal_uruchom.szukaj_kanalu_oferty(
        magazyn, 625, wiersz, zwiad_fn=lambda o: dict(wynik), dzis="2026-12-17", metryki_kanalu=metryki,
        po_sporze_kanalu=lambda t, w, d: zgloszone.append(spor_kanalu.zglos(kon, stan, {**w, "tab": t}, d)))
    assert (kat, info, zgloszone) == ("ok", "do potwierdzenia", [True])
    assert zapisy[0]["Kanał"].startswith("do potwierdzenia | Na stronie") and zapisy[0]["Kanał URL"] == ""
    assert zwiad_pamieci.opis(metryki).endswith("bez wyniku 1 (2 s)")
    assert stan.stan_wiersza(625, 9) == st.DECYZJA
    otwarte = roz.otwarte(roz.wczytaj(teczka.znajdz(Path(kon["sciezki.wyniki"]), 625, 9)), "kanal")
    assert len(otwarte) == 1
    r = otwarte[0]
    assert r["linki"]["strona"]["url"] == SPOR_SKRYPTU["adres"] and r["linki"]["strona"]["tytul"] == "QA Lead"
    assert SPOR_SKRYPTU["powod"] in r["z_czym_sie_kloci"]["cytat_strony"]
    assert {o["dzialanie"] for o in r["odpowiedzi"]} == {"ta_sama_oferta", "wlasny_link", "odrzuc"}
    # Kolejny bieg z tym samym spornym adresem nie zakłada drugiego pytania.
    assert spor_kanalu.zglos(kon, stan, {**wiersz, "tab": 625}, SPOR_SKRYPTU) is False
    # „To ta sama oferta, pisz” zapisuje sporny adres jako zgodę, którą potok czyta w kroku kanału.
    roz.odpowiedz(stan, teczka.znajdz(Path(kon["sciezki.wyniki"]), 625, 9), 625, 9, {r["id"]: ("ta_sama_oferta", "")})
    zgoda = [json.loads(d["powod"]) for d in stan.decyzje_akcji(roz.AKCJA_DZIENNIKA) if d.get("wiersz") == 9][-1]
    assert (zgoda["dzialanie"], zgoda["url"]) == ("ta_sama_oferta", SPOR_SKRYPTU["adres"])
    stan.zamknij()


def test_blad_modelu_i_spor_licza_sie_jako_bez_wyniku_z_czasem(konto, monkeypatch):
    from odsiew.ustawienia import brama_modelu

    def zwiad(o):
        raise brama_modelu.BladModelu("limit")

    zegar = iter([100.0, 130.0])
    monkeypatch.setattr(kanal_uruchom.time, "monotonic", lambda: next(zegar))
    metryki = {}
    magazyn = type("M", (), {"zapisz_odsiew": lambda s, t, w: 0, "wiersz": lambda s, t, i: {}})()
    kanal_uruchom.szukaj_kanalu_oferty(magazyn, 625, wiersz_oferty(id_=3), zwiad_fn=zwiad, metryki_kanalu=metryki)
    zwiad_pamieci.dolicz(metryki, {**zwiad_pamieci.wynik_sporu({"id": 4}, SPOR_SKRYPTU), "_grupa": "skrypt", "_czas_s": 5})
    assert (metryki.get("brak"), metryki.get("brak_s"), metryki.get("skrypt", 0)) == (2, 35.0, 0)


@pytest.mark.parametrize("crawl", [
    lambda u: (_ for _ in ()).throw(TimeoutError("crawl4ai")),  # przekroczony czas
    lambda u: (_ for _ in ()).throw(PermissionError("401")),    # odmowa
    lambda u: {"blad": "zła odpowiedź"},                         # niepoprawna odpowiedź
    lambda u: None,
])
def test_blad_crawl4ai_nie_przerywa_szukania(skrypt, monkeypatch, tmp_path, crawl):
    tablica = "https://kariera.nordwind.test/praca"
    _siec(skrypt, monkeypatch, {tablica: (200, "<html><body></body></html>")})
    monkeypatch.setattr(tryb_pracodawcy, "_domyslny_crawl4ai", lambda: crawl)
    model = _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "strona", tablica, "baza ofert")
        assert odsiew_zwiad.kanal_recon(_oferta(ROLE[0])) is None
        assert pamiec.odczytaj(FIRMA)["tablica"] == tablica
    assert model.call_args.kwargs["tablica"] == tablica


@pytest.mark.parametrize("firma, z_tablicy, podobna", [
    ("Kestrel Robotics", "Orla Robotics", False),
    ("Nordwind Robotics", "Nordwind Robotics Sp. z o.o.", True),
    ("Nordwind Robotics", "Nordwind", True),
    ("Nordwind Robotics", "NordwindRobotics", True),
    ("Orla Data Systems", "Orla Freight Systems", False),
])
def test_podobna_firma_nie_uznaje_jednego_wspolnego_wyrazu(firma, z_tablicy, podobna):
    assert zwiad_pamieci.podobna_firma(firma, z_tablicy) is podobna


def test_tablica_innej_firmy_o_wspolnym_wyrazie_znika(skrypt, monkeypatch, tmp_path):
    _siec(skrypt, monkeypatch, _strony_tablicy(ROLE, firma="Orla Robotics"))
    _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz("Kestrel Robotics", "Breezy HR", TABLICA, "chatgpt")
        odsiew_zwiad.kanal_recon(_oferta(ROLE[0], firma="Kestrel Robotics"))
        assert pamiec.odczytaj("Kestrel Robotics") is None


def test_tablica_ukg_bez_parametru_roli_jest_punktem_startu_kolejnej_oferty(skrypt, monkeypatch, tmp_path):
    """Systemu bez publicznego wykazu: druga oferta firmy dostaje znaną tablicę jako punkt startu modelu."""
    _siec(skrypt, monkeypatch, {tablice_ats.rozpoznaj(WYSZUKIWARKA_UKG)[1]: (200, "<div id='app'></div>")})
    starty = []

    def model(o, tablica=""):
        starty.append(tablica)
        return {"kanal_url": WYSZUKIWARKA_UKG.replace("DATA0001", f"DATA000{o['id']}"), "ats": "UKG", "zyje": True}

    _model(monkeypatch, model)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        wyniki = [odsiew_zwiad.kanal_recon(_oferta(r, i)) for i, r in enumerate(ROLE[:2], 1)]
        wpis = pamiec.odczytaj(FIRMA)
    assert [w["kanal_url"] for w in wyniki] == [None, None]
    assert wpis["system"] == "UKG" and "?" not in wpis["tablica"]
    assert starty == ["", wpis["tablica"]]


def test_odczyt_tablicy_ukg_bez_wykazu_daje_pusta_liste_a_nie_blad():
    tablica = tablice_ats.rozpoznaj(WYSZUKIWARKA_UKG)[1]
    w = tablice_ats.czytaj("UKG", tablica, ROLE[0], pobierz=Siec({tablica: (200, "<div id='app'></div>")}))
    assert (w.kod, w.oferty) == (200, [])


def test_druga_pozycja_po_sprzecznej_nie_jest_wybierana(skrypt, monkeypatch, tmp_path):
    """Tablica z dwiema pozycjami tej roli: pierwsza sprzeczna zatrzymuje przegląd, druga nie zostaje wybrana."""
    drugi = "https://nwr.breezy.hr/p/2-data-engineer"
    strony = _spor_tablicy(_strony_tablicy(ROLE))
    strony[drugi] = (200, _strona(ROLE[0]))
    strony["https://nwr.breezy.hr/json"] = (200, json.dumps(
        [{"name": ROLE[0], "url": _adres(ROLE[0])}, {"name": f"{ROLE[0]} II", "url": drugi}]))
    _siec(skrypt, monkeypatch, strony)
    model = _model(monkeypatch, lambda o, tablica="": None)
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
    assert wynik["kanal_url"] is None and wynik["spor_kanalu"]["adres"] == _adres(ROLE[0])
    model.assert_not_called()


def test_bez_skryptu_sprawdzajacego_adres_modelu_to_nie_znaleziono_i_nie_trafia_do_pamieci(tmp_path):
    pamiec = pamiec_tablic.PamiecTablic(tmp_path / "stan.db")
    k = zwiad_pamieci.szukaj(_oferta(ROLE[0]), warstwy_fn=lambda o: None, z_pamieci_fn=lambda o, w: w, pamiec=pamiec,
                             model_fn=lambda o, t: {"kanal_url": _adres(ROLE[0]), "ats": "Breezy HR"}, log=lambda m: None)
    assert (k["kanal_url"], k["ats"], k["_grupa"]) == (None, None, "brak")
    assert pamiec.odczytaj(FIRMA) is None
