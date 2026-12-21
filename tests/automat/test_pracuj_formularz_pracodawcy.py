"""Ogłoszenie Pracuj.pl z formularzem pracodawcy (cv-match-239): adres przed pisaniem CV, wysyłka bez fałszywej obietnicy.

Dane zmyślone; strony Pracuj.pl to krótkie wzorce z `__NEXT_DATA__` w tym samym układzie co na portalu
(`applying.strefa`, `applying.ats.formUrl`, `externalAtsAddress` na ekranie pośrednim). Przeglądarka i sieć to atrapy.
"""

from __future__ import annotations

import datetime
import json
import re
import sqlite3
from html import unescape
from pathlib import Path
from unittest.mock import Mock

import pytest

import pomoc
from automat import api_wysylki as aw
from automat import kontrola_formularza as kf
from automat import korekta_potwierdzen as korekta
from automat import kroki_bramki, kroki_kanal, kroki_wyjscie, oferta_ekran, teczka, zwiad_api
from automat import narzedzia_agenta as na
from automat import pracuj_aplikacja as pa
from automat import stan as st
from automat import stan_oferty_opis as opis_stanu
from automat import wysylka_obsluga as wo
from automat import wysylka_puls as wp
from automat import wysylka_pracuj
from automat.agent_wysylki import Stop
from automat.przebieg_wysylki import Przebieg
from automat.stan_wysylki import Wysylki
from automat.strona_teczki import akcje_oferty
from automat.strona_widok import Widok
from automat.systemy import System
from pomoc_serwer import AtrapaMagazynu

FIRMA, TYTUL = "Alfa Studio S.A.", "Specjalista ds. AI"
OGLOSZENIE = "https://www.pracuj.pl/praca/specjalista-ds-ai-krakow,oferta,1000000001"
APLIKUJ = "https://www.pracuj.pl/aplikuj/specjalista-ds-ai-krakow,oferta,1000000001"
SMARTR = "https://jobs.smartrecruiters.com/AlfaStudio/700000000000001-specjalista-ds-ai?trid=abc"
ERECR = "https://system.erecruiter.pl/FormTemplates/RecruitmentForm.aspx?WebID=0123456789abcdef"
LEVER = "https://jobs.lever.co/alfa/0000-1111"
POSREDNI = "https://www.pracuj.pl/aplikowanie/formularz-pracodawcy/1000000001?apid=x&oca=None&acv=0"
DZIEKUJEMY_EX = "https://dziekujemy.pracuj.pl/specjalista-ds-ai-krakow,oferta,1000000001?apid=x&oca=None&ex=1"
TOKEN = "token-testowy-wysylki-0123456789"

STREFA = {"applyUrl": APLIKUJ, "oneClickApply": True, "ats": None, "eRecruiter": None,
          "strefa": {"questionnaireAfterApplyEnabled": True, "optionalCv": False}}
ATS = {"applyUrl": APLIKUJ, "oneClickApply": False, "ats": {"formUrl": SMARTR, "formMode": "single"},
       "eRecruiter": None, "strefa": None}
ERECRUITER = {"applyUrl": APLIKUJ, "oneClickApply": True, "ats": None,
              "eRecruiter": {"formUrl": ERECR, "formMode": "single"}, "strefa": None}


def strona_pracuj(applying=None, *, posredni: str = "") -> str:
    """Wzorzec strony Pracuj.pl: JSON-LD ogłoszenia i `__NEXT_DATA__` z `applying` albo z `externalAtsAddress`."""
    props: dict = {"dehydratedState": {"queries": [{"state": {"data": {"attributes": {"applying": applying}}}}]}}
    if posredni:
        props = {"externalAtsAddress": posredni, "offer": {"offerApplyType": {"ats": {"formMode": "single"}}}}
    return (
        '<script type="application/ld+json">{"@type":"JobPosting","title":"%s","hiringOrganization":{"name":"%s"}}'
        "</script><h1 data-test=\"text-positionName\">%s</h1>"
        f'<a data-test="anchor-apply" href="{APLIKUJ}">Aplikuj</a>' % (TYTUL, FIRMA, TYTUL)
        + f'<script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": props}})}</script>'
    )


# ---------- 1. sposób aplikowania z danych strony ----------

@pytest.mark.parametrize("applying, posredni, oczekiwany", [
    pytest.param(STREFA, "", (False, "", "pracuj", "strefa"), id="wewnetrzne"),
    pytest.param(ATS, "", (True, SMARTR, "SmartRecruiters", "ats"), id="zewnetrzne-ats"),
    pytest.param(ERECRUITER, "", (True, ERECR, "eRecruiter", "eRecruiter"), id="zewnetrzne-erecruiter"),
    pytest.param(None, SMARTR, (True, SMARTR, "SmartRecruiters", "ekran pośredni"), id="ekran-posredni"),
])
def test_sposob_aplikowania_z_danych_strony(applying, posredni, oczekiwany):
    s = pa.sposob(strona_pracuj(applying, posredni=posredni))
    assert (s["zewnetrzny"], s["adres"], s["system"], s["rodzaj"]) == oczekiwany


def test_strona_bez_danych_aplikowania_nie_zgaduje():
    assert pa.sposob("<h1>Specjalista</h1>") is None
    assert pa.sposob('<script id="__NEXT_DATA__">{zły json</script>') is None


@pytest.fixture
def skrypt(monkeypatch):
    modul = kroki_bramki._modul(pomoc.KORZEN / "bin/zwiad-kanal-bez-ai.py", "zwiad_pracuj_239")
    monkeypatch.setattr(modul, "kod", lambda url: (404, url))
    monkeypatch.setattr(modul, "z_mapy", lambda *a, **kw: [])
    monkeypatch.setattr(modul, "SYSTEMY", [])
    monkeypatch.setattr(zwiad_api, "zwiad", lambda _: None)
    return modul


def _strony(monkeypatch, skrypt, applying):
    strony = {OGLOSZENIE: strona_pracuj(applying), APLIKUJ: '<form><input type="file"></form>'}
    pobierz = Mock(side_effect=lambda url: (200, strony[url], url) if url in strony else (403, "", url))
    monkeypatch.setattr(skrypt, "pobierz", pobierz)
    return pobierz


@pytest.mark.parametrize("applying, kanal, ats", [
    pytest.param(STREFA, OGLOSZENIE, "pracuj", id="wewnetrzne"),
    pytest.param(ATS, SMARTR, "SmartRecruiters", id="zewnetrzne"),
])
def test_zwiad_bez_klikania_i_modelu_daje_prawdziwy_adres(skrypt, monkeypatch, applying, kanal, ats):
    pobierz = _strony(monkeypatch, skrypt, applying)

    wynik = skrypt.zwiad(FIRMA, TYTUL, OGLOSZENIE)

    assert (wynik["kanal_url"], wynik["ats"], wynik["zyje"]) == (kanal, ats, True)
    assert SMARTR not in [w.args[0] for w in pobierz.call_args_list]  # formularza pracodawcy nie otwiera
    if applying is ATS:
        assert wynik["pracuj_formularz_pracodawcy"]["zrodlo"] == "applying.ats.formUrl"
        assert wynik["adres_ogloszenia"] == OGLOSZENIE


def test_zewnetrzny_adres_trafia_na_karte_oferty_w_kroku_kanalu_cyklu(skrypt, monkeypatch):
    from odsiew import kanal_uruchom, zwiad

    _strony(monkeypatch, skrypt, ATS)
    monkeypatch.setattr(zwiad, "warstwy", skrypt)
    mag = Mock()
    mag.zapisz_odsiew.return_value = []
    mag.wiersz.return_value = {}
    mag.wiersze_kopii.return_value = []  # brak innych kopii ogłoszenia: zwiad idzie na żywo
    wiersz = {"id": 41, "Job Title": TYTUL, "Company": FIRMA, "Job URL": OGLOSZENIE, "Job Description": "opis"}

    kat, info = kanal_uruchom.szukaj_kanalu_oferty(mag, 624, wiersz, zwiad_fn=zwiad.kanal_recon, dzis="2026-12-16")

    assert (kat, info) == ("ok", "SmartRecruiters")
    [(tab, [wpis])] = [c.args for c in mag.zapisz_odsiew.call_args_list]
    assert (tab, wpis["Kanał URL"], wpis["Kanał"]) == (624, SMARTR, "SmartRecruiters")


def _kontekst(tmp_path, **oferta):
    narzedzia = Mock()
    narzedzia.zwiad_api.return_value = None
    narzedzia.repo = pomoc.KORZEN
    return kroki_kanal.Kontekst(pomoc.kon(), None, narzedzia, tmp_path, Mock(), {
        "firma": FIRMA, "tytul": TYTUL, "url": OGLOSZENIE, "tab": 624, "id": 41, **oferta,
    })


@pytest.mark.parametrize("zapisany", ["", SMARTR], ids=["bez-zapisanego", "zapisany-z-cyklu"])
def test_krok_kanalu_przed_pisaniem_cv_zostaje_przy_formularzu_pracodawcy(tmp_path, skrypt, monkeypatch, zapisany):
    _strony(monkeypatch, skrypt, ATS)
    k = _kontekst(tmp_path, kanal_url=zapisany, kanal="SmartRecruiters" if zapisany else "pracuj.pl")
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    k.narzedzia.zwiad_kanalu.side_effect = lambda firma, tytul, job: skrypt.zwiad(firma, tytul, job)

    kroki_kanal.krok_kanal(k)

    assert k.dane["kanal_url"] == SMARTR
    assert not k.dane.get("brak_linku_wysylki")
    assert json.loads((tmp_path / "_surowe/kanal.json").read_text(encoding="utf-8"))["url"] == SMARTR


# ---------- 3. ex=1 nie jest potwierdzeniem ----------

WZORCE_PRACUJ = ("kwestionariusz.pracuj.pl", "dziekujemy.pracuj.pl")


@pytest.mark.parametrize("adres, tekst, znalezione", [
    pytest.param(DZIEKUJEMY_EX, "Udało się zaaplikować", False, id="ex1"),
    pytest.param(DZIEKUJEMY_EX.replace("ex=1", "ex=0"), "", True, id="ex0"),
    pytest.param("https://kwestionariusz.pracuj.pl/x", "", True, id="kwestionariusz"),
])
def test_strona_podziekowania_z_ex1_nie_jest_potwierdzeniem(adres, tekst, znalezione):
    assert kf.potwierdzenie(adres, tekst, WZORCE_PRACUJ)[0] is znalezione


def _wysylka_ex1(s, wiersz=77):
    for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
        s.przejdz(624, wiersz, do, "automat", "", {"firma": FIRMA, "tytul": TYTUL, "url": OGLOSZENIE})
    w = Wysylki(s)
    i = w.zlec(624, wiersz, "proba", "pracuj", "strona", "test")
    w.przyjmij(i, "serwer")
    dowod = {"adres_koniec": DZIEKUJEMY_EX, "potwierdzenie": {"znalezione": True, "cytat": f"adres: {DZIEKUJEMY_EX}"}}
    s.w_zamku(lambda db: (db.execute("UPDATE wysylki SET kliknieto='' WHERE id=?", (i,)), db.commit()))
    w.zakoncz(i, st.WYSLANA, "zgłoszenie poszło w trakcie wypełniania", dowod, "agent:serwer")
    return i


def test_ex1_w_przeskoku_agenta_nie_daje_wyslana():
    b = Mock()
    b.safari.adres.return_value = DZIEKUJEMY_EX
    b.system.return_value = {"wzorzec_potwierdzenia": list(WZORCE_PRACUJ)}
    b.d = {}
    assert na.Bieg.sprawdz_przeskok(b) == ""
    assert "przeskok" not in b.d


def test_dawna_wysylka_z_ex1_dostaje_niepotwierdzone_poleceniem_domyslnie_tylko_wypisuje(tmp_path, capsys, monkeypatch):
    plik = tmp_path / "stan.db"
    s = st.Stan(":memory:", 2)  # stan budowany w pamięci i zapisany do pliku raz: bez fsync przy każdym kroku
    i = _wysylka_ex1(s)
    inna = _wysylka_ex1(s, 78)
    s.w_zamku(lambda db: (db.execute("UPDATE wysylki SET potwierdzenie='mail od firmy' WHERE id=?", (inna,)), db.commit()))
    with sqlite3.connect(plik) as cel:
        s.w_zamku(lambda db: db.backup(cel))
    cel.close()
    s.zamknij()
    kon = pomoc.kon(2)
    kon.dane["sciezki"]["stan_db"] = str(plik)
    monkeypatch.setattr(korekta.konfiguracja, "wczytaj", lambda *_: kon)
    monkeypatch.setattr(korekta.konfiguracja, "sciezka_pliku", lambda a: a or "automat.toml")

    assert korekta.main([]) == 0
    s = st.Stan(plik, 2)
    assert s.stan_wiersza(624, 77) == st.WYSLANA
    assert "624/77 | zadanie" in capsys.readouterr().out

    assert korekta.main(["--zapisz"]) == 0
    s = st.Stan(plik, 2)
    assert (s.stan_wiersza(624, 77), s.stan_wiersza(624, 78)) == (st.WYSLANA_NIEPOTW, st.WYSLANA)
    assert Wysylki(s).zadanie(i)["wynik"] == st.WYSLANA_NIEPOTW
    assert korekta.AKCJA_DZIENNIKA in [d["akcja"] for d in s.decyzje_oferty(624, 77)]
    assert korekta.do_korekty(s) == []
    s.zamknij()


# ---------- 2. program wysyłki na ekranie pośrednim ----------

class _Safari:
    def __init__(self, html, adres=OGLOSZENIE):
        self.html, self._adres, self.idz_do = html, adres, []

    def js(self, kod):
        return {"html": self.html}

    def adres(self):
        return self._adres

    def idz(self, adres):
        self.idz_do.append(adres)
        self._adres = adres


class _Przebieg:
    ustaw_tryb = Przebieg.ustaw_tryb

    def __init__(self, kon, html, tryb="wyslij", zaliczone=()):
        self.kon, self.safari, self.wynik = kon, _Safari(html), {}
        self.z = {"id": 1, "tryb": tryb, "system": "pracuj", "zaliczone_systemy": list(zaliczone)}

    def _czekaj_na_strone(self):
        pass


def _kon_systemy():
    kon = pomoc.kon(2)
    kon.systemy["pracuj"] = System("pracuj", ("pracuj.pl",), zaliczony=True, cv_z_konta=True,
                                   adres_konta_cv="https://www.pracuj.pl/konto/dokumenty")
    kon.systemy["smartrecruiters"] = System("smartrecruiters", ("jobs.smartrecruiters.com",), captcha=True)
    return kon


def test_program_nie_wysyla_przez_pracuj_gdy_formularz_pracodawcy_ma_captcha():
    p = _Przebieg(_kon_systemy(), strona_pracuj(ATS))
    with pytest.raises(Stop) as e:
        wysylka_pracuj.formularz_pracodawcy(p, p.kon.systemy["pracuj"])
    assert "captcha" in str(e.value) and SMARTR in str(e.value)
    assert p.safari.idz_do == []
    assert p.wynik["pracuj_formularz_pracodawcy"]["adres"] == SMARTR


def test_program_idzie_pod_obslugiwany_formularz_pracodawcy_bez_podmiany_cv_na_koncie():
    applying = {**ATS, "ats": {"formUrl": LEVER}}
    p = _Przebieg(_kon_systemy(), strona_pracuj(applying))

    cel = wysylka_pracuj.formularz_pracodawcy(p, p.kon.systemy["pracuj"])

    assert (cel.nazwa, cel.cv_z_konta, p.safari.idz_do) == ("lever", False, [LEVER])


def test_formularz_pracuj_zostaje_przy_pracuj():
    p = _Przebieg(_kon_systemy(), strona_pracuj(STREFA))
    assert wysylka_pracuj.formularz_pracodawcy(p, p.kon.systemy["pracuj"]).nazwa == "pracuj"


def test_agent_nie_klika_kontynuuj_aplikowanie_na_ekranie_posrednim():
    b = Mock()
    b.safari.adres.return_value = POSREDNI
    b.przycisk.return_value = {"sel": "[data-cvm=\"p1\"]", "tekst": pa.PRZYCISK_POSREDNI, "typ": "button"}
    with pytest.raises(na.Odmowa, match="ekran pośredni"):
        na._akcja(b, "klik", ['[data-cvm="p1"]'])
    b.safari.js.assert_not_called()


# ---------- 4 i 5. przycisk w panelu ----------

TERAZ = datetime.datetime(2026, 12, 16, 21, 0, tzinfo=datetime.timezone.utc)


def _swiat(tmp_path, kanal_url):
    kon = _kon_systemy()
    kon.dane["sciezki"]["wyniki"] = str(tmp_path / "wyniki")
    kon.dane["wysylka"] = {"api_token": TOKEN, "milczenie_min": 45, "z_panelu": True}
    s = st.Stan(":memory:", 2)
    o = {"tab": 624, "id": 41, "firma": FIRMA, "tytul": TYTUL, "url": OGLOSZENIE}
    for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
        s.przejdz(624, 41, do, "automat", "", o)
    kat = teczka.zaloz(Path(kon["sciezki.wyniki"]), o, "b", datetime.date(2026, 12, 16))
    for n in ("CV-Anna-Alfa.pdf", "List-Anna-Alfa.pdf"):
        (kat / n).write_bytes(b"%PDF-1.4")
    (kat / "do-wysylki.json").write_text(json.dumps(
        {"kanal_url": kanal_url, "cv": "CV-Anna-Alfa.pdf", "list": "List-Anna-Alfa.pdf"}), encoding="utf-8")
    return kon, s, o, kat


def _puls(s, minut_temu: int):
    """Program wysyłki pytał o zadania `minut_temu`; Lever zaliczony, jak po pierwszej wysyłce z właścicielem."""
    Wysylki(s).zalicz("lever", "test")
    chwila = (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=minut_temu)).isoformat(timespec="seconds")
    wp.zapisz_puls(s)
    s.w_zamku(lambda db: (db.execute("UPDATE wysylka_puls SET czas=?", (chwila,)), db.commit()))


def _decyzja(kon, s):
    strona = oferta_ekran.strona_oferta(Widok(kon, s, "zn", True), 624, 41)
    m = re.search(r'<section id="oferta-decyzja".*?</section>', strona, re.S)
    return unescape(m.group(0)) if m else ""


@pytest.mark.parametrize("kanal_url, puls, wyslij, zdanie", [
    pytest.param(LEVER, 2, True, "", id="program-dziala-system-obslugiwany"),
    pytest.param(LEVER, None, False, wo.NIE_DZIALA, id="usluga-wylaczona"),
    pytest.param(LEVER, 30, False, wo.NIE_DZIALA, id="puls-stary"),
    pytest.param(SMARTR, 2, False, "Formularz SmartRecruiters ma captcha, której program wysyłki nie obchodzi.", id="captcha"),
    pytest.param("https://kariera.alfa.test/praca/1", 2, False, "Program wysyłki nie obsługuje formularza kariera.alfa.test.", id="nieznany"),
    pytest.param("https://sii.pl/praca/1", 2, False, "Formularz sii wymaga logowania, którego program wysyłki nie robi.", id="logowanie"),
])
def test_wyslij_zgloszenie_tylko_gdy_program_dziala_i_obsluguje_system(tmp_path, kanal_url, puls, wyslij, zdanie):
    kon, s, o, kat = _swiat(tmp_path, kanal_url)
    if puls is not None:
        _puls(s, puls)

    akcje = dict(akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon))
    karta = _decyzja(kon, s)

    assert ("wyslij" in akcje) is wyslij
    assert ("Wyślij zgłoszenie" in karta) is wyslij
    if not wyslij:
        assert akcje[wo.AKCJA_FORMULARZ] == zdanie
        assert not {"reczna", "proba"} & set(akcje)
        assert f'href="{kanal_url}" target="_blank"' in karta and zdanie in karta
        assert 'href="teczka/624/41/CV-Anna-Alfa.pdf" download' in karta
        assert 'href="teczka/624/41/List-Anna-Alfa.pdf" download' in karta


def test_wyslij_wraca_gdy_program_znow_pyta_o_zadania(tmp_path):
    kon, s, o, kat = _swiat(tmp_path, LEVER)
    Wysylki(s).zalicz("lever", "test")
    assert "wyslij" not in dict(akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon))
    kod, _ = aw.obsluz_api(kon, AtrapaMagazynu(), s, "GET", "wysylki", {"Authorization": f"Bearer {TOKEN}"}, b"")
    assert kod == 200 and wp.program_dziala(s)
    assert "wyslij" in dict(akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon))


def test_adres_z_dowodu_programu_wygrywa_z_ogloszeniem_pracuj(tmp_path):
    kon, s, o, kat = _swiat(tmp_path, OGLOSZENIE)
    _puls(s, 1)
    w = Wysylki(s)
    i = w.zlec(624, 41, "wyslij", "pracuj", "strona", "test")
    w.przyjmij(i, "serwer")
    w.zakoncz(i, st.ZATRZYMANA, "formularz pracodawcy", {"pracuj_formularz_pracodawcy": pa.sposob(strona_pracuj(ATS))},
              "agent:serwer")
    r = wo.ocena(kon, s, 624, 41, kat)
    assert (r.adres, r.powod) == (SMARTR, "Formularz SmartRecruiters ma captcha, której program wysyłki nie obchodzi.")


def _nieprzyjete(s, minut: int):
    w = Wysylki(s)
    i = w.zlec(624, 41, "wyslij", "lever", "strona", "test")
    chwila = (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=minut)).isoformat(timespec="seconds")
    s.w_zamku(lambda db: (db.execute("UPDATE wysylki SET zlecono=? WHERE id=?", (chwila, i)), db.commit()))
    return w, i


def test_zlecenie_nieprzyjete_przez_10_minut_to_nikt_nie_przyjal_z_wysle_sam(tmp_path):
    kon, s, o, kat = _swiat(tmp_path, LEVER)
    _puls(s, 1)
    w, i = _nieprzyjete(s, 5)
    z = w.ostatnie(624, 41)
    assert opis_stanu.opisz(st.DO_WYSYLKI, z=z).znaczek == "Czeka na wysyłkę"
    assert [a for a, _ in akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon)] == ["cofnij", "odrzuc"]

    starsze = (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=11)).isoformat(timespec="seconds")
    s.w_zamku(lambda db: (db.execute("UPDATE wysylki SET zlecono=? WHERE id=?", (starsze, i)), db.commit()))
    z = w.ostatnie(624, 41)
    d = opis_stanu.opisz(st.DO_WYSYLKI, z=z)
    assert (d.znaczek, "Zajmie się nim agent" in d.co_zrobic) == (wp.NIKT_NIE_PRZYJAL, False)
    assert [a for a, _ in akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon)] == [wo.AKCJA, "odrzuc"]
    karta = _decyzja(kon, s)
    assert 'name="akcja" value="sam"' in karta and "Wyślę sam" in karta and "Zajmie się nim agent" not in karta

    assert aw.obsluz_klik(kon, AtrapaMagazynu(), s, wo.AKCJA, 624, 41, o) == (303, "ok")
    assert s.stan_wiersza(624, 41) == st.CV_GOTOWE
    assert w.ostatnie(624, 41)["wynik"] == "ANULOWANE"
    akcje = dict(akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon))
    assert akcje[wo.AKCJA_FORMULARZ] == f"Program wysyłki nie przyjął zlecenia w ciągu {wp.NIEPRZYJETE_MIN} minut."
    assert f'href="{LEVER}" target="_blank"' in _decyzja(kon, s)


def test_wysle_sam_przy_swiezym_zleceniu_odmawia(tmp_path):
    kon, s, o, _ = _swiat(tmp_path, LEVER)
    _nieprzyjete(s, 3)
    assert aw.obsluz_klik(kon, AtrapaMagazynu(), s, wo.AKCJA, 624, 41, o)[0] == 409
    assert s.stan_wiersza(624, 41) == st.DO_WYSYLKI


# ---------- 6. jedna nazwa systemu i limit 50 znaków ----------

@pytest.mark.parametrize("nazwa", ["pracuj", "pracuj.pl", "Pracuj.pl", "www.pracuj.pl"])
def test_jedna_nazwa_systemu_pracuj(nazwa):
    assert pa.nazwa_systemu(nazwa) == pa.SYSTEM and pa.czy_system_pracuj(nazwa)


def test_wszystkie_miejsca_zapisu_systemu_daja_te_sama_nazwe(skrypt, monkeypatch, tmp_path):
    from automat import kroki_formularz, oferta_brak_linku

    _strony(monkeypatch, skrypt, STREFA)
    assert skrypt.zwiad(FIRMA, TYTUL, OGLOSZENIE)["ats"] == pa.SYSTEM
    assert kroki_formularz.formularz_pracuj(OGLOSZENIE)["system"] == pa.SYSTEM
    kon, s, o, kat = _swiat(tmp_path, LEVER)
    kon.systemy.pop("pracuj")  # bez sekcji w systemy.toml nazwa idzie z hosta „pracuj.pl”
    (kat / "formularz.json").write_text('{"system": "brak formularza", "adres": ""}', encoding="utf-8")
    assert oferta_brak_linku.zapisz_link(kon, s, 624, 41, OGLOSZENIE, o)[0] == 303
    assert json.loads((kat / "formularz.json").read_text(encoding="utf-8"))["system"] == pa.SYSTEM
    assert json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))["kanal"].startswith("pracuj (")


class _K:
    def __init__(self, kat, form, kanal_url=""):
        self.kat, self.dane, self.oferta = kat, {"formularz": form, "kanal_url": kanal_url,
                                                 "kandydat": {"imie": "Anna", "nazwisko": "Kowalska-Wiśniewska"}}, {
            "firma": "Bardzo Długa Nazwa Firmy Konsultingowej Polska sp. z o.o."}


@pytest.mark.parametrize("form, kanal_url", [
    pytest.param({"system": "pracuj"}, OGLOSZENIE, id="pracuj"),
    pytest.param({"system": "pracuj.pl", "adres": OGLOSZENIE}, OGLOSZENIE, id="dawna-nazwa-pracuj.pl"),
    pytest.param({"system": "brak formularza", "adres": ""}, OGLOSZENIE, id="brak-linku-ogloszenie-pracuj"),
])
def test_nazwy_plikow_dla_pracuj_maja_najwyzej_50_znakow(tmp_path, form, kanal_url):
    (tmp_path / "cv-dopasowane.md").write_text("Doświadczenie zawodowe w Polsce", encoding="utf-8")
    (tmp_path / "list-motywacyjny.md").write_text("Szanowni Państwo", encoding="utf-8")
    nazwy = kroki_wyjscie.nazwy_wysylki(_K(tmp_path, form, kanal_url))
    assert max(len(nazwy["cv"]), len(nazwy["list"])) <= pa.MAKS_NAZWY_PLIKU
    assert nazwy["list"].startswith("List-")


def test_nazwy_plikow_innych_systemow_bez_limitu(tmp_path):
    (tmp_path / "cv-dopasowane.md").write_text("Experience", encoding="utf-8")
    (tmp_path / "list-motywacyjny.md").write_text("Dear", encoding="utf-8")
    nazwy = kroki_wyjscie.nazwy_wysylki(_K(tmp_path, {"system": "lever", "adres": LEVER}, LEVER))
    assert len(nazwy["list"]) > pa.MAKS_NAZWY_PLIKU


def test_program_odmawia_nazwy_dluzszej_niz_limit():
    assert pa.nazwa_za_dluga("x" * 51) and not pa.nazwa_za_dluga("x" * 50)
