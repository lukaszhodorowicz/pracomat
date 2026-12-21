"""Tryb pracy z formularza SmartRecruiters: od ogłoszenia Pracuj.pl przez cykl i krok kanału do karty oferty (cv-match-239).

Adres formularza pracodawcy z danych strony Pracuj.pl trafia do kroku kanału, a tryb czyta z niego wspólna droga
odczytu trybu ze strony pracodawcy (cv-match-233: `odsiew/tryb_pracodawcy.py`, `automat/tryb_strony.py`).
Dane zmyślone; odpowiedź publicznego API i strona ogłoszenia to wzorce w pamięci. Bez modelu i bez sieci.
"""

from __future__ import annotations

import json
from threading import Lock
from unittest.mock import Mock

import pytest

import pomoc
import pomoc_odsiew as po
import test_pracuj_formularz_pracodawcy as tp
from automat import kroki_kanal, oferta_ekran, oferty_magazyn, oferty_tryb, tryb_strony
from automat import rozstrzygniecia as roz
from automat import stan as st
from automat.kroki_bramki import Zatrzymanie
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew import kanal_uruchom, skrypt_ocena as so, skrypt_ustawienia as su, tryb_pracodawcy, ustawienia as ust, wiersze, zwiad
from test_pracuj_formularz_pracodawcy import skrypt  # noqa: F401 — fixture

BEZ_TRYBU = "Budujesz automatyzacje dla zespołu marketingu. " * 12
ZDALNIE = BEZ_TRYBU + "Pracujesz w pełni zdalnie z dowolnego miejsca."
API = "https://api.smartrecruiters.com/v1/companies/AlfaStudio/postings/700000000000001"
PROFIL_ZDALNY = {"preferencje": {"tryb_pracy": ["zdalna"]}}
PROFIL_HYBRYDA = {"preferencje": {"tryb_pracy": ["zdalna", "hybrydowa"]}}
ETYKIETA = {"zdalna": "Zdalna", "hybrydowa": "Hybrydowa"}


def _api(monkeypatch, remote=False, hybrid=False, kod=200):
    """Atrapa sieci odczytu trybu: publiczne dane ogłoszenia SmartRecruiters, reszta stron niedostępna."""
    tresc = json.dumps({"location": {"city": "Kraków", "remote": remote, "hybrid": hybrid}})
    http = Mock(side_effect=lambda url, naglowki=None, timeout=0: (kod, tresc, url) if url == API and kod == 200 else (404, "", url))
    monkeypatch.setattr(tryb_strony, "pobierz_http", http)
    return http


def _zapytania_api(http) -> int:
    return sum(1 for c in http.call_args_list if c.args[0] == API)


def _tryb_na_karcie(zapis: dict, tryb: str, pole: str) -> None:
    tp_ = zapis["tryb_pracodawcy"]
    assert (tp_["tryb"], tp_["zrodlo"], tp_["cytat"], tp_["adres"]) == (tryb, "strona pracodawcy", pole, tp.SMARTR)


# ---------- cykl: ogłoszenie Pracuj.pl -> zwiad -> magazyn -> karta ----------

@pytest.fixture
def cykl(monkeypatch, tmp_path, skrypt):  # noqa: F811 — fixture
    """(przebieg kroku kanału cyklu dla jednej oferty, konfiguracja z magazynem SQLite)."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))
    kon = pomoc.kon(2)
    kon.dane.update(magazyn="sqlite", auto_odrzut_powody=[], sqlite={"plik": str(tmp_path / "oferty.db"), "tabele": [624]})
    kon.dane["sciezki"]["wyniki"] = str(tmp_path / "wyniki")
    mag = MagazynSqlite(kon)
    monkeypatch.setattr(ust, "TABELE", [624])
    monkeypatch.setattr(zwiad, "warstwy", skrypt)
    tp._strony(monkeypatch, skrypt, tp.ATS)

    def uruchom(opis=BEZ_TRYBU, work_mode="", profil=PROFIL_ZDALNY, oid=41, zwiad_fn=zwiad.kanal_recon, zamek=None):
        su.zastosuj({}, profil)
        oceny = [so.ocena("długość opisu", so.PRZECHODZI, "ok"), so.ocena("tryb pracy", so.NIE_WIEM, "brak słów", krok=2)]
        o = {"tab": 624, "id": oid, "tytul": tp.TYTUL, "firma": tp.FIRMA, "url": tp.OGLOSZENIE, "opis": opis,
             "work_mode": work_mode, "triaz": "DO_POTWIERDZENIA_KRYTERIUM", "zrodlo": "czujka:pracuj",
             "odsiew_skryptem": json.dumps({"odsiew": oceny, "status": "w grze", "tryb_oferty": None})}
        with mag._db(utworz=True) as db:
            db.execute(f"INSERT INTO oferty ({', '.join(o)}) VALUES ({', '.join('?' * len(o))})", tuple(o.values()))
        wiersz = next(w for w in mag.wiersze_odsiewu(624) if w["id"] == oid)
        return kanal_uruchom.szukaj_kanalu_oferty(mag, 624, wiersz, zwiad_fn=zwiad_fn, dzis="2026-12-16", zamek=zamek)

    with po.osobna_pula():
        wiersze.MAG = mag
        uruchom.mag = mag
        yield uruchom, kon


ODRZUT = ("odrzut", tryb_pracodawcy.ODRZUT_TRYBU)


@pytest.mark.parametrize("pole, profil, wynik, tryb", [
    pytest.param("remote", PROFIL_ZDALNY, ("ok", "SmartRecruiters"), "zdalna", id="remote"),
    pytest.param("hybrid", PROFIL_HYBRYDA, ("ok", "SmartRecruiters"), "hybrydowa", id="hybrid-w-profilu"),
    pytest.param("hybrid", PROFIL_ZDALNY, ODRZUT, "hybrydowa", id="hybrid-poza-profilem"),
])
def test_tryb_z_formularza_trafia_z_ogloszenia_na_karte(cykl, monkeypatch, pole, profil, wynik, tryb):
    uruchom, kon = cykl
    http = _api(monkeypatch, **{pole: True})

    assert uruchom(profil=profil) == wynik

    assert _zapytania_api(http) == 1
    [o] = oferty_magazyn.oferty(kon)
    zapis = json.loads(o["odsiew_skryptem"])
    _tryb_na_karcie(zapis, tryb, pole)
    ocena = next(x for x in zapis["odsiew"] if x["kryterium"] == "tryb pracy")
    assert ocena["decyzja"] == (so.PRZECHODZI if wynik[0] == "ok" else so.ODPADA)
    assert (o["triaz"] == "ODRZUC") is (wynik[0] == "odrzut")
    s = st.Stan(":memory:", 2)
    karta = oferta_ekran.strona_oferta(Widok(kon, s, "zn", True), 624, 41)
    s.zamknij()
    assert oferty_tryb.etykieta_pracodawcy(o) == ETYKIETA[tryb] and ETYKIETA[tryb] in karta and "strona pracodawcy" in karta
    assert zapis["kanal"]["sygnatura"]  # kopie ogłoszenia mogą wziąć ten wynik


WARIANTY = [
    pytest.param("remote", PROFIL_ZDALNY, "ok", "zdalna", id="remote"),
    pytest.param("hybrid", PROFIL_HYBRYDA, "ok", "hybrydowa", id="hybrid-w-profilu"),
    pytest.param("hybrid", PROFIL_ZDALNY, "odrzut", "hybrydowa", id="hybrid-poza-profilem"),
]


@pytest.mark.parametrize("chwila", ["zwiad", "api"])
@pytest.mark.parametrize("pole, profil, kat, tryb", WARIANTY)
def test_tryb_z_formularza_nie_kasuje_rownoleglego_zapisu_w_odsiewie(cykl, monkeypatch, pole, profil, kat, tryb, chwila):
    """Zapis w `odsiew_skryptem` zrobiony w trakcie zwiadu albo zapytania do SmartRecruiters zostaje obok kanału i trybu."""
    uruchom, kon = cykl
    http = _api(monkeypatch, **{pole: True})

    zamek = Lock()
    zapisy_w_cyklu = []
    zapisz = uruchom.mag.zapisz_odsiew

    def zapisz_rownolegle(oid):
        zapisy_w_cyklu.append(zamek.acquire(blocking=False))
        if not zapisy_w_cyklu[-1]:
            return
        try:
            w = uruchom.mag.wiersz(624, oid)
            zapis = {**json.loads(w["odsiew_skryptem"]), "model": {"wartosci": {"work_mode": "rownolegle"}}}
            zapisz(624, [{"id": oid, "odsiew_skryptem": json.dumps(zapis)}])
        finally:
            zamek.release()

    def zapisz_kanal(tab, wpisy):
        assert zamek.locked()
        return zapisz(tab, wpisy)

    monkeypatch.setattr(uruchom.mag, "zapisz_odsiew", zapisz_kanal)

    def zwiad_z_rownoleglym_zapisem(o):
        if chwila == "zwiad":
            zapisz_rownolegle(o["id"])
        return zwiad.kanal_recon(o)

    odpowiedz = http.side_effect

    def http_z_rownoleglym_zapisem(url, naglowki=None, timeout=0):
        if chwila == "api" and url == API:
            zapisz_rownolegle(41)
        return odpowiedz(url, naglowki, timeout)

    http.side_effect = http_z_rownoleglym_zapisem

    assert uruchom(profil=profil, zwiad_fn=zwiad_z_rownoleglym_zapisem, zamek=zamek)[0] == kat
    assert zapisy_w_cyklu == [True]

    assert _zapytania_api(http) == 1
    [o] = oferty_magazyn.oferty(kon)
    zapis = json.loads(o["odsiew_skryptem"])
    assert zapis["model"] == {"wartosci": {"work_mode": "rownolegle"}}
    assert zapis["kanal"]["sygnatura"] and zapis["tryb_pracodawcy"]["tryb"] == tryb
    assert o["kanal_url"] == tp.SMARTR


@pytest.mark.parametrize("pole, profil, kat, tryb", WARIANTY)
def test_druga_kopia_ogloszenia_bierze_kanal_i_tryb_bez_zwiadu(cykl, monkeypatch, pole, profil, kat, tryb):
    """Kopia tego samego ogłoszenia (inne miasto) bierze kanał z kopii, tryb formularza i ocenę trybu bez zapytań."""
    uruchom, kon = cykl
    http = _api(monkeypatch, **{pole: True})
    zwiady = []

    def licz_zwiad(o):
        zwiady.append(o["id"])
        return zwiad.kanal_recon(o)

    assert uruchom(profil=profil, oid=41, zwiad_fn=licz_zwiad)[0] == kat
    wynik = uruchom(profil=profil, oid=42, zwiad_fn=licz_zwiad)

    assert wynik == (("z_kopii", "624/41") if kat == "ok" else ODRZUT)
    assert zwiady == [41] and _zapytania_api(http) == 1
    kopia = next(o for o in oferty_magazyn.oferty(kon) if o["id"] == 42)
    zapis = json.loads(kopia["odsiew_skryptem"])
    assert kopia["kanal_url"] == tp.SMARTR and zapis["kanal"]["skopiowano_z"] == "624/41"
    _tryb_na_karcie(zapis, tryb, pole)
    ocena = next(x for x in zapis["odsiew"] if x["kryterium"] == "tryb pracy")
    assert ocena["decyzja"] == (so.PRZECHODZI if kat == "ok" else so.ODPADA)
    assert (kopia["triaz"] == "ODRZUC") is (kat == "odrzut")
    assert oferty_tryb.etykieta_pracodawcy(kopia) == ETYKIETA[tryb]


def test_blad_sieci_nie_zmienia_oceny_ani_kanalu(cykl, monkeypatch):
    uruchom, kon = cykl
    _api(monkeypatch, kod=0)
    assert uruchom() == ("ok", "SmartRecruiters")
    [o] = oferty_magazyn.oferty(kon)
    assert o["kanal_url"] == tp.SMARTR and "tryb_pracodawcy" not in json.loads(o["odsiew_skryptem"])


# ---------- krok kanału przed pisaniem CV (dawna oferta bez zapisanego trybu) ----------

def _krok(tmp_path, skrypt, monkeypatch, *, profil=PROFIL_ZDALNY, **oferta):  # noqa: F811
    tp._strony(monkeypatch, skrypt, tp.ATS)
    k = tp._kontekst(tmp_path, kanal_url=tp.SMARTR, kanal="SmartRecruiters", opis=BEZ_TRYBU, **oferta)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    k.narzedzia.zwiad_kanalu.side_effect = lambda firma, tytul, job: skrypt.zwiad(firma, tytul, job)
    k.narzedzia.czytaj_tryb_strony.side_effect = lambda url, **kw: tryb_strony.pobierz_dane_strony(url, **kw)
    k.magazyn = Mock()
    k.dane["kandydat"] = profil
    return k


@pytest.mark.parametrize("pole, profil, tryb", [("remote", PROFIL_ZDALNY, "zdalna"), ("hybrid", PROFIL_HYBRYDA, "hybrydowa")],
                         ids=["remote", "hybrid"])
def test_krok_kanalu_zapisuje_zgodny_tryb_i_pisze_dalej(tmp_path, skrypt, monkeypatch, pole, profil, tryb):  # noqa: F811
    _api(monkeypatch, **{pole: True})
    k = _krok(tmp_path, skrypt, monkeypatch, profil=profil)

    kroki_kanal.krok_kanal(k)

    [(tab, [wpis])] = [c.args for c in k.magazyn.zapisz_odsiew.call_args_list]
    assert tab == 624
    _tryb_na_karcie(json.loads(wpis["odsiew_skryptem"]), tryb, pole)
    assert oferty_tryb.etykieta_pracodawcy(k.oferta) == ETYKIETA[tryb]
    assert not roz.otwarte(tmp_path, "tryb")


def test_hybryda_poza_profilem_zatrzymuje_przed_pisaniem_a_pisz_wyjatkowo_puszcza(tmp_path, skrypt, monkeypatch):  # noqa: F811
    _api(monkeypatch, hybrid=True)
    k = _krok(tmp_path, skrypt, monkeypatch)
    with pytest.raises(Zatrzymanie, match="tryb pracy nie pasuje do Profilu"):
        kroki_kanal.krok_kanal(k)
    k.dane["pomin_kontrole"] = {"tryb"}
    kroki_kanal.krok_kanal(k)
    assert k.dane["kanal_url"] == tp.SMARTR


@pytest.mark.parametrize("oferta", [{"work_mode": "Praca zdalna"}, {"opis": ZDALNIE}], ids=["pole-portalu", "opis"])
def test_spor_ogloszenia_z_formularzem_rozstrzyga_czlowiek(tmp_path, skrypt, monkeypatch, oferta):  # noqa: F811
    _api(monkeypatch, hybrid=True)
    k = _krok(tmp_path, skrypt, monkeypatch, profil=PROFIL_HYBRYDA)
    k.oferta.update(oferta)

    for _ in range(2):  # ponowny bieg nie dokłada drugiego pytania
        with pytest.raises(roz.OczekujeNaDecyzje):
            kroki_kanal.krok_kanal(k)
    [pytanie] = roz.otwarte(tmp_path, "tryb", wstrzymuje=True)
    tekst = json.dumps(pytanie, ensure_ascii=False).lower()
    assert "hybrid" in tekst and "zdaln" in tekst and tp.SMARTR.lower() in tekst

    roz.zapisz(tmp_path, [{**pytanie, "odpowiedz": pytanie["odpowiedzi"][0]["dzialanie"]}])
    kroki_kanal.krok_kanal(k)  # zgoda właściciela kończy sprawdzanie
    assert k.dane["kanal_url"] == tp.SMARTR
