"""Przycisk, kliknięcie i program wysyłki liczą to samo: system z formularza pracodawcy i jego faktyczny tryb (cv-match-239).

Dane zmyślone. Układ dawnej teczki: kanał Pracuj.pl w `do-wysylki.json`, a o formularzu pracodawcy wie tylko strona
zapisana w dowodzie poprzedniego biegu. Bez przeglądarki, sieci i podprocesów.
"""

from __future__ import annotations

import json

import pytest

import test_pracuj_formularz_pracodawcy as tp
from automat import api_wysylki as aw
from automat import stan as st
from automat import wysylka_obsluga as wo
from automat import wysylka_puls as wp
from automat.stan_wysylki import Wysylki
from automat.strona_teczki import akcje_oferty
from automat.systemy import System
from pomoc_serwer import AtrapaMagazynu

ADRESY = {
    "pracuj": tp.OGLOSZENIE,
    "lever": tp.LEVER,
    "ashby": "https://jobs.ashbyhq.com/alfa/11111111-2222-3333-4444-555555555555",
    "greenhouse": "https://boards.greenhouse.io/alfa/jobs/1",
    "workable": "https://apply.workable.com/alfa/j/ABCDEF0123/",
}
CAPTCHA = "Formularz SmartRecruiters ma captcha, której program wysyłki nie obchodzi."


def _akcje(kon, s, o, kat):
    return dict(akcje_oferty(s, o, 2, 45, True, kat=kat, kon=kon))


def _dawny_dowod(kat, formularz=tp.SMARTR, nazwa="20261216-202803-wyslij"):
    """Dowód sprzed zmiany: ekran pośredni Pracuj.pl w `strona.html`, a `wynik.json` nie mówi o formularzu pracodawcy."""
    bieg = kat / "_wysylka" / nazwa
    bieg.mkdir(parents=True)
    (bieg / "strona.html").write_text(tp.strona_pracuj(posredni=formularz), encoding="utf-8")
    (bieg / "wynik.json").write_text(json.dumps({"system": "pracuj", "adres_koniec": tp.POSREDNI}), encoding="utf-8")


# ---------- 1. dawna teczka z kanałem Pracuj.pl ----------

@pytest.mark.parametrize("puls, zdanie", [(1, CAPTCHA), (None, wo.NIE_DZIALA)], ids=["usluga-dziala", "usluga-wylaczona"])
@pytest.mark.parametrize("historia", ["po-zatrzymaniu", "ponowienie", "nieprzyjete-zamkniete"])
def test_dawna_teczka_pracuj_prowadzi_do_formularza_pracodawcy(tmp_path, puls, zdanie, historia):
    kon, s, o, kat = tp._swiat(tmp_path, tp.OGLOSZENIE)
    _dawny_dowod(kat)
    w = Wysylki(s)
    w.zalicz("pracuj", "test")
    i = w.zlec(624, 41, "wyslij", "pracuj", "strona", "test")
    w.przyjmij(i, "serwer")
    w.zakoncz(i, st.ZATRZYMANA, "ekran pośredni", {"adres_koniec": tp.POSREDNI}, "agent:serwer")
    if historia == "ponowienie":  # dowód nowszego biegu nic nie mówi o formularzu
        (kat / "_wysylka" / "20261216-210000-wyslij").mkdir()
        (kat / "_wysylka" / "20261216-210000-wyslij" / "wynik.json").write_text("{}", encoding="utf-8")
    if historia == "nieprzyjete-zamkniete":
        tp._nieprzyjete(s, wp.NIEPRZYJETE_MIN + 1)
        assert aw.obsluz_klik(kon, AtrapaMagazynu(), s, wo.AKCJA, 624, 41, o) == (303, "ok")
        if puls is None:
            zdanie = f"Program wysyłki nie przyjął zlecenia w ciągu {wp.NIEPRZYJETE_MIN} minut."
    if puls is not None:
        wp.zapisz_puls(s)
        if historia == "nieprzyjete-zamkniete":  # program zgłosił się już po zamknięciu zlecenia
            s.w_zamku(lambda db: (db.execute("UPDATE wysylki SET zakonczono='2026-01-01T00:00:00+00:00'"), db.commit()))

    akcje = _akcje(kon, s, o, kat)

    assert "wyslij" not in akcje and akcje[wo.AKCJA_FORMULARZ] == zdanie
    assert wo.ocena(kon, s, 624, 41, kat).adres == tp.SMARTR
    karta = tp._decyzja(kon, s)
    assert f'href="{tp.SMARTR}" target="_blank"' in karta and zdanie in karta and "Wyślij zgłoszenie" not in karta


def test_nowszy_dowod_z_formularzem_pracuj_wygrywa_ze_starszym(tmp_path):
    kon, s, _, kat = tp._swiat(tmp_path, tp.OGLOSZENIE)
    _dawny_dowod(kat, nazwa="20261201-100000-wyslij")
    nowszy = kat / "_wysylka" / "20261216-100000-proba"
    nowszy.mkdir()
    (nowszy / "strona.html").write_text(tp.strona_pracuj(tp.STREFA), encoding="utf-8")
    assert wo.ocena(kon, s, 624, 41, kat).adres == tp.OGLOSZENIE


# ---------- 2. tryb systemu: ten sam na przycisku i po kliknięciu ----------

@pytest.mark.parametrize("nazwa", ADRESY)
@pytest.mark.parametrize("stan, wyslij", [
    ("zaliczony", True), ("zaliczony-w-pliku", True), ("niezaliczony", False), ("cofniety", False), ("reczny", False),
])
def test_wyslij_na_przycisku_tylko_gdy_klikniecie_naprawde_wysle(tmp_path, nazwa, stan, wyslij):
    kon, s, o, kat = tp._swiat(tmp_path, ADRESY[nazwa])
    kon.systemy[nazwa] = System(nazwa, kon.systemy[nazwa].domeny if nazwa in kon.systemy else ("apply.workable.com",),
                                zaliczony=stan in ("zaliczony-w-pliku", "cofniety"),
                                tryb_wysylki="reczna" if stan == "reczny" else "auto")
    w = Wysylki(s)
    if stan in ("zaliczony", "cofniety", "reczny"):
        w.zalicz(nazwa, "test")
    if stan == "cofniety":  # baza ma pierwszeństwo przed systemy.toml
        s.w_zamku(lambda db: (db.execute("UPDATE systemy_stan SET zaliczony=0"), db.commit()))
    wp.zapisz_puls(s)

    akcje = _akcje(kon, s, o, kat)
    karta = tp._decyzja(kon, s)

    assert ("wyslij" in akcje, "Wyślij zgłoszenie" in karta) == (wyslij, wyslij)
    if not wyslij:
        assert akcje["reczna"] == wo.NAPIS_WYPELNIJ and "proba" in akcje  # inaczej systemu nie dałoby się zaliczyć
        assert akcje[wo.AKCJA_FORMULARZ] and akcje[wo.AKCJA_FORMULARZ] in karta and wo.NAPIS_WYPELNIJ in karta
    assert aw.obsluz_klik(kon, AtrapaMagazynu(), s, "wyslij", 624, 41, o) == (303, "ok")
    z = w.ostatnie(624, 41)
    assert (z["system"], z["tryb"]) == (nazwa, "wyslij" if wyslij else "reczna")


# ---------- 2. tryb po przejściu z Pracuj.pl do formularza pracodawcy ----------

@pytest.mark.parametrize("tryb, zaliczone, reczny, oczekiwany", [
    pytest.param("wyslij", ["pracuj"], False, "reczna", id="nowy-system-niezaliczony"),
    pytest.param("wyslij", ["lever", "pracuj"], False, "wyslij", id="nowy-system-zaliczony"),
    pytest.param("wyslij", ["lever", "pracuj"], True, "reczna", id="nowy-system-reczny"),
    pytest.param("proba", ["lever"], False, "proba", id="proba-zostaje"),
    pytest.param("reczna", ["lever"], False, "reczna", id="reczna-zostaje"),
])
def test_przejscie_liczy_tryb_nowego_systemu(tmp_path, tryb, zaliczone, reczny, oczekiwany):
    kon, s, o, _ = tp._swiat(tmp_path, tp.OGLOSZENIE)
    kon.systemy["lever"] = System("lever", ("jobs.lever.co",), tryb_wysylki="reczna" if reczny else "auto")
    kon.systemy["pracuj"] = System("pracuj", ("pracuj.pl",), zaliczony=False)
    w = Wysylki(s)
    for n in zaliczone:
        w.zalicz(n, "test")
    i = w.zlec(624, 41, tryb, "pracuj", "strona", "test")
    z = _api(kon, s, "przyjmij", {"id": i, "kto": "serwer"})["zadanie"]
    assert z["zaliczone_systemy"] == sorted(zaliczone)

    p = tp._Przebieg(kon, tp.strona_pracuj({**tp.ATS, "ats": {"formUrl": tp.LEVER}}))
    p.z = z
    cel = tp.wysylka_pracuj.formularz_pracodawcy(p, kon.systemy["pracuj"])
    assert (cel.nazwa, p.z["tryb"], p.wynik["tryb"]) == ("lever", oczekiwany, oczekiwany)

    # serwer zapisuje wynik pod systemem i trybem, w jakich bieg naprawdę poszedł
    stan = st.PROBA if tryb == "proba" else st.WYSLANA
    if stan == st.WYSLANA:
        _api(kon, s, "klikam", {"id": i})
    _api(kon, s, "wynik", {"id": i, "stan": stan, "powod": "ok", "dowod": p.wynik})
    z = w.ostatnie(624, 41)
    assert (z["system"], z["tryb"]) == ("lever", oczekiwany)


def _api(kon, s, sciezka, dane):
    kod, odp = aw.obsluz_api(kon, AtrapaMagazynu(), s, "POST", sciezka, {"Authorization": f"Bearer {tp.TOKEN}"},
                             json.dumps(dane).encode())
    assert kod == 200, odp
    return odp


def test_program_bez_listy_zaliczonych_systemow_nie_klika_sam():
    z = {"tryb": "wyslij", "system": "pracuj.pl"}
    assert wo.tryb_po_przejsciu(z, System("lever", ("jobs.lever.co",), zaliczony=True)) == "reczna"
    assert wo.tryb_po_przejsciu(z, System("pracuj", ("pracuj.pl",))) == "wyslij"
