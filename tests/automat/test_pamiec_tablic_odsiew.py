"""Szukanie adresu bez skryptu, sprzeczność wewnątrz skryptu i pełny odsiew z pamięcią tablic (D-2026-12-16-07).

Zasada 3: pierwsza rzeczywista sprzeczność (ta sama rola u innej firmy) zatrzymuje skrypt na każdej drodze,
a pełny odsiew i ponowny triaż zapisują ją jako „do potwierdzenia” i zakładają pytanie z przyciskami, jak krok
kanału. Bez skryptu sprawdzającego adres od ChatGPT nie staje się adresem oferty. Dane zmyślone, atrapa sieci i modelu.
"""

import datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401
from automat import pamiec_tablic, przelicz_pytania_trybu, rozstrzygniecia as roz, stan as st, teczka, zwiad_pamieci
from odsiew import kanal_biegu, kopie, po_odsiewie, przebieg, ustawienia as ust, wiersze, zwiad as odsiew_zwiad
from test_pamiec_tablic import (  # noqa: F401  (skrypt: fiksura)
    FIRMA, ROLE, TABLICA, _adres, _model, _oferta, _siec, _strona, _strony_tablicy, skrypt,
)
from test_pamiec_tablic_spor import INNA_FIRMA, SPOR_SKRYPTU
from test_tryb_pracodawcy import konto, wiersz_oferty  # noqa: F401  (konto: fiksura)

SPORNY = "https://kestrel-freight.test/jobs/data-engineer"
WLASCIWY = "https://nwr.breezy.hr/p/9-data-engineer"


# --- 1. Bez skryptu sprawdzającego (brak pliku albo błąd importu) adres od ChatGPT nie przechodzi ---

@pytest.mark.parametrize("z_wpisem", [False, True])
def test_bez_skryptu_adres_modelu_innego_stanowiska_to_nie_znaleziono(monkeypatch, tmp_path, z_wpisem):
    monkeypatch.setattr(odsiew_zwiad, "warstwy", None)
    inne = _adres(ROLE[1])  # adres innego stanowiska tej samej firmy
    model = _model(monkeypatch, lambda o, tablica="": {"kanal_url": inne, "ats": "Breezy HR", "zyje": True})
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        if z_wpisem:
            pamiec.zapisz(FIRMA, "Breezy HR", TABLICA, "chatgpt")
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        wpis = pamiec.odczytaj(FIRMA)
    assert (wynik["kanal_url"], wynik["ats"], wynik["_grupa"]) == (None, None, "brak")
    assert "brak skryptu" in wynik["uwagi"]
    assert model.call_args.kwargs["tablica"] == (TABLICA if z_wpisem else "")  # wpis tylko jako punkt startu
    assert (wpis or {}).get("tablica") == (TABLICA if z_wpisem else None)
    metryki = {}
    zwiad_pamieci.dolicz(metryki, wynik)
    assert (metryki.get("brak"), metryki.get("chatgpt", 0)) == (1, 0)


# --- 2. Skrypt staje na pierwszej sprzeczności: ta sama rola u innej firmy przed właściwą stroną ---

def _strony_sporu():
    return {SPORNY: (200, _strona(ROLE[0], firma=INNA_FIRMA)), WLASCIWY: (200, _strona(ROLE[0]))}


def _droga(skrypt, monkeypatch, droga, strony):
    """Ustawia jedną drogę skryptu tak, że sporna strona jest pierwsza, a właściwa druga; zwraca argumenty zwiadu."""
    monkeypatch.setattr(skrypt, "SYSTEMY", [])
    monkeypatch.setattr(skrypt, "linki_ats", lambda _zr: [])
    if droga == "wykaz":
        pozycje = [{"tytul": ROLE[0], "url": SPORNY}, {"tytul": ROLE[0], "url": WLASCIWY}]
        monkeypatch.setattr(skrypt, "SYSTEMY", [("Atrapa", lambda ident: pozycje if ident == "nordwindrobotics" else [])])
        return {}
    if droga == "adres ogłoszenia":
        zrodlo = "https://nordwindrobotics.test/jobs/1-data-engineer"
        strony[zrodlo] = strony[SPORNY]
        monkeypatch.setattr(skrypt, "SYSTEMY", [("Atrapa", lambda ident: [{"tytul": ROLE[0], "url": WLASCIWY}])])
        return {"url_oferty": zrodlo, "sporny": zrodlo}
    if droga == "linki ze strony":
        monkeypatch.setattr(skrypt, "linki_ats", lambda _zr: [SPORNY, WLASCIWY])
        return {"domena": "nordwind.test"}
    if droga == "mapa strony":
        monkeypatch.setattr(skrypt, "z_mapy", lambda host, **kw: [SPORNY, WLASCIWY] if "nordwind.test" in host else [])
        return {"domena": "nordwind.test"}
    # tablica z odsyłacza: pierwsza pozycja wykazu Breezy HR to ta rola u innej firmy, druga to właściwa strona
    strony[_adres(ROLE[0])] = strony[SPORNY]
    strony["https://nwr.breezy.hr/json"] = (200, json.dumps(
        [{"name": ROLE[0], "url": _adres(ROLE[0])}, {"name": f"{ROLE[0]} II", "url": WLASCIWY}]))
    monkeypatch.setattr(skrypt, "linki_ats", lambda _zr: [TABLICA])
    return {"domena": "nordwind.test", "sporny": _adres(ROLE[0])}


@pytest.mark.parametrize("droga", ["wykaz", "adres ogłoszenia", "linki ze strony", "mapa strony", "tablica z odsyłacza"])
def test_skrypt_zatrzymuje_sie_na_pierwszej_sprzecznosci(skrypt, monkeypatch, droga):
    strony = _strony_sporu()
    arg = _droga(skrypt, monkeypatch, droga, strony)
    sporny = arg.pop("sporny", SPORNY)
    siec = _siec(skrypt, monkeypatch, strony)
    wynik = skrypt.zwiad(FIRMA, ROLE[0], arg.get("url_oferty", ""), arg.get("domena", ""))
    assert wynik["kanal_url"] is None and wynik["adres"] == sporny
    assert zwiad_pamieci.spor(wynik, FIRMA) and wynik["firma"] == INNA_FIRMA
    assert WLASCIWY not in siec.pobrane  # druga strona nie wygrywa bez pytania


def test_odsylacze_z_listy_staja_na_pierwszej_sprzecznosci(skrypt, monkeypatch):
    """Strona listy z odsyłaczami: sporna pozycja zatrzymuje przegląd, zanim właściwa wygra bez pytania."""
    lista = "https://nordwind.test/careers"
    prawdziwe = skrypt.dop.ogloszenie_html

    def ogloszenie(html, url, *a, **kw):
        return ("", False, "", [SPORNY, WLASCIWY]) if url == lista else prawdziwe(html, url, *a, **kw)

    monkeypatch.setattr(skrypt.dop, "ogloszenie_html", ogloszenie)
    siec = _siec(skrypt, monkeypatch, {**_strony_sporu(), lista: (200, "<ul></ul>")})
    wynik = skrypt.sprawdz_link(lista, FIRMA, ROLE[0])
    assert wynik["adres"] == SPORNY and zwiad_pamieci.spor(wynik, FIRMA)
    assert WLASCIWY not in siec.pobrane


def test_wynik_skryptu_ze_sprzecznoscia_staje_sie_sporem_w_kroku(skrypt, monkeypatch, tmp_path):
    strony = _strony_sporu()
    _droga(skrypt, monkeypatch, "wykaz", strony)
    _siec(skrypt, monkeypatch, strony)
    model = _model(monkeypatch, lambda o, tablica="": pytest.fail("po sporze model nie jest wołany"))
    with pamiec_tablic.uzyj(tmp_path / "stan.db") as pamiec:
        wynik = odsiew_zwiad.kanal_recon(_oferta(ROLE[0]))
        assert pamiec.odczytaj(FIRMA) is None
    assert wynik["kanal_url"] is None and wynik["spor_kanalu"]["adres"] == SPORNY
    model.assert_not_called()


# --- 3. Pełny odsiew i ponowny triaż: pamięć, podsumowanie i pytanie jak w kroku kanału ---

def _spor_kroku(o):
    return {**zwiad_pamieci.wynik_sporu(o, SPOR_SKRYPTU), "_grupa": "brak", "_czas_s": 3.0}


def test_pelny_odsiew_zapisuje_spor_jako_do_potwierdzenia_z_pamiecia(monkeypatch, tmp_path):
    pamieci = []
    monkeypatch.setattr(ust, "KON_AUTOMATU", {"sciezki.stan_db": str(tmp_path / "stan.db")})
    monkeypatch.setattr(ust, "DANE", {})
    monkeypatch.setattr(wiersze, "NA_SUCHO", False)
    monkeypatch.setattr(przebieg, "kanal_recon", lambda o: pamieci.append(pamiec_tablic.biezaca()) or _spor_kroku(o))
    with kanal_biegu.zbieraj() as zbior:
        wpis, info = przebieg.ocen_kandydata({"id": 9, "title": "Data Engineer"}, {}, "KANDYDAT", "ok")
        opis = kanal_biegu.opis()
    assert info == "do potwierdzenia" and wpis["Kanał"].startswith("do potwierdzenia | Na stronie")
    assert wpis["Kanał URL"] == "" and not kopie.kanal_poprawny(wpis["Kanał"])  # nie trafia na duble
    assert pamieci[0] is not None and Path(pamieci[0].sciezka) == tmp_path / "stan.db"
    assert zbior.spory[9]["adres"] == SPOR_SKRYPTU["adres"]
    assert opis.endswith("bez wyniku 1 (3 s)")


def test_pelny_odsiew_na_sucho_bez_pamieci_i_bez_pytania(monkeypatch, tmp_path):
    pamieci = []
    monkeypatch.setattr(ust, "KON_AUTOMATU", {"sciezki.stan_db": str(tmp_path / "stan.db")})
    monkeypatch.setattr(ust, "DANE", {})
    monkeypatch.setattr(wiersze, "NA_SUCHO", True)
    monkeypatch.setattr(przebieg, "kanal_recon", lambda o: pamieci.append(pamiec_tablic.biezaca()) or _spor_kroku(o))
    with kanal_biegu.zbieraj() as zbior:
        przebieg.ocen_kandydata({"id": 9, "title": "Data Engineer"}, {}, "KANDYDAT", "ok")
    assert pamieci == [None] and zbior.spory == {}


def test_pelny_odsiew_zaklada_pytanie_po_zapisie_wpisu(konto, monkeypatch, tmp_path):
    kon = {"sciezki.wyniki": str(tmp_path / "wyniki"), "sciezki.stan_db": str(tmp_path / "stan.db")}
    stan = st.Stan(tmp_path / "stan.db")
    monkeypatch.setattr(kanal_biegu.spor_kanalu, "zglos_z_cyklu",
                        lambda k, t, w, s: kanal_biegu.spor_kanalu.zglos(k, stan, {**w, "tab": t}, s))
    monkeypatch.setattr(ust, "KON_AUTOMATU", kon)
    kolejnosc = []
    monkeypatch.setattr(po_odsiewie, "zapisz", lambda t, wpisy: kolejnosc.append(("zapis", wpisy[-1]["Kanał"])))
    monkeypatch.setattr(po_odsiewie, "_ocen", lambda *a: {"id": 9, "Triaż": "KANDYDAT", "Kanał": "do potwierdzenia | x"})
    monkeypatch.setattr(po_odsiewie, "pakiet", lambda w: {"id": w["id"]})
    monkeypatch.setattr(po_odsiewie.skrypt_zapis, "odczytaj", lambda o: {})
    b = SimpleNamespace(dry_run=False, patches={625: []}, zapisane={625: 0})
    wiersz = wiersz_oferty(id_=9, tytul="Data Engineer")
    with kanal_biegu.zbieraj() as zbior:
        zbior.spory[9] = dict(SPOR_SKRYPTU)
        po_odsiewie.ocen_oferty_w_grze(625, b, [wiersz], {9: {"odsiew_skryptem": ""}}, None)
    assert kolejnosc == [("zapis", "do potwierdzenia | x")] and zbior.spory == {}
    assert stan.stan_wiersza(625, 9) == st.DECYZJA
    otwarte = roz.otwarte(roz.wczytaj(teczka.znajdz(Path(kon["sciezki.wyniki"]), 625, 9)), "kanal")
    assert [r["linki"]["strona"]["url"] for r in otwarte] == [SPOR_SKRYPTU["adres"]]
    stan.zamknij()


def test_ponowny_triaz_po_pytaniu_o_tryb_zaklada_pytanie_o_spor(konto, monkeypatch, tmp_path):
    wyniki = tmp_path / "wyniki"
    stan = st.Stan(tmp_path / "stan.db")
    wiersz = {**wiersz_oferty(id_=9, tytul="Data Engineer"), "tab": 625}
    aplikacja = {"tab": 625, "wiersz": 9, "zmieniono": "x"}
    kat = teczka.zaloz(wyniki, {"tab": 625, "id": 9, "firma": FIRMA, "tytul": "Data Engineer", "url": ""}, "t",
                       datetime.date(2026, 12, 17))
    monkeypatch.setattr(stan, "aplikacje", lambda s: [aplikacja])
    monkeypatch.setattr(teczka, "indeks", lambda w: {(625, 9): kat})
    monkeypatch.setattr(przelicz_pytania_trybu, "_pytania", lambda k: ([], [{"id": "tryb-1"}]))
    monkeypatch.setattr(stan, "aplikacja", lambda t, w: aplikacja)
    monkeypatch.setattr(przelicz_pytania_trybu.tryb, "rozstrzygnij",
                        lambda o, k, a: {"werdykt": przelicz_pytania_trybu.tryb.PASUJE, "cytat": "zdalnie"})

    def po_ocenie(oferta, wynik, kandydat):
        kanal_biegu.szukaj({"id": 9}, _spor_kroku)  # zwiad po ocenie trafia na spór
        return {"id": 9, "Kanał": "do potwierdzenia | x"}

    monkeypatch.setattr(przelicz_pytania_trybu, "_wpis_po_ocenie", po_ocenie)
    monkeypatch.setattr(przelicz_pytania_trybu, "_zastosuj", lambda *a: True)
    magazyn = SimpleNamespace(wiersze_odsiewu=lambda t: [wiersz])
    liczby = przelicz_pytania_trybu.przelicz(magazyn, stan, wyniki, {}, SimpleNamespace(uzyto=0))
    assert liczby["zamkniete"] == 1 and liczby["adresy"].endswith("bez wyniku 1 (3 s)")
    otwarte = roz.otwarte(roz.wczytaj(teczka.znajdz(wyniki, 625, 9)), "kanal")
    assert [r["linki"]["strona"]["url"] for r in otwarte] == [SPOR_SKRYPTU["adres"]]
    assert "bez wyniku 1" in przelicz_pytania_trybu.podsumowanie(liczby)
    stan.zamknij()
